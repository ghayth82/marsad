"""قائمة «قبل النشر»: تذكير بما يُراجَع قبل اعتماد حكم على ادّعاء أو تصدير مسودة قصة.

- البنود يعدّلها المدير (الإعدادات). لكل بند: من علّمه ومتى.
- الإنهاء صريح: «أكملتُ القائمة» (كل البنود معلّمة) أو «تجاوز مع سبب». والوضع يختاره المدير:
  confirm (افتراضي): يُطلب أحدهما قبل الاعتماد أو التصدير، في الواجهة وفي الخادم (409 برسالة واضحة).
  warn: القائمة والتنبيهات تظهر فقط.
- تنبيهات آلية لبعض البنود: أرقام في النص لا توجد في أي دليل، أسماء أشخاص بلا مصدر، صور بلا مصدر معروف،
  وكلمات تدل على قاصرين أو ضحايا أو اتهام. هي تذكير لا حكم.
- إن تغيّر النص بعد الإكمال تُعاد القائمة إلى المراجعة.
- «قائمة تذكير وليست رأيًا قانونيًا».
"""

from __future__ import annotations

import hashlib
import json
import re

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from marsad.db import utcnow
from marsad.models import User
from marsad.models.desk import PrepublishCheck
from marsad.rbac.service import get_setting
from marsad.text import normalize_ar

DISCLAIMER = "قائمة تذكير وليست رأيًا قانونيًا."
SETTINGS_KEY = "prepublish.settings"
MODES = {"confirm": "تطلب «أكملتُ القائمة» أو «تجاوز مع سبب» قبل الاعتماد والتصدير",
         "warn": "تُعرض القائمة وتنبيهاتها فقط، دون طلب"}
DEFAULT_ITEMS = [
    {"key": "privacy", "label": "الخصوصية", "hint": "لا معلومات شخصية لا تخدم المصلحة العامة: عنوان، هاتف، حالة صحية، صور خاصة."},
    {"key": "minors", "label": "القاصرون", "hint": "لا اسم ولا صورة ولا تفصيل يكشف هوية طفل أو قاصر."},
    {"key": "victims", "label": "ضحايا الجرائم", "hint": "لا يُكشف اسم ضحية أو ما يدل عليها، خاصة في الجرائم الجنسية والعنف الأسري."},
    {"key": "defamation", "label": "التشهير", "hint": "كل اتهام لشخص أو جهة مسنود بدليل، ومصوغ بحذر (يُتهم، بحسب الوثيقة...)."},
    {"key": "quotes", "label": "نسبة الاقتباس لصاحبه", "hint": "كل اقتباس بنصه، ومنسوب لصاحبه بالاسم والصفة."},
    {"key": "numbers", "label": "الأرقام مطابقة للمصدر", "hint": "كل رقم في النص راجعته على مصدره، بالوحدة والتاريخ نفسيهما."},
    {"key": "names", "label": "الأسماء والألقاب", "hint": "الأسماء مكتوبة صحيحة، والمناصب والألقاب حالية لا سابقة."},
    {"key": "images", "label": "الصور: حقوقها وتعديلها", "hint": "حق النشر مضمون، والمصدر مذكور، ولا قصّ أو تعديل يغيّر المعنى."},
    {"key": "reply", "label": "حق الرد", "hint": "من يُتهم أو يُنتقد أُتيح له الرد، وذُكر رده أو امتناعه."},
    {"key": "no_private_names", "label": "لا تسمِّ ناشرًا فردًا",
     "hint": "لا نذكر اسم فرد عادي نشر الادّعاء أو شاركه (قانون الجرائم الإلكترونية 2023)؛ نصف المنشور لا صاحبه."},
    {"key": "truth_first", "label": "الحقيقة أولًا في العنوان",
     "hint": "لا تكرّر الادّعاء الكاذب في العنوان؛ ابدأ بالحقيقة، ثم ما يُتداول، ثم الحقيقة مرة أخرى."},
]
OTHER = "تنبيهات أخرى"


class CheckError(ValueError):
    pass


# ---------- الإعدادات ----------

def settings(db: Session) -> dict:
    s = get_setting(db, SETTINGS_KEY, {}) or {}
    items = s.get("items") or DEFAULT_ITEMS
    mode = s.get("mode") if s.get("mode") in MODES else "confirm"
    return {"items": items, "mode": mode, "modes": MODES, "disclaimer": DISCLAIMER}


MAX_ITEMS = 30


