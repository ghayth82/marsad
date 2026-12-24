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


def suggestion(name: str) -> str:
    first = an._norm(name.split()[0]) if name.split() else ""
    return "مواطنة" if first in an.FEMALE else "مواطن"


def scan(text: str) -> list[dict]:
    """أسماء يُرجَّح أنها لأشخاص عاديين، بمواضعها في النص: [{start, end, text, why, suggestion}]."""
    if not text:
        return []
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
        seen.add(key)
        why = f"اسم بعد «{title}»: قد يكون شخصًا عاديًا" if title else "اسم شخص دون منصب عام"
        for m in an._pattern(name).finditer(an.prep(text)):
            pre = next((g for g in m.groups() if g is not None), "")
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
                out.append({**h, "suggestion": suggestion(h["text"])})
    return sorted(out, key=lambda x: x["start"])


def replace(text: str, name: str, by: str) -> str:
    """يستبدل الاسم في النص (بكل صيغه: مع «و» و«ل» الملتصقة) بالبديل المختار."""
    if not name or not text:
        return text
    pat = an._pattern(an.prep(name))
    s, idx = an._strip(text)
    parts, pos = [], 0
    for m in pat.finditer(s):
        pre = next((g for g in m.groups() if g is not None), "")
        a, b = idx[m.start() + len(pre)], idx[m.end() - 1] + 1
        parts.append(text[pos:a])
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
