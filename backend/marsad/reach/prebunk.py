"""«تنبيه مسبق» (توقّعوا هذه الشائعة) و«حصّن جمهورك» قبل موسم متوقع.

- مكتبة ثابتة (دون إنترنت) لاثنتي عشرة حيلة تضليل بالعربية البسيطة، لكل واحدة «كيف تتحقق بنفسك في دقيقة».
- مسودة من موسم (امتحانات، رمضان، عواصف، انتخابات...) تُبنى من أحكام السنوات الماضية المعتمدة في الموسم نفسه:
  الحقيقة أولًا، وتسمية الحيلة، دون إعادة الشائعة بتفاصيلها.
- لا يُنشر شيء آليًا: المحرّر يعتمد، والنص يمر بحذف الهواتف والحسابات والأسماء الخاصة كبقية المخارج العامة.
"""

from __future__ import annotations

import secrets
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.models.reach import Prebunk

TECHNIQUES: list[dict] = [
    {"key": "old_photo", "name": "صورة قديمة بتاريخ جديد",
     "explain": "صورة حقيقية من حدث سابق أو بلد آخر تُنشر على أنها من اليوم.",
     "check": "ابحث عن الصورة بالبحث العكسي (Google Lens أو Bing)، وانظر أقدم مكان ظهرت فيه."},
    {"key": "fake_date", "name": "تاريخ مزيف",
     "explain": "خبر قديم أو قرار انتهى يُعاد نشره دون تاريخه فيبدو جديدًا.",
     "check": "افتح الخبر الأصلي وانظر تاريخ نشره، وابحث في موقع الجهة الرسمية عن آخر ما أعلنته."},
    {"key": "impersonation", "name": "انتحال جهة رسمية",
     "explain": "بيان أو كتاب بشعار وزارة أو جهة رسمية لم تصدره الجهة.",
     "check": "ابحث عن البيان في الموقع الرسمي للجهة أو حساباتها الموثّقة. غيابه هناك علامة تحذير."},
    {"key": "short_link", "name": "رابط مختصر أو شبيه",
     "explain": "رابط يشبه موقعًا رسميًا بحرف مختلف، أو رابط مختصر يخفي وجهته، يطلب بياناتك أو مالًا.",
     "check": "لا تضغط. اكتب عنوان الموقع الرسمي بنفسك، وقارن اسم النطاق حرفًا حرفًا."},
    {"key": "share_pressure", "name": "«انشروها قبل الحذف»",
     "explain": "عبارات الاستعجال والخوف تدفعك للمشاركة قبل التفكير.",
     "check": "توقّف دقيقة: من كتبها؟ ما مصدرها؟ الخبر الصحيح لا يحتاج أن «يُحذف»."},
    {"key": "fake_quote", "name": "تصريح مختلق",
     "explain": "كلام يُنسب لمسؤول أو شخصية عامة لم يقله، غالبًا داخل صورة لا نص.",
     "check": "ابحث عن التصريح بكلماته بين علامتي تنصيص، وفي حسابات صاحبه الرسمية."},
    {"key": "edited_media", "name": "صورة أو مقطع معدّل",
     "explain": "قص ولصق أو تغيير نص في صورة أو لقطة شاشة.",
     "check": "قارن الصورة بنسخ أخرى منها، وانظر الحواف والظلال والخطوط غير المتناسقة."},
    {"key": "ai_generated", "name": "محتوى مولَّد بالذكاء الاصطناعي",
     "explain": "صورة أو صوت أو فيديو صنعته أداة ذكاء اصطناعي ويُقدَّم على أنه حقيقي.",
     "check": "ابحث عن المصدر الأول، وانتبه للأيدي والنصوص والوجوه غير الطبيعية، ولا تكتفِ بأداة كشف واحدة."},
    {"key": "out_of_context", "name": "مقطع خارج سياقه",
     "explain": "جزء حقيقي من كلام أو مقطع يُقتطع فيتغيّر معناه.",
     "check": "ابحث عن المقطع كاملًا، واسمع ما قبله وما بعده."},
    {"key": "fake_numbers", "name": "أرقام بلا مصدر",
     "explain": "نسب وأعداد مبالغ فيها أو مقارنة غير عادلة تُقدَّم كأنها رسمية.",
     "check": "اسأل: من أين الرقم؟ قارنه بأرقام دائرة الإحصاءات أو الجهة المختصة."},
    {"key": "health_cure", "name": "علاج معجزة أو خطر صحي مزعوم",
     "explain": "وصفة «تشفي» أو تحذير مخيف من لقاح أو دواء دون دليل علمي.",
     "check": "ارجع إلى وزارة الصحة أو طبيبك قبل أن تجرّب أو تشارك. الادعاء الكبير يحتاج دليلًا كبيرًا."},
    {"key": "fake_aid", "name": "دعم مالي أو وظائف وهمية",
     "explain": "رسالة عن منحة أو دعم حكومي أو وظائف تطلب تسجيلًا أو تحويل مبلغ.",
     "check": "الجهات الرسمية لا تطلب تحويل مال لتمنحك دعمًا. تحقق من منصتها الرسمية مباشرة."},
]
TECH = {t["key"]: t for t in TECHNIQUES}
LABEL = "تنبيه مسبق"


