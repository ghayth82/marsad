"""الشائعات (الشاشة 5) وبطاقة الشائعة (الشاشة 6)."""

from __future__ import annotations

from collections import Counter
from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad.api.deps import current_user, require
from marsad.audit import record
from marsad.claims import core
from marsad.db import get_db, utcnow
from marsad.engines import service as engines
from marsad.models import User
from marsad.models.claims import Claim, Evidence
from marsad.models.engines import Notification
from marsad.models.monitoring import Item, Outlet
from marsad.rbac.service import PermissionError_, effective_permissions
from marsad.text import clean_input, normalize_ar
from marsad.text import dialect_tag as _dialect_tag
from marsad.text import search_terms

router = APIRouter(prefix="/api", tags=["claims"])
create = require("claims.create")
export = require("data.export")


def viewer(user: User = Depends(current_user)) -> User:
    if not ({"monitor.view", "claims.create", "verdicts.approve"} & effective_permissions(user)):
        raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
    return user


def _role(db: Session, c: Claim, e: Evidence) -> str:
    """«مصدر الحكم» أو «أصل الشائعة» (r2 B1): ما اختاره الصحفي، وإلا القاعدة في deskx/public."""
    from marsad.deskx.public import evidence_role

    return evidence_role(db, c, e)


def _404():
    raise HTTPException(404, "غير موجود")


def _v(v, notes: dict | None = None):
    n = (notes or {}).get(str(v.id)) or {} if v is not None else {}
    return None if v is None else {"status_ar": core.VERDICT_STATUS_AR.get(v.status, v.status), "note": n.get("note", ""), "id": v.id, "label": v.label,
                                   "sublabel": v.sublabel or "", "published_url": v.published_url or "", "evidence_grade": v.evidence_grade, "explanation": v.explanation,
                                   "status": v.status, "author_id": v.author_id, "approved_by": v.approved_by,
                                   "approved_at": v.approved_at.isoformat() if v.approved_at else None,
                                   "created_at": v.created_at.isoformat(), "engine_batch_id": v.engine_batch_id,
                                   "self_approved": bool((v.meta or {}).get("self_approved")),
                                   "published_url_inherited": bool((v.meta or {}).get("published_url_from"))}


def claim_row(c: Claim) -> dict:
    v = core.current_verdict(c)
    return {"id": c.id, "text": c.text, "status": c.status, "origin": c.origin, "speaker": c.speaker,
            "first_seen_at": c.first_seen_at.isoformat() if c.first_seen_at else None, "appearances": len(c.appearances),
            "returns": sum(a.kind == "return" for a in c.appearances), "verdict": _v(v), "tags": c.tags,
            "assignee_id": c.assignee_id, "priority": c.priority, "due_at": c.due_at.isoformat() if c.due_at else None,
            "has_approved": core.current_verdict(c, approved_only=True) is not None,
            # «تشبه #N» وعدد الروايات (E2)، و«فيه وسائط» من الوسوم
            "similar_to": ((c.meta or {}).get("similar_to") or {}).get("id"), "versions": len((c.meta or {}).get("versions") or []),
            "merged_into": (c.meta or {}).get("merged_into"), "created_at": c.created_at.isoformat() if c.created_at else None}


CLAIM_STATUSES = {"new", "assigned", "investigating", "proposed", "verdict", "dismissed", "archived", "triage", "merged"}  # triage: من شريك، بانتظار الفرز


@router.get("/claims")
def claims(q: str = "", status: str | None = None, limit: int = 50, mine: bool = False, priority: str | None = None,
           approved_today: bool = False, sort: str = "new", unassigned: bool = False, open_only: bool = False,
           user: User = Depends(viewer), db: Session = Depends(get_db)):
    """سجل الشائعات. فلاتر الفرز اليومي: «مسندة إليّ» (mine)، «عاجل» (priority=urgent)، «بانتظار الاعتماد» (status=proposed)،
    «معتمدة اليوم» (approved_today، بتوقيت عمّان)."""
    from marsad import search

    limit = max(1, min(limit, 300))
    if status and status not in CLAIM_STATUSES:
        raise HTTPException(422, "حالة غير معروفة")
    if priority and priority not in ("normal", "high", "urgent"):
        raise HTTPException(422, "أولوية غير معروفة")
    if sort not in TRIAGE_SORTS:
        raise HTTPException(422, "ترتيب غير معروف")
    narrowed = mine or priority or approved_today or unassigned or open_only
    hit = search.search_ids("claims", q, filters=[search.eq("status", status)] if status else None,
                            sort=["created_ts:desc"], limit=limit) if q.strip() and not narrowed else None

    def db_query(since=None):
        stmt = select(Claim).order_by(Claim.created_at.desc())
        if status:
            stmt = stmt.where(Claim.status == status)
        if mine:
            stmt = stmt.where(Claim.assignee_id == user.id)
        if unassigned:  # «لم تُسند بعد»: مفتوحة دون صاحب
            stmt = stmt.where(Claim.assignee_id.is_(None), Claim.status.in_(("new", "triage", "investigating")))
        if open_only:
            stmt = stmt.where(Claim.status.in_(OPEN_STATES))
        if priority:
            stmt = stmt.where(Claim.priority == priority)
        if approved_today:
            from datetime import datetime as _dt
            from zoneinfo import ZoneInfo

            from marsad.models.claims import Verdict

            tz = ZoneInfo("Asia/Amman")
            start = _dt.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
            stmt = stmt.where(Claim.id.in_(select(Verdict.claim_id).where(Verdict.status == "approved", Verdict.approved_at >= start)))
        if not status:  # ما أرسله شريك لا يختلط بقائمة الصحفيين قبل فرزه، والمدموجة تُفتح من الباقية
            stmt = stmt.where(Claim.status.notin_(("triage", "merged")))
        if since is not None:
            stmt = stmt.where(Claim.created_at >= since)
        if q:
            for t in search_terms(q):  # النص والقائل والأدلة والأحكام، بكل أشكال الكلمة (مدرسة/مدارس، تعطيل/تعطل)
                stmt = stmt.where(search.term_match([Claim.norm, Claim.search_norm], t))
        return list(db.scalars(stmt.limit(limit)))

    if hit is not None:  # Meilisearch: سريع مع أي عدد من الشائعات
        found = {c.id: c for c in db.scalars(select(Claim).where(Claim.id.in_(hit[0])))}
        rows = [found[i] for i in hit[0] if i in found and (status or found[i].status not in ("triage", "merged"))]
        # ما سُجّل للتو قد لا يكون فُهرس بعد (طابور الفهرسة مشغول): يُضاف من القاعدة في أول القائمة
        seen = {c.id for c in rows}
        fresh = [c for c in db_query(utcnow() - timedelta(minutes=10)) if c.id not in seen]
        return _triage(db, _with_names(db, [claim_row(c) for c in _travel((fresh + rows)[:limit], db, user)]), sort)
    return _triage(db, _with_names(db, [claim_row(c) for c in _travel(db_query(), db, user)]), sort)


