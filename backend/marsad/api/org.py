"""البند 14: سير العمل التحريري، الواجهة البرمجية للأنظمة الخارجية وإشعاراتها، سجل التصحيحات العلني."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.openapi.utils import get_openapi
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.api.deps import current_user, require
from marsad.claims import core as claims_core
from marsad.db import get_db
from marsad.models import User
from marsad.models.claims import Claim, Verdict
from marsad.models.org import ApiToken, Correction, Webhook
from marsad.org import corrections, public_api, workflow
from marsad.rbac.service import effective_permissions, set_setting

router = APIRouter(prefix="/api", tags=["org"])
v1 = APIRouter(prefix="/api/v1", tags=["الواجهة البرمجية العامة"])
public = APIRouter(tags=["public"])


def _claim(db: Session, cid: int) -> Claim:
    c = db.get(Claim, cid)
    if c is None:
        raise HTTPException(404, "غير موجود")
    return c


def claim_workers(user: User = Depends(current_user)) -> User:
    if not ({"claims.create", "verdicts.propose", "verdicts.approve"} & effective_permissions(user)):
        raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
    return user


# ---------- سير العمل ----------

@router.get("/workflow/board")
def board(_: User = Depends(claim_workers), db: Session = Depends(get_db)):
    return workflow.board(db)


@router.get("/workflow/mine")
def mine(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return workflow.mine(db, user)


@router.get("/workflow/people")
def people(_: User = Depends(claim_workers), db: Session = Depends(get_db)):
    rows = db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.full_name)).all()
    from marsad.rbac import service as rbac

    return {"people": [{"id": u.id, "name": u.full_name} for u in rows
                       if {"claims.create", "verdicts.propose"} & effective_permissions(u)],
            # ما تقوله الواجهة عن المراجعة يتبع الإعداد الفعلي لا افتراضًا
            "four_eyes": bool(rbac.get_setting(db, rbac.FOUR_EYES_KEY, False)),
            "approvers": len(rbac.approvers(db, "verdicts.approve"))}


@router.get("/workflow/decisions")
def decisions(user: User = Depends(require("verdicts.approve")), db: Session = Depends(get_db)):
    """بطاقة «يحتاج قرارك» للمحرّر والمدير: أحكام تنتظر اعتماده، اقتراحات مختلفة على ادّعاء واحد، ومهام تجاوزت مهلتها."""
    from marsad.claims import core as claims
    from marsad.rbac import service as rbac

    sole = rbac.sole_approver(db, user, "verdicts.approve")
    pending, disagree = [], []
    for c in db.scalars(select(Claim).where(Claim.status == "proposed").order_by(Claim.due_at.is_(None), Claim.due_at, Claim.id)).all():
        props = claims.pending_verdicts(c)
        if not props:
            continue
        row = {"id": c.id, "text": c.text[:200], "link": f"/claims/{c.id}", "labels": sorted({v.label for v in props})}
        if claims.disagreement(c):
            disagree.append(row)
        elif sole or any(v.author_id != user.id for v in props):
            pending.append(row)
    now = workflow.utcnow()
    users = {u.id: u.full_name for u in db.scalars(select(User))}
    overdue = [{"id": c.id, "text": c.text[:200], "link": f"/claims/{c.id}", "assignee": users.get(c.assignee_id, ""),
                "priority_ar": workflow.PRIORITIES.get(c.priority, c.priority), "due_at": c.due_at.isoformat()}
               for c in db.scalars(select(Claim).where(Claim.status.in_(workflow.OPEN), Claim.due_at.is_not(None))
                                   .order_by(Claim.due_at)).all()
               if (c.due_at if c.due_at.tzinfo else c.due_at.replace(tzinfo=now.tzinfo)) <= now]
    from marsad.newsroom import offboard

    orphaned = offboard.orphaned(db)  # مُسندة لحساب موقوف (K5 B4)
    return {"pending": pending[:20], "disagreements": disagree[:20], "overdue": overdue[:20], "orphaned": orphaned[:20],
            "total": len(pending) + len(disagree) + len(overdue) + len(orphaned)}


class AssignIn(BaseModel):
    assignee_id: int | None = None
    priority: str | None = None
    due_at: str | None = None
    unassign: bool = False  # «— غير مُسند —»: للمحرّر


@router.put("/claims/{cid}/workflow")
def assign(cid: int, body: AssignIn, user: User = Depends(claim_workers), db: Session = Depends(get_db)):
    c = _claim(db, cid)
    # الإسناد لغيرك للمحرّر؛ الصحفي يسند لنفسه أو يغيّر الأولوية فقط
    if body.assignee_id not in (None, user.id) and "verdicts.approve" not in effective_permissions(user):
        raise HTTPException(403, "إسناد الادّعاء لزميل للمحرّر")
    if body.unassign:
        if "verdicts.approve" not in effective_permissions(user) and c.assignee_id != user.id:
            raise HTTPException(403, "إلغاء إسناد زميل للمحرّر")
        workflow.unassign(db, user, c)
        db.commit()
        return workflow.view(c, {u.id: u.full_name for u in db.scalars(select(User))})
    who = db.get(User, body.assignee_id) if body.assignee_id else None
    if body.assignee_id and who is None:
        raise HTTPException(404, "المستخدم غير موجود")
    try:
        try:
            due = datetime.fromisoformat(body.due_at) if body.due_at else None
        except ValueError:
            raise HTTPException(422, "اكتب المهلة تاريخًا ووقتًا صحيحين (مثل 2026-12-24T18:00).") from None
        if due is not None and not 2000 <= due.year <= 2100:
            raise HTTPException(422, "المهلة تاريخ بين سنة 2000 وسنة 2100.")
        workflow.assign(db, user, c, who, body.priority, due)
    except (workflow.WorkflowError, ValueError) as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return workflow.view(c, {u.id: u.full_name for u in db.scalars(select(User))})


@router.post("/claims/{cid}/workflow/start")
def start(cid: int, user: User = Depends(claim_workers), db: Session = Depends(get_db)):
    c = _claim(db, cid)
    try:
        workflow.start(db, user, c)
    except workflow.WorkflowError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return {"status": c.status}


class DismissIn(BaseModel):
    reason: str


@router.post("/claims/{cid}/workflow/dismiss")
def dismiss(cid: int, body: DismissIn, user: User = Depends(require("verdicts.approve")), db: Session = Depends(get_db)):
    c = _claim(db, cid)
    try:
        workflow.dismiss(db, user, c, body.reason)
    except workflow.WorkflowError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return {"status": c.status}


class SlaIn(BaseModel):
    urgent: float
    high: float
    normal: float


@router.put("/workflow/sla")
def put_sla(body: SlaIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    # محرّر المكتب صاحب المهل يضبطها بنفسه (K5 N9)، والمدير كذلك
    if not ({"system.manage", "verdicts.approve"} & effective_permissions(user)):
        raise HTTPException(403, "ضبط المهل للمحرّر أو المدير.")
    try:
        r = workflow.set_sla(db, user, body.model_dump())
    except workflow.WorkflowError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return r


# ---------- إدارة الرموز وWebhook ----------

manage = require("api.manage")


@router.get("/api-access")
def api_access(_: User = Depends(manage), db: Session = Depends(get_db)):
    return {"tokens": [public_api.token_view(t) for t in db.scalars(select(ApiToken).order_by(ApiToken.id.desc())).all()],
            "webhooks": [public_api.webhook_view(db, w) for w in db.scalars(select(Webhook).order_by(Webhook.id.desc())).all()],
            "scopes": public_api.SCOPES, "events": public_api.EVENTS}


class TokenIn(BaseModel):
    name: str
    scopes: list[str]
    expires_days: int | None = 365
    daily_limit: int = Field(200, ge=1, le=5000)  # شائعات يرسلها الشريك في اليوم
    allow_ips: str = Field("", max_length=2000)  # عناوين أو شبكات مسموحة، مفصولة بفواصل (فارغ = أي عنوان)


@router.post("/api-access/tokens")
def new_token(body: TokenIn, user: User = Depends(manage), db: Session = Depends(get_db)):
    from marsad.org import sensitive

    try:
        sensitive.gate(db, user, "api.token.create", f"إنشاء رمز وصول «{body.name.strip()[:80]}» ({'، '.join(body.scopes)})",
                       {"name": body.name.strip(), "scopes": sorted(body.scopes)})
    except sensitive.NeedsApproval as e:
        db.commit()
        return sensitive.accepted(e)
    try:
        t, raw = public_api.create_token(db, user, body.name, body.scopes, body.expires_days, body.daily_limit, body.allow_ips)
    except public_api.ApiError_ as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return {**public_api.token_view(t), "token": raw, "note": "انسخ الرمز الآن؛ لن يظهر مرة أخرى."}


@router.delete("/api-access/tokens/{tid}")
def revoke_token(tid: int, user: User = Depends(manage), db: Session = Depends(get_db)):
    t = db.get(ApiToken, tid)
    if t is None:
        raise HTTPException(404, "غير موجود")
    public_api.revoke(db, user, t)
    db.commit()
    return public_api.token_view(t)


class LimitIn(BaseModel):
    daily_limit: int = Field(..., ge=1, le=5000)


@router.put("/api-access/tokens/{tid}/limit")
def token_limit(tid: int, body: LimitIn, user: User = Depends(manage), db: Session = Depends(get_db)):
    from marsad.audit import record

    t = db.get(ApiToken, tid)
    if t is None:
        raise HTTPException(404, "غير موجود")
    before = t.daily_limit
    t.daily_limit = body.daily_limit
    record(db, user, "api.token.limit", "api_token", str(t.id), {"daily_limit": before}, {"daily_limit": t.daily_limit})
    db.commit()
    return public_api.token_view(t)


class TraceIn(BaseModel):
    ref: str = Field(..., min_length=6, max_length=20)
    claim_id: int


@router.post("/api-access/trace")
def trace_leak(body: TraceIn, user: User = Depends(manage), db: Session = Depends(get_db)):
    """«من أي رمز خرج هذا؟»: كل عنصر يخرج إلى شريك يحمل علامة «ref» خاصة برمزه. الصق العلامة ورقم الشائعة من
    الموجز المسرَّب لتعرف الرمز."""
    from marsad.audit import record

    t = public_api.trace_canary(db, body.ref, body.claim_id)
    record(db, user, "api.trace", "api_token", str(t.id) if t else "", None, {"found": bool(t)})
    db.commit()
    return {"found": t is not None, "token": public_api.token_view(t) if t else None}


class IpsIn(BaseModel):
    allow_ips: str = Field("", max_length=2000)


@router.put("/api-access/tokens/{tid}/ips")
def token_ips(tid: int, body: IpsIn, user: User = Depends(manage), db: Session = Depends(get_db)):
    from marsad.audit import record

    t = db.get(ApiToken, tid)
    if t is None:
        raise HTTPException(404, "غير موجود")
    try:
        ips = public_api.parse_ips(body.allow_ips)
    except public_api.ApiError_ as e:
        raise HTTPException(422, str(e)) from None
    before = t.allow_ips
    t.allow_ips = ips or None
    record(db, user, "api.token.ips", "api_token", str(t.id), {"allow_ips": before}, {"allow_ips": t.allow_ips})
    db.commit()
    return public_api.token_view(t)


@router.get("/api-access/preview")
def partner_preview(limit: int = 50, _: User = Depends(manage), db: Session = Depends(get_db)):
    """«ما يخرج إلى الشركاء»: الأحكام المعتمدة الأخيرة كما تراها الواجهة البرمجية وWebhook وموجز الشركاء الآن،
    وسبب حجب ما لا يخرج."""
    from marsad.claims import standards
    from marsad.observatory import public_out

    q = (select(Claim).join(Verdict, Verdict.claim_id == Claim.id).where(Verdict.status == "approved")
         .order_by(Verdict.approved_at.desc()).limit(min(max(limit, 1), 200)))
    claims = list(dict.fromkeys(db.scalars(q).all()))
    why = public_api.withheld_reasons(db, claims)
    pub = public_out.public_people(db)
    rows = []
    for c in claims:
        v = claims_core.current_verdict(c, approved_only=True)
        if v is None:
            continue
        hidden = why.get(c.id, "")
        fed = bool(not hidden and standards.public_url_ok(v.published_url or ""))
        rows.append({"claim_id": c.id, "internal": c.text[:200], "label": v.label, "withheld": hidden,
                     "api": not hidden, "webhooks": not hidden, "federation": fed,
                     "federation_why": "" if fed or hidden else "لا رابط مقال منشور (الموجز يحمل ClaimReview فقط)",
                     "payload": None if hidden else public_api.partner_payload(db, c, v, public=pub)})
    return {"rows": rows, "fields": ["claim", "speaker", "label", "evidence_grade", "explanation", "approved_at", "first_seen_at", "correction"],
            "note": "هذا ما يراه الشركاء الآن بالضبط. لا تخرج أسماء الصحفيين، وتُحذف الأرقام والحسابات، وتُجهَّل أسماء الأشخاص العاديين آليًا."}


class TriageIn(BaseModel):
    accept: bool
    note: str = Field("", max_length=500)


@router.post("/claims/{cid}/triage")
def triage(cid: int, body: TriageIn, user: User = Depends(require("verdicts.approve")), db: Session = Depends(get_db)):
    """شائعة أرسلها شريك («بانتظار الفرز»): يقبلها المحرّر فتدخل قائمة الصحفيين، أو يرفضها."""
    from marsad.audit import record

    c = _claim(db, cid)
    if c.status != "triage":
        raise HTTPException(422, "هذه الشائعة ليست بانتظار الفرز")
    c.status = "new" if body.accept else "dismissed"
    if not body.accept:
        c.meta = {**(c.meta or {}), "dismiss_reason": body.note or "رُفضت عند الفرز"}
    record(db, user, "claim.triage", "claim", str(c.id), {"status": "triage"}, {"status": c.status, "note": body.note})
    db.commit()
    return {"id": c.id, "status": c.status}


class HookIn(BaseModel):
    url: str
    events: list[str]


@router.post("/api-access/webhooks")
def new_hook(body: HookIn, user: User = Depends(manage), db: Session = Depends(get_db)):
    try:
        w, secret = public_api.create_webhook(db, user, body.url, body.events)
    except public_api.ApiError_ as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return {**public_api.webhook_view(db, w), "secret": secret, "note": "سر التوقيع يظهر مرة واحدة؛ احفظه في النظام المستقبِل."}


@router.delete("/api-access/webhooks/{wid}")
def delete_hook(wid: int, user: User = Depends(manage), db: Session = Depends(get_db)):
    from marsad.audit import record

    w = db.get(Webhook, wid)
    if w is None:
        raise HTTPException(404, "غير موجود")
    w.active = False
    record(db, user, "api.webhook.disable", "webhook", str(w.id), None, {"url": w.url})
    db.commit()
    return {"ok": True}


@router.post("/api-access/webhooks/{wid}/test")
def test_hook(wid: int, user: User = Depends(manage), db: Session = Depends(get_db)):
    from marsad.models.org import WebhookDelivery

    w = db.get(Webhook, wid)
    if w is None or not w.active:
        raise HTTPException(404, "غير موجود")
    db.add(WebhookDelivery(webhook_id=w.id, event="ping", payload={"event": "ping", "data": {"message": "اختبار من مرصد التحقق"}}))
    db.flush()
    r = public_api.deliver(db)
    db.commit()
    return {**r, "webhook": public_api.webhook_view(db, w)}


@router.get("/api-access/openapi.json")
def v1_openapi(_: User = Depends(current_user)):
    return get_openapi(title="مرصد التحقق — الواجهة البرمجية العامة", version="1", routes=v1.routes,
                       description="كل طلب يحمل Authorization: Bearer <الرمز>. الأحكام دون أسماء الصحفيين.")


# ---------- الواجهة البرمجية العامة (برموز الوصول) ----------

def token(scope: str, read: bool = False):
    """الرمز في الترويسة، بصلاحيته، ومن عنوان مسموح (إن حدّد المدير عناوين). القراءة بحد في الدقيقة لكل رمز."""
    def dep(request: Request, authorization: str | None = Header(None), db: Session = Depends(get_db)) -> ApiToken:
        try:
            t = public_api.authenticate(db, authorization, scope, ip=request.client.host if request.client else "")
        except PermissionError as e:
            code, msg = str(e).split("|", 1)
            db.commit()
            raise HTTPException(int(code), msg) from None
        db.commit()
        if read and not public_api.read_rate_ok(t):
            raise HTTPException(429, f"تجاوز الرمز حد القراءة ({public_api.READS_PER_MINUTE} طلبًا في الدقيقة). خفّف السحب.",
                                headers={"Retry-After": "60"})
        return t

    return dep


def _since(since: str | None) -> datetime | None:
    if not since:
        return None
    try:
        return datetime.fromisoformat(since.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(422, "since بصيغة ISO 8601، مثل 2026-11-01T00:00:00Z") from None


@v1.get("/verdicts", summary="الأحكام المعتمدة (الأحدث أولًا)")
def v1_verdicts(since: str | None = None, limit: int = 100, t: ApiToken = Depends(token("verdicts.read", read=True)),
                db: Session = Depends(get_db)):
    q = select(Verdict).where(Verdict.status == "approved").order_by(Verdict.approved_at.desc()).limit(min(max(limit, 1), 500))
    s = _since(since)
    if s:
        q = q.where(Verdict.approved_at >= s)
    from marsad.observatory import public_out

    rows = []
    for v in db.scalars(q).all():
        c = db.get(Claim, v.claim_id)
        if c is not None and claims_core.current_verdict(c, approved_only=True).id == v.id:
            rows.append((c, v))
    hide = public_api.withheld(db, [c for c, _ in rows])  # السري والمرتبط بتحقيق لا يخرج من هنا أيضًا (كما في /claims)
    pub = public_out.public_people(db)
    return {"verdicts": [{**public_api.partner_payload(db, c, v, public=pub), "ref": public_api.canary(t, c.id)}
                         for c, v in rows if c.id not in hide]}


def _claim_public(c: Claim, db: Session | None = None) -> dict:
    """الشائعة كما يراها الشريك: النص والشرح والقائل بعد فحص الخصوصية الآلي، ومعها إشعار التصحيح."""
    from marsad.observatory import public_out

    v = claims_core.current_verdict(c, approved_only=True)
    pt = (lambda t: public_out.partner_text(db, c, t)) if db is not None else (lambda t: t)
    out = {"id": c.id, "text": pt(c.text), "speaker": pt(c.speaker) if c.speaker else "", "status": c.status,
           "first_seen_at": c.first_seen_at.isoformat() if c.first_seen_at else None, "created_at": c.created_at.isoformat(),
           "verdict": None if v is None else {"label": v.label, "evidence_grade": v.evidence_grade, "explanation": pt(v.explanation or ""),
                                              "approved_at": v.approved_at.isoformat() if v.approved_at else None}}
    if v is not None and db is not None:
        corr = public_api.partner_payload(db, c, v).get("correction")
        if corr:
            out["verdict"]["correction"] = corr
    return out


def _own(c: Claim, t: ApiToken) -> bool:
    m = c.meta or {}
    return m.get("api_token_id") == t.id or (m.get("api_token_id") is None and m.get("api_token") == t.name)


def _partner_can_see(c: Claim, t: ApiToken) -> bool:
    """الشريك يرى ما أرسله هو، والشائعات ذات الحكم المعتمد. ما قيد الفرز أو المستبعد لا يراه غير صاحبه أبدًا،
    وما قيد التحقق (لم يُعتمد حكمه) لا يراه إلا رمز يملك «claims.read.open»."""
    if _own(c, t):
        return True
    if c.status in ("triage", "dismissed"):
        return False
    if claims_core.current_verdict(c, approved_only=True) is not None:
        return True
    return "claims.read.open" in (t.scopes or [])


@v1.get("/claims", summary="الشائعات (الأحدث أولًا)")
def v1_claims(since: str | None = None, limit: int = 100, t: ApiToken = Depends(token("claims.read", read=True)),
              db: Session = Depends(get_db)):
    """ما أرسله هذا الرمز، والشائعات ذات الحكم المعتمد (وقيد التحقق لمن يملك claims.read.open).
    لا تظهر هنا الادّعاءات المرتبطة بتحقيق ولا المعلّمة سرية (public_api.withheld)."""
    limit = min(max(limit, 1), 500)
    s = _since(since)
    out, offset = [], 0
    while len(out) < limit and offset < 20000:
        q = select(Claim).order_by(Claim.created_at.desc(), Claim.id.desc()).offset(offset).limit(limit * 2)
        if s:
            q = q.where(Claim.created_at >= s)
        rows = db.scalars(q).all()
        if not rows:
            break
        hide = public_api.withheld(db, rows)
        out += [c for c in rows if c.id not in hide and _partner_can_see(c, t)]
        offset += len(rows)
    return {"claims": [{**_claim_public(c, db), "ref": public_api.canary(t, c.id)} for c in out[:limit]]}


@v1.get("/claims/{cid}", summary="شائعة واحدة بحكمها المعتمد")
def v1_claim(cid: int, t: ApiToken = Depends(token("claims.read", read=True)), db: Session = Depends(get_db)):
    c = _claim(db, cid)
    if public_api.withheld(db, [c]) or not _partner_can_see(c, t):
        raise HTTPException(404, "غير موجود")
    return {**_claim_public(c, db), "ref": public_api.canary(t, c.id)}


class V1ClaimIn(BaseModel):
    text: str = Field(..., min_length=10, max_length=4000)
    speaker: str = Field("", max_length=300)
    source_url: str = Field("", max_length=1000)


@v1.post("/claims", summary="تسجيل شائعة ليُتحقق منها", status_code=201)
def v1_create(body: V1ClaimIn, t: ApiToken = Depends(token("claims.write")), db: Session = Depends(get_db)):
    from marsad.audit import record
    from marsad.models.claims import Evidence

    try:
        public_api.take_quota(db, t)
    except PermissionError as e:
        code, msg = str(e).split("|", 1)
        db.commit()
        raise HTTPException(int(code), msg) from None
    try:
        c = claims_core.create_claim(db, None, body.text, speaker=body.speaker, origin="api")
    except claims_core.ClaimError as e:
        raise HTTPException(422, str(e)) from None
    c.meta = {**(c.meta or {}), "api_token": t.name, "api_token_id": t.id}
    c.status = "triage"  # «بانتظار الفرز»: لا تدخل قائمة الصحفيين قبل أن يقبلها محرّر
    if body.source_url.startswith(("http://", "https://")):
        db.add(Evidence(claim_id=c.id, kind="link", title=f"المصدر كما أرسله {t.name}", url=body.source_url[:1000]))
    record(db, None, "api.claim.create", "claim", str(c.id), None, {"token": t.name})
    db.commit()
    return _claim_public(c)


# ---------- سجل التصحيحات ----------

def correction_readers(user: User = Depends(current_user)) -> User:
    """من يعمل على الشائعات، والباحث (يقرأ البيانات): سجل التصحيحات للقراءة (r1 #11)."""
    if not ({"claims.create", "verdicts.propose", "verdicts.approve", "monitor.view"} & effective_permissions(user)):
        raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
    return user


@router.get("/corrections")
def list_corrections(_: User = Depends(correction_readers), db: Session = Depends(get_db)):
    return {"corrections": [corrections.view(db, k) for k in corrections.listing(db)], "public": corrections.is_public(db)}


class PublicIn(BaseModel):
    public: bool


@router.put("/corrections/public")
def set_public(body: PublicIn, user: User = Depends(require("system.manage")), db: Session = Depends(get_db)):
    set_setting(db, corrections.PUBLIC_KEY, body.public, user)
    db.commit()
    return {"public": body.public}


@router.put("/corrections/{kid}")
def toggle_one(kid: int, body: PublicIn, user: User = Depends(require("verdicts.approve")), db: Session = Depends(get_db)):
    from marsad.audit import record

    k = db.get(Correction, kid)
    if k is None:
        raise HTTPException(404, "غير موجود")
    k.public = body.public
    record(db, user, "correction.visibility", "correction", str(k.id), None, {"public": body.public})
    db.commit()
    return corrections.view(db, k)


@public.get("/public/corrections", include_in_schema=False)
def public_page(db: Session = Depends(get_db)):
    if not corrections.is_public(db):
        from marsad.core.public_page import unavailable

        return unavailable(db)
    return HTMLResponse(corrections.public_html(db),
                        headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})


@public.get("/public/corrections.json", include_in_schema=False)
def public_json(request: Request, db: Session = Depends(get_db)):
    if not corrections.is_public(db):
        raise HTTPException(404, "غير موجود")
    return {"corrections": [corrections.view(db, k, internal=False) for k in corrections.listing(db, public_only=True)]}
