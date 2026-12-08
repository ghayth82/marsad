"""محافظة الادّعاء وموضوعه: اقتراح من النص بقائمة أسماء المحافظات والمدن والبلدات وكلمات الموضوعات.

المطابقة على النص الموحّد (normalize_ar: الهمزات والتاء المربوطة والألف المقصورة والتشكيل)، فتطابق «إربد» و«اربد»
و«بإربد» و«لإربد». الاقتراح يُعرض على الصحفي ويستطيع تغييره؛ اختياره هو المعتمد في الخريطة والنشرة.

أسماء تُشبه كلمات عامة (مثل «سحاب» و«الأزرق» و«البقعة» و«الحصن» و«المشارع») لا تُقبل إلا في عبارة واضحة (مثل «مخيم البقعة»
أو «في سحاب»). «عمان» تُستبعد بعد «سلطنة» و«مسقط»، و«العقبة» في «العقبة أمام…»، و«العاصمة» قبل صفة بلد آخر.
كلمات الموضوع تُطابق ببداية الكلمة ونهايتها (لاحقة شائعة فقط)، مع استثناءات سياقية: «ما صحة»، «علاوة على»، «غاز مسيل».
"""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from marsad.db import utcnow
from marsad.models.claims import Claim
from marsad.models.observatory import ClaimPlace
from marsad.text import normalize_ar

GOVERNORATES = ["عمّان", "إربد", "الزرقاء", "البلقاء", "المفرق", "جرش", "عجلون", "مادبا", "الكرك", "الطفيلة", "معان", "العقبة"]
TOPICS = ["التعليم", "الرواتب", "الصحة", "الطقس", "الأمن", "الاقتصاد", "الخدمات", "أخرى"]

# المحافظة ← أسماؤها ومدنها وبلداتها وألويتها (تُكتب كما تُكتب عادة؛ التوحيد يتكفل بالهمزات والتاء المربوطة)
GAZETTEER: dict[str, list[str]] = {
    "عمّان": ["عمّان", "العاصمة", "العاصمة عمان", "في سحاب", "أمانة عمان", "وادي السير", "لواء سحاب", "مدينة سحاب", "ناعور", "الموقر", "أبو نصير",
              "صويلح", "ماركا", "طبربور", "خلدا", "الجبيهة", "القويسمة", "أم أذينة", "عبدون", "الشميساني", "تلاع العلي",
              "المقابلين", "جبل عمان", "اللويبدة", "الأشرفية", "مرج الحمام", "شفا بدران", "أبو علندا", "الهاشمي الشمالي",
              "جبل الحسين", "مخيم الوحدات", "أم السماق", "دابوق", "خريبة السوق", "الجويدة"],
    "إربد": ["إربد", "الرمثا", "بني كنانة", "الكورة", "دير أبي سعيد", "الأغوار الشمالية", "لواء المشارع", "بلدة المشارع", "بلدة الحصن",
             "مدينة الحصن", "مخيم الحصن", "كفر يوبا",
             "بيت راس", "الشونة الشمالية", "المزار الشمالي", "سحم", "حوارة", "ملكا", "أم قيس", "الطرة", "النعيمة", "كفرسوم"],
    "الزرقاء": ["الزرقاء", "الرصيفة", "الضليل", "الظليل", "بيرين", "عوجان", "منطقة الأزرق", "في الأزرق", "مدينة الأزرق", "واحة الأزرق",
                "مخيم الأزرق", "الهاشمية الزرقاء", "مخيم حطين", "جريبا"],
    "البلقاء": ["البلقاء", "السلط", "الشونة الجنوبية", "دير علا", "عين الباشا", "الفحيص", "ماحص", "مخيم البقعة", "في البقعة", "وادي شعيب",
                "العارضة", "الكرامة الشونة"],
    "المفرق": ["المفرق", "الرويشد", "الصفاوي", "أم الجمال", "الخالدية", "سما السرحان", "بلعما", "الزعتري", "مخيم الزعتري",
               "حوشا", "صبحا", "البادية الشمالية", "رحاب المفرق"],
    "جرش": ["جرش", "برما", "المصطبة", "ساكب", "الكتة", "كفر خل", "مخيم غزة جرش", "مخيم سوف"],
    "عجلون": ["عجلون", "عنجرة", "كفرنجة", "عرجان", "عين جنا", "راسون", "اشتفينا"],
    "مادبا": ["مادبا", "ذيبان", "مليح", "ماعين", "جبل نيبو"],
    "الكرك": ["الكرك", "المزار الجنوبي", "غور الصافي", "الأغوار الجنوبية", "القطرانة", "فقوع", "بلدة أدر", "الربة", "لواء القصر",
              "غور المزرعة", "الموجب"],
    "الطفيلة": ["الطفيلة", "بصيرا", "الحسا", "العيص", "عين البيضاء"],
    "معان": ["معان", "البتراء", "وادي موسى", "الشوبك", "الجفر", "المريغة", "أذرح", "لواء الحسينية"],
    "العقبة": ["العقبة", "القويرة", "وادي رم", "الديسة", "خليج العقبة", "ميناء العقبة", "الريشة"],
}