def clean_settings(items: list[dict], mode: str) -> dict:
    """بنود القائمة: 30 بندًا على الأكثر، ولا بندين بالاسم نفسه، ودون محارف تحكم."""
    from marsad.text import clean_input

    if mode not in MODES:
        raise CheckError("اختر طريقة عمل القائمة من الخيارين.")
    if len(items) > MAX_ITEMS:
        raise CheckError(f"القائمة {MAX_ITEMS} بندًا على الأكثر؛ قائمة أطول لا يراجعها أحد. احذف بعض البنود أو ادمجها.")
    out, keys, labels = [], set(), {}
    for i, it in enumerate(items):
        label = clean_input(it.get("label", ""))[:120]
        if not label:
            continue
        n = normalize_ar(label)
        if n in labels:
            raise CheckError(f"البند «{label}» مكرر (هو نفسه «{labels[n]}»). اترك واحدًا منهما.")
        labels[n] = label
        key = re.sub(r"[^a-z0-9_]", "", str(it.get("key") or "").lower())[:30] or f"item{i + 1}"
        while key in keys:
            key += "_"
        keys.add(key)
        out.append({"key": key, "label": label, "hint": clean_input(it.get("hint", ""))[:400]})
    if not out:
        raise CheckError("القائمة تحتاج بندًا واحدًا على الأقل.")
    return {"items": out, "mode": mode}


# ---------- النص والأدلة لكل هدف ----------

HUMAN_DATA = ("text", "quote", "summary", "transcript", "excerpt", "translation", "ocr_text", "caption", "description")


def _claim_material(db: Session, cid: int) -> dict | None:
    from marsad.models.claims import Claim
    from marsad.models.labs import MediaFile
    from marsad.models.monitoring import Item

    c = db.get(Claim, cid)
    if c is None:
        return None
    pending = [v for v in c.verdicts if v.status == "proposed"]
    text = "\n".join([c.text] + [v.explanation for v in pending if v.explanation])
    corpus, images = [], []
    item_ids = [e.item_id for e in c.evidence if e.item_id]
    items = {i.id: i for i in db.scalars(select(Item).where(Item.id.in_(item_ids or [-1])))}
    for e in c.evidence:
        # النصوص البشرية فقط: لا أرقام الملفات والإحداثيات والبصمات في بيانات الدليل الداخلية (فلا يُظن الرقم «موجودًا»)
        corpus += [e.title, e.note] + [str(v) for k, v in (e.data or {}).items() if k in HUMAN_DATA and isinstance(v, str)]
        if e.item_id and e.item_id in items:
            corpus += [items[e.item_id].title, items[e.item_id].text]
        mid = (e.data or {}).get("media_id")
        if mid and (e.data or {}).get("media_kind", "image") in ("image", "video", "keyframe"):
            mf = db.get(MediaFile, mid)
            if mf is not None and not (mf.url or mf.source_item_id or e.url):
                # اسم الملف لا ملخص فحصه (عنوان الدليل من المختبر ملخص بيانات الصورة كله)
                images.append((e.data or {}).get("filename") or mf.filename or f"دليل #{e.id}")
    # الأرقام الرسمية المطابقة للنص (جدول الأرقام الرسمية): رقم موجود هناك ليس «بلا مصدر»
    try:
        from marsad.tools import figures

        for f in figures.match(db, c.text):
            corpus.append(f"{f['official']:g}{'٪' if (f.get('unit') or '').strip() in ('٪', '%') else ''} {f['indicator']} {f.get('agency', '')}")
    except Exception:  # noqa: BLE001 — جدول الأرقام تذكير إضافي؛ تعذّره لا يمنع بقية الفحص
        pass
    # النص العام (الشرح المقترح و«كيف تحققنا»): يُفحص للخصوصية وللحقيقة أولًا بمعزل عن الأدلة
    public = [v.explanation for v in pending if v.explanation]
    try:
        from marsad.models.observatory import VerificationNote

        n = db.scalar(select(VerificationNote).where(VerificationNote.claim_id == c.id).order_by(VerificationNote.id.desc()).limit(1))
        if n is not None and (n.text or "").strip():
            public.append(n.text)
    except Exception:  # noqa: BLE001 — «كيف تحققنا» اختياري
        pass
    named = [e for e in c.evidence if e.kind != "note" and (e.url or e.item_id or e.file_path or e.sha256)]
    secret = []
    for e in c.evidence:
        conf = (e.data or {}).get("confidential") or ""
        if conf in ("described", "internal"):
            secret += [x for x in [(e.data or {}).get("source_name", ""), *name_candidates(f"{e.title}\n{e.note}")] if x]
    label = pending[-1].label if pending else (c.verdicts[-1].label if c.verdicts else "")
    return {"text": text, "hash_text": _claim_hash_text(db, c, pending), "legacy_hash_text": c.text,
            "has_pending": bool(pending), "has_approved": any(v.status == "approved" for v in c.verdicts), "corpus": "\n".join(x for x in corpus if x), "images": images,
            "speaker": c.speaker or "", "linked_contacts": _contact_entities(db, "claim", cid),
            "public_text": "\n".join(public), "claim_text": c.text, "label": label, "named_sources": len(named),
            "secondary_only": bool(named) and all((e.data or {}).get("source_level") == "secondary" for e in named),
            "has_media": bool(images) or any((e.data or {}).get("media_id") or (e.data or {}).get("image_sha") for e in c.evidence),
            "secret_names": secret}


