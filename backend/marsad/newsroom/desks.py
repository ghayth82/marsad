"""«المكاتب» (N13) لغرف الأخبار متعددة المكاتب واللغات.

المكتب: اسم، لغة، أعضاء، معتمدون، ومهل خاصة (اختيارية). الشائعة تتبع مكتبًا يحدده المحرّر يدويًا، وإلا يُستنتج
من لغتها أو موضوعها حسب قواعد المكتب. اللوحة و«يحتاج قرارك» ومكتب الاعتماد تُصفّى بـ«مكاتبي». الرؤية تبقى للمؤسسة كلها.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.models import User
from marsad.models.claims import Claim
from marsad.models.newsroom import Desk, DeskMember
from marsad.newsroom.common import NewsroomError, claim_lang, names
from marsad.text import clean_input

PRIORITIES = ("urgent", "high", "normal")


def view(db: Session, d: Desk) -> dict:
    ms = db.scalars(select(DeskMember).where(DeskMember.desk_id == d.id)).all()
    who = names(db, {m.user_id for m in ms})
    return {"id": d.id, "name": d.name, "lang": d.lang, "rules": d.rules or {}, "sla": d.sla or {},
            "members": [{"user_id": m.user_id, "name": who.get(m.user_id, ""), "approver": m.approver} for m in ms]}


def all_desks(db: Session) -> list[Desk]:
    return list(db.scalars(select(Desk).order_by(Desk.name)))


def save(db: Session, actor: User, body: dict, d: Desk | None = None) -> Desk:
    name = clean_input(str(body.get("name", "")))[:120].strip()
    if len(name) < 2:
        raise NewsroomError("اكتب اسم المكتب.")
    lang = body.get("lang") if body.get("lang") in ("ar", "en", "") else ""
    sla = {}
    for k in PRIORITIES:
        v = (body.get("sla") or {}).get(k)
        if v not in (None, ""):
            v = float(v)
            if not 0.25 <= v <= 24 * 30:
                raise NewsroomError("المهلة بين ربع ساعة وثلاثين يومًا.")
            sla[k] = v
    if d is None:
        d = Desk()
        db.add(d)
    d.name, d.lang, d.sla = name, lang, sla
    d.rules = {"topics": [str(x)[:60] for x in ((body.get("rules") or {}).get("topics") or [])][:20]}
    db.flush()
    members = body.get("members")
    if members is not None:
        for m in db.scalars(select(DeskMember).where(DeskMember.desk_id == d.id)).all():
            db.delete(m)
        db.flush()
        for m in members[:200]:
            if db.get(User, int(m.get("user_id") or 0)):
                db.add(DeskMember(desk_id=d.id, user_id=int(m["user_id"]), approver=bool(m.get("approver"))))
    record(db, actor, "desk.save", "desk", str(d.id), None, {"name": d.name})
    db.flush()
    return d


def desk_of(db: Session, c: Claim, desks: list[Desk] | None = None) -> int | None:
    did = (c.meta or {}).get("desk_id")
    if did:
        return int(did)
    desks = all_desks(db) if desks is None else desks
    if not desks:
        return None
    lang = claim_lang(c)
    topical = [d for d in desks if (d.rules or {}).get("topics")]
    if topical:
        from marsad.analytics.topics import claim_topic

        t = claim_topic(db, c.id, c.text, c.tags)
        for d in topical:
            if t in d.rules["topics"] and (not d.lang or d.lang == lang):
                return d.id
    for d in desks:
        if d.lang and d.lang == lang:
            return d.id
    return None


def set_claim_desk(db: Session, actor: User, c: Claim, desk_id: int | None) -> None:
    if desk_id and db.get(Desk, desk_id) is None:
        raise NewsroomError("المكتب غير موجود")
    before = (c.meta or {}).get("desk_id")
    meta = dict(c.meta or {})
    if desk_id:
        meta["desk_id"] = int(desk_id)
    else:
        meta.pop("desk_id", None)
    c.meta = meta
    record(db, actor, "desk.claim", "claim", str(c.id), {"desk_id": before}, {"desk_id": desk_id})


def my_desks(db: Session, user: User) -> set[int]:
    return set(db.scalars(select(DeskMember.desk_id).where(DeskMember.user_id == user.id)))


def sla_for(db: Session, c: Claim) -> dict | None:
    did = desk_of(db, c)
    d = db.get(Desk, did) if did else None
    return (d.sla or None) if d else None
