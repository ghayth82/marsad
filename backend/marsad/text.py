"""أدوات النص العربي: توحيد الكتابة للمقارنة والبحث (الهمزات، التاء المربوطة، التشكيل...)."""

from __future__ import annotations

import json
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

_DIACRITICS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")  # تشكيل وتطويل
_MAP = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي",
                      "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4", "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9"})
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
# محارف لا تُرى (عرض صفري، اتجاه، شرطة لينة): تُحذف ولا تصير مسافة، فلا تنقسم الكلمة («ا\u200bلحكومة» = «الحكومة»)
_INVISIBLE = re.compile("[\u00ad\u061c\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")
# حروف فارسية وأردية تكتبها لوحات المفاتيح الفارسية أو اللهجات (الخليجية والعراقية) ← مقابلها العربي، وأرقام فارسية
_FA_MAP = str.maketrans({"ی": "ي", "ي": "ي", "ک": "ك", "ھ": "ه", "ہ": "ه", "ۀ": "ه", "ە": "ه", "ڤ": "ف", "پ": "ب",
                         "گ": "ق", "چ": "ك", "ژ": "ز",
                         "۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4", "۵": "5", "۶": "6", "۷": "7", "۸": "8", "۹": "9"})


def normalize_ar(text: str) -> str:
    """الموحِّد العربي الوحيد في البرنامج (المطابقة والبحث والحملات والتواريخ النسبية وفحص الأجدر بالتحقق):
    يحذف التشكيل والتطويل والمحارف غير المرئية، ويوحّد الهمزات والتاء المربوطة والألف المقصورة والحروف الفارسية
    والأرقام الهندية والفارسية، ويحوّل الترقيم إلى مسافات."""
    t = unicodedata.normalize("NFKC", _INVISIBLE.sub("", text or ""))
    t = _DIACRITICS.sub("", t).translate(_FA_MAP).translate(_MAP).lower()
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
# قاموس العامية الوحيد في البرنامج: marsad/lexicon/dialect.json (كلمة عامية ← مقابلها الفصيح ومنطقتها)، تقرؤه المطابقة
# والبحث والحملات والأجدر بالتحقق والمواضيع، ويضيف إليه المدير كلمات من «جودة التحليل العربي» (add_dialect_words).
_LEX_FILE = Path(__file__).resolve().parent / "lexicon" / "dialect.json"
DIALECT: dict[str, str] = {}
DIALECT_REGION: dict[str, list[str]] = {}