def _claim_hash_text(db: Session, c, pending: list) -> str:
    """ما يُفحص تغيّره بعد إكمال القائمة (r1 #4): نص الشائعة، وحكم ما سيُعتمد وشرحه (المقترح، أو المعتمد إن لم يُقترح جديد)،
    و«كيف تحققنا». تصحيح بشرح أو حكم جديد يطلب القائمة من جديد، لا تغيير نص الشائعة وحده."""
    src = pending or [v for v in c.verdicts if v.status == "approved"][-1:]
    parts = [c.text] + [f"{v.label}|{v.sublabel or ''}|{v.explanation or ''}" for v in src]
    try:
        from marsad.models.observatory import VerificationNote

        n = db.scalar(select(VerificationNote).where(VerificationNote.claim_id == c.id).order_by(VerificationNote.id.desc()).limit(1))
        if n is not None and (n.text or "").strip():
            parts.append(n.text)
    except Exception:  # noqa: BLE001 — «كيف تحققنا» اختياري
        pass
    return "\n\x00".join(parts)


def is_stale(p, m: dict) -> bool:
    """تغيّر ما فُحص بعد إكمال القائمة؟ القوائم المكتملة قبل 27 ديسمبر حُفظت ببصمة نص الشائعة وحده: تبقى صالحة ما لم يُقترح حكم جديد."""
    if not (p and p.outcome and p.text_hash):
        return False
    if m.get("has_pending") is False and m.get("has_approved"):
        # لا حكم ينتظر الاعتماد: لا شيء يُطلب له إكمال جديد، والسجل بعد الاعتماد يبقى «أكملها…» أو «تجاوزها…»
        # («كيف تحققنا» يُكتب بالقالب بعد الاعتماد فيغيّر البصمة، وليس تغييرًا فيما رُوجع)
        return False
    if p.text_hash == text_hash(m["hash_text"]):
        return False
    return not (m.get("legacy_hash_text") is not None and not m.get("has_pending") and p.text_hash == text_hash(m["legacy_hash_text"]))


def _draft_material(db: Session, did: int) -> dict | None:
    from marsad.cases import core
    from marsad.models.cases import Case, CaseDocument, Draft

    d = db.get(Draft, did)
    if d is None:
        return None
    c = db.get(Case, d.case_id)
    content = core.dec(c, d.body_enc, {}) or {}
    body = content.get("body", "")
    corpus, images = [], []
    cited = set(core.draft_check(db, c, body)["cited_docs"]) if body else set()
    for doc in db.scalars(select(CaseDocument).where(CaseDocument.case_id == c.id)):
        try:
            corpus.append(json.dumps(core.dec(c, doc.text_enc, ""), ensure_ascii=False))
        except Exception:  # noqa: BLE001 — وثيقة لم تُقرأ بعد أو تعذّر فكها: لا تمنع بقية الفحص
            pass
        if doc.kind == "image" and doc.number in cited:
            images.append(f"[وثيقة {doc.number}]")
    return {"text": "\n".join([d.title or "", body]), "hash_text": body, "corpus": "\n".join(corpus), "images": images,
            "speaker": "", "linked_contacts": set()}


def _contact_entities(db: Session, kind: str, tid: int) -> set[int]:
    """الكيانات التي لها مصدر بشري مربوط بالادّعاء نفسه (أي مصدر استُشير فيه وربطه صاحبه بالكيان)."""
    from marsad.models.desk import ContactLink

    contacts = [x for x in db.scalars(select(ContactLink.contact_id).where(ContactLink.kind == kind, ContactLink.target_id == tid))]
    if not contacts:
        return set()
    return set(db.scalars(select(ContactLink.target_id).where(ContactLink.kind == "entity", ContactLink.contact_id.in_(contacts))))


def material(db: Session, kind: str, tid: int) -> dict | None:
    return _claim_material(db, tid) if kind == "claim" else _draft_material(db, tid) if kind == "draft" else None


def text_hash(text: str) -> str:
    return hashlib.sha256((text or "").strip().encode("utf-8")).hexdigest()


# ---------- التنبيهات الآلية ----------

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫", "01234567890123456789.")
_URL = re.compile(r"(?:https?://|www\.)\S+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|net|org|gov|edu|jo|info|io|me|ly|co)(?:/\S*)?", re.I)
_NUM = re.compile(r"(?<![\w.])(\d{1,3}(?:[,٬]\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(%|٪)?")


def numbers(text: str) -> list[tuple[str, float]]:
    """الأرقام في النص، دون ما في الروابط (أرقام المقالات والصفحات ليست أرقامًا تُراجع)."""
    t = _URL.sub(" ", (text or "").translate(_DIGITS))
    out, seen = [], set()
    for m in _NUM.finditer(t):
        raw = m.group(1)
        try:
            v = float(raw.replace(",", "").replace("٬", ""))
        except ValueError:
            continue
        pct = bool(m.group(2))
        if not pct and (v < 10 and "." not in raw):
            continue  # الأعداد الصغيرة (ثلاثة أيام، المرحلة 2) كثيرة الضجيج
        if not pct and float(v).is_integer() and 1900 <= v <= 2100:
            continue  # السنوات
        if v in seen:
            continue
        seen.add(v)
        out.append((raw + ("٪" if pct else ""), v))
    return out


