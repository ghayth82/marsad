"""جداول الحركات كما يكتبها الناس: التواريخ والمبالغ والعملات.

- التاريخ: 2026/03/15، 15-04-2026، 15/4/2026، ISO (مع الوقت أو دونه)، رقم تسلسلي من Excel، أسماء الأشهر
  الشامية (كانون الثاني… حزيران…) والمصرية (يناير…)، والشهر وحده («حزيران 2026») بدقة الشهر.
- المبلغ: أرقام هندية (١٢٣)، فواصل عربية (٬ للآلاف و٫ للكسور)، 1,234.50 و1.234,50 و1.234.567 و12,5.
- العملة: دينار/JOD/د.أ/دينار أردني ← JOD ويُعرض «د.أ»، دولار/USD/$ ← USD، وهكذا.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta

from marsad.text import _DIACRITICS, _MAP


def normalize_ar(t: str) -> str:
    """توحيد الحروف والأرقام مع إبقاء الترقيم (/ - . ,) الذي تحتاجه التواريخ والمبالغ والعملات."""
    t = _DIACRITICS.sub("", unicodedata.normalize("NFKC", t or "")).translate(_MAP).lower()
    return re.sub(r"\s+", " ", t).strip()


_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

LEVANT = ["كانون الثاني", "شباط", "آذار", "نيسان", "أيار", "حزيران", "تموز", "آب", "أيلول", "تشرين الأول", "تشرين الثاني", "كانون الأول"]
EGYPT = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
_EXTRA = {"ابريل": 4, "إبريل": 4, "اغسطس": 8, "أغسطس": 8, "اكتوبر": 10, "يوليه": 7, "يونيه": 6, "فبرایر": 2,
          "كانون ثاني": 1, "تشرين اول": 10, "تشرين ثاني": 11, "كانون اول": 12, "كانون 2": 1, "كانون 1": 12, "تشرين 1": 10, "تشرين 2": 11}
_EN = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
MONTHS: dict[str, int] = {}
for _names in (LEVANT, EGYPT):
    for _i, _m in enumerate(_names, 1):
        MONTHS[normalize_ar(_m)] = _i
for _m, _i in _EXTRA.items():
    MONTHS[normalize_ar(_m)] = _i
for _i, _m in enumerate(_EN, 1):
    MONTHS[_m] = _i
    MONTHS[_m[:3]] = _i
MONTH_NAME = {i: m for i, m in enumerate(LEVANT, 1)}  # العرض: الأسماء الشامية كما في البرنامج

_MRE = "|".join(re.escape(m) for m in sorted(MONTHS, key=len, reverse=True))
_SEP = r"\s*[/\-.\\]\s*"
_RES = [
    ("ymd", re.compile(rf"(?<!\d)(\d{{4}}){_SEP}(\d{{1,2}}){_SEP}(\d{{1,2}})(?!\d)")),
    ("dmy", re.compile(rf"(?<!\d)(\d{{1,2}}){_SEP}(\d{{1,2}}){_SEP}(\d{{4}})(?!\d)")),
    ("dny", re.compile(rf"(?<!\d)(\d{{1,2}})\s*(?:من\s+)?(?:شهر\s+)?({_MRE})\s*[,،]?\s*(\d{{4}})(?!\d)")),
    ("ndy", re.compile(rf"({_MRE})\s+(\d{{1,2}})\s*[,،]\s*(\d{{4}})(?!\d)")),
    ("ny", re.compile(rf"(?:شهر\s+)?({_MRE})\s*[,،/\-]?\s*(\d{{4}})(?!\d)")),
    ("ym", re.compile(rf"(?<!\d)(\d{{4}})[/\-](\d{{1,2}})(?![\d/\-])")),
]
EXCEL_EPOCH = date(1899, 12, 30)


def _prep(v) -> str:
    t = unicodedata.normalize("NFKC", str(v or "")).translate(_DIGITS)
    return normalize_ar(t) if re.search(r"[؀-ۿ]", t) else t.strip().lower()


def parse_date(v, *, serial: bool = True) -> tuple[str | None, str | None]:
    """(تاريخ ISO، الدقة «day» أو «month») أو (None, None). الشهر وحده يُحفظ في أول يومه بدقة «month»."""
    if v is None or v == "":
        return None, None
    if isinstance(v, datetime):
        return v.date().isoformat(), "day"
    if isinstance(v, date):
        return v.isoformat(), "day"
    if serial and isinstance(v, (int, float)) and not isinstance(v, bool):
        if 20000 <= v <= 80000:  # رقم تسلسلي من Excel (1954–2119)
            return (EXCEL_EPOCH + timedelta(days=int(v))).isoformat(), "day"
        return None, None
    raw = str(v).strip()
    if serial and re.fullmatch(r"\d{5}(\.\d+)?", raw.translate(_DIGITS)):
        return parse_date(float(raw.translate(_DIGITS)), serial=True)
    try:  # ISO بالوقت أو دونه
        iso = raw.translate(_DIGITS).replace("Z", "+00:00")
        if re.match(r"\d{4}-\d{2}-\d{2}", iso):
            return datetime.fromisoformat(iso[:19] if "T" in iso or " " in iso[:11] else iso[:10]).date().isoformat(), "day"
    except ValueError:
        pass
    t = _prep(raw)
    for kind, rx in _RES:
        m = rx.search(t)
        if not m:
            continue
        try:
            if kind == "ymd":
                y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            elif kind == "dmy":
                d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
                if mo > 12 >= d:  # 4/15/2026 بالترتيب الأمريكي
                    d, mo = mo, d
            elif kind == "dny":
                d, mo, y = int(m.group(1)), MONTHS[m.group(2)], int(m.group(3))
            elif kind == "ndy":
                mo, d, y = MONTHS[m.group(1)], int(m.group(2)), int(m.group(3))
            elif kind == "ny":
                return date(int(m.group(2)), MONTHS[m.group(1)], 1).isoformat(), "month"
            else:
                return date(int(m.group(1)), int(m.group(2)), 1).isoformat(), "month"
            return date(y, mo, d).isoformat(), "day"
        except (ValueError, KeyError):
            return None, None
    return None, None


def date_label(iso: str | None, precision: str | None = "day") -> str:
    """«15/3/2026»، أو «حزيران 2026» للشهر وحده."""
    if not iso:
        return ""
    y, m, d = (int(x) for x in iso[:10].split("-"))
    return f"{MONTH_NAME[m]} {y}" if precision == "month" else f"{d}/{m}/{y}"


# ---------- العملات ----------

# الرمز ← (ما يُعرض في الجداول، الكلمة في الجمل)
CURRENCY = {
    "JOD": ("د.أ", "دينار"), "USD": ("دولار", "دولار"), "EUR": ("يورو", "يورو"), "SAR": ("ر.س", "ريال سعودي"),
    "AED": ("د.إ", "درهم"), "EGP": ("ج.م", "جنيه مصري"), "ILS": ("شيكل", "شيكل"), "GBP": ("جنيه إسترليني", "جنيه إسترليني"),
    "KWD": ("د.ك", "دينار كويتي"), "IQD": ("د.ع", "دينار عراقي"), "QAR": ("ر.ق", "ريال قطري"), "SYP": ("ل.س", "ليرة سورية"),
    "LBP": ("ل.ل", "ليرة لبنانية"), "TRY": ("ليرة تركية", "ليرة تركية"), "BHD": ("د.ب", "دينار بحريني"), "OMR": ("ر.ع", "ريال عماني"),
}
_ALIASES = {
    "JOD": ["jod", "jd", "د.أ", "د. أ", "د.ا", "دينار", "دينار اردني", "دنانير", "دينارا", "دينار أردني", "دنانير اردنية"],
    "USD": ["usd", "us$", "$", "دولار", "دولار امريكي", "دولار أمريكي", "دولارات", "دولارا"],
    "EUR": ["eur", "€", "يورو"],
    "SAR": ["sar", "ر.س", "ريال", "ريال سعودي", "ريالات"],
    "AED": ["aed", "درهم", "درهم اماراتي", "دراهم"],  # «د.إ» تتوحّد مع «د.أ» بعد توحيد الهمزات، فالأردني أولى
    "EGP": ["egp", "ج.م", "جنيه", "جنيه مصري", "جنيهات"],
    "ILS": ["ils", "nis", "₪", "شيكل", "شيقل", "شيكل جديد"],
    "GBP": ["gbp", "£", "جنيه استرليني", "جنيه إسترليني"],
    "KWD": ["kwd", "د.ك", "دينار كويتي"], "IQD": ["iqd", "د.ع", "دينار عراقي"], "QAR": ["qar", "ر.ق", "ريال قطري"],
    "SYP": ["syp", "ل.س", "ليرة سورية"], "LBP": ["lbp", "ل.ل", "ليرة لبنانية"], "TRY": ["try", "ليرة تركية"],
    "BHD": ["bhd", "د.ب", "دينار بحريني"], "OMR": ["omr", "ر.ع", "ريال عماني"],
}


def _ckey(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").strip().lower()
    return normalize_ar(s) if re.search(r"[؀-ۿ]", s) else s


_CUR = {_ckey(a): code for code, al in _ALIASES.items() for a in al}
_CUR.update({_ckey(code): code for code in CURRENCY})
for _k, _v in CURRENCY.items():
    _CUR.setdefault(_ckey(_v[0]), _k)
# بحث داخل نص الخلية: الأطول أولًا («دينار كويتي» قبل «دينار»)
_CUR_IN = sorted(((a, c) for a, c in _CUR.items() if len(a) > 1 or a in "$€£₪"), key=lambda x: -len(x[0]))


def currency(text) -> tuple[str, str]:
    """(الرمز، ما يُعرض). عملة غير معروفة: («»، النص كما هو)."""
    t = str(text or "").strip()
    if not t:
        return "", ""
    code = _CUR.get(_ckey(t))
    if code:
        return code, CURRENCY[code][0]
    return "", t[:20]


def find_currency(text: str) -> str:
    """رمز العملة المذكورة داخل نص (مثل «5,000 دينار» أو «$1,200»)، أو «»."""
    k = _ckey(text)
    padded = f" {k} "
    for alias, code in _CUR_IN:
        if alias in "$€£₪" and alias in k:
            return code
        if re.search(rf"(?<![\w]){re.escape(alias)}(?![\w])", padded):
            return code
    return ""


def currency_label(code_or_text: str) -> str:
    code, label = currency(code_or_text)
    return label


def currency_word(code_or_text: str) -> str:
    """الكلمة في الجملة: «2,400,000 دينار» لا «2,400,000 د.أ»."""
    code, label = currency(code_or_text)
    return CURRENCY[code][1] if code else label


# ---------- المبالغ ----------

MULT = {"مليون": 1e6, "ملايين": 1e6, "مليار": 1e9, "الف": 1e3, "آلاف": 1e3, "الاف": 1e3, "ألف": 1e3, "k": 1e3, "m": 1e6}
_NUM = re.compile(r"[-−]?\d[\d.,'\s]*\d|[-−]?\d")


def _number(s: str) -> float | None:
    s = s.replace("−", "-").replace(" ", "").replace("'", "")
    neg = s.startswith("-")
    s = s.lstrip("-")
    dots, commas = s.count("."), s.count(",")
    if dots and commas:  # الأخير هو الفاصلة العشرية
        dec = "." if s.rfind(".") > s.rfind(",") else ","
        th = "," if dec == "." else "."
        s = s.replace(th, "").replace(dec, ".")
    elif commas:
        parts = s.split(",")
        if commas > 1 or (len(parts[-1]) == 3 and parts[0] != "0"):
            s = s.replace(",", "")  # 1,234 أو 1,234,567
        else:
            s = s.replace(",", ".")  # 12,5
    elif dots > 1:
        s = s.replace(".", "")  # 1.234.567
    # نقطة واحدة: فاصلة عشرية دائمًا («5.000 دينار» خمسة دنانير بالفلوس، لا خمسة آلاف)
    try:
        x = float(s)
    except ValueError:
        return None
    return -x if neg else x


def parse_amount(v) -> tuple[float | None, str]:
    """(المبلغ، رمز العملة إن كُتبت في الخلية نفسها)."""
    if v is None or v == "":
        return None, ""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v), ""
    t = unicodedata.normalize("NFKC", str(v)).translate(_DIGITS)
    t = t.replace("٬", ",").replace("٫", ".").replace("،", ",").replace("٬", ",").replace("٫", ".")
    t = t.replace("‏", "").replace("‎", "").replace("\xa0", " ")
    cur = find_currency(t)
    m = _NUM.search(t)
    if not m:
        return None, cur
    x = _number(m.group(0).strip())
    if x is None:
        return None, cur
    if t[:m.start()].strip().startswith("(") and t[m.end():].strip().startswith(")"):
        x = -x  # (500) بمعنى سالب في الجداول المحاسبية
    rest = _ckey(t[m.end():]).split()
    mult = next((MULT[w] for w in rest[:1] if w in MULT), 1)
    return x * mult, cur
