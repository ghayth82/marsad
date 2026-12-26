"""محافظة الشائعة وموضوعه: اقتراح من النص بقائمة أسماء المحافظات والمدن والبلدات وكلمات الموضوعات.

المطابقة على النص الموحّد (normalize_ar: الهمزات والتاء المربوطة والألف المقصورة والتشكيل)، فتطابق «إربد» و«اربد»
و«بإربد» و«لإربد». الاقتراح يُعرض على الصحفي ويستطيع تغييره؛ اختياره هو المعتمد في الخريطة والنشرة.

أسماء تُشبه كلمات عامة (مثل «سحاب» و«الأزرق» و«البقعة» و«الحصن» و«المشارع») لا تُقبل إلا في عبارة واضحة (مثل «مخيم البقعة»
أو «في سحاب»). «عمان» تُستبعد بعد «سلطنة» و«مسقط»، و«العقبة» في «العقبة أمام…»، و«العاصمة» قبل صفة بلد آخر.
كلمات الموضوع تُطابق ببداية الكلمة ونهايتها (لاحقة شائعة فقط)، مع استثناءات سياقية: «ما صحة»، «علاوة على»، «غاز مسيل».
"""

from __future__ import annotations

import re
from functools import lru_cache

from sqlalchemy.orm import Session

from marsad.db import utcnow
from marsad.models.claims import Claim
from marsad.models.observatory import ClaimPlace
from marsad.text import normalize_ar

GOVERNORATES = ["عمّان", "إربد", "الزرقاء", "البلقاء", "المفرق", "جرش", "عجلون", "مادبا", "الكرك", "الطفيلة", "معان", "العقبة"]
# قائمة الموضوعات الواحدة في البرنامج كله: بطاقة الشائعة والإحصاءات والخريطة والنشرة والتقرير الشهري (24 ديسمبر)
TOPICS = ["التعليم", "الرواتب", "الصحة", "الطقس", "الأمن", "الاقتصاد", "الخدمات", "السياسة", "الرياضة", "التقنية", "أخرى"]
# أسماء قديمة (قائمة الإحصاءات السابقة) ← الاسم الموحّد
LEGACY_TOPICS = {"صحة": "الصحة", "اقتصاد": "الاقتصاد", "تعليم": "التعليم", "سياسة": "السياسة", "أمن": "الأمن",
                 "طقس وبيئة": "الطقس", "طقس": "الطقس", "رياضة": "الرياضة", "تقنية": "التقنية", "رواتب": "الرواتب", "خدمات": "الخدمات"}

