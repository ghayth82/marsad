"""خصوصية ما يُنشر للجمهور: النشرة وصفحتها العامة ونص المشاركة و«كيف تحققنا» وسجل التصحيحات.

- `scrub`: يحذف دائمًا وتلقائيًا ما لا يُنشر أبدًا: الهواتف والبريد والحسابات والروابط وأرقام الهوية والجواز والحساب الدولي
  (IBAN) والبطاقات ولوحات السيارات. لا يحتاج قرارًا من أحد.
- `scan`: يُبرز للمحرر أسماء يُرجَّح أنها لأشخاص عاديين (مواطن، طالب، معلم، اسم دون منصب عام…)، فيقرر هو: يبقيها أو
  يستبدلها بضغطة بـ«مواطن» أو «مواطنة» أو «شخص». أسماء أصحاب المناصب العامة (الوزير، الناطق، النائب، المحافظ…) لا تُبرز.
- الاعتماد ممنوع ما دام في النص ما أُبرز ولم يؤكد المحرر «راجعتُ الخصوصية».

القواعد محلية (دون محرك ولا اتصال)، وتستعمل قواعد التجهيل نفسها (classroom/anonymize).
"""

from __future__ import annotations

import re

from marsad.classroom import anonymize as an

REPLACEMENTS = ["مواطن", "مواطنة", "شخص"]
PRIVATE_FLAG = "private_people"  # في meta الادّعاء: «يذكر أشخاصًا عاديين»
CHECK_MSG = "في النص أسماء قد تكون لأشخاص عاديين. راجعها (أبقِها أو استبدلها) ثم ضع علامة «راجعتُ الخصوصية» واعتمد."

# مناصب عامة: صاحبها شخصية عامة يُذكر اسمها في الأخبار
PUBLIC_TITLES = {an._norm(w) for w in """الوزير الوزيرة النائب النائبة العين المحافظ الناطق المتحدث الرئيس الرئيسة السفير السفيرة
المدير المديرة العقيد العميد اللواء الفريق الملك الملكة الأمير الأميرة القاضي القاضية الأمين المستشار المستشارة""".split()}
_PLACEHOLDER = re.compile(r"\[[^\]]{1,30}\]")
_HANDLE_OUT = re.compile(r"@حساب_\d+")


def scrub(text: str, allow: list[str] | tuple = ()) -> str:
    """النص دون أرقام الاتصال والهوية والحسابات والروابط. `allow`: نصوص تبقى كما هي (قناة البلاغات المعلنة مثلًا)."""
    if not text:
        return ""
    keep: dict[str, str] = {}
    t = text
    for i, a in enumerate(x for x in allow if x and x.strip()):
        key = f"\uE000{i}\uE001"
        keep[key] = a
        t = t.replace(a, key)
    out = an.Anonymizer([])(t)
    out = _HANDLE_OUT.sub("[حساب محذوف]", out)
    for key, a in keep.items():
        out = out.replace(key, a)
    return out


def _public_role(title: str) -> bool:
    return bool(title) and (title in PUBLIC_TITLES or title.lstrip("ال") in {x.lstrip("ال") for x in PUBLIC_TITLES})


# ما يدل على أن الاسم لمسؤول يتحدث باسم جهة عامة («الناطق الإعلامي للوزارة»، «المتحدث باسم الحكومة»، «مدير التربية»):
# لا يُقترح له «مواطن» أبدًا، فاسم المصدر الرسمي جزء من نسبة الدليل (IFCN).
OFFICIAL_WORDS = {an._norm(w) for w in """الناطق ناطق المتحدث متحدث الناطقة المتحدثة مدير مديرة المدير المديرة محافظ المحافظ أمين الأمين
رئيس الرئيس رئيسة عضو العضو النائب النائبة العين الوزير الوزيرة وزير وزيرة وكيل الوكيل السفير السفيرة مسؤول المسؤول مسؤولة
باسم للوزارة لوزارة الوزارة وزارة الحكومة للحكومة الحكومي الحكومية مديرية لمديرية دائرة لدائرة هيئة لهيئة بلدية البلدية لبلدية مجلس
المجلس الأعيان النواب الرسمي الرسمية الإعلامي_للوزارة""".split()}
# ألقاب تدل على شخص عادي مهما سبقها: «اشتكى لوزارة الصحة المواطن فلان» يبقى مُبرزًا
PRIVATE_TITLES = {an._norm(w) for w in """المواطن المواطنة الطالب الطالبة الشاب الشابة الطفل الطفلة السيد السيدة الآنسة الحاج الحاجة
المريض المريضة الطفلة الأم الأب""".split()}