TOPIC_WORDS: dict[str, list[str]] = {
    "التعليم": ["توجيهي", "مدارس", "مدرسة", "المدرسي", "طلاب", "طلبة", "طالبة", "جامعة", "جامعات", "الجامعي", "امتحان", "امتحانات",
                "وزارة التربية", "التعليم", "معلمين", "معلم", "المعلمات", "منهاج", "مناهج", "القبول الموحد", "شهادة الثانوية",
                "العام الدراسي", "الفصل الدراسي", "دوام المدارس"],
    "الرواتب": ["رواتب", "راتب", "أجور", "الأجر", "المتقاعدين", "متقاعد", "التقاعد", "الضمان الاجتماعي", "علاوة", "علاوات",
                "صرف الرواتب", "موظفي القطاع العام", "زيادة الرواتب", "الحد الأدنى للأجور", "منحة", "إضراب", "اعتصام"],
    "الصحة": ["صحة", "الصحي", "الصحية", "وزارة الصحة", "مستشفى", "مستشفيات", "وباء", "فيروس", "لقاح", "مطعوم", "كورونا", "إصابات", "دواء",
              "أدوية", "أطباء", "طبيب", "مرض", "أمراض", "الغذاء والدواء", "تسمم", "عدوى"],
    "الطقس": ["طقس", "منخفض", "ثلوج", "ثلج", "أمطار", "مطر", "الأرصاد", "عاصفة", "موجة حر", "موجة حارة", "صقيع", "سيول",
              "فيضان", "غبار", "درجات الحرارة", "كتلة هوائية", "تساقط"],
    "الأمن": ["الأمن العام", "شرطة", "جريمة", "جرائم", "قتل", "سرقة", "اعتقال", "القبض", "مخدرات", "حادث", "حوادث",
              "إطلاق نار", "الدرك", "المخابرات", "انفجار", "مداهمة", "اختطاف", "خطف", "الدفاع المدني", "حريق", "حرائق"],
    "الاقتصاد": ["أسعار", "سعر", "محروقات", "بنزين", "ديزل", "سولار", "ضرائب", "ضريبة", "الدينار", "البنك المركزي", "تضخم",
                 "استثمار", "دعم الخبز", "الخبز", "غاز", "اسطوانة الغاز", "جمارك", "رسوم", "البطالة", "قروض", "الموازنة"],
    "الخدمات": ["الكهرباء", "المياه", "انقطاع", "الإنترنت", "الاتصالات", "الطرق", "النقل", "الباصات", "البلدية", "الصرف الصحي",
                "فاتورة", "فواتير", "النفايات", "المواصلات", "الأحوال المدنية", "جوازات"],
}

# قبل الاسم: «و/ف» ثم «ب/ل/ك» اختياريًا. الحد بعده: نهاية كلمة.
_PRE = r"(?:^|(?<=\s))(?:و|ف)?(?:ب|ل|ك)?"


def _variants(name: str) -> list[str]:
    n = normalize_ar(name)
    out = [re.escape(n)]
    if n.startswith("ال"):  # «للزرقاء» = لـ + زرقاء (تسقط الألف)
        out.append("لل" + re.escape(n[2:]))
    return out


def _place_rx(name: str) -> re.Pattern:
    return re.compile(_PRE + "(?:" + "|".join(_variants(name)) + r")(?=\s|$)")


# بعد كلمة الموضوع: لاحقة شائعة (جمع أو ضمير أو نسبة) ثم نهاية الكلمة، فلا تطابق «صحة» داخل «صحيفة»
_SUFFIX = r"(?:ات|ون|ين|ان|ها|هم|هن|ه|نا|كم|يه|ي)?(?=\s|$)"


def _topic_rx(word: str) -> re.Pattern:
    n = normalize_ar(word)
    stem = n[2:] if n.startswith("ال") and len(n) > 4 else n
    return re.compile(r"(?:^|(?<=\s))(?:و|ف)?(?:ب|ل|ك)?(?:ال|لل)?" + re.escape(stem) + _SUFFIX)