# المحافظة ← أسماؤها ومدنها وبلداتها وألويتها (تُكتب كما تُكتب عادة؛ التوحيد يتكفل بالهمزات والتاء المربوطة)
GAZETTEER: dict[str, list[str]] = {
    "عمّان": ["عمّان", "العاصمة", "العاصمة عمان", "في سحاب", "أمانة عمان", "وادي السير", "لواء سحاب", "مدينة سحاب", "ناعور", "الموقر", "أبو نصير",
              "صويلح", "ماركا", "طبربور", "خلدا", "الجبيهة", "القويسمة", "أم أذينة", "عبدون", "الشميساني", "تلاع العلي",
              "المقابلين", "جبل عمان", "اللويبدة", "الأشرفية", "مرج الحمام", "شفا بدران", "أبو علندا", "الهاشمي الشمالي",
              "جبل الحسين", "مخيم الوحدات", "أم السماق", "دابوق", "خريبة السوق", "الجويدة"],
    "إربد": ["إربد", "الرمثا", "بني كنانة", "الكورة", "دير أبي سعيد", "الأغوار الشمالية", "لواء المشارع", "بلدة المشارع", "بلدة الحصن",
             "مدينة الحصن", "مخيم الحصن", "كفر يوبا",
             "بيت راس", "الشونة الشمالية", "المزار الشمالي", "سحم", "حوارة", "ملكا", "أم قيس", "الطرة", "النعيمة", "كفرسوم"],
    "الزرقاء": ["الزرقاء", "الزرقا", "الرصيفة", "الضليل", "الظليل", "بيرين", "عوجان", "منطقة الأزرق", "في الأزرق", "مدينة الأزرق", "واحة الأزرق",
                "مخيم الأزرق", "الهاشمية الزرقاء", "مخيم حطين", "جريبا"],
    "البلقاء": ["البلقاء", "السلط", "الشونة الجنوبية", "دير علا", "عين الباشا", "الفحيص", "ماحص", "مخيم البقعة", "في البقعة", "وادي شعيب",
                "العارضة", "الكرامة الشونة", "البحر الميت", "سويمة", "منطقة البحر الميت"],
    "المفرق": ["المفرق", "الرويشد", "الصفاوي", "أم الجمال", "الخالدية", "سما السرحان", "بلعما", "الزعتري", "مخيم الزعتري",
               "حوشا", "صبحا", "البادية الشمالية", "رحاب المفرق"],
    "جرش": ["جرش", "برما", "المصطبة", "ساكب", "الكتة", "كفر خل", "مخيم غزة جرش", "مخيم سوف"],
    "عجلون": ["عجلون", "عنجرة", "كفرنجة", "عرجان", "عين جنا", "راسون", "اشتفينا"],
    "مادبا": ["مادبا", "ذيبان", "مليح", "ماعين", "جبل نيبو"],
    "الكرك": ["الكرك", "المزار الجنوبي", "غور الصافي", "الأغوار الجنوبية", "القطرانة", "فقوع", "بلدة أدر", "الربة", "لواء القصر",
              "غور المزرعة", "الموجب"],
    "الطفيلة": ["الطفيلة", "بصيرا", "الحسا", "العيص", "عين البيضاء"],
    "معان": ["معان", "البتراء", "وادي موسى", "الشوبك", "الجفر", "المريغة", "أذرح", "لواء الحسينية"],
    "العقبة": ["العقبة", "القويرة", "وادي رم", "الديسة", "خليج العقبة", "ميناء العقبة", "الريشة"],
}

TOPIC_WORDS: dict[str, list[str]] = {
    "التعليم": ["توجيهي", "مدارس", "مدرسة", "المدرسي", "طلاب", "طلبة", "طالبة", "جامعة", "جامعات", "الجامعي", "امتحان", "امتحانات",
                "وزارة التربية", "التعليم", "معلمين", "معلم", "المعلمات", "منهاج", "مناهج", "القبول الموحد", "شهادة الثانوية",
                "العام الدراسي", "الفصل الدراسي", "دوام المدارس", "تعطيل الدوام", "تعليق الدوام"],
    "الرواتب": ["رواتب", "راتب", "أجور", "الأجر", "المتقاعدين", "متقاعد", "التقاعد", "الضمان الاجتماعي", "علاوة", "علاوات",
                "صرف الرواتب", "موظفي القطاع العام", "زيادة الرواتب", "الحد الأدنى للأجور", "منحة", "إضراب", "اعتصام"],
    "الصحة": ["صحة", "الصحي", "الصحية", "وزارة الصحة", "مستشفى", "مستشفيات", "وباء", "فيروس", "لقاح", "مطعوم", "كورونا", "إصابات", "دواء",
              "أدوية", "أطباء", "طبيب", "مرض", "أمراض", "الغذاء والدواء", "تسمم", "عدوى", "مرض معد", "معدي", "جرثومة", "إنفلونزا",
              "انفلونزا", "حصبة", "كوليرا", "جدري"],
    "الطقس": ["طقس", "منخفض", "ثلوج", "ثلج", "أمطار", "مطر", "الأرصاد", "عاصفة", "موجة حر", "موجة حارة", "صقيع", "سيول",
              "فيضان", "غبار", "درجات الحرارة", "كتلة هوائية", "تساقط", "موجة الحر", "موجة الحرارة", "الحر الشديد", "الحرارة",
              "حرارة", "حر شديد", "ارتفاع درجات الحرارة", "ضربة شمس", "ضربات الشمس"],
    "الأمن": ["الأمن العام", "شرطة", "جريمة", "جرائم", "قتل", "سرقة", "اعتقال", "القبض", "مخدرات", "حادث", "حوادث",
              "إطلاق نار", "الدرك", "المخابرات", "انفجار", "مداهمة", "اختطاف", "خطف", "الدفاع المدني", "حريق", "حرائق"],
    "الاقتصاد": ["أسعار", "سعر", "محروقات", "بنزين", "ديزل", "سولار", "ضرائب", "ضريبة", "الدينار", "البنك المركزي", "تضخم",
                 "استثمار", "دعم الخبز", "الخبز", "غاز", "اسطوانة الغاز", "جمارك", "رسوم", "البطالة", "قروض", "الموازنة"],
    "الخدمات": ["الكهرباء", "المياه", "انقطاع", "الإنترنت", "الاتصالات", "الطرق", "النقل", "الباصات", "البلدية", "الصرف الصحي",
                "فاتورة", "فواتير", "النفايات", "المواصلات", "الأحوال المدنية", "جوازات", "الكهربا", "كهربا", "المي", "النت",
                "الانترنت", "مقطوعة", "مقطوعه", "تنقطع", "ينقطع", "انقطعت", "يقطعوا", "قطع", "أزمة سير", "حركة السير", "أزمة السير", "ازدحام",
                "الجاز", "اسطوانة", "جرة غاز"],
    "السياسة": ["البرلمان", "مجلس النواب", "النواب", "انتخابات", "الانتخابات", "حزب", "الأحزاب", "رئيس الوزراء", "تعديل وزاري",
                "مجلس الأعيان", "الأعيان", "قانون الانتخاب", "الحكومة الجديدة", "حجب الثقة"],
    "الرياضة": ["مباراة", "منتخب", "المنتخب", "الدوري", "كرة القدم", "النشامى", "بطولة", "لاعب", "لاعبين", "الفيصلي", "الوحدات"],
    "التقنية": ["الذكاء الاصطناعي", "ذكاء اصطناعي", "اختراق", "هاكر", "قرصنة", "تطبيق", "منصة", "تقنية", "رقمي", "رقمية",
                "تسريب", "تسريبات", "اختراقات", "هكر", "سيبراني"],
}

