"""تقرير الأثر للممول (N8) بالمقارنة مع الفترة السابقة، والأهداف (N12)، وتقرير الإدارة الشهري (N21).

أعداد فقط، دون أي بيانات شخصية، ودون ترتيب للأشخاص. كل رقم معه طريقته.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad.core.arabic import count_ar, duration_ar
from marsad.models.claims import Appeal, Claim, Verdict
from marsad.newsroom.common import NewsroomError, aware, claim_lang, tz
from marsad.rbac.service import get_setting, set_setting

TARGETS_KEY = "newsroom.targets"
TARGETS = {
    "urgent_median_hours": {"label": "وسيط زمن التحقق في العاجل (ساعات، أقل أفضل)", "dir": "max", "example": 2},
    "checks_per_month_per_lang": {"label": "تحققات معتمدة شهريًا لكل لغة (أكثر أفضل)", "dir": "min", "example": 4},
    "tips_48h_pct": {"label": "بلاغات رُدّ عليها خلال 48 ساعة ٪", "dir": "min", "example": 90},
    "appeals_on_time_pct": {"label": "اعتراضات رُدّ عليها في المهلة المعلنة ٪", "dir": "min", "example": 100},
}
METHOD_NOTE = ("أعداد وصفية لا سببية: تقول ما حدث في الفترة لا أن التحقق سببه. «تحقق معتمد» أول اعتماد لحكم الشائعة في الفترة "
               "(التصحيح لا يُعدّ تحققًا جديدًا). مشاهدات صفحات «كيف تحققنا» عدّاد إجمالي منذ نشر كل صفحة. لا بيانات شخصية فيها.")
LANGS = {"ar": "العربية", "en": "الإنجليزية"}


def _median(xs):
    return round(statistics.median(xs), 1) if xs else None


def _first_approvals(db: Session, s: datetime, e: datetime, ids: set[int] | None) -> dict[int, datetime]:
    q = (select(Verdict.claim_id, func.min(Verdict.approved_at)).where(Verdict.approved_at.is_not(None), Verdict.status != "rejected")
         .group_by(Verdict.claim_id))
    out = {}
    for cid, at in db.execute(q).all():
        at = aware(at)
        if s <= at < e and (ids is None or cid in ids):
            out[cid] = at
    return out


def metrics(db: Session, s: datetime, e: datetime, ids: set[int] | None = None) -> dict:
    from marsad.analytics import core as an
    from marsad.editorial.core import appeal_days
    from marsad.models.classroom import Certificate, LessonProgress
    from marsad.models.deskx import VerdictPage
    from marsad.models.org import Correction
    from marsad.models.tools import Tip

    fa = _first_approvals(db, s, e, ids)
    claims = {c.id: c for c in db.scalars(select(Claim).where(Claim.id.in_(list(fa) or [-1])))}
    by_lang: dict[str, int] = defaultdict(int)
    not_true, hours, urgent, self_ap = 0, [], [], 0
    monthly: dict[str, int] = defaultdict(int)
    z = tz(db)
    for cid, at in fa.items():
        c = claims.get(cid)
        if c is None:
            continue
        by_lang[claim_lang(c)] += 1
        monthly[at.astimezone(z).strftime("%Y-%m")] += 1
        fin = next((v for v in reversed(c.verdicts) if v.status == "approved"), None)
        if fin and fin.label != "صحيح":
            not_true += 1
        if fin and (fin.meta or {}).get("self_approved"):
            self_ap += 1
        h = max(0.0, (at - aware(c.first_seen_at or c.created_at)).total_seconds() / 3600)
        hours.append(h)
        if c.priority == "urgent":
            urgent.append(h)
    corr = [x for x in db.scalars(select(Correction.claim_id).where(Correction.at >= s, Correction.at < e)) if ids is None or x in ids]
    aps = [a for a in db.scalars(select(Appeal).where(Appeal.received_at >= s, Appeal.received_at < e)) if ids is None or a.claim_id in ids]
    days = appeal_days(db)
    decided = [a for a in aps if a.decided_at]
    on_time = [a for a in decided if aware(a.decided_at) <= aware(a.due_at or (a.received_at + timedelta(days=days)))]
    tips = [t for t in db.scalars(select(Tip).where(Tip.received_at >= s, Tip.received_at < e))
            if ids is None or t.claim_id in ids]
    answered = [t for t in tips if t.replied_at]
    fast = [t for t in answered if aware(t.replied_at) - aware(t.received_at) <= timedelta(hours=48)]
    views = db.scalar(select(func.coalesce(func.sum(VerdictPage.views), 0)).where(VerdictPage.claim_id.in_(list(fa) or [-1]))) or 0
    certs = 0 if ids is not None else db.scalar(select(func.count(Certificate.id)).where(Certificate.issued_at >= s, Certificate.issued_at < e)) or 0
    lessons = 0 if ids is not None else db.scalar(select(func.count(LessonProgress.id)).where(LessonProgress.completed_at >= s,
                                                                                            LessonProgress.completed_at < e)) or 0
    try:
        imp = an.impact(db, s, e)
        pub = [i for i in imp["publisher_corrected"]["drill"]["ids"] if ids is None or i in ids]
    except Exception:  # noqa: BLE001 — رقم واحد لا يُسقط التقرير كله
        pub = []
    pct = lambda a, b: round(100 * a / b, 1) if b else None  # noqa: E731
    rows = [
        ("verified", "تحققات معتمدة", len(fa), str(len(fa)), "/stats?tab=impact"),
        ("not_true", "أحكام غير «صحيح»", not_true, str(not_true), "/stats?tab=impact"),
        ("corrections", "تصحيحات علنية لأحكامنا", len(corr), str(len(corr)), "/tools/corrections"),
        ("publisher_corrected", "صحّحه ناشره بعد التحقق", len(pub), str(len(pub)), "/stats?tab=impact"),
        ("median_hours", "وسيط زمن التحقق", _median(hours), duration_ar(_median(hours)) if hours else "—", "/stats?tab=turnaround"),
        ("urgent_median_hours", "وسيط زمن التحقق في العاجل", _median(urgent), duration_ar(_median(urgent)) if urgent else "—", "/stats?tab=turnaround"),
        ("tips", "بلاغات من الجمهور", len(tips), str(len(tips)), "/tools/tips"),
        ("tips_answered", "بلاغات رُدّ على أصحابها", len(answered), str(len(answered)), "/tools/tips"),
        ("tips_48h_pct", "رُدّ عليها خلال 48 ساعة ٪", pct(len(fast), len(tips)), f"{pct(len(fast), len(tips))}٪" if tips else "—", "/tools/tips"),
        ("appeals", "اعتراضات وطلبات تصحيح", len(aps), str(len(aps)), "/rumors"),
        ("appeals_upheld", "اعتراضات قُبلت فصُحّح الحكم", sum(a.status == "upheld" for a in aps), str(sum(a.status == "upheld" for a in aps)), "/rumors"),
        ("appeals_on_time_pct", "رُدّ عليها في المهلة ٪", pct(len(on_time), len(decided)), f"{pct(len(on_time), len(decided))}٪" if decided else "—", "/rumors"),
        ("page_views", "مشاهدات صفحات «كيف تحققنا»", views, str(views), "/admin/public/pages"),
        ("self_approved", "أحكام اعتُمدت ذاتيًا", self_ap, str(self_ap), "/stats?tab=team"),
    ]
    if ids is None:
        rows += [("lessons", "دروس أتمّها متعلمون", lessons, str(lessons), "/training"),
                 ("certificates", "شهادات صدرت", certs, str(certs), "/training")]
    rows += [(f"lang_{k}", f"تحققات باللغة {LANGS.get(k, k)}", n, str(n), "/stats?tab=impact") for k, n in sorted(by_lang.items())]
    return {"verified": len(fa), "corrections": len(corr), "by_lang": dict(by_lang),
            "monthly": [{"month": k, "n": v} for k, v in sorted(monthly.items())],
            "rows": [{"key": k, "label": lb, "value": v, "display": d, "link": ln} for k, lb, v, d, ln in rows]}


def compare(db: Session, s: datetime, e: datetime, ids: set[int] | None = None) -> dict:
    cur = metrics(db, s, e, ids)
    prev = metrics(db, s - (e - s), s, ids)
    pv = {r["key"]: r for r in prev["rows"]}
    for r in cur["rows"]:
        b = pv.get(r["key"], {}).get("value")
        r["previous"] = b
        r["previous_display"] = pv.get(r["key"], {}).get("display", "—")
        if isinstance(r["value"], (int, float)) and isinstance(b, (int, float)):
            r["delta"] = round(r["value"] - b, 1)
            r["delta_pct"] = round(100 * (r["value"] - b) / b, 1) if b else None
        else:
            r["delta"] = r["delta_pct"] = None
    return {"period": {"start": s.isoformat(), "end": e.isoformat()},
            "previous": {"start": (s - (e - s)).isoformat(), "end": s.isoformat()},
            "rows": cur["rows"], "monthly": cur["monthly"], "by_lang": cur["by_lang"],
            "targets": progress(db, s, e, cur), "method": METHOD_NOTE}


# ---------- الأهداف ----------

def targets(db: Session) -> dict:
    t = get_setting(db, TARGETS_KEY, {}) or {}
    return {k: t.get(k) for k in TARGETS}


def set_targets(db: Session, actor, body: dict) -> dict:
    out = {}
    for k in TARGETS:
        v = body.get(k)
        if v in (None, ""):
            out[k] = None
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise NewsroomError(f"«{TARGETS[k]['label']}» رقم.") from None
        if v < 0 or (k.endswith("_pct") and v > 100):
            raise NewsroomError(f"«{TARGETS[k]['label']}» خارج المدى.")
        out[k] = v
    set_setting(db, TARGETS_KEY, out, actor)
    db.flush()
    return out


def _value(cur: dict, key: str, months: float):
    vals = {r["key"]: r["value"] for r in cur["rows"]}
    if key == "checks_per_month_per_lang":
        langs = cur["by_lang"] or {"ar": 0}
        return min(n / max(months, 1e-9) for n in langs.values()), {k: round(n / max(months, 1e-9), 1) for k, n in langs.items()}
    return vals.get(key), None


def progress(db: Session, s: datetime, e: datetime, cur: dict | None = None) -> list[dict]:
    t = targets(db)
    cur = cur or metrics(db, s, e)
    months = max((e - s).days / 30.4, 1 / 30.4)
    out = []
    for k, spec in TARGETS.items():
        goal = t.get(k)
        if goal is None:
            continue
        v, detail = _value(cur, k, months)
        ok = None if v is None else (v <= goal if spec["dir"] == "max" else v >= goal)
        ratio = None if v is None else (min(1.0, goal / v) if spec["dir"] == "max" and v else min(1.0, v / goal) if goal else 1.0)
        out.append({"key": k, "label": spec["label"], "target": goal, "value": None if v is None else round(v, 1), "ok": ok,
                    "ratio": None if ratio is None else round(ratio, 3), "detail": detail})
    return out


def missed_twice(db: Session, now: datetime | None = None) -> list[str]:
    """الأهداف التي لم تتحقق في الشهرين الكاملين الأخيرين معًا (لتنبيه «جاهزية غرفة الأخبار»)."""
    if not any(v is not None for v in targets(db).values()):
        return []
    z = tz(db)
    now = (now or datetime.now(z)).astimezone(z)
    m1 = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    m0 = (m1 - timedelta(days=1)).replace(day=1)
    mm = (m0 - timedelta(days=1)).replace(day=1)
    a, b = progress(db, mm, m0), progress(db, m0, m1)
    bad_a = {x["key"] for x in a if x["ok"] is False}
    return [x["label"] for x in b if x["ok"] is False and x["key"] in bad_a]


# ---------- المستندات ----------

def _sign(d):
    return "" if d is None else (f"+{d}" if d > 0 else str(d))


def funder_doc(db: Session, s: datetime, e: datetime, ids: set[int] | None = None, title: str = "ملخص للممول"):
    from marsad.core.exports import Doc, Table

    c = compare(db, s, e, ids)
    rows = [{"k": r["label"], "now": r["display"], "before": r["previous_display"],
             "d": "" if r["delta"] is None else _sign(r["delta"]) + (f" ({_sign(r['delta_pct'])}٪)" if r["delta_pct"] is not None else "")}
            for r in c["rows"]]
    blocks: list[tuple] = [
        ("stats", [(r["display"], r["label"]) for r in c["rows"][:6]]),
        ("h", "مقارنة بالفترة السابقة"),
        ("table", Table("مقارنة بالفترة السابقة", [("k", "المؤشر"), ("now", "هذه الفترة"), ("before", "الفترة السابقة"), ("d", "الفرق")], rows)),
    ]
    if c["targets"]:
        blocks += [("h", "الأهداف"), ("kv", [(t["label"], f"{t['value'] if t['value'] is not None else '—'} من {t['target']} "
                                                       + ("✓" if t["ok"] else "✗" if t["ok"] is False else "")) for t in c["targets"]])]
    blocks += [("h", "الطريقة"), ("p", METHOD_NOTE)]
    return Doc(title, blocks, {"name": title, "period": (s, e)})


def management_doc(db: Session, s: datetime, e: datetime):
    """تقرير الإدارة الشهري: الأثر والأهداف وحجم عمل الفريق (دون ترتيب للأشخاص)."""
    from marsad.analytics import core as an
    from marsad.core.exports import Table

    d = funder_doc(db, s, e, title="تقرير الإدارة")
    try:
        t = an.team(db, s, e)
        load = [{"name": p["name"], "created": p["created"]["n"], "proposed": p["proposed"]["n"], "approved": p["approved"]["n"]}
                for p in t["people"]]
    except Exception:  # noqa: BLE001
        load = []
    d.blocks += [("h", "حجم عمل الفريق"), ("p", "يصف حجم العمل لا يرتّب الأشخاص."),
                 ("table", Table("حجم عمل الفريق", [("name", "الموظف"), ("created", "شائعات سجّلها"), ("proposed", "أحكام اقترحها"),
                                                    ("approved", "أحكام اعتمدها")], load))]
    from marsad.newsroom import offboard

    orph = offboard.orphaned(db)
    if orph:
        d.blocks += [("notice", f"{count_ar(len(orph), 'claim')} مُسندة لحساب موقوف: انقلها من «الإدارة ← المستخدمون».")]
    return d


MONTHLY_KEY = "newsroom.monthly_report"  # {"enabled": bool, "last": "YYYY-MM"}


def monthly_due(db: Session, now: datetime | None = None) -> tuple[datetime, datetime] | None:
    cfg = get_setting(db, MONTHLY_KEY, {}) or {}
    if not cfg.get("enabled", True):
        return None
    z = tz(db)
    now = (now or datetime.now(z)).astimezone(z)
    m1 = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    m0 = (m1 - timedelta(days=1)).replace(day=1)
    if cfg.get("last") == m0.strftime("%Y-%m"):
        return None
    from marsad.models.claims import Claim as _C

    if not db.scalars(select(_C.id).limit(1)).first():
        return None  # لا شيء يُقاس في تثبيت فارغ
    return m0, m1


def run_monthly(db: Session, now: datetime | None = None) -> str | None:
    """يُستدعى من مهمة التنبيهات: في أول الشهر يحفظ «تقرير الإدارة» للشهر السابق في «التقارير» ويُبلغ المديرين."""
    span_ = monthly_due(db, now)
    if span_ is None:
        return None
    s, e = span_
    from marsad.core import exports as ex
    from marsad.core import naming
    from marsad.models.engines import Notification

    doc = management_doc(db, s, e)
    ctx = ex.context(db)
    try:
        raw = ex.to_docx(doc, ctx)
        path = naming.save_copy("reports", name=ex.file_name("تقرير الإدارة", doc.title, "docx", ctx, raw), raw=raw)
    except Exception:  # noqa: BLE001 — تعذّر الملف لا يوقف التنبيه؛ التقرير يُنزَّل من الصفحة أيضًا
        path = None
    from marsad.models import User
    from marsad.rbac.service import effective_permissions

    for u in db.scalars(select(User).where(User.is_active.is_(True))):
        if "users.manage" in effective_permissions(u):  # للمديرين وحدهم
            db.add(Notification(user_id=u.id, kind="report.management",
                                text=f"📊 تقرير الإدارة لشهر {s.strftime('%m/%Y')} جاهز (نسخة في مجلد «التقارير»).\n/admin/public/impact"))
    set_setting(db, MONTHLY_KEY, {**(get_setting(db, MONTHLY_KEY, {}) or {}), "last": s.strftime("%Y-%m"), "file": path or ""})
    return path