def _words(t: str) -> list[str]:
    return normalize_ar(t).split()


MINORS = ["طفل", "طفلة", "أطفال", "طفلين", "قاصر", "قاصرة", "قاصرين", "تلميذ", "تلميذة", "رضيع", "رضيعة", "طالب مدرسة", "طالبة مدرسة"]
VICTIMS = ["ضحية", "ضحايا", "اغتصاب", "تحرش", "اعتداء جنسي", "المجني عليه", "المجني عليها", "عنف أسري", "قتيلة"]
ACCUSE = ["فساد", "فاسد", "اختلاس", "رشوة", "احتيال", "تزوير", "سرقة", "متهم", "متورط", "غسيل أموال", "غسل أموال"]
_AGE = re.compile(r"(?:عمره|عمرها|ابن|ابنة|بعمر|يبلغ من العمر|تبلغ من العمر)\s*(\d{1,2})\s*(?:عام|عاما|سنة|سنوات)")


def _found(text_norm: str, words: list[str]) -> list[str]:
    """الكلمات الموجودة في النص، بسوابقها (والطفل، بطفل) وتنوين النصب (طفلًا)."""
    from marsad.text import strip_prefix

    toks = text_norm.split()
    forms = set(toks) | {strip_prefix(t) for t in toks}
    forms |= {f[:-1] for f in list(forms) if f.endswith("ا") and len(f) > 3}
    padded = f" {text_norm} "
    hits = []
    for w in words:
        n = normalize_ar(w)
        if n and ((" " in n and f" {n} " in padded) or n in forms):
            hits.append(w)
    return hits


TITLES = ["الناطق", "الناطقة", "المتحدث", "المتحدثة", "الوزير", "الوزيرة", "النائب", "النائبة", "الدكتور", "الدكتورة", "د.",
          "المهندس", "المهندسة", "العميد", "اللواء", "العقيد", "المقدم", "الرائد", "الشيخ", "السيد", "السيدة", "الأستاذ", "الأستاذة",
          "المحامي", "المحامية", "الرئيس", "الرئيسة", "المدير", "المديرة", "الطبيب", "الطبيبة", "الإعلامي", "الإعلامية", "الفنان",
          "الفنانة", "المحافظ", "العين", "الأمين العام", "النقيب", "القاضي", "الباحث", "الباحثة", "الخبير", "الخبيرة"]
SAYS = ["قال", "قالت", "صرح", "صرحت", "أكد", "أكدت", "أوضح", "أوضحت", "أفاد", "أفادت", "ذكر", "ذكرت", "كشف", "كشفت",
        "أعلن", "أعلنت", "أضاف", "أضافت", "نفى", "نفت"]
# بعد «نفى» و«أكد» يأتي غالبًا مصدر لا اسم («نفى رفع السعر»، «أكد صدور القرار»)، وبعد «لم» فعل لا اسم:
# كلمات وأوزان شائعة ليست أسماء أشخاص، تُستبعد من الكلمة الأولى والثانية بعد حذف الواو والفاء والباء واللام
NOT_NAME_EXTRA = ["رفع", "خفض", "زيادة", "زياده", "صدور", "صدر", "يصدر", "تصدر", "وجود", "صحة", "صحه", "إلغاء", "الغاء", "إغلاق",
                  "اغلاق", "تعطيل", "تأجيل", "تاجيل", "منع", "فرض", "إصدار", "اصدار", "قرار", "نية", "نيه", "أي", "اي", "أية", "ايه",
                  "تلقي", "وقوع", "حدوث", "حصول", "تسجيل", "توقيف", "اعتقال", "وفاة", "وفاه", "إصابة", "اصابه", "سعر", "أسعار",
                  "اسعار", "يتم", "تم", "يكون", "تكون", "هناك", "هنالك", "يوجد", "توجد", "يجري", "جرى", "سيتم", "عدم", "انه", "انها",
                  "نهائيا", "قطعيا", "تماما", "مطلقا", "جملة", "جمله", "تفصيلا", "صحتها", "صحته"]