TRIAGE_SORTS = {"new", "spread", "harm", "deadline"}
OPEN_STATES = ("new", "assigned", "investigating", "proposed", "triage")


def _triage(db: Session, rows: list[dict], sort: str) -> list[dict]:
    """الفرز (r5 #6): «خطر محتمل» على كل صف، والانتشار (الظهورات والبلاغات والتحويلات)، والمهلة بالساعات.
    الترتيب: الأحدث (الافتراضي)، الأوسع انتشارًا، الأخطر، الأقرب مهلة (والعاجل دون مهلة بمهلته الافتراضية: ست ساعات)."""
    from datetime import datetime as _dt

    from marsad import estimates, worthiness
    from marsad.deskx.turnaround import URGENT_SLA_H
    from marsad.models.tools import Tip

    ids = [r["id"] for r in rows]
    tips = dict(db.execute(select(Tip.claim_id, func.count(Tip.id)).where(Tip.claim_id.in_(ids or [-1])).group_by(Tip.claim_id)).all())
    now = utcnow()
    for r in rows:
        h = worthiness.harm(r["text"])
        r["harm"], r["harm_reasons"] = h["harm"], h["reasons"]
        r["harm_estimate"] = estimates.harm(h["harm"], h["reasons"])
        r["tips"] = tips.get(r["id"], 0)
        r["spread"] = r["appearances"] + r["tips"] + r.get("versions", 0)
        due = _dt.fromisoformat(r["due_at"]) if r.get("due_at") else None
        if due is None and r.get("priority") == "urgent" and r["status"] in OPEN_STATES and r.get("first_seen_at"):
            due = _dt.fromisoformat(r["first_seen_at"]) + timedelta(hours=URGENT_SLA_H)
            r["due_default"] = True
        if due is not None and due.tzinfo is None:
            due = due.replace(tzinfo=now.tzinfo)
        r["due_in_h"] = round((due - now).total_seconds() / 3600, 1) if due is not None and r["status"] in OPEN_STATES else None
    if sort == "spread":
        rows.sort(key=lambda r: (-r["spread"], -r["id"]))
    elif sort == "harm":
        rows.sort(key=lambda r: (-r["harm"], -r["spread"], -r["id"]))
    elif sort == "deadline":
        rows.sort(key=lambda r: (r["due_in_h"] is None, r["due_in_h"] if r["due_in_h"] is not None else 0, -r["id"]))
    return rows


def _place_for(e, user: User) -> dict:
    """موقع الصحفي في لقطة ميدانية بدقته للمحرّرين ولمن التقطها وحدهم؛ لغيرهم تقريبي (نحو 10 كم، K2)."""
    from marsad.deskx.field import coarse_data
    from marsad.rbac.service import effective_permissions

    d = e.data or {}
    if not d.get("field") or e.added_by == user.id or "verdicts.approve" in effective_permissions(user):
        return d
    return coarse_data(d)


def _travel(rows: list[Claim], db: Session, user: User) -> list[Claim]:
    """«القفل السريع»: الشائعات الحساسة (السرية، وما يذكر أشخاصًا عاديين، والمرتبطة بتحقيق) لا تظهر لصاحب القفل حتى يرفعه."""
    from marsad.claims import sensitivity

    hide = sensitivity.travel_hidden(db, user, rows)
    return [c for c in rows if c.id not in hide] if hide else rows


