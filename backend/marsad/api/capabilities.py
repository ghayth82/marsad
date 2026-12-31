"""واجهات القدرات الجديدة (24 ديسمبر 2026): المطابقة بالمعنى، مطابقة البلاغات، حماية البيانات الشخصية، الجلسة المباشرة،
«الأجدر بالتحقق» في الرصد، أرشيف المراصد الشريكة، دقة المحركات، «ماذا فعلتُ اليوم»، والردود الجاهزة.

قاعدة واحدة في كل ما هنا: لا يُرسل شيء ولا يُنشر إلا بضغطة إنسان، والمطابقات اقتراحات والقرار للصحفي.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.api.deps import current_user, read_upload
from marsad.audit import record
from marsad.db import get_db
from marsad.models import User
from marsad.rbac.service import effective_permissions

router = APIRouter(prefix="/api", tags=["capabilities"])
public = APIRouter(prefix="/api", tags=["federation"])


def any_of(*permissions: str):
    def dep(user: User = Depends(current_user)) -> User:
        if not set(permissions) & effective_permissions(user):
            raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
        return user

    return dep


ADMIN = any_of("system.manage", "users.manage")
CLAIMS = any_of("claims.create", "verdicts.propose", "verdicts.approve")
MONITOR = any_of("monitor.view")


def _404(what: str = "غير موجود"):
    raise HTTPException(404, what)


# ---------- 1. المطابقة بالمعنى ----------

class SemanticIn(BaseModel):
    enabled: bool | None = None
    model: str | None = None
    threshold: float | None = Field(None, ge=0.5, le=0.99)


@router.get("/semantic")
def semantic_status(_: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad import semantic

    return semantic.status(db)


@router.put("/semantic")
def semantic_save(body: SemanticIn, actor: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad import semantic

    try:
        cfg = semantic.save_config(db, actor, body.model_dump(exclude_none=True))
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    record(db, actor, "semantic.config", "setting", semantic.CONFIG, None, cfg)
    db.commit()
    return semantic.status(db)


@router.post("/semantic/index")
def semantic_index(_: User = Depends(ADMIN), db: Session = Depends(get_db)):
    """يحسب متجهات ما لم يُحسب الآن (العامل يفعل ذلك كل ربع ساعة)."""
    from marsad import semantic

    n = semantic.index_pending(db, limit=2000)
    db.commit()
    return {"indexed": n, **semantic.status(db)}


# ---------- 2. مطابقة البلاغات ----------

def _tip(db: Session, tid: int):
    from marsad.models.tools import Tip

    return db.get(Tip, tid) or _404("البلاغ غير موجود")


@router.get("/tips/{tid}/matches")
def tip_matches(tid: int, refresh: bool = False, _: User = Depends(any_of("claims.create")), db: Session = Depends(get_db)):
    from marsad import tipline

    t = _tip(db, tid)
    if refresh or t.matches is None:
        tipline.compute(db, t)
        db.commit()
    return {"tip": t.code, "can_reply": t.chat_ref is not None, "status": t.status, "matches": tipline.suggestions(db, t)}


class TipReplyIn(BaseModel):
    claim_id: int
    text: str = Field("", max_length=3500)
    confirmed: bool = False  # «تأكدتُ أن الوقائع لم تتغير» لحكم قديم أو وقائع مختلفة (K2)


@router.post("/tips/{tid}/reply-match")
def tip_reply_match(tid: int, body: TipReplyIn, user: User = Depends(any_of("claims.create")), db: Session = Depends(get_db)):
    """يرسل الرد الجاهز بعد أن يراجعه المحرّر ويضغط «أرسل الرد»."""
    from marsad import tipline
    from marsad.tools import tips as tips_mod

    try:
        t = tipline.send_match(db, user, _tip(db, tid), body.claim_id, body.text, body.confirmed)
    except tipline.TiplineError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return tips_mod.view(t)


# ---------- 3. حماية البيانات الشخصية ----------

class PdplConfigIn(BaseModel):
    dpo_name: str | None = Field(None, max_length=300)
    dpo_contact: str | None = Field(None, max_length=300)
    dsr_days: int | None = Field(None, ge=1, le=90)


@router.get("/pdpl")
def pdpl_overview(_: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad import pdpl
    from marsad.models.capabilities import BreachIncident, DataSubjectRequest

    reqs = db.scalars(select(DataSubjectRequest).order_by(DataSubjectRequest.id.desc()).limit(300)).all()
    br = db.scalars(select(BreachIncident).order_by(BreachIncident.id.desc()).limit(50)).all()
    return {"disclaimer": pdpl.DISCLAIMER, "config": pdpl.config(db), "kinds": pdpl.KINDS, "statuses": pdpl.STATUSES,
            "requests": [pdpl.request_view(r) for r in reqs], "retention": pdpl.preview(db),
            "breaches": [pdpl.breach_view(b) for b in br]}


@router.put("/pdpl/config")
def pdpl_config(body: PdplConfigIn, actor: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad import pdpl

    try:
        cfg = pdpl.save_config(db, actor, body.model_dump(exclude_none=True))
    except pdpl.PdplError as e:
        raise HTTPException(422, str(e)) from None
    record(db, actor, "pdpl.config", "setting", pdpl.CONFIG, None, cfg)
    db.commit()
    return cfg


class DsrIn(BaseModel):
    kind: str
    subject_name: str = Field(min_length=2, max_length=300)
    subject_contact: str = Field("", max_length=300)
    identifiers: list[str] = Field(default_factory=list, max_length=10)
    details: str = Field("", max_length=4000)
    received_at: datetime | None = None


@router.post("/pdpl/requests")
def pdpl_request(body: DsrIn, actor: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad import pdpl

    try:
        r = pdpl.create_request(db, actor, body.kind, body.subject_name, body.subject_contact, body.identifiers, body.details,
                                body.received_at)
    except pdpl.PdplError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return pdpl.request_view(r)


class DsrUpdateIn(BaseModel):
    status: str | None = None
    note: str = Field("", max_length=1000)


def _dsr(db: Session, rid: int):
    from marsad.models.capabilities import DataSubjectRequest

    return db.get(DataSubjectRequest, rid) or _404("الطلب غير موجود")


@router.patch("/pdpl/requests/{rid}")
def pdpl_request_update(rid: int, body: DsrUpdateIn, actor: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad import pdpl

    try:
        r = pdpl.update_request(db, actor, _dsr(db, rid), body.status, body.note)
    except pdpl.PdplError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return pdpl.request_view(r)


@router.get("/pdpl/requests/{rid}/find")
def pdpl_find(rid: int, actor: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad import pdpl

    r = _dsr(db, rid)
    found = pdpl.find_person(db, r.identifiers or [r.subject_name], actor)  # أرقام المرسلين لمن يُسمح له فقط (D2)
    db.commit()  # إظهار رقم مرسل يُسجَّل
    return {"request": pdpl.request_view(r), "found": found}


@router.get("/pdpl/requests/{rid}/export")
def pdpl_export(rid: int, fmt: str = "docx", actor: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad import pdpl
    from marsad.core import exports as ex

    r = _dsr(db, rid)
    record(db, actor, "pdpl.export", "dsr", r.code, None, {"fmt": fmt})
    db.commit()
    return ex.respond(pdpl.person_doc(db, r, actor), fmt if fmt in ("docx", "print", "text") else "docx", ex.context(db), key="reports",
                      label="بيانات شخص", title=f"طلب {r.code}")


class RetentionIn(BaseModel):
    values: dict[str, int | None]


@router.put("/pdpl/retention")
def pdpl_retention(body: RetentionIn, actor: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad import pdpl

    try:
        pdpl.save_retention(db, actor, body.values)
    except (pdpl.PdplError, ValueError) as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return {"retention": pdpl.preview(db)}


class RetentionRunIn(BaseModel):
    confirm: str = ""


@router.post("/pdpl/retention/{key}/run")
def pdpl_retention_run(key: str, body: RetentionRunIn, actor: User = Depends(ADMIN), db: Session = Depends(get_db)):
    """ينفّذ مدة الاحتفاظ لنوع واحد. يحتاج كتابة «نفّذ» تأكيدًا (لا تنفيذ تلقائي)."""
    from marsad import pdpl

    if body.confirm.strip() not in ("نفّذ", "نفذ"):
        raise HTTPException(422, "اكتب «نفّذ» لتأكيد التنفيذ")
    try:
        r = pdpl.execute(db, actor, key)
    except pdpl.PdplError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return {**r, "retention": pdpl.preview(db)}


class BreachIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    description: str = Field("", max_length=4000)
    discovered_at: datetime | None = None


@router.post("/pdpl/breaches")
def pdpl_breach(body: BreachIn, actor: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad import pdpl

    try:
        b = pdpl.create_breach(db, actor, body.title, body.description, body.discovered_at)
    except pdpl.PdplError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return pdpl.breach_view(b)


class StepIn(BaseModel):
    step: str
    done: bool = True


@router.post("/pdpl/breaches/{bid}/step")
def pdpl_breach_step(bid: int, body: StepIn, actor: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad import pdpl
    from marsad.models.capabilities import BreachIncident

    b = db.get(BreachIncident, bid) or _404("الحادثة غير موجودة")
    try:
        pdpl.tick_step(db, actor, b, body.step, body.done)
    except pdpl.PdplError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return pdpl.breach_view(b)


@router.get("/pdpl/records")
def pdpl_records(fmt: str = "docx", _: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad import pdpl
    from marsad.core import exports as ex

    return ex.respond(pdpl.records_doc(db), fmt if fmt in ("docx", "print", "text") else "docx", ex.context(db), key="reports",
                      label="سجل أنشطة المعالجة", title="حماية البيانات الشخصية")


# ---------- 4. الجلسة المباشرة ----------

class LiveIn(BaseModel):
    title: str = Field("", max_length=300)
    source: str = "mic"
    media_id: int | None = None


def _live(db: Session, sid: int, user: User):
    from marsad.models.capabilities import LiveSession

    s = db.get(LiveSession, sid) or _404("الجلسة غير موجودة")
    if s.created_by not in (None, user.id) and "verdicts.approve" not in effective_permissions(user):
        raise HTTPException(403, "هذه جلسة زميل؛ يفتحها صاحبها أو المحرّر")
    return s


@router.get("/live-sessions")
def live_list(user: User = Depends(CLAIMS), db: Session = Depends(get_db)):
    from marsad import livesession
    from marsad.models.capabilities import LiveSession

    q = select(LiveSession).order_by(LiveSession.id.desc()).limit(50)
    if "verdicts.approve" not in effective_permissions(user):
        q = q.where(LiveSession.created_by == user.id)
    return {"sessions": [livesession.view(db, s, with_segments=False) for s in db.scalars(q)],
            "transcription": livesession.availability()}


@router.post("/live-sessions")
def live_create(body: LiveIn, user: User = Depends(CLAIMS), db: Session = Depends(get_db)):
    from marsad import livesession

    try:
        s = livesession.create(db, user, body.title, body.source, body.media_id)
        out = livesession.from_media(db, user, s, body.media_id) if body.source == "file" and body.media_id else None
    except livesession.LiveError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return {**livesession.view(db, s), "result": out}


@router.get("/live-sessions/{sid}")
def live_get(sid: int, user: User = Depends(CLAIMS), db: Session = Depends(get_db)):
    from marsad import livesession

    return livesession.view(db, _live(db, sid, user))


@router.post("/live-sessions/{sid}/chunk")
def live_chunk(sid: int, file: UploadFile = File(...), offset: float = Form(0.0), user: User = Depends(CLAIMS),
               db: Session = Depends(get_db)):
    from marsad import livesession

    s = _live(db, sid, user)
    raw = read_upload(file, livesession.MAX_CHUNK, "القطعة أكبر من المسموح")
    try:
        r = livesession.add_chunk(db, s, raw, file.filename or "chunk.webm", max(0.0, offset))
    except livesession.LiveError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return r


class LiveTextIn(BaseModel):
    text: str = Field(min_length=3, max_length=20000)
    at: float | None = Field(None, ge=0)


@router.post("/live-sessions/{sid}/text")
def live_text(sid: int, body: LiveTextIn, user: User = Depends(CLAIMS), db: Session = Depends(get_db)):
    from marsad import livesession

    s = _live(db, sid, user)
    try:
        rows = livesession.add_text(db, s, body.text, body.at)
    except livesession.LiveError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return {"segments": [livesession.seg_view(r) for r in rows]}


class LiveClaimIn(BaseModel):
    text: str = Field("", max_length=4000)
    speaker: str = Field("", max_length=300)


@router.post("/live-sessions/{sid}/segments/{gid}/claim")
def live_claim(sid: int, gid: int, body: LiveClaimIn, user: User = Depends(any_of("claims.create")), db: Session = Depends(get_db)):
    from marsad import livesession
    from marsad.claims.core import ClaimError
    from marsad.models.capabilities import LiveSegment

    s = _live(db, sid, user)
    seg = db.get(LiveSegment, gid)
    if seg is None or seg.session_id != s.id:
        _404("الجملة غير موجودة")
    try:
        c = livesession.to_claim(db, user, s, seg, body.text, body.speaker)
    except (livesession.LiveError, ClaimError) as e:
        raise HTTPException(422, str(e)) from None
    record(db, user, "live.claim", "claim", str(c.id), None, {"session": s.id, "segment": seg.id})
    db.commit()
    return {"claim_id": c.id, "link": f"/claims/{c.id}"}


@router.post("/live-sessions/{sid}/end")
def live_end(sid: int, user: User = Depends(CLAIMS), db: Session = Depends(get_db)):
    from marsad import livesession

    s = livesession.end(db, user, _live(db, sid, user))
    db.commit()
    return livesession.view(db, s)


# ---------- 5. «الأجدر بالتحقق» في الرصد ----------

@router.get("/worthy-items")
def worthy_items(q: str = "", status: str | None = None, date_from: datetime | None = None, date_to: datetime | None = None,
                 limit: int = 60, _: User = Depends(MONITOR), db: Session = Depends(get_db)):
    """أحدث 400 خبر في الفترة، مرتبة بدرجة «جدارة التحقق» مع أسبابها. الترتيب لا يحكم على صحة الخبر."""
    from marsad import search as search_mod
    from marsad import estimates, worthiness, worthiness_model
    from marsad.api.sources import item_out

    if status and status not in ("live", "edited", "deleted"):
        raise HTTPException(422, "حالة غير معروفة")
    rows, total, how = search_mod.search(db, q, status=status, date_from=date_from, date_to=date_to, limit=400, offset=0, by="captured")
    reach, in_campaign = _item_reach(db, rows)
    learned = worthiness_model.load(db)
    scored = []
    for i in rows:
        text = f"{i.title}. {(i.text or '')[:1200]}"
        s = worthiness.score(text)
        lm = worthiness_model.predict(learned, text) if learned else None
        check = s["score"] if lm is None else round(0.7 * s["score"] + 0.3 * lm["p"], 2)
        r, camp = reach.get(i.id, 0), i.id in in_campaign
        scored.append((worthiness.priority(check, s["harm"], r, camp), i, s, check, r, camp, lm))
    scored.sort(key=lambda x: (-x[0], -(x[1].id or 0)))
    out = []
    for pr, i, s, check, r, camp, lm in scored[:max(1, min(limit, 200))]:
        rs = s["reasons"]
        why_top = worthiness.top_reasons(s, r, camp)
        if lm and lm["words"]:
            why_top.append("تعلّم من قرارات المكتب: " + "، ".join(lm["words"][:3]))
        out.append({**item_out(i), "worthiness": check, "priority": pr, "harm": s["harm"], "harm_reasons": s["harm_reasons"],
                    "reach": r, "in_campaign": camp, "reasons": [x for x in rs if x != "رأي لا واقعة"],
                    "why": worthiness.explain(rs), "why_top": why_top,
                    "estimate": estimates.worthiness(check, rs, lm, s["score"] if lm else None),
                    "harm_estimate": estimates.harm(s["harm"], s["harm_reasons"])})
    return {"total": min(total, 400), "engine": how, "by": "worthy", "items": out, "learned": bool(learned),
            "note": "الترتيب: قابلية الفحص (رقم، نسبة، جهة رسمية، حكم مطلق…) × «خطر محتمل» (صحة، أطفال، مال، سلامة، تحريض، "
                    "ضغط للنشر) × الانتشار (عدد الجهات، الحملات المنسّقة). يقول أين يوجد ما يُفحص أولًا، لا ما هو كاذب."}


def _item_reach(db: Session, rows) -> tuple[dict[int, int], set[int]]:
    """الانتشار لكل خبر: عدد الجهات الأخرى في قصته، وهل هو ضمن حملة منسّقة لم تُستبعد (قراءة فقط)."""
    from sqlalchemy import func

    from marsad.models import Campaign, Item, Source

    ids = [i.id for i in rows]
    stories = {i.id: i.story_id for i in rows if i.story_id}
    per_story: dict[int, int] = {}
    if stories:
        q = (select(Item.story_id, func.count(func.distinct(Source.outlet_id))).join(Source, Source.id == Item.source_id)
             .where(Item.story_id.in_(set(stories.values()))).group_by(Item.story_id))
        per_story = {sid: n for sid, n in db.execute(q).all()}
    reach = {iid: max(0, per_story.get(sid, 1) - 1) for iid, sid in stories.items()}
    camp: set[int] = set()
    if ids:
        idset = set(ids)
        for item_ids in db.scalars(select(Campaign.item_ids).where(Campaign.status != "dismissed")
                                   .order_by(Campaign.id.desc()).limit(300)):
            camp |= idset & set(item_ids or [])
    return reach, camp


# ---------- 6. أرشيف المراصد الشريكة ----------

@public.get("/federation/feed")
def federation_feed(request: Request, db: Session = Depends(get_db)):
    """موجز الأحكام المعتمدة المنشورة للشركاء (ClaimReview). مطفأ افتراضيًا، ولا يُفتح إلا برمز الشريك نفسه
    في الترويسة Authorization: Bearer (الرمز في الرابط يُرفض: يبقى في سجلات الوسطاء)."""
    from marsad import federation

    bearer = (request.headers.get("authorization") or "")
    tok = bearer[7:].strip() if bearer.lower().startswith("bearer ") else ""
    if request.query_params.get("token") and not tok:
        raise HTTPException(400, "أرسل الرمز في الترويسة Authorization: Bearer <الرمز>، لا في الرابط")
    if federation.token_owner(db, tok, touch=True) is None:
        raise HTTPException(404, "غير موجود")
    db.commit()
    return federation.feed(db)


@router.get("/federation")
def federation_overview(_: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad import federation
    from marsad.models.capabilities import PartnerFeed

    pend = federation.pending_changes(db)
    count: dict[int, int] = {}
    for x in pend:
        count[x["feed_id"]] = count.get(x["feed_id"], 0) + 1
    return {"outgoing": federation.outgoing_view(db), "pending": pend,
            "feeds": [federation.feed_view(f, count.get(f.id, 0)) for f in db.scalars(select(PartnerFeed).order_by(PartnerFeed.id))]}


class PartnerTokenIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)


@router.post("/federation/outgoing/tokens")
def federation_token_add(body: PartnerTokenIn, actor: User = Depends(ADMIN), db: Session = Depends(get_db)):
    """رمز لشريك واحد باسمه. يظهر مرة واحدة."""
    from marsad import federation

    try:
        view, token = federation.add_partner_token(db, actor, body.name)
    except federation.FederationError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return {**view, "token": token}


@router.delete("/federation/outgoing/tokens/{tid}")
def federation_token_revoke(tid: str, actor: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad import federation

    try:
        view = federation.revoke_partner_token(db, actor, tid)
    except federation.FederationError as e:
        raise HTTPException(404, str(e)) from None
    db.commit()
    return view


class ChangeIn(BaseModel):
    accept: bool


@router.post("/federation/changes/{pid}")
def federation_change(pid: int, body: ChangeIn, actor: User = Depends(ADMIN), db: Session = Depends(get_db)):
    """«تغيّرت أحكام الشريك»: المدير يقبل الحكم الجديد أو يرفضه (يبقى الحكم السابق ظاهرًا)."""
    from marsad import federation

    try:
        r = federation.decide_change(db, actor, pid, body.accept)
    except federation.FederationError as e:
        raise HTTPException(404, str(e)) from None
    db.commit()
    return r


class OutgoingIn(BaseModel):
    enabled: bool
    new_token: bool = False
    partner: str = Field("", max_length=120)


@router.put("/federation/outgoing")
def federation_outgoing(body: OutgoingIn, actor: User = Depends(ADMIN), db: Session = Depends(get_db)):
    """تشغيل الموجز الصادر بضغطة المدير. الرمز يظهر مرة واحدة فقط ليعطيه للشريك بنفسه."""
    from marsad import federation

    view, token = federation.set_outgoing(db, actor, body.enabled, body.new_token, body.partner)
    db.commit()
    return {**view, "token": token}


class FeedIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    url: str = Field("", max_length=1000)
    token: str = Field("", max_length=500)


@router.post("/federation/feeds")
def federation_add(body: FeedIn, actor: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad import federation

    try:
        f = federation.add_feed(db, actor, body.name, body.url, body.token)
        result = None
        if f.url:
            try:
                result = federation.fetch_feed(db, f)
            except federation.FederationError as e:
                result = {"error": str(e)}
    except federation.FederationError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return {**federation.feed_view(f), "result": result}


@router.post("/federation/feeds/{fid}/import")
def federation_import(fid: int, file: UploadFile | None = File(None), actor: User = Depends(ADMIN), db: Session = Depends(get_db)):
    """جلب الموجز الآن (للشريك برابط)، أو استيراد ملف JSON (للشريك بملف)."""
    from marsad import federation
    from marsad.models.capabilities import PartnerFeed

    f = db.get(PartnerFeed, fid) or _404("الشريك غير موجود")
    try:
        if file is not None:
            raw = read_upload(file, federation.MAX_FEED, "الملف أكبر من 5 ميغابايت")
            r = federation.import_items(db, f, federation.parse_feed(raw))
        else:
            r = federation.fetch_feed(db, f)
    except federation.FederationError as e:
        db.commit()  # حالة الجلب الأخيرة تُحفظ
        raise HTTPException(422, str(e)) from None
    record(db, actor, "federation.import", "partner_feed", str(f.id), None, r)
    db.commit()
    return {**federation.feed_view(f, len(federation.pending_changes(db, f))), "result": r}


class FeedPatchIn(BaseModel):
    enabled: bool


@router.patch("/federation/feeds/{fid}")
def federation_toggle(fid: int, body: FeedPatchIn, actor: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad import federation
    from marsad.models.capabilities import PartnerFeed

    f = db.get(PartnerFeed, fid) or _404("الشريك غير موجود")
    f.enabled = body.enabled
    record(db, actor, "federation.feed_add", "partner_feed", str(f.id), None, {"enabled": f.enabled})
    db.commit()
    return federation.feed_view(f)


@router.delete("/federation/feeds/{fid}")
def federation_remove(fid: int, actor: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad.models.capabilities import PartnerFeed

    f = db.get(PartnerFeed, fid) or _404("الشريك غير موجود")
    record(db, actor, "federation.feed_remove", "partner_feed", str(f.id), {"name": f.name}, None)
    db.delete(f)
    db.commit()
    return {"ok": True}


# ---------- 7. دقة المحركات ----------

@router.get("/insights/engine-accuracy")
def engine_accuracy(by: str = "task", fmt: str = "", _: User = Depends(any_of("engines.use", "engines.manage", "stats.view")),
                    db: Session = Depends(get_db)):
    from marsad import insights

    d = insights.engine_accuracy(db, by)
    if fmt in ("xlsx", "csv", "docx", "print"):
        from marsad.core import exports as ex

        label = {"task": "المهمة", "dialect": "اللهجة", "topic": "الموضوع"}[d["by"]]
        rows = [{**r, "rate_pct": f"{round(r['rate'] * 100)}٪" if r["rate"] is not None else "—"} for r in d["rows"]]
        t = ex.Table(f"اتفاق المحركات مع الصحفيين حسب {label}",
                     [("engine", "المحرك"), ("group", label), ("task", "المهمة (مفتاح)"), ("agree", "اتفق"), ("total", "من"),
                      ("rate_pct", "النسبة")], rows, {"note": d["note"]})
        return ex.respond(t, fmt, ex.context(db), key="reports", label="دقة المحركات", title=label)
    return d


# ---------- 9. الردود الجاهزة ----------

@router.get("/claims/{cid}/replies")
def claim_replies(cid: int, _: User = Depends(CLAIMS), db: Session = Depends(get_db)):
    from marsad import insights
    from marsad.models.claims import Claim

    c = db.get(Claim, cid) or _404()
    try:
        return insights.reply_templates(db, c)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


# ---------- 10. «ماذا فعلتُ اليوم» ----------

@router.get("/me/day")
def my_day(date: str = "", fmt: str = "", note: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad import insights
    from marsad.core import exports as ex

    ctx = ex.context(db)
    day = None
    if date:
        try:
            day = datetime.fromisoformat(date).replace(tzinfo=ctx.tz, hour=12)
        except ValueError:
            raise HTTPException(422, "تاريخ غير صحيح") from None
    log = insights.day_log(db, user, day, ctx.tz)
    if fmt in ("docx", "print", "text"):
        return ex.respond(insights.day_doc(db, user, log, note[:4000]), fmt, ctx, key="reports", label="سجل التسليم", title=log["date"])
    from marsad.newsroom import shifts

    return {**log, "open": shifts.snapshot_lines(shifts.snapshot(db, user), ctx.tz)}  # ما بقي مفتوحًا فعلًا (K5 B9)


# ---------- النماذج الاختيارية (المعنى والتفريغ) في «المساعد الذكي» ----------

@router.get("/optional-models")
def optional_models(_: User = Depends(any_of("engines.use", "engines.manage", "system.manage")), db: Session = Depends(get_db)):
    """نماذج «المعنى» و«تفريغ الكلام» الصغيرة المجانية: تُنزَّل من نسخ غيث ببصمتها (/api/engines/local/{id}/download)."""
    from marsad import livesession, semantic
    from marsad.engines import local

    def row(m: dict) -> dict:
        return {**{k: m.get(k) for k in ("id", "name", "family", "size_gb", "license", "license_note", "languages", "arabic",
                                          "strengths", "limits", "mirrored", "kind")},
                "installed": local.installed(m), "download": local.download_state(m["id"])}

    return {"embedding": [row(m) for m in local.embedding_catalog()], "speech": [row(m) for m in local.speech_catalog()],
            "semantic": {k: v for k, v in semantic.status(db).items() if k in ("enabled", "ready", "reason", "model")},
            "transcription": livesession.availability(), "whisper_binary": bool(livesession.whisper_binary()),
            "llama_binary": bool(local.server_binary())}
