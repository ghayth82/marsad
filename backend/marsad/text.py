"""أدوات النص العربي: توحيد الكتابة للمقارنة والبحث (الهمزات، التاء المربوطة، التشكيل...)."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

_DIACRITICS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")  # تشكيل وتطويل
_MAP = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي",
                      "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4", "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9"})
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)


def normalize_ar(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "")
    t = _DIACRITICS.sub("", t).translate(_MAP).lower()
    t = _PUNCT.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


# السوابق الملتصقة بالكلمة (بعد التوحيد): الأطول أولًا. «المدارس» و«للمدارس» و«بالمدارس» كلها «مدارس».
_PREFIXES_LONG = ("وبال", "وكال", "ولل", "وال", "بال", "فال", "كال", "لل", "ال")
_PREFIXES_ONE = ("و", "ب", "ل", "ف", "ك")


def strip_prefix(word: str) -> str:
    """يحذف سابقة ملتصقة واحدة (ال، لل، وال، بال، فال، كال، و، ب، ل…) إن بقي بعدها ما يكفي لكلمة."""
    for p in _PREFIXES_LONG:
        if word.startswith(p) and len(word) - len(p) >= 2:
            return word[len(p):]
    for p in _PREFIXES_ONE:  # حرف واحد: فقط إن بقيت أربعة أحرف فأكثر («وزير» تبقى كما هي)
        if word.startswith(p) and len(word) - 1 >= 4:
            return word[1:]
    return word


def search_terms(text: str) -> list[str]:
    """كلمات البحث موحّدة ودون سوابقها: تطابق كل أشكال الكلمة في النص الموحّد (البحث بالاحتواء)."""
    return [strip_prefix(t) for t in normalize_ar(text).split()]


def stem_ar(text: str) -> str:
    """النص الموحّد وكل كلمة دون سابقتها (لفهارس البحث، والاستعلام يمر بالدالة نفسها)."""
    return " ".join(search_terms(text))


# ---------- اللهجات وعائلات الكلمات (المطابقة والبحث) ----------
# كلمات عامية شائعة في رسائل واتساب وتيليغرام ← مقابلها الفصيح، بعد التوحيد (ة←ه، ى←ي). قائمة صغيرة تُوسَّع عند الحاجة.
DIALECT = {
    "بكرا": "غدا", "بكره": "غدا", "باكر": "غدا", "بكرى": "غدا", "بكري": "غدا", "غدوه": "غدا",
    "امبارح": "امس", "مبارح": "امس", "البارحه": "امس", "امبارحه": "امس",
    "هسا": "الان", "هسه": "الان", "هلا": "الان", "هلق": "الان", "دحين": "الان", "الحين": "الان", "دلوقتي": "الان",
    "مش": "ليس", "مو": "ليس", "مب": "ليس", "موش": "ليس",
    "رح": "سوف", "راح": "سوف", "حيصير": "سيصير", "رايح": "سوف",
    "شو": "ماذا", "ايش": "ماذا", "وش": "ماذا", "ايه": "ماذا",
    "هيك": "هكذا", "كتير": "كثير", "منيح": "جيد", "زي": "مثل", "متل": "مثل",
}
# عائلات كلمات تتكرر في الشائعات (الفعل ومصدره وجمعه): كلها تُقرأ بكلمة واحدة في البصمة، ويجد البحث بأي منها الباقي
FAMILIES = [
    ("تعطيل", "تعطل تعطيل معطل معطله عطله عطل تعطيله يعطل تعطلت عطلات"),
    ("رفع", "رفع ارتفاع يرتفع ترتفع ترفع يرفع مرتفع ارتفعت رفعت"),
    ("خفض", "خفض انخفاض ينخفض تنخفض تخفض يخفض تخفيض انخفضت"),
    ("وفاه", "وفاه توفي توفيت مات ماتت موت متوفي وفيات الوفاه"),
    ("قطع", "قطع انقطاع يقطع تقطع مقطوع مقطوعه انقطعت قطعت ستقطع"),
    ("اغلاق", "اغلاق اغلق اغلقت مغلق مغلقه يغلق تغلق"),
    ("مدرسه", "مدرسه مدارس المدرسه"),
    ("مستشفي", "مستشفي مستشفيات"),
    ("وزير", "وزير وزراء"),
    ("وزاره", "وزاره وزارات"),
    ("جامعه", "جامعه جامعات"),
    ("طالب", "طالب طلاب طلبه"),
    ("دواء", "دواء ادويه"),
    ("سعر", "سعر اسعار"),
    ("شركه", "شركه شركات"),
    ("مواطن", "مواطن مواطنين مواطنون"),
    ("منطقه", "منطقه مناطق"),
    ("مدينه", "مدينه مدن"),
    ("حي", "حي احياء"),
    ("راتب", "راتب رواتب"),
]
_CANON = {}
_FAMILY = {}
for _head, _words in FAMILIES:
    _ws = _words.split()
    for _w in _ws:
        _CANON[_w] = _head
    _FAMILY[_head] = sorted(set(_ws), key=len, reverse=True)


def canon_word(word: str) -> str:
    """كلمة موحّدة ← شكلها القياسي: العامية بمقابلها («بكرا» ← «غدا») وأفراد العائلة برأسها («تعطل» ← «تعطيل»).
    تجرب الكلمة كما هي ثم دون سابقتها («بالمدارس» ← «مدارس» ← «مدرسه»). غير المعروفة تبقى كما هي."""
    for w in (word, strip_prefix(word)):
        if w in DIALECT:
            return DIALECT[w]
        if w in _CANON:
            return _CANON[w]
    return word


def dialect_norm(text: str) -> str:
    """النص موحّدًا وكل كلمة بشكلها القياسي: يُطابق «تعطل الدوام بالمدارس بكرا» بـ«تعطيل الدوام في المدارس غدا»."""
    out = []
    for w in normalize_ar(text).split():
        c = canon_word(w)
        out.append(c if c != w else strip_prefix(w))
    return " ".join(out)


def term_variants(term: str) -> list[str]:
    """أشكال كلمة البحث (موحّدة ودون سابقة) التي يكفي أن يحتوي النص أحدها: الكلمة، وجذعها دون لاحقة التأنيث أو الجمع
    («مدرسه» ← «مدرس»)، وأفراد عائلتها («مدارس»، «تعطل» ← «تعطيل، معطل…»)، ومقابلها العامي أو الفصيح."""
    out = [term]
    c = canon_word(term)
    if c in _FAMILY:
        out += _FAMILY[c]
    elif c != term:
        out.append(c)
    out += [k for k, v in DIALECT.items() if v == c and len(k) >= 3]
    for suf in ("ات", "ه", "ون", "ين"):
        if term.endswith(suf) and len(term) - len(suf) >= 3:
            out.append(term[: -len(suf)])
            break
    seen: list[str] = []
    for v in out:
        if v and v not in seen:
            seen.append(v)
    return seen


def similar(a: str, b: str) -> float:
    return SequenceMatcher(None, normalize_ar(a), normalize_ar(b)).ratio()


_CTRL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\u202a-\u202e\u2066-\u2069]")  # ومحارف قلب الاتجاه (انتحال)
_URL = re.compile(r"(?:https?://|www\.)\S+", re.I)
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\U0001F1E6-\U0001F1FF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D\u20E3]")


def public_text(text: str) -> str:
    """نص ادّعاء يُنشر للجمهور (النشرة وبطاقة النتيجة): دون روابط ورموز تعبيرية ومحارف اتجاه، بمسافات مفردة."""
    t = _CTRL.sub("", str(text or ""))
    t = _EMOJI.sub(" ", _URL.sub(" ", t))
    t = re.sub(r"\s+([،,.:؛!؟])", r"\1", " ".join(t.split()))
    return t.strip(" -–—:،")


def clean_input(text, multiline: bool = False) -> str:
    """نص أدخله المستخدم أو جاء من ملف: دون محارف التحكم (NUL وأخواتها) وأنصاف الأزواج المنفردة، ودون فراغ زائد في طرفيه.
    multiline=False: سطر واحد (اسم، عنوان) بمسافات مفردة."""
    t = _CTRL.sub("", str(text or ""))
    if not multiline:
        return " ".join(t.split())
    return t.strip()
