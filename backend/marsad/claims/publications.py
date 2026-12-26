"""سجل النشر (r5 #9): النشر حدث له وقت وقناة ورابط ومن سجّله.

- «سُجّل النشر» بعد نسخ الرد أو تنزيل البطاقة، بوقت «الآن» مقترحًا.
- «زمن النشر»: من الاعتماد إلى أول نشر، ومن أول ظهور إلى أول نشر (في «سرعة الاستجابة»).
- عند تصحيح الحكم: القنوات التي خرج إليها الحكم السابق تظهر «نُشر على: الموقع، واتساب — حدّثها».
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.claims.core import ClaimError, current_verdict
from marsad.db import utcnow
from marsad.models import User
from marsad.models.claims import Claim, Verdict
from marsad.models.editorial import Publication
from marsad.text import clean_input

CHANNELS = {"site": "الموقع", "whatsapp": "واتساب", "x": "X", "facebook": "فيسبوك", "instagram": "إنستغرام",
            "telegram": "تيليغرام", "tiktok": "تيك توك", "youtube": "يوتيوب", "tv": "التلفزيون", "radio": "الإذاعة",
            "newsletter": "النشرة البريدية", "other": "قناة أخرى"}
URL_REQUIRED = {"site"}  # الموقع يحتاج الرابط (منه ClaimReview)؛ واتساب والتلفزيون والإذاعة دون رابط غالبًا


def _aware(d: datetime | None) -> datetime | None:
    return None if d is None else (d if d.tzinfo else d.replace(tzinfo=timezone.utc))


def add(db: Session, user: User, c: Claim, channel: str, url: str = "", at: datetime | None = None, note: str = "",
        update_of: int | None = None) -> Publication:
    from marsad.claims.standards import public_url_ok

    v = current_verdict(c, approved_only=True)
    if v is None:
        raise ClaimError("لا حكم معتمد بعد: يُسجَّل النشر بعد اعتماد الحكم.")
    if channel not in CHANNELS:
        raise ClaimError("اختر القناة من القائمة.")
    url = (url or "").strip()[:1000]
    if channel in URL_REQUIRED and not url:
        raise ClaimError("اكتب رابط المقال المنشور على الموقع.")
    if url and not public_url_ok(url):
        raise ClaimError("الرابط يجب أن يكون رابطًا عامًا يبدأ بـ https:// (لا عنوان البرنامج الداخلي).")
    now = utcnow()
    at = _aware(at) or now
    if at > now + timedelta(minutes=5):
        raise ClaimError("وقت النشر في المستقبل؛ اكتب متى نُشر فعلًا.")
    if v.approved_at and at < _aware(v.approved_at) - timedelta(minutes=1):
        raise ClaimError("وقت النشر قبل اعتماد الحكم. صحّح الوقت، أو راجع المحرّر إن نُشر قبل الاعتماد.")
    p = Publication(claim_id=c.id, verdict_id=v.id, channel=channel, url=url, at=at, note=clean_input(note or "")[:500], by=user.id,
                    meta={"update_of": update_of} if update_of else {})
    db.add(p)
    if channel == "site" and url and not (v.published_url or "").strip():  # رابط المقال يغذّي ClaimReview والردود
        v.published_url = url
    db.flush()
    record(db, user, "publication.add", "claim", str(c.id), None,
           {"publication_id": p.id, "channel": channel, "url": url, "verdict_id": v.id, **({"update_of": update_of} if update_of else {})})
    return p


def remove(db: Session, user: User, c: Claim, pid: int) -> None:
    p = db.get(Publication, pid)
    if p is None or p.claim_id != c.id:
        raise ClaimError("غير موجود.")
    db.delete(p)
    record(db, user, "publication.remove", "claim", str(c.id), {"publication_id": pid, "channel": p.channel, "url": p.url}, None)
    db.flush()


def _row(db: Session, p: Publication) -> dict:
    u = db.get(User, p.by) if p.by else None
    return {"id": p.id, "channel": p.channel, "channel_ar": CHANNELS.get(p.channel, p.channel), "url": p.url, "note": p.note,
            "at": _aware(p.at).isoformat(), "by": (u.full_name or u.email.split("@")[0]) if u else "", "verdict_id": p.verdict_id,
            "update_of": (p.meta or {}).get("update_of")}


def view(db: Session, c: Claim) -> dict:
    """منشورات الشائعة، وما يحتاج تحديثًا بعد التصحيح: قنوات خرج إليها حكم سابق ولم يُسجَّل فيها الحكم الحالي."""
    rows = list(db.scalars(select(Publication).where(Publication.claim_id == c.id).order_by(Publication.at)))
    v = current_verdict(c, approved_only=True)
    cur = {p.channel for p in rows if v is not None and p.verdict_id == v.id}
    stale: dict[str, dict] = {}
    for p in rows:
        if v is not None and p.verdict_id != v.id and p.channel not in cur:
            old = db.get(Verdict, p.verdict_id) if p.verdict_id else None
            stale[p.channel] = {**_row(db, p), "old_label": old.label if old else ""}
    out = {"rows": [_row(db, p) for p in rows], "channels": CHANNELS, "stale": list(stale.values()),
           "first_at": _aware(rows[0].at).isoformat() if rows else None}
    if stale:
        out["stale_line"] = "نُشر الحكم السابق على: " + "، ".join(x["channel_ar"] for x in stale.values()) + " — حدّثها"
    return out


def first_publication(db: Session, claim_ids: list[int]) -> dict[int, datetime]:
    """أول نشر لكل شائعة (لزمن النشر)."""
    out: dict[int, datetime] = {}
    if not claim_ids:
        return out
    for cid, at in db.execute(select(Publication.claim_id, Publication.at).where(Publication.claim_id.in_(claim_ids))):
        a = _aware(at)
        if cid not in out or a < out[cid]:
            out[cid] = a
    return out
