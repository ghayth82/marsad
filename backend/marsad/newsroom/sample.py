"""«جرّب على بيانات تجريبية» (N7): مساحة تجريبية ليوم التقييم والتدريب، واضحة العلامة وقابلة للإزالة.

- تُحمَّل في تثبيت لم تُسجَّل فيه شائعة بعد فقط، فلا تختلط ببيانات حقيقية.
- كل ما فيها مخترع: مواقع بأسماء وهمية على نطاق `.invalid` (لا يُفتح أبدًا، والمصادر متوقفة فلا يُجلب شيء)،
  وحسابات لا وجود لها، و40 شائعة مختلفة الصياغة في كل المراحل، وحملة، وتصحيح، واعتراض، وأرقام في الأثر.
- الأحكام على السلم نفسه (الستة)، ودرجة الحكم لا تزيد على أقوى دليل فيها، والأوقات بترتيبها (الظهور ← التسجيل ← الدليل
  ← الاقتراح ← الاعتماد ← النشر)، وأربعة أحكام منشورة برابط على نطاق example (سجل النشر وClaimReview والأثر).
- الشائعات باسم «حساب تجريبي» لا باسم المدير الذي حمّلها، والأحكام المعتمدة اعتمدها «محرّر تجريبي»: يرى المدير
  الاعتماد الثنائي كما هو، ولا يُحسب له في «ابدأ من هنا» ما لم يفعله.
- شائعتان شبيهتان عمدًا (الثانية «تشبه #N») لتجربة «ادمج الشائعتين».
- شريط دائم «مساحة تجريبية — لا شيء هنا حقيقي» ما دامت محمّلة. الإزالة تنبّه أولًا إن أضاف أحد عملًا حقيقيًا
  على شائعة تجريبية، وتزيل معها التمارين المنسوخة منها.
"""

from __future__ import annotations

import hashlib
import random
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.models import User
from marsad.models.claims import Appeal, Claim, ClaimItem, ClaimNote, Evidence, Verdict
from marsad.models.monitoring import Item, ItemVersion, Outlet, Source
from marsad.newsroom.common import NewsroomError
from marsad.rbac.service import get_setting, set_setting
from marsad.text import normalize_ar

KEY = "newsroom.sample"
BAND = "مساحة تجريبية — لا شيء هنا حقيقي"
OUTLETS = ["صحيفة الأفق (تجريبي)", "موقع المدار (تجريبي)", "قناة الواحة (تجريبي)", "شبكة النخلة (تجريبي)"]
USERS = [("sample.journalist@sample.invalid", "حساب تجريبي — صحفية"), ("sample.editor@sample.invalid", "حساب تجريبي — محرّر")]
PUBLISHED = "https://newsroom.example/fact-checks/"  # نطاق example محجوز للأمثلة: لا موقع حقيقي

