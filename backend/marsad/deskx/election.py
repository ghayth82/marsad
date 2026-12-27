"""مكتب الانتخابات: صاحب الادّعاء مربوط بكيان (مرشح، نائب، وزير...) بدائرته وقائمته، وصفحة داخلية لكل متحدث.

قاعدة ثابتة: سجل داخلي للفريق فقط. لا لوحة نتائج علنية لمتحدث، ولا عدّاد «كم كذب» لمرشح، ولا ترتيب للمرشحين.
النشرة الأسبوعية «ادّعاءات الحملات هذا الأسبوع» تبدأ بالحقيقة ولا تعدّ الأحكام لكل مرشح.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.core.arabic import date_ar
from marsad.db import utcnow
from marsad.models import User
from marsad.models.analysis import Entity
from marsad.models.claims import Claim
from marsad.models.deskx import SpeakerLink, SpeakerProfile
from marsad.rbac.service import get_setting, set_setting
from marsad.text import clean_input

ROLES = ["مرشح", "مرشحة", "نائب", "نائبة", "وزير", "وزيرة", "مسؤول", "حزب", "قائمة", "أخرى"]
SEASON_KEY = "election.season"
IEC = {"name": "الهيئة المستقلة للانتخاب", "website": "https://iec.jo", "kind": "official", "country": "الأردن"}
INTERNAL = "سجل داخلي للفريق: لا يُنشر، ولا يُستعمل لترتيب المرشحين أو عدّ أحكامهم علنًا."


class ElectionError(ValueError):
    pass


def _entity(db: Session, entity_id: int | None, name: str) -> Entity:
    if entity_id:
        e = db.get(Entity, entity_id)
        if e is None:
            raise ElectionError("الاسم غير موجود في الأسماء المرصودة.")
        return e
    n = " ".join(clean_input(name or "").split())[:300]
    if len(n) < 2:
        raise ElectionError("اكتب اسم المتحدث أو اختره من الأسماء المرصودة.")
    from marsad.analysis.core import entity_norm

    norm = entity_norm(n)
    e = db.scalars(select(Entity).where(Entity.norm == norm, Entity.kind.in_(["person", "org"]))).first()
    if e is None:
        e = Entity(name=n, norm=norm, kind="person", aliases=[], is_public=True)
        db.add(e)
        db.flush()
    return e


def profile(db: Session, e: Entity) -> dict:
    p = db.scalar(select(SpeakerProfile).where(SpeakerProfile.entity_id == e.id))
    return {"entity_id": e.id, "name": e.name, "role": p.role if p else "", "district": p.district if p else "",
            "list_name": p.list_name if p else "", "note": p.note if p else ""}


def save_profile(db: Session, actor: User, e: Entity, role: str = "", district: str = "", list_name: str = "", note: str = "") -> dict:
    if role and role not in ROLES:
        raise ElectionError("اختر الصفة من القائمة.")
    p = db.scalar(select(SpeakerProfile).where(SpeakerProfile.entity_id == e.id))
    if p is None:
        p = SpeakerProfile(entity_id=e.id)
        db.add(p)
    p.role, p.district, p.list_name = role, clean_input(district)[:200], clean_input(list_name)[:200]
    p.note, p.updated_at = clean_input(note)[:2000], utcnow()
    db.flush()
    record(db, actor, "election.profile", "entity", str(e.id), None, {"role": role, "district": p.district})
    return profile(db, e)


def link(db: Session, actor: User, c: Claim, entity_id: int | None = None, name: str = "") -> dict:
    e = _entity(db, entity_id, name or c.speaker)
    ln = db.scalar(select(SpeakerLink).where(SpeakerLink.claim_id == c.id))
    before = ln.entity_id if ln else None
    if ln is None:
        ln = SpeakerLink(claim_id=c.id, entity_id=e.id, created_by=actor.id)
        db.add(ln)
    else:
        ln.entity_id = e.id
    if not (c.speaker or "").strip():
        c.speaker = e.name
    db.flush()
    record(db, actor, "election.link", "claim", str(c.id), {"entity_id": before}, {"entity_id": e.id})
    return speaker_of(db, c)


def unlink(db: Session, actor: User, c: Claim) -> None:
    ln = db.scalar(select(SpeakerLink).where(SpeakerLink.claim_id == c.id))
    if ln is not None:
        record(db, actor, "election.unlink", "claim", str(c.id), {"entity_id": ln.entity_id}, None)
        db.delete(ln)
        db.flush()


def speaker_of(db: Session, c: Claim) -> dict | None:
    ln = db.scalar(select(SpeakerLink).where(SpeakerLink.claim_id == c.id))
    if ln is None:
        return None
    e = db.get(Entity, ln.entity_id)
    return profile(db, e) if e else None


def suggestions(db: Session, c: Claim, limit: int = 5) -> list[dict]:
    """كيانات قريبة من اسم القائل المكتوب في الشائعة (للربط بضغطة)."""
    from marsad.analysis.core import entity_norm

    sp = entity_norm(c.speaker or "")
    if len(sp) < 2:
        return []
    rows = db.scalars(select(Entity).where(Entity.kind.in_(["person", "org"])).limit(5000)).all()
    out = []
    for e in rows:
        names = [e.norm] + [entity_norm(a) for a in (e.aliases or [])]
        if any(n and (n == sp or n in sp or sp in n) for n in names):
            out.append({"entity_id": e.id, "name": e.name})
    return out[:limit]


def _approved(c: Claim):
    return next((v for v in reversed(c.verdicts) if v.status == "approved"), None)


def speaker_page(db: Session, e: Entity, tz) -> dict:
    """صفحة داخلية: الشائعات المنسوبة إلى المتحدث وأحكامها، الأحدث أولًا. دون نسب ولا ترتيب."""
    ids = list(db.scalars(select(SpeakerLink.claim_id).where(SpeakerLink.entity_id == e.id)))
    claims = db.scalars(select(Claim).where(Claim.id.in_(ids or [-1])).order_by(Claim.created_at.desc())).all()
    rows = []
    for c in claims:
        v = _approved(c)
        rows.append({"id": c.id, "text": c.text[:400], "status": c.status, "verdict": v.label if v else "",
                     "date": date_ar(c.created_at.astimezone(tz)), "link": f"/claims/{c.id}"})
    return {**profile(db, e), "claims": rows, "internal": INTERNAL}


def speakers(db: Session, q: str = "") -> list[dict]:
    rows = db.execute(select(Entity, SpeakerProfile).join(SpeakerLink, SpeakerLink.entity_id == Entity.id)
                      .outerjoin(SpeakerProfile, SpeakerProfile.entity_id == Entity.id)).all()  # التكرار يُزال بـ seen: DISTINCT على عمود JSON يرفضه PostgreSQL
    seen, out = set(), []
    from marsad.analysis.core import entity_norm

    n = entity_norm(q) if q.strip() else ""
    for e, p in rows:
        if e.id in seen or (n and n not in e.norm):
            continue
        seen.add(e.id)
        out.append({"entity_id": e.id, "name": e.name, "role": p.role if p else "", "district": p.district if p else "",
                    "list_name": p.list_name if p else ""})
    # الأسماء بالحروف لا بعدد الأحكام: لا ترتيب يوحي بلوحة نتائج
    return sorted(out, key=lambda x: x["name"])


# ---------- الموسم الانتخابي ----------

def season(db: Session) -> dict:
    s = get_setting(db, SEASON_KEY, {}) or {}
    out = {"name": s.get("name", ""), "election_day": s.get("election_day", ""), "silence_from": s.get("silence_from", ""), "active": False}
    try:
        today = utcnow().date()
        eday = date.fromisoformat(out["election_day"]) if out["election_day"] else None
        sil = date.fromisoformat(out["silence_from"]) if out["silence_from"] else (eday - timedelta(days=1) if eday else None)
    except ValueError:
        return out
    if eday:
        out["active"] = today <= eday + timedelta(days=7)
        out["days_left"] = (eday - today).days
        out["election_day_ar"] = date_ar(eday)
    if sil:
        out["silence_from"] = sil.isoformat()
        out["silence_ar"] = date_ar(sil)
        out["in_silence"] = sil <= today <= (eday or sil)
    return out


def save_season(db: Session, actor: User, name: str, election_day: str, silence_from: str = "") -> dict:
    for v in (election_day, silence_from):
        if v:
            try:
                date.fromisoformat(v)
            except ValueError:
                raise ElectionError("التاريخ غير صحيح.") from None
    if election_day and silence_from and silence_from > election_day:
        raise ElectionError("فترة الصمت الانتخابي تبدأ قبل يوم الاقتراع.")
    set_setting(db, SEASON_KEY, {"name": clean_input(name)[:120] or "الانتخابات", "election_day": election_day, "silence_from": silence_from}, actor)
    _ensure_season_rule(db, name or "الانتخابات", election_day, silence_from)
    db.flush()
    return season(db)


def _ensure_season_rule(db: Session, name: str, eday: str, sil: str) -> None:
    """قاعدة «انتخابات» في التحذير الموسمي بتاريخ الموسم (من شهر قبل الاقتراع إلى أسبوع بعده)."""
    from marsad.models.observatory import SeasonRule

    if not eday:
        return
    d = date.fromisoformat(eday)
    rng = {"from": (d - timedelta(days=30)).isoformat(), "to": (d + timedelta(days=7)).isoformat()}
    r = db.scalar(select(SeasonRule).where(SeasonRule.seeded == "election"))
    kws = ["الانتخابات", "الاقتراع", "مرشح", "القوائم الانتخابية", "الهيئة المستقلة للانتخاب", "شراء الأصوات", "الصمت الانتخابي",
           "نتائج الانتخابات", "فرز الأصوات"]
    if r is None:
        db.add(SeasonRule(name=name[:120], window={"type": "dates", "ranges": [rng]}, topics=["السياسة"], keywords=kws, seeded="election"))
    else:
        r.window = {"type": "dates", "ranges": [rng]}
        r.name = name[:120]


def add_iec(db: Session, actor: User) -> dict:
    """الهيئة المستقلة للانتخاب جهةً رسمية في المصادر (مرة واحدة)."""
    from marsad.models.monitoring import Outlet
    from marsad.newsroom import country

    body = IEC if country.code(db) == "jo" else {**country.electoral_body(db), "kind": "official"}  # هيئة بلد غرفة الأخبار (K5 N11)
    if not body.get("name"):
        raise ElectionError("اكتب اسم هيئة الانتخابات في «الإدارة ← غرفة الأخبار ← بلد غرفة الأخبار» أولًا.")
    o = db.scalars(select(Outlet).where(Outlet.website.in_(["https://iec.jo", "https://www.iec.jo", "iec.jo"]) if body is IEC
                                        else Outlet.name == body["name"])).first()
    created = False
    if o is None:
        o = Outlet(name=body["name"], kind="official", country=body["country"], website=body.get("website", ""), tags=["انتخابات"])
        db.add(o)
        db.flush()
        created = True
        record(db, actor, "election.iec", "outlet", str(o.id), None, {"name": o.name})
    return {"outlet_id": o.id, "created": created, "name": o.name}


def debate_session(db: Session, actor: User, title: str, speaker: str = "", entity_id: int | None = None):
    """جلسة مباشرة بقالب «مناظرة/مؤتمر»: كل شائعة تُسجَّل منها تحمل اسم المتحدث وربطه."""
    from marsad import livesession

    e = _entity(db, entity_id, speaker) if (entity_id or speaker.strip()) else None
    s = livesession.create(db, actor, title or "مناظرة", "mic")
    s.meta = {**(s.meta or {}), "template": "debate", **({"speaker": e.name, "speaker_entity_id": e.id} if e else {})}
    db.flush()
    return s


def after_live_claim(db: Session, actor: User, s, c: Claim) -> None:
    """يُستدعى بعد تسجيل شائعة من جلسة مباشرة: إن كانت الجلسة بقالب المناظرة يُربط المتحدث."""
    eid = (s.meta or {}).get("speaker_entity_id")
    if eid and db.get(Entity, eid) is not None and db.scalar(select(SpeakerLink.id).where(SpeakerLink.claim_id == c.id)) is None:
        db.add(SpeakerLink(claim_id=c.id, entity_id=eid, created_by=actor.id))
        db.flush()


def weekly(db: Session, tz, days: int = 7) -> dict:
    """«ادّعاءات الحملات هذا الأسبوع»: الحكم والحقيقة أولًا لكل شائعة، دون عدّ أحكام لكل مرشح."""
    from marsad.observatory import privacy

    since = utcnow() - timedelta(days=days)
    ids = list(db.scalars(select(SpeakerLink.claim_id)))
    rows = db.scalars(select(Claim).where(Claim.id.in_(ids or [-1]))).all()
    items = []
    for c in rows:
        v = _approved(c)
        if not v or not v.approved_at or v.approved_at < since:
            continue
        expl = privacy.scrub((v.explanation or "").strip())[:500]
        items.append({"claim_id": c.id, "label": v.label, "truth": expl, "claim": privacy.scrub(c.text)[:300],
                      "date": date_ar(v.approved_at.astimezone(tz))})
    items.sort(key=lambda x: x["claim_id"], reverse=True)
    lines = ["ادّعاءات الحملات هذا الأسبوع", ""]
    for x in items:
        lines += [f"• {x['truth'] or x['label']}", f"  ما تداوله: «{x['claim']}» — الحكم: {x['label']} ({x['date']})", ""]
    if not items:
        lines.append("لا أحكام معتمدة على ادّعاءات الحملات هذا الأسبوع.")
    return {"items": items, "text": "\n".join(lines).strip(), "note": "الحقيقة أولًا، ودون عدّ للأحكام لكل مرشح. يراجعها المحرّر قبل النشر."}


BALANCE_NOTE = "للمراجعة الذاتية، لا يُنشر: يعدّ ما سجّلناه وما حسمناه لكل قائمة أو حزب، دون أحكام ودون أسماء أشخاص."


def balance(db: Session, days: int | None = None) -> dict:
    """«توازن التغطية» (r5 #11، IFCN المبدأ 1): كم شائعة سُجّلت وكم حُسمت لكل قائمة أو حزب في الموسم، للمحرّرين وحدهم.
    لا تسميات أحكام ولا عدّ لكل مرشح، ولا يدخل في أي تصدير."""
    from collections import Counter

    s = season(db)
    start = None
    if days:
        start = utcnow() - timedelta(days=days)
    elif s.get("election_day"):
        try:
            start = datetime.combine(date.fromisoformat(s["election_day"]) - timedelta(days=90), datetime.min.time(), tzinfo=timezone.utc)
        except ValueError:
            start = None
    rows = db.execute(select(SpeakerLink.claim_id, SpeakerLink.entity_id)).all()
    reg, checked = Counter(), Counter()
    profiles = {p.entity_id: p for p in db.scalars(select(SpeakerProfile))}
    for cid, eid in rows:
        c = db.get(Claim, cid)
        if c is None or c.status in ("merged", "archived") or (start and c.created_at and _aw(c.created_at) < start):
            continue
        p = profiles.get(eid)
        e = db.get(Entity, eid)
        group = (p.list_name if p and p.list_name else "") or (e.name if e is not None and p is not None and p.role in ("حزب", "قائمة") else "")
        group = group or "دون قائمة أو حزب"
        reg[group] += 1
        if _approved(c) is not None:
            checked[group] += 1
    total = sum(reg.values())
    out = [{"group": g, "registered": n, "checked": checked.get(g, 0), "share": round(100 * n / total, 1) if total else 0.0}
           for g, n in reg.most_common()]
    top = out[0]["share"] if out else 0
    warn = (f"قائمة واحدة تأخذ {top}% من الشائعات المسجّلة. راجعوا: هل نرصد القوائم الأخرى بالقدر نفسه؟"
            if len(out) >= 2 and top >= 60 else "")
    return {"rows": out, "total": total, "since": start.isoformat() if start else None, "note": BALANCE_NOTE, "warning": warn,
            "season": s.get("name", "")}


def _aw(d):
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
