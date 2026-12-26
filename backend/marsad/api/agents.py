"""واجهات «ما يُسمح للمساعد» (اسمح / اسأل / امنع)، و«وكلاء التحقق»، و«خطة التحقق» على الشائعة (O2، 26 ديسمبر).

الأفكار مأخوذة من opencode (MIT) وأُعيد بناؤها بقواعد البرنامج: كل شيء يُفرض في الخادم، والقرار للصحفي.
"""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.agents import files, permissions as perm, plans, tools as T
from marsad.api.deps import current_user, read_upload, require
from marsad.audit import record
from marsad.db import get_db
from marsad.models import User
from marsad.models.agents import VerificationAgent, VerificationPlan
from marsad.models.claims import Claim
from marsad.rbac.service import has_permission

router = APIRouter(prefix="/api", tags=["assistant"])
manage = require("engines.manage")
work = require("claims.create")


def install(app) -> None:
    """طلب الإذن («اسأل») ورفضه («امنع») بشكل تفهمه الواجهة: بطاقة الطلب، أو رسالة واضحة."""

    async def _needs(request: Request, exc: perm.NeedsPermission):
        return JSONResponse({"detail": exc.request["message"], "permission_request": exc.request}, status_code=409)

    async def _denied(request: Request, exc: perm.Denied):
        return JSONResponse({"detail": str(exc), "permission_denied": {"action": exc.action, "resource": exc.resource}}, status_code=403)

    app.add_exception_handler(perm.NeedsPermission, _needs)
    app.add_exception_handler(perm.Denied, _denied)


def _fail(e: Exception, code: int = 422):
    raise HTTPException(code, str(e)) from None


# ---------- ما يُسمح له ----------

