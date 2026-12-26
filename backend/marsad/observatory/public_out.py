"""كل ما يخرج من البرنامج إلى الجمهور أو الشركاء عن شائعة محكوم عليها يمر من هنا: قالب واحد وفحص خصوصية واحد.

المخارج: نص المشاركة، ردّا واتساب وإكس، بطاقة النتيجة (المربعة والعمودية)، الحزمة الجاهزة، الرد على المبلّغ،
ClaimReview، الواجهة البرمجية للشركاء وWebhook، موجز الشركاء.

- الحقيقة أولًا (شطيرة الحقيقة): الحكم وسطر الحقيقة، ثم «يُتداول:» بنص قصير محايد، ثم إشعار التصحيح، ثم اسم الجهة والرابط.
- `clean`: يحذف الهواتف والبريد والحسابات والهوية دائمًا (privacy.scrub)، ويطبّق قرارات المحرر في الأسماء
  («استبدل» أو «أبقِه»)، ويجهّل الأسماء كلها إن عُلّمت الشائعة «تذكر أشخاصًا عاديين». في المخارج الآلية (auto=True:
  الشركاء والرد الآلي) يُستبدل أيضًا كل اسم مُبرز لم يقرر فيه أحد.
- `review`: الأسماء التي يُرجَّح أنها لأشخاص عاديين في نص الشائعة والشرح و«كيف تحققنا»، وهل راجعها المحرر. ما دام فيها
  ما لم يُراجَع، لا يُنسخ نص ولا تُنزَّل بطاقة (كما في النشرة).
"""

from __future__ import annotations

import hashlib
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.observatory import privacy

NAMES_KEY = "public_names"  # في meta الشائعة: {الاسم: البديل أو "keep"}
REVIEW_KEY = "public_review"  # {"verdict_id", "hash", "by", "at"}
NEUTRAL_ORG = "فريق التحقق"
ORG_SETUP = "اكتب اسم جهتكم في «الإدارة ← الشفافية ← اسم الجهة في ClaimReview» ليظهر على الردود والبطاقات."
X_LIMIT = 280
WA_LIMIT = 700
PREFIX = re.compile(r"^\s*(?:🔴|🚨|⚠️|‼️|❗)*\s*(?:خبر\s+)?(?:عاجل|هام|مهم|عاجل\s+جدا|عاجل جدًا|متداول|انتشر|للأمانة|منقول)\s*[:：\-–—!]+\s*")
GRADE_PLAIN = {"قاطع": "أدلة حاسمة", "مؤشر قوي": "أدلة قوية", "مؤشر": "أدلة أولية", "لا يكفي": "الأدلة لا تكفي بعد"}


class PrivacyPending(Exception):
    """في النص أسماء لم يراجعها المحرر بعد."""


def cut(t: str, n: int) -> str:
    t = " ".join((t or "").split())
    return t if len(t) <= n else (t[: n - 1].rsplit(" ", 1)[0] or t[: n - 1]) + "…"


# ---------- الجهة ----------

def newsroom(db: Session) -> dict:
    """اسم غرفة الأخبار على المخارج العامة: من «الشفافية» (اسم الجهة في ClaimReview) أو اسم المؤسسة في الإعدادات.
    إن لم يُكتب: «فريق التحقق» ومعه تنبيه لضبطه (لا يظهر اسم البرنامج كأنه اسم الجهة)."""
    from marsad.claims import standards
    from marsad.core.branding import clean_org
    from marsad.rbac.service import get_setting

    s = get_setting(db, standards.AUTHOR_KEY, {}) or {}
    name = clean_org(s.get("name") or "") or clean_org(get_setting(db, "org.name", "") or "")
    return {"name": name or NEUTRAL_ORG, "missing": not name, "setup": "" if name else ORG_SETUP}


# ---------- الأسماء ----------

def public_people(db: Session) -> frozenset[str]:
    """أسماء الشخصيات العامة المسجّلة في «الأشخاص والجهات» (بصيغتها الموحّدة وأسمائها البديلة)."""
    from marsad.models.analysis import Entity
    from marsad.text import normalize_ar

    out: set[str] = set()
    for e in db.scalars(select(Entity).where(Entity.kind == "person", Entity.is_public.is_(True)).limit(5000)):
        out.add(e.norm or normalize_ar(e.name))
        out.update(normalize_ar(a) for a in (e.aliases or []) if a)
    return frozenset(x for x in out if x and len(x) >= 3)


