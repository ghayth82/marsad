"""إيقاف موظف دون أن يضيع عمله (B4)، ودعوة فريق دفعة واحدة (N17).

قبل الإيقاف: قائمة بما بقي مفتوحًا عنده (شائعات مُسندة، اقتراحات تنتظر، تحقيقات هو عضو فيها، مسودات قصص،
رموز وصول أنشأها) مع «انقلها إلى…» شخص واحد أو إعادتها إلى «جديد». بعد الإيقاف تظهر أي شائعة بقيت مُسندة إليه
في اللوحة «مُسند لحساب موقوف»، وفي «يحتاج قرارك».

ملاحظة صادقة: خزنة جهات الاتصال المشفّرة لصاحبها؛ لا تُنقل إلى غيره ولا يقرؤها المدير.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.models import User
from marsad.models.claims import Claim, Verdict
from marsad.newsroom.common import NewsroomError

OPEN = ("new", "assigned", "investigating", "proposed")
VAULT_NOTE = ("خزنة جهات الاتصال المشفّرة لصاحبها وحده: لا تُنقل إلى زميل ولا يقرؤها المدير. "
              "اطلب منه قبل المغادرة أن يشارك ما يلزم العمل مع زميل من «جهات الاتصال ← شارك».")


def open_work(db: Session, user: User) -> dict:
    from marsad.models.cases import Case, CaseMember, Draft
    from marsad.models.desk import Contact
    from marsad.models.org import ApiToken

    claims = db.scalars(select(Claim).where(Claim.assignee_id == user.id, Claim.status.in_(OPEN))
                        .order_by(Claim.due_at.is_(None), Claim.due_at)).all()
    props = db.scalars(select(Verdict).where(Verdict.author_id == user.id, Verdict.status == "proposed")).all()
    cases = db.execute(select(Case.id, Case.title, CaseMember.access).join(CaseMember, CaseMember.case_id == Case.id)
                       .where(CaseMember.user_id == user.id, Case.status == "open")).all()
    drafts = db.scalars(select(Draft).where(Draft.author_id == user.id, Draft.status != "approved")).all()
    tokens = db.scalars(select(ApiToken).where(ApiToken.created_by == user.id, ApiToken.revoked_at.is_(None))).all()
    contacts = db.scalar(select(func.count(Contact.id)).where(Contact.owner_id == user.id)) or 0
    return {
        "user": {"id": user.id, "name": user.full_name or user.email, "active": user.is_active},
        "claims": [{"id": c.id, "text": c.text[:200], "priority": c.priority, "status": c.status,
                    "due_at": c.due_at.isoformat() if c.due_at else None, "link": f"/claims/{c.id}"} for c in claims],
        "proposals": [{"claim_id": v.claim_id, "label": v.label, "link": f"/claims/{v.claim_id}"} for v in props],
        "cases": [{"id": i, "title": t, "access": a, "link": f"/cases/{i}"} for i, t, a in cases],
        "drafts": [{"id": d.id, "title": d.title, "case_id": d.case_id} for d in drafts],
        "tokens": [{"id": t.id, "name": t.name, "prefix": t.prefix} for t in tokens],
        "contacts": contacts, "vault_note": VAULT_NOTE,
        "total": len(claims) + len(props) + len(cases) + len(drafts) + len(tokens),
    }


def hand_over(db: Session, actor: User, user: User, to: User | None, *, release_cases: bool = False,
              revoke_tokens: bool = False) -> dict:
    """ينقل الشائعات المفتوحة إلى زميل (أو يعيدها «جديد» دون إسناد)، ويخرجه من التحقيقات ويلغي رموزه إن طُلب."""
    from marsad.models.cases import Case, CaseMember
    from marsad.models.org import ApiToken
    from marsad.org import workflow

    if to is not None and (to.id == user.id or not to.is_active):
        raise NewsroomError("اختر زميلًا نشطًا غير صاحب الحساب.")
    moved = 0
    for c in db.scalars(select(Claim).where(Claim.assignee_id == user.id, Claim.status.in_(OPEN))).all():
        if to is not None:
            workflow.assign(db, actor, c, to)
        else:
            before = c.status
            c.assignee_id, c.assigned_at, c.due_at = None, None, None
            if c.status in ("assigned", "investigating"):
                c.status = "new"
            record(db, actor, "workflow.unassign", "claim", str(c.id), {"assignee_id": user.id, "status": before},
                   {"assignee_id": None, "status": c.status, "reason": "offboarding"})
        moved += 1
    released = 0
    if release_cases:
        for m in db.scalars(select(CaseMember).where(CaseMember.user_id == user.id)).all():
            case = db.get(Case, m.case_id)
            if case is not None and case.owner_id == user.id:
                if to is None:
                    continue  # صاحب التحقيق لا يُخرج دون من يتسلّمه
                case.owner_id = to.id
                if not db.scalar(select(CaseMember).where(CaseMember.case_id == case.id, CaseMember.user_id == to.id)):
                    db.add(CaseMember(case_id=case.id, user_id=to.id, access="owner", added_by=actor.id))
            db.delete(m)
            released += 1
    revoked = 0
    if revoke_tokens:
        for t in db.scalars(select(ApiToken).where(ApiToken.created_by == user.id, ApiToken.revoked_at.is_(None))).all():
            t.revoked_at = utcnow()
            revoked += 1
    record(db, actor, "user.offboard", "user", str(user.id), None,
           {"to": to.id if to else None, "claims": moved, "cases": released, "tokens": revoked})
    return {"claims": moved, "cases": released, "tokens": revoked}


def orphaned(db: Session) -> list[dict]:
    """شائعات مفتوحة مُسندة لحساب موقوف: لا يستطيع أحد العمل عليها ما لم تُنقل."""
    rows = db.execute(select(Claim.id, Claim.text, Claim.priority, Claim.due_at, User.full_name)
                      .join(User, User.id == Claim.assignee_id)
                      .where(User.is_active.is_(False), Claim.status.in_(OPEN)).order_by(Claim.id)).all()
    return [{"id": i, "text": (t or "")[:200], "link": f"/claims/{i}", "assignee": n or "", "priority": p,
             "due_at": d.isoformat() if d else None} for i, t, p, d, n in rows]


# ---------- دعوة فريق ----------

def parse_team(text: str, roles: set[str]) -> tuple[list[dict], list[str]]:
    """سطر لكل شخص: الاسم، البريد، الدور (بفاصلة أو فاصلة منقوطة أو مسافة جدولة). الدور بالعربية أو بمفتاحه."""
    import re

    from marsad.rbac.permissions import BUILTIN_ROLES

    ar = {r["name_ar"]: r["key"] for r in BUILTIN_ROLES}
    ar.update({"صحفي": "journalist", "محرر": "editor", "محرّر": "editor", "مدير": "admin", "باحث": "researcher",
               "متدرب": "trainee", "متدرّب": "trainee", "مدرس": "teacher", "مدرّس": "teacher"})
    out, errors = [], []
    for n, line in enumerate((text or "").splitlines(), 1):
        if not line.strip():
            continue
        parts = [p.strip() for p in re.split(r"[,;\t،؛]", line) if p.strip()]
        email = next((p for p in parts if "@" in p), "")
        if not email:
            errors.append(f"السطر {n}: لا بريد فيه")
            continue
        rest = [p for p in parts if p != email]
        role = next((ar.get(p, p) for p in rest if ar.get(p, p) in roles), "journalist")
        name = next((p for p in rest if ar.get(p, p) not in roles), "")
        out.append({"line": n, "email": email.lower(), "full_name": name[:200], "role": role})
    return out, errors