# (النص، الحكم، الدرجة، الشرح، التصنيف الفرعي). الحكم والدرجة يُستعملان لما بلغ «حكم مقترح» أو «حكم معتمد».
RUMORS: list[tuple[str, str, str, str, str]] = [
    ("الحكومة تقرر تعطيل الدوام الرسمي أسبوعًا كاملًا بسبب المنخفض", "صحيح جزئيًا", "قاطع",
     "قرار التعطيل حقيقي، لكنه ليوم واحد لا لأسبوع، بحسب البيان الرسمي (تجريبي).", ""),
    ("صورة لفيضان في وسط المدينة التقطت صباح اليوم", "مضلل", "قاطع",
     "الصورة حقيقية لكنها منشورة قبل أربع سنوات في مدينة أخرى (تجريبي).", "مجتزأ / خارج السياق"),
    ("رفع سعر الخبز إلى دينار للكيلو اعتبارًا من الشهر المقبل", "خطأ", "قاطع",
     "لا قرار بهذا؛ السعر الرسمي لم يتغير، والرقم خلط بنوع آخر من الخبز (تجريبي).", ""),
    ("وزارة الصحة تعلن لقاحًا جديدًا إلزاميًا لطلاب المدارس", "مضلل", "مؤشر قوي",
     "اللقاح موجود لكنه اختياري ولفئة عمرية واحدة (تجريبي).", ""),
    ("صرف رواتب القطاع العام قبل موعدها بثلاثة أيام هذا الشهر", "صحيح", "قاطع",
     "أكدته الجهة المختصة ببيان منشور (تجريبي).", ""),
    ("إغلاق الطريق الصحراوي بالكامل شهرًا كاملًا للصيانة", "صحيح جزئيًا", "مؤشر قوي",
     "الصيانة حقيقية لكن الإغلاق جزئي لمسرب واحد (تجريبي).", ""),
    ("انقطاع الكهرباء عن العاصمة يومين بسبب عطل في المحطة الرئيسية", "خطأ", "قاطع",
     "شركة الكهرباء أكدت أن الانقطاع ساعتان في حي واحد (تجريبي).", ""),
    ("تسريب أسئلة امتحان الرياضيات قبل موعده بيوم", "غير مؤكد", "لا يكفي",
     "الصور المتداولة لم يُعرف مصدرها بعد، ولم ترد الجهة المعنية (تجريبي).", ""),
    ("فيديو لحريق في سوق شعبي يعود لهذا الأسبوع", "مضلل", "قاطع",
     "المقطع قديم من عام سابق، ووُجدت نسخته الأصلية في الأرشيف (تجريبي).", "مجتزأ / خارج السياق"),
    ("منح كل أسرة مئتي دينار دعمًا للتدفئة هذا الشتاء", "خطأ", "مؤشر قوي",
     "لا برنامج بهذا الاسم؛ الدعم القائم لفئات محددة وبمبلغ آخر (تجريبي).", ""),
    ("تسجيل صوتي لمسؤول يعلن إلغاء الامتحانات النهائية", "مفبرك", "قاطع",
     "التسجيل مولَّد بأداة ذكاء اصطناعي، ونفته الجهة، وأظهر الفحص علامات توليد (تجريبي).", "مُولَّد بالذكاء الاصطناعي"),
    ("بيان منسوب لأمانة المدينة يمنع سير المركبات الخاصة يوم الجمعة", "مفبرك", "قاطع",
     "البيان بشعار منسوخ ولم يصدر عن الأمانة، والأمانة نفته (تجريبي).", "مُعدَّل رقميًا"),
    ("ارتفاع نسبة البطالة إلى خمسين بالمئة هذا العام", "مضلل", "مؤشر قوي",
     "الرقم يخص فئة عمرية واحدة ونُقل على أنه للجميع (تجريبي).", ""),
    ("إغلاق المعبر الحدودي الشمالي أمام الشاحنات حتى إشعار آخر", "صحيح", "مؤشر قوي",
     "أكدته غرفة التجارة وأكثر من سائق، وينتظر بيانًا رسميًا (تجريبي).", ""),
    ("مياه الشرب في المحافظة الجنوبية ملوثة ولا تصلح للاستعمال", "خطأ", "قاطع",
     "نتائج الفحص المنشورة سليمة، والصورة المتداولة لخزان خاص (تجريبي).", ""),
    ("الجامعات تلغي الفصل الصيفي هذا العام", "غير مؤكد", "لا يكفي",
     "لا قرار منشور ولا نفي بعد؛ ننتظر رد مجلس التعليم العالي (تجريبي).", ""),
    ("شاحنة محمّلة بالقمح انقلبت على الطريق الدولي وأُغلق الطريق", "صحيح", "قاطع",
     "أكدته إدارة السير وصور الكاميرات (تجريبي).", ""),
    ("شرب الماء الساخن مع الليمون يقتل الفيروس في الحلق", "مفبرك", "مؤشر قوي",
     "معلومة متوارثة لا أساس علميًا لها بحسب الأطباء (تجريبي).", "خرافة"),
    ("المطار يوقف كل الرحلات بسبب الضباب الكثيف الليلة", "صحيح جزئيًا", "مؤشر قوي",
     "تأخرت رحلات قليلة ولم تتوقف كلها (تجريبي).", ""),
    ("وفاة ثلاثة أطفال بعد تلقي لقاح الحصبة في مدرسة شمالية", "خطأ", "قاطع",
     "لا وفيات مسجّلة، والجهة الصحية نفت، والأطفال المذكورون بصحة جيدة (تجريبي).", ""),
    ("زيادة رسوم ترخيص المركبات إلى الضعف من بداية العام", "غير مؤكد", "لا يكفي",
     "مسودة قيد النقاش ولم تُقرّ بعد (تجريبي).", ""),
    ("ظهور ذئب في حي سكني شرقي العاصمة", "مضلل", "قاطع",
     "الصورة من بلد آخر ونُشرت قبل سنتين (تجريبي).", "مجتزأ / خارج السياق"),
    ("إعفاء المتقاعدين من فواتير المياه ستة أشهر", "خطأ", "مؤشر قوي",
     "لا قرار بهذا؛ الخبر خلط بين خصم قديم وإعفاء (تجريبي).", ""),
    ("انهيار جزء من سور قلعة أثرية بعد الأمطار", "صحيح", "قاطع",
     "أكدته دائرة الآثار بصور من الموقع (تجريبي).", ""),
    ("توزيع أسطوانات الغاز مجانًا في مراكز التوزيع يوم السبت", "مفبرك", "قاطع",
     "رسالة صُنعت بشعار شركة الغاز، والشركة نفتها (تجريبي).", "مُعدَّل رقميًا"),
    ("عطل في تطبيق الدفع الحكومي يسرّب بيانات المواطنين", "غير مؤكد", "لا يكفي",
     "عطل مؤقت حقيقي، أما التسريب فلا دليل عليه حتى الآن (تجريبي).", ""),
    ("منع دخول الطلاب إلى المدارس دون شهادة تطعيم جديدة", "مضلل", "مؤشر قوي",
     "التعليمات تطلب الشهادة للصف الأول وحده (تجريبي).", ""),
    ("العثور على قطع أثرية ذهبية في ورشة بناء جنوب المدينة", "غير مؤكد", "لا يكفي",
     "", ""),
    ("رفع الحد الأدنى للأجور ابتداءً من الشهر المقبل", "صحيح", "قاطع", "", ""),
    ("إصابات بمرض غامض بين عمال مصنع في المنطقة الصناعية", "غير مؤكد", "لا يكفي", "", ""),
    ("هدم سوق الخضار القديم لبناء موقف سيارات", "صحيح جزئيًا", "مؤشر قوي", "", ""),
    ("تحويل المدارس إلى التعليم عن بعد أسبوعين بسبب الإنفلونزا", "خطأ", "مؤشر قوي", "", ""),
    ("إلغاء رسوم المعاينة في المراكز الصحية الحكومية", "صحيح جزئيًا", "مؤشر قوي", "", ""),
    ("صورة لطوابير طويلة أمام محطات الوقود الليلة", "مضلل", "مؤشر قوي", "", ""),
    ("تعطّل شبكة الهاتف المحمول في الشمال طوال اليوم", "غير مؤكد", "لا يكفي", "", ""),
    ("إطلاق نار في حفل زفاف يصيب خمسة أشخاص", "غير مؤكد", "لا يكفي", "", ""),
    ("تمديد العطلة الشتوية للمدارس أسبوعًا إضافيًا", "غير مؤكد", "لا يكفي", "", ""),
    ("سقوط نيزك في الصحراء الشرقية فجر اليوم", "غير مؤكد", "لا يكفي", "", ""),
    # شائعتان شبيهتان عمدًا: الثانية «تشبه» الأولى (لتجربة «ادمج الشائعتين»)
    ("أسطوانة الغاز ستباع بعشرة دنانير بقرار حكومي جديد ابتداءً من الأحد", "خطأ", "مؤشر قوي", "", ""),
    ("الحكومة تقرر بيع أسطوانة الغاز بعشرة دنانير من يوم الأحد", "خطأ", "مؤشر قوي", "", ""),
]
# الحالة لكل شائعة بترتيب القائمة: 14 معتمدة، 7 مقترحة، 6 قيد التحقق، 5 مُسندة، 3 مغلقة (لا تستحق)، 5 جديدة
STATES = (["verdict"] * 14 + ["proposed"] * 7 + ["investigating"] * 6 + ["assigned"] * 5 + ["dismissed"] * 3 + ["new"] * 5)
CORRECTED = 6  # «انقطاع الكهرباء…»: كان «غير مؤكد» ثم صُحّح إلى «خطأ» بدليل جديد
PUBLISHED_IDX = (0, 2, 6, 10)  # أحكام منشورة برابط (سجل النشر، ClaimReview، الأثر)
SIMILAR_PAIR = (38, 39)


