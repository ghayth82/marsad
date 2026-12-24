"""«حدث جارٍ»: غرفة مؤقتة لحدث واحد (حرب، زلزال، عاصفة، كارثة) تجمع شائعاته وأخباره وبلاغاته ووسائطه وتحقيقاته.

- ملخص مثبّت: «ما نعرفه» و«ما لم يُتحقق منه بعد».
- صفحة عامة متجددة (اختيارية، برابط لا يُخمَّن): لا يظهر فيها إلا ما اعتمده محرّر، سطرًا سطرًا، بعد فحص الخصوصية.
- تسليم المناوبة من «ماذا فعلتُ اليوم».
- قائمة «قبل النشر» تذكّر في شائعات الحدث بالضحايا والقاصرين والصور القاسية (إعداد «كارثة»).
"""

from __future__ import annotations

import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.core.arabic import date_ar
from marsad.db import utcnow
from marsad.models import User
from marsad.models.deskx import CrisisEntry, CrisisEvent, CrisisLink
from marsad.text import clean_input

KINDS = {"disaster": "كارثة", "war": "حرب أو نزاع", "storm": "عاصفة أو منخفض", "quake": "زلزال", "attack": "هجوم أو حادث أمني", "other": "حدث آخر"}
LINK_KINDS = {"claim": "شائعة", "item": "خبر مرصود", "tip": "بلاغ", "media": "صورة أو فيديو", "case": "تحقيق"}
DISASTER_HINTS = [
    ("victims", "الشائعة من «حدث جارٍ»: لا أسماء ضحايا ولا صور جثث أو جرحى قبل التأكد من إبلاغ ذويهم، ولا تفاصيل تكشفهم."),
    ("minors", "الشائعة من «حدث جارٍ»: لا صور أطفال مصابين أو مفقودين تكشف هويتهم."),
    ("images", "الشائعة من «حدث جارٍ»: الصور القاسية تُغطّى أو يُنبَّه لها، وصور أحداث قديمة تعود في كل كارثة: تحقق من تاريخها."),
]


class CrisisError(ValueError):
    pass


def create(db: Session, actor: User, title: str, kind: str = "other") -> CrisisEvent:
    t = " ".join(clean_input(title or "").split())[:300]
    if len(t) < 3:
        raise CrisisError("اكتب اسمًا قصيرًا للحدث، مثل: «منخفض 24 كانون الأول».")
    if kind not in KINDS:
        raise CrisisError("اختر نوع الحدث من القائمة.")
    e = CrisisEvent(title=t, kind=kind, created_by=actor.id)
    db.add(e)
    db.flush()
    record(db, actor, "crisis.create", "crisis", str(e.id), None, {"title": t, "kind": kind})
    return e


def update(db: Session, actor: User, e: CrisisEvent, *, title: str | None = None, known: str | None = None,
           unknown: str | None = None, status: str | None = None) -> CrisisEvent:
    if title is not None and len(title.strip()) >= 3:
        e.title = " ".join(clean_input(title).split())[:300]
    if known is not None:
        e.known = clean_input(known)[:8000]
    if unknown is not None:
        e.unknown = clean_input(unknown)[:8000]
    if status in ("active", "closed") and status != e.status:
        e.status = status
        e.closed_at = utcnow() if status == "closed" else None
        record(db, actor, "crisis.status", "crisis", str(e.id), None, {"status": status})
    e.updated_at = utcnow()
    db.flush()
    return e


def _exists(db: Session, kind: str, ref: int) -> bool:
    from marsad.models.cases import Case
    from marsad.models.claims import Claim
    from marsad.models.labs import MediaFile
    from marsad.models.monitoring import Item
    from marsad.models.tools import Tip

    model = {"claim": Claim, "item": Item, "tip": Tip, "media": MediaFile, "case": Case}[kind]
    return db.get(model, ref) is not None


def add_link(db: Session, actor: User, e: CrisisEvent, kind: str, ref: int, note: str = "") -> CrisisLink:
    if kind not in LINK_KINDS:
        raise CrisisError("نوع غير معروف.")
    if not _exists(db, kind, ref):
        raise CrisisError(f"لم نجد {LINK_KINDS[kind]} بهذا الرقم.")
    ln = db.scalar(select(CrisisLink).where(CrisisLink.event_id == e.id, CrisisLink.kind == kind, CrisisLink.ref_id == ref))
    if ln is None:
        ln = CrisisLink(event_id=e.id, kind=kind, ref_id=ref, note=clean_input(note)[:500], added_by=actor.id)
        db.add(ln)
        e.updated_at = utcnow()
        db.flush()
        record(db, actor, "crisis.link", "crisis", str(e.id), None, {"kind": kind, "ref": ref})
    return ln