def _with_names(db: Session, rows: list[dict]) -> list[dict]:
    """اسم المُسند إليه على كل صف (يظهر بأحرفه الأولى في القائمة)."""
    ids = {r["assignee_id"] for r in rows if r.get("assignee_id")}
    names = {u.id: u.full_name or u.email.split("@")[0] for u in db.scalars(select(User).where(User.id.in_(ids or {-1})))}
    for r in rows:
        r["assignee"] = names.get(r.get("assignee_id"), "")
    return rows


class ClaimIn(BaseModel):
    text: str = Field(min_length=10, max_length=20000)
    # تنبيه الشبيهة (E2): "" يحفظ ويعلّم «تشبه #N» تلقائيًا إن وُجدت شبيهة قوية، "independent" «سجّلها مستقلة»،
    # "join" «ضمّها الآن» (لا شائعة جديدة: رواية للموجودة similar_id)
    on_similar: str = Field("", pattern="^(|independent|join)$")
    similar_id: int | None = None
    version_url: str = Field("", max_length=1000)
    # نفي رسمي لُصق (E3): يُحفظ دليلًا «بيان رسمي» مع الشائعة الجديدة
    denial_text: str = Field("", max_length=20000)
    denial_body: str = Field("", max_length=200)
    item_id: int | None = None
    original: str = Field("", max_length=20000)  # نص العربيزي الأصلي إن حوّله الصحفي إلى العربية قبل التسجيل
    speaker: str = Field("", max_length=300)
    tags: list[str] = []

    @field_validator("text")
    @classmethod
    def _text(cls, v: str) -> str:
        return clean_input(v, multiline=True)

    @field_validator("speaker")
    @classmethod
    def _speaker(cls, v: str) -> str:
        return clean_input(v)

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        return [t for t in (clean_input(x)[:60] for x in v) if t][:50]


@router.post("/claims")
def create_claim(body: ClaimIn, user: User = Depends(create), db: Session = Depends(get_db)):
    item = db.get(Item, body.item_id) if body.item_id else None
    if item is not None and (old := core.claim_for_item(db, item.id)) is not None:
        # «تحقق من هذا الخبر» على خبر مرتبط بادّعاء: يُفتح الادّعاء الموجود بدل تسجيل ثانٍ
        return {**claim_row(old), "existing": True,
                "message": "هذا الخبر مرتبط بشائعة مسجّلة من قبل؛ فتحنا بطاقتها بدل تسجيل شائعة ثانية."}
    from marsad.claims import duplicates as dup

    target = db.get(Claim, body.similar_id) if body.similar_id else None
    if body.on_similar == "join":  # «ضمّها الآن»: رواية للشائعة الموجودة برابطها ومصدرها
        if target is None:
            raise HTTPException(422, "اختر الشائعة الموجودة التي تُضمّ إليها.")
        try:
            dup.add_version(db, user, target, body.text, body.version_url, "", body.item_id)
        except core.ClaimError as e:
            raise HTTPException(422, str(e)) from None
        db.commit()
        return {**claim_row(target), "joined": True, "message": f"أُضيفت رواية إلى الشائعة #{target.id}؛ لم تُسجَّل شائعة جديدة."}
    try:
        c = core.create_claim(db, user, body.text, item, body.speaker, "manual", body.tags)
    except core.ClaimError as e:
        raise HTTPException(422, str(e)) from None
    if body.on_similar == "independent" and target is not None:
        dup.mark_similar(db, user, c, target)
    elif not (c.meta or {}).get("similar_to"):  # أي مدخل آخر (API، بلاغ…): شبيهة قوية تُعلَّم «تشبه #N» فلا تمر بصمت
        best = next((x for x in dup.candidates(db, c.text, exclude=c.id) if x["score"] >= 0.75 and not x.get("differs_ar")), None)
        if best is not None:
            dup.mark_similar(db, user, c, db.get(Claim, best["id"]), best["score"], how="auto")
    if body.denial_text.strip():
        from marsad.claims import denial as dn

        dn.add_as_evidence(db, user, c, body.denial_text, body.denial_body)
    if body.original.strip() and not c.meta.get("arabizi_original"):  # الأصل محفوظ معها، ويُطابق ويُبحث بالشكلين
        orig = clean_input(body.original, multiline=True)[:20000]
        c.meta = {**(c.meta or {}), "arabizi_original": orig,
                  "intake": {**((c.meta or {}).get("intake") or {}), "original": orig}}
        c.search_norm = normalize_ar(f"{c.search_norm or ''} {orig}")[:60000]
    from marsad.campaigns import check_claim

    hits = check_claim(db, c)  # عودة شائعة حُكم عليها قبل 30 يومًا: التنبيه الآن لا عند الفحص القادم
    db.commit()
    return {**claim_row(c), "rumor_return": hits}


class ArabiziIn(BaseModel):
    text: str = Field(min_length=3, max_length=5000)


@router.post("/claims/arabizi")
def arabizi(body: ArabiziIn, bg: BackgroundTasks, user: User = Depends(create), db: Session = Depends(get_db)):
    """«حوّله إلى العربية»: يُرسل نص العربيزي إلى المساعد الذكي (المحلي إن وُجد)، ويرى الصحفي اقتراح كل محرك
    ويعدّله قبل التسجيل؛ الأصل يبقى محفوظًا مع الشائعة."""
    from marsad.engines import service as engines

    try:
        b = engines.create_batch(db, user, "arabizi", {"text": clean_input(body.text, multiline=True)}, personal=True)
    except engines.EngineError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    bg.add_task(engines.execute_batch, b.id)
    return {"batch_id": b.id}