def _load_lexicon() -> None:
    try:
        doc = json.loads(_LEX_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        doc = {"words": {}}
    for k, v in (doc.get("words") or {}).items():
        add_dialect_word(k, v.get("msa", ""), v.get("regions") or [])


def add_dialect_word(word: str, msa: str, regions: list[str] | None = None) -> bool:
    """يضيف كلمة عامية إلى القاموس في الذاكرة (بعد التوحيد). msa فارغ: كلمة حشو تُهمل في المطابقة («ترا»)."""
    k = normalize_ar(word)
    if not k or " " in k:
        return False
    DIALECT[k] = normalize_ar(msa)
    DIALECT_REGION[k] = sorted(set(DIALECT_REGION.get(k, [])) | set(regions or []))
    return True


# عائلات كلمات تتكرر في الشائعات (الفعل ومصدره وجمعه): كلها تُقرأ بكلمة واحدة في البصمة، ويجد البحث بأي منها الباقي
FAMILIES = [
    ("تعطيل", "تعطل تعطيل معطل معطله عطله عطل تعطيله يعطل تعطلت عطلات"),
    ("رفع", "رفع ارتفاع يرتفع ترتفع ترفع يرفع مرتفع ارتفعت رفعت"),
    ("خفض", "خفض انخفاض ينخفض تنخفض تخفض يخفض تخفيض انخفضت"),
    ("وفاه", "وفاه توفي توفيت مات ماتت موت متوفي وفيات الوفاه"),
    ("قطع", "قطع انقطاع يقطع تقطع مقطوع مقطوعه انقطعت قطعت ستقطع ينقطع تنقطع"),
    ("اغلاق", "اغلاق اغلق اغلقت مغلق مغلقه يغلق تغلق سكر يسكر تسكر مسكر مسكره سكرت سكروا تسكير اقفال قفل"),
    ("الغاء", "الغاء الغي الغيت يلغي تلغي ملغي ملغاه اتلغي اتلغت الغوا"),
    ("منع", "منع يمنع تمنع ممنوع ممنوعه منعت حظر يحظر تحظر محظور"),
    ("صرف", "صرف صرفت يصرف تصرف صرفوا صرفها"),
    ("انهيار", "انهيار انهار انهارت ينهار تنهار"),
    ("فتح", "فتح يفتح تفتح فتحت افتتاح افتتح"),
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


def _morph(word: str) -> list[str]:
    """أشكال الفعل العامي دون سوابقه ولواحقه الخفيفة: «بيمنع» ← «يمنع»، «هتقطع» ← «تقطع»، «يقطعوا» ← «يقطع»."""
    out = []
    w = word
    if len(w) >= 4 and w[0] in "بحه" and w[1] in "يتنا":
        w = w[1:]
        out.append(w)
    for suf in ("وا", "و"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            out.append(w[: -len(suf)])
            break
    return out


def canon_word(word: str) -> str:
    """كلمة موحّدة ← شكلها القياسي: العامية بمقابلها («بكرا» ← «غدا») وأفراد العائلة برأسها («تعطل» ← «تعطيل»).
    تجرب الكلمة كما هي ثم دون سابقتها («بالمدارس» ← «مدارس» ← «مدرسه»)، ثم الفعل العامي دون سوابقه («بيقطعوا» ← «قطع»).
    غير المعروفة تبقى كما هي، وكلمة الحشو («ترا») تصير فارغة."""
    for w in (word, strip_prefix(word)):
        if w in DIALECT:
            return _CANON.get(DIALECT[w], DIALECT[w])
        if w in _CANON:
            return _CANON[w]
    for w in _morph(word):
        if w in _CANON:
            return _CANON[w]
        if w in DIALECT and DIALECT[w]:
            return DIALECT[w]
    return word


def dialect_norm(text: str) -> str:
    """النص موحّدًا وكل كلمة بشكلها القياسي: يُطابق «تعطل الدوام بالمدارس بكرا» بـ«تعطيل الدوام في المدارس غدا»."""
    out = []
    for w in normalize_ar(text).split():
        c = canon_word(w)
        if c:
            out.append(strip_prefix(c))
    return " ".join(out)


DIALECT_TAGS = ("فصحى", "شامية", "خليجية", "مصرية", "عربيزي", "مختلطة")


def dialect_tag(text: str) -> str:
    """تقدير شفاف لنوع العربية من عدّ الكلمات العامية بمناطقها: فصحى / شامية / خليجية / مصرية / عربيزي / مختلطة."""
    if is_arabizi(text):
        return "عربيزي"
    counts: dict[str, int] = {}
    for w in normalize_ar(text).split():
        for k in (w, strip_prefix(w)):
            regs = DIALECT_REGION.get(k)
            if regs:
                for r in regs:
                    counts[r] = counts.get(r, 0) + (1.0 / len(regs))
                break
    if not counts or sum(counts.values()) < 1:
        return "فصحى"
    best = sorted(counts.items(), key=lambda kv: -kv[1])
    if len(best) > 1 and best[1][1] >= best[0][1] * 0.75 and best[1][1] >= 1:
        return "مختلطة"
    return best[0][0]


_LATIN_TOK = re.compile(r"[A-Za-z0-9']+")


def is_arabizi(text: str) -> bool:
    """عربيزي: كلمات لاتينية فيها أرقام الحروف العربية (2 3 5 6 7 8 9) في 15% منها فأكثر، أو كلمات عربيزي شائعة،
    وأغلب الحروف لاتينية."""
    t = text or ""
    latin = sum(ch.isascii() and ch.isalpha() for ch in t)
    arabic = sum("\u0600" <= ch <= "\u06ff" for ch in t)
    if latin < 8 or latin < arabic:
        return False
    toks = [x for x in _LATIN_TOK.findall(t) if any(c.isalpha() for c in x)]
    if len(toks) < 3:
        return False
    digit = sum(1 for x in toks if re.search(r"[a-z][2356789]|[2356789][a-z]", x, re.I))
    common = sum(1 for x in toks if x.lower() in _ARABIZI_WORDS)
    return digit / len(toks) >= 0.15 or common / len(toks) >= 0.3


_ARABIZI_WORDS = {"bokra", "bukra", "el", "al", "fi", "fe", "ma", "mish", "msh", "shu", "sho", "lesh", "leh", "wen", "ya", "w",
                  "3ashan", "3shan", "lal", "lel", "3al", "3ala", "inno", "enno", "kaman", "hay", "hada", "had", "ana", "enta",
                  "yalla", "inshallah", "wallah", "wallahi", "habibi", "mafi", "fish", "mesh", "eh", "ezay", "keda"}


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


_load_lexicon()
