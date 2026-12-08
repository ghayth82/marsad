"""تجهيل حالة حقيقية قبل أن تصير تمرينًا: الأسماء (أشخاص وجهات)، الهواتف، البريد، الحسابات، والروابط.

القواعد محلية (دون محرك ولا اتصال)، فقد يفوتها اسم: لذلك لا يُنشر التمرين قبل أن يراجعه المدرّس.
لا يُحفظ أي اسم أصلي مع التمرين؛ يُحفظ عدد ما جُهّل من كل نوع فقط.
"""

from __future__ import annotations

import re

from marsad.analysis.core import ORG, extract_entities, prep_text
from marsad.text import normalize_ar

LETTERS = ["أ", "ب", "ج", "د", "هـ", "و", "ز", "ح", "ط", "ي", "ك", "ل", "م", "ن", "س", "ع", "ف", "ص", "ق", "ر"]
PLACEHOLDER = {"person": "الشخص", "org": "الجهة", "role": "المسؤول"}

_DIGIT = "[0-9٠-٩۰-۹]"
# هاتف: ‎+962 7 9123 4567 / 0791234567 / ٠٧٩١٢٣٤٥٦٧ — سبعة أرقام فأكثر مع مسافات أو شرطات أو أقواس
PHONE = re.compile(rf"(?<![\w.])(?:\+|00)?(?:{_DIGIT}[\s\-–()]{{0,2}}){{8,15}}{_DIGIT}(?![\w.])")
_PHONE_START = re.compile("^(?:\\+|00|[0\u0660\u06F0]|962|\u0669\u0666\u0662)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
URL = re.compile(r"(?:https?://|www\.)\S+?(?=[.,،؛:!؟?)»\]]*(?:\s|$))", re.I)
HANDLE = re.compile(r"(?<![\w@])@[A-Za-z0-9_.؀-ۿ]{2,40}")
_AR = "\u0621-\u064A"
_ROLES = set(normalize_ar("وزير وزيرة رئيس رئيسة مدير مديرة محافظ أمين امين الناطق المتحدث سفير قائد").split())


def _is_phone(s: str) -> bool:
    """تسعة أرقام فأكثر تبدأ بـ + أو 00 أو 0 أو 962؛ فلا يُحذف عام («2019-2020») ولا مبلغ."""
    return sum(c.isdigit() for c in s) >= 9 and bool(_PHONE_START.match(s.strip()))


def _label(kind: str, n: int) -> str:
    letter = LETTERS[n] if n < len(LETTERS) else str(n + 1)
    return f"«{PLACEHOLDER[kind]} ({letter})»"


def _name_pattern(name: str) -> re.Pattern:
    """الكلمات بمسافة أو أكثر، وقد يلتصق بها حرف عطف أو جر: «والخرابشة»، «للخرابشة»، «لوزارة»، «وسامي».
    المجموعة الأولى ما قبل الاسم ويُحفظ (البادئة)، فيصير «للخرابشة» ← «ل«الشخص (أ)»»."""
    words = [re.escape(w) for w in name.split()]
    if name.startswith("ال") and len(name) > 3:
        head = rf"((?:[وفبك])?(?:ال|لل))" + words[0][2:]
    else:
        head = rf"((?:[وفبلك]){{0,2}})" + words[0]
    return re.compile(rf"(?<![{_AR}])" + r"\s+".join([head, *words[1:]]) + rf"(?![{_AR}])")


def _keep(prefix: str) -> str:
    if prefix.endswith("لل"):
        return prefix[:-2] + "ل"
    if prefix.endswith("ال"):
        return prefix[:-2]
    return prefix


def collect_names(texts: list[str], extra: list[tuple[str, str]] = ()) -> list[tuple[str, str]]:
    """(النوع، الاسم) من القواعد ومن المعروف سلفًا (المتحدث، الكيانات المرتبطة). الأطول أولًا."""
    found: dict[str, tuple[str, str]] = {}
    for kind, name in extra:
        name = prep_text(name).strip()
        if len(normalize_ar(name)) > 2 and kind in PLACEHOLDER:
            found.setdefault(normalize_ar(name), (kind, name))
    for t in texts:
        # «ووزارة الطاقة»، «لشركة الأفق»: القواعد لا ترى الجهة الملتصقة بحرف، فيُفصل للبحث فقط
        t = re.sub(rf"(?<![{_AR}])([وفبل])(?={ORG})", r"\1 ", prep_text(t or ""))
        for e in extract_entities(t):
            if e["kind"] in ("person", "org"):
                kind = "role" if e["kind"] == "person" and normalize_ar(e["name"].split()[0]) in _ROLES else e["kind"]
                found.setdefault(normalize_ar(e["name"]), (kind, e["name"]))
    # اسم العائلة وحده («الخرابشة») يُذكر كثيرًا بعد الاسم الكامل
    for kind, name in list(found.values()):
        parts = name.split()
        if (kind == "person" and len(parts) >= 2 and parts[-1].startswith("ال") and len(parts[-1]) > 4
                and normalize_ar(parts[0]) not in _ROLES):  # «وزير الطاقة» منصب، و«الطاقة» ليست اسم عائلة
            found.setdefault(normalize_ar(parts[-1]), (kind, parts[-1]))
    return sorted(found.values(), key=lambda x: -len(x[1]))


class Anonymizer:
    """يحفظ لكل اسم بديلًا واحدًا في كل نصوص الحالة، فيبقى «الشخص (أ)» الشخص نفسه في المادة والحل."""

    def __init__(self, names: list[tuple[str, str]]):
        self.names = names
        self.map: dict[str, str] = {}
        self.counts = {"person": 0, "org": 0, "phone": 0, "email": 0, "handle": 0, "link": 0}
        self._handles: dict[str, str] = {}

    def _for(self, kind: str, name: str) -> str:
        key = normalize_ar(name)
        if key not in self.map:
            # اسم العائلة وحده يأخذ بديل صاحبه إن سبق
            owner = next((v for k, v in self.map.items() if k.endswith(" " + key)), None)
            if owner:
                self.map[key] = owner
            else:
                used = {v for v in self.map.values() if v.startswith(f"«{PLACEHOLDER[kind]}")}
                self.map[key] = _label(kind, len(used))
                self.counts["person" if kind == "role" else kind] += 1
        return self.map[key]

    def __call__(self, text: str) -> str:
        if not text:
            return ""
        t = prep_text(text)
        t = URL.sub(lambda m: self._count("link", "[رابط محذوف]"), t)
        t = EMAIL.sub(lambda m: self._count("email", "[بريد محذوف]"), t)
        t = HANDLE.sub(lambda m: self._handle(m.group(0)), t)
        t = PHONE.sub(lambda m: self._count("phone", "[رقم هاتف محذوف]") if _is_phone(m.group(0)) else m.group(0), t)
        for kind, name in self.names:
            pat = _name_pattern(name)
            if pat.search(t):
                rep = self._for(kind, name)
                t = pat.sub(lambda m, rep=rep: _keep(m.group(1)) + rep, t)
        return t

    def _count(self, kind: str, rep: str) -> str:
        self.counts[kind] += 1
        return rep

    def _handle(self, h: str) -> str:
        if h not in self._handles:
            self._handles[h] = f"@حساب_{len(self._handles) + 1}"
            self.counts["handle"] += 1
        return self._handles[h]


def summary_ar(counts: dict) -> str:
    names = {"person": "اسم شخص", "org": "اسم جهة", "phone": "رقم هاتف", "email": "بريد", "handle": "حساب", "link": "رابط"}
    parts = [f"{names[k]}: {v}" for k, v in counts.items() if v]
    return "، ".join(parts) if parts else "لم يُعثر على أسماء أو أرقام لتجهيلها"
