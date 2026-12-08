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