# كلمات تأتي بعد «قال» أو اللقب وليست أسماء
NOT_NAME = {normalize_ar(w) for w in [
    "إن", "أن", "ان", "إنه", "أنه", "انه", "إنها", "أنها", "انها", "في", "على", "عن", "من", "إلى", "الى", "مع", "لـ", "له", "لها",
    "لنا", "هذا", "هذه", "ذلك", "تلك", "إنهم", "أنهم", "بأن", "بان", "بعد", "قبل", "مصدر", "مصادر", "مسؤول", "مسؤولة", "مسؤولون",
    "شهود", "شاهد", "متحدث", "متحدثة", "وزير", "وزيرة", "رئيس", "مدير", "مديرة", "ناطق", "عضو", "نائب", "خبير", "خبراء", "باحث",
    "أحد", "احد", "بيان", "تقرير", "مصدرا", "مسؤولا", "اليوم", "أمس", "امس", "غدا", "صباح", "مساء", "خلال", "حول", "باسم", "لدى",
    "كل", "بعض", "جميع", "عدد", "نحو", "أكثر", "اكثر", "أقل", "اقل", "الذي", "التي", "ما", "لا", "لم", "لن", "قد", "كان", "كانت",
    "يوم", "عام", "سنة", "شهر", "رسمي", "رسميا", "مطلع", "مطلعة", "إنما", "حيث", "كما", "أيضا", "ايضا"]}
NOT_NAME |= {normalize_ar(w) for w in NOT_NAME_EXTRA}
_AR_WORD = re.compile(r"^[\u0621-\u064A]{2,}$")
# أوزان المصادر والأفعال المضارعة الشائعة: «تعطيل»، «ارتفاع»، «انقطاع»، «استيراد»، «يتداول»
_MASDAR = re.compile(r"^(?:ت[^ي]{2}ي[^ا]|ا[^ا]ت[^ا]{1}ا[^ا]|ان[^ا]{2}ا[^ا]|است[^ا]{2}ا[^ا]|يت[^ا]{3,}|تت[^ا]{3,})$")


def _bare(n: str) -> str:
    """الكلمة الموحّدة دون الواو أو الفاء أو الباء أو اللام الملتصقة («ولم» ← «لم»، «بالناطق» ← «الناطق»)."""
    for p in ("وال", "فال", "بال", "لل", "كال"):
        if n.startswith(p) and len(n) - len(p) >= 2:
            return "ال" + n[len(p):] if p != "لل" else "ال" + n[2:]
    if n[:1] in ("و", "ف", "ب", "ل") and len(n) >= 3 and (n[1:] in NOT_NAME or len(n) >= 5):
        return n[1:]
    return n


def _not_name(n: str) -> bool:
    b = _bare(n)
    return n in NOT_NAME or b in NOT_NAME or bool(_MASDAR.match(n)) or b.startswith("ال")


def name_candidates(text: str) -> list[str]:
    """أسماء أشخاص محتملة ليست في جدول الأشخاص: لقب ثم اسمان («الناطق أحمد خالد»)، أو فعل قول ثم اسمان
    («قال أحمد خالد»). تخمين للتذكير فقط: الاسم الأول لا يبدأ بـ«ال» وليس من كلمات الربط والصفات الشائعة."""
    raw = _URL.sub(" ", text or "").split()
    toks = [re.sub(r"[^\u0621-\u064A.]", "", t) for t in raw]
    stop = [bool(re.search(r"[،,؛;:.!؟?»«\"()]$", t)) for t in raw]  # الاسم لا يتجاوز فاصلة أو نقطة
    norm = [normalize_ar(t) for t in toks]
    titles = {normalize_ar(t) for t in TITLES}
    says = {normalize_ar(t) for t in SAYS}
    out: list[str] = []

    def take(i: int) -> None:
        if i + 1 >= len(toks):
            return
        a, b = toks[i], toks[i + 1]
        if not (_AR_WORD.match(a) and _AR_WORD.match(b)) or stop[i]:
            return
        if norm[i].startswith("ال") or _not_name(norm[i]) or (norm[i + 1] in NOT_NAME or _bare(norm[i + 1]) in NOT_NAME) \
                or norm[i] in titles or norm[i + 1] in says or _MASDAR.match(norm[i + 1]):
            return
        name = f"{a} {b}"
        if name not in out:
            out.append(name)

    for i, w in enumerate(norm):
        w2 = w[1:] if w[:1] in ("و", "ف") and w[1:] in (titles | says) else w
        if w2 in titles:
            j = i + 1
            skipped = 0
            # «الناطق الرسمي باسم الوزارة أحمد خالد»: يُتخطى ما بين اللقب والاسم (حتى ثلاث كلمات)،
            # إلا فاصلة أو نقطة بعد اللقب أو ما يليه: «الناطق باسم الحكومة، رفع السعر» لا اسم فيه
            broken = stop[i]
            while j < len(norm) and skipped < 3 and not broken and (norm[j].startswith("ال") or norm[j] == "باسم"):
                broken = stop[j]
                j += 1
                skipped += 1
            if not broken:
                take(j)
        elif w2 in says:
            take(i + 1)
    return out


