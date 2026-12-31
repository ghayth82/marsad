"""«حدث جارٍ»: غرفة مؤقتة لحدث واحد (حرب، زلزال، عاصفة، كارثة) تجمع شائعاته وأخباره وبلاغاته ووسائطه وتحقيقاته.

- ملخص مثبّت: «ما نعرفه» و«ما لم يُتحقق منه بعد».
- صفحة عامة متجددة (اختيارية، برابط لا يُخمَّن): لا يظهر فيها إلا ما اعتمده محرّر، سطرًا سطرًا، بعد فحص الخصوصية.
- تسليم المناوبة من «ماذا فعلتُ اليوم».
- قائمة «قبل النشر» تذكّر في شائعات الحدث بالضحايا والقاصرين والصور القاسية (إعداد «كارثة»).
"""

from __future__ import annotations

import secrets

from sqlalchemy import func, select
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
           unknown: str | None = None, status: str | None = None, kind: str | None = None,
           rules: dict | None = None) -> CrisisEvent:
    if kind is not None and kind != e.kind:  # النوع يُصحَّح بعد الفتح (r5 #7: «عاصفة» افتراضيًا لانهيار جسر)
        if kind not in KINDS:
            raise CrisisError("اختر نوع الحدث من القائمة.")
        record(db, actor, "crisis.kind", "crisis", str(e.id), {"kind": e.kind}, {"kind": kind})
        e.kind = kind
    if rules is not None:
        clean = _rules(rules)
        if clean != (e.rules or {}):
            record(db, actor, "crisis.rules", "crisis", str(e.id), e.rules or {}, clean)
            e.rules = clean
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


def _words(v) -> list[str]:
    if isinstance(v, str):
        v = v.replace("،", ",").replace("\n", ",").split(",")
    out = []
    for w in v or []:
        w = " ".join(clean_input(str(w)).split())[:60]
        if len(w) >= 2 and w not in out:
            out.append(w)
    return out[:30]


def _rules(r: dict) -> dict:
    """قواعد الجمع: كلمات وأماكن (قائمة أو نص بفواصل)، وبداية النافذة الزمنية (افتراضيًا وقت فتح الحدث)."""
    from datetime import datetime

    since = (r or {}).get("since") or ""
    if since:
        try:
            since = datetime.fromisoformat(str(since)).isoformat()
        except ValueError:
            raise CrisisError("اكتب وقت البداية بصيغة صحيحة.") from None
    return {"keywords": _words((r or {}).get("keywords")), "places": _words((r or {}).get("places")), "since": since}


def _since(e: CrisisEvent):
    from datetime import datetime, timedelta

    s = (e.rules or {}).get("since")
    base = datetime.fromisoformat(s) if s else e.created_at - timedelta(hours=6)
    return base if base.tzinfo else base.replace(tzinfo=utcnow().tzinfo)


def _matches(text: str, words: list[str]) -> list[str]:
    from marsad.text import normalize_ar

    n = normalize_ar(text or "")
    return [w for w in words if normalize_ar(w) and normalize_ar(w) in n]


def suggestions(db: Session, e: CrisisEvent, limit: int = 20) -> dict:
    """ما يطابق قواعد الحدث ولم يُضف بعد: شائعات وأخبار مرصودة وبلاغات منذ بداية النافذة. اقتراح يُضاف بضغطة، لا وحده.
    تكفي كلمة واحدة من الكلمات، والمكان (إن كُتب) شرط إضافي."""
    from marsad.models.claims import Claim
    from marsad.models.monitoring import Item
    from marsad.models.tools import Tip

    r = e.rules or {}
    kws, places = r.get("keywords") or [], r.get("places") or []
    out: dict = {"claim": [], "item": [], "tip": [], "rules": {**{"keywords": [], "places": [], "since": ""}, **r}}
    if not kws:
        return out
    since = _since(e)
    have = {(x.kind, x.ref_id) for x in db.scalars(select(CrisisLink).where(CrisisLink.event_id == e.id))}

    def ok(text: str) -> list[str]:
        hit = _matches(text, kws)
        if not hit or (places and not _matches(text, places)):
            return []
        return hit + _matches(text, places)

    for c in db.scalars(select(Claim).where(Claim.created_at >= since, Claim.status.notin_(("archived", "merged")))
                        .order_by(Claim.id.desc()).limit(500)):
        if ("claim", c.id) not in have and (hit := ok(c.text)):
            out["claim"].append({"kind": "claim", "ref_id": c.id, "title": c.text[:200], "link": f"/claims/{c.id}", "why": hit})
    for it in db.scalars(select(Item).where(Item.captured_at >= since).order_by(Item.id.desc()).limit(1500)):
        if ("item", it.id) not in have and (hit := ok(f"{it.title} {(it.text or '')[:2000]}")):
            out["item"].append({"kind": "item", "ref_id": it.id, "title": (it.title or "")[:200], "link": f"/item/{it.id}", "why": hit})
    for t in db.scalars(select(Tip).where(Tip.received_at >= since).order_by(Tip.id.desc()).limit(500)):
        if ("tip", t.id) not in have and (hit := ok(t.text or "")):
            out["tip"].append({"kind": "tip", "ref_id": t.id, "title": (t.text or "")[:200], "link": "/tools/tips", "why": hit})
    for k in ("claim", "item", "tip"):
        out[k] = out[k][:limit]
    return out