# كلمات تسمّي الفعل نفسه (قطع، اختراق، تعطيل الدوام) تُعدّ مرتين، فتغلب كلمة المكان أو الجهة («قطع النت وقت التوجيهي»
# خدمات لا تعليم، و«اختراق موقع وزارة التربية» تقنية)
ACTION_WORDS = {normalize_ar(w) for w in ("انقطاع", "قطع", "يقطعوا", "تنقطع", "ينقطع", "انقطعت", "مقطوعة", "اختراق", "تسريب",
                                           "تسريبات", "قرصنة", "تعطيل الدوام", "تعليق الدوام", "أزمة سير", "تسمم", "إطلاق نار")}

# قبل الاسم: «و/ف» ثم «ب/ل/ك» اختياريًا. الحد بعده: نهاية كلمة.
_PRE = r"(?:^|(?<=\s))(?:و|ف)?(?:ب|ل|ك)?"


def _variants(name: str) -> list[str]:
    n = normalize_ar(name)
    out = [re.escape(n)]
    if n.startswith("ال"):  # «للزرقاء» = لـ + زرقاء (تسقط الألف)
        out.append("لل" + re.escape(n[2:]))
    return out


def _place_rx(name: str) -> re.Pattern:
    return re.compile(_PRE + "(?:" + "|".join(_variants(name)) + r")(?=\s|$)")


# بعد كلمة الموضوع: لاحقة شائعة (جمع أو ضمير أو نسبة) ثم نهاية الكلمة، فلا تطابق «صحة» داخل «صحيفة»
_SUFFIX = r"(?:ات|ون|ين|ان|ها|هم|هن|ه|نا|كم|يه|ي)?(?=\s|$)"


def _topic_rx(word: str) -> re.Pattern:
    n = normalize_ar(word)
    stem = n[2:] if n.startswith("ال") and len(n) > 4 else n
    return re.compile(r"(?:^|(?<=\s))(?:و|ف)?(?:ب|ل|ك)?(?:ال|لل)?" + re.escape(stem) + _SUFFIX)


# كلمات تشبه كلمة موضوع ولا تعنيه
_NOT_TOPIC = {"رسومات", "الرسومات", "سعرات", "السعرات", "غازي", "غازيه", "صحيح", "طالب"}
_PREV_NOT = {"صحه": {"ما", "مدي", "لا", "عدم", "حول", "تاكيد", "تؤكد", "يؤكد", "تنفي", "ينفي", "نفي"}}  # «ما صحة الخبر»
_NEXT_NOT = {"علاوه": {"علي"}, "غاز": {"مسيل"}}  # «علاوة على ذلك»، «غاز مسيل للدموع»


