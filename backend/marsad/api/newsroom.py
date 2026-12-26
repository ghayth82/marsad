"""إدارة غرفة الأخبار (K5): السياسة التحريرية، ملف الاعتماد، المشاريع والمنح، المكاتب، المناوبات وتسليمها، الأهداف،
تقرير الأثر للممول، تدريب الفريق، توازن الاختيار، بلد غرفة الأخبار، التحالف، حزمة الخروج، المساحة التجريبية،
إيقاف موظف ودعوة فريق، والمحتوى القاسي. كلها داخلية؛ لا شيء يُنشر تلقائيًا."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.api.deps import current_user, read_upload
from marsad.db import get_db
from marsad.models import User
from marsad.models.claims import Claim
from marsad.newsroom.common import MANAGE, VIEW, NewsroomError
from marsad.rbac.service import effective_permissions

router = APIRouter(prefix="/api/newsroom", tags=["newsroom"])


def _need(user: User, perms: set[str], msg: str = "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.") -> None:
    if not (perms & effective_permissions(user)):
        raise HTTPException(403, msg)


def manager(user: User = Depends(current_user)) -> User:
    _need(user, MANAGE, "إدارة غرفة الأخبار للمدير.")
    return user


def viewer(user: User = Depends(current_user)) -> User:
    _need(user, VIEW)
    return user


def editor(user: User = Depends(current_user)) -> User:
    _need(user, {"verdicts.approve"} | MANAGE, "للمحرّر أو المدير.")
    return user


def _fail(e: Exception, code: int = 422):
    raise HTTPException(code, str(e)) from None


def _claim(db: Session, cid: int) -> Claim:
    c = db.get(Claim, cid)
    if c is None:
        raise HTTPException(404, "الشائعة غير موجودة")
    return c


def _period(days: int, start: str | None, end: str | None):
    from marsad.analytics.core import period

    try:
        return period(days, start, end)
    except ValueError as e:
        _fail(e)


def _respond(obj, fmt: str, db: Session, label: str, title: str):
    from marsad.core import exports as ex

    if fmt not in ("docx", "xlsx", "csv", "print", "text"):
        raise HTTPException(422, "الصيغة غير متاحة هنا.")
    if fmt in ("xlsx", "csv") and isinstance(obj, ex.Doc):
        tables = [b[1] for b in obj.blocks if b[0] == "table"]
        if not tables:
            raise HTTPException(422, "لا جدول في هذا التقرير؛ اختر Word أو الطباعة.")
        obj = tables[0]
    return ex.respond(obj, fmt, ex.context(db), key="reports", label=label, title=title)


# ---------- نظرة عامة ----------

@router.get("/overview")
def overview(user: User = Depends(viewer), db: Session = Depends(get_db)):
    from marsad.newsroom import country, impact, offboard, sample, shifts

    return {"country": country.code(db), "countries": country.choices(), "sample": sample.state(db),
            "orphaned": len(offboard.orphaned(db)), "on_duty": [u.full_name or u.email for u in shifts.on_duty(db)],
            "gap": shifts.coverage_gap(db), "missed_targets": impact.missed_twice(db),
            "can_manage": bool(MANAGE & effective_permissions(user))}


@router.get("/band")
def band(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """الشريط الدائم للمساحة التجريبية (يظهر لكل مستخدم). رابط الإزالة لمن يملكها وحده (r1 #7)."""
    from marsad.newsroom import sample

    return {"band": sample.state(db)["band"], "can_remove": bool(MANAGE & effective_permissions(user))}


# ---------- السياسة التحريرية ----------

@router.get("/policy")
def policy_view(_: User = Depends(viewer), db: Session = Depends(get_db)):
    from marsad.newsroom import policy

    return policy.view(db)


@router.get("/policy/export")
def policy_export(fmt: str = "docx", _: User = Depends(viewer), db: Session = Depends(get_db)):
    from marsad.newsroom import policy

    d = policy.doc(db)
    return _respond(d, fmt, db, "السياسة التحريرية", d.title)


class ProbationIn(BaseModel):
    verdicts: int = Field(0, ge=0, le=100)


@router.put("/policy/probation")
def put_probation(body: ProbationIn, actor: User = Depends(manager), db: Session = Depends(get_db)):
    from marsad.newsroom import training

    n = training.set_probation(db, actor, body.verdicts)
    db.commit()
    return {"verdicts": n}


# ---------- الشفافية المنظمة ----------

@router.put("/transparency")
def put_transparency(body: dict, actor: User = Depends(manager), db: Session = Depends(get_db)):
    from marsad.audit import record
    from marsad.newsroom import transparency

    try:
        out = transparency.save(db, actor, body or {})
    except NewsroomError as e:
        _fail(e)
    record(db, actor, "transparency.structured", "setting", transparency.KEY, None,
           {"funders": len(out["funders"]), "bios": len(out["bios"])})
    db.commit()
    return {"structured": out, "completeness": transparency.completeness(db)}


# ---------- ملف الاعتماد ----------

@router.get("/accreditation")
def accreditation(months: int = 12, sample: int = 10, seed: int | None = None, _: User = Depends(viewer), db: Session = Depends(get_db)):
    from marsad.newsroom import accreditation as acc

    return acc.pack(db, max(1, min(24, months)), max(0, min(50, sample)), seed)


@router.get("/accreditation/export")
def accreditation_export(fmt: str = "docx", months: int = 12, sample: int = 10, seed: int | None = None,
                         _: User = Depends(viewer), db: Session = Depends(get_db)):
    from marsad.newsroom import accreditation as acc

    if fmt in ("xlsx", "csv"):
        return _respond(acc.table(db, max(1, min(24, months))), fmt, db, "ملف الاعتماد", "ملف الاعتماد")
    return _respond(acc.doc(db, max(1, min(24, months)), max(0, min(50, sample)), seed), fmt, db, "ملف الاعتماد", "ملف الاعتماد")


@router.get("/balance")
def balance(days: int = 365, _: User = Depends(viewer), db: Session = Depends(get_db)):
    from marsad.newsroom import balance as bal

    return bal.panel(db, max(7, min(3650, days)))


# ---------- الأثر والأهداف ----------

@router.get("/impact")
def impact_view(days: int = 30, start: str | None = None, end: str | None = None, project: int | None = None,
                desk: int | None = None, _: User = Depends(viewer), db: Session = Depends(get_db)):
    from marsad.newsroom import impact

    s, e = _period(days, start, end)
    ids = _ids(db, project, desk)
    return {**impact.compare(db, s, e, ids), "project": project, "desk": desk, "projects": _projects_short(db),
            "missed_twice": impact.missed_twice(db), "monthly_report": _monthly_cfg(db)}


def _ids(db: Session, project: int | None, desk: int | None):
    from marsad.newsroom import desks, projects

    ids = None
    if project:
        ids = projects.claim_ids(db, project)
    if desk:
        ds = desks.all_desks(db)
        mine = {c.id for c in db.scalars(select(Claim).order_by(Claim.id.desc()).limit(20000)) if desks.desk_of(db, c, ds) == desk}
        ids = mine if ids is None else ids & mine
    return ids


def _projects_short(db: Session):
    from marsad.models.newsroom import Project

    return [{"id": p.id, "name": p.name} for p in db.scalars(select(Project).order_by(Project.name))]


def _monthly_cfg(db: Session):
    from marsad.newsroom.impact import MONTHLY_KEY
    from marsad.rbac.service import get_setting

    c = get_setting(db, MONTHLY_KEY, {}) or {}
    return {"enabled": c.get("enabled", True), "last": c.get("last", "")}


@router.get("/impact/export")
def impact_export(fmt: str = "docx", kind: str = "funder", days: int = 30, start: str | None = None, end: str | None = None,
                  project: int | None = None, desk: int | None = None, _: User = Depends(viewer), db: Session = Depends(get_db)):
    from marsad.newsroom import impact

    s, e = _period(days, start, end)
    d = impact.management_doc(db, s, e) if kind == "management" else impact.funder_doc(db, s, e, _ids(db, project, desk))
    return _respond(d, fmt, db, d.title, d.title)


class MonthlyIn(BaseModel):
    enabled: bool


@router.put("/impact/monthly")
def put_monthly(body: MonthlyIn, actor: User = Depends(manager), db: Session = Depends(get_db)):
    from marsad.newsroom.impact import MONTHLY_KEY
    from marsad.rbac.service import get_setting, set_setting

    set_setting(db, MONTHLY_KEY, {**(get_setting(db, MONTHLY_KEY, {}) or {}), "enabled": body.enabled}, actor)
    db.commit()
    return _monthly_cfg(db)


@router.get("/targets")
def get_targets(_: User = Depends(viewer), db: Session = Depends(get_db)):
    from marsad.newsroom import impact

    s, e = _period(30, None, None)
    return {"targets": impact.targets(db), "spec": impact.TARGETS, "progress": impact.progress(db, s, e),
            "missed_twice": impact.missed_twice(db)}


@router.put("/targets")
def put_targets(body: dict, actor: User = Depends(manager), db: Session = Depends(get_db)):
    from marsad.newsroom import impact

    try:
        t = impact.set_targets(db, actor, body or {})
    except NewsroomError as e:
        _fail(e)
    db.commit()
    return {"targets": t}


# ---------- المشاريع والمنح ----------

@router.get("/projects")
def list_projects(_: User = Depends(viewer), db: Session = Depends(get_db)):
    from marsad.models.newsroom import Project
    from marsad.newsroom import projects

    return {"projects": [projects.view(db, p) for p in db.scalars(select(Project).order_by(Project.active.desc(), Project.name))],
            "kinds": projects.KINDS}


@router.post("/projects")
def create_project(body: dict, actor: User = Depends(manager), db: Session = Depends(get_db)):
    from marsad.newsroom import projects

    try:
        p = projects.save(db, actor, body or {})
        n = projects.apply_rules(db, actor, p)
    except NewsroomError as e:
        _fail(e)
    db.commit()
    return {**projects.view(db, p), "auto_tagged": n}


@router.put("/projects/{pid}")
def update_project(pid: int, body: dict, actor: User = Depends(manager), db: Session = Depends(get_db)):
    from marsad.models.newsroom import Project
    from marsad.newsroom import projects

    p = db.get(Project, pid) or _404()
    try:
        projects.save(db, actor, body or {}, p)
        n = projects.apply_rules(db, actor, p)
    except NewsroomError as e:
        _fail(e)
    db.commit()
    return {**projects.view(db, p), "auto_tagged": n}


class TagIn(BaseModel):
    kind: str
    target_id: int
    on: bool = True


@router.post("/projects/{pid}/tag")
def tag(pid: int, body: TagIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.models.newsroom import Project
    from marsad.newsroom import projects

    _need(user, MANAGE | {"verdicts.approve", "claims.create"}, "وسم العمل بمشروع للصحفي والمحرّر والمدير.")
    p = db.get(Project, pid) or _404()
    try:
        projects.link(db, user, p, body.kind, body.target_id, body.on)
    except NewsroomError as e:
        _fail(e)
    db.commit()
    return {"projects": projects.of(db, body.kind, body.target_id)}


@router.get("/tags/{kind}/{target_id}")
def tags_of(kind: str, target_id: int, _: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.newsroom import projects

    return {"projects": projects.of(db, kind, target_id), "all": _projects_short(db)}


@router.get("/projects/{pid}/report")
def project_report(pid: int, fmt: str = "docx", _: User = Depends(viewer), db: Session = Depends(get_db)):
    from marsad.models.newsroom import Project
    from marsad.newsroom import projects

    p = db.get(Project, pid) or _404()
    d = projects.report_doc(db, p)
    return _respond(d, fmt, db, "تقرير المشروع", p.name)


def _404():
    raise HTTPException(404, "غير موجود")


# ---------- المكاتب ----------

@router.get("/desks")
def list_desks(user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.newsroom import desks

    return {"desks": [desks.view(db, d) for d in desks.all_desks(db)], "mine": sorted(desks.my_desks(db, user))}


@router.post("/desks")
def create_desk(body: dict, actor: User = Depends(manager), db: Session = Depends(get_db)):
    from marsad.newsroom import desks

    try:
        d = desks.save(db, actor, body or {})
    except (NewsroomError, ValueError) as e:
        _fail(e)
    db.commit()
    return desks.view(db, d)


@router.put("/desks/{did}")
def update_desk(did: int, body: dict, actor: User = Depends(manager), db: Session = Depends(get_db)):
    from marsad.models.newsroom import Desk
    from marsad.newsroom import desks

    d = db.get(Desk, did) or _404()
    try:
        desks.save(db, actor, body or {}, d)
    except (NewsroomError, ValueError) as e:
        _fail(e)
    db.commit()
    return desks.view(db, d)


@router.delete("/desks/{did}")
def delete_desk(did: int, actor: User = Depends(manager), db: Session = Depends(get_db)):
    from marsad.audit import record
    from marsad.models.newsroom import Desk

    d = db.get(Desk, did) or _404()
    record(db, actor, "desk.delete", "desk", str(did), {"name": d.name}, None)
    db.delete(d)
    db.commit()
    return {"ok": True}


class ClaimDeskIn(BaseModel):
    desk_id: int | None = None


@router.put("/claims/{cid}/desk")
def claim_desk(cid: int, body: ClaimDeskIn, user: User = Depends(editor), db: Session = Depends(get_db)):
    from marsad.newsroom import desks

    c = _claim(db, cid)
    try:
        desks.set_claim_desk(db, user, c, body.desk_id)
    except NewsroomError as e:
        _fail(e)
    db.commit()
    return {"desk_id": desks.desk_of(db, c)}


@router.get("/claims/{cid}/panel")
def claim_panel(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """ما يخص إدارة غرفة الأخبار على بطاقة الشائعة: المكتب، المشاريع، «نعمل عليها»، الحكم المشترك، الخلاف مع شريك، المخارج الإنجليزية."""
    from marsad.models.capabilities import PartnerFeed
    from marsad.models.newsroom import CoalitionItem
    from marsad.newsroom import coalition, desks, projects
    from marsad.newsroom.common import claim_lang

    _need(user, {"claims.create", "verdicts.propose", "verdicts.approve", "monitor.view"})
    c = _claim(db, cid)
    out = db.scalar(select(CoalitionItem).where(CoalitionItem.direction == "out", CoalitionItem.claim_id == c.id))
    try:
        conf = coalition.conflicts(db, c)
    except Exception:  # noqa: BLE001 — المطابقة مع الشركاء لا تُسقط البطاقة
        conf = []
    return {"desk_id": desks.desk_of(db, c), "desks": [{"id": d.id, "name": d.name} for d in desks.all_desks(db)],
            "lang": claim_lang(c), "projects": projects.of(db, "claim", c.id), "all_projects": _projects_short(db),
            "working": None if out is None else {"status": out.status, "shared_with": out.shared_with, "text": out.text},
            "partners": [{"id": f.id, "name": f.name} for f in db.scalars(select(PartnerFeed).order_by(PartnerFeed.name))],
            "partner_working": coalition.working_matches(db, c.text), "joint": coalition.joint_view(db, c), "conflicts": conf,
            "can_edit": bool(({"verdicts.approve"} | MANAGE) & effective_permissions(user))}


@router.get("/claims/{cid}/english")
def claim_english(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """المخارج الإنجليزية: لمن يرى الشائعات وحده، ولا تظهر المخفية بالقفل السريع، وتمر بفحص الخصوصية نفسه
    الذي تمر به المخارج العربية (السرية والمرتبطة بتحقيق تحتاج «راجعتُ الخصوصية») — r1 #5."""
    from marsad.api.claims import _travel, viewer as claims_viewer
    from marsad.newsroom import english
    from marsad.observatory import public_out

    claims_viewer(user)
    c = _claim(db, cid)
    if not _travel([c], db, user):
        raise HTTPException(404, "غير موجود")
    try:
        public_out.require_reviewed(db, c)
        return english.outputs(db, c)
    except public_out.PrivacyPending as e:
        _fail(e, 409)
    except ValueError as e:
        _fail(e, 409)


# ---------- لوحة سير العمل ----------

@router.get("/board")
def board_view(desk: str = "", lang: str = "", priority: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.newsroom import board

    _need(user, {"claims.create", "verdicts.propose", "verdicts.approve"})
    return board.board(db, user, desk, lang, priority)


class BulkIn(BaseModel):
    ids: list[int] = Field(default_factory=list, max_length=200)
    action: str
    value: str | int | None = None
    reason: str = Field("", max_length=1000)


@router.post("/claims/bulk")
def bulk(body: BulkIn, user: User = Depends(editor), db: Session = Depends(get_db)):
    from marsad.newsroom import board

    try:
        r = board.bulk(db, user, body.ids, body.action, body.value, body.reason)
    except NewsroomError as e:
        _fail(e)
    db.commit()
    return r


# ---------- المناوبات والتسليم ----------

@router.get("/shifts")
def shifts_view(_: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.newsroom import shifts

    return shifts.roster(db)


@router.post("/shifts")
def add_shift(body: dict, actor: User = Depends(editor), db: Session = Depends(get_db)):
    from marsad.newsroom import shifts

    try:
        s = shifts.add_slot(db, actor, body or {})
    except (NewsroomError, ValueError) as e:
        _fail(e)
    db.commit()
    return {"id": s.id, **shifts.roster(db)}


@router.delete("/shifts/{sid}")
def del_shift(sid: int, actor: User = Depends(editor), db: Session = Depends(get_db)):
    from marsad.newsroom import shifts

    try:
        shifts.remove_slot(db, actor, sid)
    except NewsroomError as e:
        _fail(e, 404)
    db.commit()
    return shifts.roster(db)


@router.get("/handoffs")
def handoffs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.models.newsroom import Handoff
    from marsad.newsroom import shifts
    from marsad.newsroom.common import tz

    mine = db.scalars(select(Handoff).where(Handoff.author_id == user.id).order_by(Handoff.id.desc()).limit(10)).all()
    staff = bool(HANDOFF_PERMS & effective_permissions(user))  # المتدرّب والمعلّم لا يرون أسماء الفريق (r1 #18)
    return {"pending": shifts.pending_for(db, user), "mine": [shifts.handoff_view(db, h) for h in mine],
            "open": shifts.snapshot_lines(shifts.snapshot(db, user), tz(db)) if staff else [],
            "people": [{"id": u.id, "name": u.full_name or u.email} for u in db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.full_name))
                       if u.id != user.id] if staff else []}


HANDOFF_PERMS = {"claims.create", "verdicts.propose", "verdicts.approve", "monitor.view", "cases.create"}


class HandoffIn(BaseModel):
    note: str = Field("", max_length=4000)
    to_user_id: int | None = None


@router.post("/handoffs")
def create_handoff(body: HandoffIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.newsroom import shifts

    _need(user, HANDOFF_PERMS)

    try:
        h = shifts.create_handoff(db, user, body.note, body.to_user_id)
    except NewsroomError as e:
        _fail(e)
    db.commit()
    return shifts.handoff_view(db, h)


@router.post("/handoffs/{hid}/receive")
def receive_handoff(hid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.newsroom import shifts

    try:
        h = shifts.receive(db, user, hid)
    except NewsroomError as e:
        _fail(e, 409)
    db.commit()
    return shifts.handoff_view(db, h)


# ---------- تدريب الفريق ----------

@router.get("/training")
def training_view(_: User = Depends(viewer), db: Session = Depends(get_db)):
    from marsad.newsroom import training

    return training.overview(db)


@router.get("/training/me")
def training_me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.newsroom import training

    return training.progress(db, user)


class MarkIn(BaseModel):
    track: str
    step: str
    done: bool = True


@router.put("/training/{uid}")
def training_mark(uid: int, body: MarkIn, actor: User = Depends(editor), db: Session = Depends(get_db)):
    from marsad.newsroom import training

    u = db.get(User, uid) or _404()
    if body.track == "editor" and not (MANAGE & effective_permissions(actor)):
        raise HTTPException(403, "خطوات «مسار المحرّر» يؤكدها المدير.")
    try:
        r = training.mark(db, actor, u, body.track, body.step, body.done)
    except NewsroomError as e:
        _fail(e)
    db.commit()
    return r


@router.get("/training/export")
def training_export(fmt: str = "xlsx", _: User = Depends(viewer), db: Session = Depends(get_db)):
    from marsad.newsroom import training

    return _respond(training.team_table(db), fmt, db, "سجل تدريب الفريق", "سجل تدريب الفريق")


# ---------- بلد غرفة الأخبار ----------

@router.get("/country")
def country_view(_: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.newsroom import country

    return {"code": country.code(db), "choices": country.choices(), "pack": country.pack(db)}


class CountryIn(BaseModel):
    code: str
    apply: bool = True


@router.put("/country")
def put_country(body: CountryIn, actor: User = Depends(manager), db: Session = Depends(get_db)):
    from marsad.newsroom import country

    try:
        p = country.choose(db, actor, body.code)
        added = country.apply(db, actor) if body.apply else None
    except NewsroomError as e:
        _fail(e)
    db.commit()
    return {"code": body.code, "pack": p, "added": added}


@router.put("/country/{code}/pack")
def put_pack(code: str, body: dict, actor: User = Depends(manager), db: Session = Depends(get_db)):
    from marsad.newsroom import country

    try:
        p = country.save_edits(db, actor, code, body or {})
    except NewsroomError as e:
        _fail(e)
    db.commit()
    return {"pack": p}


# ---------- التحالف ----------

class WorkingIn(BaseModel):
    partners: list[int] = Field(default_factory=list, max_length=50)
    on: bool = True


@router.put("/claims/{cid}/working")
def working(cid: int, body: WorkingIn, user: User = Depends(editor), db: Session = Depends(get_db)):
    from marsad.newsroom import coalition

    c = _claim(db, cid)
    try:
        if body.on:
            coalition.share_working(db, user, c, body.partners)
        else:
            coalition.stop_working(db, user, c)
    except NewsroomError as e:
        _fail(e)
    db.commit()
    return claim_panel(cid, user, db)


class JointIn(BaseModel):
    partners: list[dict] = Field(default_factory=list, max_length=10)


@router.put("/claims/{cid}/joint")
def joint(cid: int, body: JointIn, user: User = Depends(editor), db: Session = Depends(get_db)):
    from marsad.newsroom import coalition

    c = _claim(db, cid)
    try:
        r = coalition.set_joint(db, user, c, body.partners)
    except (NewsroomError, ValueError) as e:
        _fail(e)
    db.commit()
    return r


@router.get("/coalition")
def coalition_view(days: int = 90, _: User = Depends(viewer), db: Session = Depends(get_db)):
    from marsad.newsroom import coalition

    from marsad.models.capabilities import PartnerFeed

    return {**coalition.report(db, max(7, min(730, days))), "disarm": coalition.DISARM,
            "feeds": [{"id": f.id, "name": f.name} for f in db.scalars(select(PartnerFeed).order_by(PartnerFeed.name))]}


@router.get("/coalition/export")
def coalition_export(feed_id: int | None = None, campaigns: str = "", actor: User = Depends(editor), db: Session = Depends(get_db)):
    from marsad.core import naming
    from marsad.newsroom import coalition

    ids = [int(x) for x in campaigns.split(",") if x.strip().isdigit()]
    try:
        raw = coalition.export_file(db, actor, feed_id, ids)
    except NewsroomError as e:
        _fail(e)
    db.commit()
    name = f"ملف التحالف - {naming.today()}.json"
    return Response(raw, media_type="application/json", headers=naming.export("exports", name, raw))


@router.post("/coalition/import/{fid}")
def coalition_import(fid: int, file: UploadFile = File(...), actor: User = Depends(manager), db: Session = Depends(get_db)):
    from marsad.models.capabilities import PartnerFeed
    from marsad.newsroom import coalition

    f = db.get(PartnerFeed, fid) or _404()
    raw = read_upload(file, coalition.MAX_FILE, "الملف أكبر من 5 ميغابايت")
    try:
        r = coalition.import_file(db, actor, f, raw)
    except NewsroomError as e:
        _fail(e)
    db.commit()
    return r


@router.get("/campaigns/{cid}/indicators")
def indicators(cid: int, techniques: str = "", _: User = Depends(editor), db: Session = Depends(get_db)):
    from marsad.newsroom import coalition

    try:
        return coalition.campaign_indicators(db, cid, [t for t in techniques.split(",") if t])
    except NewsroomError as e:
        _fail(e, 404)


# ---------- حزمة الخروج ----------

@router.get("/exit")
def exit_plan(_: User = Depends(manager), db: Session = Depends(get_db)):
    from marsad.newsroom import exitpack

    return {**exitpack.plan(db), "decrypt": exitpack.DECRYPT_README}


class ExitIn(BaseModel):
    include_sensitive: bool = False
    confirm: str = Field("", max_length=300)
    passphrase: str = Field("", max_length=300)


@router.post("/exit")
def exit_build(body: ExitIn, actor: User = Depends(manager), db: Session = Depends(get_db)):
    from marsad.audit import record
    from marsad.core import naming
    from marsad.newsroom import exitpack

    try:
        raw, summary = exitpack.build(db, include_sensitive=body.include_sensitive, confirm=body.confirm, passphrase=body.passphrase)
    except NewsroomError as e:
        _fail(e)
    record(db, actor, "exit.export", "system", "", None, {"tables": len(summary["tables"]), "sensitive": body.include_sensitive,
                                                         "encrypted": bool(body.passphrase)})
    db.commit()
    ext = ".marsadx" if body.passphrase else ".zip"
    name = f"حزمة الخروج - {naming.today()}{ext}"
    return Response(raw, media_type="application/octet-stream" if body.passphrase else "application/zip",
                    headers=naming.export("exports", name, raw))


# ---------- المساحة التجريبية ----------

@router.get("/sample")
def sample_state(_: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.newsroom import sample

    return sample.state(db)


@router.post("/sample")
def sample_load(actor: User = Depends(manager), db: Session = Depends(get_db)):
    from marsad.newsroom import sample

    try:
        r = sample.load(db, actor)
    except NewsroomError as e:
        _fail(e, 409)
    db.commit()
    return r


@router.get("/sample/removal")
def sample_removal_preview(_: User = Depends(manager), db: Session = Depends(get_db)):
    """قبل الإزالة: عمل حقيقي أضافه الفريق على شائعات تجريبية، وتمارين نُسخت منها (r1 #6)."""
    from marsad.newsroom import sample

    return sample.removal_preview(db)


@router.delete("/sample")
def sample_remove(confirm: bool = False, actor: User = Depends(manager), db: Session = Depends(get_db)):
    from marsad.newsroom import sample

    try:
        r = sample.remove(db, actor, confirm)
    except NewsroomError as e:
        _fail(e, 409)
    db.commit()
    return r


# ---------- إيقاف موظف ودعوة فريق ----------

@router.get("/users/{uid}/open-work")
def open_work(uid: int, _: User = Depends(manager), db: Session = Depends(get_db)):
    from marsad.newsroom import offboard

    return offboard.open_work(db, db.get(User, uid) or _404())


class HandOverIn(BaseModel):
    to_user_id: int | None = None
    release_cases: bool = False
    revoke_tokens: bool = False
    deactivate: bool = False


@router.post("/users/{uid}/hand-over")
def hand_over(uid: int, body: HandOverIn, actor: User = Depends(manager), db: Session = Depends(get_db)):
    from marsad.auth import service as auth
    from marsad.newsroom import offboard
    from marsad.rbac import service as rbac

    u = db.get(User, uid) or _404()
    to = db.get(User, body.to_user_id) if body.to_user_id else None
    try:
        r = offboard.hand_over(db, actor, u, to, release_cases=body.release_cases, revoke_tokens=body.revoke_tokens)
        if body.deactivate and u.is_active:
            rbac.set_user_active(db, actor, u, False)
            auth.end_all_sessions(db, u)
            auth.revoke_share_tokens(db, u)
    except (NewsroomError, rbac.PermissionError_) as e:
        _fail(e, 409)
    db.commit()
    return {**r, "open": offboard.open_work(db, u)}


class TeamIn(BaseModel):
    text: str = Field(..., max_length=50000)
    dry_run: bool = True


@router.post("/users/invite-team")
def invite_team(body: TeamIn, actor: User = Depends(manager), db: Session = Depends(get_db)):
    """«ادعُ فريقًا»: سطر لكل شخص (الاسم، البريد، الدور). المعاينة أولًا، ثم الإنشاء. البرنامج لا يرسل بريدًا: الروابط للمدير."""
    from marsad.auth import service as auth
    from marsad.models import Role
    from marsad.newsroom import offboard
    from marsad.rbac import service as rbac

    roles = {r.key: r for r in db.scalars(select(Role))}
    rows, errors = offboard.parse_team(body.text, set(roles))
    existing = {e for (e,) in db.execute(select(User.email))}
    seen = set()
    out = []
    for r in rows:
        if r["email"] in existing or r["email"] in seen:
            errors.append(f"السطر {r['line']}: يوجد مستخدم بهذا البريد ({r['email']})")
            continue
        seen.add(r["email"])
        out.append(r)
    if body.dry_run:
        return {"preview": out, "errors": errors}
    if len(out) > 200:
        raise HTTPException(422, "مئتا شخص على الأكثر في المرة الواحدة.")
    made = []
    for r in out:
        u = User(email=auth.normalize_email(r["email"]), full_name=r["full_name"])
        db.add(u)
        db.flush()
        rbac.assign_role(db, actor, u, roles[r["role"]], None)
        made.append({**r, "user_id": u.id, "invite_token": auth.create_invite(db, actor, u), "role_ar": roles[r["role"]].name_ar})
    db.commit()
    return {"created": made, "errors": errors}


# ---------- المحتوى القاسي ----------

GRAPHIC_KEY = "newsroom.graphic"


@router.get("/graphic")
def graphic_list(_: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.rbac.service import get_setting

    return {"hashes": list(get_setting(db, GRAPHIC_KEY, []) or [])}


class GraphicIn(BaseModel):
    sha256: str = Field(..., min_length=16, max_length=64)
    on: bool = True


@router.put("/graphic")
def graphic_set(body: GraphicIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """«محتوى قاسٍ» على ملف (بصمته): يُموَّه ويُكتم صوته أينما ظهر حتى يُضغط. أي صحفي يستطيع وضع العلامة؛ إزالتها للمحرّر."""
    from marsad.audit import record
    from marsad.rbac.service import get_setting, set_setting

    _need(user, {"labs.use", "claims.create", "verdicts.approve"})
    cur = list(get_setting(db, GRAPHIC_KEY, []) or [])
    h = body.sha256.lower()
    if body.on and h not in cur:
        cur.append(h)
    elif not body.on and h in cur:
        _need(user, {"verdicts.approve"} | MANAGE, "إزالة علامة «محتوى قاسٍ» للمحرّر.")
        cur.remove(h)
    set_setting(db, GRAPHIC_KEY, cur[-20000:], user)
    record(db, user, "graphic.flag" if body.on else "graphic.unflag", "media", h[:64])
    db.commit()
    return {"hashes": cur}