def active_banner(db: Session) -> list[dict]:
    """«حدث جارٍ: انهيار جسر عبدون — 4 شائعات، 2 بانتظار الاعتماد» على الرئيسية وصفحة الشائعات."""
    from marsad.models.claims import Claim

    out = []
    for e in db.scalars(select(CrisisEvent).where(CrisisEvent.status == "active").order_by(CrisisEvent.updated_at.desc()).limit(3)):
        cids = list(db.scalars(select(CrisisLink.ref_id).where(CrisisLink.event_id == e.id, CrisisLink.kind == "claim")))
        pending = db.scalar(select(func.count(Claim.id)).where(Claim.id.in_(cids or [-1]), Claim.status == "proposed")) or 0
        sug = suggestions(db, e, limit=50)
        n_sug = sum(len(sug[k]) for k in ("claim", "item", "tip"))
        out.append({"id": e.id, "title": e.title, "kind_ar": KINDS.get(e.kind, ""), "claims": len(cids), "pending": pending,
                    "suggested": n_sug, "link": f"/crisis/{e.id}"})
    return out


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


def entry_suspects(text: str) -> list[dict]:
    """الأسماء المُبرزة في سطر قبل اعتماده، لعرض «استبدله بـ«مواطن»» و«أبقِه» كما في البطاقة."""
    from marsad.observatory import privacy

    return [{"text": f["text"], "why": f["why"], "suggestion": f["suggestion"], "estimate": f.get("estimate")} for f in privacy.scan(text)]


def approve_entry(db: Session, actor: User, x: CrisisEntry, privacy_ok: bool, names: dict | None = None) -> CrisisEntry:
    """اعتماد سطر للصفحة العامة. names: {الاسم: «مواطن»/«مواطنة»/«شخص» أو "keep"}: قرار المحرر في كل اسم مُبرز،
    كما في فحص خصوصية البطاقة (r5 B9). ما بقي مُبرزًا دون قرار يحتاج تأكيد privacy_ok."""
    from marsad.observatory import privacy

    if x.status == "approved":
        return x
    t = x.text
    names = {k: v for k, v in (names or {}).items() if k and v}
    for name, by in sorted(names.items(), key=lambda kv: -len(kv[0])):
        if by not in (*privacy.REPLACEMENTS, "keep"):
            raise CrisisError("اختر: استبدله بـ«مواطن» أو «مواطنة» أو «شخص»، أو أبقِه.")
        if by != "keep":
            t = privacy.replace(t, name, by)
    flagged = [f for f in privacy.scan(t) if names.get(f["text"]) != "keep"]
    if flagged and not privacy_ok:
        raise CrisisError(privacy.CHECK_MSG)
    x.text = public_text(db, t)
    x.status, x.approved_by, x.approved_at = "approved", actor.id, utcnow()
    db.flush()
    record(db, actor, "crisis.entry_approve", "crisis", str(x.event_id), None,
           {"entry": x.id, **({"names": {k: v for k, v in names.items()}} if names else {})})
    return x


def public_text(db: Session | None, t: str) -> str:
    """نص سطر عام: دون هواتف وحسابات وأرقام هوية، إلا الأرقام الرسمية المسموحة (طوارئ وخطوط الجهات)،
    ودون «[رقم هاتف محذوف]» وما يدل عليه (r5 B9)."""
    from marsad.observatory import privacy, public_out

    return public_out._drop_gone(privacy.scrub(t, public_out.allowed_numbers(db, t)))


def approve_summary(db: Session, actor: User, e: CrisisEvent, privacy_ok: bool = False) -> CrisisEvent:
    """«ما نعرفه» و«ما لم يُتحقق منه بعد» للصفحة العامة: يعتمدهما محرّر كسطر آخر، وتُحفظ نسخة المعتمد وحدها."""
    from marsad.observatory import privacy

    known, unknown = (e.known or "").strip(), (e.unknown or "").strip()
    if not known and not unknown:
        raise CrisisError("اكتب «ما نعرفه» أو «ما لم يُتحقق منه بعد» أولًا.")
    if (privacy.scan(known) or privacy.scan(unknown)) and not privacy_ok:
        raise CrisisError(privacy.CHECK_MSG)
    e.public_summary = {"known": public_text(db, known), "unknown": public_text(db, unknown), "by": actor.id, "at": utcnow().isoformat()}
    e.updated_at = utcnow()
    db.flush()
    record(db, actor, "crisis.summary_approve", "crisis", str(e.id), None, {"known": bool(known), "unknown": bool(unknown)})
    return e