@router.get("/claims/similar")
def similar_claims(text: str = "", user: User = Depends(viewer), db: Session = Depends(get_db)):
    """قبل التسجيل: النص كما سيُحفظ، وما فُهم منه (روابط، أرقام، تواريخ، ترويسة واتساب)، وشائعات مشابهة موجودة."""
    from marsad.claims.parse import parse

    info = parse(text[:20000])
    fs = info.pop("first_seen")
    info.pop("original")
    from marsad.claims.parse import checkable_sentence

    from marsad.claims import sensitivity
    from marsad.claims.senders import strip_phones

    # «سيُحفظ هكذا» يعرض ما سيُحفظ فعلًا (r6 #4): دون أرقام الهواتف، والمرسل «المرسل 1» لا اسمه ورقمه
    stored, _n = strip_phones(info["clean"]) if info.get("clean") else ("", 0)
    if stored and len(stored) >= 10:
        info["clean"] = stored
    wa = info.get("whatsapp")
    if wa:
        labels = {x: f"المرسل {i}" for i, x in enumerate(wa.get("senders") or [wa.get("sender")], 1) if x}
        info["whatsapp"] = {**wa, "sender": labels.get(wa.get("sender") or "", "المرسل 1"), "senders": list(labels.values())}
    sim = core.similar_claims(db, text[:20000])
    hide = sensitivity.travel_filter_ids(db, user, [s.get("id") for s in sim])  # «القفل السريع» (r3 #3)
    return {**info, "first_seen": fs.isoformat() if fs else None, "length": len(" ".join(info["clean"].split())),
            "similar": [s for s in sim if s.get("id") not in hide], "checkable": checkable_sentence(info["clean"][:5000])}


from marsad.api.claims_standards import register as _register_standards  # noqa: E402

_register_standards(router)  # المسارات الثابتة (/claims/glossary، /claims/approval-desk…) قبل /claims/{cid}


@router.get("/claims/{cid}")
def claim(cid: int, request: Request, user: User = Depends(viewer), db: Session = Depends(get_db)):
    c = db.get(Claim, cid) or _404()
    if not _travel([c], db, user):
        _404()
    first = db.get(Item, c.first_item_id) if c.first_item_id else None
    official = db.get(Item, c.official_item_id) if c.official_item_id else None
    sugg = [db.get(Item, i) for i in (c.meta or {}).get("suggestions", [])]
    return {**claim_row(c),
            "first_item": None if not first else {"id": first.id, "title": first.title, "url": first.url,
                                                  "outlet": db.get(Outlet, first.outlet_id).name},
            "official_item": None if not official else {"id": official.id, "title": official.title, "url": official.url},
            "official_suggestions": core.official_suggestions(db, c),
            "similar_suggestions": [{"id": i.id, "title": i.title} for i in sugg if i][:10],
            "spread": core.spread_tree(db, c),
            "evidence": [{"id": e.id, "kind": e.kind, "title": e.title, "url": e.url, "item_id": e.item_id, "sha256": e.sha256,
                          "grade": e.grade, "note": e.note, "is_conclusive": e.is_conclusive, "data": _place_for(e, user),
                          "has_file": bool(e.file_path), "role": _role(db, c, e),
                          "added_by": e.added_by, "added_at": e.added_at.isoformat()} for e in c.evidence],
            "history": [_v(v, core.verdict_notes(c)) for v in c.verdicts],
            # كل الاقتراحات المنتظرة، وهل تختلف: الخلاف يُعرض على الصحفي والقرار له
            "proposals": [{**core.verdict_view(v, core.verdict_notes(c)), "blocked": core.self_block(db, user, c, v)}
                          for v in core.pending_verdicts(c)],
            "disagreement": core.disagreement(c),
            "factcheck": (c.meta or {}).get("factcheck"), "tip": (c.meta or {}).get("tip"),
            "transcript": (c.meta or {}).get("transcript"),
            "seen_before_media": (c.meta or {}).get("seen_before_media", []),  # «شوهدت من قبل» لملف أُرسل إلى المرصد
            # التواريخ النسبية («بكرا» أي الجمعة 25/12/2026) وعلامة «معاد توجيهها كثيرًا»؛ دون النص الأصلي ولا المرسل
            "intake": {k: ((c.meta or {}).get("intake") or {}).get(k) for k in ("relative", "forwarded_many")},
            "dialect": (c.meta or {}).get("dialect") or _dialect_tag(c.text),
            "arabizi_original": (c.meta or {}).get("arabizi_original") or "",
            **_standards_view(db, c), **_editorial_view(db, c, user)}


def _editorial_view(db: Session, c: Claim, user: User) -> dict:
    from marsad.api.claims_editorial import editorial_view

    return editorial_view(db, c, user)


def _standards_view(db: Session, c: Claim) -> dict:
    """معايير النشر على البطاقة: ClaimReview (برابط المقال المنشور فقط) وما ينقصه، والتصحيح، وحقول IFCN، والأزمنة."""
    from marsad.claims import standards as st

    corr = st.correction_info(db, c)
    rt = st.response_times(db, c)
    ifcn = st.ifcn(c)
    return {"claimreview": st.claimreview(db, c), "claimreview_status": st.claimreview_status(db, c),
            "correction": None if corr is None else {**corr, "at": corr["at"].isoformat(), "line": st.correction_line(db, c)},
            "why_chosen": ifcn["why"], "why_prefill": st.why_prefill(db, c) if not ifcn["why"].get("text") else "",
            "claimant_contact": ifcn["contact"], "statement": st.statement(c),
            "response_times": {k: (x.isoformat() if hasattr(x, "isoformat") else x) for k, x in rt.items()}}


