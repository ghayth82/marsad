"""لوحة المحرّر (N9): إسناد وأولوية من البطاقة نفسها، حمل كل شخص، فلاتر (المكتب، اللغة، الأولوية)، وإجراءات جماعية.
والشائعات المُسندة لحساب موقوف تظهر «مُسند لحساب موقوف» (B4)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.models import User
from marsad.models.claims import Claim
from marsad.newsroom import desks as desks_mod
from marsad.newsroom.common import NewsroomError, claim_lang
from marsad.org import workflow
from marsad.rbac.service import effective_permissions


def board(db: Session, user: User, desk: str = "", lang: str = "", priority: str = "") -> dict:
    users = {u.id: u for u in db.scalars(select(User)).all()}
    names = {i: u.full_name for i, u in users.items()}
    ds = desks_mod.all_desks(db)
    mine = desks_mod.my_desks(db, user) if desk == "mine" else set()
    rows = db.scalars(select(Claim).where(Claim.status.in_(workflow.OPEN))
                      .order_by(Claim.due_at.is_(None), Claim.due_at, Claim.id.desc()).limit(500)).all()
    cols = {s: [] for s in workflow.OPEN}
    load: dict[int, dict] = {}
    for c in rows:
        did = desks_mod.desk_of(db, c, ds)
        lg = claim_lang(c)
        if desk == "mine" and did not in mine:
            continue
        if desk not in ("", "mine") and str(did or "") != desk:
            continue
        if lang and lg != lang:
            continue
        if priority and c.priority != priority:
            continue
        v = workflow.view(c, names)
        a = users.get(c.assignee_id) if c.assignee_id else None
        v.update({"desk_id": did, "lang": lg, "orphaned": bool(a and not a.is_active)})
        cols[c.status].append(v)
        if a is not None:
            row = load.setdefault(a.id, {"user_id": a.id, "name": a.full_name or a.email, "active": a.is_active,
                                         "open": 0, "overdue": 0, "urgent": 0})
            row["open"] += 1
            row["overdue"] += v["overdue"]
            row["urgent"] += c.priority == "urgent"
    from marsad.newsroom import shifts

    duty = {u.id for u in shifts.on_duty(db)}
    for r in load.values():
        r["on_duty"] = r["user_id"] in duty
    people = [{"id": u.id, "name": u.full_name or u.email} for u in users.values()
              if u.is_active and {"claims.create", "verdicts.propose"} & effective_permissions(u)]
    perms = effective_permissions(user)
    return {"columns": [{"key": k, "title": workflow.STATES[k], "claims": v} for k, v in cols.items()],
            "sla": workflow.sla(db), "priorities": workflow.PRIORITIES, "load": sorted(load.values(), key=lambda r: r["name"]),
            "people": sorted(people, key=lambda p: p["name"]), "desks": [{"id": d.id, "name": d.name, "lang": d.lang} for d in ds],
            "on_duty": [{"id": i, "name": names.get(i, "")} for i in duty],
            "can_assign": "verdicts.approve" in perms, "can_sla": bool({"verdicts.approve", "system.manage"} & perms)}


def bulk(db: Session, actor: User, ids: list[int], action: str, value=None, reason: str = "") -> dict:
    """إجراء واحد على عدة شائعات: أسند إلى… / أولوية / ارفض بسبب / مكتب. كل واحدة تُسجَّل في السجل وحدها."""
    if not ids:
        raise NewsroomError("اختر شائعة واحدة على الأقل.")
    if len(ids) > 200:
        raise NewsroomError("مئتا شائعة على الأكثر في المرة الواحدة.")
    perms = effective_permissions(actor)
    if "verdicts.approve" not in perms:
        raise NewsroomError("الإجراءات الجماعية للمحرّر.")
    who = None
    if action == "assign" and value:
        who = db.get(User, int(value))
        if who is None or not who.is_active:
            raise NewsroomError("اختر زميلًا نشطًا.")
    done, failed = [], []
    for cid in ids:
        c = db.get(Claim, int(cid))
        if c is None:
            failed.append({"id": cid, "error": "غير موجود"})
            continue
        try:
            if action == "assign":
                if who is None:
                    raise workflow.WorkflowError("اختر من تُسند إليه.")
                workflow.assign(db, actor, c, who)
            elif action == "priority":
                workflow.assign(db, actor, c, None, str(value))
            elif action == "dismiss":
                workflow.dismiss(db, actor, c, reason)
            elif action == "desk":
                desks_mod.set_claim_desk(db, actor, c, int(value) if value else None)
            else:
                raise NewsroomError("إجراء غير معروف")
            done.append(c.id)
        except (workflow.WorkflowError, NewsroomError, ValueError) as e:
            failed.append({"id": c.id, "error": str(e)})
    return {"done": done, "failed": failed}