def _topic_ok(t: str, start: int, end: int, stem: str) -> bool:
    w = t[start:end].strip()
    if w in _NOT_TOPIC:
        return False
    before = t[:start].split()
    after = t[end:].split()
    core = stem[2:] if stem.startswith("ال") else stem
    if core in _PREV_NOT and before and before[-1] in _PREV_NOT[core]:
        return False
    if core in _NEXT_NOT and after and after[0] in _NEXT_NOT[core]:
        return False
    return True


# أسماء أماكن تشبه كلمات عامة في سياقها: «العقبة أمام الحكومة»، «مسقط عمان»، «العاصمة السورية»
_PLACE_NEXT_NOT = {"العقبه": {"امام", "الكبري", "الاكبر", "الوحيده", "الرئيسيه", "الاساسيه", "في", "التي"},
                   "معان": {"كثيره", "عديده", "اخري", "مختلفه", "متعدده", "جديده", "عميقه", "سامية", "ساميه", "كبيره"}}  # «معانٍ كثيرة»
_PLACE_PREV_NOT = {"عمان": {"مسقط", "سلطنه", "خليج", "بحر"}, "العقبه": {"هي", "وهي", "تبقي", "يبقي", "تذليل", "تجاوز"}}


def _place_ok(t: str, start: int, end: int, name: str) -> bool:
    n = normalize_ar(name)
    before, after = t[:start].split(), t[end:].split()
    if n in _PLACE_PREV_NOT and before and before[-1] in _PLACE_PREV_NOT[n]:
        return False
    if n in _PLACE_NEXT_NOT and after and after[0] in _PLACE_NEXT_NOT[n]:
        return False
    if n == "العاصمه" and after and (after[0].endswith("يه") or after[0] in {"دمشق", "بغداد", "بيروت", "القاهره", "الرياض"}):
        return False
    return True


# عند تساوي عدد الكلمات: الموضوع الأخطر أو الأخص أولًا («مرض معدٍ في مدارس الكرك» صحة قبل تعليم)
TOPIC_PRIORITY = ["الصحة", "الأمن", "الطقس", "الرواتب", "الاقتصاد", "الخدمات", "التعليم", "أخرى"]

# تصنيف شهري مقارن بأبعاد تستعملها المراصد الأردنية: الموضوع العام، نوع المصدر، المنشأ (اقتراح آلي يغيّره الصحفي)
DIM_TOPICS = ["شؤون عامة", "سياسية", "اجتماعية", "اقتصادية", "صحية", "أمنية"]
DIM_SOURCES = ["منصات التواصل", "وسائل الإعلام"]
DIM_ORIGINS = ["داخلي", "خارجي"]
TOPIC_TO_DIM = {"التعليم": "اجتماعية", "الرواتب": "اقتصادية", "الصحة": "صحية", "الطقس": "شؤون عامة", "الأمن": "أمنية",
                "الاقتصاد": "اقتصادية", "الخدمات": "شؤون عامة", "السياسة": "سياسية", "الرياضة": "اجتماعية", "التقنية": "شؤون عامة",
                "أخرى": "شؤون عامة"}
_POLITICS = [normalize_ar(w) for w in ("مجلس النواب", "النواب", "البرلمان", "الانتخابات", "انتخابات", "حزب", "الأحزاب", "رئيس الوزراء",
                                       "الحكومة", "تعديل وزاري", "السفارة", "السفير", "العلاقات", "وزير الخارجية", "الاحتلال", "مجلس الأعيان")]
_FOREIGN = [normalize_ar(w) for w in ("سوريا", "السورية", "العراق", "لبنان", "مصر", "المصرية", "السعودية", "فلسطين", "غزة", "الضفة",
                                      "إسرائيل", "الإسرائيلي", "تركيا", "إيران", "أمريكا", "الأمريكية", "الولايات المتحدة", "أوروبا",
                                      "روسيا", "أوكرانيا", "الصين", "اليمن", "الإمارات", "قطر", "الكويت", "ليبيا", "السودان")]