def withdraw_summary(db: Session, actor: User, e: CrisisEvent) -> CrisisEvent:
    e.public_summary = None
    db.flush()
    record(db, actor, "crisis.summary_withdraw", "crisis", str(e.id), None, None)
    return e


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
           "created": date_ar(e.created_at.astimezone(tz)), "updated_at": e.updated_at.isoformat(),
           "rules": {**{"keywords": [], "places": [], "since": ""}, **(e.rules or {})}}
    links = list(db.scalars(select(CrisisLink).where(CrisisLink.event_id == e.id).order_by(CrisisLink.id.desc())))
    out["counts"] = {k: sum(1 for x in links if x.kind == k) for k in LINK_KINDS}
    if full:
        out["links"] = [_link_view(db, x) for x in links]
        entries = db.scalars(select(CrisisEntry).where(CrisisEntry.event_id == e.id).order_by(CrisisEntry.id.desc()))
        out["entries"] = [{"id": x.id, "text": x.text, "status": x.status,
                           "at": x.created_at.astimezone(tz).strftime("%H:%M"), "date": date_ar(x.created_at.astimezone(tz)),
                           **({"suspects": entry_suspects(x.text)} if x.status == "draft" else {})}
                          for x in entries]
    ps = e.public_summary or {}
    out["summary"] = {"approved": bool(ps), "known": ps.get("known", ""), "unknown": ps.get("unknown", ""),
                      "stale": bool(ps) and (ps.get("known", "") != public_text(db, (e.known or "").strip())
                                             or ps.get("unknown", "") != public_text(db, (e.unknown or "").strip())),
                      "suspects": entry_suspects((e.known or "") + "\n" + (e.unknown or ""))}
    return out


def public_html(db: Session, e: CrisisEvent, tz, org: str = "") -> str:
    """الصفحة المتجددة: «ما نعرفه» و«ما لم يُتحقق منه بعد» كما اعتمدهما محرّر، ثم السطور المعتمدة، و«آخر تحديث»،
    وتتجدد كل دقيقتين دون JavaScript، بتوقيت غرفة الأخبار (r5 B9)."""
    from html import escape

    from marsad.core.arabic import tz_ar
    from marsad.core.public_page import shell

    rows = db.scalars(select(CrisisEntry).where(CrisisEntry.event_id == e.id, CrisisEntry.status == "approved")
                      .order_by(CrisisEntry.approved_at.desc()).limit(200)).all()
    items = "".join(f"<li><time>{escape(date_ar(x.approved_at.astimezone(tz)))} {x.approved_at.astimezone(tz):%H:%M}</time>"
                    f"<p>{escape(public_text(db, x.text))}</p></li>" for x in rows) or "<li><p>لا تحديثات معتمدة بعد.</p></li>"
    ps = e.public_summary or {}
    summary = ""
    if ps.get("known"):
        summary += "<h2>ما نعرفه</h2>" + "".join(f"<p>{escape(t)}</p>" for t in ps["known"].split("\n") if t.strip())
    if ps.get("unknown"):
        summary += "<h2>ما لم يُتحقق منه بعد</h2>" + "".join(f"<p>{escape(t)}</p>" for t in ps["unknown"].split("\n") if t.strip())
    closed = e.status == "closed"
    state = "<p class=mu>انتهت متابعة هذا الحدث.</p>" if closed else "<p class=mu>صفحة متجددة: كل سطر هنا راجعه محرّر قبل نشره.</p>"
    stamps = [x.approved_at for x in rows if x.approved_at]
    if ps.get("at"):
        from datetime import datetime

        try:
            stamps.append(datetime.fromisoformat(ps["at"]))
        except ValueError:
            pass
    last = max(stamps) if stamps else None
    zone = tz_ar(str(tz))
    upd = (f"<p class=mu>آخر تحديث: {date_ar(last.astimezone(tz))} الساعة {last.astimezone(tz):%H:%M} بتوقيت {escape(zone)}</p>"
           if last else f"<p class=mu>الأوقات بتوقيت {escape(zone)}</p>")
    body = f"<h1>{escape(e.title)}</h1>{state}{upd}{summary}<h2>آخر ما اعتمدناه</h2><ul class=l>{items}</ul>"
    return shell(db, e.title, body, refresh=None if closed else 120)


def handover(db: Session, user: User, e: CrisisEvent, tz) -> str:
    """نص تسليم المناوبة: الملخص، وما لم يُتحقق منه بعد، والشائعات المفتوحة، وما فعلتُه اليوم في هذا الحدث."""
    v = view(db, e, tz)
    open_claims = [x for x in v["links"] if x["kind"] == "claim" and x["extra"] in ("جديدة", "قيد التحقق", "")]
    from marsad.core.arabic import tz_ar

    lines = [f"تسليم مناوبة — {e.title} ({date_ar(utcnow().astimezone(tz))} {utcnow().astimezone(tz):%H:%M} بتوقيت {tz_ar(str(tz))})", "",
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