def remove_link(db: Session, actor: User, e: CrisisEvent, link_id: int) -> None:
    ln = db.get(CrisisLink, link_id)
    if ln is None or ln.event_id != e.id:
        raise CrisisError("غير موجود.")
    db.delete(ln)
    record(db, actor, "crisis.unlink", "crisis", str(e.id), {"kind": ln.kind, "ref": ln.ref_id}, None)
    db.flush()


def active_for_claim(db: Session, claim_id: int) -> list[CrisisEvent]:
    ids = db.scalars(select(CrisisLink.event_id).where(CrisisLink.kind == "claim", CrisisLink.ref_id == claim_id))
    return list(db.scalars(select(CrisisEvent).where(CrisisEvent.id.in_(list(ids) or [-1]), CrisisEvent.status == "active")))


# ---------- السطور العامة ----------

def add_entry(db: Session, actor: User, e: CrisisEvent, text: str) -> CrisisEntry:
    t = clean_input(text or "").strip()[:2000]
    if len(t) < 5:
        raise CrisisError("اكتب السطر الذي تريد نشره.")
    x = CrisisEntry(event_id=e.id, text=t, author_id=actor.id)
    db.add(x)
    db.flush()
    return x


def approve_entry(db: Session, actor: User, x: CrisisEntry, privacy_ok: bool) -> CrisisEntry:
    from marsad.observatory import privacy

    if x.status == "approved":
        return x
    flagged = privacy.scan(x.text)
    if flagged and not privacy_ok:
        raise CrisisError(privacy.CHECK_MSG)
    x.text = privacy.scrub(x.text)
    x.status, x.approved_by, x.approved_at = "approved", actor.id, utcnow()
    db.flush()
    record(db, actor, "crisis.entry_approve", "crisis", str(x.event_id), None, {"entry": x.id})
    return x


def withdraw_entry(db: Session, actor: User, x: CrisisEntry) -> CrisisEntry:
    x.status = "withdrawn"
    db.flush()
    record(db, actor, "crisis.entry_withdraw", "crisis", str(x.event_id), None, {"entry": x.id})
    return x


def set_public(db: Session, actor: User, e: CrisisEvent, on: bool) -> CrisisEvent:
    if on and not e.public_token:
        e.public_token = secrets.token_urlsafe(24)
    elif not on:
        e.public_token = None
    db.flush()
    record(db, actor, "crisis.public", "crisis", str(e.id), None, {"public": on})
    return e


# ---------- العرض ----------

def _link_view(db: Session, ln: CrisisLink) -> dict:
    from marsad.models.cases import Case
    from marsad.models.claims import Claim
    from marsad.models.labs import MediaFile
    from marsad.models.monitoring import Item
    from marsad.models.tools import Tip

    title, link, extra = "", "", ""
    if ln.kind == "claim":
        c = db.get(Claim, ln.ref_id)
        if c:
            v = next((v for v in reversed(c.verdicts) if v.status == "approved"), None)
            title, link, extra = c.text[:200], f"/claims/{c.id}", v.label if v else {"new": "جديدة", "investigating": "قيد التحقق"}.get(c.status, "")
    elif ln.kind == "item":
        it = db.get(Item, ln.ref_id)
        if it:
            title, link = it.title[:200], f"/item/{it.id}"
    elif ln.kind == "tip":
        t = db.get(Tip, ln.ref_id)
        if t:
            title, link, extra = (t.text or t.media_kind or "بلاغ")[:200], "/tools/tips", t.code
    elif ln.kind == "media":
        m = db.get(MediaFile, ln.ref_id)
        if m:
            title, link = m.filename or f"ملف {m.id}", f"/media-lab/{m.id}"
    elif ln.kind == "case":
        cs = db.get(Case, ln.ref_id)
        if cs:
            title, link = cs.title, f"/cases/{cs.id}"
    return {"id": ln.id, "kind": ln.kind, "kind_ar": LINK_KINDS[ln.kind], "ref_id": ln.ref_id, "title": title or "(محذوف)",
            "link": link, "extra": extra, "note": ln.note}


