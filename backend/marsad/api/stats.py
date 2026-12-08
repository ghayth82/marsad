"""البند 12: صفحة «الإحصاءات». كل رقم يُفتح على ما حُسب منه عبر /api/stats/rows."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from marsad.analytics import core
from marsad.core import exports
from marsad.core.exports import Doc, Table
from marsad.api.deps import require
from marsad.db import get_db
from marsad.models import User
from marsad.models.claims import Claim
from marsad.rbac.service import has_permission

router = APIRouter(prefix="/api/stats", tags=["stats"])
view = require("stats.view")


def _period(days, start, end):
    try:
        return core.period(days, start, end)
    except ValueError:
        raise HTTPException(422, "التاريخ بصيغة 2026-11-01") from None


@router.get("/options")
def options(_: User = Depends(view)):
    return core.options()


@router.get("")
def dashboards(days: int = 30, start: str | None = None, end: str | None = None, topic: str | None = None,
               platform: str | None = None, user: User = Depends(view), db: Session = Depends(get_db)):
    s, e = _period(days, start, end)
    out = core.all_dashboards(db, s, e, topic or None, platform or None, has_permission(user, "stats.team"))
    out["can_team"] = has_permission(user, "stats.team")
    if "team" in out and not has_permission(user, "engines.manage"):
        out["team"].pop("engine_cost_usd", None)  # كلفة المحركات بالدولار لمن يديرها فقط
        out["team"].pop("cost_per_verdict_usd", None)
    return out


@router.get("/spread/{cid}")
def spread(cid: int, _: User = Depends(view), db: Session = Depends(get_db)):
    c = db.get(Claim, cid)
    if c is None:
        raise HTTPException(404, "غير موجود")
    return core.spread(db, c)


@router.get("/rows")
def rows(kind: str, ids: str = Query(""), _: User = Depends(view), db: Session = Depends(get_db)):
    try:
        id_list = [int(x) for x in ids.split(",") if x.strip()]
        return {"rows": core.rows(db, kind, id_list)}
    except ValueError:
        raise HTTPException(422, "قائمة غير صحيحة") from None


def _impact(days, start, end, db):
    s, e = _period(days, start, end)
    return s, e, core.impact(db, s, e), core.verification(db, s, e)


def impact_table(db: Session, s, e) -> Table:
    imp, ver = core.impact(db, s, e), core.verification(db, s, e)
    ids = lambda m: " ".join(map(str, m["drill"]["ids"]))  # noqa: E731
    rows = [("ادّعاءات ظهرت", ver["claims"]["n"], ids(ver["claims"])),
            ("تحققات معتمدة", imp["verified"]["n"], ids(imp["verified"])),
            ("أحكام غير «صحيح»", imp["not_true"]["n"], ids(imp["not_true"])),
            ("صحّحه ناشره بعد التحقق", imp["publisher_corrected"]["n"], ids(imp["publisher_corrected"])),
            ("نسبة ما صحّحه ناشره ٪", imp["publisher_corrected"]["pct"], ""),
            ("قيس انتشاره قبل الحكم وبعده", imp["spread_measured"]["n"], ids(imp["spread_measured"])),
            ("هبط انتشاره بعد التصحيح", imp["spread_dropped"]["n"], ids(imp["spread_dropped"])),
            ("وسيط زمن التحقق (ساعة)", ver["time_to_verdict_hours"]["median"], "")]
    rows += [(f"حكم «{x['label']}»", x["n"], "") for x in ver["labels"]]
    return Table("تقرير الأثر", [("k", "المؤشر"), ("v", "القيمة"), ("ids", "المعرّفات")],
                 [{"k": k, "v": v, "ids": i} for k, v, i in rows], {"period": (s, e), "subtitle": imp["method"]})


def impact_doc(db: Session, s, e) -> Doc:
    imp, ver = core.impact(db, s, e), core.verification(db, s, e)
    pct = lambda v: "—" if v is None else f"{v}٪"  # noqa: E731
    t = ver["time_to_verdict_hours"]
    return Doc("تقرير الأثر", [
        ("stats", [(imp["verified"]["n"], "تحقق معتمد"),
                   (pct(imp["publisher_corrected"]["pct"]), f"صحّحه ناشره بعد التحقق ({imp['publisher_corrected']['n']})"),
                   (imp["spread_dropped"]["n"], f"شائعة هبط انتشارها بعد التصحيح (من {imp['spread_measured']['n']} قيس انتشارها)"),
                   (ver["claims"]["n"], "ادّعاء ظهر في الفترة"), ("—" if t["median"] is None else t["median"], "ساعة وسيط زمن التحقق"),
                   (imp["not_true"]["n"], "حكم غير «صحيح»")]),
        ("h", "توزيع الأحكام"),
        ("table", Table("توزيع الأحكام", [("label", "الحكم"), ("n", "العدد")], [{"label": x["label"], "n": x["n"]} for x in ver["labels"]])),
        ("h", "الطريقة"), ("p", f"{imp['method']} كل رقم يُتتبع إلى مواده من صفحة «الإحصاءات» في البرنامج."),
        ("table", impact_table(db, s, e))], {"period": (s, e)})


@router.get("/impact.csv")
def impact_csv(days: int = 30, start: str | None = None, end: str | None = None,
               _: User = Depends(require("stats.view", "data.export")), db: Session = Depends(get_db)):
    """رابط قديم باقٍ: الجدول نفسه بخدمة التصدير الموحّدة."""
    s, e = _period(days, start, end)
    return exports.respond(impact_table(db, s, e), "csv", exports.context(db), key="reports", label="تصدير", title="أثر التحقق")


@router.get("/impact/print")
def impact_print(days: int = 30, start: str | None = None, end: str | None = None, auto: bool = False,
                 _: User = Depends(view), db: Session = Depends(get_db)):
    s, e = _period(days, start, end)
    # عرض الطباعة لا يترك ملفًا على الجهاز؛ النسخة المحفوظة للتصدير الصريح فقط
    return exports.respond(impact_doc(db, s, e), "print", exports.context(db), key="reports", label="تقرير", title="الأثر",
                           autoprint=auto, save=False)


@router.get("/impact/export")
def impact_export(fmt: str = "xlsx", days: int = 30, start: str | None = None, end: str | None = None, auto: bool = False,
                  user: User = Depends(view), db: Session = Depends(get_db)):
    """تقرير الأثر بكل الصيغ. الملفات تحتاج «تصدير البيانات»؛ الطباعة والنسخ لمن يرى الإحصاءات."""
    if fmt not in exports.FORMATS:
        raise HTTPException(422, "صيغة غير معروفة")
    if fmt not in ("print", "text") and not has_permission(user, "data.export"):
        raise HTTPException(403, "لا تملك صلاحية التصدير. اطلبها من المدير.")
    s, e = _period(days, start, end)
    obj = impact_table(db, s, e) if fmt == "csv" else impact_doc(db, s, e)
    return exports.respond(obj, fmt, exports.context(db), key="reports", label="تقرير", title="الأثر", autoprint=auto,
                           save=fmt not in ("print", "text") or has_permission(user, "data.export"))
