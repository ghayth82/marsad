"""«كيف تحققنا»: شرح مبسّط لكل حكم معتمد، من الأدلة وخطوات العمل.

القالب يعمل دائمًا ودون شبكة. إن كان المساعد الذكي مفعّلًا يمكن طلب صياغة أسلس، وكل ما تقوله المحركات يُعرض على
الصحفي كما هو (وإن اختلفت صياغاتها يُعرض الاختلاف)، والقرار له. لا يدخل الشرح بطاقة النتيجة ولا النشرة ولا التصدير
ولا الصفحة العامة إلا بعد أن يعتمده الصحفي، ولحكمه المعتمد الحالي فقط.
"""

from __future__ import annotations

import re
from datetime import timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.models import User
from marsad.models.claims import Claim, Verdict
from marsad.models.observatory import VerificationNote

MAX_LEN = 2000

# مهمة المساعد الذكي تُسجَّل هنا (لا في ملف التعليمات المشترك) فتظهر في «المساعد الذكي» مع غيرها من المهام
from marsad.engines import prompts as _prompts  # noqa: E402

_prompts.PROMPTS.setdefault("explain_verification", {
    "name": "صياغة «كيف تحققنا» للجمهور",
    "version": "1.0",
    "system": "أنت محرر في فريق تحقق صحفي يكتب للجمهور العام بالعربية الفصحى البسيطة. " + _prompts.GUARD,
    "instruction": (
        "أعد صياغة شرح «كيف تحققنا» المرفق بلغة بسيطة يفهمها أي قارئ، بصيغة المتكلم الجمع (تواصلنا، وجدنا، راجعنا)، "
        "في فقرة واحدة أو فقرتين قصيرتين. استعمل الوقائع المذكورة فقط: لا تضف مصدرًا أو تاريخًا أو رقمًا غير موجود، "
        "ولا تغيّر الحكم ولا درجة الدليل، ولا تذكر أسماء الصحفيين. "
        'الشكل: {"text": "الشرح المعاد صياغته"}'
    ),
    "max_tokens": 1200,
})

# الفعل بصيغة المتكلم المفرد في أول ملاحظة الصحفي ← صيغة الجمع («اتصلت» ← «اتصلنا»)
_FIRST_PERSON = {"اتصلت": "اتصلنا", "تواصلت": "تواصلنا", "وجدت": "وجدنا", "راجعت": "راجعنا", "بحثت": "بحثنا", "سألت": "سألنا",
                 "فحصت": "فحصنا", "قارنت": "قارنّا", "تحققت": "تحققنا", "تأكدت": "تأكدنا", "رجعت": "رجعنا", "عدت": "عدنا",
                 "استخدمت": "استخدمنا", "طابقت": "طابقنا", "شاهدت": "شاهدنا", "قرأت": "قرأنا"}


class NoteError(ValueError):
    pass


class NoteForbidden(NoteError):
    pass


WRITE_PERMS = ("claims.create", "verdicts.propose", "verdicts.approve")


def _we(text: str) -> str:
    t = text.strip().rstrip(".،")
    first, _, rest = t.partition(" ")
    return f"{_FIRST_PERSON.get(first, first)} {rest}".strip() if first in _FIRST_PERSON else t


