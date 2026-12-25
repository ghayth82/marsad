"""ما تضيفه هذه الجولة إلى «صحة النظام»: الإصدار، الاتصال، الصيانة الليلية، ذاكرة البرنامج كله، الأقراص، النسخة
خارج الخادم، وورقة الاسترداد؛ مع تنبيهات بلغة الصحفي."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session


def collect(db: Session) -> dict:
    from marsad.config import get_settings
    from marsad.core.paths import ensure_storage
    from marsad.ops import device, maintenance, netstate, offsite, updates
    from marsad.rbac.service import get_setting
    from marsad.version import info

    mode = get_settings().mode
    out = {"version": info(), "net": netstate.summary(db), "maintenance": maintenance.summary(db),
           "device": device.summary(ensure_storage()), "offsite": offsite.summary(db), "updates": updates.status(db),
           "recovery_printed": (get_setting(db, "recovery.sheet", {}) or {}).get("printed_at") if mode != "server" else None}
    out["ops_warnings"] = warnings(out, mode)
    return out


def _ago(iso: str | None) -> timedelta | None:
    try:
        d = datetime.fromisoformat(iso)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return datetime.now(timezone.utc) - (d if d.tzinfo else d.replace(tzinfo=timezone.utc))


def warnings(o: dict, mode: str) -> list[dict]:
    out = []
    net = o["net"]
    if net["offline"]:
        out.append({"level": "warn", "text": "الجهاز دون إنترنت الآن: الرصد متوقف، ولا تُعدّ أعطال المصادر.",
                    "fix": "صِل الإنترنت؛ يعود الرصد وحده ويُفحص كل مصدر خلال خمس دقائق."})
    if net["clock"]["bad"]:
        out.append({"level": "err", "text": net["clock"]["text"], "fix": "اضبط الساعة ثم أعد فتح الصفحة."})
    m = o["maintenance"]
    if m["failed"]:
        out.append({"level": "warn", "text": "فشلت من الصيانة الليلية: " + "، ".join(m["failed"]) + ".",
                    "fix": "اضغط «شغّل الصيانة الآن»؛ إن تكرر فنزّل ملف التشخيص."})
    last = _ago(m.get("last"))
    if last is None or last > timedelta(days=2):
        out.append({"level": "warn", "text": "لم تعمل الصيانة الليلية منذ أكثر من يومين." if last else "لم تعمل الصيانة الليلية بعد.",
                    "fix": "تعمل وحدها بعد عشر دقائق من فتح البرنامج؛ أو اضغط «شغّل الصيانة الآن»."})
    if mode != "server" and not o.get("recovery_printed"):
        out.append({"level": "warn", "text": "لم تُطبع «ورقة الاسترداد» بعد: إن أُعيد تثبيت ويندوز لا تُفتح بياناتك دونها.",
                    "fix": "اضغط «ورقة الاسترداد» واطبعها واحفظها خارج الحاسوب."})
    pull = o["offsite"]["pull"]
    if pull.get("url") and pull.get("last_error"):
        out.append({"level": "warn", "text": pull["last_error"], "fix": "تأكد من عنوان الخادم ورمز السحب؛ تُعاد المحاولة كل ساعة."})
    srv = o["offsite"]["serve"]
    if mode == "server":
        a = _ago(srv.get("last_pull_at"))
        if not srv.get("enabled"):
            out.append({"level": "warn", "text": "لا نسخة خارج الخادم: إن تعطّل قرص الخادم أو حُذف ضاع كل شيء.",
                        "fix": "أنشئ «رمز السحب» واكتبه في حاسوب غرفة الأخبار، أو فعّل نسخة rsync إلى جهاز تملكه (docs/SERVER.md)."})
        elif a is None or a > timedelta(days=3):
            out.append({"level": "warn", "text": "لم يسحب أي حاسوب نسخة الخادم منذ أكثر من ثلاثة أيام." if a else "لم يسحب أي حاسوب نسخة الخادم بعد.",
                        "fix": "افتح البرنامج على حاسوب غرفة الأخبار وهو متصل بالإنترنت."})
    up = o["updates"]
    if up["channel"]["available"]:
        out.append({"level": "info", "text": f"إصدار جديد متاح: {up['channel']['latest']['version']}.",
                    "fix": "نزّل ملف التحديث من قناة الإصدارات وافتحه من «التحديث»."})
    if (up.get("active") or {}).get("state") == "failed":
        out.append({"level": "err", "text": "لم يبدأ الإصدار الجديد فرجع البرنامج إلى السابق: " + (up["active"].get("reason") or ""),
                    "fix": "نزّل ملف التشخيص وأرسله للمسؤول."})
    return out