class PrebunkError(ValueError):
    pass


def public_text(db: Session | None, t: str) -> str:
    """حذف الهواتف والبريد والحسابات والهوية دائمًا، وتجهيل الأسماء الخاصة كما في المخارج الآلية."""
    from marsad.observatory import privacy

    t = privacy.scrub(t or "")
    try:
        from marsad.observatory.public_out import _drop_gone, public_people

        pub = public_people(db) if db is not None else frozenset()
        for f in sorted(privacy.scan(t, pub), key=lambda x: -len(x["text"])):
            t = privacy.replace(t, f["text"], f["suggestion"])
        return "\n".join(_drop_gone(x) for x in t.split("\n"))
    except Exception:  # noqa: BLE001 — الحذف الأساسي حدث فعلًا
        return t


def _guess_technique(texts: list[str]) -> str:
    from marsad.text import normalize_ar

    joined = normalize_ar(" ".join(texts))
    rules = [("fake_aid", ("دعم", "منحه", "تسجيل", "وظائف", "حول")), ("health_cure", ("علاج", "لقاح", "يشفي", "فيروس", "دواء")),
             ("impersonation", ("بيان", "وزاره", "كتاب رسمي", "تعميم")), ("old_photo", ("صوره", "فيديو", "مقطع")),
             ("fake_date", ("قرار", "تعطيل", "عطله", "دوام")), ("fake_numbers", ("نسبه", "ارتفاع", "%", "بالمئه"))]
    for key, words in rules:
        if any(w in joined for w in words):
            return key
    return "share_pressure"


def upcoming(db: Session, days: int = 45) -> list[dict]:
    """المواسم التي تبدأ خلال الأيام القادمة (أو هي جارية)، مع أحكام سنواتها الماضية المعتمدة."""
    from marsad.models.observatory import SeasonRule
    from marsad.observatory import seasons

    seasons.ensure_seeded(db)
    today = seasons._local_today(db)
    out = []
    for r in db.scalars(select(SeasonRule).where(SeasonRule.active.is_(True)).order_by(SeasonRule.id)):
        start = next((today + timedelta(days=i) for i in range(days + 1) if seasons.in_window(r.window or {}, today + timedelta(days=i))), None)
        if start is None:
            continue
        past = seasons.past_rumors(db, r, today, limit=6)
        out.append({"id": r.id, "name": r.name, "starts": start.isoformat(), "in_days": (start - today).days,
                    "past": past, "has_draft": bool(db.scalar(select(Prebunk.id).where(Prebunk.season_id == r.id, Prebunk.status != "withdrawn")))})
    return out


def draft_from_season(db: Session, user, season_id: int) -> Prebunk:
    """«حصّن جمهورك»: مسودة بالحقيقة أولًا من أحكام الموسم نفسه في السنوات الماضية. لا تُنشر وحدها."""
    from marsad.claims.core import current_verdict
    from marsad.models.claims import Claim
    from marsad.models.observatory import SeasonRule
    from marsad.observatory import public_out, seasons

    r = db.get(SeasonRule, season_id)
    if r is None:
        raise PrebunkError("الموسم غير موجود")
    today = seasons._local_today(db)
    past = seasons.past_rumors(db, r, today, limit=6)
    lines, src, texts = [], [], []
    for x in past:
        c = db.get(Claim, x["id"])
        v = current_verdict(c, approved_only=True) if c else None
        if v is None:
            continue
        fact = public_out.truth(db, c, v, auto=True, n=160)
        if not fact:
            continue
        lines.append(f"• في {x['year']}: {fact}")
        src.append(c.id)
        texts.append(c.text)
    tech = _guess_technique(texts)
    head = f"مع اقتراب {r.name} تعود كل عام شائعات تتكرر. ما نعرفه من السنوات الماضية:"
    body = "\n".join([head, *lines] if lines else [f"مع اقتراب {r.name} تكثر الشائعات. قبل أن تشارك ما يصلك، تحقق منه."])
    p = Prebunk(title=f"توقّعوا هذه الشائعات: {r.name}"[:200], technique=tech, season_id=r.id, text=body,
                tip="لا تشارك ما يصلك قبل أن تتأكد من مصدره الرسمي.", sources=src, created_by=user.id)
    db.add(p)
    db.flush()
    record(db, user, "prebunk.draft", "prebunk", str(p.id), None, {"season": r.name, "from": len(src)})
    return p