@router.get("/claims/{cid}/evidence/{eid}/file")
def evidence_file(cid: int, eid: int, _: User = Depends(viewer), db: Session = Depends(get_db)):
    """ملف دليل محفوظ في مجلد البيانات (ملف أُرسل إلى المرصد: PDF أو صفحة أو نص) يُنزَّل مرفقًا لا يُفتح في المتصفح."""
    from fastapi.responses import FileResponse

    from marsad.core import naming
    from marsad.core.paths import data_file

    e = db.get(Evidence, eid)
    if e is None or e.claim_id != cid or not e.file_path:
        _404()
    path = data_file(e.file_path)
    if not path.is_file():
        raise HTTPException(404, "الملف غير موجود في مجلد البيانات؛ ربما نُقل أو حُذف من خارج البرنامج.")
    name = (e.data or {}).get("filename") or path.name  # قراءة فقط (كتنزيل مرفقات طلبات المعلومات)، دون كتابة في القاعدة
    return FileResponse(path, media_type="application/octet-stream",
                        headers={**naming.attachment(name), "X-Content-Type-Options": "nosniff",
                                 "Content-Security-Policy": "default-src 'none'; sandbox"})


def _org(db: Session) -> str:
    from marsad.core.branding import org_display_name

    return org_display_name(db)


class ClaimEdit(BaseModel):
    status: str | None = None
    speaker: str | None = None
    tags: list[str] | None = None
    official_item_id: int | None = None
    text: str | None = None
    base: dict | None = None  # القيم كما رآها المحرِّر قبل تعديله؛ إن غيّرها زميل في الأثناء يُرفض الحفظ ولا يُمحى تعديله


@router.put("/claims/{cid}")
def edit_claim(cid: int, body: ClaimEdit, user: User = Depends(create), db: Session = Depends(get_db)):
    c = db.get(Claim, cid) or _404()
    ch = body.model_dump(exclude_none=True)
    base = ch.pop("base", None) or {}
    stale = {k: getattr(c, k) for k in ch if k in base and base[k] != getattr(c, k)}
    if stale:
        return JSONResponse({"detail": "عدّل زميل هذا الحقل بعد أن فتحت البطاقة. راجع القيمة الحالية ثم أعد تعديلك؛ لم يُحذف شيء.",
                             "current": stale}, status_code=409)
    if "status" in ch and ch["status"] not in ("new", "investigating", "archived"):
        raise HTTPException(422, "الحالة تتغير إلى «حكم» فقط بالاعتماد")
    before = {k: getattr(c, k) for k in ch}
    old_text = c.text
    for k, v in ch.items():
        setattr(c, k, v)
    reopened = False
    if "text" in ch:
        c.norm = normalize_ar(c.text)
        c.meta = {k: v for k, v in (c.meta or {}).items() if k != "sig"}
    record(db, user, "claim.update", "claim", str(cid), before, ch)
    if "text" in ch:
        reopened = core.reopen_after_edit(db, user, c, old_text)
    db.commit()
    db.refresh(c)
    out = claim_row(c)
    if reopened:
        out.update(verdict_reopened=True, message=core.REOPEN_MESSAGE)
    return out


EVIDENCE_KINDS = ("note", "link", "item", "check", "official", "file", "document")


class EvidenceIn(BaseModel):
    kind: str  # note | link | item | check | official | file
    title: str = Field("", max_length=500)
    url: str = Field("", max_length=4000)
    item_id: int | None = None
    grade: str = ""
    note: str = ""
    is_conclusive: bool = False
    data: dict = {}

    @field_validator("kind")
    @classmethod
    def _kind(cls, v: str) -> str:
        if v not in EVIDENCE_KINDS:
            raise ValueError("نوع دليل غير معروف")
        return v

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        return clean_input(v)

    @field_validator("note")
    @classmethod
    def _note(cls, v: str) -> str:
        return clean_input(v, multiline=True)

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        v = clean_input(v)
        if v and not v.lower().startswith(("http://", "https://")):
            raise ValueError("رابط الدليل يبدأ بـ http أو https")
        return v