def hints(db: Session, kind: str, m: dict) -> list[dict]:
    from marsad.models.analysis import Entity
    from marsad.text import strip_prefix

    out: list[dict] = []
    text, corpus = m["text"], m["corpus"]
    corpus_nums = {v for _, v in numbers(corpus)}
    cn = normalize_ar(corpus)
    # الأدلة بسوابقها ودونها: «بالناطق أحمد خالد» في الدليل تطابق «الناطق أحمد خالد» في النص
    corpus_norm = f" {cn} {' '.join(_bare(t) for t in cn.split())} {' '.join(strip_prefix(t) for t in cn.split())} "
    where = "الأدلة" if kind == "claim" else "وثائق التحقيق"
    missing = [s for s, v in numbers(text) if v not in corpus_nums]
    if missing:
        out.append({"item": "numbers", "text": f"أرقام في النص لا نجدها في {where}: {'، '.join(missing[:8])}. راجعها على مصدرها.",
                    "values": missing[:20]})
    toks = _words(text)
    grams = {" ".join(toks[i:i + n]) for n in (2, 3, 4) for i in range(len(toks) - n + 1)}
    people = []
    if grams:
        for e in db.scalars(select(Entity).where(Entity.kind == "person", Entity.norm.in_(list(grams)[:3000]))):
            if f" {e.norm} " not in corpus_norm and e.id not in m["linked_contacts"]:
                people.append(e.name)
    known = {normalize_ar(p) for p in people}
    for cand in name_candidates(text):
        n = normalize_ar(cand)
        if n not in known and f" {n} " not in corpus_norm and not any(n in k or k in n for k in known):
            people.append(cand)
            known.add(n)
    if people:
        out.append({"item": "names", "text": f"أسماء أشخاص في النص بلا مصدر في {where}: {'، '.join(sorted(set(people))[:8])}. "
                                             "تأكد من كتابتها وصفتها ومن مصدر ما يُنسب إليها.", "values": sorted(set(people))[:20]})
    if m["images"]:
        out.append({"item": "images", "text": f"صور أو مقاطع بلا مصدر معروف: {'، '.join(m['images'][:6])}. من التقطها؟ وهل يحق نشرها؟ وهل عُدّلت؟",
                    "values": m["images"][:20]})
    tn = normalize_ar(text)
    minors = _found(tn, MINORS) + [f"عمره {a}" for a in _AGE.findall(text.translate(_DIGITS)) if int(a) < 18]
    if minors:
        out.append({"item": "minors", "text": f"يذكر النص قاصرًا ({'، '.join(minors[:4])}): هل يمكن التعرف عليه من الاسم أو الصورة أو التفاصيل؟"})
    victims = _found(tn, VICTIMS)
    if victims:
        out.append({"item": "victims", "text": f"يذكر النص ضحية ({'، '.join(victims[:4])}): هل يُكشف اسمها أو ما يدل عليها؟"})
    accuse = _found(tn, ACCUSE)
    if accuse:
        out.append({"item": "defamation", "text": f"في النص اتهام ({'، '.join(accuse[:4])}): هل هو مسنود بدليل ومصوغ بحذر؟"})
        out.append({"item": "reply", "text": "النص يتهم طرفًا: هل أُتيح له حق الرد، وذُكر رده أو امتناعه؟"})
    if re.search(r"«[^»]{3,}»|\"[^\"]{3,}\"", text) and kind == "claim" and not m["speaker"].strip():
        out.append({"item": "quotes", "text": "في النص اقتباس، ولم يُسجَّل القائل في الادّعاء: من قاله وبأي صفة؟"})
    if kind == "claim":
        out += _claim_public_hints(m)
    return out


FALSE_LABELS = {"مفبرك", "خطأ", "مضلل"}


def _claim_public_hints(m: dict) -> list[dict]:
    """تنبيهات على النص العام وحده (الشرح و«كيف تحققنا»)، بمعزل عن الأدلة: فرد عادي مسمّى، الحقيقة أولًا، مصدر واحد."""
    from marsad.observatory import privacy

    out: list[dict] = []
    pub = m.get("public_text") or ""
    if pub:
        flagged = list(dict.fromkeys(h["text"] for h in privacy.scan(pub)))
        if flagged:
            out.append({"item": "no_private_names", "text": f"في الشرح أو «كيف تحققنا» اسم قد يكون لفرد عادي: {'، '.join(flagged[:6])}. "
                                                              "صف المنشور لا صاحبه («نشر حساب على فيسبوك…»).", "values": flagged[:20]})
        leaked = [x for x in dict.fromkeys(m.get("secret_names") or []) if x and normalize_ar(x) in normalize_ar(pub)]
        if leaked:
            out.append({"item": "privacy", "text": f"اسم مصدر سرّي أو داخلي ظهر في النص العام: {'، '.join(leaked[:4])}. "
                                                   "استبدله بالوصف الذي اخترته للدليل.", "values": leaked[:10]})
    if m.get("label") in FALSE_LABELS and pub:
        claim_w = [w for w in normalize_ar(m.get("claim_text") or "").split() if len(w) > 2][:12]
        first = normalize_ar(re.split(r"[.!؟?\n]", pub.strip(), maxsplit=1)[0]).split()[:12]
        if claim_w and first and len(set(first) & set(claim_w)) >= max(3, int(0.6 * min(len(first), len(claim_w)))):
            out.append({"item": "truth_first", "text": "أول جملة في الشرح تكرّر الادّعاء الكاذب. ابدأ بالحقيقة (ما ثبت)، ثم «ما يُتداول»، ثم الحقيقة مرة أخرى."})
    n = m.get("named_sources")
    if n == 1:
        out.append({"item": "sources", "text": "الحكم يستند إلى مصدر واحد مسمّى. قاطِع العناصر الأساسية بمصدر ثانٍ إن أمكن."})
    if m.get("secondary_only"):
        out.append({"item": "sources", "text": "كل أدلتك مصادر ثانوية (أخبار تنقل عن الجهة). ابحث عن المصدر الأولي: بيان الجهة نفسها أو الوثيقة."})
    return out