def state(db: Session) -> dict:
    s = get_setting(db, KEY, {}) or {}
    return {"active": bool(s.get("active")), "band": BAND if s.get("active") else "", "counts": {k: len(v) for k, v in (s.get("ids") or {}).items()},
            "can_load": not s.get("active") and not db.scalar(select(func.count(Claim.id)))}


def _users(db: Session) -> list[User]:
    """«حساب تجريبي»: صاحب الشائعات التجريبية ومحرّرها. بلا كلمة مرور فلا يدخل بهما أحد، ويُزالان مع المساحة."""
    out = []
    for email, name in USERS:
        u = db.scalar(select(User).where(User.email == email))
        if u is None:
            u = User(email=email, full_name=name, password_hash=None, is_active=True)
            db.add(u)
            db.flush()
        out.append(u)
    return out


def _evidence(c: Claim, author: User, grade: str, at, n: int) -> list[Evidence]:
    """أدلة بدرجة الحكم نفسها: «قاطع» له مصدر أولي برابط، «مؤشر قوي» مصدر ثانوي، «لا يكفي» ملاحظة."""
    if grade == "قاطع":
        return [Evidence(claim_id=c.id, kind="official", title="بيان رسمي (تجريبي)", url=f"https://gov.sample.invalid/statements/{n}",
                         grade="قاطع", is_conclusive=True, note="مصدر أولي تجريبي", added_by=author.id, added_at=at,
                         data={"source_level": "primary"}),
                Evidence(claim_id=c.id, kind="link", title="تقرير صحفي (تجريبي)", url=f"https://outlet2.sample.invalid/report/{n}",
                         grade="مؤشر قوي", added_by=author.id, added_at=at + timedelta(minutes=20), data={"source_level": "secondary"})]
    if grade == "مؤشر قوي":
        return [Evidence(claim_id=c.id, kind="link", title="تقرير صحفي (تجريبي)", url=f"https://outlet2.sample.invalid/report/{n}",
                         grade="مؤشر قوي", added_by=author.id, added_at=at, data={"source_level": "secondary"})]
    return [Evidence(claim_id=c.id, kind="note", title="ما وجدناه حتى الآن (تجريبي)", note="لا مصدر يحسم بعد.",
                     grade="لا يكفي", added_by=author.id, added_at=at)]