@router.get("/assistant/rules")
def get_rules(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {**perm.catalog(), "base": [perm.rule_view(r) for r in perm.BASE],
            "rules": [perm.rule_view(r) for r in perm.admin_rules(db)],
            "can_edit": has_permission(user, "engines.manage"), "can_lock": has_permission(user, "system.manage"),
            "tools": T.catalog()}


class RulesIn(BaseModel):
    rules: list[dict] = Field(default_factory=list, max_length=200)


@router.put("/assistant/rules")
def put_rules(body: RulesIn, actor: User = Depends(manage), db: Session = Depends(get_db)):
    try:
        out = perm.save_admin_rules(db, actor, body.rules, can_lock=has_permission(actor, "system.manage"))
    except perm.RuleError as e:
        _fail(e)
    db.commit()
    return {"rules": [perm.rule_view(r) for r in out]}


class TestIn(BaseModel):
    action: str
    resource: str = Field("*", max_length=300)


@router.post("/assistant/rules/test")
def test_rule(body: TestIn, _: User = Depends(current_user), db: Session = Depends(get_db)):
    """«جرّب»: ما الأثر الآن لهذا الفعل وهذا المورد (قواعد البرنامج والمدير)."""
    if body.action not in perm.ACTIONS:
        raise HTTPException(422, "فعل غير معروف")
    res = body.resource.strip().lower() if body.action == "fetch_url" else body.resource.strip()
    if body.action == "send_cloud":
        res = {v: k for k, v in perm.SENSITIVITY.items()}.get(res, res)
    ev = perm.evaluate(db, body.action, res or "*")
    return {"effect": ev["effect"], "effect_name": perm.EFFECTS[ev["effect"]], "locked": ev["locked"],
            "rule": perm.rule_view({k: ev["rule"][k] for k in ("action", "resource", "effect")}), "by": ev["by"]}


class AnswerIn(BaseModel):
    action: str
    resource: str = Field(max_length=300)
    reply: str
    context: dict = Field(default_factory=dict)
    agent: str = Field("", max_length=80)


@router.post("/assistant/permissions/answer")
def answer(body: AnswerIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """جواب الصحفي على بطاقة الطلب: «مرة واحدة» أو «دائمًا لهذا» أو «ارفض». كل جواب يُسجَّل."""
    rules = None
    if body.agent:
        a = db.scalar(select(VerificationAgent).where(VerificationAgent.name == body.agent))
        rules = list(a.rules or []) if a else None
    try:
        out = perm.answer(db, user, body.action, body.resource, body.reply, body.context, rules)
    except perm.RuleError as e:
        _fail(e, 409)
    db.commit()
    return out


@router.get("/me/assistant-rules")
def my_rules(user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.core.arabic import date_ar

    return [{"id": g.id, "action": g.action, "action_name": perm.ACTIONS.get(g.action, {}).get("name", g.action),
             "resource": g.resource, "resource_label": perm.label(g.action, g.resource),
             "created_at": g.created_at.isoformat(), "created_ar": date_ar(g.created_at)} for g in perm.personal_rules(db, user)]


@router.delete("/me/assistant-rules/{gid}")
def remove_my_rule(gid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not perm.remove_personal(db, user, gid):
        raise HTTPException(404, "غير موجود")
    db.commit()
    return {"ok": True}


# ---------- وكلاء التحقق ----------

def agent_out(a: VerificationAgent, full: bool = True) -> dict:
    out = {"id": a.id, "name": a.name, "description": a.description, "mode": a.mode, "mode_ar": files.MODE_AR.get(a.mode, a.mode),
           "steps": a.steps, "tools": a.tools, "tool_names": [T.tool_name(t) for t in a.tools], "enabled": a.enabled,
           "builtin": a.builtin, "engine": a.engine,
           "rules": [perm.rule_view({**r, "locked": False}) for r in a.rules or []], "updated_at": a.updated_at.isoformat()}
    if full:
        out.update({"instructions": a.instructions, "source": a.source or files.dump(out | {"instructions": a.instructions})})
    return out


@router.get("/agents")
def list_agents(user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.rbac.service import effective_permissions

    admin = has_permission(user, "engines.manage")
    if not admin and not {"claims.create", "verdicts.propose", "verdicts.approve", "monitor.view"} & effective_permissions(user):
        raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")  # المتدرّب والمعلّم (r3 #16)
    q = select(VerificationAgent).order_by(VerificationAgent.builtin.desc(), VerificationAgent.name)
    if not admin:
        q = q.where(VerificationAgent.enabled.is_(True))
    return {"agents": [agent_out(a, full=admin) for a in db.scalars(q)], "settings": plans.settings(db), "tools": T.catalog(),
            "can_edit": admin}


class SourceIn(BaseModel):
    source: str = Field(max_length=files.MAX_LEN)


@router.post("/agents/validate")
def validate_agent(body: SourceIn, _: User = Depends(manage), db: Session = Depends(get_db)):
    """معاينة الملف قبل الحفظ: ما فُهم منه، أو قائمة الأخطاء بأرقام أسطرها."""
    try:
        a = files.parse(body.source)
    except files.AgentFileError as e:
        return {"ok": False, "errors": e.errors}
    warnings = _warnings(db, a)
    return {"ok": True, "errors": [], "warnings": warnings,
            "agent": {**a, "mode_ar": files.MODE_AR[a["mode"]], "tool_names": [T.tool_name(t) for t in a["tools"]],
                      "rules": [perm.rule_view({**r, "locked": False}) for r in a["rules"]]}}


def _warnings(db: Session, a: dict) -> list[str]:
    out = []
    if a["engine"]:
        from marsad.models.engines import Engine

        if db.scalar(select(Engine.id).where(Engine.name == a["engine"])) is None:
            out.append(f"لا محرك باسم «{a['engine']}» في «المساعد الذكي» الآن؛ اتركه فارغًا ليعمل بالمساعد الافتراضي.")
    for r in a["rules"]:
        ev = perm.evaluate(db, r["action"], r["resource"])
        if perm._RANK[r["effect"]] < perm._RANK[ev["effect"]]:
            out.append(f"قاعدة «{r['action']} {r['resource']}: {perm.EFFECTS[r['effect']]}» أوسع من قواعد المدير "
                       f"(«{perm.EFFECTS[ev['effect']]}»)، فلا أثر لها: الوكيل لا يتجاوز قواعد المدير.")
    mx = plans.settings(db)["max_steps"]
    if a["steps"] > mx:
        out.append(f"الحد الأقصى للخطوات في البرنامج {mx}، فلن يتجاوزه الوكيل.")
    return out


def _parse_or_422(source: str) -> dict:
    try:
        return files.parse(source)
    except files.AgentFileError as e:
        raise HTTPException(422, "في الملف أخطاء: " + "؛ ".join(e.errors)) from None


def _unique(db: Session, name: str, skip: int | None = None) -> None:
    other = db.scalar(select(VerificationAgent).where(VerificationAgent.name == name))
    if other is not None and other.id != skip:
        raise HTTPException(409, f"يوجد وكيل باسم «{name}». غيّر الاسم أو عدّل الوكيل الموجود.")


@router.post("/agents")
def create_agent(body: SourceIn, actor: User = Depends(manage), db: Session = Depends(get_db)):
    a = _parse_or_422(body.source)
    _unique(db, a["name"])
    row = VerificationAgent(**a, source=body.source.strip() + "\n", enabled=False, created_by=actor.id)
    db.add(row)
    db.flush()
    record(db, actor, "agent.create", "agent", str(row.id), None, {"name": row.name, "tools": row.tools, "mode": row.mode})
    db.commit()
    return agent_out(row)


class AgentEdit(BaseModel):
    source: str | None = Field(None, max_length=files.MAX_LEN)
    enabled: bool | None = None


@router.put("/agents/{aid}")
def update_agent(aid: int, body: AgentEdit, actor: User = Depends(manage), db: Session = Depends(get_db)):
    row = db.get(VerificationAgent, aid) or _404()
    before = {"name": row.name, "enabled": row.enabled, "tools": row.tools, "rules": row.rules}
    if body.source is not None:
        a = _parse_or_422(body.source)
        _unique(db, a["name"], skip=row.id)
        for k, v in a.items():
            setattr(row, k, v)
        row.source = body.source.strip() + "\n"
    if body.enabled is not None:
        row.enabled = body.enabled
    db.flush()
    record(db, actor, "agent.update", "agent", str(row.id), before,
           {"name": row.name, "enabled": row.enabled, "tools": row.tools, "rules": row.rules})
    db.commit()
    return agent_out(row)


def _404():
    raise HTTPException(404, "غير موجود")


@router.delete("/agents/{aid}")
def delete_agent(aid: int, actor: User = Depends(manage), db: Session = Depends(get_db)):
    row = db.get(VerificationAgent, aid) or _404()
    st = plans.settings(db)
    if st.get("default_agent_id") == row.id:
        raise HTTPException(409, "هذا هو الوكيل الافتراضي للخطط؛ اختر غيره أولًا.")
    record(db, actor, "agent.delete", "agent", str(row.id), {"name": row.name}, None)
    db.delete(row)
    db.commit()
    return {"ok": True}


@router.get("/agents/{aid}/export")
def export_agent(aid: int, _: User = Depends(manage), db: Session = Depends(get_db)):
    from urllib.parse import quote

    row = db.get(VerificationAgent, aid) or _404()
    text = row.source or files.dump(agent_out(row, full=False) | {"instructions": row.instructions})
    name = f"{row.name}.md"
    return Response(text.encode("utf-8"), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=\"agent.md\"; filename*=UTF-8''{quote(name)}"})


@router.post("/agents/import")
def import_agent(file: UploadFile = File(...), actor: User = Depends(manage), db: Session = Depends(get_db)):
    """يستورد ملف ‎.md: وكيل جديد (متوقف حتى تشغّله)، أو يحدّث الوكيل الذي يحمل الاسم نفسه."""
    raw = read_upload(file, files.MAX_LEN * 4, "ملف الوكيل أكبر من المسموح (نحو 80 كيلوبايت).")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "الملف ليس نصًا بترميز UTF-8") from None
    a = _parse_or_422(text)
    row = db.scalar(select(VerificationAgent).where(VerificationAgent.name == a["name"]))
    created = row is None
    if created:
        row = VerificationAgent(**a, source=text.strip() + "\n", enabled=False, created_by=actor.id)
        db.add(row)
    else:
        for k, v in a.items():
            setattr(row, k, v)
        row.source = text.strip() + "\n"
    db.flush()
    record(db, actor, "agent.import", "agent", str(row.id), None, {"name": row.name, "created": created})
    db.commit()
    return {**agent_out(row), "created": created}


class PlanSettingsIn(BaseModel):
    max_steps: int | None = None
    default_agent_id: int | None = None


@router.put("/agents/settings/plans")
def put_plan_settings(body: PlanSettingsIn, actor: User = Depends(manage), db: Session = Depends(get_db)):
    try:
        out = plans.save_settings(db, actor, body.model_dump(exclude_unset=True))
    except plans.PlanError as e:
        _fail(e)
    db.commit()
    return out


# ---------- خطة التحقق ----------

def _claim(db: Session, user: User, cid: int) -> Claim:
    from marsad.api.claims import _travel

    c = db.get(Claim, cid)
    if c is None or not _travel([c], db, user):
        raise HTTPException(404, "الشائعة غير موجودة")
    return c


def _plan(db: Session, c: Claim, pid: int) -> VerificationPlan:
    p = db.get(VerificationPlan, pid)
    if p is None or p.claim_id != c.id:
        raise HTTPException(404, "الخطة غير موجودة")
    return p


def _names(db: Session, plans_: list[VerificationPlan]) -> dict[int, str]:
    ids = {p.created_by for p in plans_ if p.created_by}
    return {u.id: u.full_name or u.email.split("@")[0] for u in db.scalars(select(User).where(User.id.in_(ids or {-1})))}


@router.get("/claims/{cid}/plans")
def claim_plans(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.api.claims import viewer

    viewer(user)
    c = _claim(db, user, cid)
    rows = plans.for_claim(db, c)
    names = _names(db, rows)
    agents = [{"id": a.id, "name": a.name, "description": a.description} for a in
              db.scalars(select(VerificationAgent).where(VerificationAgent.enabled.is_(True), VerificationAgent.mode == "main")
                         .order_by(VerificationAgent.name))]
    return {"plans": [plans.view(db, p, c, names) for p in rows], "agents": agents, "settings": plans.settings(db),
            "can_assistant": has_permission(user, "engines.use"), "can_work": has_permission(user, "claims.create"),
            "assistant": plans.assistant_status(db) if has_permission(user, "engines.use") else {"ready": False, "reason": ""},
            "media": plans.claim_media(c), "cities": T.cities()}


class ProposeIn(BaseModel):
    agent_id: int | None = None
    basic: bool = False
    mode: str | None = None
    engine_ids: list[int] | None = None
    cloud_reason: str | None = Field(None, max_length=500)


@router.post("/claims/{cid}/plans")
def propose(cid: int, body: ProposeIn, bg: BackgroundTasks, user: User = Depends(work), db: Session = Depends(get_db)):
    """«اقترح خطة تحقق»: قراءة فقط. بالمساعد (يحتاج «استعمال المحركات») أو «خطة أساسية» دونه."""
    from marsad.engines import service as engines

    c = _claim(db, user, cid)
    basic = body.basic or not has_permission(user, "engines.use")
    try:
        p = plans.propose(db, user, c, agent_id=body.agent_id, mode=body.mode, engine_ids=body.engine_ids,
                          cloud_reason=body.cloud_reason, basic_only=basic)
    except engines.NeedsReason as e:
        db.rollback()
        return JSONResponse({"detail": str(e), "needs_reason": True}, status_code=409)
    except (engines.EngineError, plans.PlanError) as e:
        _fail(e)
    if basic:
        plans.choose(db, user, p, c, 0)
    db.commit()
    if p.batch_id:
        bg.add_task(engines.execute_batch, p.batch_id)
    return plans.view(db, p, c, _names(db, [p]))


class ChooseIn(BaseModel):
    run_id: int


@router.post("/claims/{cid}/plans/{pid}/choose")
def choose(cid: int, pid: int, body: ChooseIn, user: User = Depends(work), db: Session = Depends(get_db)):
    c = _claim(db, user, cid)
    p = _plan(db, c, pid)
    try:
        plans.choose(db, user, p, c, body.run_id)
    except plans.PlanError as e:
        _fail(e, 409)
    db.commit()
    return plans.view(db, p, c, _names(db, [p]))


def _step_op(cid: int, pid: int, user: User, db: Session, fn, *args):
    c = _claim(db, user, cid)
    p = _plan(db, c, pid)
    try:
        fn(db, user, p, c, *args)
    except plans.PlanError as e:
        _fail(e, 409)
    db.commit()
    return plans.view(db, p, c, _names(db, [p]))


@router.post("/claims/{cid}/plans/{pid}/steps/{n}/run")
def run_step(cid: int, pid: int, n: int, bg: BackgroundTasks, user: User = Depends(work), db: Session = Depends(get_db)):
    """«نفّذ هذه الخطوة»: يمر بالقواعد (اسأل = بطاقة طلب، امنع = خطوة «ممنوعة») ثم يشغّل الأداة الموجودة."""
    from marsad.engines import service as engines

    _need_tool_permission(db, user, cid, pid, n)
    try:
        out = _step_op(cid, pid, user, db, plans.run_step, n)
    except engines.NeedsReason as e:
        db.rollback()
        return JSONResponse({"detail": str(e), "needs_reason": True}, status_code=409)
    except engines.EngineError as e:
        db.rollback()
        _fail(e)
    step = next((s for s in out["steps"] if s["n"] == n), {})
    if step.get("batch_id") and step.get("status") == "running":
        bg.add_task(engines.execute_batch, step["batch_id"])
    return out


TOOL_RBAC = {"weather": ("labs.use",), "seen_before": ("labs.use", "claims.create"), "reverse_image": ("labs.use", "claims.create"),
             "ask_agent": ("engines.use",)}


def _need_tool_permission(db: Session, user: User, cid: int, pid: int, n: int) -> None:
    p = db.get(VerificationPlan, pid)
    s = next((x for x in (p.steps if p else []) if x["n"] == n), None)
    need = TOOL_RBAC.get((s or {}).get("tool", ""), ())
    if need and not any(has_permission(user, x) for x in need):
        raise HTTPException(403, "لا تملك صلاحية هذه الأداة. اطلبها من المدير.")


@router.post("/claims/{cid}/plans/{pid}/steps/{n}/skip")
def skip_step(cid: int, pid: int, n: int, user: User = Depends(work), db: Session = Depends(get_db)):
    return _step_op(cid, pid, user, db, plans.skip_step, n)


class StepEdit(BaseModel):
    tool: str | None = None
    title: str | None = Field(None, max_length=400)
    why: str | None = Field(None, max_length=400)
    params: dict | None = None


@router.put("/claims/{cid}/plans/{pid}/steps/{n}")
def edit_step(cid: int, pid: int, n: int, body: StepEdit, user: User = Depends(work), db: Session = Depends(get_db)):
    return _step_op(cid, pid, user, db, plans.edit_step, n, body.model_dump(exclude_unset=True))


class AcceptIn(BaseModel):
    title: str | None = Field(None, max_length=500)
    note: str | None = Field(None, max_length=4000)


@router.post("/claims/{cid}/plans/{pid}/steps/{n}/accept")
def accept_step(cid: int, pid: int, n: int, body: AcceptIn, user: User = Depends(work), db: Session = Depends(get_db)):
    """«اقبله دليلًا»: يضيف الدليل المقترح (دون درجة) بضغطة الصحفي. قاعدة «امنع» تبقى نافذة."""
    return _step_op(cid, pid, user, db, plans.accept_step, n, body.title, body.note)


@router.post("/claims/{cid}/plans/{pid}/close")
def close_plan(cid: int, pid: int, user: User = Depends(work), db: Session = Depends(get_db)):
    return _step_op(cid, pid, user, db, plans.close)
