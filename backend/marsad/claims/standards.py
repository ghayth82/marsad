"""معايير النشر على الادّعاء: التصنيفات الفرعية للأحكام ومسرد تعريفاتها، وClaimReview برابط المقال المنشور فقط،
وإشعار التصحيح، وحقول IFCN (لماذا اخترنا الادّعاء، والتواصل مع صاحبه)، وأزمنة الاستجابة، والبيان التوضيحي،
ونص المشاركة كما يُكتب في الحزمة الجاهزة للنشر.

قاعدة ثابتة: التصنيف الفرعي وصف إضافي لا يغيّر الحكم الأساسي ولا حساباته (الإحصاءات والتقييمات تبقى على الأحكام الستة).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.models.claims import Claim, Verdict

# التصنيف الفرعي ← الأحكام الأساسية التي يصح معها (لا يُختار تصنيف فرعي يناقض الحكم)
SUBLABELS: dict[str, tuple[str, ...]] = {
    "ساخر": ("مضلل",),
    "مجتزأ / خارج السياق": ("مضلل", "صحيح جزئيًا"),
    "عنوان مضلل": ("مضلل", "صحيح جزئيًا"),
    "مُعدَّل رقميًا": ("مفبرك", "مضلل"),
    "مُولَّد بالذكاء الاصطناعي": ("مفبرك",),
    "خرافة": ("مفبرك", "مضلل"),
}

# مسرد الأحكام: تعريف واحد ومثال واحد لكل حكم (يستعمله المسرد في «المساعدة» ودروس التدريب)
GLOSSARY: list[dict] = [
    {"term": "صحيح", "kind": "core", "definition": "الادّعاء يطابق ما تقوله المصادر الموثوقة بلا نقص يغيّر معناه.",
     "example": "«افتُتح جسر عبدون عام 2006» — تؤكده وثائق أمانة عمّان."},
    {"term": "صحيح جزئيًا", "kind": "core", "definition": "جزء من الادّعاء صحيح وجزء غير صحيح أو ناقص، فلا يصح تعميمه.",
     "example": "«ارتفع سعر الخبز 20٪» — الارتفاع صحيح لكنه 10٪ وفي نوع واحد."},
    {"term": "مضلل", "kind": "core", "definition": "فيه معلومة صحيحة تُقدَّم بطريقة توحي بمعنى غير صحيح.",
     "example": "صورة حقيقية لازدحام قديم تُنشر على أنها من اليوم."},
    {"term": "خطأ", "kind": "core", "definition": "غير صحيح، ولا دليل على أن أحدًا صنعه عمدًا: قرار فُهم خطأً، أو تاريخ أو رقم غير دقيق.",
     "example": "«الامتحانات تبدأ الأحد» والجدول الرسمي يقول الثلاثاء."},
    {"term": "مفبرك", "kind": "core", "definition": "مختلق عمدًا من أساسه: لا حدث ولا تصريح ولا وثيقة بهذا المضمون، وصُنع ليخدع.",
     "example": "«بيان وزارة» لم تصدره الوزارة وبشعار منسوخ."},
    {"term": "غير مؤكد", "kind": "core", "definition": "لا تكفي الأدلة المتاحة للحكم بصحته أو بخطئه حتى الآن.",
     "example": "خبر عن قرار لم يُعلن رسميًا ولم تنفه الجهة المعنية."},
    {"term": "ساخر", "kind": "sub", "of": "مضلل", "definition": "محتوى كُتب للسخرية ثم تداوله الناس على أنه خبر حقيقي.",
     "example": "منشور من صفحة ساخرة عن «منع الشاي في الدوائر» يُتداول خبرًا."},
    {"term": "مجتزأ / خارج السياق", "kind": "sub", "of": "مضلل أو صحيح جزئيًا",
     "definition": "كلام أو صورة حقيقيان قُطعا من سياقهما فتغيّر معناهما.",
     "example": "مقطع من مقابلة يحذف الجملة التالية التي تنفي ما قبلها."},
    {"term": "عنوان مضلل", "kind": "sub", "of": "مضلل أو صحيح جزئيًا",
     "definition": "العنوان يقول ما لا يقوله متن الخبر.",
     "example": "عنوان «إلغاء التوجيهي» ومتن الخبر عن تعديل مادة واحدة."},
    {"term": "مُعدَّل رقميًا", "kind": "sub", "of": "مفبرك أو مضلل",
     "definition": "صورة أو فيديو أو وثيقة عُدّلت ببرامج التحرير (قص، لصق، تغيير نص).",
     "example": "لقطة شاشة لتغريدة غُيّر رقم فيها."},
    {"term": "مُولَّد بالذكاء الاصطناعي", "kind": "sub", "of": "مفبرك",
     "definition": "صورة أو صوت أو فيديو أنتجته أداة ذكاء اصطناعي ويُقدَّم على أنه حقيقي.",
     "example": "تسجيل صوتي مولَّد بصوت مسؤول لم يقله."},
    {"term": "خرافة", "kind": "sub", "of": "مفبرك أو مضلل",
     "definition": "معلومة شائعة متوارثة لا أساس علميًا أو تاريخيًا لها.",
     "example": "«شرب الماء الساخن يقتل الفيروس في الحلق»."},
]


class StandardsError(ValueError):
    pass


def check_sublabel(label: str, sublabel: str) -> str:
    s = (sublabel or "").strip()
    if not s:
        return ""
    if s not in SUBLABELS:
        raise StandardsError("التصنيف الفرعي غير معروف. اختر من القائمة أو اتركه فارغًا.")
    if label not in SUBLABELS[s]:
        raise StandardsError(f"التصنيف «{s}» يكون مع حكم {' أو '.join(f'«{x}»' for x in SUBLABELS[s])} فقط.")
    return s


def label_text(v: Verdict | None) -> str:
    """«مضلل (مجتزأ / خارج السياق)» أو الحكم وحده."""
    if v is None:
        return ""
    return f"{v.label} ({v.sublabel})" if getattr(v, "sublabel", "") else v.label


# ---------- إشعار التصحيح ----------

def correction_info(db: Session, c: Claim) -> dict | None:
    """آخر تصحيح للحكم المعتمد الحالي: ما كان وما صار ومتى. None إن لم يُصحَّح."""
    from marsad.models.org import Correction

    k = db.scalar(select(Correction).where(Correction.claim_id == c.id).order_by(Correction.at.desc(), Correction.id.desc()).limit(1))
    if k is None:
        return None
    return {"id": k.id, "at": k.at, "before": (k.before or {}).get("label", ""), "after": (k.after or {}).get("label", ""),
            "reason": k.reason or ""}


def correction_line(db: Session, c: Claim, tz=None) -> str:
    """«تصحيح بتاريخ 24/12/2026: كان الحكم «مفبرك» وصار «مضلل»» — يُكتب في كل ما يُصدَّر بعد التصحيح."""
    from marsad.core.arabic import date_ar

    k = correction_info(db, c)
    if k is None:
        return ""
    at = k["at"] if k["at"].tzinfo else k["at"].replace(tzinfo=timezone.utc)
    if tz is None:  # تاريخ التصحيح بتوقيت عمّان في كل مكان، فلا يختلف سطر البطاقة عن التقرير قرب منتصف الليل
        from zoneinfo import ZoneInfo

        tz = ZoneInfo("Asia/Amman")
    at = at.astimezone(tz)
    return f"تصحيح بتاريخ {date_ar(at)}: كان الحكم «{k['before']}» وصار «{k['after']}»."


# ---------- ClaimReview ----------

AUTHOR_KEY = "claimreview.author"


def author(db: Session) -> dict:
    """اسم الجهة ورابط موقعها كما يكتبهما المدير لـClaimReview (الاسم الافتراضي: اسم الجهة في الإعدادات)."""
    from marsad.core.branding import clean_org, org_display_name
    from marsad.rbac.service import get_setting

    s = get_setting(db, AUTHOR_KEY, {}) or {}
    return {"name": clean_org(s.get("name") or "") or org_display_name(db), "url": (s.get("url") or "").strip()}


def public_url_ok(url: str) -> bool:
    """رابط عام للمقال المنشور: http(s) وعنوان خارجي، لا عنوان البرنامج الداخلي."""
    from urllib.parse import urlparse

    u = urlparse((url or "").strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        return False
    h = u.hostname.lower()
    if h in ("localhost", "0.0.0.0") or h.endswith((".local", ".lan", ".internal")) or "." not in h:
        return False
    import ipaddress

    try:
        ip = ipaddress.ip_address(h)
        return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved)
    except ValueError:
        return True


def _iso(d: datetime | None) -> str | None:
    return d.date().isoformat() if d else None


RATING_EN = {"صحيح": "True", "صحيح جزئيًا": "Partly true", "مضلل": "Misleading", "خطأ": "False", "مفبرك": "Fabricated",
             "غير مؤكد": "Unproven"}
SPEAKER_TYPES = {"person": "شخص", "org": "جهة", "anon": "حساب مجهول"}
_ORG_WORDS = re.compile(r"وزار|هيئ|حكوم|دائر|بلدي|مديري|مؤسس|شرك|جامع|مجلس|نقاب|حزب|أمان|امان|قنا[ةه]|صحيف|جريد|موقع|وكال|منظم|جمعي|مركز|"
                        r"ministry|agency|company|council|party|news|channel|tv\b", re.I)
_ANON_WORDS = re.compile(r"مجهول|حساب|صفح[ةه]|مستخدم|ناشط|منشور|anonymous|account|user", re.I)


def claim_lang(c: Claim) -> str:
    """لغة نص الشائعة لـClaimReview والموجز (r4 B6): ما اختاره المحرر، وإلا من الحروف (عربية أم لاتينية)."""
    m = (c.meta or {}).get("lang")
    if m in ("ar", "en"):
        return m
    t = c.text or ""
    ar = len(re.findall(r"[\u0600-\u06FF]", t))
    lat = len(re.findall(r"[A-Za-z]", t))
    return "en" if lat > ar * 2 and lat >= 10 else "ar"


def speaker_type(c: Claim) -> str:
    """نوع قائل الادّعاء: ما اختاره المحرر، وإلا تخمين من الاسم («وزارة…» جهة، «حساب مجهول…» حساب مجهول)."""
    m = (c.meta or {}).get("speaker_type")
    if m in SPEAKER_TYPES:
        return m
    sp = (c.speaker or "").strip()
    if not sp:
        return ""
    if _ANON_WORDS.search(sp):
        return "anon"
    return "org" if _ORG_WORDS.search(sp) else "person"


def claimreview(db: Session, c: Claim, auth: dict | None = None) -> dict | None:
    """ClaimReview للحكم المعتمد الذي له رابط مقال منشور للعامة. لا يُكتب فيه عنوان البرنامج الداخلي أبدًا.
    بقواعد Google الحالية (r5 B12): claimReviewed قصير محايد (75 حرفًا)، وfirstAppearance وحده، ونوع القائل
    (شخص/جهة، ويُحذف للحساب المجهول) بعد فحص الخصوصية، ولغة الادّعاء نفسها."""
    from marsad.claims.core import RATING, current_verdict
    from marsad.models.claims import ClaimItem
    from marsad.models.monitoring import Item
    from marsad.observatory import public_out

    from marsad.claims import sensitivity

    v = current_verdict(c, approved_only=True)
    if v is None or not public_url_ok(v.published_url or ""):
        return None
    if sensitivity.blocks_public(db, c):  # تجريبية أو مرتبطة بتحقيق أو سرية: لا تُصدَّر (r1 #1)
        return None
    auth = auth or author(db)
    lang = claim_lang(c)
    first = db.get(Item, c.first_item_id) if c.first_item_id else None
    if first is None:
        first = db.scalars(select(Item).join(ClaimItem, ClaimItem.item_id == Item.id).where(ClaimItem.claim_id == c.id)
                           .order_by(Item.captured_at).limit(1)).first()
    name = (RATING_EN.get(v.label, v.label) if lang == "en" else v.sublabel or v.label)
    rating = {"@type": "Rating", "alternateName": name, "bestRating": 5, "worstRating": 1}
    if v.label in RATING:
        rating["ratingValue"] = RATING[v.label]
    org = {"@type": "Organization", "name": auth["name"]}
    if auth.get("url") and public_url_ok(auth["url"]):
        org["url"] = auth["url"]
    item = {"@type": "Claim", "datePublished": _iso(c.first_seen_at)}
    kind = speaker_type(c)
    if c.speaker and kind in ("person", "org"):
        who = public_out.clean(db, c, c.speaker, auto=True).strip()
        if who and who not in ("مواطن", "مواطنة", "شخص") and "محذوف" not in who:
            item["author"] = {"@type": "Person" if kind == "person" else "Organization", "name": who}
    if first is not None and first.url and public_url_ok(first.url):
        item["firstAppearance"] = {"@type": "CreativeWork", "url": first.url}
    item = {k: x for k, x in item.items() if x is not None}
    from marsad.newsroom.coalition import joint_author

    return {"@context": "https://schema.org", "@type": "ClaimReview", "url": v.published_url.strip(),
            "datePublished": _iso(v.approved_at), "claimReviewed": _public_claim(db, c), "reviewRating": rating,
            "author": joint_author(c, org),  # «حكم مشترك» مع مراصد شريكة وافقت كلها (K5 N6)
            "itemReviewed": item, "inLanguage": lang}


def _public_claim(db: Session, c: Claim) -> str:
    """نص الشائعة في ClaimReview: قصير محايد (دون «عاجل:» و«انشروها»)، دون أرقام وحسابات، وبقرارات المحرر في الأسماء،
    ويُجهَّل ما لم يُقرَّر فيه (يخرج آليًا). Google يفضّل أقل من 75 حرفًا."""
    from marsad.observatory import public_out

    return public_out.neutral_claim(db, c, 75, auto=True)


def claimreview_status(db: Session, c: Claim) -> dict:
    """للبطاقة: هل الحكم جاهز للتصدير، وما ينقصه بكلمات واضحة، ونوع القائل ولغة الشائعة (يختارهما المحرر)."""
    from marsad.claims.core import current_verdict

    m = c.meta or {}
    extra = {"speaker_type": speaker_type(c), "speaker_type_set": m.get("speaker_type", ""), "lang": claim_lang(c),
             "lang_set": m.get("lang", ""), "speaker": c.speaker or ""}
    v = current_verdict(c, approved_only=True)
    if v is None:
        return {"ready": False, "missing": "لا حكم معتمد بعد.", "published_url": "", **extra}
    inherited = bool((v.meta or {}).get("published_url_from"))
    hint = {"inherited": inherited, "inherited_hint": "رابط المقال من الحكم السابق — غيّره إن نشرتم مادة جديدة." if inherited else ""}
    from marsad.claims import sensitivity

    why = sensitivity.blocks_public(db, c)
    if why:
        return {"ready": False, "published_url": v.published_url or "", **hint, **extra, "missing": why}
    if not public_url_ok(v.published_url or ""):
        return {"ready": False, "published_url": v.published_url or "", **hint, **extra,
                "missing": "أضف رابط المقال المنشور على موقعكم (رابط عام يبدأ بـ https)؛ لا يُصدَّر ClaimReview دونه."}
    return {"ready": True, "missing": "", "published_url": v.published_url, **hint, **extra}


# ---------- لماذا اخترنا الادّعاء، والتواصل مع صاحبه (IFCN) ----------

CONTACT_CHANNELS = {"phone": "هاتف", "email": "بريد", "message": "رسالة على منصة", "visit": "زيارة", "other": "أخرى"}
CONTACT_RESULTS = {"replied": "ردّ", "no_reply": "لم يردّ", "declined": "رفض التعليق", "unreachable": "تعذّر الوصول إليه"}


def why_prefill(db: Session, c: Claim) -> str:
    """نص مقترح من بيانات الانتشار: كم ظهر، وفي كم مصدر، وعلى أي منصات. يعدّله الصحفي قبل الحفظ."""
    from marsad.core.arabic import count_ar
    from marsad.models.claims import ClaimItem
    from marsad.models.monitoring import Item, Source

    rows = db.execute(select(Item.outlet_id, Source.kind).join(ClaimItem, ClaimItem.item_id == Item.id)
                      .join(Source, Source.id == Item.source_id, isouter=True).where(ClaimItem.claim_id == c.id)).all()
    kinds_ar = {"telegram": "تيليغرام", "social": "مواقع التواصل", "youtube": "يوتيوب", "rss": "المواقع الإخبارية",
                "sitemap": "المواقع الإخبارية", "page": "المواقع الإخبارية", "gdelt": "وسائل إعلام خارجية"}
    intake = (c.meta or {}).get("intake") or {}
    forwarded = bool(intake.get("forwarded_many"))
    if not rows:
        if forwarded:
            return "وصلتنا رسالة معاد توجيهها كثيرًا على واتساب، أي أنها منتشرة، وتمسّ الشأن العام، فاخترنا التحقق منها."
        if intake.get("whatsapp"):
            return "وصلتنا رسالة على واتساب تمسّ الشأن العام، فاخترنا التحقق منها قبل أن تنتشر."
        return "ادّعاء وصلنا مباشرة ويمسّ الشأن العام، فاخترنا التحقق منه قبل أن ينتشر."
    outlets = {o for o, _ in rows if o}
    platforms = sorted({kinds_ar.get(k or "", "") for _, k in rows} - {""})
    parts = [f"ظهر {count_ar(len(rows), 'time')}"]
    if outlets:
        parts.append(f"في {count_ar(len(outlets), 'source')}")
    text = "اخترناه لأنه انتشر: " + " ".join(parts)
    if forwarded and "واتساب" not in platforms:
        platforms.append("واتساب (رسالة معاد توجيهها كثيرًا)")
    if platforms:
        text += f"، على {('، '.join(platforms[:-1]) + ' و' + platforms[-1]) if len(platforms) > 1 else platforms[0]}"
    return text + "، ويمسّ الشأن العام."


def ifcn(c: Claim) -> dict:
    m = c.meta or {}
    return {"why": m.get("why_chosen") or {}, "contact": m.get("claimant_contact") or {},
            "speaker_type": speaker_type(c), "speaker_type_set": m.get("speaker_type", ""), "lang": claim_lang(c), "lang_set": m.get("lang", "")}


# ---------- أزمنة الاستجابة ----------

def _aware(d: datetime | None) -> datetime | None:
    return None if d is None else (d if d.tzinfo else d.replace(tzinfo=timezone.utc))


def response_times(db: Session, c: Claim) -> dict:
    """أول ظهور ← أول نفي رسمي ← اعتماد الحكم، بالساعات. ما لم يحدث بعد يبقى فارغًا."""
    from marsad.claims.core import first_approved_at
    from marsad.models.monitoring import Item

    first = _aware(c.first_seen_at or c.created_at)
    denial = None
    if c.official_item_id:
        it = db.get(Item, c.official_item_id)
        if it is not None:
            denial = _aware(it.published_at or it.captured_at)
    offs = [_aware(e.added_at) for e in c.evidence if e.kind == "official"]
    if offs and (denial is None or min(offs) < denial):
        denial = min(offs)
    verdict = first_approved_at(c)

    def hours(a, b):
        return None if a is None or b is None else round(max(0.0, (b - a).total_seconds() / 3600), 1)

    return {"first_seen": first, "official": denial, "verdict": verdict,
            "to_official_h": hours(first, denial), "to_verdict_h": hours(first, verdict), "official_to_verdict_h": hours(denial, verdict)}


def hours_text(h: float | None) -> str:
    from marsad.core.arabic import count_ar

    if h is None:
        return "—"
    if h < 1:
        return count_ar(max(1, round(h * 60)), "minute")
    if h < 48:
        return count_ar(round(h), "hour")
    return count_ar(round(h / 24), "day")


# ---------- البيان التوضيحي (للتواصل الحكومي) ----------

def statement_template(db: Session, c: Claim, v: Verdict, org: str) -> str:
    """مسودة «بيان توضيحي» من الحكم المعتمد: الحقيقة أولًا، ثم ما يُتداول، ثم الحقيقة مرة أخرى (لا تكرار للكاذب في العنوان)."""
    from marsad.core.arabic import date_ar

    when = date_ar(_aware(c.first_seen_at or c.created_at)) if (c.first_seen_at or c.created_at) else ""
    fact = (v.explanation or "").strip()
    false = v.label in ("مفبرك", "خطأ", "مضلل", "صحيح جزئيًا")
    head = "بيان توضيحي"
    lines = [head, ""]
    if false:
        # «توضيح من الجهة: …» لا «توضّح/يوضّح الجهة أن…»: لا تذكير ولا تأنيث يتبع اسم الجهة، ولا «أن لم»
        lines.append(f"توضيح من {org}: {fact}" if fact else f"توضيح من {org} بشأن ما يُتداول.")
        lines += ["", f"يُتداول منذ {when} على بعض المنصات أن «{c.text}». "
                       f"وبعد التحقق تبيّن أن هذا {('غير صحيح' if v.label in ('مفبرك', 'خطأ') else 'غير دقيق')} ({label_text(v)})."]
        lines += ["", "ندعو إلى استقاء المعلومات من مصادرها الرسمية، وعدم تداول ما لم يُتحقق منه."]
    elif v.label == "صحيح":
        lines.append(f"تأكيد من {org}: ما يُتداول صحيح: «{c.text}».")
        if fact:
            lines += ["", fact]
    else:
        lines.append(f"متابعة من {org}: ما يُتداول عن «{c.text}» لم تكتمل أدلته للحكم عليه بعد.")
        if fact:
            lines += ["", fact]
    return "\n".join(lines).strip()


def statement(c: Claim) -> dict:
    return (c.meta or {}).get("statement") or {}


# ---------- نص المشاركة (كما في البطاقة، للحزمة الجاهزة) ----------

def share_text(d: dict, link: str = "") -> str:
    """نص المشاركة. البيانات من card_data تحمل النص الجاهز من القالب الواحد (public_out)؛ يُستعمل كما هو."""
    if d.get("share"):
        return d["share"] + (f"\n{link}" if link and link not in d["share"] else "")
    tone = "🔴" if d["label"] in ("مفبرك", "خطأ", "مضلل") else "🟢" if d["label"] == "صحيح" else "🟠"
    claim = d["claim"] if len(d["claim"]) <= 240 else d["claim"][:237] + "…"
    lines = [f"{tone} *نتيجة التحقق: {d.get('label_full') or d['label']}*", f"«{claim}»"]
    if d.get("correction"):
        lines.append(d["correction"])
    if d.get("explanation"):
        lines.append(d["explanation"])
    if d.get("how"):
        lines.append(f"كيف تحققنا: {d['how']}")
    if not (d.get("how") and d["grade"] in d["how"]):
        lines.append(f"درجة الدليل: {d['grade']}")
    lines.append(f"{d['org']} · {d['date']}")
    if link:
        lines.append(link)
    return "\n".join(lines)
