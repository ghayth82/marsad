"""تنبيهات داخل البرنامج لكل مستخدم.

التنبيه الموجّه (user_id) لصاحبه وحده. التنبيه العام (user_id فارغ) لمن تخصه صلاحياته فقط:
تعطّل مصدر لمن يدير المصادر، فشل النسخة الاحتياطية لمدير النظام، وهكذا. فلا يرى أحد تنبيهًا لا يعنيه.

قراءة التنبيه الموجّه تُسجَّل عليه نفسه. أما العام فيقرؤه كل واحد على حدة، فتُحفظ قراءته في تفضيلات القارئ
(آخر 300 رقمًا)، ولا يختفي عند غيره.
"""

from __future__ import annotations

import re

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from marsad.db import utcnow
from marsad.models import User
from marsad.models.engines import Notification
from marsad.rbac.service import effective_permissions

# بادئة نوع التنبيه العام ← الصلاحيات التي يكفي أحدها لرؤيته
BROADCAST: list[tuple[str, tuple[str, ...]]] = [
    ("source.", ("sources.manage",)),
    ("backup.", ("system.manage",)),
    ("engine.", ("engines.manage",)),
    ("rumor.", ("claims.create", "verdicts.approve")),
    ("campaign", ("claims.create", "verdicts.approve")),
    ("tip.", ("claims.create",)),
    ("promise.", ("monitor.view",)),
    ("report.", ("monitor.view",)),
]
FALLBACK = ("system.manage", "users.manage")  # نوع غير معروف: للمدراء

# صفحة كل نوع حين لا يحمل نصه رابطًا
DEFAULT_LINK = {"source.": "/sources", "backup.": "/admin/data/backup", "engine.": "/engines", "tip.": "/tools/tips",
                "promise.": "/tools/promises", "report.": "/reports", "campaign": "/rumors", "rumor.": "/rumors"}
# مسارات قديمة تكتبها بعض الخدمات ← مسار الشاشة الفعلي
ALIASES = {"/tips": "/tools/tips", "/promises": "/tools/promises", "/figures": "/tools/figures",
           "/workflow": "/tools/workflow", "/transcripts": "/tools/transcripts"}

KEEP = 300
_PATH = re.compile(r"(?:^|\s|:)(/[a-z][a-z0-9-]*(?:/[A-Za-z0-9_-]+)*(?:\?[A-Za-z0-9_=&%-]+)?)\s*$")
_URL = re.compile(r"\s*[—-]?\s*(https?://\S+)\s*$")


def _kinds_for(perms: set[str]) -> tuple[list[str], bool]:
    """البادئات التي يراها صاحب هذه الصلاحيات، وهل يرى الأنواع غير المعروفة."""
    prefixes = [p for p, need in BROADCAST if any(x in perms for x in need)]
    return prefixes, any(x in perms for x in FALLBACK)


def _visible_clause(user: User):
    perms = effective_permissions(user)
    prefixes, fallback = _kinds_for(perms)
    conds = [Notification.kind.startswith(p) for p in prefixes]
    if fallback:
        known = [Notification.kind.startswith(p) for p, _ in BROADCAST]
        conds.append(~or_(*known))
    broadcast = (Notification.user_id.is_(None)) & or_(*conds) if conds else None
    mine = Notification.user_id == user.id
    return or_(mine, broadcast) if broadcast is not None else mine


def visible(user: User, n: Notification) -> bool:
    if n.user_id is not None:
        return n.user_id == user.id
    prefixes, fallback = _kinds_for(effective_permissions(user))
    if any(n.kind.startswith(p) for p in prefixes):
        return True
    return fallback and not any(n.kind.startswith(p) for p, _ in BROADCAST)


def _read_ids(db: Session, user: User) -> set[int]:
    from marsad.preferences import effective_preferences

    return set(effective_preferences(db, user).get("notes_read") or [])


def _is_read(n: Notification, read: set[int]) -> bool:
    return n.id in read if n.user_id is None else n.read_at is not None


def for_user(db: Session, user: User, unread_only: bool = True, limit: int = 30) -> list[Notification]:
    read = _read_ids(db, user)
    rows = db.scalars(select(Notification).where(_visible_clause(user)).order_by(Notification.id.desc()).limit(limit * 3))
    out = [n for n in rows if not (unread_only and _is_read(n, read))]
    return out[:limit]


def unread_count(db: Session, user: User) -> int:
    read = _read_ids(db, user)
    rows = db.scalars(select(Notification).where(_visible_clause(user)).order_by(Notification.id.desc()).limit(200))
    return sum(1 for n in rows if not _is_read(n, read))


def _remember(db: Session, user: User, ids: list[int]) -> None:
    from marsad.preferences import update_preferences

    read = list(dict.fromkeys([*ids, *sorted(_read_ids(db, user), reverse=True)]))[:KEEP]
    update_preferences(db, user, {"notes_read": read})


def mark_read(db: Session, user: User, nid: int) -> bool:
    n = db.get(Notification, nid)
    if n is None or not visible(user, n):
        return False
    if n.user_id is None:
        _remember(db, user, [n.id])
    elif n.read_at is None:
        n.read_at = utcnow()
    return True


def mark_all_read(db: Session, user: User) -> int:
    rows = for_user(db, user, unread_only=True, limit=200)
    now = utcnow()
    broadcast = [n.id for n in rows if n.user_id is None]
    for n in rows:
        if n.user_id is not None:
            n.read_at = now
    if broadcast:
        _remember(db, user, broadcast)
    return len(rows)


def split(n: Notification) -> tuple[str, str, bool]:
    """(نص للعرض بلا مسار خام، رابط الشاشة أو العنوان، هل الرابط خارجي)."""
    text = (n.text or "").strip()
    m = _URL.search(text)
    if m:
        return text[:m.start()].rstrip(" —-:\n"), m.group(1), True
    m = _PATH.search(text)
    if m:
        path = m.group(1)
        base, _, query = path.partition("?")
        base = ALIASES.get(base, base)
        link = base + (f"?{query}" if query else "")
        clean = text[:m.start(1)].rstrip(" —-:\n")
        clean = re.sub(r"\s*(البطاقة|الرابط)\s*[:：]?\s*$", "", clean).rstrip(" .—-:\n") or text
        return clean, link, False
    link = next((v for k, v in DEFAULT_LINK.items() if n.kind.startswith(k)), "")
    return text, link, False


def out(n: Notification, read: bool = False) -> dict:
    text, link, external = split(n)
    return {"id": n.id, "kind": n.kind, "text": text, "link": link, "external": external, "read": read,
            "created_at": n.created_at.isoformat(), "personal": n.user_id is not None}


def listing(db: Session, user: User, unread_only: bool = False, limit: int = 30) -> dict:
    read = _read_ids(db, user)
    rows = for_user(db, user, unread_only=unread_only, limit=limit)
    return {"unread": unread_count(db, user), "items": [out(n, _is_read(n, read)) for n in rows]}
