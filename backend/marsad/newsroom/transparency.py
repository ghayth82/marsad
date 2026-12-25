"""صفحة الشفافية المنظمة (N2): ما تفحصه IFCN وEFCSN فعلًا، حقولًا منظمة لا مربعات نص حر:
الممولون بنسبة كل منهم، نبذ الفريق، الشكل القانوني، من يتحكم بالقرار التحريري، سياسة عدم انحياز الموظفين،
قاعدة المحتوى الممول، ورابط الشكوى إلى IFCN/EFCSN (اختياري، يظهر فقط لمن وقّع مدوّنتهم).

لا اسم ولا شعار لجهة محظورة على المخرجات (قاعدة المشروع)، وأسماء الممولين لا تخرج إلا إن كُتبت هنا.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from marsad.newsroom.common import NewsroomError
from marsad.rbac.service import get_setting, set_setting

KEY = "newsroom.transparency"
LEGAL_FORMS = {"": "—", "ngo": "جمعية أو منظمة غير ربحية", "company": "شركة", "nonprofit_company": "شركة غير ربحية",
               "media": "مؤسسة إعلامية", "academic": "مشروع أكاديمي", "cooperative": "تعاونية", "other": "أخرى"}
FUNDER_KINDS = {"foundation": "مؤسسة مانحة", "government": "جهة حكومية", "platform": "منصة رقمية", "public": "تمويل عام",
                "commercial": "عائد تجاري", "individual": "أفراد", "own": "موارد ذاتية", "other": "أخرى"}
DEFAULT = {"funders": [], "bios": [], "legal_form": "", "editorial_control": "", "staff_policy": "", "sponsored": "",
           "signatory": {"ifcn": False, "efcsn": False}, "complaint_link": ""}
IFCN_COMPLAINT = "https://ifcncodeofprinciples.poynter.org/complaints"
TEXT_FIELDS = {"editorial_control": "من يتحكم بالقرار التحريري", "staff_policy": "عدم انحياز الموظفين",
               "sponsored": "المحتوى الممول والإعلانات"}


def get(db: Session) -> dict:
    s = get_setting(db, KEY, {}) or {}
    return {**DEFAULT, **s, "signatory": {**DEFAULT["signatory"], **(s.get("signatory") or {})}}


def save(db: Session, actor, body: dict) -> dict:
    from marsad.core.branding import is_blocked
    from marsad.text import clean_input

    def txt(v, n=2000):
        t = clean_input(str(v or ""), multiline=True)[:n]
        if is_blocked(t):
            raise NewsroomError("في النص اسم جهة غير مسموح على مخرجات البرنامج. احذفه.")
        return t

    funders = []
    for f in (body.get("funders") or [])[:50]:
        name = txt(f.get("name"), 200)
        if not name:
            continue
        try:
            pct = None if f.get("pct") in (None, "") else round(float(f["pct"]), 1)
        except (TypeError, ValueError):
            raise NewsroomError(f"نسبة «{name}» رقم بين 0 و100.") from None
        if pct is not None and not 0 <= pct <= 100:
            raise NewsroomError(f"نسبة «{name}» بين 0 و100.")
        funders.append({"name": name, "year": txt(f.get("year"), 9), "pct": pct,
                        "kind": f.get("kind") if f.get("kind") in FUNDER_KINDS else "other"})
    if sum(f["pct"] or 0 for f in funders) > 100.5:
        raise NewsroomError("مجموع نسب الممولين أكبر من 100٪.")
    bios = [{"name": txt(b.get("name"), 200), "role": txt(b.get("role"), 200), "bio": txt(b.get("bio"), 1500)}
            for b in (body.get("bios") or [])[:100] if (b.get("name") or "").strip()]
    link = txt(body.get("complaint_link"), 500).strip()
    if link and not link.startswith("https://"):
        raise NewsroomError("رابط الشكوى يبدأ بـ https://")
    out = {"funders": funders, "bios": bios,
           "legal_form": body.get("legal_form") if body.get("legal_form") in LEGAL_FORMS else "",
           **{k: txt(body.get(k)) for k in TEXT_FIELDS},
           "signatory": {"ifcn": bool((body.get("signatory") or {}).get("ifcn")), "efcsn": bool((body.get("signatory") or {}).get("efcsn"))},
           "complaint_link": link}
    set_setting(db, KEY, out, actor)
    db.flush()
    return out


def completeness(db: Session) -> list[dict]:
    """قائمة اكتمال صفحة الشفافية، كل بند بالمعيار الذي يفحصه."""
    from marsad.api.claims_standards import TRANSPARENCY_KEY

    free = get_setting(db, TRANSPARENCY_KEY, {}) or {}
    s = get(db)
    big = [f for f in s["funders"] if (f["pct"] or 0) >= 5]
    items = [
        ("about", "من نحن", bool((free.get("about") or "").strip()), "IFCN 2.1"),
        ("legal_form", "الشكل القانوني", bool(s["legal_form"]), "IFCN 2.1 · EFCSN 4"),
        ("ownership", "الملكية والإدارة", bool((free.get("ownership") or "").strip()), "IFCN 2.2"),
        ("funders", "الممولون بنسبة كل منهم (5٪ فأكثر)", bool(s["funders"]) and all(f["pct"] is not None for f in big), "IFCN 3 · EFCSN 4"),
        ("editorial_control", "من يتحكم بالقرار التحريري", bool(s["editorial_control"]), "IFCN 3.3 · EFCSN 4"),
        ("bios", "نبذة عن المحرّرين والفريق", bool(s["bios"]), "IFCN 2.3"),
        ("staff_policy", "عدم انحياز الموظفين", bool(s["staff_policy"]), "IFCN 1.3"),
        ("methodology", "منهجية التحقق", True, "IFCN 4 · EFCSN 2"),
        ("selection", "كيف نختار الشائعات", bool((free.get("selection") if free.get("selection") is not None else "x").strip()), "IFCN 1.1"),
        ("corrections", "سياسة التصحيح", True, "IFCN 5 · EFCSN 5"),
        ("contact", "التواصل معنا", bool((free.get("contact") or "").strip()), "IFCN 2.4"),
        ("sponsored", "المحتوى الممول", bool(s["sponsored"]), "EFCSN 4"),
    ]
    if s["signatory"]["ifcn"] or s["signatory"]["efcsn"]:
        items.append(("complaint_link", "رابط الشكوى إلى الشبكة الموقّعة", bool(s["complaint_link"]), "IFCN 5.2"))
    return [{"key": k, "title": t, "ok": ok, "criterion": c} for k, t, ok, c in items]


def blocks(db: Session) -> list[tuple]:
    """كتل الحقول المنظمة في مستند صفحة الشفافية."""
    from marsad.core.exports import Table

    s = get(db)
    out: list[tuple] = []
    if s["legal_form"]:
        out += [("h", "الشكل القانوني"), ("p", LEGAL_FORMS[s["legal_form"]])]
    if s["editorial_control"]:
        out += [("h", TEXT_FIELDS["editorial_control"]), ("p", s["editorial_control"])]
    if s["funders"]:
        out += [("h", "الممولون"), ("table", Table("الممولون", [("name", "الجهة"), ("kind", "النوع"), ("year", "السنة"), ("pct", "النسبة ٪")],
                                                    [{**f, "kind": FUNDER_KINDS.get(f["kind"], ""), "pct": "" if f["pct"] is None else f["pct"]}
                                                     for f in s["funders"]]))]
    if s["bios"]:
        out += [("h", "فريق التحرير"), ("kv", [(f"{b['name']}" + (f" — {b['role']}" if b["role"] else ""), b["bio"] or "—") for b in s["bios"]])]
    for k in ("staff_policy", "sponsored"):
        if s[k]:
            out += [("h", TEXT_FIELDS[k]), ("p", s[k])]
    if (s["signatory"]["ifcn"] or s["signatory"]["efcsn"]) and s["complaint_link"]:
        nets = " و".join(x for x, on in (("IFCN", s["signatory"]["ifcn"]), ("EFCSN", s["signatory"]["efcsn"])) if on)
        out += [("h", "الإبلاغ عن مخالفة للمدوّنة"), ("p", f"إن رأيت أننا خالفنا مدوّنة مبادئ {nets}، يمكنك الشكوى إليهم مباشرة: {s['complaint_link']}")]
    return out