@router.post("/claims/{cid}/evidence")
def add_evidence(cid: int, body: EvidenceIn, user: User = Depends(create), db: Session = Depends(get_db)):
    c = db.get(Claim, cid) or _404()
    if body.kind not in EVIDENCE_KINDS:
        raise HTTPException(422, "نوع دليل غير معروف")
    if body.grade and body.grade not in ("قاطع", "مؤشر قوي", "لا يكفي"):
        raise HTTPException(422, "درجة الدليل: «قاطع» أو «مؤشر قوي» أو «لا يكفي».")
    data = dict(body.data or {})
    conf = data.get("confidential") or "public"
    if conf not in CONFIDENTIAL:
        raise HTTPException(422, "اختر: «يُذكر علنًا» أو «يُوصف دون اسم» أو «داخلي فقط».")
    if conf == "described" and len(clean_input(data.get("public_desc", ""))) < 3:
        raise HTTPException(422, "اكتب الوصف الذي يظهر للجمهور بدل الاسم («مصدر طبي في المستشفى»).")
    if data.get("source_level") not in (None, "", "primary", "secondary"):
        raise HTTPException(422, "نوع المصدر: «أولي» أو «ثانوي».")
    if conf == "public":
        data.pop("confidential", None)  # الافتراضي لا يُكتب: «confidential» في بيانات الدليل تعني «لا يُذكر علنًا» في كل مكان
        data.pop("public_desc", None)
    e = Evidence(claim_id=c.id, added_by=user.id, **{**body.model_dump(), "data": data})
    if body.item_id:
        it = db.get(Item, body.item_id) or _404()
        e.title = e.title or it.title
        e.url = e.url or it.url
        e.sha256 = it.versions[-1].archive_sha256 if it.versions else ""
    # درجة «قاطع» تُكتسب: دليل له مصدر، وليس نسخة مشتقة. خانة «دليل قاطع» القديمة تعني الدرجة نفسها
    if body.is_conclusive and not e.grade:
        e.grade = "قاطع"
    if e.grade == "قاطع" and not core.sourced(e):
        raise HTTPException(422, core.SOURCELESS)
    if e.grade == "قاطع" and data.get("derived"):
        raise HTTPException(422, core.DERIVED_CAP)
    if core.from_factchecker(db, body.item_id):  # حكم منصة تحقق أخرى: ثانوي، «مؤشر قوي» على الأكثر
        data["other_factcheck"] = True
        e.data = {**(e.data or {}), "other_factcheck": True}
        if e.grade == "قاطع":
            raise HTTPException(422, core.OTHER_FACTCHECK_CAP)
    e.is_conclusive = e.grade == "قاطع"
    if not data.get("source_level"):  # أولي أو ثانوي آليًا، ويعدّله الصحفي
        lvl = source_level(db, e)
        if lvl:
            e.data = {**data, "source_level": lvl}
    db.add(e)
    if c.status == "new":
        c.status = "investigating"
    db.flush()
    core.refresh_search(db, c)
    record(db, user, "evidence.add", "claim", str(cid), None, {"evidence_id": e.id, "kind": e.kind, "grade": e.grade})
    db.commit()
    return {"id": e.id}


CONFIDENTIAL = {"public": "يُذكر علنًا", "described": "يُوصف دون اسم", "internal": "داخلي فقط"}


def source_level(db: Session, e: Evidence) -> str:
    """أولي: وثيقة أو ملف أو بيان الجهة نفسها أو مادة من موقعها الرسمي. ثانوي: خبر ينقل عنها. غير ذلك: يختاره الصحفي."""
    from marsad.org import officials

    if e.kind in ("file", "document"):
        # ملف من بلاغ أو نظام خارجي (كتاب «رسمي» مزوّر مثلًا) لا يُعدّ أوليًا حتى يُكتب مصدره (K2)
        if _file_origin(db, e) in ("tip", "api") and not (e.data or {}).get("provenance"):
            return ""
        return "primary"
    if e.kind == "official" and e.url:
        # أولي فقط إن كان موقعه موقع جهة رسمية موثّقة أو نطاقًا حكوميًا معروفًا
        return "primary" if officials.official_url(db, e.url) else ""
    if e.item_id:
        it = db.get(Item, e.item_id)
        o = db.get(Outlet, it.outlet_id) if it is not None else None
        if o is not None:
            return "primary" if officials.is_verified(db, o) else "secondary"  # «منصة تحقق» و«بانتظار التوثيق» ثانوي
    return ""


def _file_origin(db: Session, e: Evidence) -> str:
    from marsad.models.labs import MediaFile

    mid = (e.data or {}).get("media_id")
    m = db.get(MediaFile, mid) if mid else None
    return (m.origin if m is not None else "") or ((e.data or {}).get("origin") or "")


class EvidencePatch(BaseModel):
    role: str | None = None  # verdict «مصدر الحكم» | origin «أصل الشائعة» (r2 B1)
    archive_url: str | None = Field(None, max_length=1000)  # نسخة مؤرشفة عامة لأصل الشائعة
    confidential: str | None = None
    public_desc: str | None = Field(None, max_length=300)
    source_level: str | None = None
    grade: str | None = None