_JORDAN = [normalize_ar(w) for w in ("الأردن", "الاردن", "الأردنية", "الأردني", "المملكة", "عمان")]

GOV_NORM = {normalize_ar(g): g for g in GOVERNORATES}
TOPIC_NORM = {normalize_ar(t): t for t in TOPICS}


def canonical_governorate(name: str | None) -> str | None:
    """«عمان» و«اربد» و«الكرك » ← الاسم كما في القائمة. غير المعروف ← None."""
    if name is None:
        return None
    n = normalize_ar(name)
    if not n:
        return ""
    return GOV_NORM.get(n) or GOV_NORM.get("ال" + n) or (GOV_NORM.get(n[2:]) if n.startswith("ال") else None)


def canonical_topic(name: str | None) -> str | None:
    if name is None:
        return None
    n = normalize_ar(name)
    if not n:
        return ""
    return TOPIC_NORM.get(n) or TOPIC_NORM.get("ال" + n) or LEGACY_TOPICS.get(name.strip())

_PLACES = [(g, name, _place_rx(name)) for g, names in GAZETTEER.items() for name in names]
_TOPICS = [(t, w, _topic_rx(w), normalize_ar(w)) for t, words in TOPIC_WORDS.items() for w in words]
_OMAN = re.compile(r"سلطن[هة] عمان")


def _needle(name: str) -> str:
    n = normalize_ar(name)
    return n[2:] if n.startswith("ال") and len(n) > 4 else n


_PLACE_NEEDLES = [(g, name, rx, _needle(name)) for g, name, rx in _PLACES]


def governorates(text: str) -> list[str]:
    return list(_governorates(text or ""))


@lru_cache(maxsize=4096)
def _governorates(text: str) -> tuple[str, ...]:
    """المحافظات المذكورة فقط (بترتيب ظهورها)، بالشروط نفسها التي تستعملها البطاقة («سلطنة عمان» ليست عمّان).
    فحص الاحتواء أولًا قبل التعبير النمطي: الإحصاءات تمرّ على آلاف الأخبار."""
    t = normalize_ar(text or "")
    t_no_oman = _OMAN.sub(" ", t)
    first: dict[str, int] = {}
    for g, name, rx, needle in _PLACE_NEEDLES:
        if needle not in t:
            continue
        src = t_no_oman if g == "عمّان" else t
        for m in rx.finditer(src):
            if _place_ok(src, m.start(), m.end(), name):
                first[g] = min(first.get(g, m.start()), m.start())
                break
    return tuple(sorted(first, key=first.get))


def suggest(text: str) -> dict:
    """{"governorate", "topic", "matched": {"governorate": [...], "topic": [...]}} — الأكثر ذكرًا، وعند التساوي الأسبق في النص."""
    t = normalize_ar(text or "")
    t_no_oman = _OMAN.sub(" ", t)
    gov: dict[str, list] = {}
    for g, name, rx in _PLACES:
        src = t_no_oman if g == "عمّان" else t
        for m in rx.finditer(src):
            if _place_ok(src, m.start(), m.end(), name):
                gov.setdefault(g, []).append((m.start(), name))
    top: dict[str, list] = {}
    for tp, word, rx, stem in _TOPICS:
        for m in rx.finditer(t):
            if _topic_ok(t, m.start(), m.end(), stem):
                top.setdefault(tp, []).append((m.start(), word))

    def best(d: dict[str, list], priority: list[str] | None = None) -> str:
        if not d:
            return ""
        rank = (lambda k: priority.index(k) if k in priority else 99) if priority else (lambda k: 0)
        def weight(k: str) -> int:
            return sum(2 if normalize_ar(w) in ACTION_WORDS else 1 for _, w in d[k])

        return min(d, key=lambda k: (-weight(k), rank(k), min(p for p, _ in d[k])))

    g, tp = best(gov), best(top, TOPIC_PRIORITY)
    govs = sorted(gov, key=lambda k: min(p for p, _ in gov[k]))  # كل المحافظات المذكورة، بترتيب ظهورها
    if g in govs:
        govs.remove(g)
        govs.insert(0, g)
    return {"governorate": g, "governorates": govs, "topic": tp or ("أخرى" if t else ""),
            "matched": {"governorate": sorted({n for _, n in gov.get(g, [])}), "topic": sorted({w for _, w in top.get(tp, [])}),
                        "governorates": {k: sorted({n for _, n in v}) for k, v in gov.items()}}}