def load(db: Session, actor) -> dict:
    if (get_setting(db, KEY, {}) or {}).get("active"):
        raise NewsroomError("المساحة التجريبية محمّلة بالفعل.")
    if db.scalar(select(func.count(Claim.id))):
        raise NewsroomError("في البرنامج شائعات حقيقية؛ المساحة التجريبية لتثبيت جديد فقط، فلا تختلط البيانات.")
    from marsad.models.editorial import Publication
    from marsad.models.org import Correction

    rnd = random.Random(2026)
    now = utcnow()
    journalist, editor = _users(db)
    ids: dict[str, list[int]] = {"outlets": [], "sources": [], "items": [], "claims": [], "campaigns": [], "users": [journalist.id, editor.id]}
    outlets, sources = [], []
    for i, name in enumerate(OUTLETS):
        o = Outlet(name=name, kind="news", country="تجريبي", website=f"https://outlet{i + 1}.sample.invalid", tags=["تجريبي"])
        db.add(o)
        db.flush()
        s = Source(outlet_id=o.id, url=f"https://outlet{i + 1}.sample.invalid/feed", kind="manual", title=name, active=False,
                   status="paused", meta={"sample": True})
        db.add(s)
        db.flush()
        outlets.append(o)
        sources.append(s)
        ids["outlets"].append(o.id)
        ids["sources"].append(s.id)
    claims: list[Claim] = []
    for n, (text, label, grade, expl, sub) in enumerate(RUMORS):
        st = STATES[n]
        # أوقات بترتيبها: الظهور، ثم التسجيل بعد دقائق، ثم الدليل، ثم الاقتراح، ثم الاعتماد، ثم النشر — كلها قبل الآن
        seen = now - timedelta(days=rnd.randint(3, 50), hours=rnd.randint(0, 20))
        if n in SIMILAR_PAIR:
            seen = now - timedelta(days=2, hours=10 - 4 * SIMILAR_PAIR.index(n))
        created = seen + timedelta(minutes=rnd.randint(15, 90))
        c = Claim(text=text, norm=normalize_ar(text), status=st, origin="manual", first_seen_at=seen, created_at=created,
                  created_by=journalist.id, tags=["تجريبي"], meta={"sample": True}, priority=["normal", "high", "urgent"][n % 3])
        if st in ("assigned", "investigating", "proposed"):
            c.assignee_id, c.assigned_at = journalist.id, created + timedelta(minutes=30)
            # مهل قادمة، وواحدة تجاوزت مهلتها (لتظهر «تجاوزت» في القائمة)
            c.due_at = now - timedelta(hours=2) if n == 21 else now + timedelta(hours=2 + n % 30)
        if st == "dismissed":
            c.meta = {**c.meta, "dismissed": {"by": editor.id, "reason": "لا تستحق التحقق: رأي لا ادّعاء (تجريبي)", "at": (created + timedelta(hours=1)).isoformat()}}
        db.add(c)
        db.flush()
        claims.append(c)
        ids["claims"].append(c.id)
        for k in range(rnd.randint(1, 4)):
            src = sources[(n + k) % len(sources)]
            t = seen + timedelta(hours=k * 2)
            it = Item(source_id=src.id, outlet_id=src.outlet_id, url=f"https://outlet{(n + k) % 4 + 1}.sample.invalid/n/{n}-{k}",
                      title=text, text=f"{text}. خبر تجريبي لا وجود له.", published_at=t, captured_at=t, norm=normalize_ar(text),
                      content_hash=hashlib.sha256(f"{n}-{k}".encode()).hexdigest(), meta={"sample": True})
            db.add(it)
            db.flush()
            ids["items"].append(it.id)
            db.add(ItemVersion(item_id=it.id, version=1, change="new", title=it.title, text=it.text, captured_at=t))
            db.add(ClaimItem(claim_id=c.id, item_id=it.id, kind="first" if k == 0 else "appearance", added_at=max(t, created)))
            if k == 0:
                c.first_item_id = it.id
        ev_at = created + timedelta(hours=1 + rnd.randint(0, 2))
        if st in ("investigating", "proposed", "verdict"):
            for e in _evidence(c, journalist, grade if st != "investigating" else "مؤشر قوي", ev_at, n):
                db.add(e)
        if st not in ("proposed", "verdict"):
            continue
        explanation = expl or f"شرح تجريبي: {label} بحسب ما وُجد من أدلة. لا شيء هنا حقيقي."
        v_at = ev_at + timedelta(hours=1)
        if n == CORRECTED:  # حكم أول «غير مؤكد» اعتُمد، ثم دليل جديد وتصحيح إلى «خطأ»
            first = Verdict(claim_id=c.id, label="غير مؤكد", evidence_grade="لا يكفي", explanation="لم يتضح بعد مدى الانقطاع (تجريبي).",
                            author_id=journalist.id, status="approved", approved_by=editor.id, created_at=v_at - timedelta(minutes=30),
                            approved_at=v_at)
            db.add(first)
            db.flush()
            for e in c.evidence:  # الدليل القاطع جاء بعد الحكم الأول
                e.added_at = v_at + timedelta(hours=3)
            v_at = v_at + timedelta(hours=4)
        v = Verdict(claim_id=c.id, label=label, evidence_grade=grade, explanation=explanation, sublabel=sub,
                    author_id=journalist.id, status="proposed", created_at=v_at)
        if st == "verdict":
            v.status, v.approved_by, v.approved_at = "approved", editor.id, v_at + timedelta(hours=rnd.randint(1, 6))
            if n in PUBLISHED_IDX:
                v.published_url = f"{PUBLISHED}{n + 1}"
            # «صحّحه ناشره»: حُذف أحد الأخبار بعد الحكم
            if n % 4 == 0 and c.first_item_id:
                db.add(ItemVersion(item_id=c.first_item_id, version=2, change="delete", title="", text="",
                                   captured_at=v.approved_at + timedelta(hours=5)))
        db.add(v)
        db.flush()
        if n == CORRECTED:
            db.add(Correction(claim_id=c.id, before={"label": first.label, "grade": first.evidence_grade, "explanation": first.explanation,
                                                     "approved_at": first.approved_at.isoformat()},
                              after={"label": v.label, "grade": v.evidence_grade, "explanation": v.explanation,
                                     "approved_at": v.approved_at.isoformat()},
                              reason="دليل جديد: بيان شركة الكهرباء (تجريبي)", verdict_id=v.id, by=editor.id, at=v.approved_at))
            # الحكم الأول خرج على واتساب: بعد التصحيح يظهر «نُشر الحكم السابق على: واتساب — حدّثها»
            db.add(Publication(claim_id=c.id, verdict_id=first.id, channel="whatsapp", at=first.approved_at + timedelta(minutes=40),
                               by=editor.id, note="قناة واتساب (تجريبي)"))
        if v.status == "approved" and v.published_url:
            db.add(Publication(claim_id=c.id, verdict_id=v.id, channel="site", url=v.published_url,
                               at=v.approved_at + timedelta(hours=1), by=editor.id))
            if n != CORRECTED:
                db.add(Publication(claim_id=c.id, verdict_id=v.id, channel="whatsapp", at=v.approved_at + timedelta(hours=1, minutes=15),
                                   by=editor.id))
    db.flush()
    a, b = (claims[i] for i in SIMILAR_PAIR)
    b.meta = {**(b.meta or {}), "similar_to": {"id": a.id, "score": 0.8, "how": "auto", "at": now.isoformat()}}
    # ملاحظة داخلية واعتراض على حكم معتمد
    target = next(c for c, st in zip(claims, STATES) if st == "verdict")
    db.add(ClaimNote(claim_id=target.id, author_id=editor.id, body="راجعتُ المصدرين؛ الحكم سليم (تجريبي).", created_at=now - timedelta(days=2)))
    db.add(Appeal(claim_id=target.id, complainant="قارئ (تجريبي)", channel="بريد", text="أرى أن الحكم يحتاج مراجعة (تجريبي)",
                  received_at=now - timedelta(days=3), due_at=now + timedelta(days=4), created_by=editor.id))
    from marsad.models.campaigns import Campaign

    first_at, last_at = now - timedelta(hours=6), now - timedelta(hours=5)
    span = (last_at - first_at) / 5
    camp = Campaign(text="نص مكرر تجريبي تنشره حسابات مخترعة",
                    items=[{"id": -(i + 1), "account": f"@sample_{i}", "title": "نص مكرر تجريبي", "url": "",
                            "time": (first_at + span * i).isoformat()} for i in range(6)],
                    accounts=[f"@sample_{i}" for i in range(6)], first_at=first_at, last_at=last_at,
                    size=6, similarity=0.95, status="new", note="حملة تجريبية")
    db.add(camp)
    db.flush()
    ids["campaigns"].append(camp.id)
    from marsad.claims.core import refresh_search

    for c in claims:
        refresh_search(db, c)
    set_setting(db, KEY, {"active": True, "ids": ids, "by": actor.id, "at": now.isoformat()}, actor)
    db.flush()
    record(db, actor, "sample.load", "setting", KEY, None, {k: len(v) for k, v in ids.items()})
    return state(db)