# كلمات تشبه كلمة موضوع ولا تعنيه
_NOT_TOPIC = {"رسومات", "الرسومات", "سعرات", "السعرات", "غازي", "غازيه", "صحيح", "طالب"}
_PREV_NOT = {"صحه": {"ما", "مدي", "لا", "عدم", "حول", "تاكيد", "تؤكد", "يؤكد", "تنفي", "ينفي", "نفي"}}  # «ما صحة الخبر»
_NEXT_NOT = {"علاوه": {"علي"}, "غاز": {"مسيل"}}  # «علاوة على ذلك»، «غاز مسيل للدموع»


def _topic_ok(t: str, start: int, end: int, stem: str) -> bool:
    w = t[start:end].strip()
    if w in _NOT_TOPIC:
        return False
    before = t[:start].split()
    after = t[end:].split()
    core = stem[2:] if stem.startswith("ال") else stem
    if core in _PREV_NOT and before and before[-1] in _PREV_NOT[core]:
        return False
    if core in _NEXT_NOT and after and after[0] in _NEXT_NOT[core]:
        return False
    return True


# أسماء أماكن تشبه كلمات عامة في سياقها: «العقبة أمام الحكومة»، «مسقط عمان»، «العاصمة السورية»
_PLACE_NEXT_NOT = {"العقبه": {"امام", "الكبري", "الاكبر", "الوحيده", "الرئيسيه", "الاساسيه", "في", "التي"}}
_PLACE_PREV_NOT = {"عمان": {"مسقط", "سلطنه", "خليج", "بحر"}, "العقبه": {"هي", "وهي", "تبقي", "يبقي", "تذليل", "تجاوز"}}


def _place_ok(t: str, start: int, end: int, name: str) -> bool:
    n = normalize_ar(name)
    before, after = t[:start].split(), t[end:].split()
    if n in _PLACE_PREV_NOT and before and before[-1] in _PLACE_PREV_NOT[n]:
        return False
    if n in _PLACE_NEXT_NOT and after and after[0] in _PLACE_NEXT_NOT[n]:
        return False
    if n == "العاصمه" and after and (after[0].endswith("يه") or after[0] in {"دمشق", "بغداد", "بيروت", "القاهره", "الرياض"}):
        return False
    return True


GOV_NORM = {normalize_ar(g): g for g in GOVERNORATES}
TOPIC_NORM = {normalize_ar(t): t for t in TOPICS}


def canonical_governorate(name: str | None) -> str | None:
    """«عمان» و«اربد» و«الكرك » ← الاسم كما في القائمة. غير المعروف ← None."""
    if name is None:
        return None
    n = normalize_ar(name)
    if not n:
        return ""
    return GOV_NORM.get(n) or GOV_NORM.get("ال" + n) or (GOV_NORM.get(n[2:]) if n.startswith("ال") else None)


def canonical_topic(name: str | None) -> str | None:
    if name is None:
        return None
    n = normalize_ar(name)
    if not n:
        return ""
    return TOPIC_NORM.get(n) or TOPIC_NORM.get("ال" + n)

_PLACES = [(g, name, _place_rx(name)) for g, names in GAZETTEER.items() for name in names]
_TOPICS = [(t, w, _topic_rx(w), normalize_ar(w)) for t, words in TOPIC_WORDS.items() for w in words]
_OMAN = re.compile(r"سلطن[هة] عمان")


def suggest(text: str) -> dict:
    """{"governorate", "topic", "matched": {"governorate": [...], "topic": [...]}} — الأكثر ذكرًا، وعند التساوي الأسبق في النص."""
    t = normalize_ar(text or "")
    t_no_oman = _OMAN.sub(" ", t)
    gov: dict[str, list] = {}
    for g, name, rx in _PLACES:
        src = t_no_oman if g == "عمّان" else t
        for m in rx.finditer(src):
            if _place_ok(src, m.start(), m.end(), name):
                gov.setdefault(g, []).append((m.start(), name))
    top: dict[str, list] = {}
    for tp, word, rx, stem in _TOPICS:
        for m in rx.finditer(t):
            if _topic_ok(t, m.start(), m.end(), stem):
                top.setdefault(tp, []).append((m.start(), word))

    def best(d: dict[str, list]) -> str:
        if not d:
            return ""
        return min(d, key=lambda k: (-len(d[k]), min(p for p, _ in d[k])))

    g, tp = best(gov), best(top)
    return {"governorate": g, "topic": tp or ("أخرى" if t else ""),
            "matched": {"governorate": sorted({n for _, n in gov.get(g, [])}), "topic": sorted({w for _, w in top.get(tp, [])})}}