def official_context(text: str, start: int, title: str = "") -> bool:
    """هل يسبق الاسمَ (في الكلمات الأربع قبله) ما يدل على منصب أو جهة عامة؟"""
    if an._norm(title or "") in PRIVATE_TITLES:
        return False
    before = an.prep(text)[:max(0, start)].split()[-4:]
    if before and an._norm(before[-1]) in PRIVATE_TITLES:
        return False
    return any(an._norm(w) in OFFICIAL_WORDS or an._norm(w).lstrip("وفبل") in OFFICIAL_WORDS for w in before)


def suggestion(name: str) -> str:
    first = an._norm(name.split()[0]) if name.split() else ""
    return "مواطنة" if first in an.FEMALE else "مواطن"


def scan(text: str, known: set[str] | frozenset = frozenset()) -> list[dict]:
    """أسماء يُرجَّح أنها لأشخاص عاديين، بمواضعها في النص: [{start, end, text, why, suggestion}].
    `known`: أسماء شخصيات عامة معروفة (من «الأشخاص والجهات» بصفتهم العامة)، بصيغتها الموحّدة (normalize_ar)، لا تُبرز."""
    if not text:
        return []
    from marsad.text import normalize_ar

    out: list[dict] = []
    seen: set[str] = set()
    found = an._find(text)
    public = {an._key(n) for k, n, t in found if k == "person" and _public_role(t)}
    for kind, name, title in found:
        if kind != "person" or _public_role(title):
            continue
        key = an._key(name)
        if key in seen or any(key == p or key.startswith(p + " ") or p.startswith(key + " ") for p in public):
            continue
        if _not_name(name):  # «ينفي رفع أسعار»: فعل ومصدر لا اسم شخص
            continue
        seen.add(key)
        why = f"اسم بعد «{title}»: قد يكون شخصًا عاديًا" if title else "اسم شخص دون منصب عام"
        if not title and _common_phrase(name):  # «نور الشمس»، «عادل الجو»: كلمة شائعة لا اسم (r3 B2)
            continue
        for m in an._pattern(name).finditer(an.prep(text)):
            pre = next((g for g in m.groups() if g is not None), "")
            if official_context(text, m.start() + len(pre), title) or _known_public(name, known, normalize_ar) \
                    or public_context(an.prep(text), m.start() + len(pre), m.end(), title):
                seen.add(key)
                break
            out.append({"start": m.start() + len(pre), "end": m.end(), "text": name, "why": why, "suggestion": suggestion(name)})
            break
    pub_spans = []
    for k, n, t in found:
        if k == "person" and _public_role(t):
            pub_spans += [(m.start(), m.end()) for m in an._pattern(n).finditer(an.prep(text))]
    for h in an.leftovers(text):
        if any(h["start"] < b and h["end"] > a for a, b in pub_spans):
            continue
        if not any(h["start"] < x["end"] and h["end"] > x["start"] for x in out) and "رقم" not in h["why"] and "رابط" not in h["why"]:
            if h["why"] in ("اسم علم شائع", "كنية قد تدل على شخص", "اسم عائلة قد يدل على شخص", "اسم عائلة"):
                if official_context(text, h["start"]) or _known_public(h["text"], known, normalize_ar) \
                        or public_context(text, h["start"], h["end"]):
                    continue
                out.append({**h, "suggestion": suggestion(h["text"])})
    from marsad import estimates

    for x in out:
        x["estimate"] = estimates.privacy_name(x.get("why", ""))
    return sorted(out, key=lambda x: x["start"])


# كلمات لا تكون جزءًا من اسم شخص: أفعال النفي والإعلان ومصادر الأخبار الشائعة (فحص 24 ديسمبر: «ينفي رفع أسعار» عُدّ اسمًا)
_NOT_NAME_WORDS = {"ينفي", "تنفي", "نفى", "نفت", "يؤكد", "تؤكد", "اكد", "أكد", "يعلن", "تعلن", "اعلن", "أعلن", "يحذر", "تحذر",
                   "رفع", "ارتفاع", "خفض", "انخفاض", "اسعار", "أسعار", "قرار", "تعطيل", "اغلاق", "إغلاق", "زيادة", "صرف", "قطع"}


