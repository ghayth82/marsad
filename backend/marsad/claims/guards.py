"""«شبيهة لكن تختلف»: فحوص تناقض قبل أن تُعرض شائعتان على أنهما الشائعة نفسها، وكشف النفي.

نموذج المطابقة (الحروف أو البصمة أو المعنى) يضع «الحكومة تخفض سعر البنزين» قرب «ترفع سعر الخبز»، و«فئة 50» قرب «فئة 20».
قبل «مشابهة» أو تنبيه العودة تُفحص ثلاثة أشياء، وإن اختلف أحدها تبقى المطابقة ظاهرة بعلامة «شبيهة لكن تختلف في: …»
ولا تُحذف؛ الصحفي يقرر.
"""

from __future__ import annotations

import re

from marsad.text import canon_word, normalize_ar

DIFF_AR = {"number": "الرقم", "direction": "الاتجاه", "governorate": "المحافظة"}

# عائلات اتجاه متعاكسة: (رأس العائلة أو كلمة موحّدة) ← القطب
_UP = {"رفع", "زياده", "زاد", "يزيد", "تزيد", "غلي", "يغلي", "تغلي", "غلاء", "ارتفع", "صعود", "قفز"}
_DOWN = {"خفض", "تخفيض", "نزول", "نزل", "ينزل", "تنزل", "رخص", "يرخص", "هبط", "هبوط", "تراجع"}
_OPEN = {"فتح", "افتتاح", "استئناف", "استيناف", "عوده", "اعاده فتح"}
_CLOSE = {"اغلاق", "قطع", "تعطيل", "الغاء", "منع", "تعليق", "ايقاف", "وقف"}
_NORMAL = {"اعتيادي", "اعتياديا", "كالمعتاد", "منتظم", "طبيعي"}


def _poles(n: str) -> set[str]:
    out = set()
    for w in n.split():
        c = canon_word(w)
        for pole, words in (("up", _UP), ("down", _DOWN), ("open", _OPEN), ("close", _CLOSE), ("normal", _NORMAL)):
            if c in words or w in words:
                out.add(pole)
    return out


_OPPOSITE = [("up", "down"), ("open", "close"), ("close", "normal")]
_NUM = re.compile(r"\d+(?:[.,]\d+)?")
_NUM_WORDS = {"عشرين": "20", "العشرين": "20", "خمسين": "50", "الخمسين": "50", "عشره": "10", "العشره": "10", "مئه": "100", "ميه": "100",
              "نص": "0.5", "نصف": "0.5"}


def numbers(text: str) -> set[str]:
    n = normalize_ar(text or "")
    out = {x.replace(",", ".").lstrip("0") or "0" for x in _NUM.findall(n)}
    for w in n.split():
        w2 = w[2:] if w.startswith("ال") else w
        if w in _NUM_WORDS or w2 in _NUM_WORDS:
            out.add(_NUM_WORDS.get(w) or _NUM_WORDS[w2])
    return out


def differences(a: str, b: str) -> list[str]:
    """[«number» | «direction» | «governorate»]: ما يختلف بين نصين متشابهين.
    - الرقم: في كليهما أرقام ولا رقم مشترك.
    - الاتجاه: رفع ↔ خفض، فتح ↔ إغلاق، تعطيل ↔ دوام اعتيادي.
    - المحافظة: كلاهما يذكر محافظات ولا محافظة مشتركة."""
    from marsad.observatory.places import governorates

    na, nb = normalize_ar(a or ""), normalize_ar(b or "")
    out = []
    xa, xb = numbers(na), numbers(nb)
    if xa and xb and not (xa & xb):
        out.append("number")
    pa, pb = _poles(na), _poles(nb)
    if any((x in pa and y in pb and x not in pb) or (y in pa and x in pb and y not in pb) for x, y in _OPPOSITE):
        out.append("direction")
    ga, gb = set(governorates(na)), set(governorates(nb))
    if ga and gb and not (ga & gb):
        out.append("governorate")
    return out


def differs_ar(diffs: list[str]) -> str:
    return "شبيهة لكن تختلف في: " + "، ".join(DIFF_AR[d] for d in diffs) if diffs else ""


# ---------- النفي: كلمة وحدها لا تكفي ----------
# «الحقيقة» و«توضيح» و«مركّب» يكتبها ناشرو الشائعة كثيرًا («شاهد حقيقة ما حدث…»)، فلا تُعدّ نفيًا وحدها.
# النفي: صيغة نفي صريحة، أو سؤال «ما حقيقة…؟»، أو جهة تحقق تنشر (يُفحص خارج هذه الدالة).
_DENIAL_WORDS = [
    "نفي", "تنفي", "ينفي", "نفت", "نفى", "تنفيان", "غير صحيح", "غير صحيحة", "عار عن الصحة", "عاري عن الصحة", "عارية عن الصحة",
    "عارٍ عن الصحة", "لا صحة", "لا أساس", "لا اساس له", "مضلل", "مضللة", "مفبرك", "مفبركة", "فبركة", "زائف", "زائفة", "كاذب",
    "كاذبة", "تكذيب", "تكذب", "يكذب", "تصحيح", "غير دقيق", "غير دقيقة", "ليس حديثا", "ليس حديثًا", "ليست حديثة", "قديم ويعود",
    "قديم يعود", "يعود إلى عام", "يعود لعام", "يعود إلى سنة", "تبين أن", "تبين أنه", "ما حقيقة", "خارج سياقه", "خارج السياق",
    "معدل رقميا", "معدلة رقميا", "معدّل رقميًا", "مجرد شائعة", "مجرد إشاعة", "شائعة كاذبة", "إشاعة كاذبة", "هذه شائعة", "تحذر من",
    "يحذر من", "تحذر المواطنين", "لا يوجد أي قرار", "لا نية", "لم يصدر", "لم تصدر", "تنويه",
]
_DENIAL_ALTS = sorted({normalize_ar(w) for w in _DENIAL_WORDS}, key=len, reverse=True)
DENIAL = re.compile(r"(?:^|(?<=\s))(?:[وفب]|ل)?(?:" + "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in _DENIAL_ALTS)
                    + r")(?:ه|ها|هم)?(?=\s|$)")


def denial_word(text: str) -> str:
    """عبارة النفي التي وُجدت في النص (موحّدة)، أو فارغ."""
    m = DENIAL.search(normalize_ar(text or ""))
    return m.group(0).strip() if m else ""
