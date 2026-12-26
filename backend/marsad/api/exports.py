"""قائمة «تصدير» الموحّدة: كل جدول في البرنامج بصيغ Excel وWord وPDF (عرض طباعة) وCSV وJSON ونص للنسخ.

GET /api/export/{dataset}?fmt=xlsx|csv|docx|json|print|text&from=&to=&q=&status=&cols=
GET /api/export/claim/{id}            تقرير شائعة واحدة
GET /api/export/case/{id}             ملف التحقيق (لأعضائه فقط)
GET /api/export/case/{id}/money       تدفقات المال
GET /api/export/case/{id}/timeline    الخط الزمني
GET /api/export/story/{id}            الخط الزمني لقصة
GET /api/export/report/{id}           الموجز أو التقرير
GET /api/export/datasets              ما يستطيع المستخدم تصديره (تُخفي الواجهة ما لا يحق له)
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad.api.deps import current_user
from marsad.core import exports as ex
from marsad.core.exports import Doc, Table
from marsad.db import get_db
from marsad.models import User
from marsad.rbac.service import effective_permissions
from marsad.core.arabic import count_ar
from marsad.text import search_terms

router = APIRouter(prefix="/api/export", tags=["exports"])

ALL = ("xlsx", "csv", "docx", "json", "print", "text")
CLAIM_VIEW = {"monitor.view", "claims.create", "verdicts.approve"}
CASE_VIEW = {"cases.create", "stories.write", "stories.approve"}
ITEM_STATUS = {"live": "منشور", "edited": "عُدّل بعد النشر", "deleted": "حُذف"}
SOURCE_STATUS = {"ok": "يعمل", "error": "متوقف", "new": "بانتظار أول فحص", "paused": "موقوف يدويًا"}
SOURCE_KIND = {"rss": "خلاصة الأخبار", "sitemap": "خريطة الموقع", "page": "صفحة", "telegram": "تيليغرام", "youtube": "يوتيوب",
               "gdelt": "تغطية إعلامية عالمية", "social": "منصة اجتماعية", "manual": "يدوي"}
OUTLET_KIND = {"news": "موقع إخباري", "official": "جهة رسمية", "party": "حزب", "public_figure": "شخصية عامة",
               "institution": "مؤسسة", "factcheck": "منصة تحقق", "channel": "قناة أو حساب على منصة", "other": "أخرى"}
ENTITY_KIND = {"person": "شخص", "org": "جهة", "place": "مكان"}
CASE_STATUS = {"open": "مفتوح", "closed": "مغلق"}
ACCESS = {"owner": "مالك", "edit": "تحرير", "view": "قراءة"}
RECORD_STATUS = {"confirmed": "مؤكد", "suggested": "مقترح", "rejected": "مرفوض", "open": "مفتوحة", "done": "منجزة", "": ""}

# مجموعة البيانات ← (العنوان، الصلاحيات المطلوبة كلها، أي واحدة من هذه، الصيغ، يقبل الفترة، حالات التصفية)
DATASETS: dict[str, dict] = {
    "claims": {"title": "الشائعات والأحكام", "all": {"data.export"}, "any": CLAIM_VIEW, "period": True,
               "statuses": {"new": "جديد", "assigned": "مُسند", "investigating": "قيد التحقق", "proposed": "بانتظار المراجعة",
                            "verdict": "معتمد", "dismissed": "مرفوض", "archived": "مؤرشف"}, "key": "claims"},
    "items": {"title": "الأخبار المرصودة", "all": {"monitor.view", "data.export"}, "period": True, "statuses": ITEM_STATUS, "key": "monitor"},
    "sources": {"title": "المصادر", "all": {"sources.view", "data.export"}, "statuses": SOURCE_STATUS, "key": "monitor"},
    "entities": {"title": "الأشخاص والجهات", "all": {"monitor.view", "data.export"}, "statuses": ENTITY_KIND, "key": "monitor"},
    "stories": {"title": "القصص", "all": {"monitor.view", "data.export"}, "period": True, "key": "monitor"},
    "ratings": {"title": "تقييم المواقع", "all": {"ratings.view", "data.export"}, "statuses": OUTLET_KIND, "key": "reports"},
    "impact": {"title": "أثر التحقق", "all": {"stats.view", "data.export"}, "period": True, "key": "reports"},
    "response": {"title": "أزمنة الاستجابة", "all": {"data.export"}, "any": CLAIM_VIEW, "period": True, "key": "reports"},
    "cases": {"title": "تحقيقاتي", "any": CASE_VIEW, "key": "cases"},
}


# قواعد التصدير خارج «تصدير البيانات» (data.export)، صريحة ومختبرة (tests/test_accounts_permissions.py):
# البيانات الشخصية تُنقل لصاحبها، وعمل المدرّس لصفه، والنشرة حسب حالتها. كل ما عداها يحتاج data.export.
EXPORT_RULES: dict[str, dict] = {
    "foi": {"needs_any": {"foi.use"}, "data_export": False, "saved": False,
            "why": "طلباتي (وما شوركه معي) بياناتي أنا: أنقلها دون «تصدير البيانات»، ولا تُحفظ نسخة في المجلد المشترك"},
    "contacts": {"needs_any": {"contacts.use"}, "data_export": False, "saved": False,
                 "why": "دفتر مصادري الخاص: لصاحبه وحده، ولا تُحفظ نسخة في مجلدات البرنامج"},
    "gradebook": {"needs_any": {"classes.teach", "users.manage"}, "data_export": False, "saved": True,
                  "why": "مدرّس الصف (أو المدير) يصدّر درجات صفه هو فقط"},
    "bulletin_draft": {"needs_any": {"claims.create", "verdicts.propose", "verdicts.approve"}, "data_export": False, "saved": False,
                       "why": "مسودة النشرة لمن يحرّرها فقط، ولا تُحفظ"},
    "bulletin_approved": {"needs_any": {"monitor.view", "claims.create", "verdicts.propose", "verdicts.approve"}, "data_export": False,
                          "saved": True, "why": "النشرة المعتمدة لكل من يرى المرصد"},
    "audit": {"needs_all": {"audit.view", "data.export"}, "data_export": True, "saved": True,
              "why": "سجل العمليات يحتاج «عرض سجل التدقيق» و«تصدير البيانات» معًا"},
}


def rule_allows(rule: str, perms: set[str]) -> bool:
    r = EXPORT_RULES[rule]
    return (not r.get("needs_any") or bool(r["needs_any"] & perms)) and r.get("needs_all", set()) <= perms


def _allowed(spec: dict, perms: set[str]) -> bool:
    return spec.get("all", set()) <= perms and (not spec.get("any") or bool(spec["any"] & perms))


def _fmt(fmt: str, allowed: tuple[str, ...] = ALL) -> str:
    if fmt not in allowed:
        raise HTTPException(422, f"الصيغة غير متاحة هنا. المتاح: {'، '.join(allowed)}")
    return fmt


def _period(ctx: ex.Ctx, start: str | None, end: str | None) -> tuple[datetime | None, datetime | None]:
    """تاريخان محليان (2026-12-01) ← بداية اليوم الأول ونهاية اليوم الأخير بتوقيت البرنامج."""
    def day(v: str):
        d = datetime.fromisoformat(v.strip()[:10]).date()
        if not 1900 <= d.year <= 2100:
            raise ValueError
        return d

    try:
        s = datetime.combine(day(start), time.min, ctx.tz) if start else None
        e = datetime.combine(day(end), time.min, ctx.tz) + timedelta(days=1) if end else None
    except (ValueError, OverflowError, TypeError):
        raise HTTPException(422, "اكتب التاريخ بصيغة 2026-12-01، بين سنة 1900 وسنة 2100.") from None
    if s and e and e <= s:
        raise HTTPException(422, "تاريخ النهاية قبل تاريخ البداية")
    return s, e


def _pick(cols: list[tuple], want: str | None) -> list[tuple]:
    if not want:
        return cols
    keys = [k.strip() for k in want.split(",") if k.strip()]
    chosen = [c for k in keys for c in cols if c[0] == k]
    return chosen or cols


def _base(request: Request) -> str:
    return str(request.base_url).rstrip("/")


@router.get("/datasets")
def datasets(user: User = Depends(current_user)):
    """ما يحق للمستخدم تصديره، مع الحالات المتاحة للتصفية، لتعرض الواجهة الخيارات الصحيحة فقط."""
    perms = effective_permissions(user)
    return {k: {"title": v["title"], "period": bool(v.get("period")), "statuses": v.get("statuses", {})}
            for k, v in DATASETS.items() if _allowed(v, perms)}


# ---------- الجداول ----------

def _claims(db: Session, request: Request, s, e, q: str, status: str | None) -> Table:
    from marsad.claims import core
    from marsad.models.claims import Claim
    from marsad.models.monitoring import Item

    stmt = select(Claim).order_by(Claim.created_at.desc())
    if s:
        stmt = stmt.where(Claim.created_at >= s)
    if e:
        stmt = stmt.where(Claim.created_at < e)
    if status:
        stmt = stmt.where(Claim.status == status)
    for t in search_terms(q or ""):
        stmt = stmt.where(Claim.norm.contains(t, autoescape=True))
    claims = list(db.scalars(stmt.limit(20000)))
    first = {i.id: i.url for i in db.scalars(select(Item).where(Item.id.in_({c.first_item_id for c in claims if c.first_item_id})))}
    base = _base(request)
    rows = []
    from marsad.models.observatory import ClaimPlace, VerificationNote

    places = {p.claim_id: p for p in db.scalars(select(ClaimPlace).where(ClaimPlace.claim_id.in_([c.id for c in claims] or [-1])))}
    approver_ids = {v.approved_by for c in claims for v in c.verdicts if v.status == "approved"}
    names = _names(db, approver_ids)
    vids = [v.id for c in claims for v in c.verdicts if v.status == "approved"]
    hows = {n.verdict_id: n.text for n in db.scalars(select(VerificationNote).where(VerificationNote.verdict_id.in_(vids or [-1]),
                                                                                       VerificationNote.status == "approved"))}
    for c in claims:
        v = core.current_verdict(c, approved_only=True)  # آخر حكم معتمد فقط: التصحيح يحل محل ما قبله
        rows.append({"id": c.id, "text": c.text, "speaker": c.speaker, "first_seen": c.first_seen_at or c.created_at,
                     "appearances": len(c.appearances), "returns": sum(a.kind == "return" for a in c.appearances),
                     "status": DATASETS["claims"]["statuses"].get(c.status, c.status), "verdict": v.label if v else "",
                     "grade": v.evidence_grade if v else "", "explanation": v.explanation if v else "",
                     "approved_at": v.approved_at if v else None, "evidence": len(c.evidence),
                     "corrected": "نعم" if v and sum(x.status == "approved" for x in c.verdicts) > 1 else "",
                     "first_url": first.get(c.first_item_id, ""), "link": f"{base}/claims/{c.id}",
                     "sublabel": v.sublabel if v else "", "how": hows.get(v.id, "") if v else "",
                     "governorate": places[c.id].governorate if c.id in places else "",
                     "topic": places[c.id].topic if c.id in places else "",
                     "approver": names.get(v.approved_by, "") if v else "", "published_url": v.published_url if v else "",
                     "self_approved": "نعم" if v and (v.meta or {}).get("self_approved") else ""})
    cols = [("id", "الرقم"), ("text", "نص الشائعة"), ("speaker", "القائل"), ("first_seen", "أول ظهور"), ("appearances", "مرات الظهور"),
            ("returns", "مرات العودة"), ("status", "الحالة"), ("verdict", "الحكم المعتمد"), ("grade", "درجة الدليل"),
            ("sublabel", "وصف الحكم"), ("explanation", "الشرح"), ("how", "كيف تحققنا"), ("approved_at", "تاريخ الاعتماد"),
            ("approver", "اعتمده"), ("self_approved", "اعتماد ذاتي"), ("corrected", "صُحّح حكمه"), ("evidence", "عدد الأدلة"), ("governorate", "المحافظة"),
            ("topic", "الموضوع"), ("first_url", "رابط أول ظهور", "url"), ("published_url", "رابط المقال المنشور", "url"),
            ("link", "الرابط في البرنامج", "url")]
    return Table("الشائعات والأحكام", cols, rows)


def _items(db: Session, request: Request, s, e, q: str, status: str | None) -> Table:
    from marsad.models.monitoring import Item, Outlet, Source
    from zoneinfo import ZoneInfo

    from marsad.monitor.pubtime import tz_info
    from marsad.monitor.service import published_date_only

    from marsad.search import item_when

    when = item_when()  # الفترة والترتيب حسب وقت النشر (أو الرصد إن لم يُعلن)، كما في شاشة الرصد
    stmt = (select(Item, Outlet, Source).join(Outlet, Outlet.id == Item.outlet_id).join(Source, Source.id == Item.source_id)
            .order_by(when.desc(), Item.id.desc()))
    if s:
        stmt = stmt.where(when >= s)
    if e:
        stmt = stmt.where(when < e)
    if status:
        stmt = stmt.where(Item.status == status)
    for t in search_terms(q or ""):
        stmt = stmt.where(Item.norm.contains(t, autoescape=True))
    rows = []
    base = _base(request)
    for i, o, src in db.execute(stmt.limit(50000)).all():
        tzi = tz_info(o.country)
        pub, label = "", ""
        if i.published_at:
            date_only = published_date_only(i)

            pub = i.published_at.date() if date_only else ex.wall(i.published_at, ZoneInfo(tzi["tz"]))
            label = "الساعة غير معلنة" if date_only else f"بتوقيت {tzi['tz_label']}"
        rows.append({"title": i.title, "outlet": o.name, "source": src.title or src.url, "published": pub, "published_tz": label,
                     "captured": i.captured_at, "status": ITEM_STATUS.get(i.status, i.status), "version": i.version,
                     "url": i.url, "link": f"{base}/monitor?item={i.id}"})
    cols = [("title", "العنوان"), ("outlet", "الجهة"), ("source", "المصدر"), ("published", "وقت النشر"), ("published_tz", "توقيت النشر"),
            ("captured", "وقت الرصد"), ("status", "الحالة"), ("version", "عدد النسخ"), ("url", "رابط الخبر", "url")]
    return Table("الأخبار المرصودة", cols, rows, {"note": "وقت النشر بتوقيت بلد الموقع؛ وقت الرصد بتوقيت البرنامج."})


def _sources(db: Session, request: Request, s, e, q: str, status: str | None) -> Table:
    from marsad.models.monitoring import Outlet, Source
    from marsad.text import normalize_ar

    stmt = select(Source, Outlet).join(Outlet, Outlet.id == Source.outlet_id).order_by(Outlet.name, Source.id)
    if status:
        stmt = stmt.where(Source.status == status)
    rows = []
    nq = normalize_ar(q or "")
    for src, o in db.execute(stmt).all():
        if nq and nq not in normalize_ar(f"{o.name} {src.title} {src.url}"):
            continue
        rows.append({"outlet": o.name, "outlet_kind": OUTLET_KIND.get(o.kind, o.kind), "country": o.country, "title": src.title,
                     "url": src.url, "kind": SOURCE_KIND.get(src.kind, src.kind), "minutes": src.check_minutes,
                     "status": SOURCE_STATUS.get(src.status, src.status) if src.active else "معطّل", "last_ok": src.last_ok_at,
                     "last_item": src.last_item_at, "error": src.last_error[:300] if src.status == "error" else "", "tags": src.tags})
    cols = [("outlet", "الجهة"), ("outlet_kind", "نوع الجهة"), ("country", "البلد"), ("title", "اسم المصدر"), ("url", "الرابط", "url"),
            ("kind", "طريقة الرصد"), ("minutes", "يُفحص كل (دقيقة)"), ("status", "الحالة"), ("last_ok", "آخر فحص ناجح"),
            ("last_item", "آخر خبر"), ("error", "سبب التوقف"), ("tags", "الوسوم")]
    return Table("المصادر", cols, rows)


def _entities(db: Session, request: Request, s, e, q: str, status: str | None) -> Table:
    from marsad.models.analysis import Entity, EntityMention
    from marsad.text import normalize_ar

    cnt = func.count(EntityMention.id).label("n")
    stmt = select(Entity, cnt).join(EntityMention, EntityMention.entity_id == Entity.id).group_by(Entity.id)
    if status:
        stmt = stmt.where(Entity.kind == status)
    if q:
        stmt = stmt.where(Entity.norm.contains(normalize_ar(q), autoescape=True))
    base = _base(request)
    rows = [{"name": en.name, "kind": ENTITY_KIND.get(en.kind, en.kind), "mentions": n, "aliases": en.aliases,
             "link": f"{base}/entities/{en.id}"} for en, n in db.execute(stmt.order_by(cnt.desc()).limit(20000)).all()]
    cols = [("name", "الاسم"), ("kind", "النوع"), ("mentions", "مرات الذكر"), ("aliases", "أسماء بديلة"), ("link", "الرابط في البرنامج", "url")]
    return Table("الأشخاص والجهات", cols, rows)


def _stories(db: Session, request: Request, s, e, q: str, status: str | None) -> Table:
    from marsad.models.analysis import Story

    stmt = select(Story).where(Story.item_count >= 1).order_by(Story.updated_at.desc())
    if s:
        stmt = stmt.where(Story.updated_at >= s)
    if e:
        stmt = stmt.where(Story.created_at < e)
    for t in search_terms(q or ""):
        stmt = stmt.where(Story.norm.contains(t, autoescape=True))
    base = _base(request)
    rows = [{"title": x.title, "items": x.item_count, "sources": x.source_count, "created": x.created_at, "updated": x.updated_at,
             "link": f"{base}/stories/{x.id}"} for x in db.scalars(stmt.limit(20000))]
    cols = [("title", "القصة"), ("items", "عدد الأخبار"), ("sources", "عدد المصادر"), ("created", "أول ظهور"), ("updated", "آخر تحديث"),
            ("link", "الرابط في البرنامج", "url")]
    return Table("القصص", cols, rows)


def _ratings(db: Session, request: Request, s, e, q: str, status: str | None) -> Table:
    from marsad.api.ratings import INTERNAL
    from marsad.models.monitoring import Outlet
    from marsad.ratings import core

    meth = core.current_methodology(db)
    stmt = select(Outlet).order_by(Outlet.name).where(Outlet.kind == (status or "news"))
    rows = []
    for o in db.scalars(stmt):
        r = core.compute(db, o, meth=meth)
        if not r["items"]:
            continue
        row = {"outlet": o.name, "composite": r["composite"], "items": r["items"],
               "missing": "، ".join(core.INDICATORS[k]["ar"] for k in r["missing"])}
        for k, v in r["indicators"].items():
            row[k] = None if v["value"] is None else round(v["value"] * 100)
        rows.append(row)
    rows.sort(key=lambda r: (r["composite"] is None, -(r["composite"] or 0), r["outlet"]))
    db.commit()
    cols = [("outlet", "الجهة"), ("composite", "المؤشر المركب (من 100)"), ("items", "عدد الأخبار"),
            *[(k, f"{v['ar']} ٪") for k, v in core.INDICATORS.items()], ("missing", "مؤشرات بلا عينة كافية")]
    return Table("تقييم المواقع", cols, rows, {"notice": INTERNAL,
                                              "subtitle": f"المنهجية الإصدار {meth.version} · آخر {count_ar(meth.period_days, 'day')}"})


def _impact(db: Session, request: Request, s, e, q: str, status: str | None) -> Table:
    from marsad.analytics import core
    from marsad.api.stats import impact_table

    s2, e2 = core.period(30, s.date().isoformat() if s else None, (e - timedelta(days=1)).date().isoformat() if e and s else None)
    return impact_table(db, s2, e2)


def _cases(db: Session, request: Request, s, e, q: str, status: str | None) -> Table:
    from marsad.cases import core

    base = _base(request)
    rows = [{"title": c.title, "status": CASE_STATUS.get(c.status, c.status), "access": ACCESS.get(a, a), "updated": c.updated_at,
             "link": f"{base}/cases/{c.id}"} for c, a in core.user_cases(db, request.state.user)]
    return Table("تحقيقاتي", [("title", "التحقيق"), ("status", "الحالة"), ("access", "صلاحيتي"), ("updated", "آخر تحديث"),
                              ("link", "الرابط في البرنامج", "url")], rows,
                 {"notice": "عناوين التحقيقات فقط؛ محتواها لأعضائها داخل البرنامج."})


def _response(db: Session, request: Request, s, e, q: str, status: str | None) -> Table:
    """لكل شائعة: أول ظهور ← أول بيان أو نفي رسمي ← اعتماد الحكم، والمدد بينها (للتواصل الحكومي وتقارير الأداء)."""
    from marsad.claims import standards as st
    from marsad.models.claims import Claim

    stmt = select(Claim).where(Claim.status != "archived").order_by(Claim.created_at.desc())
    if s:
        stmt = stmt.where(Claim.created_at >= s)
    if e:
        stmt = stmt.where(Claim.created_at < e)
    for t in search_terms(q or ""):
        stmt = stmt.where(Claim.norm.contains(t, autoescape=True))
    rows, to_off, to_ver = [], [], []
    for c in db.scalars(stmt.limit(20000)):
        rt = st.response_times(db, c)
        if rt["to_official_h"] is not None:
            to_off.append(rt["to_official_h"])
        if rt["to_verdict_h"] is not None:
            to_ver.append(rt["to_verdict_h"])
        rows.append({"id": c.id, "text": c.text, "first_seen": rt["first_seen"], "official": rt["official"], "verdict": rt["verdict"],
                     "to_official": rt["to_official_h"], "to_verdict": rt["to_verdict_h"], "between": rt["official_to_verdict_h"]})

    def median(xs):
        xs = sorted(xs)
        return None if not xs else (xs[len(xs) // 2] if len(xs) % 2 else (xs[len(xs) // 2 - 1] + xs[len(xs) // 2]) / 2)

    note = (f"الوسيط من الظهور إلى البيان الرسمي: {st.hours_text(median(to_off))}؛ "
            f"ومن الظهور إلى الحكم: {st.hours_text(median(to_ver))}.")
    return Table("أزمنة الاستجابة", [("id", "الرقم"), ("text", "نص الشائعة"), ("first_seen", "أول ظهور"), ("official", "أول بيان رسمي"),
                                     ("verdict", "اعتماد الحكم"), ("to_official", "ساعات حتى البيان الرسمي"),
                                     ("to_verdict", "ساعات حتى الحكم"), ("between", "ساعات من البيان إلى الحكم")], rows,
                 {"note": note, "widths": {"id": 6, "text": 34}})


BUILD = {"claims": _claims, "items": _items, "sources": _sources, "entities": _entities, "stories": _stories,
         "ratings": _ratings, "impact": _impact, "cases": _cases, "response": _response}


# ---------- تقرير ادّعاء واحد ----------

def claim_doc(db: Session, request: Request, cid: int) -> Doc:
    from marsad.claims import core
    from marsad.models.claims import Claim
    from marsad.models.monitoring import Item, Outlet

    c = db.get(Claim, cid)
    if c is None:
        raise HTTPException(404, "الشائعة غير موجودة")
    v = core.current_verdict(c, approved_only=True)
    pending = next((x for x in reversed(c.verdicts) if x.status == "proposed"), None)
    first = db.get(Item, c.first_item_id) if c.first_item_id else None
    base = _base(request)
    from marsad.claims import standards as st

    tz = ex.context(db).tz
    blocks: list[tuple] = []
    if v and (corr := st.correction_line(db, c, tz)):
        blocks.append(("notice", corr))  # كل ما يُصدَّر بعد التصحيح يحمل إشعاره في أعلاه
    blocks.append(("p", f"«{c.text}»"))
    kv = [("الحالة", DATASETS["claims"]["statuses"].get(c.status, c.status)), ("أول ظهور", c.first_seen_at or c.created_at),
          ("مرات الظهور", len(c.appearances)), ("مرات العودة", sum(a.kind == "return" for a in c.appearances))]
    if c.speaker:
        kv.insert(0, ("القائل", c.speaker))
    if first:
        o = db.get(Outlet, first.outlet_id)
        kv.append(("أول مصدر", f"{o.name if o else ''} — {first.title}"))
    kv.append(("الرابط في البرنامج", f"{base}/claims/{c.id}"))
    blocks.append(("kv", kv))
    blocks.append(("h", "نتيجة التحقق"))
    if v:
        blocks.append(("kv", [("الحكم", st.label_text(v)), ("درجة الدليل", v.evidence_grade), ("تاريخ الاعتماد", v.approved_at)]
                       + ([("رابط المقال المنشور", v.published_url)] if v.published_url else [])))
        if v.explanation:
            blocks.append(("p", v.explanation))
        from marsad.observatory.howwe import approved_text

        if how := approved_text(db, c, v):  # «كيف تحققنا» بعد أن يعتمده الصحفي
            blocks.extend([("h", "كيف تحققنا"), ("p", how)])
        if sum(x.status == "approved" for x in c.verdicts) > 1 and not st.correction_info(db, c):
            blocks.append(("notice", "صُحّح هذا الحكم بعد اعتماده أول مرة؛ المعروض هنا آخر حكم معتمد."))
    else:
        blocks.append(("notice", "لا حكم معتمد بعد." + (f" مقترح بانتظار الاعتماد: «{pending.label}»." if pending else "")))
    blocks += _standards_blocks(db, c, v, tz)
    # سرية الدليل (J2): «داخلي فقط» لا يدخل التقرير المصدَّر، و«يُوصف دون اسم» يظهر بوصفه وحده
    shown = []
    for x in c.evidence:
        conf = (x.data or {}).get("confidential") or "public"
        if conf == "internal":
            continue
        if conf == "described":
            from types import SimpleNamespace

            x = SimpleNamespace(kind=x.kind, title=(x.data or {}).get("public_desc") or "مصدر طلب عدم ذكر اسمه", grade=x.grade,
                                is_conclusive=x.is_conclusive, note="", url="", sha256="")
        shown.append(x)
    hidden = len(c.evidence) - len(shown)
    blocks.append(("h", f"الأدلة ({len(shown)})"))
    if hidden:
        blocks.append(("notice", f"{'دليل داخلي واحد لا يظهر' if hidden == 1 else f'{hidden} أدلة داخلية لا تظهر'} في هذا التقرير (سرية المصدر)."))
    kinds = {"note": "ملاحظة", "link": "رابط", "item": "خبر مؤرشف", "file": "ملف", "check": "نتيجة فحص", "official": "مصدر رسمي",
             "document": "وثيقة رسمية"}
    # «قاطع» داخل عمود الدرجة (كان عمودًا مستقلًا يبقى فارغًا)، وأعمدة بعرض يتسع للكلمات فلا تتكسر حرفًا حرفًا
    blocks.append(("table", Table("الأدلة", [("n", "#"), ("kind", "النوع"), ("title", "الدليل"), ("grade", "الدرجة"),
                                            ("note", "ملاحظة"), ("url", "الرابط", "url"), ("sha", "بصمة الملف")],
                                  [{"n": n, "kind": kinds.get(x.kind, x.kind), "title": x.title,
                                    "grade": x.grade or ("قاطع" if x.is_conclusive else ""), "note": x.note, "url": x.url,
                                    "sha": x.sha256[:12]} for n, x in enumerate(shown, 1)],
                                  {"widths": {"n": 4, "kind": 11, "title": 31, "grade": 11, "note": 21, "url": 13, "sha": 9}})))
    apps = sorted(c.appearances, key=lambda a: a.added_at)
    items = {i.id: i for i in db.scalars(select(Item).where(Item.id.in_({a.item_id for a in apps})))}
    outlets = {o.id: o.name for o in db.scalars(select(Outlet).where(Outlet.id.in_({i.outlet_id for i in items.values()})))}
    kind_ar = {"first": "أول ظهور", "appearance": "تكرار", "return": "عودة بعد التحقق"}
    blocks.append(("h", f"أين ظهر ({len(apps)})"))
    blocks.append(("table", Table("الظهور", [("at", "الوقت"), ("kind", "النوع"), ("outlet", "الجهة"), ("title", "العنوان"), ("url", "الرابط", "url")],
                                  [{"at": (items[a.item_id].published_at or items[a.item_id].captured_at) if a.item_id in items else a.added_at,
                                    "kind": kind_ar.get(a.kind, a.kind),
                                    "outlet": outlets.get(items[a.item_id].outlet_id, "") if a.item_id in items else "",
                                    "title": items[a.item_id].title if a.item_id in items else "",
                                    "url": items[a.item_id].url if a.item_id in items else ""} for a in apps],
                                  {"widths": {"at": 16, "kind": 13, "outlet": 16, "title": 35, "url": 20}})))
    from marsad.agents.plans import report_blocks as _plan_blocks  # خطط التحقق (داخلية، O2)

    blocks += _plan_blocks(db, c)
    blocks += _accountability_blocks(db, c, v, pending)
    return Doc("تقرير الشائعة", blocks, {"name": c.text[:60]})


def _names(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    return {u.id: u.full_name or u.email.split("@")[0] for u in db.scalars(select(User).where(User.id.in_(ids or {-1})))}


def _standards_blocks(db: Session, c, v, tz) -> list[tuple]:
    """لماذا اخترنا الشائعة، والتواصل مع صاحبه، وأزمنة الاستجابة."""
    from marsad.claims import standards as st

    out: list[tuple] = []
    why = (c.meta or {}).get("why_chosen") or {}
    contact = (c.meta or {}).get("claimant_contact") or {}
    out.append(("h", "لماذا اخترنا هذه الشائعة"))
    out.append(("p", why.get("text") or st.why_prefill(db, c)))
    out.append(("h", "التواصل مع صاحب الشائعة"))
    if contact.get("result") or contact.get("date"):
        out.append(("kv", [("التاريخ", contact.get("date", "") and datetime.fromisoformat(contact["date"]).date()),
                           ("الوسيلة", st.CONTACT_CHANNELS.get(contact.get("channel", ""), "")),
                           ("النتيجة", st.CONTACT_RESULTS.get(contact.get("result", ""), ""))]
                   + ([("ما قاله", contact["note"])] if contact.get("note") else [])))
    elif contact.get("skip"):
        out.append(("p", f"لم نتواصل معه: {contact['skip']}"))
    else:
        out.append(("p", "لم يُسجَّل تواصل مع صاحب الشائعة."))
    rt = st.response_times(db, c)
    out.append(("h", "أزمنة الاستجابة"))
    out.append(("kv", [("أول ظهور", rt["first_seen"] or ""), ("أول نفي أو بيان رسمي", rt["official"] or "لم يُسجَّل"),
                       ("اعتماد الحكم", rt["verdict"] or "لم يُعتمد بعد"),
                       ("من الظهور إلى البيان الرسمي", st.hours_text(rt["to_official_h"])),
                       ("من الظهور إلى الحكم", st.hours_text(rt["to_verdict_h"]))]))
    return out


def _accountability_blocks(db: Session, c, v, pending) -> list[tuple]:
    """المساءلة: من اقترح، ومن اعتمد، ومن أكمل قائمة «قبل النشر» أو تجاوزها وسببه، ومتى."""
    from marsad.desk.prepublish import get as pp_get

    p = pp_get(db, "claim", c.id)
    target = v or pending
    names = _names(db, {c.created_by, target.author_id if target else None, v.approved_by if v else None,
                        p.decided_by if p else None})
    kv: list[tuple] = [("سجّل الشائعة", f"{names.get(c.created_by, 'آليًا من الرصد' if c.origin == 'auto' else '—')}"),
                       ("وقت التسجيل", c.created_at)]
    if target:
        kv += [("اقترح الحكم", names.get(target.author_id, "—")), ("وقت الاقتراح", target.created_at)]
    if v:
        kv += [("اعتمد الحكم", names.get(v.approved_by, "—")), ("وقت الاعتماد", v.approved_at)]
    if p and p.outcome:
        kv += [("قائمة «قبل النشر»", ("أكملها " if p.outcome == "completed" else "تجاوزها ") + names.get(p.decided_by, "—")),
               ("وقت القرار", p.decided_at)]
        if p.outcome == "override" and p.reason:
            kv.append(("سبب التجاوز", p.reason))
    else:
        kv.append(("قائمة «قبل النشر»", "لم تُستعمل"))
    return [("h", "المساءلة"), ("kv", kv)]


# ---------- ملف التحقيق ----------

def _case(db: Session, cid: int, user: User):
    from marsad.cases import core
    from marsad.models.cases import Case

    if not (CASE_VIEW & effective_permissions(user)):
        raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
    try:
        return core.require_access(db, db.get(Case, cid), user, "view")
    except core.CaseError as e:
        raise HTTPException(e.status, str(e)) from None


def _records(db: Session, c, kind: str) -> list[dict]:
    from marsad.cases import core
    from marsad.models.cases import CaseDocument, CaseRecord

    docs = {d.id: d.number for d in db.scalars(select(CaseDocument).where(CaseDocument.case_id == c.id))}
    stmt = (select(CaseRecord).where(CaseRecord.case_id == c.id, CaseRecord.kind == kind)
            .order_by(CaseRecord.at_date.is_(None), CaseRecord.at_date, CaseRecord.id))
    return [{**core.record_view(c, r, docs), "_at": r.at_date} for r in db.scalars(stmt)]


def _doc_ref(r: dict) -> str:
    return (f"وثيقة {r['doc']}" + (f"، ص {r['page']}" if r.get("page") else "")) if r.get("doc") else ""


def money_table(db: Session, c) -> tuple[Table, Table]:
    rows = [r for r in _records(db, c, "money") if r["status"] != "rejected"]
    flows: dict[tuple, dict] = defaultdict(lambda: {"total": 0.0, "count": 0})
    for r in rows:
        if r["status"] == "confirmed" and r["amount"] is not None:
            f = flows[(r.get("from", ""), r.get("to", ""), r.get("currency", ""))]
            f["total"] += r["amount"]
            f["count"] += 1
    detail = Table("تدفقات المال", [("date", "التاريخ"), ("from", "من"), ("to", "إلى"), ("amount", "المبلغ"), ("currency", "العملة"),
                                   ("purpose", "الغرض"), ("status", "الحالة"), ("ref", "المصدر")],
                   [{"date": r["_at"].date() if r["_at"] else None, "from": r.get("from", ""), "to": r.get("to", ""), "amount": r["amount"],
                     "currency": r.get("currency", ""), "purpose": r.get("purpose", ""), "status": RECORD_STATUS.get(r["status"], r["status"]),
                     "ref": _doc_ref(r)} for r in rows], {"sheet": "تدفقات المال"})
    summary = Table("مجموع كل تدفق (المؤكد فقط)", [("from", "من"), ("to", "إلى"), ("total", "المجموع"), ("currency", "العملة"), ("count", "عدد الدفعات")],
                    [{"from": k[0], "to": k[1], "currency": k[2], "total": v["total"], "count": v["count"]}
                     for k, v in sorted(flows.items(), key=lambda kv: -kv[1]["total"])], {"sheet": "المجاميع"})
    return detail, summary


def timeline_table(db: Session, c) -> Table:
    rows = [r for r in _records(db, c, "event") if r["status"] != "rejected"]
    return Table("الخط الزمني", [("date", "التاريخ"), ("title", "الحدث"), ("status", "الحالة"), ("ref", "المصدر")],
                 [{"date": r["_at"].date() if r["_at"] else None, "title": _event_text(r),
                   "status": RECORD_STATUS.get(r["status"], r["status"]), "ref": _doc_ref(r)} for r in rows],
                 {"sheet": "الخط الزمني"})


def _event_text(r: dict) -> str:
    """الحدث في عمود واحد: التفاصيل كثيرًا ما تكرر العنوان (العنوان أول الجملة)، فتُضاف فقط إن زادت عليه شيئًا جديدًا."""
    title, detail = (r.get("title") or "").strip(), (r.get("detail") or "").strip()
    if not detail or detail == title or title.startswith(detail):
        return title
    if not title or detail.startswith(title.rstrip("…. ")):
        return detail
    return f"{title} — {detail}"


def case_doc(db: Session, c) -> Doc:
    from marsad.cases import core
    from marsad.models.cases import CaseDocument, CaseMember

    docs = list(db.scalars(select(CaseDocument).where(CaseDocument.case_id == c.id).order_by(CaseDocument.number)))
    members = db.scalar(select(func.count()).select_from(CaseMember).where(CaseMember.case_id == c.id)) or 0
    blocks: list[tuple] = [("notice", "سري: ملف تحقيق داخلي لأعضاء التحقيق فقط.")]
    summary = core.dec(c, c.summary_enc, "") or ""
    blocks.append(("kv", [("الحالة", CASE_STATUS.get(c.status, c.status)), ("أُنشئ", c.created_at), ("آخر تحديث", c.updated_at),
                          ("عدد الوثائق", len(docs)), ("عدد الأعضاء", members)]))
    if summary:
        blocks += [("h", "الملخص"), ("p", summary)]
    blocks.append(("h", f"الوثائق ({len(docs)})"))
    blocks.append(("table", Table("الوثائق", [("n", "الرقم"), ("name", "اسم الملف"), ("kind", "النوع"), ("pages", "الصفحات"),
                                             ("added", "أُضيفت"), ("sha", "بصمة SHA-256")],
                                  [{"n": d.number, "name": core.dec(c, d.filename_enc, ""), "kind": d.kind, "pages": d.pages or None,
                                    "added": d.added_at, "sha": d.sha256} for d in docs])))
    tl = timeline_table(db, c)
    blocks += [("h", f"الخط الزمني ({len(tl.rows)})"), ("table", tl)]
    detail, summ = money_table(db, c)
    blocks += [("h", f"تدفقات المال ({len(detail.rows)})"), ("table", detail), ("table", summ)]
    agg: dict[str, dict] = {}
    for d in docs:
        for en in (core.dec(c, d.meta_enc, {}) or {}).get("entities", []):
            x = agg.setdefault(en["norm"], {"name": en["name"], "kind": en["kind"], "count": 0, "docs": set()})
            x["count"] += en["count"]
            x["docs"].add(d.number)
    ents = sorted(agg.values(), key=lambda x: -x["count"])
    blocks += [("h", f"الأشخاص والجهات في الوثائق ({len(ents)})"),
               ("table", Table("الأشخاص والجهات", [("name", "الاسم"), ("kind", "النوع"), ("count", "مرات الذكر"), ("docs", "في الوثائق")],
                               [{"name": x["name"], "kind": ENTITY_KIND.get(x["kind"], x["kind"]), "count": x["count"],
                                 "docs": "، ".join(map(str, sorted(x["docs"])))} for x in ents]))]
    return Doc(f"ملف التحقيق: {c.title}", blocks)


def _case_out(db: Session, c, user: User, obj, fmt: str, label: str, detail: str, auto: bool = False):
    """تصدير من تحقيق: يُسجَّل في سلسلة الحفظ، ولا تُحفظ نسخة غير مشفّرة إن كان تشفير الملفات مفعّلًا."""
    from marsad.cases import core

    ctx = ex.context(db)
    core.custody(db, c, user, "export", detail=f"{detail} ({fmt})")
    db.commit()
    # اسم الملف برقم التحقيق لا بعنوانه (كمجلده): العنوان قد يكشف الموضوع لمن يرى أسماء الملفات
    return ex.respond(obj, fmt, ctx, key="cases", label=label, title=core.case_folder(db, c), folders=(core.case_folder(db, c),),
                      save=not core.encrypt_files(db), autoprint=auto)


# ---------- المسارات ----------

@router.get("/claim/{cid}")
def export_claim(cid: int, request: Request, fmt: str = "docx", auto: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not (CLAIM_VIEW & effective_permissions(user)):
        raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
    _fmt(fmt, ("docx", "print", "json", "text", "xlsx"))
    d = claim_doc(db, request, cid)
    if fmt != "json":  # علامة «تقرير داخلي» باسم من نزّله: لا يُرسل إلى فريق النشر أو الناشرين (r2 B11)
        from marsad.core.arabic import date_ar
        from marsad.db import utcnow

        who = user.full_name or user.email
        d.blocks.insert(0, ("notice", f"تقرير داخلي — لا يُنشر ولا يُرسل خارج الفريق. نزّله {who} في "
                                      f"{date_ar(utcnow().astimezone(ex.context(db).tz))}. للنشر استعمل «حزمة جاهزة للنشر»."))
    # تقرير الادّعاء متاح لمن يرى الادّعاء (قرار للمراجعة)، ويُسجَّل من أخرجه وبأي صيغة
    from marsad.audit import record

    record(db, user, "claim.report", "claim", str(cid), None, {"fmt": fmt})
    db.commit()
    return ex.respond(d, fmt, ex.context(db), key="claims", label="تقرير ادعاء", title=d.meta["name"], autoprint=auto,
                      save=fmt not in ("print", "text") or "data.export" in effective_permissions(user))


@router.get("/case/{cid}")
def export_case(cid: int, fmt: str = "docx", auto: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _case(db, cid, user)
    _fmt(fmt, ("docx", "print", "xlsx", "json"))
    return _case_out(db, c, user, case_doc(db, c), fmt, "ملف تحقيق", "تصدير ملف التحقيق", auto)


@router.get("/case/{cid}/money")
def export_money(cid: int, fmt: str = "xlsx", auto: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _case(db, cid, user)
    _fmt(fmt)
    detail, summary = money_table(db, c)
    obj = detail if fmt == "csv" else Doc(f"تدفقات المال: {c.title}", [("table", summary), ("table", detail)])
    return _case_out(db, c, user, obj, fmt, "تدفقات المال", "تصدير تدفقات المال", auto)


@router.get("/case/{cid}/timeline")
def export_timeline(cid: int, fmt: str = "xlsx", auto: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _case(db, cid, user)
    _fmt(fmt)
    t = timeline_table(db, c)
    t.title = f"الخط الزمني: {c.title}"
    return _case_out(db, c, user, t, fmt, "الخط الزمني", "تصدير الخط الزمني", auto)


@router.get("/story/{sid}")
def export_story(sid: int, request: Request, fmt: str = "xlsx", auto: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.analysis import core
    from marsad.models.analysis import Story

    perms = effective_permissions(user)
    if not {"monitor.view", "data.export"} <= perms and not (fmt in ("print", "text") and "monitor.view" in perms):
        raise HTTPException(403, "لا تملك صلاحية التصدير. اطلبها من المدير.")
    _fmt(fmt)
    st = db.get(Story, sid)
    if st is None:
        raise HTTPException(404, "القصة غير موجودة")
    v = core.story_view(db, st)
    rel = {r["item_id"]: r for r in v["relations"]}
    rows = [{"time": datetime.fromisoformat(x["time"]), "outlet": x["outlet"], "title": x["title"],
             "relation": (rel.get(x["item_id"]) or {}).get("kind", "الأول" if n == 0 else ""),
             "status": ITEM_STATUS.get(x["status"], x["status"]), "url": x["url"]} for n, x in enumerate(v["timeline"])]
    t = Table(f"القصة: {st.title}", [("time", "الوقت"), ("outlet", "الجهة"), ("title", "العنوان"), ("relation", "العلاقة بما قبله"),
                                    ("status", "الحالة"), ("url", "الرابط", "url")], rows)
    return ex.respond(t, fmt, ex.context(db), key="monitor", label="قصة", title=st.title, autoprint=auto)


@router.get("/report/{rid}")
def export_report(rid: int, fmt: str = "docx", auto: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.models.reports import Report
    from marsad.reports import core

    perms = effective_permissions(user)
    if "monitor.view" not in perms:
        raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
    _fmt(fmt, ("docx", "print", "xlsx", "json", "text"))
    r = db.get(Report, rid)
    if r is None:
        raise HTTPException(404, "غير موجود")
    ctx = ex.context(db)
    d = core.report_doc(db, r, user)
    stem = core.report_filename(r, ctx.tz).removesuffix(".html").split(" - ", 1)[1]  # «2026-12-08 الساعة 07-00»
    name_title = (stem.replace(r.local_date, "").strip() if r.kind == "morning" else stem) or "تقرير"
    return ex.respond(d, fmt, ctx, key="reports", label=core.report_title(r), title=name_title, autoprint=auto)


@router.get("/{dataset}")
def export_dataset(dataset: str, request: Request, fmt: str = "xlsx", start: str | None = Query(None, alias="from"),
                   end: str | None = Query(None, alias="to"), q: str = "", status: str | None = None, cols: str | None = None, auto: bool = False,
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    spec = DATASETS.get(dataset)
    if spec is None:
        raise HTTPException(404, "لا يوجد جدول بهذا الاسم")
    if not _allowed(spec, effective_permissions(user)):
        raise HTTPException(403, "لا تملك صلاحية تصدير هذا الجدول. اطلبها من المدير.")
    _fmt(fmt)
    if status and spec.get("statuses") and status not in spec["statuses"]:
        raise HTTPException(422, "حالة غير معروفة")
    ctx = ex.context(db)
    s, e = _period(ctx, start, end) if spec.get("period") else (None, None)
    request.state.user = user
    t = BUILD[dataset](db, request, s, e, q, status or None)
    t.columns = _pick(t.columns, cols)
    if spec.get("period") and (s or e) and "period" not in t.meta:
        t.meta["period"] = (s, e - timedelta(seconds=1) if e else None)
    filt = []
    if status:
        filt.append(spec["statuses"][status])
    if q:
        filt.append(f"«{q}»")
    if filt:
        t.meta["filters"] = "، ".join(filt)
    return ex.respond(t, fmt, ctx, key=spec["key"], label="تصدير", title=spec["title"], autoprint=auto)