# ما يسبق الاسم فيجعله اسم مكان أو منشأة لا شخصًا: «شارع وصفي التل»، «مستشفى الأمير حمزة»، «جامعة الحسين بن طلال» (r3 B2)
FACILITY = {an._norm(w) for w in """شارع دوار جسر نفق مستشفى جامعة كلية مدرسة مسجد جامع كنيسة حديقة مطار مدينة ملعب قاعة مركز معهد
مجمع نادي ميدان ساحة ضاحية حي مخيم قرية منطقة ثانوية أكاديمية مكتبة متحف مسرح مستوصف مركزا طريق اوتوستراد أوتوستراد مدارس
شارعي مقبرة سد قصر قاعدة لواء مطار_الملكة جائزة وسام مبادرة صندوق مؤسسة""".split()}
# بين المنشأة والاسم قد تأتي ألقاب: «مستشفى الأمير حمزة»، «مدرسة الشهيد فلان»، «مسجد الملك عبدالله»
_FAC_TITLES = {an._norm(w) for w in "الأمير الأميرة الملك الملكة الشهيد الشيخ الإمام الامام الشريف المرحوم السلطان الخليفة الحاج الدكتور".split()}
REGNAL = {an._norm(w) for w in "الأول الثاني الثالث الرابع الخامس".split()}
# كلمات شائعة معرّفة: «نور الشمس»، «عادل الجو»، «أمل الحياة» ليست أسماء أشخاص
_COMMON_AFTER = {an._norm(w) for w in """الشمس القمر الجو الصباح المساء الحياة الدنيا الطريق الخير الله الهدى الإيمان العين القلب البحر
السماء الأرض الليل النهار الوطن الأمة الحرية الشباب البلد الجديد الجديدة القديم الكبير الصغير العالم المستقبل الغد اليوم السلام
الأمل الحق العدل الحب الفجر الربيع الصيف الشتاء الخريف المطر الثلج الطقس الكهرباء الماء المياه النجاح الطلاب الناس""".split()}


def _words_before(src: str, start: int, n: int = 5) -> list[str]:
    return [an._norm(w) for w in re.findall(r"[\u0621-\u064A\u0671-\u06D3]+", src[:max(0, start)])][-n:]


def public_context(src: str, start: int, end: int, title: str = "") -> bool:
    """هل الاسم في موضعه هذا اسم مكان أو منشأة، أو اسم ملكي أو شخصية عامة معروفة؟ لا يُستبدل حينئذ بـ«مواطن».
    src: النص الذي تنتمي إليه المواضع."""
    from marsad.observatory.public_figures import names as figures
    from marsad.text import normalize_ar

    if an._norm(title or "") in PRIVATE_TITLES:
        return False
    before = _words_before(src, start)
    if before and before[-1] in PRIVATE_TITLES:
        return False
    stripped = [w[1:] if w[:1] in "وبلف" and len(w) > 3 and w[1:] in FACILITY | _FAC_TITLES | an.ROYAL else w for w in before]
    # الملك/الأمير قبل الاسم مباشرة، أو بينهما «ولي العهد»
    if stripped and (stripped[-1] in an.ROYAL or (len(stripped) >= 2 and stripped[-2] == an._norm("ولي"))):
        return True
    after = [an._norm(w) for w in re.findall(r"[\u0621-\u064A]+", src[end:end + 30])][:1]
    if after and after[0] in REGNAL:
        return True
    # منشأة قبل الاسم بكلمات قليلة كلها ألقاب أو أجزاء اسم («بن»، «أبو»)
    for k in range(len(stripped) - 1, max(-1, len(stripped) - 5), -1):
        w = stripped[k]
        if w in FACILITY:
            return True
        if w in _FAC_TITLES or w in an._IBN or w in an._KUNYA or (w in an.GIVEN or an._base(w) in an.GIVEN) or w.startswith("ال"):
            if w in an.COMMON or w in an.ROLE_WORDS:
                break
            continue
        break
    # شخصية عامة معروفة تغطي هذا الموضع («عبدالله» من «الملك عبدالله الثاني»)
    window = normalize_ar(src[max(0, start - 30):end + 30])
    me = normalize_ar(src[start:end])
    return bool(me) and any(me in f and f in window for f in figures())