ALLOWED_KEY = "public.allowed_numbers"  # أرقام رسمية تبقى في النص العام: الطوارئ وخطوط الجهات الساخنة (r5 B9)
BUILTIN_NUMBERS = ("911",)  # رقم الطوارئ الموحّد في الأردن


def allowed_list(db: Session | None) -> list[str]:
    if db is None:
        return list(BUILTIN_NUMBERS)
    from marsad.rbac.service import get_setting

    return list(dict.fromkeys(list(BUILTIN_NUMBERS) + [str(x) for x in (get_setting(db, ALLOWED_KEY, []) or []) if str(x).strip()]))


def _digits(t: str) -> str:
    return re.sub(r"\D", "", (t or "").translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")))


def allowed_numbers(db: Session | None, text: str) -> list[str]:
    """مواضع الأرقام الرسمية المسموحة في هذا النص بالصيغة المكتوبة فيه («06 5600600» و«065600600» سواء)."""
    want = {_digits(x) for x in allowed_list(db)} - {""}
    if not want or not text:
        return []
    found = []
    for m in re.finditer(r"[+\d٠-٩۰-۹][\d٠-٩۰-۹ \-]{1,20}[\d٠-٩۰-۹]|[\d٠-٩۰-۹]{3,}", text):
        d = _digits(m.group(0))
        if d in want or (d.startswith("962") and "0" + d[3:] in want) or (d.startswith("00962") and "0" + d[5:] in want):
            found.append(m.group(0))
    return found


def decisions(c) -> dict:
    return dict((c.meta or {}).get(NAMES_KEY) or {})


def clean(db: Session | None, c, text: str, *, auto: bool = False, allow: list[str] | tuple = (), public=None) -> str:
    """نص يخرج للجمهور: دون أرقام وحسابات وروابط، وبقرارات المحرر في الأسماء. auto: يُجهَّل ما لم يُقرَّر فيه أيضًا."""
    from marsad.text import public_text

    raw = public_text(text or "") if "\n" not in (text or "") else text or ""
    t = privacy.scrub(raw, list(allow) + allowed_numbers(db, raw))
    if c is None:
        return _drop_gone(" ".join(t.split()) if "\n" not in t else t)
    for name, by in sorted(decisions(c).items(), key=lambda x: -len(x[0])):
        if by != "keep":
            t = privacy.replace(t, name, by)
    if privacy.is_private(c):
        t = privacy.depersonalize(t)
    elif auto:
        keep = {k for k, v in decisions(c).items() if v == "keep"}
        pub = public if public is not None else (public_people(db) if db is not None else frozenset())
        for f in sorted(privacy.scan(t, pub), key=lambda x: -len(x["text"])):
            if f["text"] not in keep:
                t = privacy.replace(t, f["text"], f["suggestion"])
    return _drop_gone(t)


_GONE = re.compile(r"[ \t]*(?:(?:و|،\s*)?(?:رقمه|رقمها|رقم هاتفه|رقم هاتفها|هاتفه|هاتفها|على الرقم|الرقم|رقم|حسابه|حسابها|بريده|بريدها)[ \t]*:?[ \t]*)?"
                   r"\[(?:[^\]]{0,30})محذوف[^\]]{0,10}\]")


def _drop_gone(t: str) -> str:
    """في النص العام لا يُترك «ورقمه [رقم هاتف محذوف]»: تُحذف العلامة وما يدل عليها، ويُرتَّب ما حولها."""
    t = _GONE.sub("", t)
    t = re.sub(r"[ \t]+([.،,؛:!؟])", r"\1", t)
    return re.sub(r"[ \t]{2,}", " ", t).strip()


def neutral_claim(db: Session | None, c, n: int = 80, auto: bool = False) -> str:
    """«ما يُتداول» قصيرًا ومحايدًا: دون «عاجل:» و«انشروها» والروابط والأرقام، وبحد n حرفًا."""
    t = clean(db, c, c.text, auto=auto)
    for _ in range(2):
        t = PREFIX.sub("", t)
    t = re.sub(r"\s*(?:انشروها|انشروا|شاركوها|شاركوا)\b.*$", "", t).strip(" -–—:،.")
    return cut(t, n) if t else "ما يُتداول"


def _how(db: Session, c, v) -> str:
    from marsad.observatory.howwe import approved_text

    return (approved_text(db, c, v) or "").strip()


def truth(db: Session, c, v, auto: bool = False, n: int = 220) -> str:
    """سطر الحقيقة: من شرح الحكم المعتمد (الجملة الأولى أو أكثر حتى n حرفًا)، وإلا من «كيف تحققنا» دون سطر الرصد والنتيجة."""
    expl = " ".join((v.explanation or "").split())
    if not expl:
        how = _how(db, c, v)
        keep = [x.strip() for x in how.split("\n") if x.strip() and not x.strip().startswith(("رصدنا", "النتيجة"))]
        expl = " ".join(" ".join(keep).split())
    t = clean(db, c, expl, auto=auto)
    if not t:
        return ""
    if len(t) > n:
        first = re.split(r"(?<=[.!؟])\s", t, maxsplit=1)[0]
        t = first if 20 <= len(first) <= n else cut(t, n)
    return t


def texts_for_scan(db: Session, c, v) -> list[tuple[str, str]]:
    """(الجزء، النص) بعد الحذف الآلي وقرارات «استبدل»: ما قد يخرج للجمهور من هذه الشائعة."""
    out = [("نص الشائعة", c.text or "")]
    if v is not None:
        out += [("شرح الحكم", v.explanation or ""), ("كيف تحققنا", _how(db, c, v))]
    rep = {k: b for k, b in decisions(c).items() if b != "keep"}
    res = []
    for part, t in out:
        t = privacy.scrub(t)
        for name, by in sorted(rep.items(), key=lambda x: -len(x[0])):
            t = privacy.replace(t, name, by)
        if t.strip():
            res.append((part, t))
    return res


def suspects(db: Session, c, v) -> list[dict]:
    """الأسماء المُبرزة في كل ما قد يخرج، مع قرار المحرر فيها إن وُجد: [{text, why, suggestion, parts, decision}]."""
    if privacy.is_private(c):
        return []  # كل الأسماء تُجهَّل آليًا
    pub = public_people(db)
    found: dict[str, dict] = {}
    dec = decisions(c)
    for part, t in texts_for_scan(db, c, v):
        for f in privacy.scan(t, pub):
            x = found.setdefault(f["text"], {"text": f["text"], "why": f["why"], "suggestion": f["suggestion"], "parts": [],
                                             "decision": dec.get(f["text"], "")})
            if part not in x["parts"]:
                x["parts"].append(part)
    for name, by in dec.items():  # ما قرر فيه المحرر ولم يعد يظهر (استُبدل) يبقى في القائمة لمعرفة ما جرى
        if name not in found and by != "keep":
            found[name] = {"text": name, "why": "استُبدل", "suggestion": by, "parts": [], "decision": by}
    return list(found.values())


# ---------- القالب الواحد ----------

def _label(v) -> tuple[str, str]:
    from marsad.claims.standards import label_text

    return v.sublabel or v.label, label_text(v)


def build(db: Session, c, v=None, link: str = "", auto: bool = True) -> dict:
    """نصوص المخارج كلها من حكم معتمد بترتيب «الحقيقة أولًا». link: رابط إضافي يكتبه المحرر (اختياري).
    auto (الافتراضي): كل اسم مُبرز لم يقرر فيه المحرر يُستبدل باقتراحه حتى في المعاينة، فلا يخرج اسم شخص عادي ولو نُسخ
    النص يدويًا؛ «أبقِه» وحده يعيده."""
    from marsad.claims.core import current_verdict
    from marsad.claims.standards import correction_line, public_url_ok
    from marsad.core.arabic import date_ar
    from marsad.core.exports import context

    v = v or current_verdict(c, approved_only=True)
    if v is None:
        raise ValueError("المخارج العامة لأحكام الشائعات المعتمدة فقط")
    tz = context(db).tz
    org = newsroom(db)
    short, full = _label(v)
    pub = (v.published_url or "").strip()
    url = pub if public_url_ok(pub) else ""
    extra = (link or "").strip()
    links = [x for x in dict.fromkeys([url, extra, _page_link(db, c, url)]) if x]
    fact = truth(db, c, v, auto=auto)
    claim80 = neutral_claim(db, c, 80, auto)
    claim140 = neutral_claim(db, c, 140, auto)
    corr = correction_line(db, c, tz)
    when = date_ar(v.approved_at.astimezone(tz)) if v.approved_at else ""
    how = clean(db, c, _how(db, c, v), auto=auto)
    tone = {"مفبرك": "🔴", "خطأ": "🔴", "مضلل": "🔴", "صحيح": "🟢"}.get(v.label, "🟠")
    head = f"*{full}*" + (f": {fact}" if fact else "")
    share = [f"{tone} {head}", f"يُتداول: «{claim80}»"]
    if corr:
        share.append(corr)
    if how and fact and how[:60] not in fact:
        share.append(f"كيف تحققنا: {cut(how, 300)}")
    share.append(f"{org['name']} · {when}" if when else org["name"])
    share += links
    wa = [head, f"يُتداول: «{claim80}»"] + ([corr] if corr else []) + [org["name"]] + links
    wa_text = "\n".join(wa)
    if len(wa_text) > WA_LIMIT:
        wa_text = cut(wa_text, WA_LIMIT)
    # إكس: الحكم والحقيقة أولًا، ثم ما يُتداول قصيرًا، ثم «(مُصحَّح بتاريخ …)» والرابط
    corr_x = f"(مُصحَّح {date_ar(_corr_at(db, c, tz))})" if corr else ""
    tail = " ".join(x for x in [corr_x, links[0] if links else ""] if x)
    room = X_LIMIT - len(short) - x_len(tail) - 4  # إكس يعدّ كل رابط 23 حرفًا مهما طال (r5 N13)
    x_claim = f"يُتداول: «{neutral_claim(db, c, max(30, min(80, room // 3)), auto)}»"
    x_fact = cut(fact, max(0, room - len(x_claim) - 2)) if fact else ""
    x = " ".join(p for p in [f"{short}:", x_fact, x_claim, tail] if p)
    if x_len(x) > X_LIMIT:
        x = cut(x, X_LIMIT - (len(x) - x_len(x)) if len(x) > x_len(x) else X_LIMIT)
    return {"label": short, "label_full": full, "sublabel": v.sublabel or "", "truth": fact, "claim": claim140,
            "claim_short": claim80, "correction": corr, "org": org["name"], "org_missing": org["missing"], "org_setup": org["setup"],
            "date": when, "link": url, "links": links, "how": how, "grade_plain": GRADE_PLAIN.get(v.evidence_grade, ""),
            "share": "\n".join(share), "whatsapp": wa_text, "x": x, "x_len": x_len(x), "verdict_id": v.id,
            "link_hint": "" if url else "أضف رابط المقال المنشور في «النشر ← رابط المقال» ليظهر في الردود والبطاقة."}


_URL = re.compile(r"https?://\S+")


def x_len(t: str) -> int:
    """طول النص كما يعدّه إكس: كل رابط 23 حرفًا."""
    return len(_URL.sub("x" * 23, t or ""))


def _page_link(db: Session, c, article: str) -> str:
    """رابط صفحة «كيف تحققنا» في الردود والبطاقة حين تكون الصفحة فعّالة و«عنوان الصفحات العامة» مكتوبًا (r5 N12):
    رابط المقال أولًا إن وُجد، و«الرابطان معًا» خيار في «الإدارة ← الوصول والتفاعل»."""
    try:
        from marsad.core.public_page import internal_host, public_base
        from marsad.deskx import pages
        from marsad.reach import core as reach

        base = public_base(db)
        if not base or internal_host(base) or not pages.settings(db)["verdict_pages"]:
            return ""
        if article and reach.settings(db)["links_mode"] != "both":
            return ""
        p = pages.page_for(db, c)
        return f"{base}/public/v/{p.token}" if p is not None else ""
    except Exception:  # noqa: BLE001 — الرابط الإضافي لا يوقف المخارج
        return ""


def _corr_at(db: Session, c, tz):
    from datetime import timezone

    from marsad.claims.standards import correction_info

    k = correction_info(db, c)
    at = k["at"] if k["at"].tzinfo else k["at"].replace(tzinfo=timezone.utc)
    return at.astimezone(tz)


def out_hash(b: dict) -> str:
    return hashlib.sha256("\n\x00".join([b["share"], b["whatsapp"], b["x"], b["truth"], b["claim"], b["how"]]).encode()).hexdigest()[:24]


def review(db: Session, c, v=None, built: dict | None = None) -> dict:
    """حالة فحص الخصوصية لمخارج هذه الشائعة: الأسماء، وما لم يُقرَّر فيه، وهل أكّد المحرر «راجعتُ الخصوصية» على النص الحالي."""
    from marsad.claims.core import current_verdict

    v = v or current_verdict(c, approved_only=True)
    names = suspects(db, c, v) if v is not None else []
    flagged = names  # ما أُبرز الآن وما قرر فيه المحرر من قبل: كلاهما يحتاج تأكيد «راجعتُ الخصوصية» على النص الحالي
    open_ = [n for n in names if n["parts"] and not n["decision"]]
    r = (c.meta or {}).get(REVIEW_KEY) or {}
    h = out_hash(built) if built else (out_hash(build(db, c, v)) if v is not None else "")
    reviewed = bool(r) and r.get("verdict_id") == (v.id if v else None) and r.get("hash") == h
    from marsad.org.public_api import withheld_reasons

    secret = withheld_reasons(db, [c]).get(c.id, "")
    secret = "" if secret in ("تذكر أشخاصًا عاديين", "من المساحة التجريبية") else secret  # السري والمرتبط بتحقيق: لا يخرج نص قبل تأكيد صريح
    needs = bool(open_) or ((bool(flagged) or bool(secret)) and not reviewed)
    return {"names": names, "open": len(open_), "flagged": len(flagged), "reviewed": reviewed and not open_, "needs_review": needs,
            "hash": h, "private_people": privacy.is_private(c), "secret": secret,
            "message": "" if not needs else _review_message(secret, bool(open_), bool(flagged))}


def _review_message(secret: str, open_: bool, flagged: bool) -> str:
    """السبب الأهم أولًا (r3 #11): الشائعة المرتبطة بتحقيق أو السرية تُذكر قبل الأسماء، كي لا يظن المحرر أن التأكيد عن الأسماء وحدها."""
    parts = []
    if secret:
        parts.append(f"الشائعة {secret}: لا تخرج إلى الشركاء ولا النشرة ولا صفحة عامة. تأكد أن نشر الرد يدويًا مقصود.")
    if open_:
        parts.append("في النص أسماء قد تكون لأشخاص عاديين. قرّر في كل اسم (استبدله أو أبقِه).")
    elif flagged and not secret:
        parts.append("النص تغيّر بعد آخر مراجعة. راجعه.")
    return " ".join(parts + ["ثم اضغط «راجعتُ الخصوصية»."])


def outputs(db: Session, c, link: str = "") -> dict:
    """للواجهة: النصوص وحالة الخصوصية معًا."""
    b = build(db, c, link=link)
    return {**b, "privacy": review(db, c, built=build(db, c))}


def require_reviewed(db: Session, c) -> None:
    r = review(db, c)
    if r["needs_review"]:
        raise PrivacyPending(f"راجع الخصوصية أولًا. {r['message']} افتح «النشر ← فحص الخصوصية».")


def decide(db: Session, user, c, name: str, by: str) -> dict:
    """قرار المحرر في اسم: «مواطن» أو «مواطنة» أو «شخص» (استبدال في كل المخارج) أو "keep" (يبقى) أو "" (يلغى القرار)."""
    from marsad.audit import record
    from marsad.text import clean_input

    name = clean_input(name)[:120]
    if len(name) < 2:
        raise ValueError("الاسم غير صحيح")
    if by not in (*privacy.REPLACEMENTS, "keep", ""):
        raise ValueError("اختر: استبدله بـ«مواطن» أو «مواطنة» أو «شخص»، أو أبقِه")
    d = decisions(c)
    before = d.get(name, "")
    why = next((n["why"] for n in suspects(db, c, current_verdict_or_none(c)) if n["text"] == name), "")
    if by:
        d[name] = by
    else:
        d.pop(name, None)
    meta = {**(c.meta or {}), NAMES_KEY: d}
    meta.pop(REVIEW_KEY, None)  # أي قرار جديد يحتاج تأكيدًا جديدًا
    c.meta = meta
    record(db, user, "public.privacy_keep" if by == "keep" else "public.privacy_replace", "claim", str(c.id),
           {"name": name, "decision": before}, {"name": name, "decision": by, **({"rule": why} if why else {})})
    return review(db, c)


def current_verdict_or_none(c):
    from marsad.claims.core import current_verdict

    return current_verdict(c, approved_only=True)


def rule_precision(db: Session, days: int = 90) -> list[dict]:
    """«دقة قواعد الخصوصية» (r3 I8): لكل قاعدة أبرزت اسمًا، كم مرة أبقاه المحرر وكم مرة استبدله، في آخر `days` يومًا.
    من قرارات المحررين المسجّلة وحدها، دون أي نص أو اسم. لا يتغير شيء آليًا: الأرقام للمدير يقرر بها."""
    from datetime import timedelta

    from marsad.db import utcnow
    from marsad.models.accounts import AuditLog

    since = utcnow() - timedelta(days=days)
    rows = db.scalars(select(AuditLog).where(AuditLog.action.in_(("public.privacy_keep", "public.privacy_replace")),
                                             AuditLog.at >= since).limit(20000)).all()
    agg: dict[str, dict] = {}
    for a in rows:
        after = a.after or {}
        if not after.get("decision"):
            continue
        rule = after.get("rule") or "غير مسجّلة (قبل 25 ديسمبر)"
        x = agg.setdefault(rule, {"rule": rule, "kept": 0, "replaced": 0})
        x["kept" if after["decision"] == "keep" else "replaced"] += 1
    out = []
    for x in agg.values():
        n = x["kept"] + x["replaced"]
        out.append({**x, "total": n, "kept_pct": round(100 * x["kept"] / n) if n else 0})
    return sorted(out, key=lambda x: -x["total"])


def confirm(db: Session, user, c) -> dict:
    """«راجعتُ الخصوصية»: يُحفظ على النص الحالي؛ أي تغيير بعده (حكم جديد، شرح جديد، قرار جديد) يطلب المراجعة من جديد."""
    from marsad.audit import record
    from marsad.claims.core import current_verdict
    from marsad.db import utcnow

    v = current_verdict(c, approved_only=True)
    if v is None:
        raise ValueError("لا حكم معتمد بعد")
    r = review(db, c, v)
    if r["open"]:
        raise PrivacyPending("قرّر في كل اسم مُبرز أولًا (استبدله أو أبقِه).")
    c.meta = {**(c.meta or {}), REVIEW_KEY: {"verdict_id": v.id, "hash": r["hash"], "by": user.id, "at": utcnow().isoformat()}}
    record(db, user, "public.privacy_reviewed", "claim", str(c.id), None, {"verdict_id": v.id, "names": r["flagged"]})
    return review(db, c, v)


# ---------- للشركاء والمخارج الآلية ----------

def partner_text(db: Session, c, text: str, public=None) -> str:
    return clean(db, c, text, auto=True, public=public)


# ---------- من وصله الحكم السابق (r1 I8) ----------

def reach(db: Session, c) -> dict:
    """حين يُصحَّح حكم: كل من وصله الحكم السابق، ولكل صف إجراء بضغطة. لا يُرسل شيء دون ضغطة."""
    from datetime import timezone

    from marsad.claims.standards import correction_info
    from marsad.core.arabic import date_ar
    from marsad.core.exports import context
    from marsad.models.accounts import AuditLog
    from marsad.models.observatory import Bulletin
    from marsad.models.org import WebhookDelivery
    from marsad.models.tools import Tip

    k = correction_info(db, c)
    if k is None:
        return {"corrected": False, "rows": []}
    tz = context(db).tz
    at = k["at"] if k["at"].tzinfo else k["at"].replace(tzinfo=timezone.utc)

    def aware(d):
        return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)

    rows: list[dict] = []
    for t in db.scalars(select(Tip).where(Tip.claim_id == c.id)):
        st = t.reply_state or {}
        if not st.get("sent") and not t.replied_at:
            continue
        if st.get("kind") == "correction" and st.get("status") == "sent":
            rows.append({"kind": "tip", "label": f"صاحب البلاغ {t.code}", "status": "وصله التصحيح", "done": True, "action": ""})
        elif st.get("kind") == "correction" and st.get("status") in ("pending", "held"):
            rows.append({"kind": "tip", "label": f"صاحب البلاغ {t.code}", "status": "رد التصحيح جاهز", "done": False,
                         "action": "send_tip", "tip_id": t.id, "text": st.get("text", "")})
        else:
            rows.append({"kind": "tip", "label": f"صاحب البلاغ {t.code}", "status": "وصله الحكم السابق؛ يُجهَّز التصحيح خلال دقيقة",
                         "done": False, "action": ""})
    for b in db.scalars(select(Bulletin).where(Bulletin.status == "approved").order_by(Bulletin.id.desc()).limit(300)):
        if c.id in ((b.data or {}).get("verdicts") or []) and b.approved_at and aware(b.approved_at) < at:
            rows.append({"kind": "bulletin", "label": f"النشرة «{b.title[:60]}»", "status": f"اعتُمدت {date_ar(aware(b.approved_at).astimezone(tz))}",
                         "done": False, "action": "bulletin", "link": f"/observatory/bulletins?open={b.id}",
                         "hint": "أعد إصدار النشرة مع تصحيح، أو اذكر التصحيح في النشرة القادمة."})
    sent = [d for d in db.scalars(select(WebhookDelivery).where(WebhookDelivery.event == "verdict.corrected").order_by(WebhookDelivery.id.desc()).limit(500))
            if (d.payload or {}).get("data", {}).get("claim_id") == c.id]
    if sent:
        rows.append({"kind": "partners", "label": "الشركاء (Webhook)", "status": "أُرسل إشعار التصحيح" if any(d.status == "sent" for d in sent)
                     else "إشعار التصحيح في الطريق", "done": True, "action": ""})
    rows.append({"kind": "feed", "label": "موجز الشركاء وواجهتهم البرمجية", "status": "يحمل التصحيح تلقائيًا", "done": True, "action": ""})
    outs = db.scalars(select(AuditLog).where(AuditLog.target_type == "claim", AuditLog.target_id == str(c.id),
                                             AuditLog.action.in_(("claim.bundle", "public.copy"))).order_by(AuditLog.at)).all()
    old = [a for a in outs if aware(a.at) < at]
    if old:
        rows.append({"kind": "bundles", "label": "حزم وبطاقات نُزّلت قبل التصحيح",
                     "status": "، ".join(sorted({date_ar(aware(a.at).astimezone(tz)) for a in old})), "done": False, "action": "",
                     "hint": "انشر البطاقة الجديدة حيث نُشرت القديمة."})
    from marsad.claims.core import current_verdict
    from marsad.models.claims import Verdict

    prev_urls = {v.published_url for v in db.scalars(select(Verdict).where(Verdict.claim_id == c.id)) if (v.published_url or "").startswith("http")}
    cur = current_verdict(c, approved_only=True)
    for u in sorted(prev_urls):
        rows.append({"kind": "article", "label": "المقال المنشور", "status": u, "done": False, "action": "article", "link": u,
                     "hint": "حدّث المقال المنشور: اكتب التصحيح في أعلاه."})
    return {"corrected": True, "line": f"تصحيح بتاريخ {date_ar(at.astimezone(tz))}: كان الحكم «{k['before']}» وصار «{k['after']}».",
            "rows": rows, "verdict_id": cur.id if cur else None}