def _date(db: Session, dt) -> str:
    from marsad.core.arabic import date_ar
    from marsad.core.exports import context

    if dt is None:
        return ""
    return date_ar((dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(context(db).tz))


_AR = re.compile(r"[\u0600-\u06FF]")
_LATIN = re.compile(r"[A-Za-z]")
_FILE = re.compile(r"«[^»]*\.(?:mp4|mov|avi|mkv|webm|jpe?g|png|gif|webp|heic|pdf|docx?|xlsx?|mp3|wav|ogg|m4a|txt|html?)»|\S+\.(?:mp4|mov|avi|mkv|webm|jpe?g|png|gif|webp|heic|pdf|docx?|xlsx?|mp3|wav|ogg|m4a|txt|html?)\b", re.I)
_PLURAL_START = {v for v in _FIRST_PERSON.values()}
_MEDIA_AR = {"image": "الصورة", "video": "المقطع", "audio": "التسجيل الصوتي", "keyframe": "لقطة من المقطع"}


def _foreign(t: str) -> bool:
    """نص أغلبه بحروف لاتينية: لا يُنسخ إلى شرح عربي للجمهور."""
    ar, la = len(_AR.findall(t)), len(_LATIN.findall(t))
    return la > 3 and la > ar


def _plain(t: str) -> str:
    """دون أسماء ملفات داخلية وروابط ومسافات زائدة."""
    from marsad.text import public_text

    t = _FILE.sub("", public_text(t))
    return " ".join(t.replace("«»", "").split()).strip(" :،.-–—")


def _evidence_line(e) -> str:
    """جملة بسيطة بالعربية لكل دليل بحسب نوعه، دون أسماء ملفات ولا نص أجنبي ولا درجات الدليل."""
    d = e.data or {}
    title = _plain(e.title or "")
    note = _plain(e.note or "")
    raw = title or note
    kind = e.kind
    if d.get("place_time"):
        return "حسبنا موقع الشمس واتجاه الظل في الصورة لنعرف إن كان المكان والوقت المذكوران يتفقان معها."
    if d.get("keyframe_id") or d.get("keyframe_t") is not None:
        return "استخرجنا لقطات من المقطع وبحثنا عن أصلها في محركات البحث عن الصور."
    if kind == "file":
        what = _MEDIA_AR.get(d.get("media_kind") or "", "الملف")
        return f"فحصنا {what} الذي وصلنا كما هو، دون تعديل."
    if raw and _foreign(raw):
        return {"official": "رجعنا إلى مصدر رسمي بلغة أجنبية.", "item": "عدنا إلى نسخة محفوظة من المادة الأصلية.",
                "check": "فحصنا المادة بأدوات التحقق."}.get(kind, "اطّلعنا على مصدر بلغة أجنبية يتعلق بالادّعاء.")
    if not raw:
        return ""
    first = raw.split(" ", 1)[0]
    if first in _FIRST_PERSON or first in _PLURAL_START:  # الصحفي كتب ما فعله: يُحوَّل إلى صيغة الجمع كما هو
        return _we(raw) + "."
    if kind == "note":
        return _we(raw) + "."
    if kind == "official":
        return f"رجعنا إلى مصدر رسمي: {raw}."
    if kind == "check":
        if d.get("media_kind"):
            return f"فحصنا {_MEDIA_AR.get(d['media_kind'], 'الملف')} بأدوات التحقق."
        return f"فحصنا المادة بأدوات التحقق: {raw}."
    if kind == "item":
        return f"عدنا إلى نسخة محفوظة من المادة: {raw}."
    if kind == "link":
        return "اطّلعنا على الرابط الذي نُشر فيه الادّعاء." if "أُرسل" in raw or "الصفحة التي" in raw else f"اطّلعنا على: {raw}."
    return f"اطّلعنا على: {raw}."


def template(db: Session, c: Claim, v: Verdict) -> str:
    """الشرح بالقالب: ما رصدناه، ثم كل دليل بجملة بسيطة بحسب نوعه، ثم المراجعة، ثم النتيجة.
    لا أسماء صحفيين ولا تقييم مواقع ولا أسماء ملفات داخلية ولا نص أجنبي منسوخ ولا مصطلح «درجة الدليل»."""
    from marsad.core.arabic import count_ar
    from marsad.models.monitoring import Item

    lines: list[str] = []
    seen = c.first_seen_at or c.created_at
    n = len(c.appearances)
    spread = f"، وتكرر ظهوره {count_ar(n, 'time')} في ما نرصده" if n > 2 else ("، وظهر مرتين في ما نرصده" if n == 2 else "")
    lines.append(f"رصدنا هذا الادّعاء أول مرة في {_date(db, seen)}{spread}.")
    fc = (c.meta or {}).get("factcheck") or {}
    if fc.get("results"):
        lines.append("بحثنا أولًا إن كانت جهة تحقق أخرى قد تناولته من قبل.")
    for e in c.evidence:
        line = _evidence_line(e)
        if line and line not in lines:
            lines.append(line)
    if c.official_item_id:
        it = db.get(Item, c.official_item_id)
        if it is not None and it.title and not _foreign(it.title):
            lines.append(f"وراجعنا البيان الرسمي «{_plain(it.title)[:160]}».")
    if v.approved_by and v.author_id and v.approved_by != v.author_id:
        lines.append("راجع محرّر ثانٍ الحكم وأدلته قبل اعتماده.")
    lines.append(f"النتيجة: «{v.label}»" + (" بدليل قاطع." if v.evidence_grade == "قاطع" else "."))
    return "\n".join(lines)[:MAX_LEN]


def current(c: Claim) -> Verdict | None:
    return next((x for x in reversed(c.verdicts) if x.status == "approved"), None)


def get_or_create(db: Session, c: Claim) -> VerificationNote | None:
    """شرح الحكم المعتمد الحالي؛ يُنشأ بالقالب أول مرة. حكم جديد (تصحيح) = شرح جديد يُراجع من جديد."""
    v = current(c)
    if v is None:
        return None
    n = db.scalar(select(VerificationNote).where(VerificationNote.verdict_id == v.id))
    if n is None:
        t = template(db, c, v)
        n = VerificationNote(claim_id=c.id, verdict_id=v.id, text=t, template_text=t, source="template", status="draft",
                             updated_at=utcnow())
        db.add(n)
        db.flush()
    return n


def approved_text(db: Session, c: Claim, v: Verdict | None = None) -> str:
    """النص المعتمد للحكم المعتمد الحالي، أو فارغ."""
    v = v or current(c)
    if v is None:
        return ""
    n = db.scalar(select(VerificationNote).where(VerificationNote.verdict_id == v.id, VerificationNote.status == "approved"))
    return n.text if n else ""


def save(db: Session, user: User, n: VerificationNote, text: str, source: str = "manual") -> VerificationNote:
    text = (text or "").strip()
    if len(text) < 10:
        raise NoteError("الشرح قصير جدًا. اكتب ما فعلتموه للتحقق بجمل بسيطة.")
    if len(text) > MAX_LEN:
        raise NoteError(f"الشرح أطول من {MAX_LEN} حرف. اختصره.")
    before = {"status": n.status, "text": n.text[:300]}
    n.text, n.source = text, source if source in ("template", "assistant", "manual") else "manual"
    n.status, n.approved_by, n.approved_at = "draft", None, None  # أي تعديل يحتاج مراجعة من جديد
    n.updated_by, n.updated_at = user.id, utcnow()
    record(db, user, "howwe.edit", "claim", str(n.claim_id), before, {"status": "draft", "text": text[:300], "source": n.source})
    return n


def four_eyes(db: Session, user: User, author_id: int | None) -> str | None:
    """قاعدة المراجعة الثنائية كما في الأحكام: من كتب الشرح أو عدّله آخرًا لا يعتمده بنفسه، إلا إن لم يكن في الفريق
    غيره ممن يكتبون الشرح (تثبيت بمستخدم واحد)، فيُسمح مع تحذير صريح."""
    from marsad.rbac.service import FOUR_EYES_KEY, SOLE_APPROVER_WARNING, get_setting, has_permission

    if not get_setting(db, FOUR_EYES_KEY, False) or author_id is None or author_id != user.id:
        return None
    others = [u for u in db.scalars(select(User).where(User.is_active.is_(True), User.id != user.id))
              if any(has_permission(u, p) for p in WRITE_PERMS)]
    if not others:
        return SOLE_APPROVER_WARNING
    raise NoteForbidden("قاعدة المراجعة الثنائية مفعّلة: لا تعتمد شرحًا كتبته أو عدّلته بنفسك؛ يعتمده زميل آخر.")


def approve(db: Session, user: User, n: VerificationNote, ok: bool = True) -> str | None:
    """يعيد تحذيرًا إن اعتُمد استثناءً (المستخدم الوحيد). NoteForbidden إن منعته القاعدة."""
    warning = None
    if ok:
        warning = four_eyes(db, user, n.updated_by)
        n.status, n.approved_by, n.approved_at = "approved", user.id, utcnow()
    else:
        n.status, n.approved_by, n.approved_at = "draft", None, None
    record(db, user, "howwe.approve" if ok else "howwe.unapprove", "claim", str(n.claim_id), None,
           {"status": n.status, "verdict_id": n.verdict_id, **({"self_approved": True} if warning else {})})
    return warning


def ai_request(db: Session, user: User, c: Claim, n: VerificationNote) -> int:
    """طلب صياغة أسلس من المساعد الذكي (المحرك أو المحركات المعدّة للمهمة). يعيد رقم الطلب."""
    from marsad.engines import service as engines

    v = current(c)
    facts = [f"الحكم: {v.label}، درجة الدليل: {v.evidence_grade}." if v else ""]
    facts.append("الشرح بالقالب:\n" + n.template_text)
    if v and v.explanation:
        facts.append("شرح الحكم كما كتبه الصحفي:\n" + v.explanation)
    b = engines.create_batch(db, user, "explain_verification", {"claim": c.text, "text": "\n\n".join(f for f in facts if f)})
    n.batch_id = b.id
    return b.id


def _norm(t: str) -> str:
    from marsad.text import normalize_ar

    return re.sub(r"\s+", " ", normalize_ar(t or ""))


def ai_view(db: Session, n: VerificationNote) -> dict | None:
    """ما قالته المحركات كما هو، وهل اختلفت صياغاتها. لا يُختار شيء نيابة عن الصحفي."""
    if not n.batch_id:
        return None
    from marsad.models.engines import EngineBatch

    b = db.get(EngineBatch, n.batch_id)
    if b is None:
        return None
    runs = [r for r in b.runs if r.task == b.task]
    out = []
    for r in runs:
        text = str((r.output or {}).get("text", "")).strip() if r.status == "ok" else ""
        out.append({"engine": r.engine_name, "ok": r.status == "ok" and bool(text), "text": text,
                    "problem": "" if r.status == "ok" else {"error": "لم يُجب هذه المرة.", "invalid": "أجاب بصيغة غير مفهومة.",
                                                            "limit": "بلغ حد الإنفاق الشهري."}.get(r.status, "لم يُجب.")})
    texts = {_norm(x["text"]) for x in out if x["ok"]}
    return {"batch_id": b.id, "status": b.status, "done": b.status == "done", "answers": out, "differ": len(texts) > 1}


def view(db: Session, c: Claim, n: VerificationNote | None) -> dict:
    if n is None:
        return {"available": False, "reason": "يُكتب «كيف تحققنا» بعد اعتماد الحكم."}
    users = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_([x for x in (n.approved_by, n.updated_by) if x])))}
    return {"available": True, "id": n.id, "verdict_id": n.verdict_id, "text": n.text, "template_text": n.template_text,
            "source": n.source, "status": n.status, "approved_by": users.get(n.approved_by, "") if n.approved_by else "",
            "approved_at": n.approved_at.isoformat() if n.approved_at else None,
            "updated_at": n.updated_at.isoformat() if n.updated_at else None, "ai": ai_view(db, n)}
