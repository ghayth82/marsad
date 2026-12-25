"""البند 12: صفحة «الإحصاءات». كل رقم يُفتح على ما حُسب منه عبر /api/stats/rows."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from marsad.analytics.topics import canonical as canonical_topic
from marsad.analytics import core
from marsad.core import exports
from marsad.core.arabic import duration_ar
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


INLINE = 50  # قوائم التفصيل الأطول لا تُرسل مع الأرقام؛ تُطلب عند النقر (/api/stats/rows?panel=&ref=)


def _panels(db: Session, user: User, names, days, start, end, topic, platform, fresh: bool = False) -> dict:
    _period(days, start, end)  # فحص صيغة التاريخ أولًا
    if "team" in names and not has_permission(user, "stats.team"):
        raise HTTPException(403, "لوحة الفريق لمن يملك صلاحيتها")
    try:
        out = core.cached_panels(db, names, days, start, end, canonical_topic(topic) or None, platform or None, fresh)
    except ValueError:
        raise HTTPException(422, "التاريخ بصيغة 2026-11-01") from None
    if "team" in out["panels"] and not has_permission(user, "engines.manage"):
        t = dict(out["panels"]["team"])
        t.pop("engine_cost_usd", None)  # كلفة المحركات بالدولار لمن يديرها فقط
        t.pop("cost_per_verdict_usd", None)
        out["panels"]["team"] = t
    return out


def _light(obj, reg: list | None = None):
    """نسخة خفيفة: كل تفصيل أطول من INLINE يصير رقمًا مرجعيًا بترتيب ثابت يعيد /rows حسابه."""
    reg = [] if reg is None else reg
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k == "drill" and isinstance(v, dict) and "ids" in v:
                ids = v["ids"]
                if len(ids) > INLINE:
                    reg.append(ids)
                    out[k] = {"kind": v["kind"], "n": len(ids), "ref": len(reg) - 1}
                else:
                    out[k] = {**v, "n": len(ids)}
            else:
                out[k] = _light(v, reg)
        return out
    if isinstance(obj, list):
        return [_light(x, reg) for x in obj]
    return obj


_LIGHT: dict[int, tuple] = {}  # id(النتيجة المحفوظة) ← (النتيجة، الخفيفة، المراجع)


def _light_cached(data: dict) -> tuple[dict, list]:
    """الخفيفة وسجل مراجعها مرة واحدة لكل نتيجة محفوظة في الذاكرة القصيرة."""
    hit = _LIGHT.get(id(data))
    if hit is not None and hit[0] is data:
        return hit[1], hit[2]
    reg: list = []
    light = _light(data, reg)
    _LIGHT[id(data)] = (data, light, reg)  # النتيجة محفوظة معها فلا يُعاد استخدام معرّفها
    while len(_LIGHT) > 64:
        _LIGHT.pop(next(iter(_LIGHT)))
    return light, reg


def _refs(obj) -> list:
    return _light_cached(obj)[1]


@router.get("")
def dashboards(days: int = 30, start: str | None = None, end: str | None = None, topic: str | None = None,
               platform: str | None = None, user: User = Depends(require("stats.view", "data.export")),
               db: Session = Depends(get_db)):
    """كل اللوحات مع قوائم التفصيل كاملة (للتوافق وللتصدير). الواجهة تطلب كل لوحة وحدها من /panel/{name}.
    حساب كل اللوحات معًا ثقيل (عشرات الثواني وميغابايتات عند حجم سنة): لمن يملك «تصدير البيانات» وحده."""
    can_team = has_permission(user, "stats.team")
    names = [n for n in core.PANELS if n != "team" or can_team]
    p = _panels(db, user, names, days, start, end, topic, platform)
    return {"period": {"start": p["start"].isoformat(), "end": p["end"].isoformat()}, **p["panels"], "can_team": can_team}


@router.get("/panel/{name}")
def panel(name: str, days: int = 30, start: str | None = None, end: str | None = None, topic: str | None = None,
          platform: str | None = None, fresh: bool = False, limit: int = 100, user: User = Depends(view),
          db: Session = Depends(get_db)):
    """لوحة واحدة تُحسب عند فتح تبويبها، وتبقى في الذاكرة 5 دقائق ما لم تتغير البيانات («تحديث» يعيد حسابها)."""
    if name not in core.PANELS:
        raise HTTPException(404, "لوحة غير معروفة")
    p = _panels(db, user, [name], days, start, end, topic, platform, fresh)
    from datetime import datetime, timezone

    light = dict(_light_cached(p["panels"][name])[0])
    if name == "sources":  # آلاف الجهات: الأكثر أخبارًا أولًا، والباقي بـ «عرض المزيد»
        light["total"] = len(light["outlets"])
        light["outlets"] = light["outlets"][:max(1, min(limit, 10000))]
    return {"period": {"start": p["start"].isoformat(), "end": p["end"].isoformat()}, "can_team": has_permission(user, "stats.team"),
            "computed_at": datetime.fromtimestamp(p["computed_at"], timezone.utc).isoformat(), "cached": p["cached"],
            name: light}


@router.get("/spread/{cid}")
def spread(cid: int, _: User = Depends(view), db: Session = Depends(get_db)):
    c = db.get(Claim, cid)
    if c is None:
        raise HTTPException(404, "غير موجود")
    return core.spread(db, c)


@router.get("/rows")
def rows(kind: str, ids: str = Query(""), panel: str | None = None, ref: int | None = None, n: int | None = None,
         days: int = 30, start: str | None = None, end: str | None = None, topic: str | None = None, platform: str | None = None,
         user: User = Depends(view), db: Session = Depends(get_db)):
    """ما حُسب منه رقم: بالمعرّفات مباشرة، أو بمرجع من /panel (اللوحة والفلاتر نفسها) فلا تُرسل القوائم الطويلة مسبقًا."""
    if panel is not None and ref is not None:
        if panel not in core.PANELS:
            raise HTTPException(404, "لوحة غير معروفة")
        p = _panels(db, user, [panel], days, start, end, topic, platform)
        reg = _refs(p["panels"][panel])
        if not 0 <= ref < len(reg) or (n is not None and len(reg[ref]) != n):
            raise HTTPException(409, "تغيّرت الأرقام منذ فتح الصفحة. حدّث الصفحة ثم افتح الرقم من جديد.")
        try:
            return {"rows": core.rows(db, kind, reg[ref]), "n": len(reg[ref])}
        except ValueError:
            raise HTTPException(422, "قائمة غير صحيحة") from None
    try:
        id_list = [int(x) for x in ids.split(",") if x.strip()]
        return {"rows": core.rows(db, kind, id_list)}
    except ValueError:
        raise HTTPException(422, "قائمة غير صحيحة") from None


def impact_table(db: Session, s, e, imp: dict | None = None, ver: dict | None = None) -> Table:
    imp, ver = imp or core.impact(db, s, e), ver or core.verification(db, s, e)
    ids = lambda m: " ".join(map(str, m["drill"]["ids"]))  # noqa: E731
    rows = [("شائعات ظهرت", ver["claims"]["n"], ids(ver["claims"])),
            ("تحققات معتمدة", imp["verified"]["n"], ids(imp["verified"])),
            ("أحكام غير «صحيح»", imp["not_true"]["n"], ids(imp["not_true"])),
            ("صحّحه ناشره بعد التحقق", imp["publisher_corrected"]["n"], ids(imp["publisher_corrected"])),
            ("نسبة ما صحّحه ناشره ٪", imp["publisher_corrected"]["pct"], ""),
            ("عُدّل لسبب آخر", imp.get("edited_other", {}).get("n", 0), ids(imp["edited_other"]) if imp.get("edited_other") else ""),
            ("قيس انتشاره قبل الحكم وبعده", imp["spread_measured"]["n"], ids(imp["spread_measured"])),
            ("هبط انتشاره بعد التصحيح", imp["spread_dropped"]["n"], ids(imp["spread_dropped"])),
            ("خط الأساس: هبط انتشار شائعات لم نتحقق منها ٪", (imp.get("spread_baseline") or {}).get("pct"), ""),
            ("وسيط زمن التحقق", duration_ar(ver["time_to_verdict_hours"]["median"]), "")]
    rows += [(f"حكم «{x['label']}»", x["n"], "") for x in ver["labels"]]
    return Table("تقرير الأثر", [("k", "المؤشر"), ("v", "القيمة"), ("ids", "المعرّفات")],
                 [{"k": k, "v": v, "ids": i} for k, v, i in rows], {"period": (s, e), "subtitle": imp["method"]})


def impact_doc(db: Session, s, e, imp: dict | None = None, ver: dict | None = None) -> Doc:
    imp, ver = imp or core.impact(db, s, e), ver or core.verification(db, s, e)
    pct = lambda v: "—" if v is None else f"{v}٪"  # noqa: E731
    t = ver["time_to_verdict_hours"]
    return Doc("تقرير الأثر", [
        ("stats", [(imp["verified"]["n"], "تحققات معتمدة"),
                   (pct(imp["publisher_corrected"]["pct"]), f"صحّحه ناشره بعد التحقق ({imp['publisher_corrected']['n']})"),
                   (imp["spread_dropped"]["n"], f"شائعات هبط انتشارها بعد التصحيح (من {imp['spread_measured']['n']} قيس انتشارها)"),
                   (ver["claims"]["n"], "شائعات ظهرت في الفترة"), (duration_ar(t["median"]), "وسيط زمن التحقق"),
                   (imp["not_true"]["n"], "أحكام غير «صحيح»")]),
        ("h", "توزيع الأحكام"),
        ("table", Table("توزيع الأحكام", [("label", "الحكم"), ("n", "العدد")], [{"label": x["label"], "n": x["n"]} for x in ver["labels"]])),
        ("h", "الطريقة"), ("p", f"{imp['method']} كل رقم يُتتبع إلى أخباره من صفحة «الإحصاءات» في البرنامج."),
        ("p", imp.get("caveat", "")),
        ("table", impact_table(db, s, e, imp, ver))], {"period": (s, e)})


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
    p = _panels(db, user, ["impact", "verification"], days, start, end, None, None)
    s, e, imp, ver = p["start"], p["end"], p["panels"]["impact"], p["panels"]["verification"]
    obj = impact_table(db, s, e, imp, ver) if fmt == "csv" else impact_doc(db, s, e, imp, ver)
    return exports.respond(obj, fmt, exports.context(db), key="reports", label="تقرير", title="الأثر", autoprint=auto,
                           save=fmt not in ("print", "text") or has_permission(user, "data.export"))


def stats_doc(db: Session, user: User, s, e, topic: str | None, platform: str | None, P: dict | None = None,
              ver_all: dict | None = None) -> Doc:
    """الإحصاءات نفسها (لا قائمة الشائعات): ملخص ثم جدول لكل لوحة. كلفة المحركات لمن يديرها فقط.
    P: اللوحات محسوبة مسبقًا (من الذاكرة القصيرة)؛ ver_all: لوحة التحقق دون فلاتر لجدول الأثر."""
    P = P or {}
    ver = P.get("verification") or core.verification(db, s, e, topic, platform)
    imp = P.get("impact") or core.impact(db, s, e)
    src = P.get("sources") or core.sources(db, s, e)
    spr = P.get("spread") or core.spread_overview(db, s, e, topic, platform)
    geo = P.get("geography") or core.geography(db, s, e)
    t = ver["time_to_verdict_hours"]
    filters = "، ".join(x for x in (f"الموضوع: {topic}" if topic else "", f"المنصة: {platform}" if platform else "") if x)
    blocks: list[tuple] = [
        ("stats", [(ver["claims"]["n"], "شائعات ظهرت في الفترة"), (ver["decided"]["n"], "حُسمت بحكم معتمد"),
                   (ver["pending"]["n"], "بلا حكم بعد"), (duration_ar(t["median"]), "وسيط زمن التحقق"),
                   (ver["returns"]["n"], "شائعات عادت")]),
        ("h", "توزيع الأحكام"),
        ("table", Table("توزيع الأحكام", [("k", "الحكم"), ("n", "العدد")], [{"k": x["label"], "n": x["n"]} for x in ver["labels"]])),
        ("h", "حسب المنصة"),
        ("table", Table("حسب المنصة", [("k", "المنصة"), ("n", "عدد الشائعات")], [{"k": x["key"], "n": x["n"]} for x in ver["by_platform"]])),
        ("h", "حسب الموضوع"),
        ("table", Table("حسب الموضوع", [("k", "الموضوع"), ("n", "عدد الشائعات")], [{"k": x["key"], "n": x["n"]} for x in ver["by_topic"]])),
        ("h", "الشائعات العائدة"),
        ("table", Table("الشائعات العائدة", [("text", "نص الشائعة"), ("times", "مرات العودة")],
                        [{"text": x["text"], "times": x["times"]} for x in ver["returns"]["top"]])),
        ("h", "الأكثر انتشارًا"),
        ("table", Table("الأكثر انتشارًا", [("text", "نص الشائعة"), ("topic", "الموضوع"), ("platform", "المنصة"), ("n", "عدد الظهورات"),
                                            ("verdict", "الحكم")],
                        [{"text": c["text"], "topic": c["topic"], "platform": c["platform"], "n": c["appearances"], "verdict": c["verdict"] or ""}
                         for c in spr["claims"]])),
        ("h", "المحافظات"),
        ("table", Table("المحافظات", [("k", "المحافظة"), ("n", "عدد الأخبار")], [{"k": x["key"], "n": x["n"]} for x in geo["governorates"]])),
        ("h", "المصادر"), ("p", src["note"]),
        ("table", Table("المصادر", [("name", "الجهة"), ("items", "أخبار"), ("edited", "عُدّلت"), ("deleted", "حُذفت"), ("first", "نشرت أولًا"),
                                    ("delay", "التأخر عن الناشر الأول"), ("uncredited", "نقل دون نسبة")],
                        [{"name": r["name"], "items": r["items"]["n"], "edited": r["edited"]["n"], "deleted": r["deleted"]["n"],
                          "first": r["first"]["n"], "delay": duration_ar(None if r["delay_minutes"]["median"] is None
                                                                         else r["delay_minutes"]["median"] / 60),
                          "uncredited": r["uncredited"]["n"]} for r in src["outlets"]])),
        ("h", "الأثر"), ("table", impact_table(db, s, e, imp, ver_all if ver_all is not None else (None if topic or platform else ver))),
        ("p", imp["method"]),
    ]
    if has_permission(user, "stats.team"):
        tm = P.get("team") or core.team(db, s, e)
        blocks += [("h", "الفريق"), ("p", tm["note"]),
                   ("table", Table("حجم العمل", [("name", "المستخدم"), ("created", "شائعات سجّلها"), ("proposed", "أحكام اقترحها"),
                                                 ("approved", "أحكام اعتمدها"), ("hours", "وسيط الزمن حتى اعتماد أحكامه")],
                                   [{"name": p["name"], "created": p["created"]["n"], "proposed": p["proposed"]["n"], "approved": p["approved"]["n"],
                                     "hours": duration_ar(p["hours_to_verdict"]["median"])} for p in tm["people"]]))]
        if has_permission(user, "engines.manage"):
            blocks += [("kv", [("كلفة محركات الذكاء الاصطناعي في الفترة", f"{tm['engine_cost_usd']:.2f} دولار أمريكي")])]
    return Doc("الإحصاءات", blocks, {"period": (s, e), "filters": filters, "notice": "أرقام داخلية للعمل، لا تُنشر."})


@router.get("/export")
def stats_export(fmt: str = "xlsx", days: int = 30, start: str | None = None, end: str | None = None, topic: str | None = None,
                 platform: str | None = None, auto: bool = False, user: User = Depends(view), db: Session = Depends(get_db)):
    """«تصدير» صفحة الإحصاءات: الأرقام والجداول نفسها. الملفات تحتاج «تصدير البيانات»؛ الطباعة والنسخ لمن يرى الإحصاءات."""
    if fmt not in exports.FORMATS:
        raise HTTPException(422, "صيغة غير معروفة")
    if fmt not in ("print", "text") and not has_permission(user, "data.export"):
        raise HTTPException(403, "لا تملك صلاحية التصدير. اطلبها من المدير.")
    names = [n for n in core.PANELS if n != "team" or has_permission(user, "stats.team")]
    p = _panels(db, user, names, days, start, end, topic, platform)
    ver_all = _panels(db, user, ["verification"], days, start, end, None, None)["panels"]["verification"] if topic or platform else None
    doc = stats_doc(db, user, p["start"], p["end"], topic or None, platform or None, p["panels"], ver_all)
    return exports.respond(doc, fmt, exports.context(db), key="reports",
                           label="إحصاءات", title="الإحصاءات", autoprint=auto,
                           save=fmt not in ("print", "text") or has_permission(user, "data.export"))