def ensure(db: Session, c: Claim) -> ClaimPlace:
    """سجل المكان للادّعاء: يُنشأ بالاقتراح الآلي أول مرة، ويُحدَّث الاقتراح إن تغيّر النص ما لم يحدده الصحفي."""
    p = db.get(ClaimPlace, c.id)
    s = suggest(c.text)
    if p is None:
        p = ClaimPlace(claim_id=c.id, governorate=s["governorate"], topic=s["topic"], auto_governorate=s["governorate"],
                       auto_topic=s["topic"], matched=s["matched"], manual=False, updated_at=utcnow())
        db.add(p)
        db.flush()
    elif (p.auto_governorate, p.auto_topic) != (s["governorate"], s["topic"]):
        p.auto_governorate, p.auto_topic, p.matched = s["governorate"], s["topic"], s["matched"]
        if not p.manual:
            p.governorate, p.topic = s["governorate"], s["topic"]
        p.updated_at = utcnow()
    return p


def backfill(db: Session, limit: int = 5000) -> int:
    """يقترح مكانًا وموضوعًا لكل ادّعاء لم يُصنَّف بعد (الأحدث أولًا)."""
    from sqlalchemy import select

    done = set(db.scalars(select(ClaimPlace.claim_id)))
    n = 0
    for c in db.scalars(select(Claim).order_by(Claim.id.desc()).limit(limit)):
        if c.id not in done:
            ensure(db, c)
            n += 1
    return n


def backfill_task(chunk: int = 200, limit: int = 20000) -> None:
    """في الخلفية بعد عرض الخريطة: يحفظ الاقتراحات الناقصة على دفعات صغيرة بجلسة خاصة (لا كتابة آلاف الصفوف داخل طلب القراءة)."""
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError, OperationalError

    from marsad.db import get_db

    db = next(get_db())
    try:
        done = set(db.scalars(select(ClaimPlace.claim_id)))
        todo = [cid for cid in db.scalars(select(Claim.id).order_by(Claim.id.desc()).limit(limit)) if cid not in done]
        for k in range(0, len(todo), chunk):
            try:
                for c in db.scalars(select(Claim).where(Claim.id.in_(todo[k:k + chunk]))):
                    if db.get(ClaimPlace, c.id) is None:
                        ensure(db, c)
                db.commit()
            except (IntegrityError, OperationalError):
                db.rollback()  # طلب آخر حفظها في الأثناء، أو القاعدة مشغولة: تُكمل في المرة القادمة
    finally:
        db.close()


def view(p: ClaimPlace) -> dict:
    return {"claim_id": p.claim_id, "governorate": p.governorate, "topic": p.topic, "auto_governorate": p.auto_governorate,
            "auto_topic": p.auto_topic, "matched": p.matched or {}, "manual": p.manual,
            "updated_at": p.updated_at.isoformat() if p.updated_at else None}


def aggregate(db: Session, start=None, end=None, topic: str = "") -> dict:
    """عدد الادّعاءات في كل محافظة (بتاريخ أول ظهور، أو تاريخ التسجيل) وفي كل موضوع، مع أرقامها للنقر."""
    from sqlalchemy import func, select

    when = func.coalesce(Claim.first_seen_at, Claim.created_at)
    q = select(Claim).where(Claim.status != "dismissed")
    if start is not None:
        q = q.where(when >= start)
    if end is not None:
        q = q.where(when < end)
    rows = db.scalars(q.order_by(Claim.id.desc()).limit(20000)).all()
    have = {p.claim_id: p for p in db.scalars(select(ClaimPlace).where(ClaimPlace.claim_id.in_([c.id for c in rows])))} if rows else {}
    by_gov: dict[str, list[int]] = {g: [] for g in GOVERNORATES}
    text = {c.id: c.text[:160] for c in rows}
    by_topic: dict[str, int] = {t: 0 for t in TOPICS}
    unknown: list[int] = []
    missing = 0
    for c in rows:
        p = have.get(c.id)
        if p is not None:
            gov, t = p.governorate, p.topic or "أخرى"
        else:  # لم يُحفظ له مكان بعد: الاقتراح يُحسب هنا في الذاكرة، ويُحفظ لاحقًا في الخلفية
            missing += 1
            sg = suggest(c.text)
            gov, t = sg["governorate"], sg["topic"] or "أخرى"
        by_topic[t] = by_topic.get(t, 0) + 1
        if topic and t != topic:
            continue
        (by_gov[gov] if gov in by_gov else unknown).append(c.id)
    return {"governorates": [{"name": g, "n": len(ids), "ids": ids[:500], "claims": [{"id": i, "text": text[i]} for i in ids[:30]]}
                             for g, ids in by_gov.items()],
            "unknown": {"n": len(unknown), "ids": unknown[:500]}, "topics": [{"name": t, "n": n} for t, n in by_topic.items()],
            "total": sum(len(v) for v in by_gov.values()) + len(unknown), "missing": missing}