def create(db: Session, user, title: str, technique: str, text: str, tip: str = "") -> Prebunk:
    from marsad.text import clean_input

    title = clean_input(title)[:200]
    if len(title) < 4:
        raise PrebunkError("اكتب عنوانًا واضحًا للتنبيه.")
    if technique and technique not in TECH:
        raise PrebunkError("اختر الحيلة من القائمة.")
    p = Prebunk(title=title, technique=technique, text=clean_input(text, multiline=True)[:3000], tip=clean_input(tip, multiline=True)[:600],
                created_by=user.id, sources=[])
    db.add(p)
    db.flush()
    record(db, user, "prebunk.draft", "prebunk", str(p.id), None, {"title": title})
    return p


def update(db: Session, user, p: Prebunk, **f) -> Prebunk:
    from marsad.text import clean_input

    if p.status == "approved":
        raise PrebunkError("التنبيه معتمد. اسحبه أولًا ثم عدّله واعتمده من جديد.")
    if f.get("title") is not None:
        p.title = clean_input(f["title"])[:200]
    if f.get("technique") is not None:
        if f["technique"] and f["technique"] not in TECH:
            raise PrebunkError("اختر الحيلة من القائمة.")
        p.technique = f["technique"]
    if f.get("text") is not None:
        p.text = clean_input(f["text"], multiline=True)[:3000]
    if f.get("tip") is not None:
        p.tip = clean_input(f["tip"], multiline=True)[:600]
    p.updated_at = utcnow()
    record(db, user, "prebunk.edit", "prebunk", str(p.id))
    return p


def approve(db: Session, user, p: Prebunk) -> Prebunk:
    if len(p.text.strip()) < 20:
        raise PrebunkError("النص قصير جدًا للنشر.")
    from marsad.observatory import howwe

    try:
        howwe.four_eyes(db, user, p.created_by)  # كما في «كيف تحققنا»: كاتبه لا يعتمده إن وُجد زميل غيره
    except howwe.NoteForbidden:
        raise PrebunkError("قاعدة «المراجعة الثنائية» مفعّلة: يعتمد التنبيه محرّر غير كاتبه.") from None
    p.status, p.approved_by, p.approved_at = "approved", user.id, utcnow()
    p.token = p.token or secrets.token_urlsafe(18)
    record(db, user, "prebunk.approve", "prebunk", str(p.id), None, {"self": p.created_by == user.id})
    return p


def withdraw(db: Session, user, p: Prebunk) -> Prebunk:
    p.status = "withdrawn"
    record(db, user, "prebunk.withdraw", "prebunk", str(p.id))
    return p


def outputs(db: Session, p: Prebunk) -> dict:
    """نص واتساب وبيانات البطاقة بأنماطها الثلاثة (ترسمها الواجهة)."""
    from marsad.observatory.public_out import cut, newsroom

    t = TECH.get(p.technique)
    text = public_text(db, p.text)
    org = newsroom(db)["name"]
    wa = [f"⚠️ *{LABEL}: {p.title}*", text]
    if t:
        wa.append(f"الحيلة: {t['name']}. كيف تتحقق بنفسك في دقيقة: {t['check']}")
    wa.append(org)
    from marsad.core.arabic import date_ar
    from marsad.core.exports import context

    when = date_ar((p.approved_at or utcnow()).astimezone(context(db).tz))
    first = next((x for x in text.split("\n") if x.strip()), "")
    return {"whatsapp": cut("\n".join(wa), 700), "card": {"label": LABEL, "label_full": LABEL, "truth": p.title,
                                                          "claim": t["name"] if t else "", "claim_short": t["name"] if t else "",
                                                          "how": (t["check"] if t else first), "explanation": first, "grade": "",
                                                          "date": when, "org": org, "correction": "", "prebunk": True},
            "technique": t}


def view(db: Session, p: Prebunk) -> dict:
    return {"id": p.id, "title": p.title, "technique": p.technique, "season_id": p.season_id, "text": p.text, "tip": p.tip,
            "sources": p.sources or [], "status": p.status, "path": f"/public/p/{p.token}" if p.token and p.status == "approved" else "",
            "created_at": p.created_at.isoformat(), "approved_at": p.approved_at.isoformat() if p.approved_at else None,
            "self_approved": bool(p.approved_by and p.approved_by == p.created_by)}


def season_section(db: Session, today: date | None = None) -> list[Prebunk]:
    """للنشرة: «شائعات متوقعة هذا الموسم» من التنبيهات المعتمدة في آخر 45 يومًا."""
    since = utcnow() - timedelta(days=45)
    return list(db.scalars(select(Prebunk).where(Prebunk.status == "approved", Prebunk.approved_at >= since).order_by(Prebunk.approved_at.desc()).limit(5)))