@router.patch("/claims/{cid}/evidence/{eid}")
def patch_evidence(cid: int, eid: int, body: EvidencePatch, user: User = Depends(create), db: Session = Depends(get_db)):
    """سرية الدليل (يُذكر علنًا / يُوصف دون اسم / داخلي فقط)، ونوع مصدره (أولي/ثانوي)، ودرجته بالقاعدة نفسها."""
    c = db.get(Claim, cid) or _404()
    e = db.get(Evidence, eid)
    if e is None or e.claim_id != c.id:
        _404()
    before = {"confidential": (e.data or {}).get("confidential", "public"), "source_level": (e.data or {}).get("source_level", ""),
              "grade": e.grade}
    data = dict(e.data or {})
    if body.confidential is not None:
        if body.confidential not in CONFIDENTIAL:
            raise HTTPException(422, "اختر: «يُذكر علنًا» أو «يُوصف دون اسم» أو «داخلي فقط».")
        desc = clean_input(body.public_desc if body.public_desc is not None else data.get("public_desc", ""))
        if body.confidential == "described" and len(desc) < 3:
            raise HTTPException(422, "اكتب الوصف الذي يظهر للجمهور بدل الاسم («مصدر طبي في المستشفى»).")
        if body.confidential == "public":
            data.pop("confidential", None)
            data.pop("public_desc", None)
        else:
            data["confidential"], data["public_desc"] = body.confidential, desc
    if body.role is not None:  # دور الدليل: «أصل الشائعة» لا يُربط للجمهور إلا بنسخة مؤرشفة (r2 B1)
        if body.role not in ("verdict", "origin"):
            raise HTTPException(422, "اختر: «مصدر الحكم» أو «أصل الشائعة».")
        data["role"] = body.role
    if body.archive_url is not None:
        u = body.archive_url.strip()
        if u and not u.startswith("https://"):
            raise HTTPException(422, "النسخة المؤرشفة رابط يبدأ بـ https (web.archive.org أو archive.ph).")
        data["archive_url"] = u
    if body.source_level is not None:
        if body.source_level not in ("", "primary", "secondary"):
            raise HTTPException(422, "نوع المصدر: «أولي» أو «ثانوي».")
        data["source_level"] = body.source_level
    if body.grade is not None:
        if body.grade not in ("", "قاطع", "مؤشر قوي", "لا يكفي"):
            raise HTTPException(422, "درجة الدليل: «قاطع» أو «مؤشر قوي» أو «لا يكفي».")
        if body.grade == "قاطع" and not core.sourced(e):
            raise HTTPException(422, core.SOURCELESS)
        if body.grade == "قاطع" and data.get("derived"):
            raise HTTPException(422, core.DERIVED_CAP)
        if body.grade == "قاطع" and (data.get("other_factcheck") or core.from_factchecker(db, e.item_id)):
            raise HTTPException(422, core.OTHER_FACTCHECK_CAP)
        e.grade, e.is_conclusive = body.grade, body.grade == "قاطع"
    e.data = data
    record(db, user, "evidence.update", "claim", str(cid), before,
           {"evidence_id": e.id, "confidential": data.get("confidential", "public"), "source_level": data.get("source_level", ""),
            "grade": e.grade})
    db.commit()
    return {"id": e.id, "grade": e.grade, "data": e.data}


class VerdictIn(BaseModel):
    label: str
    sublabel: str = ""
    evidence_grade: str
    explanation: str
    engine_batch_id: int | None = None
    correction_reason: str = ""
    headline: str = ""  # «العنوان المقترح» (اختياري، r5 #5): يراه المعتمِد في «ما سيُنشر» ليقيس عليه «الحقيقة أولًا»


@router.post("/claims/{cid}/verdict")
def propose(cid: int, body: VerdictIn, user: User = Depends(create), db: Session = Depends(get_db)):
    c = db.get(Claim, cid) or _404()
    try:
        core.propose_verdict(db, user, c, body.label, body.evidence_grade, body.explanation, body.engine_batch_id,
                            body.correction_reason, body.sublabel)
    except (core.ClaimError, PermissionError_) as e:
        raise HTTPException(422, str(e)) from None
    if body.headline.strip() and core.pending_verdicts(c):
        from marsad.text import clean_input

        v = core.pending_verdicts(c)[-1]
        v.meta = {**(v.meta or {}), "headline": clean_input(body.headline)[:200]}
    db.commit()
    return claim_row(c)


class ApproveIn(BaseModel):
    approve: bool = True
    note: str = ""  # سبب الرفض (إلزامي عند الرفض) أو ملاحظة الاعتماد
    verdict_id: int | None = None  # أي اقتراح؛ الافتراضي أحدثها
    resolve_others: bool = False  # اختيار صريح حين تختلف الاقتراحات المنتظرة