def suggest_dims(text: str, topic: str, governorates: list[str], source_kind: str = "") -> dict:
    """الموضوع العام ونوع المصدر والمنشأ، اقتراحًا من النص والموضوع ونوع المصدر الأول."""
    t = f" {normalize_ar(text or '')} "
    dim = TOPIC_TO_DIM.get(topic or "أخرى", "شؤون عامة")
    if dim == "شؤون عامة" and any(f" {w} " in t or f" ال{w} " in t for w in _POLITICS):
        dim = "سياسية"
    src = "منصات التواصل" if source_kind in ("social", "telegram", "whatsapp", "facebook", "x", "tiktok", "youtube", "") else "وسائل الإعلام"
    if source_kind in ("rss", "news", "site", "web", "html", "sitemap"):
        src = "وسائل الإعلام"
    foreign = any(f" {w} " in t or f" ال{w} " in t for w in _FOREIGN)
    home = bool(governorates) or any(f" {w} " in t for w in _JORDAN)
    origin = "خارجي" if foreign and not home else "داخلي"
    return {"topic": dim, "source": src, "origin": origin}


def _source_kind(db: Session, c: Claim) -> str:
    from marsad.models.monitoring import Item, Source

    iid = c.first_item_id
    if not iid:
        return ""
    it = db.get(Item, iid)
    src = db.get(Source, it.source_id) if it is not None and it.source_id else None
    return (src.kind or "") if src is not None else ""


def ensure(db: Session, c: Claim) -> ClaimPlace:
    """سجل المكان للشائعة: يُنشأ بالاقتراح الآلي أول مرة، ويُحدَّث الاقتراح إن تغيّر النص ما لم يحدده الصحفي."""
    p = db.get(ClaimPlace, c.id)
    s = suggest(c.text)
    if p is None:
        p = ClaimPlace(claim_id=c.id, governorate=s["governorate"], topic=s["topic"], auto_governorate=s["governorate"],
                       auto_topic=s["topic"], matched=s["matched"], manual=False, updated_at=utcnow(), governorates=s["governorates"])
        db.add(p)
        db.flush()
    elif (p.auto_governorate, p.auto_topic) != (s["governorate"], s["topic"]) or (not p.manual and p.governorates != s["governorates"]):
        p.auto_governorate, p.auto_topic, p.matched = s["governorate"], s["topic"], s["matched"]
        if not p.manual:
            p.governorate, p.topic, p.governorates = s["governorate"], s["topic"], s["governorates"]
        p.updated_at = utcnow()
    d = dict(p.dims or {})
    auto = suggest_dims(c.text, p.topic, all_governorates(p), _source_kind(db, c))
    if d.get("auto") != auto:
        d["auto"] = auto
        for k, v in auto.items():
            if not (d.get("manual") or {}).get(k):
                d[k] = v
        p.dims = d
    return p


def all_governorates(p: ClaimPlace) -> list[str]:
    """المحافظات التي يُحسب فيها الشائعة: كل ما ذكره (أو ما حدده الصحفي)، وأولها المحافظة الرئيسية."""
    out = [g for g in (p.governorates or []) if g in GOVERNORATES]
    if p.governorate and p.governorate not in out:
        out.insert(0, p.governorate)
    if p.governorate and out and out[0] != p.governorate:
        out.remove(p.governorate)
        out.insert(0, p.governorate)
    return out


def backfill(db: Session, limit: int = 5000) -> int:
    """يقترح مكانًا وموضوعًا لكل شائعة لم يُصنَّف بعد (الأحدث أولًا)."""
    from sqlalchemy import select

    done = set(db.scalars(select(ClaimPlace.claim_id)))
    n = 0
    for c in db.scalars(select(Claim).order_by(Claim.id.desc()).limit(limit)):
        if c.id not in done:
            ensure(db, c)
            n += 1
    return n