def _common_phrase(name: str) -> bool:
    """«نور الشمس»: اسم قد يكون كلمة شائعة (AMBIG) تتبعه كلمة معرّفة شائعة، لا اسم ثانٍ."""
    ws = [an._norm(w) for w in name.split()]
    return len(ws) == 2 and ws[0] in an.AMBIG and (ws[1] in _COMMON_AFTER or ws[1] in an.COMMON_DEF)


def _not_name(name: str) -> bool:
    from marsad.text import normalize_ar

    words = {normalize_ar(w) for w in name.split()}
    return bool(words & {normalize_ar(w) for w in _NOT_NAME_WORDS})


def _known_public(name: str, public, normalize_ar) -> bool:
    from marsad.observatory.public_figures import names as figures

    public = (public or frozenset()) | figures()
    n = normalize_ar(name)
    return n in public or any(n.endswith(" " + p) or n.startswith(p + " ") for p in public if len(p.split()) >= 2)


_KEEP_DEFINITE = {an._norm(x) for x in "الدكتور الدكتورة المهندس المهندسة المحامي المحامية الأستاذ الأستاذة الشيخ الشيخة".split()}
_TITLE_BEFORE = re.compile(r"(?:^|(?<=\s))([وف]?)ال([ء-ي]{2,})\s+$")


def replace(text: str, name: str, by: str) -> str:
    """يستبدل الاسم في النص (بكل صيغه: مع «و» و«ل» الملتصقة) بالبديل المختار.
    إن سبقه لقب عادي («المواطن»، «الطالب») يُدمجان نكرةً: «قال المواطن فلان» ← «قال مواطن»، «الطالب فلان» ← «طالب»،
    فلا يصير النص «المواطن مواطن»."""
    if not name or not text:
        return text
    pat = an._pattern(an.prep(name))
    s, idx = an._strip(text)
    parts, pos = [], 0
    for m in pat.finditer(s):
        pre = next((g for g in m.groups() if g is not None), "")
        a, b = idx[m.start() + len(pre)], idx[m.end() - 1] + 1
        head = text[pos:a]
        t = _TITLE_BEFORE.search(head) if not pre else None
        word = an._norm("ال" + t.group(2)) if t else ""
        if t and word in an.TITLES and not _public_role(word):
            # «الدكتور فلان» ← «الدكتور» (اللقب المهني يبقى معرّفًا)، و«المواطن فلان» ← «مواطن»
            keep_def = word in _KEEP_DEFINITE
            parts.append((head if keep_def else head[: t.start()] + t.group(1) + t.group(2) + " ").rstrip())
            pos = b
            continue
        parts.append(head)
        parts.append(by)
        pos = b
    parts.append(text[pos:])
    return "".join(parts)


def depersonalize(text: str) -> str:
    """لادّعاء عُلّم «يذكر أشخاصًا عاديين»: كل اسم مُبرز يُستبدل بالاقتراح («مواطن» أو «مواطنة»)، ويبقى اللقب قبله («المعلم»)."""
    t = text
    for f in sorted(scan(text), key=lambda x: -len(x["text"])):
        title_before = re.search(r"(?:^|\s)(ال[ء-ي]{3,})\s*$", an.prep(t)[: max(0, an.prep(t).find(an.prep(f["text"])))])
        by = "" if title_before and an._norm(title_before.group(1)) in an.TITLES else f["suggestion"]
        t = replace(t, f["text"], by)
    return " ".join(t.split()).replace(" ،", "،").replace(" .", ".")


def is_private(claim) -> bool:
    return bool((claim.meta or {}).get(PRIVATE_FLAG))


def public_claim_text(claim, text: str | None = None, allow: list[str] | tuple = ()) -> str:
    """نص الادّعاء كما يُنشر: دون أرقام وحسابات وروابط دائمًا، ودون أسماء الأشخاص العاديين إن عُلّم الادّعاء بذلك."""
    t = scrub(text if text is not None else claim.text, allow)
    return depersonalize(t) if is_private(claim) else t
