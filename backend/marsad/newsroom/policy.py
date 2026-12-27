"""«السياسة التحريرية» (N10): كل قاعدة تحريرية يطبقها البرنامج في مكان واحد، مع «لماذا» ونتيجتها وسجل تغييرها،
ونص «المنهجية» و«التصحيح» لصفحة الشفافية مولَّدًا من الإعدادات الفعلية (B1/N2) فلا تَعِد الصفحة بما لا يحدث.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.core.arabic import count_ar
from marsad.rbac.service import FOUR_EYES_KEY, approvers, get_setting

PROBATION_KEY = "newsroom.probation"  # {"verdicts": N} أحكام الصحفي الجديد الأولى يعتمدها غيره دائمًا
SECOND_EDITOR = ("محرّر ثانٍ", "محرر ثان", "محرّر آخر", "محرر آخر", "مراجع ثانٍ", "مراجع ثان")


def facts(db: Session) -> dict:
    """الإعدادات الفعلية التي تقوم عليها السياسة."""
    from marsad import onboarding
    from marsad.desk import prepublish
    from marsad.deskx import election, pages
    from marsad.editorial.core import appeal_days
    from marsad.org import corrections, workflow
    from marsad.tools import tips

    n_appr = len(approvers(db, "verdicts.approve"))
    four = bool(get_setting(db, FOUR_EYES_KEY, False))
    pp = prepublish.settings(db)
    return {
        "four_eyes": four, "approvers": n_appr, "solo": bool(onboarding.state(db).get("solo")),
        "second_review": four and n_appr >= 2,
        "sla": workflow.sla(db), "appeal_days": appeal_days(db),
        "prepublish_mode": pp["mode"], "prepublish_items": len(pp["items"]),
        "tip_reply": tips.reply_mode(db), "corrections_public": corrections.is_public(db),
        "public_pages": pages.settings(db), "election": election.season(db),
        "probation": int((get_setting(db, PROBATION_KEY, {}) or {}).get("verdicts", 0) or 0),
    }


def review_sentence(f: dict) -> str:
    if f["second_review"]:
        return "يكتب الصحفي الحكم ودرجة الدليل، ويعتمده محرّر ثانٍ غير كاتبه قبل النشر."
    if f["probation"]:
        return ("يكتب الصحفي الحكم ودرجة الدليل، ويراجعه محرّر واحد قبل النشر؛ قد يعتمد المحرّر عمله بنفسه فيُكتب «اعتماد ذاتي» "
                f"في سجلنا. أول {count_ar(f['probation'], 'verdict')} لكل صحفي جديد يعتمدها غيره دائمًا.")
    return ("يكتب الصحفي الحكم ودرجة الدليل، ويراجعه محرّر واحد قبل النشر؛ قد يعتمد المحرّر عمله بنفسه، "
            "فيُكتب على الحكم «اعتماد ذاتي» في سجلنا الداخلي.")


def methodology_text(db: Session, f: dict | None = None) -> str:
    """نص «منهجية التحقق» من الإعدادات الفعلية. يُعرض اقتراحًا يعدّله المدير قبل الحفظ."""
    f = f or facts(db)
    pp = ("ونمرّ على قائمة «قبل النشر» (الخصوصية، القاصرون، التشهير، الأرقام، حق الرد...) قبل الاعتماد."
          if f["prepublish_mode"] == "confirm" else "ونراجع قائمة تذكير «قبل النشر» قبل الاعتماد.")
    return ("نبدأ من الشائعة كما انتشرت، ونبحث عن أصلها وأول ظهور لها، ونراجع المصادر الأولية والوثائق والبيانات الرسمية، "
            "ونفحص الصور والمقاطع بأدوات التحقق، ونتواصل مع صاحب الشائعة حين نستطيع. " + review_sentence(f) + " " + pp)


def corrections_text(db: Session, f: dict | None = None) -> str:
    f = f or facts(db)
    out = ("حين تظهر أدلة جديدة نصحّح الحكم علنًا، ونكتب في أعلى المادة: تاريخ التصحيح، وما كان الحكم، وما صار، ولماذا. "
           f"نرد على كل اعتراض أو طلب تصحيح خلال {count_ar(f['appeal_days'], 'day', genitive=True)}.")
    if f["corrections_public"]:
        out += " سجل تصحيحاتنا منشور للعامة."
    return out


def drift(db: Session, saved: dict, f: dict | None = None) -> list[str]:
    """تحذير المدير حين يناقض النص المحفوظ الإعداد الفعلي (مثلًا يَعِد بمحرّر ثانٍ والمراجعة الثنائية متوقفة)."""
    f = f or facts(db)
    out = []
    meth = saved.get("methodology") or ""
    if not f["second_review"] and any(x in meth for x in SECOND_EDITOR):
        out.append("«منهجية التحقق» تقول إن محرّرًا ثانيًا يعتمد الحكم، لكن «المراجعة الثنائية» "
                   + ("متوقفة" if not f["four_eyes"] else "تعمل بمعتمِد واحد") + ". عدّل النص أو استعمل «اكتبها من إعداداتنا».")
    corr = saved.get("corrections") or ""
    import re

    m = re.search(r"خلال\s+(\d+)", corr)
    if m and int(m.group(1)) != f["appeal_days"]:
        out.append(f"«سياسة التصحيح» تذكر {m.group(1)} أيام للرد، والمهلة المضبوطة {count_ar(f['appeal_days'], 'day')}.")
    return out


RULES = [
    ("four_eyes", "المراجعة الثنائية", "/admin/team/approval",
     "حكم يعتمده غير كاتبه أقل عرضة للخطأ، وهو شرط شبكات التحقق الدولية.",
     lambda f: ("مفعّلة: لا يعتمد أحد حكمًا كتبه بنفسه" + ("" if f["approvers"] >= 2 else "، لكن معتمِد واحد فقط الآن فيُسمح له استثناءً ويُكتب «اعتماد ذاتي»"))
     if f["four_eyes"] else "متوقفة: يجوز للمحرّر اعتماد عمله، ويُكتب «اعتماد ذاتي» على الحكم وفي السجل والتصدير"),
    ("probation", "فترة التجربة للصحفي الجديد", "/admin/team/training",
     "أحكام الصحفي الجديد الأولى يراجعها غيره حتى لو توقفت المراجعة الثنائية.",
     lambda f: f"أول {count_ar(f['probation'], 'verdict')} لكل صحفي جديد يعتمدها غيره" if f["probation"] else "غير مضبوطة"),
    ("sla", "مهل التحقق", "/tools/workflow",
     "المهلة تبدأ حين تُسند الشائعة، ويصل تنبيه حين يبقى ربعها وحين تنتهي.",
     lambda f: " · ".join(f"{k}: {count_ar(round(v) if float(v).is_integer() else v, 'hour')}" for k, v in
                          (("عاجل", f["sla"]["urgent"]), ("مهم", f["sla"]["high"]), ("عادي", f["sla"]["normal"])))),
    ("appeals", "مهلة الرد على الاعتراضات", "/rumors",
     "المهلة المعلنة للجمهور في صفحة الشفافية.", lambda f: count_ar(f["appeal_days"], "day")),
    ("prepublish", "قائمة «قبل النشر»", "/tools/prepublish",
     "تذكير بالخصوصية والقاصرين والتشهير وحق الرد قبل الاعتماد والتصدير.",
     lambda f: f"{count_ar(f['prepublish_items'], ('بند', 'بندان', 'بنود', 'بندًا', False))}، " + ("تُطلب قبل الاعتماد" if f["prepublish_mode"] == "confirm" else "تذكير فقط")),
    ("tip_reply", "الرد على المبلّغين", "/admin/security/privacy",
     "الرد يمر بفحص الخصوصية دائمًا.", lambda f: "بضغطة المحرّر" if f["tip_reply"] == "manual" else "تلقائيًا بعد فحص الخصوصية"),
    ("corrections", "سجل التصحيحات العلني", "/tools/corrections",
     "سجل التصحيحات المنشور شرط من شروط الشفافية.", lambda f: "منشور" if f["corrections_public"] else "داخلي"),
    ("public_pages", "الصفحات العامة", "/admin/public/pages",
     "صفحة «كيف تحققنا» ونموذج البلاغ العام.",
     lambda f: "، ".join(x for x, on in (("صفحات «كيف تحققنا»", f["public_pages"].get("verdict_pages")),
                                         ("نموذج البلاغ العام", f["public_pages"].get("tip_form"))) if on) or "مغلقة"),
    ("election", "موسم الانتخابات", "/election",
     "في الموسم: سجل المتحدثين وفترة الصمت الانتخابي.",
     lambda f: (f["election"].get("name") or "مضبوط") + (" (جارٍ الآن)" if f["election"].get("active") else "") if f["election"].get("election_day") else "غير مضبوط"),
]

AUDIT_KEYS = ("four_eyes", PROBATION_KEY, "workflow.sla_hours", "appeals.days", "prepublish.settings", "tips.reply_mode",
              "corrections.public", "public_pages", "election.season", "transparency.page", "newsroom.transparency")


def view(db: Session) -> dict:
    from marsad import audit_view
    from marsad.models.accounts import AuditLog

    f = facts(db)
    rules = [{"key": k, "title": t, "where": w, "why": why, "value": fn(f)} for k, t, w, why, fn in RULES]
    hist = db.scalars(select(AuditLog).where(AuditLog.action.in_(("setting.change", "workflow.sla", "prepublish.settings",
                                                                  "tip.reply_mode", "four_eyes.change", "transparency.update")))
                      .order_by(AuditLog.id.desc()).limit(200)).all()
    hist = [a for a in hist if a.action != "setting.change" or a.target_id in AUDIT_KEYS][:30]
    from marsad.newsroom.common import names

    who = names(db, {a.actor_id for a in hist})
    vv = audit_view.view(db, hist)
    return {"rules": rules, "facts": f, "methodology": methodology_text(db, f), "corrections": corrections_text(db, f),
            "history": [{"at": a.at.isoformat(), "by": who.get(a.actor_id, ""), "action": v["action_ar"], "target": v["target"]}
                        for a, v in zip(hist, vv)]}


def doc(db: Session):
    from marsad.core.branding import org_display_name
    from marsad.core.exports import Doc

    v = view(db)
    blocks: list[tuple] = [("p", "هذه القواعد كما يطبقها البرنامج الآن، من الإعدادات الفعلية.")]
    for r in v["rules"]:
        blocks += [("h", r["title"]), ("kv", [("القاعدة", r["value"]), ("لماذا", r["why"])])]
    blocks += [("h", "منهجية التحقق"), ("p", v["methodology"]), ("h", "سياسة التصحيح"), ("p", v["corrections"])]
    if v["history"]:
        blocks += [("h", "آخر التغييرات"), ("list", [f"{h['at'][:10]} — {h['by']}: {h['action']} {h['target']}" for h in v["history"][:15]])]
    return Doc(f"السياسة التحريرية — {org_display_name(db)}", blocks, {"name": "السياسة التحريرية"})