# بنود لا تنطبق على كل محتوى: تُعرض «لا ينطبق (سُجّل آليًا)» ولا تُطلب للإكمال، ويمكن فتحها وتعليمها
def not_applicable(kind: str, m: dict, hs: list[dict]) -> dict[str, str]:
    if kind != "claim":
        return {}
    hit = {h["item"] for h in hs}
    tn = normalize_ar(f"{m.get('text', '')}\n{m.get('public_text', '')}")
    out = {}
    if "minors" not in hit:
        out["minors"] = "لا يذكر النص طفلًا أو قاصرًا أو عمرًا تحت 18"
    if "victims" not in hit:
        out["victims"] = "لا يذكر النص ضحية جريمة"
    if not m.get("has_media") and "images" not in hit:
        out["images"] = "لا صور ولا مقاطع في الأدلة"
    if "defamation" not in hit and not re.search(r"(متهم|يتهم|اتهام|فساد|احتيال)", tn):
        out["defamation"] = "لا اتهام لشخص أو جهة في النص"
    if "reply" not in hit and not (m.get("speaker") or "").strip() and "defamation" in out:
        out["reply"] = "لا طرف مُتهم ولا قائل مسجّل"
    if "quotes" not in hit and not re.search(r"«[^»]{3,}»|\"[^\"]{3,}\"", f"{m.get('text', '')}\n{m.get('public_text', '')}"):
        out["quotes"] = "لا اقتباس في النص"
    return out


# ---------- الحالة ----------

# الخادم يفرض وضع «اطلب» عند الاعتماد والتصدير. (اختبارات قديمة تعتمد مباشرة تعطّله؛ اختبارات الفرض تشغّله.)
SERVER_GATE = True


def get(db: Session, kind: str, tid: int, lock: bool = False) -> PrepublishCheck | None:
    q = select(PrepublishCheck).where(PrepublishCheck.kind == kind, PrepublishCheck.target_id == tid)
    if lock:
        q = q.with_for_update()  # PostgreSQL: صف واحد يعدّله طلب واحد في كل لحظة (SQLite يسلسل الكتابة أصلًا)
    return db.scalar(q)


def get_or_create(db: Session, kind: str, tid: int) -> PrepublishCheck:
    """الصف مقفول للتعديل. طلبان متزامنان على قائمة جديدة: الثاني يجد صف الأول بدل خطأ التكرار."""
    p = get(db, kind, tid, lock=True)
    if p is None:
        try:
            with db.begin_nested():
                p = PrepublishCheck(kind=kind, target_id=tid, state={}, history=[])
                db.add(p)
                db.flush()
        except IntegrityError:
            p = get(db, kind, tid, lock=True)
            if p is None:
                raise
    return p


def required(db: Session, kind: str, tid: int) -> dict | None:
    """None: يُسمح بالاعتماد أو التصدير. وإلا: جسم رد 409 برسالة عربية وحقل تعرف به الواجهة أن تُظهر القائمة."""
    if not SERVER_GATE or settings(db)["mode"] != "confirm":
        return None
    m = material(db, kind, tid)
    if m is None:
        return None
    p = get(db, kind, tid)
    stale = is_stale(p, m)
    if p is not None and p.outcome and not stale:
        return None
    what = "اعتماد الحكم" if kind == "claim" else "التصدير"
    lead = "تغيّر النص بعد إكمال قائمة «قبل النشر»، فراجعها من جديد، ثم" if stale else "راجع قائمة «قبل النشر»، ثم"
    return {"detail": f"قبل {what}: {lead} اضغط «أكملتُ القائمة» أو «تجاوز مع سبب».",
            "prepublish_required": True, "kind": kind, "target_id": tid, "stale": stale}


def _log(p: PrepublishCheck, user: User, what: str) -> None:
    p.history = [*(p.history or []), {"at": utcnow().isoformat(), "by": user.id, "what": what}][-200:]
    p.updated_at = utcnow()


def tick(db: Session, user: User, kind: str, tid: int, key: str, done: bool) -> PrepublishCheck:
    st = settings(db)
    labels = {i["key"]: i["label"] for i in st["items"]}
    if key not in labels:
        raise CheckError("بند غير موجود في القائمة.")
    p = get_or_create(db, kind, tid)
    p.state = {**(p.state or {}), key: {"done": bool(done), "by": user.id, "at": utcnow().isoformat()}}
    if not done and p.outcome == "completed":
        p.outcome, p.decided_by, p.decided_at = "", None, None
    _log(p, user, f"{'علّم' if done else 'أزال علامة'} «{labels[key]}»")
    return p