@router.post("/claims/{cid}/approve")
def approve(cid: int, body: ApproveIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.rbac.service import has_permission

    if not has_permission(user, "verdicts.approve"):  # الصلاحية أولًا، قبل حالة القائمة أو وجود الشائعة (r1 #12)
        raise HTTPException(403, "لا تملك صلاحية الاعتماد")
    c = db.get(Claim, cid) or _404()
    if body.approve:
        from marsad.desk import prepublish

        need = prepublish.required(db, "claim", cid)
        if need is not None:
            return JSONResponse(need, status_code=409)
    try:
        _, warning = core.approve_verdict(db, user, c, body.approve, body.note, body.verdict_id, body.resolve_others)
    except core.ChoiceNeeded as e:
        return JSONResponse({"detail": str(e), "disagreement": True, "proposals": e.proposals}, status_code=409)
    except core.ClaimError as e:
        raise HTTPException(422, str(e)) from None
    except PermissionError_ as e:
        raise HTTPException(403, str(e)) from None
    db.commit()
    out = claim_row(c)
    if warning:
        out["warning"] = warning
    return out


class EngineAsk(BaseModel):
    mode: str | None = None
    engine_ids: list[int] | None = None
    merge_engine_id: int | None = None


@router.post("/claims/{cid}/engines")
def ask_engines(cid: int, body: EngineAsk, bg: BackgroundTasks, user: User = Depends(require("engines.use", "claims.create")),
                db: Session = Depends(get_db)):
    """يرسل الشائعة وأدلته إلى بوابة المحركات (اقتراح حكم)، والقرار يبقى للصحفي."""
    c = db.get(Claim, cid) or _404()
    first = db.get(Item, c.first_item_id) if c.first_item_id else None
    notes = "\n".join(f"- دليل ({e.kind}، {e.grade or 'دون درجة'}): {e.title} {e.note}".strip() for e in c.evidence)
    data = {"claim": c.text, "text": "\n\n".join(x for x in [first.text[:6000] if first else "", notes] if x)}
    try:
        from marsad.agents.permissions import claim_sensitivity  # «اسمح / اسأل / امنع»: حساسية الشائعة (O2)
        from marsad.claims import sensitivity

        b = engines.create_batch(db, user, "classify_verdict", data, body.mode, body.engine_ids, body.merge_engine_id,
                                 case_id=sensitivity.case_id(db, c), sensitivity=claim_sensitivity(c, db))
    except engines.EngineError as e:
        raise HTTPException(422, str(e)) from None
    c.meta = {**(c.meta or {}), "engine_batches": [*(c.meta or {}).get("engine_batches", []), b.id]}
    db.commit()
    bg.add_task(engines.execute_batch, b.id)
    return {"batch_id": b.id}


# ---------- الرادار والتنبيهات والإحصاءات ----------

@router.get("/rumors/radar")
def radar(hours: int = 3, _: User = Depends(viewer), db: Session = Depends(get_db)):
    rows = core.radar(db, hours=hours)
    titles = {i.id: i.title for i in db.scalars(select(Item).where(Item.id.in_({x for r in rows for x in r["items"]})))}
    return [{**r, "samples": [titles.get(i, "") for i in r["items"][:3]]} for r in rows]


ALERT_KINDS = ("rumor.return", "rumor.speaker_repeat")  # «عادت شائعة» و«كرّر قائلها ادّعاءً سبق الحكم عليه» (K3)


@router.get("/rumors/alerts")
def alerts(_: User = Depends(viewer), db: Session = Depends(get_db)):
    rows = db.scalars(select(Notification).where(Notification.kind.in_(ALERT_KINDS)).order_by(Notification.id.desc()).limit(50))
    return [{"id": n.id, "text": n.text, "created_at": n.created_at.isoformat(), "read": n.read_at is not None} for n in rows]


@router.get("/rumors/stats")
def stats(days: int = 30, _: User = Depends(viewer), db: Session = Depends(get_db)):
    since = utcnow() - timedelta(days=days)
    cs = list(db.scalars(select(Claim).where(Claim.created_at >= since)))
    labels = Counter(v.label for c in cs if (v := core.current_verdict(c, approved_only=True)))
    return {"days": days, "claims": len(cs), "by_status": dict(Counter(c.status for c in cs)), "by_label": dict(labels),
            "returns": sum(sum(a.kind == "return" for a in c.appearances) for c in cs),
            "auto": sum(c.origin == "auto" for c in cs)}


# ---------- التصدير ----------

@router.get("/claims/export/claimreview")
def export_claimreview(_: User = Depends(export), db: Session = Depends(get_db)):
    """الأحكام المعتمدة التي لها رابط مقال منشور للعامة فقط. ما ينقصه الرابط يُعدّ في الترويسة وتسرده
    /api/claims/export/claimreview/missing لتعرضه الواجهة تنبيهًا."""
    from marsad.claims import standards as st

    auth = st.author(db)
    out, missing = [], 0
    for c in db.scalars(select(Claim).order_by(Claim.id)):
        x = st.claimreview(db, c, auth)
        if x:
            out.append(x)
        elif core.current_verdict(c, approved_only=True) is not None:
            missing += 1
    import json

    from marsad.core import naming

    from marsad.core import exports

    body = json.dumps(out, ensure_ascii=False, indent=1)
    name = exports.file_name("تصدير", "ClaimReview", "json", exports.context(db), body.encode("utf-8"))
    return Response(body, media_type="application/json",
                    headers={**naming.export("claims", name, body), "X-Marsad-Missing": str(missing)})


@router.get("/claims/export/csv")
def export_csv(_: User = Depends(export), db: Session = Depends(get_db)):
    """رابط قديم باقٍ بأعمدته الإنجليزية (للأنظمة التي تقرؤه). الجدول العربي الكامل: /api/export/claims."""
    from marsad.core import exports

    keys = ["id", "claim", "speaker", "first_seen", "appearances", "returns", "status", "verdict", "evidence_grade",
            "explanation", "approved_at"]
    rows = []
    for c in db.scalars(select(Claim).order_by(Claim.id)):
        v = core.current_verdict(c, approved_only=True)
        rows.append(dict(zip(keys, [c.id, c.text, c.speaker, c.first_seen_at.isoformat() if c.first_seen_at else "", len(c.appearances),
                                    sum(a.kind == "return" for a in c.appearances), c.status, v.label if v else "",
                                    v.evidence_grade if v else "", v.explanation if v else "",
                                    v.approved_at.isoformat() if v and v.approved_at else ""])))
    return exports.respond(exports.Table("الادعاءات", [(k, k) for k in keys], rows), "csv", exports.context(db),
                           key="claims", label="نقل", title="الادعاءات بأعمدة إنجليزية")
