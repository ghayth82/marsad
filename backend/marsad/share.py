"""«أرسل إلى المرصد»: رموز وصول شخصية للإضافة ولمشاركة الهاتف، واستقبال ما يُرسل.

الرمز الشخصي يُنشئه المستخدم من «تفضيلاتي»، وصلاحيته الوحيدة «إرسال إلى المرصد» (إنشاء ادّعاء باسمه).
يُعرض مرة واحدة ويُحفظ مُجزّأً (SHA-256) في جدول رموز الواجهة البرمجية نفسه، وله تاريخ انتهاء، ويُلغى في أي وقت.
ما يُرسل يصير ادّعاءً جديدًا (مسودة بحالة «جديد») والأصل محفوظ معه كما وصل: النص والرابط والصورة والملفات.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.models import User
from marsad.models.claims import Claim, Evidence
from marsad.models.org import ApiToken
from marsad.org import public_api
from marsad.rbac.service import has_permission

SCOPE = "share.send"
SCOPE_AR = "إرسال إلى المرصد (إنشاء ادّعاء باسمك فقط)"
MAX_ACTIVE = 10
EXPIRY_DAYS = (7, 30, 90, 180, 365)
FILES_MAX = 5
FILE_MAX = 30 * 1024 * 1024
TEXT_MAX = 20_000
FOLDER = "المرسل إلى المرصد"
KINDS = {"page": "صفحة", "link": "رابط", "image": "صورة", "selection": "نص محدد", "share": "مشاركة من الهاتف", "file": "ملف"}
_EXT_ORIGIN = re.compile(r"^(chrome-extension|moz-extension|extension)://[A-Za-z0-9._-]{1,64}$")


class ShareError(ValueError):
    pass


class ShareForbidden(ShareError):
    pass


def extension_origin(origin: str | None) -> bool:
    return bool(origin and _EXT_ORIGIN.match(origin))


# ---------- الرموز ----------

def is_personal(t: ApiToken) -> bool:
    return SCOPE in (t.scopes or [])


def my_tokens(db: Session, user: User) -> list[ApiToken]:
    q = select(ApiToken).where(ApiToken.created_by == user.id).order_by(ApiToken.id.desc())
    return [t for t in db.scalars(q) if is_personal(t)]


def view(t: ApiToken) -> dict:
    v = public_api.token_view(t)
    v["active"] = not v["revoked"] and not v["expired"]
    return v


def create(db: Session, user: User, name: str, expires_days: int) -> tuple[ApiToken, str]:
    if not has_permission(user, "claims.create"):
        raise ShareForbidden("الإرسال إلى المرصد يحتاج صلاحية «إنشاء ادّعاء». اطلبها من المدير.")
    from marsad.text import clean_input

    name = clean_input(name)[:120]  # دون محارف التحكم وقلب الاتجاه
    if not name:
        raise ShareError("اكتب اسمًا يذكّرك بمكان الرمز، مثل: «متصفح المكتب»")
    if expires_days not in EXPIRY_DAYS:
        raise ShareError("اختر مدة الصلاحية من القائمة")
    active = [t for t in my_tokens(db, user) if view(t)["active"]]
    if len(active) >= MAX_ACTIVE:
        raise ShareError(f"عندك {MAX_ACTIVE} رموز فعّالة. ألغِ رمزًا لا تستعمله ثم أنشئ الجديد.")
    raw = public_api.PREFIX + secrets.token_urlsafe(30)
    t = ApiToken(name=name, prefix=raw[:10], token_hash=hashlib.sha256(raw.encode()).hexdigest(), scopes=[SCOPE],
                 created_by=user.id, expires_at=utcnow() + timedelta(days=expires_days))
    db.add(t)
    db.flush()
    record(db, user, "share.token.create", "api_token", str(t.id), None, {"name": name, "expires_at": t.expires_at.isoformat()})
    return t, raw


def revoke(db: Session, user: User, tid: int) -> ApiToken:
    t = db.get(ApiToken, tid)
    if t is None or t.created_by != user.id or not is_personal(t):
        raise LookupError("غير موجود")
    if t.revoked_at is None:
        t.revoked_at = utcnow()
        record(db, user, "share.token.revoke", "api_token", str(t.id), None, {"name": t.name})
    return t


def authenticate(db: Session, header: str | None) -> tuple[ApiToken, User]:
    """الرمز صالح، شخصي، وصاحبه ما زال فعّالًا ويملك «إنشاء ادّعاء». الخطأ: PermissionError("رمز|رسالة")."""
    t = public_api.authenticate(db, header, SCOPE)
    owner = db.get(User, t.created_by) if t.created_by else None
    if owner is None or not owner.is_active:
        raise PermissionError("401|صاحب الرمز غير فعّال")
    if not has_permission(owner, "claims.create"):
        raise PermissionError("403|صاحب الرمز لم يعد يملك صلاحية «إنشاء ادّعاء»")
    return t, owner


# ---------- الاستقبال ----------

def _clean_url(u: str) -> str:
    u = (u or "").strip()[:1000]
    return u if re.match(r"^https?://[^\s]+$", u, re.I) else ""


def _store_file(db: Session, user: User, c: Claim, raw: bytes, filename: str, origin_url: str = "", page_url: str = "") -> Evidence:
    """صورة أو فيديو أو صوت → المختبر (يُفحص هناك)، وغيرها يُحفظ في مجلد «المرسل إلى المرصد».

    origin_url: رابط الملف نفسه (رابط الصورة) إن عُرف فقط؛ صفحة المقال التي أُرسل منها تُحفظ في page_url ولا تُعامل رابطَ صورة
    (فلا يُرسل رابط المقال إلى محركات البحث العكسي على أنه صورة)."""
    from marsad.core import naming
    from marsad.labs import media

    name = Path(filename or "ملف").name[:200]
    try:
        m = media.ingest(db, raw, name, origin="share", url=origin_url, user_id=user.id, run=False)
        label = {"image": "صورة", "video": "فيديو", "audio": "تسجيل"}.get(m.kind, "ملف")
        _note_seen(db, c, m)
        e = Evidence(claim_id=c.id, kind="file", title=f"{label} أُرسلت إلى المرصد: {name}"[:400], url=origin_url, sha256=m.sha256,
                     note="الأصل كما وصل؛ افحصه في المختبر", added_by=user.id,
                     data={"media_id": m.id, "media_kind": m.kind, **({"image_sha": m.sha256} if m.kind == "image" else {}),
                           **({"page_url": page_url} if page_url else {})})
    except media.LabError:
        sha = hashlib.sha256(raw).hexdigest()
        ext = Path(name).suffix.lower()[:8] or ".bin"
        rel = naming.save("claims", FOLDER, name=naming.file_name("ملف مُرسل", Path(name).stem or "بدون اسم", sha, utcnow(), ext), raw=raw)
        e = Evidence(claim_id=c.id, kind="file", title=f"ملف أُرسل إلى المرصد: {name}"[:400], url=origin_url, file_path=rel, sha256=sha,
                     note="الأصل كما وصل", added_by=user.id, data={"download": True, "filename": name, **({"page_url": page_url} if page_url else {})})
    db.add(e)
    return e


def _note_seen(db: Session, c: Claim, m) -> None:
    """«شوهدت من قبل»: الملف المُرسل (أو صورة شبيهة جدًا به) دليل في شائعة سابقة؟ يُحفظ في البطاقة ليراه الصحفي."""
    from marsad.labs import seen

    try:
        hits = seen.for_media(db, m, exclude_claim=c.id)
    except Exception:  # noqa: BLE001 — التنبيه إضافة لا تمنع الاستقبال
        return
    if hits:
        old = (c.meta or {}).get("seen_before_media", [])
        keep = {h["claim_id"]: h for h in [*old, *hits]}
        c.meta = {**(c.meta or {}), "seen_before_media": list(keep.values())[:10]}


def _fetch_image(url: str) -> bytes | None:
    from marsad.monitor import fetch

    try:
        r = fetch.get(url, check_robots=False, max_bytes=FILE_MAX)
    except Exception:  # noqa: BLE001 — تعذّر الجلب: يبقى الرابط دليلًا
        return None
    ctype = r.headers.get("content-type", "").lower()
    return r.content if ctype.startswith(("image/", "video/", "application/octet-stream")) and r.content else None


def receive(db: Session, token: ApiToken | None, user: User, *, kind: str = "page", title: str = "", text: str = "", url: str = "",
            link: str = "", image_url: str = "", files: list[tuple[str, bytes]] | None = None, via: str = "extension",
            fetch_image: bool = True) -> tuple[Claim, list[dict]]:
    """ينشئ ادّعاءً جديدًا مما وصل، ويحفظ الأصل كما هو. يعيد (الادّعاء، تشابهه مع أحكام قديمة)."""
    from marsad.campaigns import check_claim
    from marsad.claims.core import ClaimError, create_claim
    from marsad.text import clean_input

    kind = kind if kind in KINDS else "page"
    title = clean_input(title)[:400]
    text = clean_input(text, multiline=True)[:TEXT_MAX]
    url, link, image_url = _clean_url(url), _clean_url(link), _clean_url(image_url)
    files = [(n, b) for n, b in (files or []) if b][:FILES_MAX]
    if any(len(b) > FILE_MAX for _, b in files):
        raise ShareError("ملف أكبر من 30 ميغابايت. أرسل جزءًا منه أو لقطة شاشة.")
    from marsad.core.arabic import EXEC_MESSAGE, is_executable

    if any(is_executable(b, n) for n, b in files):
        raise ShareError(EXEC_MESSAGE)
    if not (title or text or url or link or image_url or files):
        raise ShareError("لم يصل شيء: أرسل نصًا أو رابطًا أو صورة")
    body = text or title
    if len(" ".join(body.split())) < 10:
        target = link or url or image_url
        what = {"image": "صورة", "link": "رابط"}.get(kind, "نص")
        what_it = title or target or (files[0][0] if files else "") or text.strip()
        if not what_it:
            raise ShareError("لم يصل شيء يمكن التحقق منه: أرسل نصًا أو رابطًا أو صورة")
        body = f"{what} أُرسلت للتحقق: {what_it}".strip()
    if len(body) < 10:
        body = f"{body} — تحتاج كتابة نص الادّعاء"
    from marsad.claims.core import similar_claims

    similar = [x for x in similar_claims(db, body[:4000], limit=3, threshold=0.75) if x["status"] not in ("dismissed", "archived")]
    try:
        c = create_claim(db, user, body[:4000], origin="share")
    except ClaimError as e:
        raise ShareError(str(e)) from None
    c.tags = list(dict.fromkeys([*(c.tags or []), "أُرسل إلى المرصد"]))
    c.meta = {**(c.meta or {}), "shared": {"kind": kind, "kind_ar": KINDS[kind], "via": via, "title": title, "text": text, "url": url,
                                           "link": link, "image_url": image_url, "files": [n[:200] for n, _ in files],
                                           "token": token.name if token else "", "at": utcnow().isoformat()}}
    if url:
        db.add(Evidence(claim_id=c.id, kind="link", title=(f"الصفحة التي أُرسل منها: {title}" if title else "الصفحة التي أُرسل منها")[:400],
                        url=url, note="أُرسلت إلى المرصد", added_by=user.id))
    if link and link != url:
        db.add(Evidence(claim_id=c.id, kind="link", title="الرابط المُرسل", url=link, note="أُرسل إلى المرصد", added_by=user.id))
    for name, raw in files:
        _store_file(db, user, c, raw, name, "", page_url=url)
    if image_url:
        raw = _fetch_image(image_url) if fetch_image else None
        if raw and len(raw) <= FILE_MAX:
            _store_file(db, user, c, raw, Path(image_url.split("?")[0]).name or "صورة", image_url, page_url=url)
        else:
            db.add(Evidence(claim_id=c.id, kind="link", title="رابط الصورة المُرسلة (تعذّر تنزيلها؛ افتحها من الرابط)", url=image_url,
                            added_by=user.id))
    db.flush()
    hits = check_claim(db, c)
    record(db, user, "share.receive", "claim", str(c.id), None, {"kind": kind, "via": via, "token": token.name if token else "",
                                                                 "files": len(files), "url": url})
    if similar:  # أُرسل من قبل: يُحفظ الجديد (لا يضيع شيء) ويُقال للمرسل إن ادّعاءً مشابهًا موجود
        c.meta = {**(c.meta or {}), "similar_on_receive": [{"id": x["id"], "text": x["text"][:200], "link": x["link"]} for x in similar]}
    db.flush()
    return c, hits

