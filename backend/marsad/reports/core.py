"""الموجز الصباحي والتقرير الأسبوعي ولوحة الرئيسية — كلها من بيانات حقيقية، وكل رقم برابطه."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad.core.arabic import count_ar, tz_ar
from marsad.db import utcnow
from marsad.models import User
from marsad.models.analysis import Story
from marsad.models.claims import Claim, ClaimItem, Verdict
from marsad.models.engines import EngineRun, Notification
from marsad.models.monitoring import Item, Outlet, Source
from marsad.models.reports import Report
from marsad.rbac.service import get_setting

SCHEDULE_KEY = "reports.schedule"
DEFAULT_SCHEDULE = {"tz": "Asia/Amman", "morning": "07:00", "weekly_day": 0, "weekly": "08:00", "enabled": True}


def schedule(db: Session) -> dict:
    return {**DEFAULT_SCHEDULE, **(get_setting(db, SCHEDULE_KEY, {}) or {})}


def _rising(db: Session, since: datetime, limit: int = 8) -> list[dict]:
    rows = db.execute(select(Item.story_id, func.count(Item.id), func.count(func.distinct(Item.outlet_id)))
                      .where(Item.captured_at >= since, Item.story_id.is_not(None)).group_by(Item.story_id)
                      # «صاعدة» = نشرت عنها عدة مصادر (كما يقول نص البطاقة الفارغة)، لا خبر من مصدر واحد
                      .having(func.count(func.distinct(Item.outlet_id)) >= 2)
                      .order_by(func.count(func.distinct(Item.outlet_id)).desc(), func.count(Item.id).desc()).limit(limit)).all()
    out = []
    for sid, n, outlets in rows:
        s = db.get(Story, sid)
        if s:
            out.append({"id": sid, "title": s.title, "new_items": n, "outlets": outlets, "link": f"/stories/{sid}"})
    return out


def _latest_verdicts(db: Session, since: datetime, until: datetime | None = None) -> list[tuple[Claim, Verdict, bool]]:
    """آخر حكم معتمد لكل شائعة اعتُمد في الفترة. التصحيح يحل محل الحكم السابق، فلا يظهر الشائعة مرتين بحكمين متعاكسين.
    الثالث: هل صُحّح حكم سبق اعتماده."""
    stmt = select(Verdict.claim_id).where(Verdict.approved_at >= since, Verdict.status == "approved")
    if until is not None:
        stmt = stmt.where(Verdict.approved_at < until)
    out = []
    for cid in dict.fromkeys(db.scalars(stmt.order_by(Verdict.approved_at.desc()))):
        c = db.get(Claim, cid)
        approved = [v for v in c.verdicts if v.status == "approved"] if c else []
        if not approved:
            continue
        last = approved[-1]
        if last.approved_at and last.approved_at >= since and (until is None or last.approved_at < until):
            out.append((c, last, len(approved) > 1))
    return out


def _claims(db: Session, since: datetime, until: datetime | None = None) -> dict:
    cw = [Claim.created_at >= since] + ([Claim.created_at < until] if until is not None else [])
    rw = [ClaimItem.added_at >= since, ClaimItem.kind == "return"] + ([ClaimItem.added_at < until] if until is not None else [])
    new = list(db.scalars(select(Claim).where(*cw).order_by(Claim.created_at.desc()).limit(15)))
    returns = db.execute(select(ClaimItem.claim_id, func.count()).where(*rw).group_by(ClaimItem.claim_id)).all()
    return {"new": [{"id": c.id, "text": c.text[:200], "link": f"/claims/{c.id}"} for c in new],
            "new_count": db.scalar(select(func.count()).select_from(Claim).where(*cw)),
            "returns": [{"id": cid, "text": db.get(Claim, cid).text[:200], "times": k, "link": f"/claims/{cid}"} for cid, k in returns],
            "verdicts": [{"claim_id": c.id, "label": v.label, "grade": v.evidence_grade, "text": c.text[:160], "corrected": corrected,
                          "link": f"/claims/{c.id}"} for c, v, corrected in _latest_verdicts(db, since, until)]}


def _counts(db: Session, since: datetime, until: datetime) -> dict:
    """أرقام المقارنة بين فترتين: شائعات جديدة، أحكام معتمدة، شائعات عادت."""
    return {"new_claims": db.scalar(select(func.count()).select_from(Claim).where(Claim.created_at >= since, Claim.created_at < until)) or 0,
            "verdicts": len(_latest_verdicts(db, since, until)),
            "returns": db.scalar(select(func.count()).select_from(ClaimItem).where(
                ClaimItem.added_at >= since, ClaimItem.added_at < until, ClaimItem.kind == "return")) or 0}


def pending_verdicts(db: Session, limit: int = 20) -> list[dict]:
    """«يحتاج قرارك»: أحكام مقترحة تنتظر الاعتماد، الأقدم أولًا."""
    rows = db.scalars(select(Verdict).where(Verdict.status == "proposed").order_by(Verdict.created_at).limit(limit))
    out = []
    for v in rows:
        c = db.get(Claim, v.claim_id)
        if c is not None:
            out.append({"claim_id": c.id, "text": c.text[:160], "label": v.label, "grade": v.evidence_grade,
                        "since": v.created_at.isoformat(), "link": f"/claims/{c.id}"})
    return out


def _sources(db: Session) -> dict:
    """حالة المصادر المفعّلة، وكل الأرقام من المجموع نفسه: تعمل + متوقفة + بانتظار أول فحص + موقوفة = المجموع."""
    rows = Counter(s for (s,) in db.execute(select(Source.status).where(Source.active.is_(True))).all())
    ok, error, paused = rows.get("ok", 0), rows.get("error", 0), rows.get("paused", 0)
    total = sum(rows.values())
    broken = [{"id": s.id, "title": s.title or s.url, "error": s.last_error[:160]}
              for s in db.scalars(select(Source).where(Source.active.is_(True), Source.status == "error").limit(10))]
    # الموقوفة يدويًا (active=False) تُعدّ وحدها، فلا تقول البطاقة «لا مصادر بعد» وصفحة المصادر فيها أربعة (r2 P2-16)
    stopped = db.scalar(select(func.count(Source.id)).where(Source.active.is_(False))) or 0
    return {"ok": ok, "error": error, "new": total - ok - error - paused, "paused": paused, "total": total, "broken": broken,
            "stopped": stopped}


def build(db: Session, kind: str, now: datetime | None = None, since: datetime | None = None) -> dict:
    now = now or utcnow()
    since = since or now - (timedelta(days=7) if kind == "weekly" else timedelta(hours=24))
    span = now - since
    w = (Item.captured_at >= since, Item.captured_at < now)
    items = db.scalar(select(func.count()).select_from(Item).where(*w)) or 0
    by_outlet = db.execute(select(Outlet.name, func.count(Item.id)).join(Item, Item.outlet_id == Outlet.id)
                           .where(*w).group_by(Outlet.name).order_by(func.count(Item.id).desc()).limit(8)).all()
    edits = db.scalar(select(func.count()).select_from(Item).where(*w, Item.status.in_(("edited", "deleted")))) or 0
    content = {"kind": kind, "period": {"start": since.isoformat(), "end": now.isoformat()}, "items": items, "edited_or_deleted": edits,
               "top_outlets": [{"name": n, "items": k} for n, k in by_outlet], "rising_stories": _rising(db, since),
               "claims": _claims(db, since, now), "sources": _sources(db),
               "compare": {"now": _counts(db, since, now), "before": _counts(db, since - span, since)},
               "pending": pending_verdicts(db),
               "alerts": [{"kind": n.kind, "text": n.text[:240], "at": n.created_at.isoformat()}
                          for n in db.scalars(select(Notification).where(Notification.created_at >= since, Notification.created_at < now,
                                                                         Notification.kind.in_(("rumor.return", "rumor.spike", "campaign")))
                                              .order_by(Notification.id.desc()).limit(15))]}
    if kind in ("weekly", "custom"):
        cost = db.scalar(select(func.coalesce(func.sum(EngineRun.cost_usd), 0.0)).where(
            EngineRun.created_at >= since, EngineRun.created_at < now)) if hasattr(EngineRun, "cost_usd") else None
        content["engine_cost_usd"] = round(float(cost or 0), 2) if cost is not None else None
    return content


def summary_text(c: dict) -> str:
    title = TITLES.get(c.get("kind"), "التقرير")
    lines = [f"{title} — مرصد التحقق",
             f"الأخبار الجديدة: {c['items']:,} · الشائعات الجديدة: {c['claims']['new_count']:,} · الأحكام المعتمدة: {len(c['claims']['verdicts']):,}."]
    if c["claims"]["returns"]:
        lines.append(f"شائعات مكشوفة عادت: {len(c['claims']['returns']):,}.")
    for s in c["rising_stories"][:3]:
        lines.append(f"• {s['title'][:90]} ({count_ar(s['outlets'], 'source')})")
    if c["sources"]["error"]:
        lines.append(f"⚠️ مصادر متوقفة: {c['sources']['error']:,}.")
    return "\n".join(lines)


def generate(db: Session, kind: str, user: User | None = None, now: datetime | None = None, since: datetime | None = None) -> Report:
    now = now or utcnow()
    tz = ZoneInfo(schedule(db)["tz"])
    c = build(db, kind, now, since)
    r = Report(kind=kind, period_start=datetime.fromisoformat(c["period"]["start"]), period_end=now, content=c,
               local_date=now.astimezone(tz).date().isoformat(), auto=user is None, created_by=user.id if user else None)
    db.add(r)
    db.flush()
    if kind != "custom":
        db.add(Notification(kind=f"report.{kind}", text=summary_text(c) + f"\n/reports/{r.id}"))
    save_file(r, db)
    return r


TITLES = {"morning": "الموجز الصباحي", "weekly": "التقرير الأسبوعي", "custom": "تقرير لفترة مختارة"}


def report_title(r: Report) -> str:
    return TITLES.get(r.kind, "التقرير")


def _tz(db: Session | None) -> ZoneInfo:
    return ZoneInfo(schedule(db)["tz"]) if db is not None else ZoneInfo(DEFAULT_SCHEDULE["tz"])


def report_when(r: Report, tz: ZoneInfo) -> str:
    """اسم التقرير بتاريخه ووقته المحليين: «8/12/2026 الساعة 07:00»، وللفترات «من 1/12/2026 إلى 8/12/2026»."""
    from marsad.core.exports import fmt_date, local

    end = local(r.created_at or r.period_end, tz)
    if r.kind == "morning":
        return f"{end.day}/{end.month}/{end.year} الساعة {end:%H:%M}"
    return f"من {fmt_date(r.period_start, tz)} إلى {fmt_date(r.period_end, tz)}"


def report_filename(r: Report, tz: ZoneInfo | None = None) -> str:
    """«الموجز الصباحي - 2026-11-27 الساعة 07-00.html» أو «التقرير الأسبوعي - 2026-11-21 إلى 2026-11-27.html»."""
    tz = tz or ZoneInfo(DEFAULT_SCHEDULE["tz"])
    if r.kind in ("weekly", "custom"):
        start = r.period_start.astimezone(tz).date().isoformat()
        end = r.local_date if r.kind == "weekly" else r.period_end.astimezone(tz).date().isoformat()
        return f"{report_title(r)} - {start} إلى {end}.html"
    at = (r.created_at or r.period_end).astimezone(tz)
    return f"{report_title(r)} - {r.local_date} الساعة {at:%H-%M}.html"


PREV = {"weekly": "الأسبوع السابق", "morning": "اليوم السابق"}


def _arrow(now: int, before: int, kind: str = "") -> str:
    """«زيادة 1 عن الأسبوع السابق (كان 0)»."""
    prev = PREV.get(kind, "الفترة السابقة")
    if now == before:
        return f"كما في {prev}"
    return f"{'زيادة' if now > before else 'نقص'} {abs(now - before):,} عن {prev} (كان {before:,})"


def report_doc(db: Session | None, r: Report, user: User | None = None):
    """التقرير مستندًا واحدًا يُخرَج Word أو PDF أو Excel. كلفة المحركات تظهر لمن يدير المحركات فقط، وبكلمات واضحة."""
    from marsad.core.exports import Doc, Table, fmt_dt
    from marsad.rbac.service import effective_permissions

    perms = effective_permissions(user) if user is not None else set()
    tz = _tz(db)
    c = r.content
    cl = c["claims"]
    src = c["sources"]
    blocks: list[tuple] = []
    cmp_ = c.get("compare")
    if cmp_:
        n, b = cmp_["now"], cmp_["before"]
        blocks += [("h", "ملخص للمدير: هذه الفترة مقارنة بالسابقة"),
                   ("kv", [("شائعات جديدة", f"{n['new_claims']} — {_arrow(n['new_claims'], b['new_claims'], r.kind)}"),
                           ("أحكام معتمدة", f"{n['verdicts']} — {_arrow(n['verdicts'], b['verdicts'], r.kind)}"),
                           ("شائعات عادت", f"{n['returns']} — {_arrow(n['returns'], b['returns'], r.kind)}")])]
    pend = live_pending(db, user) if db is not None and user is not None else c.get("pending")
    if pend:
        blocks += [("h", f"يحتاج قرارك ({len(pend)})"),
                   ("list", [f"«{p['text']}» — حكم مقترح: {p['label']} ({p['grade']})" for p in pend])]
    blocks.append(("stats", [(c["items"], "أخبار جديدة"), (cl["new_count"], "شائعات جديدة"), (len(cl["verdicts"]), "أحكام معتمدة"),
                             (c["edited_or_deleted"], "أخبار عُدّلت أو حُذفت")]))
    blocks += [("h", "القصص الصاعدة"), ("list", [f"{s['title']} — {count_ar(s['outlets'], 'source')}" for s in c["rising_stories"]])]
    blocks += [("h", "شائعات عادت"), ("list", [f"{x['text']} (عادت {count_ar(x['times'], 'time')})" for x in cl["returns"]])]
    blocks += [("h", "أحكام معتمدة"),
               ("list", [f"{v['label']} ({v['grade']}){' — حكم مصحَّح' if v.get('corrected') else ''}: {v['text']}" for v in cl["verdicts"]])]
    blocks += [("h", "شائعات جديدة"), ("list", [x["text"] for x in cl["new"]])]
    if c["top_outlets"]:
        blocks += [("h", "أكثر الجهات نشرًا"), ("table", Table("أكثر الجهات نشرًا", [("name", "الجهة"), ("items", "عدد الأخبار")], c["top_outlets"]))]
    blocks += [("h", "المصادر"), ("p", sources_line(src))]
    if src.get("broken"):
        blocks.append(("list", [f"{s['title']}: {s['error']}" for s in src["broken"]]))
    if c.get("alerts"):
        blocks += [("h", "تنبيهات عاجلة"), ("list", [a["text"] for a in c["alerts"]])]
    if c.get("engine_cost_usd") is not None and "engines.manage" in perms:
        blocks += [("h", "كلفة محركات الذكاء الاصطناعي"),
                   ("p", f"أُنفق على محركات الذكاء الاصطناعي في هذه الفترة {c['engine_cost_usd']:.2f} دولار أمريكي.")]
    start, end = datetime.fromisoformat(c["period"]["start"]), datetime.fromisoformat(c["period"]["end"])
    return Doc(f"{report_title(r)} · {report_when(r, tz)}", blocks,
               {"subtitle": f"الفترة من {fmt_dt(start, tz)} إلى {fmt_dt(end, tz)} بتوقيت {tz_ar(tz.key)}"})


def sources_line(src: dict) -> str:
    total = src.get("total", 0)
    paused = src.get("paused", 0)
    new = src.get("new", total - src.get("ok", 0) - src.get("error", 0) - paused)
    parts = [f"تعمل: {src.get('ok', 0):,}", f"متوقفة: {src.get('error', 0):,}", f"بانتظار أول فحص: {new:,}"]
    if paused:
        parts.append(f"موقوفة يدويًا: {paused:,}")
    if not total:
        return "لا مصادر مفعّلة بعد."
    return f"المصادر المفعّلة {count_ar(total, 'source')}. " + " · ".join(parts)


def live_pending(db: Session, user: User) -> list[dict] | None:
    """«يحتاج قرارك» تُحسب لحظة العرض لمن يعتمد الأحكام؛ وغيره لا يراها."""
    from marsad.rbac.service import effective_permissions

    if "verdicts.approve" not in effective_permissions(user):
        return None
    return pending_verdicts(db)


def report_html(r: Report, db: Session | None = None, user: User | None = None, autoprint: bool = False) -> str:
    """صفحة التقرير كاملة للطباعة وللحفظ ملفًا في «التقارير»، بخدمة التصدير الموحّدة."""
    from marsad.core import exports

    ctx = exports.context(db) if db is not None else exports.Ctx(tz=_tz(None))
    return exports.to_print(report_doc(db, r, user), ctx, autoprint).decode("utf-8")


def save_file(r: Report, db: Session | None = None) -> str | None:
    """يحفظ التقرير ملفًا في مجلد «التقارير». تعذّر الكتابة لا يوقف توليد التقرير."""
    from marsad.core import naming

    try:
        return naming.save_copy("reports", name=report_filename(r, _tz(db)), raw=report_html(r, db).encode("utf-8"))
    except Exception:  # noqa: BLE001
        return None


def due(db: Session, now: datetime | None = None) -> list[str]:
    """التقارير التي حان موعدها اليوم ولم تُنشأ بعد (الإنشاء التلقائي مرة واحدة في اليوم أو الأسبوع)."""
    now = now or utcnow()
    sc = schedule(db)
    if not sc.get("enabled", True):
        return []
    tz = ZoneInfo(sc["tz"])
    local = now.astimezone(tz)
    out = []

    def at(hhmm: str) -> datetime:
        h, m = (int(x) for x in hhmm.split(":"))
        return datetime.combine(local.date(), time(h, m), tz)

    if local >= at(sc["morning"]) and not db.scalars(select(Report.id).where(Report.kind == "morning", Report.auto.is_(True),
                                                                             Report.local_date == local.date().isoformat())).first():
        out.append("morning")
    if local.weekday() == int(sc["weekly_day"]) and local >= at(sc["weekly"]) and not db.scalars(
            select(Report.id).where(Report.kind == "weekly", Report.auto.is_(True), Report.local_date == local.date().isoformat())).first():
        out.append("weekly")
    return out


def dashboard(db: Session, user: User) -> dict:
    """بيانات بطاقات الرئيسية. كل بطاقة تعرض حالة فارغة صادقة إن لم تكن هناك بيانات."""
    from marsad.models.cases import Case, CaseMember, Draft
    from marsad.models.reports import Exercise, Submission
    from marsad.rbac.service import effective_permissions

    now = utcnow()
    perms = effective_permissions(user)
    out: dict = {}
    if "monitor.view" in perms:
        out["rising_stories"] = _rising(db, now - timedelta(hours=6), 6)
        cl = _claims(db, now - timedelta(hours=24))
        out["new_rumors"] = {"items": cl["new"][:6], "count": cl["new_count"], "returns": cl["returns"][:3]}
        out["sources_status"] = _sources(db)
        last = db.scalars(select(Report).where(Report.kind == "morning").order_by(Report.id.desc())).first()
        out["daily_brief"] = {"id": last.id, "created_at": last.created_at.isoformat(), "text": summary_text(last.content)} if last else None
    from marsad import notifications

    # ما يراه هذا المستخدم فقط: الموجّه إليه، والعام الذي تخصه صلاحياته (تعطّل مصدر لمن يدير المصادر…)
    out["alerts"] = [{**a, "text": a["text"][:240], "at": a["created_at"]}
                     for a in notifications.listing(db, user, limit=8)["items"]]
    out["my_cases"] = [{"id": c.id, "title": c.title, "link": f"/cases/{c.id}"} for c in db.scalars(
        select(Case).join(CaseMember, CaseMember.case_id == Case.id).where(CaseMember.user_id == user.id).order_by(Case.updated_at.desc()).limit(5))]
    pend = []
    if "verdicts.approve" in perms:
        pend += [{"kind": "حكم", "text": db.get(Claim, v.claim_id).text[:120], "link": f"/claims/{v.claim_id}"}
                 for v in db.scalars(select(Verdict).where(Verdict.status == "proposed", Verdict.author_id != user.id).limit(5))]
    if "stories.approve" in perms:
        member_cases = select(CaseMember.case_id).where(CaseMember.user_id == user.id)
        pend += [{"kind": "مسودة", "text": d.title[:120], "link": f"/story-builder/{d.id}"}
                 for d in db.scalars(select(Draft).where(Draft.status != "approved", Draft.author_id != user.id, Draft.case_id.in_(member_cases)).limit(5))]
    out["pending_approvals"] = pend
    if {"claims.create", "verdicts.propose", "verdicts.approve"} & perms:
        from marsad.org import workflow

        m = workflow.mine(db, user)
        out["my_tasks"] = {"tasks": m["tasks"][:8], "review": m["review"][:5]}
    if "engines.manage" in perms or "engines.use" in perms:
        month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        cost = db.scalar(select(func.coalesce(func.sum(EngineRun.cost_usd), 0.0)).where(EngineRun.created_at >= month)) if hasattr(EngineRun, "cost_usd") else 0
        out["engine_costs"] = {"month_usd": round(float(cost or 0), 2)}
    if perms & {"training.participate", "training.manage"}:
        done = {s.exercise_id for s in db.scalars(select(Submission).where(Submission.user_id == user.id))}
        ex = list(db.scalars(select(Exercise).where(Exercise.published.is_(True), Exercise.scope == "open")))
        out["training"] = {"total": len(ex), "done": len(done & {e.id for e in ex}),
                           "next": next(({"id": e.id, "title": e.title, "link": f"/training/{e.id}"} for e in ex if e.id not in done), None)}
    return out
