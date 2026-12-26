"""المرصد العام (إضافات 8 ديسمبر، الفريق ز5): النشرة الأسبوعية، خريطة الشائعات، التحذير الموسمي، «كيف تحققنا».

GET  /api/observatory/bulletins                  النشرات (الأحدث أولًا) وجدول الإنشاء التلقائي
POST /api/observatory/bulletins                  «أنشئ الآن» (الأيام السبعة الماضية أو فترة محددة)
GET/PUT /api/observatory/bulletins/{id}          قراءة وتحرير (التحرير يعيدها مسودة)
POST /api/observatory/bulletins/{id}/approve     اعتماد المحرر أو إعادتها مسودة
GET  /api/observatory/bulletins/{id}/export      Word / طباعة PDF / نص للمشاركة
GET  /api/observatory/map                        عدد الشائعات لكل محافظة وموضوع (فترة وموضوع)
GET  /api/observatory/map/export                 الجدول نفسه للتصدير
GET/PUT /api/claims/{id}/place                   محافظة الشائعة وموضوعها (اقتراح آلي يغيّره الصحفي)
GET  /api/observatory/seasons                    القواعد · POST/PUT/DELETE للمحرر
GET  /api/observatory/seasons/expected           «متوقع هذا الأسبوع»
GET/PUT /api/claims/{id}/howwe                   «كيف تحققنا» · /approve · /assistant
GET  /public/bulletins                           صفحة عامة اختيارية (متوقفة افتراضيًا) للنشرات المعتمدة فقط
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.api.deps import current_user, require
from marsad.audit import record
from marsad.core import exports as ex
from marsad.core.public_page import unavailable
from marsad.db import get_db
from marsad.models import User
from marsad.models.claims import Claim
from marsad.models.observatory import Bulletin, SeasonRule
from marsad.observatory import bulletin as bl
from marsad.observatory import howwe, places, seasons
from marsad.rbac.service import effective_permissions, set_setting

router = APIRouter(prefix="/api", tags=["observatory"])
public = APIRouter(tags=["public"])

VIEW = {"monitor.view", "claims.create", "verdicts.propose", "verdicts.approve"}
WRITE = {"claims.create", "verdicts.propose", "verdicts.approve"}
NO_PERM = "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير."


def viewer(user: User = Depends(current_user)) -> User:
    if not (VIEW & effective_permissions(user)):
        raise HTTPException(403, NO_PERM)
    return user


def writer(user: User = Depends(current_user)) -> User:
    if not (WRITE & effective_permissions(user)):
        raise HTTPException(403, "تحرير هذا للصحفيين والمحررين. اطلب الصلاحية من المدير.")
    return user


editor = require("verdicts.approve")


def _claim(db: Session, cid: int) -> Claim:
    c = db.get(Claim, cid)
    if c is None:
        raise HTTPException(404, "الشائعة غير موجودة")
    return c


def _bulletin(db: Session, bid: int) -> Bulletin:
    b = db.get(Bulletin, bid)
    if b is None:
        raise HTTPException(404, "النشرة غير موجودة")
    return b


def _persist(db: Session, fn):
    """كتابة صغيرة داخل طلب قراءة (اقتراح مكان، شرح بالقالب): طلبان متزامنان على SQLite قد يتعارضان
    («database is locked» أو الصف نفسه مرتين)؛ تُلغى المحاولة وتُعاد، والثانية تجد ما كتبته الأولى."""
    import time as _time

    from sqlalchemy.exc import IntegrityError, OperationalError

    for i in range(5):
        try:
            out = fn()
            db.commit()
            return out
        except (OperationalError, IntegrityError) as e:
            db.rollback()
            if i == 4 or (isinstance(e, OperationalError) and "locked" not in str(e).lower()):
                raise
            _time.sleep(0.15 * (i + 1))


def _period(db: Session, start: str | None, end: str | None):
    from marsad.api.exports import _period as period

    return period(ex.context(db), start, end)


# ---------- النشرة الأسبوعية ----------

@router.get("/observatory/bulletins")
def bulletins(user: User = Depends(viewer), db: Session = Depends(get_db)):
    rows = db.scalars(select(Bulletin).order_by(Bulletin.id.desc()).limit(100)).all()
    perms = effective_permissions(user)
    return {"bulletins": [bl.view(db, b, full=False) for b in rows], "schedule": bl.schedule(db), "days": bl.DAYS_AR,
            "public": bl.is_public(db), "can_edit": bool(WRITE & perms), "can_approve": "verdicts.approve" in perms,
            "can_manage": "system.manage" in perms}


class NewBulletin(BaseModel):
    start: str | None = None  # 2026-12-01 (بالتوقيت المحلي)؛ الافتراضي: الأيام السبعة الماضية
    end: str | None = None
    force: bool = False  # أنشئ نسخة جديدة وإن وُجدت مسودة للفترة نفسها


@router.post("/observatory/bulletins")
def new_bulletin(body: NewBulletin, user: User = Depends(writer), db: Session = Depends(get_db)):
    from fastapi.responses import JSONResponse

    from marsad.db import utcnow

    s, e = _period(db, body.start, body.end)
    if not body.force:
        end = e or utcnow()
        old = bl.week_draft(db, s or end - timedelta(days=7), end)
        if old is not None:
            return JSONResponse({"detail": "توجد مسودة لهذا الأسبوع. افتحها بدل إنشاء نسخة ثانية؟", "existing": bl.view(db, old, full=False)},
                                status_code=409)
    try:
        b = bl.generate(db, user, s, e)
    except bl.BulletinError as x:
        raise HTTPException(422, str(x)) from None
    db.commit()
    return bl.view(db, b)


@router.get("/observatory/bulletins/{bid}")
def get_bulletin(bid: int, _: User = Depends(viewer), db: Session = Depends(get_db)):
    return bl.view(db, _bulletin(db, bid))


class BulletinEdit(BaseModel):
    title: str | None = None
    sections: list[dict]
    base_updated_at: str | None = None  # ما رآه المحرِّر؛ إن عدّلها زميل في الأثناء يُرفض الحفظ ولا يُمحى تعديله


@router.put("/observatory/bulletins/{bid}")
def edit_bulletin(bid: int, body: BulletinEdit, user: User = Depends(writer), db: Session = Depends(get_db)):
    b = _bulletin(db, bid)
    if _stale(b, body.base_updated_at):
        # تعديلك محفوظ في الصفحة: تعرض الواجهة نسختك ونسخة الزميل جنبًا إلى جنب لتختار
        raise HTTPException(409, "عدّل زميل هذه النشرة بعد أن فتحتها. تعديلك باقٍ في الصفحة؛ قارنه بنسخة الزميل ثم احفظ.")
    try:
        bl.update(db, user, b, body.title, body.sections)
    except bl.BulletinError as x:
        raise HTTPException(422, str(x)) from None
    db.commit()
    return bl.view(db, b)


class Approve(BaseModel):
    approve: bool = True
    base_updated_at: str | None = None  # النسخة التي رآها المعتمِد؛ إن عُدّلت في الأثناء يُرفض الاعتماد
    privacy_checked: bool = False  # «راجعتُ الخصوصية»: مطلوب إن أُبرز في النص اسم قد يكون لشخص عادي


def _stale(seen_obj, base: str | None) -> bool:
    seen = seen_obj.updated_at.isoformat() if seen_obj.updated_at else ""
    return base is not None and base != seen


@router.post("/observatory/bulletins/{bid}/approve")
def approve_bulletin(bid: int, body: Approve, user: User = Depends(editor), db: Session = Depends(get_db)):
    from marsad.rbac.service import PermissionError_

    b = _bulletin(db, bid)
    if body.approve and _stale(b, body.base_updated_at):
        raise HTTPException(409, "عُدّلت النشرة بعد أن فتحتها. راجع النسخة الحالية ثم اعتمدها.")
    try:
        warning = bl.approve(db, user, b, body.approve, body.privacy_checked)
    except PermissionError_ as e:
        raise HTTPException(403, str(e)) from None
    except bl.BulletinError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return {**bl.view(db, b), **({"warning": warning} if warning else {})}


class ReplaceIn(BaseModel):
    name: str
    by: str  # مواطن | مواطنة | شخص


@router.post("/observatory/bulletins/{bid}/privacy/replace")
def privacy_replace(bid: int, body: ReplaceIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    """استبدال اسم قد يكون لشخص عادي بضغطة، في كل أقسام النشرة."""
    b = _bulletin(db, bid)
    try:
        n = bl.replace_name(db, user, b, body.name, body.by)
    except bl.BulletinError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return {**bl.view(db, b), "replaced": n}


class PinIn(BaseModel):
    claim_id: int | None = None


@router.put("/observatory/bulletins/{bid}/pin")
def pin_bulletin(bid: int, body: PinIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    """«أهم شائعة»: يظهر أولًا في النشرة. التثبيت تعديل يعيد النشرة مسودة."""
    b = _bulletin(db, bid)
    try:
        bl.pin(db, user, b, body.claim_id)
    except bl.BulletinError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return bl.view(db, b)


class TipIn(BaseModel):
    text: str = ""


@router.put("/observatory/bulletins-tip")
def put_tip(body: TipIn, user: User = Depends(editor), db: Session = Depends(get_db)):
    """قناة البلاغات المعلنة في خاتمة النشرة («أرسله إلينا»): رقم واتساب أو بريد أو رابط عام للمؤسسة."""
    t = bl.set_tip_channel(db, user, body.text)
    db.commit()
    return {"tip_channel": t}


class PrivacyFlagIn(BaseModel):
    private_people: bool | None = None
    confidential: bool | None = None  # «سرية» (r3 #1): لا تخرج إلى أي مخرج عام، والسحابي «اسأل» بقواعد المساعد


def _sens_view(db: Session, c) -> dict:
    from marsad.claims import sensitivity

    f = sensitivity.of(db, c)
    return {"confidential": "secret" in f, "case_linked": "case" in f, "sample": "sample" in f,
            "labels": [sensitivity.REASON_AR[k] for k in ("case", "secret", "private_people", "sample") if k in f]}


@router.get("/claims/{cid}/privacy")
def get_claim_privacy(cid: int, _: User = Depends(viewer), db: Session = Depends(get_db)):
    from marsad.observatory import privacy

    c = _claim(db, cid)
    from marsad.claims.core import current_verdict

    v = current_verdict(c)  # نص الشائعة وشرح الحكم معًا: الاسم في الشرح يخرج في الردود أيضًا (r1 B2)
    # دون حكم بعد: نص الشائعة وحده (كان التعبير يُقيَّم قبل الشرط فيرفع 500 لكل شائعة جديدة — r3 B1)
    sus = privacy.scan(c.text) + [{**f, "part": "شرح الحكم"} for f in (privacy.scan(v.explanation or "") if v is not None else [])]
    return {"private_people": privacy.is_private(c), "suspects": sus, **_sens_view(db, c)}


@router.put("/claims/{cid}/privacy")
def put_claim_privacy(cid: int, body: PrivacyFlagIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    """«يذكر أشخاصًا عاديين»: تُحذف أسماؤهم تلقائيًا من كل ما يُنشر عن الشائعة (النشرة والصفحة العامة).
    «سرية»: يضعها من يعمل على الشائعة، ويرفعها المحرّر وحده (r3 #1)، وكلاهما في سجل العمليات."""
    from marsad.observatory import privacy
    from marsad.rbac.service import effective_permissions

    c = _claim(db, cid)
    if body.private_people is not None:
        before = privacy.is_private(c)
        c.meta = {**(c.meta or {}), privacy.PRIVATE_FLAG: body.private_people}
        record(db, user, "claim.privacy", "claim", str(c.id), {"private_people": before}, {"private_people": body.private_people})
    if body.confidential is not None:
        before = bool((c.meta or {}).get("confidential"))
        if before and not body.confidential and "verdicts.approve" not in effective_permissions(user):
            raise HTTPException(403, "يرفع علامة «سرية» المحرّر وحده.")
        if before != body.confidential:
            meta = {**(c.meta or {})}
            if body.confidential:
                meta["confidential"] = True
            else:
                meta.pop("confidential", None)
            c.meta = meta
            record(db, user, "claim.confidential", "claim", str(c.id), {"confidential": before}, {"confidential": body.confidential})
    db.commit()
    return {"private_people": privacy.is_private(c), "suspects": privacy.scan(c.text), **_sens_view(db, c)}


@router.delete("/observatory/bulletins/{bid}")
def delete_bulletin(bid: int, user: User = Depends(editor), db: Session = Depends(get_db)):
    b = _bulletin(db, bid)
    if b.status == "approved":
        raise HTTPException(409, "النشرة معتمدة. أعدها مسودة أولًا إن أردت حذفها.")
    record(db, user, "bulletin.delete", "bulletin", str(b.id), {"title": b.title}, None)
    db.delete(b)
    db.commit()
    return {"ok": True}


@router.get("/observatory/bulletins/{bid}/export")
def export_bulletin(bid: int, fmt: str = "docx", auto: bool = False, user: User = Depends(viewer), db: Session = Depends(get_db)):
    if fmt not in ("docx", "print", "text"):
        raise HTTPException(422, "الصيغة غير متاحة هنا. المتاح: docx، print، text")
    b = _bulletin(db, bid)
    from marsad.api.exports import rule_allows

    if not rule_allows("bulletin_approved" if b.status == "approved" else "bulletin_draft", effective_permissions(user)):
        raise HTTPException(403, "مسودة النشرة لمن يحرّرها. تُصدَّر بعد أن يعتمدها المحرر.")
    if fmt == "text":
        from fastapi.responses import PlainTextResponse

        return PlainTextResponse(bl.share_text(b, db))
    d = bl.doc(db, b)
    record(db, user, "bulletin.export", "bulletin", str(b.id), None, {"fmt": fmt})
    db.commit()
    return ex.respond(d, fmt, ex.context(db), key="reports", label="نشرة الشائعات", title=b.title, autoprint=auto,
                      save=b.status == "approved")


class Schedule(BaseModel):
    enabled: bool = True
    weekday: int = 6
    time: str = "09:00"


@router.put("/observatory/bulletins-schedule")
def put_schedule(body: Schedule, user: User = Depends(editor), db: Session = Depends(get_db)):
    try:
        sc = bl.set_schedule(db, user, body.model_dump())
    except bl.BulletinError as x:
        raise HTTPException(422, str(x)) from None
    db.commit()
    return sc


class PublicIn(BaseModel):
    public: bool


@router.put("/observatory/bulletins-public")
def put_public(body: PublicIn, user: User = Depends(require("system.manage")), db: Session = Depends(get_db)):
    set_setting(db, bl.PUBLIC_KEY, body.public, user)
    db.commit()
    return {"public": body.public}


_PUBLIC_CSP = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"}


@public.get("/public/bulletins", include_in_schema=False)
def public_list(db: Session = Depends(get_db)):
    if not bl.is_public(db):
        return unavailable(db)
    rows = db.scalars(select(Bulletin).where(Bulletin.status == "approved").order_by(Bulletin.period_end.desc()).limit(52)).all()
    return HTMLResponse(bl.public_html(db, rows), headers=_PUBLIC_CSP)


@public.get("/public/bulletins/{bid}", include_in_schema=False)
def public_one(bid: int, db: Session = Depends(get_db)):
    b = db.get(Bulletin, bid)
    if not bl.is_public(db) or b is None or b.status != "approved":
        return unavailable(db)
    html = bl.public_html(db, [b], one=True)
    try:  # عدّاد المشاهدات: رقم فقط، دون ملف تعريف ولا عنوان الزائر
        bl.count(db, b, "views")
        db.commit()
    except Exception:  # noqa: BLE001 — العدّاد لا يمنع عرض الصفحة
        db.rollback()
    return HTMLResponse(html, headers=_PUBLIC_CSP)


@public.get("/public/bulletins/{bid}/share/{net}", include_in_schema=False)
def public_share(bid: int, net: str, request: Request, db: Session = Depends(get_db)):
    from fastapi.responses import RedirectResponse

    b = db.get(Bulletin, bid)
    if not bl.is_public(db) or b is None or b.status != "approved" or net not in bl.SHARE_NETS:
        return unavailable(db)
    try:
        bl.count(db, b, "shares")
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
    page = str(request.base_url).rstrip("/") + f"/public/bulletins/{b.id}"
    return RedirectResponse(bl.share_url(net, page, b.title), status_code=303)


# ---------- الخريطة والمكان ----------

_DIM_OPTIONS = {"topic": places.DIM_TOPICS, "source": places.DIM_SOURCES, "origin": places.DIM_ORIGINS}


def _month(db: Session, month: str | None):
    """«2026-12» ← بداية الشهر ونهايته بالتوقيت المحلي. الافتراضي: الشهر الماضي."""
    from datetime import date, timezone

    tz = ex.context(db).tz
    from marsad.db import utcnow

    today = utcnow().astimezone(tz).date()
    if month:
        try:
            y, m = (int(x) for x in month.split("-")[:2])
            first = date(y, m, 1)
        except (TypeError, ValueError):
            raise HTTPException(422, "الشهر بصيغة سنة-شهر مثل 2026-12") from None
    else:
        first = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    nxt = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    s = datetime.combine(first, time(0), tz).astimezone(timezone.utc)
    e = datetime.combine(nxt, time(0), tz).astimezone(timezone.utc)
    return first, s, e


@router.get("/observatory/monthly")
def monthly(month: str | None = None, _: User = Depends(viewer), db: Session = Depends(get_db)):
    """التصنيف الشهري المقارن (الموضوع العام، نوع المصدر، المنشأ) لشهر واحد."""
    first, s, e = _month(db, month)
    from marsad.observatory import cached

    data = cached.get(db, "observatory.monthly", lambda: places.monthly(db, s, e), first.isoformat())
    return {"month": first.strftime("%Y-%m"), **data, "options": _DIM_OPTIONS}


@router.get("/observatory/monthly/export")
def monthly_export(fmt: str = "xlsx", month: str | None = None, auto: bool = False, user: User = Depends(viewer), db: Session = Depends(get_db)):
    if fmt not in ex.FORMATS:
        raise HTTPException(422, "الصيغة غير متاحة")
    if fmt not in ("print", "text") and "data.export" not in effective_permissions(user):
        raise HTTPException(403, "تنزيل الملفات يحتاج صلاحية «تصدير البيانات». يمكنك الطباعة أو نسخ النص.")
    first, s, e = _month(db, month)
    out = places.monthly(db, s, e)
    t = ex.Table(f"التصنيف الشهري للشائعات {first.month}/{first.year}",
                 [("topic", "الموضوع العام"), ("source", "نوع المصدر"), ("origin", "المنشأ"), ("n", "عدد الشائعات")], out["rows"],
                 {"period": (s, e - timedelta(seconds=1)), "subtitle": f"المجموع: {out['total']}",
                  "note": "اقتراح آلي من النص ونوع المصدر، يغيّره الصحفي في بطاقة الشائعة. الموضوعات: " + "، ".join(places.DIM_TOPICS)})
    return ex.respond(t, fmt, ex.context(db), key="reports", label="التصنيف الشهري", title=first.strftime("%Y-%m"), autoprint=auto)

@router.get("/observatory/map")
def rumor_map(bg: BackgroundTasks, start: str | None = Query(None, alias="from"), end: str | None = Query(None, alias="to"),
              topic: str = "", verdicts: str = "false", _: User = Depends(viewer), db: Session = Depends(get_db)):
    if topic and topic not in places.TOPICS:
        raise HTTPException(422, "موضوع غير معروف")
    if verdicts not in places.VERDICT_FILTERS:
        raise HTTPException(422, "اختر ما يُعرض: false أو judged أو all")
    s, e = _period(db, start, end)
    out = places.aggregate(db, s, e, topic, verdicts)  # قراءة فقط: الاقتراحات الناقصة محسوبة في الذاكرة
    if out.pop("missing", 0):
        bg.add_task(places.backfill_task)  # وتُحفظ بعد الرد على دفعات صغيرة
    return {**out, "topic": topic, "all_topics": places.TOPICS, "all_governorates": places.GOVERNORATES}


@router.get("/observatory/map/export")
def export_map(fmt: str = "xlsx", start: str | None = Query(None, alias="from"), end: str | None = Query(None, alias="to"),
               topic: str = "", verdicts: str = "false", auto: bool = False, user: User = Depends(viewer), db: Session = Depends(get_db)):
    if fmt not in ex.FORMATS:
        raise HTTPException(422, "الصيغة غير متاحة")
    if fmt not in ("print", "text") and "data.export" not in effective_permissions(user):
        raise HTTPException(403, "تنزيل الملفات يحتاج صلاحية «تصدير البيانات». يمكنك الطباعة أو نسخ النص.")
    if topic and topic not in places.TOPICS:
        raise HTTPException(422, "موضوع غير معروف")
    if verdicts not in places.VERDICT_FILTERS:
        raise HTTPException(422, "اختر ما يُعرض: false أو judged أو all")
    s, e = _period(db, start, end)
    out = places.aggregate(db, s, e, topic, verdicts)
    rows = [{"name": g["name"], "n": g["n"], "percent": g["percent"], **({"prev": g["prev"], "change": g["change"]} if out["has_prev"] else {})}
            for g in out["governorates"]] + [{"name": "غير محددة", "n": out["unknown"]["n"], "percent": out["unknown"]["percent"]}]
    cols = [("name", "المحافظة"), ("n", "عدد الشائعات"), ("percent", "النسبة ٪")]
    if out["has_prev"]:
        cols += [("prev", "الفترة السابقة"), ("change", "التغيّر")]
    t = ex.Table("خريطة الشائعات حسب المحافظة", cols, rows,
                 {"period": (s, e - timedelta(seconds=1) if e else None) if (s or e) else None,
                  "subtitle": " · ".join([f"الموضوع: {topic}" if topic else "كل الموضوعات", places.VERDICT_FILTERS[verdicts]]),
                  "note": "الشائعة التي تذكر أكثر من محافظة تُحسب في كل واحدة منها."})
    return ex.respond(t, fmt, ex.context(db), key="reports", label="خريطة الشائعات", title=topic or "كل الموضوعات", autoprint=auto)


@router.get("/claims/{cid}/place")
def get_place(cid: int, _: User = Depends(viewer), db: Session = Depends(get_db)):
    c = _claim(db, cid)
    p = _persist(db, lambda: places.ensure(db, c))
    return {**places.view(p), "governorates": places.GOVERNORATES, "topics": places.TOPICS, "dim_options": _DIM_OPTIONS}


class PlaceIn(BaseModel):
    governorate: str | None = None
    topic: str | None = None
    places: list[str] | None = None  # كل المحافظات التي تذكرها الشائعة (أولها الرئيسية)
    dims: dict | None = None  # {"topic", "source", "origin"} للتصنيف الشهري المقارن
    reset: bool = False  # العودة إلى الاقتراح الآلي


@router.put("/claims/{cid}/place")
def put_place(cid: int, body: PlaceIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    from marsad.db import utcnow

    c = _claim(db, cid)
    g = places.canonical_governorate(body.governorate)  # «عمان» و«اربد» تُقبلان باسمهما في القائمة
    if body.governorate is not None and g is None:
        raise HTTPException(422, "اختر محافظة من القائمة")
    t = places.canonical_topic(body.topic)
    if body.topic is not None and t is None:
        raise HTTPException(422, "اختر موضوعًا من القائمة")
    govs = None
    if body.places is not None:
        govs = [places.canonical_governorate(x) for x in body.places[:12]]
        if any(not x for x in govs):
            raise HTTPException(422, "اختر المحافظات من القائمة")
        govs = list(dict.fromkeys(govs))
    dims = None
    if body.dims is not None:
        allowed = {"topic": places.DIM_TOPICS, "source": places.DIM_SOURCES, "origin": places.DIM_ORIGINS}
        dims = {k: v for k, v in body.dims.items() if k in allowed}
        if any(v not in allowed[k] for k, v in dims.items()):
            raise HTTPException(422, "اختر التصنيف من القائمة")

    def write():
        p = places.ensure(db, c)
        before = {"governorate": p.governorate, "topic": p.topic, "places": places.all_governorates(p), "dims": dict(p.dims or {})}
        if body.reset:
            p.governorate, p.topic, p.manual = p.auto_governorate, p.auto_topic, False
            p.governorates = places.suggest(c.text)["governorates"]
            d = dict(p.dims or {})
            d.pop("manual", None)
            d.update(d.get("auto") or {})
            p.dims = d
        else:
            if govs is not None:
                p.governorates = govs
                p.governorate = govs[0] if govs else ""
            if g is not None:
                p.governorate = g
                if govs is None:
                    p.governorates = [g] + [x for x in (p.governorates or []) if x != g] if g else []
            if t is not None:
                p.topic = t
            if dims:
                d = dict(p.dims or {})
                d.update(dims)
                d["manual"] = {**(d.get("manual") or {}), **{k: True for k in dims}}
                p.dims = d
            p.manual = True
        p.set_by, p.updated_at = user.id, utcnow()
        record(db, user, "claim.place", "claim", str(c.id), before, {"governorate": p.governorate, "topic": p.topic, "manual": p.manual,
                                                                     "places": places.all_governorates(p), "dims": dict(p.dims or {})})
        return p

    # فتح البطاقة يكتب اقتراح المكان و«كيف تحققنا» في الوقت نفسه: على SQLite تُعاد المحاولة بدل «القاعدة مشغولة»
    p = _persist(db, write)
    return {**places.view(p), "governorates": places.GOVERNORATES, "topics": places.TOPICS, "dim_options": _DIM_OPTIONS}


# ---------- المواسم ----------

@router.get("/observatory/seasons")
def list_seasons(user: User = Depends(viewer), db: Session = Depends(get_db)):
    _persist(db, lambda: seasons.ensure_seeded(db))
    today = seasons._local_today(db)
    rows = db.scalars(select(SeasonRule).order_by(SeasonRule.id)).all()
    from marsad.observatory import cached

    ments = cached.get(db, "seasons.mentions", lambda: {r.id: seasons.mentions(db, r) for r in rows})
    return {"rules": [{**seasons.view(r, today), "mentions": ments.get(r.id) if r.id in ments else seasons.mentions(db, r)} for r in rows],
            "types": seasons.TYPES, "months": seasons.MONTHS_AR, "hijri_months": seasons.HIJRI_AR, "topics": places.TOPICS,
            "can_edit": "verdicts.approve" in effective_permissions(user), "today": today.isoformat()}


@router.get("/observatory/seasons/expected")
def expected(_: User = Depends(viewer), db: Session = Depends(get_db)):
    from marsad.observatory import cached

    _persist(db, lambda: seasons.ensure_seeded(db))
    return cached.get(db, "seasons.expected", lambda: seasons.expected(db))  # الصفحة الرئيسية: من الذاكرة القصيرة


class RuleIn(BaseModel):
    name: str
    window: dict
    topics: list[str] = []
    keywords: list[str] = []
    active: bool = True


@router.post("/observatory/seasons")
def add_rule(body: RuleIn, user: User = Depends(editor), db: Session = Depends(get_db)):
    from marsad.db import utcnow

    try:
        data = seasons.validate(body.model_dump())
    except seasons.SeasonError as x:
        raise HTTPException(422, str(x)) from None
    r = SeasonRule(**data, updated_by=user.id, updated_at=utcnow())
    db.add(r)
    db.flush()
    record(db, user, "season.create", "season", str(r.id), None, {"name": r.name})
    db.commit()
    return seasons.view(r, seasons._local_today(db))


@router.put("/observatory/seasons/{rid}")
def edit_rule(rid: int, body: RuleIn, user: User = Depends(editor), db: Session = Depends(get_db)):
    from marsad.db import utcnow

    r = db.get(SeasonRule, rid)
    if r is None:
        raise HTTPException(404, "القاعدة غير موجودة")
    try:
        data = seasons.validate(body.model_dump())
    except seasons.SeasonError as x:
        raise HTTPException(422, str(x)) from None
    before = {"name": r.name, "window": r.window, "keywords": r.keywords, "active": r.active}
    for k, v in data.items():
        setattr(r, k, v)
    r.updated_by, r.updated_at = user.id, utcnow()
    record(db, user, "season.edit", "season", str(r.id), before, {"name": r.name, "window": r.window, "keywords": r.keywords, "active": r.active})
    db.commit()
    return seasons.view(r, seasons._local_today(db))


@router.delete("/observatory/seasons/{rid}")
def delete_rule(rid: int, user: User = Depends(editor), db: Session = Depends(get_db)):
    r = db.get(SeasonRule, rid)
    if r is None:
        raise HTTPException(404, "القاعدة غير موجودة")
    record(db, user, "season.delete", "season", str(r.id), {"name": r.name}, None)
    db.delete(r)
    db.commit()
    return {"ok": True}


@router.post("/observatory/seasons/scan")
def scan_now(_: User = Depends(editor), db: Session = Depends(get_db)):
    n = seasons.scan(db)
    db.commit()
    return {"alerts": n}


# ---------- «كيف تحققنا» ----------

def _note(db: Session, c: Claim):
    n = howwe.get_or_create(db, c)
    if n is None:
        raise HTTPException(422, "يُكتب «كيف تحققنا» بعد اعتماد الحكم.")
    return n


def _how_out(db: Session, c: Claim, n, user: User) -> dict:
    from marsad.engines.service import get_engine_settings

    st = get_engine_settings(db)
    perms = effective_permissions(user)
    ready = bool(st.get("enabled", True)) and bool(st.get("default_engine_id") or st.get("multi_engine_ids")
                                                    or (st.get("task_engines") or {}).get("explain_verification"))
    return {**howwe.view(db, c, n), "can_edit": bool(WRITE & perms), "assistant": ready and "engines.use" in perms}


@router.get("/claims/{cid}/howwe")
def get_howwe(cid: int, user: User = Depends(viewer), db: Session = Depends(get_db)):
    c = _claim(db, cid)
    n = _persist(db, lambda: howwe.get_or_create(db, c))
    return _how_out(db, c, n, user)


class HowIn(BaseModel):
    text: str
    source: str = "manual"  # manual | template | assistant (حين يختار الصحفي صياغة المساعد كما هي)


@router.put("/claims/{cid}/howwe")
def put_howwe(cid: int, body: HowIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    c = _claim(db, cid)
    n = _note(db, c)
    try:
        howwe.save(db, user, n, body.text, body.source)
    except howwe.NoteError as x:
        raise HTTPException(422, str(x)) from None
    db.commit()
    return _how_out(db, c, n, user)


@router.post("/claims/{cid}/howwe/approve")
def approve_howwe(cid: int, body: Approve, user: User = Depends(writer), db: Session = Depends(get_db)):
    c = _claim(db, cid)
    n = _note(db, c)
    if body.approve and _stale(n, body.base_updated_at):
        raise HTTPException(409, "عُدّل الشرح بعد أن فتحته. راجع النص الحالي ثم اعتمده.")
    try:
        warning = howwe.approve(db, user, n, body.approve, body.privacy_checked)
    except howwe.NoteForbidden as e:
        raise HTTPException(403, str(e)) from None
    except howwe.NoteError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return {**_how_out(db, c, n, user), **({"warning": warning} if warning else {})}


@router.post("/claims/{cid}/howwe/template")
def reset_howwe(cid: int, user: User = Depends(writer), db: Session = Depends(get_db)):
    """يعيد بناء القالب من الأدلة الحالية (بعد إضافة دليل مثلًا) ويضعه نصًا للمراجعة."""
    c = _claim(db, cid)
    n = _note(db, c)
    v = howwe.current(c)
    n.template_text = howwe.template(db, c, v)
    howwe.save(db, user, n, n.template_text, "template")
    db.commit()
    return _how_out(db, c, n, user)


@router.post("/claims/{cid}/howwe/assistant")
def ask_assistant(cid: int, bg: BackgroundTasks, user: User = Depends(require("engines.use")), db: Session = Depends(get_db)):
    from marsad.engines import service as engines

    if not (WRITE & effective_permissions(user)):
        raise HTTPException(403, NO_PERM)
    c = _claim(db, cid)
    n = _note(db, c)
    try:
        bid = howwe.ai_request(db, user, c, n)
    except engines.EngineError as x:
        raise HTTPException(422, str(x)) from None
    db.commit()
    bg.add_task(engines.execute_batch, bid)
    return _how_out(db, c, n, user)