def _exercises(db: Session, claim_ids: set[int]) -> list:
    from marsad.models.reports import Exercise

    return [e for e in db.scalars(select(Exercise).where(Exercise.meta.is_not(None))) if (e.meta or {}).get("claim_id") in claim_ids]


def removal_preview(db: Session) -> dict:
    """ما ستزيله الإزالة مما ليس تجريبيًا: عمل أضافه الفريق على شائعات تجريبية، وتمارين نُسخت منها."""
    from marsad.models.editorial import Publication

    s = get_setting(db, KEY, {}) or {}
    ids = s.get("ids") or {}
    cids = {int(i) for i in ids.get("claims", [])}
    sample_users = {int(i) for i in ids.get("users", [])}
    if not cids:
        return {"real": [], "exercises": 0, "text": ""}

    def count(model, col):
        return db.scalar(select(func.count(model.id)).where(model.claim_id.in_(cids), col.is_not(None), col.notin_(sample_users or {-1}))) or 0

    real = [(count(Evidence, Evidence.added_by), "دليل", "أدلة"), (count(Verdict, Verdict.author_id), "حكم", "أحكام"),
            (count(ClaimNote, ClaimNote.author_id), "ملاحظة", "ملاحظات"), (count(Publication, Publication.by), "سطر نشر", "أسطر نشر")]
    real = [{"n": n, "what": w2 if n != 1 else w1} for n, w1, w2 in real if n]
    ex = len(_exercises(db, cids))
    parts = [f"{x['n']} {x['what']}" for x in real]
    text = ""
    if parts:
        text = "أضاف زملاء على شائعات تجريبية: " + "، ".join(parts) + ". ستُحذف معها."
    if ex:
        text += (" " if text else "") + f"وتُحذف {ex} من التمارين المنسوخة منها إلى التدريب (محتواها مخترع)."
    return {"real": real, "exercises": ex, "text": text}