def view(db: Session, e: CrisisEvent, tz, full: bool = True) -> dict:
    out = {"id": e.id, "title": e.title, "kind": e.kind, "kind_ar": KINDS.get(e.kind, ""), "status": e.status,
           "known": e.known, "unknown": e.unknown, "public": bool(e.public_token),
           "public_path": f"/public/live/{e.public_token}" if e.public_token else "",
           "created": date_ar(e.created_at.astimezone(tz)), "updated_at": e.updated_at.isoformat()}
    links = list(db.scalars(select(CrisisLink).where(CrisisLink.event_id == e.id).order_by(CrisisLink.id.desc())))
    out["counts"] = {k: sum(1 for x in links if x.kind == k) for k in LINK_KINDS}
    if full:
        out["links"] = [_link_view(db, x) for x in links]
        entries = db.scalars(select(CrisisEntry).where(CrisisEntry.event_id == e.id).order_by(CrisisEntry.id.desc()))
        out["entries"] = [{"id": x.id, "text": x.text, "status": x.status,
                           "at": x.created_at.astimezone(tz).strftime("%H:%M"), "date": date_ar(x.created_at.astimezone(tz))}
                          for x in entries]
    return out


def public_html(db: Session, e: CrisisEvent, tz, org: str) -> str:
    from html import escape

    from marsad.observatory import privacy

    rows = db.scalars(select(CrisisEntry).where(CrisisEntry.event_id == e.id, CrisisEntry.status == "approved")
                      .order_by(CrisisEntry.approved_at.desc()).limit(200)).all()
    items = "".join(f"<li><time>{escape(date_ar(x.approved_at.astimezone(tz)))} {x.approved_at.astimezone(tz):%H:%M}</time>"
                    f"<p>{escape(privacy.scrub(x.text))}</p></li>" for x in rows) or "<li><p>لا تحديثات معتمدة بعد.</p></li>"
    closed = "<p class=s>انتهت متابعة هذا الحدث.</p>" if e.status == "closed" else "<p class=s>صفحة متجددة: كل سطر هنا راجعه محرّر قبل نشره.</p>"
    return f"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>{escape(e.title)} — {escape(org)}</title>
<style>body{{font-family:system-ui,'Noto Sans Arabic',Tahoma,sans-serif;max-width:720px;margin:24px auto;padding:0 16px;line-height:1.8;color:#18202a}}
h1{{font-size:22px}}ul{{list-style:none;padding:0}}li{{border-bottom:1px solid #e2e8f0;padding:10px 0}}time{{color:#64748b;font-size:13px}}p{{margin:4px 0}}.s{{color:#64748b;font-size:14px}}</style>
</head><body><h1>{escape(e.title)}</h1>{closed}<ul>{items}</ul><p class=s>{escape(org)} · بتوقيت عمّان</p></body></html>"""


def handover(db: Session, user: User, e: CrisisEvent, tz) -> str:
    """نص تسليم المناوبة: الملخص، وما لم يُتحقق منه بعد، والشائعات المفتوحة، وما فعلتُه اليوم في هذا الحدث."""
    v = view(db, e, tz)
    open_claims = [x for x in v["links"] if x["kind"] == "claim" and x["extra"] in ("جديدة", "قيد التحقق", "")]
    lines = [f"تسليم مناوبة — {e.title} ({date_ar(utcnow().astimezone(tz))} {utcnow().astimezone(tz):%H:%M} بتوقيت عمّان)", "",
             "ما نعرفه:", e.known or "—", "", "ما لم يُتحقق منه بعد:", e.unknown or "—", "", "شائعات مفتوحة:"]
    lines += [f"• #{x['ref_id']} {x['title']}" for x in open_claims] or ["—"]
    try:
        from marsad.insights import day_log

        day = day_log(db, user, None, tz)
        mine = [it for g in day.get("groups", []) for it in g.get("items", [])][:30]
        if mine:
            lines += ["", "ما فعلتُه اليوم:"] + [f"• {it.get('at', '')} {it.get('label', '')} {it.get('target', '')}".strip() for it in mine]
    except Exception:  # noqa: BLE001 — سجل اليوم إضافة لا تمنع التسليم
        pass
    return "\n".join(lines)