def backfill_task(chunk: int = 200, limit: int = 20000) -> None:
    """في الخلفية بعد عرض الخريطة: يحفظ الاقتراحات الناقصة على دفعات صغيرة بجلسة خاصة (لا كتابة آلاف الصفوف داخل طلب القراءة)."""
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError, OperationalError

    from marsad.db import get_db

    db = next(get_db())
    try:
        done = set(db.scalars(select(ClaimPlace.claim_id)))
        todo = [cid for cid in db.scalars(select(Claim.id).order_by(Claim.id.desc()).limit(limit)) if cid not in done]
        for k in range(0, len(todo), chunk):
            try:
                for c in db.scalars(select(Claim).where(Claim.id.in_(todo[k:k + chunk]))):
                    if db.get(ClaimPlace, c.id) is None:
                        ensure(db, c)
                db.commit()
            except (IntegrityError, OperationalError):
                db.rollback()  # طلب آخر حفظها في الأثناء، أو القاعدة مشغولة: تُكمل في المرة القادمة
    finally:
        db.close()


def view(p: ClaimPlace) -> dict:
    d = p.dims or {}
    return {"claim_id": p.claim_id, "governorate": p.governorate, "places": all_governorates(p), "topic": p.topic,
            "dims": {k: d.get(k, "") for k in ("topic", "source", "origin")}, "auto_dims": d.get("auto") or {},
            "auto_governorate": p.auto_governorate,
            "auto_topic": p.auto_topic, "matched": p.matched or {}, "manual": p.manual,
            "updated_at": p.updated_at.isoformat() if p.updated_at else None}


FALSE_VERDICTS = ("مفبرك", "خطأ", "مضلل")
VERDICT_FILTERS = {"false": "الكاذبة والمضللة", "judged": "كل ما صدر حكمه", "all": "كل الشائعات"}


def _latest_labels(db: Session, ids: list[int]) -> dict[int, str]:
    """الحكم المعتمد الأحدث لكل شائعة، باستعلام واحد."""
    from sqlalchemy import select

    from marsad.models.claims import Verdict

    out: dict[int, str] = {}
    for k in range(0, len(ids), 900):
        for cid, label in db.execute(select(Verdict.claim_id, Verdict.label).where(
                Verdict.claim_id.in_(ids[k:k + 900]), Verdict.status == "approved").order_by(Verdict.id)).all():
            out[cid] = label
    return out


def largest_remainder(counts: list[int]) -> list[int]:
    """نسب مئوية صحيحة مجموعها 100 بالضبط (طريقة أكبر الباقي)، فلا تصير 104٪."""
    total = sum(counts)
    if not total:
        return [0 for _ in counts]
    raw = [100 * n / total for n in counts]
    base = [int(x) for x in raw]
    rest = 100 - sum(base)
    for i in sorted(range(len(raw)), key=lambda i: -(raw[i] - base[i]))[:rest]:
        base[i] += 1
    return base


def _rows(db: Session, start, end):
    from sqlalchemy import func, select

    when = func.coalesce(Claim.first_seen_at, Claim.created_at)
    q = select(Claim).where(Claim.status != "dismissed")
    if start is not None:
        q = q.where(when >= start)
    if end is not None:
        q = q.where(when < end)
    return db.scalars(q.order_by(Claim.id.desc()).limit(20000)).all()


def _count(db: Session, rows, topic: str, verdicts: str):
    from sqlalchemy import select

    ids = [c.id for c in rows]
    have = {p.claim_id: p for p in db.scalars(select(ClaimPlace).where(ClaimPlace.claim_id.in_(ids)))} if rows else {}
    labels = _latest_labels(db, ids) if verdicts != "all" and ids else {}
    by_gov: dict[str, list[int]] = {g: [] for g in GOVERNORATES}
    by_topic: dict[str, int] = {t: 0 for t in TOPICS}
    unknown: list[int] = []
    missing = 0
    shown = 0
    for c in rows:
        if verdicts == "false" and labels.get(c.id) not in FALSE_VERDICTS:
            continue
        if verdicts == "judged" and c.id not in labels:
            continue
        p = have.get(c.id)
        if p is not None:
            govs, t = all_governorates(p), p.topic or "أخرى"
        else:  # لم يُحفظ له مكان بعد: الاقتراح يُحسب هنا في الذاكرة، ويُحفظ لاحقًا في الخلفية
            missing += 1
            sg = suggest(c.text)
            govs, t = sg["governorates"], sg["topic"] or "أخرى"
        by_topic[t] = by_topic.get(t, 0) + 1
        if topic and t != topic:
            continue
        shown += 1
        hit = [g for g in govs if g in by_gov]
        for g in hit:  # «معان والعقبة»: يُحسب في المحافظتين
            by_gov[g].append(c.id)
        if not hit:
            unknown.append(c.id)
    return by_gov, by_topic, unknown, missing, shown, labels