def complete(db: Session, user: User, kind: str, tid: int, m: dict) -> PrepublishCheck:
    st = settings(db)
    p = get_or_create(db, kind, tid)
    na = not_applicable(kind, m, hints(db, kind, m))
    left = [i["label"] for i in st["items"] if i["key"] not in na and not (p.state or {}).get(i["key"], {}).get("done")]
    if left:
        raise CheckError("بنود لم تُعلَّم بعد: " + "، ".join(left) + ". علّمها، أو اختر «تجاوز مع سبب».")
    p.outcome, p.reason, p.decided_by, p.decided_at = "completed", "", user.id, utcnow()
    p.text_hash = text_hash(m["hash_text"])
    _log(p, user, "أكمل القائمة")
    return p


def review_all(db: Session, user: User, kind: str, tid: int, m: dict) -> PrepublishCheck:
    """«راجعتُها كلها» (E4): يعلّم كل بند ينطبق ولم يُعلَّم باسم المحرّر، ثم يُكمل القائمة. البنود تبقى ظاهرة،
    وما علّمه زميل قبله يبقى باسمه. ما «لا ينطبق» لا يُعلَّم."""
    st = settings(db)
    na = not_applicable(kind, m, hints(db, kind, m))
    p = get_or_create(db, kind, tid)
    now = utcnow().isoformat()
    state = dict(p.state or {})
    ticked = 0
    for i in st["items"]:
        if i["key"] in na or (state.get(i["key"]) or {}).get("done"):
            continue
        state[i["key"]] = {"done": True, "by": user.id, "at": now}
        ticked += 1
    p.state = state
    _log(p, user, f"راجع البنود كلها ({ticked} علّمها دفعة واحدة)" if ticked else "راجع البنود كلها")
    return complete(db, user, kind, tid, m)


def counts(view_: dict) -> dict:
    """ما يُعدّ في كل مكان: البنود التي تنطبق وحدها (r2 P2-5)، فلا يظهر «0 من 11» و«0 من 5» معًا."""
    app = [i for i in view_["items"] if not i.get("na")]
    return {"done": sum(1 for i in app if i["done"]), "total": len(app)}


def override(db: Session, user: User, kind: str, tid: int, reason: str, m: dict) -> PrepublishCheck:
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise CheckError("اكتب سبب التجاوز (خمسة أحرف على الأقل). يُحفظ مع اسمك.")
    p = get_or_create(db, kind, tid)
    p.outcome, p.reason, p.decided_by, p.decided_at = "override", reason[:2000], user.id, utcnow()
    p.text_hash = text_hash(m["hash_text"])
    _log(p, user, f"تجاوز القائمة: {reason[:200]}")
    return p


def view(db: Session, kind: str, tid: int, m: dict) -> dict:
    st = settings(db)
    p = get(db, kind, tid)
    state = (p.state if p else {}) or {}
    ids = {v.get("by") for v in state.values() if isinstance(v, dict)} | ({p.decided_by} if p else set())
    ids |= {h.get("by") for h in (p.history if p else []) or []}
    ids.discard(None)
    names = {u.id: u.full_name or u.email.split("@")[0] for u in db.scalars(select(User).where(User.id.in_(ids or {-1})))}
    hs = hints(db, kind, m)
    from marsad.deskx.reply_right import prepublish_hints

    hs += prepublish_hints(db, kind, tid, hs)  # حق الرد، والحدث الجاري، والحفظ والمراجعة القانونية
    na = not_applicable(kind, m, hs)
    keys = {i["key"] for i in st["items"]}
    items = []
    for i in st["items"]:
        s = state.get(i["key"]) or {}
        items.append({**i, "done": bool(s.get("done")), "by": names.get(s.get("by"), "") if s.get("done") else "",
                      "at": s.get("at") if s.get("done") else None, "hints": [h for h in hs if h["item"] == i["key"]],
                      "na": na.get(i["key"], "")})
    other = [h for h in hs if h["item"] not in keys]
    stale = is_stale(p, m)
    outcome = (p.outcome if p else "") if not stale else ""
    return {"kind": kind, "target_id": tid, "mode": st["mode"], "disclaimer": DISCLAIMER, "items": items, "other_hints": other,
            "hint_count": len(hs), "outcome": outcome, "stale": stale, "reason": p.reason if p and outcome == "override" else "",
            "decided_by": names.get(p.decided_by, "") if p and outcome else "", "decided_at": p.decided_at.isoformat() if p and outcome and p.decided_at else None,
            "ready": st["mode"] == "warn" or bool(outcome),
            "history": [{**h, "by_name": names.get(h.get("by"), "")} for h in ((p.history if p else []) or [])][-30:]}