def remove(db: Session, actor, confirm: bool = False) -> dict:
    s = get_setting(db, KEY, {}) or {}
    if not s.get("active"):
        raise NewsroomError("لا مساحة تجريبية محمّلة.")
    pre = removal_preview(db)
    if pre["real"] and not confirm:
        raise NewsroomError(pre["text"] + " أكّد الإزالة لتمضي.")
    ids = s.get("ids") or {}
    from marsad.models.campaigns import Campaign

    n = 0
    for e in _exercises(db, {int(i) for i in ids.get("claims", [])}):  # تمارين مخترعة المحتوى لا تبقى «ادّعاء تداوله الناس فعلًا»
        db.delete(e)
        n += 1
    db.flush()
    for model, key in ((Claim, "claims"), (Campaign, "campaigns"), (Item, "items"), (Source, "sources"), (Outlet, "outlets")):
        for i in ids.get(key, []):
            row = db.get(model, i)
            if row is not None and (key not in ("claims", "items", "sources") or (row.meta or {}).get("sample")):
                db.delete(row)
                n += 1
        db.flush()
    for i in ids.get("users", []):
        u = db.get(User, i)
        if u is not None and u.email.endswith("@sample.invalid"):
            db.delete(u)
            n += 1
    db.flush()
    set_setting(db, KEY, {"active": False, "removed_at": utcnow().isoformat()}, actor)
    db.flush()
    record(db, actor, "sample.remove", "setting", KEY, None, {"rows": n, **({"real_work": pre["real"]} if pre["real"] else {})})
    return state(db)