def aggregate(db: Session, start=None, end=None, topic: str = "", verdicts: str = "false") -> dict:
    """عدد الشائعات في كل محافظة (بتاريخ أول ظهور، أو تاريخ التسجيل) وفي كل موضوع، مع أرقامها للنقر.
    verdicts: false (الافتراضي: ما حُكم بأنه خطأ أو مفبرك أو مضلل) | judged (كل ما صدر حكمه) | all (كل الشائعات).
    الشائعة التي يذكر أكثر من محافظة يُحسب في كل واحدة منها. ومع فترة محددة: عدد الفترة السابقة بالطول نفسه للمقارنة."""
    if verdicts not in VERDICT_FILTERS:
        verdicts = "false"
    rows = _rows(db, start, end)
    text = {c.id: c.text[:160] for c in rows}
    by_gov, by_topic, unknown, missing, shown, labels = _count(db, rows, topic, verdicts)
    prev = None
    if start is not None and end is not None:
        pr = _rows(db, start - (end - start), start)
        prev = {g: len(v) for g, v in _count(db, pr, topic, verdicts)[0].items()}
    order = list(by_gov.items())
    pcts = largest_remainder([len(v) for _g, v in order] + [len(unknown)])
    govs = []
    for (g, ids), pct in zip(order, pcts):
        row = {"name": g, "n": len(ids), "percent": pct, "ids": ids[:500],
               "claims": [{"id": i, "text": text[i], "label": labels.get(i, "")} for i in ids[:30]]}
        if prev is not None:
            row["prev"] = prev.get(g, 0)
            row["change"] = len(ids) - prev.get(g, 0)
        govs.append(row)
    return {"governorates": govs, "unknown": {"n": len(unknown), "ids": unknown[:500], "percent": pcts[-1]},
            "topics": [{"name": t, "n": n} for t, n in by_topic.items()], "total": shown, "missing": missing,
            "verdicts": verdicts, "verdict_filters": VERDICT_FILTERS, "has_prev": prev is not None}


def monthly(db: Session, start, end) -> dict:
    """التصنيف الشهري المقارن: عدد الشائعات في الفترة حسب الموضوع العام ونوع المصدر والمنشأ، والتقاطع بينها."""
    from collections import Counter

    from sqlalchemy import select

    rows = _rows(db, start, end)
    have = {p.claim_id: p for p in db.scalars(select(ClaimPlace).where(ClaimPlace.claim_id.in_([c.id for c in rows])))} if rows else {}
    labels = _latest_labels(db, [c.id for c in rows]) if rows else {}
    t, s_, o, cross, lab = Counter(), Counter(), Counter(), Counter(), Counter()
    for c in rows:
        p = have.get(c.id)
        d = (p.dims if p is not None else None) or {}
        if not d.get("topic"):
            sg = suggest(c.text)
            d = suggest_dims(c.text, sg["topic"], sg["governorates"])
        t[d["topic"]] += 1
        s_[d["source"]] += 1
        o[d["origin"]] += 1
        cross[(d["topic"], d["source"], d["origin"])] += 1
        lab[labels.get(c.id, "لم يصدر حكم")] += 1
    return {"total": len(rows), "topics": [{"name": k, "n": t.get(k, 0)} for k in DIM_TOPICS],
            "sources": [{"name": k, "n": s_.get(k, 0)} for k in DIM_SOURCES], "origins": [{"name": k, "n": o.get(k, 0)} for k in DIM_ORIGINS],
            "verdicts": [{"name": k, "n": n} for k, n in lab.most_common()],
            "rows": [{"topic": a, "source": b, "origin": c, "n": n} for (a, b, c), n in sorted(cross.items(), key=lambda x: -x[1])]}
