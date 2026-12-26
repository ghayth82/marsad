"""«حق الرد»: تذكير حين يكون الحكم «خطأ» أو «مفبرك» أو «مضلل» وصاحب الادّعاء معروف بالاسم، ولم يُسجَّل تواصل معه.

يظهر على البطاقة، ويصير تنبيهًا آليًا في بند «حق الرد» من قائمة «قبل النشر». سجل التواصل نفسه هو «التواصل مع
صاحب الادّعاء» الموجود في معايير النشر (IFCN)، فلا سجل ثانٍ.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.models.claims import Claim

LABELS = ("مفبرك", "خطأ", "مضلل")
MESSAGE = "لم يُسجَّل تواصل مع صاحب الادّعاء. حق الرد: اتصل به أو راسله، وسجّل رده أو امتناعه في «معايير النشر ← التواصل مع صاحب الادّعاء»."


def _current(c: Claim):
    for st in ("approved", "proposed"):
        v = next((v for v in reversed(c.verdicts) if v.status == st), None)
        if v is not None:
            return v
    return None


def status(db: Session, c: Claim) -> dict:
    from marsad.deskx import election

    v = _current(c)
    speaker = (c.speaker or "").strip()
    linked = election.speaker_of(db, c)
    if linked and not speaker:
        speaker = linked["name"]
    contact = (c.meta or {}).get("claimant_contact") or {}
    recorded = bool(contact.get("result") or contact.get("skip") or contact.get("date"))
    needed = bool(v and v.label in LABELS and speaker)
    return {"needed": needed and not recorded, "applies": needed, "recorded": recorded, "speaker": speaker,
            "label": v.label if v else "", "message": MESSAGE if needed and not recorded else "", "contact": contact}


def pending(db: Session, limit: int = 100) -> list[dict]:
    """الشائعات المفتوحة أو المحكومة التي تحتاج تواصلًا لم يُسجَّل (للمحرّر)."""
    out = []
    rows = db.scalars(select(Claim).where(Claim.speaker != "", Claim.status.in_(["investigating", "proposed", "verdict", "assigned"]))
                      .order_by(Claim.id.desc()).limit(1000)).all()
    for c in rows:
        s = status(db, c)
        if s["needed"]:
            out.append({"id": c.id, "text": c.text[:200], "speaker": s["speaker"], "label": s["label"], "link": f"/claims/{c.id}"})
        if len(out) >= limit:
            break
    return out


def prepublish_hints(db: Session, kind: str, tid: int, existing: list[dict] | None = None) -> list[dict]:
    """تنبيهات أدوات المكتب في قائمة «قبل النشر»: حق الرد، والحدث الجاري (إعداد «كارثة»)، والمراجعة القانونية."""
    if kind != "claim":
        return []
    c = db.get(Claim, tid)
    if c is None:
        return []
    out = []
    s = status(db, c)
    if s["needed"]:
        out.append({"item": "reply", "text": f"الحكم «{s['label']}» وصاحب الادّعاء معروف ({s['speaker']}): {MESSAGE}"})
    from marsad.deskx import crisis, legal

    if crisis.active_for_claim(db, c.id):
        out += [{"item": k, "text": t} for k, t in crisis.DISASTER_HINTS]
    defam = any(h.get("item") == "defamation" for h in existing or [])
    if legal.defamation_review_needed(db, c.id, defam):
        out.append({"item": "defamation", "text": "النص يتهم شخصًا أو جهة: يمكنك طلب «مراجعة محامٍ» من «المخاطر القانونية» على بطاقة الشائعة قبل النشر (اختياري)."})
    held = legal.is_held(db, claim_id=c.id)
    if held:
        out.append({"item": "defamation", "text": "على هذه الشائعة «حفظ قانوني» مفتوح: راجع سجل المخاطر القانونية قبل النشر."})
    return out
