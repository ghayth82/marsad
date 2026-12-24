"""«حماية البيانات الشخصية»: أدوات عملية لقانون حماية البيانات الشخصية الأردني (رقم 24 لسنة 2023).

تنبيه: هذه أدوات تنظيم لا رأي قانوني. المواعيد والصيغ تحتاج مراجعة محامٍ قبل الاعتماد عليها.

- سجل طلبات أصحاب البيانات (الاطلاع، التصحيح، المحو، الاعتراض): من، ماذا، متى وصل، الموعد، الحالة، وسجل ما تم.
  «بيانات الشخص»: بحث بالأسماء والأرقام في الجهات والشائعات والبلاغات والحسابات والتدريب، وتصدير Word.
  دفتر المصادر مشفّر لكل صحفي: لا يقرؤه المدير؛ يُذكر عدد الصحفيين الذين يجب أن يبحثوا في دفاترهم.
- مدد الاحتفاظ لكل نوع بيانات: معاينة ما تجاوز المدة، والتنفيذ بضغطة المدير وحدها (لا محو تلقائي).
- خطة التعامل مع التسرّب: قائمة خطوات وساعتا 24 و72 ساعة من الاكتشاف.
- مسؤول حماية البيانات، وسجل أنشطة المعالجة (Word).
"""

from __future__ import annotations

import secrets
from datetime import timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.models.capabilities import BreachIncident, DataSubjectRequest

CONFIG = "pdpl.config"
RETENTION = "pdpl.retention"
DISCLAIMER = "أدوات تنظيمية لا رأي قانوني: المواعيد والصيغ مبنية على قانون حماية البيانات الشخصية الأردني لسنة 2023، وتحتاج مراجعة محامٍ قبل الاعتماد عليها."
KINDS = {"access": "الاطلاع على بياناته", "rectification": "تصحيح بياناته", "erasure": "محو بياناته", "objection": "الاعتراض على معالجتها"}
STATUSES = {"open": "جديد", "in_progress": "قيد العمل", "done": "أُنجز", "rejected": "رُفض بسبب مكتوب"}
DEFAULT_CONFIG = {"dpo_name": "", "dpo_contact": "", "dsr_days": 30}

# مدد الاحتفاظ: المفتاح ← (الاسم، ما يحدث عند التنفيذ). القيمة الافتراضية «دون حد» (لا شيء يُمحى).
RETENTION_KINDS = {
    "tips": ("البلاغات المعالجة", "يُحذف البلاغ (نصه وملفه المرتبط يبقيان في الشائعة إن حُوّل إليها)"),
    "contacts": ("جهات الاتصال (دفتر المصادر)", "يُنبَّه صاحب الدفتر ليراجعها؛ لا تُحذف من غيره لأنها مشفّرة له"),
    "foi": ("طلبات المعلومات وملفاتها", "يُنبَّه صاحب الطلب ليراجعه؛ لا يُحذف تلقائيًا"),
    "students": ("بيانات الطلاب (إجابات الواجبات والتحديات)", "تُحذف الإجابات الأقدم من المدة (الدرجات المصدّرة لا تتأثر)"),
    "senders": ("أرقام مرسلي رسائل واتساب الملصوقة", "يُحذف الرقم المحفوظ وبصمته (الشائعة تبقى ويبقى «المرسل 1» فيها)"),
}

BREACH_STEPS = [
    ("contain", "احتوِ الحادثة: أوقف التسرّب (غيّر كلمات المرور، أوقف الحساب أو الخدمة المتأثرة)", 0),
    ("evidence", "احفظ الأدلة وسجل العمليات كما هي (لا تحذف شيئًا)", 0),
    ("assess", "قيّم: ما البيانات التي تسرّبت، وكم شخصًا، وما الخطر عليهم", 24),
    ("dpo", "أبلغ مسؤول حماية البيانات ومدير المؤسسة", 24),
    ("authority", "أبلغ الجهة الرقابية المختصة بحماية البيانات الشخصية", 72),
    ("subjects", "أبلغ الأشخاص المتأثرين إن كان الخطر عليهم عاليًا، بلغة واضحة وما يفعلونه", 72),
    ("review", "راجع ما حدث وسجّل ما تغيّر لمنع تكراره", 0),
]


class PdplError(Exception):
    pass


def config(db: Session) -> dict:
    from marsad.rbac.service import get_setting

    return {**DEFAULT_CONFIG, **(get_setting(db, CONFIG, {}) or {})}


def save_config(db: Session, actor, changes: dict) -> dict:
    from marsad.rbac.service import set_setting

    cur = config(db)
    for k in ("dpo_name", "dpo_contact"):
        if k in changes:
            cur[k] = " ".join(str(changes[k] or "").split())[:300]
    if changes.get("dsr_days") is not None:
        d = int(changes["dsr_days"])
        if not 1 <= d <= 90:
            raise PdplError("مدة الرد على الطلب بين يوم و90 يومًا")
        cur["dsr_days"] = d
    set_setting(db, CONFIG, cur, actor)
    db.flush()
    return cur


# ---------- طلبات أصحاب البيانات ----------

def _code(db: Session) -> str:
    while True:
        c = "R-" + secrets.token_hex(3).upper()
        if not db.scalar(select(DataSubjectRequest.id).where(DataSubjectRequest.code == c)):
            return c


def create_request(db: Session, actor, kind: str, subject_name: str, subject_contact: str = "", identifiers: list[str] | None = None,
                   details: str = "", received_at=None) -> DataSubjectRequest:
    if kind not in KINDS:
        raise PdplError("نوع الطلب غير معروف")
    name = " ".join((subject_name or "").split())
    if len(name) < 2:
        raise PdplError("اكتب اسم صاحب الطلب")
    received = received_at or utcnow()
    ids = [" ".join(str(x).split())[:200] for x in ([name] + list(identifiers or [])) if str(x).strip()]
    r = DataSubjectRequest(code=_code(db), kind=kind, subject_name=name[:300], subject_contact=(subject_contact or "")[:300],
                           identifiers=list(dict.fromkeys(ids))[:10], details=(details or "")[:4000], received_at=received,
                           due_at=received + timedelta(days=config(db)["dsr_days"]), created_by=actor.id if actor else None,
                           log=[{"at": utcnow().isoformat(timespec="seconds"), "by": actor.id if actor else None, "text": "سُجّل الطلب"}])
    db.add(r)
    db.flush()
    record(db, actor, "pdpl.request", "dsr", r.code, None, {"kind": kind})
    return r


def update_request(db: Session, actor, r: DataSubjectRequest, status: str | None = None, note: str = "") -> DataSubjectRequest:
    before = {"status": r.status}
    if status:
        if status not in STATUSES:
            raise PdplError("حالة غير معروفة")
        if status == "rejected" and len(note.strip()) < 5:
            raise PdplError("اكتب سبب الرفض (يُبلَّغ به صاحب الطلب)")
        r.status = status
        r.closed_at = utcnow() if status in ("done", "rejected") else None
    if note.strip() or status:
        text = (f"الحالة: {STATUSES[status]}. " if status else "") + note.strip()[:1000]
        r.log = [*(r.log or []), {"at": utcnow().isoformat(timespec="seconds"), "by": actor.id, "text": text.strip()}]
    record(db, actor, "pdpl.request_update", "dsr", r.code, before, {"status": r.status})
    return r


def request_view(r: DataSubjectRequest, now=None) -> dict:
    now = now or utcnow()
    due = r.due_at if r.due_at.tzinfo else r.due_at.replace(tzinfo=now.tzinfo)
    left = (due - now).total_seconds() / 86400
    return {"id": r.id, "code": r.code, "kind": r.kind, "kind_ar": KINDS.get(r.kind, r.kind), "subject_name": r.subject_name,
            "subject_contact": r.subject_contact, "identifiers": r.identifiers, "details": r.details,
            "received_at": r.received_at.isoformat(), "due_at": r.due_at.isoformat(), "status": r.status,
            "status_ar": STATUSES.get(r.status, r.status), "log": r.log, "closed_at": r.closed_at.isoformat() if r.closed_at else None,
            "days_left": round(left, 1), "late": r.status in ("open", "in_progress") and left < 0}


def find_person(db: Session, identifiers: list[str], user=None) -> list[dict]:
    """أين تظهر بيانات الشخص: [{القسم، العدد، الصفوف}]. بحث بالنص كما كُتب وبصيغته الموحّدة، والأرقام بكل صيغها
    (0791234567 و+962 79 123 4567). أرقام مرسلي واتساب بالبصمة، ولا يظهر الرقم إلا لمن يملك «رؤية أرقام المرسلين»."""
    from marsad.models import User
    from marsad.models.analysis import Entity
    from marsad.models.claims import Claim
    from marsad.models.classroom import AssignmentAnswer, Certificate, ClassMember
    from marsad.models.desk import Contact, InfoRequest
    from marsad.models.tools import Tip
    from marsad.text import normalize_ar

    terms = [t for t in identifiers if len(t.strip()) >= 3][:10]
    if not terms:
        return []
    norms = [normalize_ar(t) for t in terms]
    out: list[dict] = []

    def like(col, vals):
        return or_(*[col.ilike(f"%{v}%") for v in vals])

    ents = db.scalars(select(Entity).where(or_(like(Entity.name, terms), like(Entity.norm, norms))).limit(200)).all()
    out.append({"key": "entities", "label": "الأشخاص والجهات", "rows": [f"{e.name} ({'شخص' if e.kind == 'person' else 'جهة'})" for e in ents]})
    cl = db.scalars(select(Claim).where(or_(like(Claim.speaker, terms), like(Claim.norm, norms))).limit(200)).all()
    out.append({"key": "claims", "label": "الشائعات (قائلها أو نصها)", "rows": [f"#{c.id}: {c.text[:160]}" for c in cl]})
    tips = db.scalars(select(Tip).where(like(Tip.text, terms)).limit(200)).all()
    out.append({"key": "tips", "label": "البلاغات", "rows": [f"{t.code}: {t.text[:160]}" for t in tips]})
    users = db.scalars(select(User).where(or_(like(User.full_name, terms), like(User.email, terms))).limit(50)).all()
    out.append({"key": "users", "label": "حسابات البرنامج", "rows": [f"{u.full_name} <{u.email}>" for u in users]})
    uids = [u.id for u in users]
    if uids:
        n_mem = db.scalar(select(func.count()).select_from(ClassMember).where(ClassMember.user_id.in_(uids))) or 0
        n_ans = db.scalar(select(func.count()).select_from(AssignmentAnswer).where(AssignmentAnswer.user_id.in_(uids))) or 0
        n_cert = db.scalar(select(func.count()).select_from(Certificate).where(Certificate.user_id.in_(uids))) or 0
        rows = [f"عضوية صفوف: {n_mem}", f"إجابات واجبات: {n_ans}", f"شهادات: {n_cert}"] if (n_mem or n_ans or n_cert) else []
    else:
        rows = []
    out.append({"key": "classroom", "label": "التدريب (صفوف وإجابات وشهادات)", "rows": rows})
    foi = db.scalars(select(InfoRequest).where(or_(like(InfoRequest.subject, terms), like(InfoRequest.details, terms),
                                                   like(InfoRequest.authority, terms))).limit(200)).all()
    foi_rows = [f"#{r.id}: {r.subject[:160]}" for r in foi]
    out.append({"key": "foi", "label": "طلبات المعلومات", "rows": foi_rows[:200]})
    out += _more_places(db, terms, norms, user)
    owners = db.scalar(select(func.count(func.distinct(Contact.owner_id)))) or 0
    out.append({"key": "contacts", "label": "دفتر المصادر (مشفّر لكل صحفي)", "rows": [],
                "note": f"لا يستطيع المدير قراءته. اطلب من أصحاب الدفاتر ({owners}) البحث في دفاترهم عن الاسم." if owners else ""})
    for s in out:
        s["count"] = len(s["rows"])
    return out


def _digits(t: str) -> str:
    import re

    from marsad.claims.senders import DIGITS

    return re.sub(r"\D", "", (t or "").translate(DIGITS))


def _more_places(db: Session, terms: list[str], norms: list[str], user) -> list[dict]:
    """ما فات البحث الأول (r1 B7): أرقام مرسلي واتساب، والنص الأصلي الملصوق، والأدلة وملاحظاتها، وشروح الأحكام،
    و«كيف تحققنا»، والأخبار المرصودة. الهاتف يُطابق بأرقامه لا بشكل كتابته."""
    from sqlalchemy import String, cast

    from marsad.claims import senders
    from marsad.models.claims import Claim, Evidence, Verdict
    from marsad.models.monitoring import Item
    from marsad.models.observatory import VerificationNote

    phones = [p for t in terms for p in senders.phone_variants(t)]
    nsn = sorted({_digits(p)[-9:] for p in phones if len(_digits(p)) >= 9})  # الرقم الوطني دون مفتاح الدولة
    words = [t for t in terms if not senders.phone_variants(t)]

    def hit(text: str) -> bool:
        if not text:
            return False
        if any(w and w in text for w in words) or any(n and n in normalize(text) for n in norms if n and not _digits(n)):
            return True
        d = _digits(text)
        return any(n in d for n in nsn)

    def cands(col):
        conds = [col.ilike(f"%{w}%") for w in words] + [col.ilike(f"%{n[-4:]}%") for n in nsn]
        return or_(*conds) if conds else None

    from marsad.text import normalize_ar as normalize

    out = []
    snd = senders.find(db, terms, user)
    out.append({"key": "senders", "label": "مرسلو رسائل واتساب الملصوقة", "rows": snd,
                "note": "" if snd or not phones else "لا رقم مطابق محفوظ (أو طريقة الحفظ «لا يُحفظ»)."})
    q = cands(cast(Claim.meta, String))
    rows = [f"#{c.id}: النص الأصلي الملصوق أو الأرقام المستخرجة" for c in db.scalars(select(Claim).where(q).limit(400))
            if hit(str((c.meta or {}).get("intake") or ""))] if q is not None else []
    out.append({"key": "intake", "label": "النص الأصلي للشائعات الملصوقة", "rows": rows[:200]})
    q = or_(*(x for x in (cands(Evidence.title), cands(Evidence.note), cands(Evidence.url)) if x is not None)) if (words or nsn) else None
    rows = [f"#{e.claim_id}: دليل «{(e.title or '')[:80]}»" for e in db.scalars(select(Evidence).where(q).limit(400))
            if hit(f"{e.title} {e.note} {e.url}")] if q is not None else []
    out.append({"key": "evidence", "label": "الأدلة وملاحظاتها", "rows": rows[:200]})
    q = cands(Verdict.explanation)
    rows = [f"#{v.claim_id}: شرح الحكم «{v.label}»" for v in db.scalars(select(Verdict).where(q).limit(400))
            if hit(v.explanation or "")] if q is not None else []
    out.append({"key": "verdicts", "label": "شروح الأحكام", "rows": rows[:200]})
    q = cands(VerificationNote.text)
    rows = [f"#{n.claim_id}: «كيف تحققنا»" for n in db.scalars(select(VerificationNote).where(q).limit(400))
            if hit(n.text or "")] if q is not None else []
    out.append({"key": "howwe", "label": "«كيف تحققنا»", "rows": rows[:200]})
    q = or_(*(x for x in (cands(Item.title), cands(Item.text)) if x is not None)) if (words or nsn) else None
    rows = [f"خبر #{i.id}: {(i.title or '')[:120]}" for i in db.scalars(select(Item).where(q).order_by(Item.id.desc()).limit(400))
            if hit(f"{i.title} {i.text}")] if q is not None else []
    out.append({"key": "items", "label": "الأخبار المرصودة", "rows": rows[:200]})
    return out


def person_doc(db: Session, r: DataSubjectRequest, user=None):
    from marsad.core.exports import Doc

    found = find_person(db, r.identifiers or [r.subject_name], user)
    v = request_view(r)
    blocks: list[tuple] = [("notice", DISCLAIMER),
                           ("kv", [("رقم الطلب", r.code), ("النوع", v["kind_ar"]), ("صاحب الطلب", r.subject_name),
                                   ("وسيلة التواصل", r.subject_contact or "—"), ("وصل في", r.received_at), ("الموعد", r.due_at),
                                   ("الحالة", v["status_ar"]), ("بُحث بـ", "، ".join(r.identifiers or []))])]
    for s in found:
        blocks.append(("h", f"{s['label']} ({s['count']})"))
        if s["rows"]:
            blocks.append(("list", s["rows"]))
        else:
            blocks.append(("p", s.get("note") or "لا شيء."))
    blocks.append(("h", "سجل الطلب"))
    blocks.append(("list", [f"{x.get('at', '')}: {x.get('text', '')}" for x in (r.log or [])]))
    return Doc(f"بيانات {r.subject_name} - طلب {r.code}", blocks, {"name": f"طلب {r.code}"})


# ---------- مدد الاحتفاظ ----------

def retention(db: Session) -> dict:
    from marsad.rbac.service import get_setting

    cur = get_setting(db, RETENTION, {}) or {}
    return {k: cur.get(k) for k in RETENTION_KINDS}


def save_retention(db: Session, actor, changes: dict) -> dict:
    from marsad.rbac.service import set_setting

    cur = retention(db)
    for k, v in changes.items():
        if k not in RETENTION_KINDS:
            continue
        if v in (None, "", 0):
            cur[k] = None
            continue
        d = int(v)
        if not 30 <= d <= 3650:
            raise PdplError("مدة الاحتفاظ بين 30 يومًا و10 سنوات")
        cur[k] = d
    set_setting(db, RETENTION, cur, actor)
    db.flush()
    return cur


def _candidates(db: Session, key: str, days: int, now=None):
    from marsad.models.classroom import AssignmentAnswer, ChallengeEntry
    from marsad.models.desk import Contact, InfoRequest
    from marsad.models.tools import Tip

    cut = (now or utcnow()) - timedelta(days=days)
    if key == "tips":
        from marsad.deskx.legal import held_claim_ids

        held = held_claim_ids(db)  # «حفظ قانوني» مفتوح: بلاغات الشائعة لا تُمحى
        q = select(Tip).where(Tip.received_at < cut, Tip.status != "new")
        return [q.where(Tip.claim_id.is_(None) | Tip.claim_id.not_in(held)) if held else q]
    if key == "contacts":
        return [select(Contact).where(func.coalesce(Contact.last_contacted_at, Contact.updated_at) < cut)]
    if key == "foi":
        return [select(InfoRequest).where(InfoRequest.updated_at < cut)]
    if key == "senders":
        from marsad.models.privacy import ClaimSender

        return [select(ClaimSender).where(ClaimSender.created_at < cut)]
    if key == "students":
        return [select(AssignmentAnswer).where(AssignmentAnswer.submitted_at < cut),
                select(ChallengeEntry).where(ChallengeEntry.submitted_at < cut)]
    return []


def preview(db: Session, now=None) -> list[dict]:
    """ما تجاوز مدة الاحتفاظ الآن. لا يُمحى شيء هنا."""
    ret = retention(db)
    out = []
    for k, (label, action) in RETENTION_KINDS.items():
        days = ret.get(k)
        n = 0
        if days:
            for q in _candidates(db, k, days, now):
                n += db.scalar(select(func.count()).select_from(q.subquery())) or 0
        out.append({"key": k, "label": label, "action": action, "days": days, "due": n})
    return out


def execute(db: Session, actor, key: str, now=None) -> dict:
    """ينفّذ مدة الاحتفاظ لنوع واحد بضغطة المدير. جهات الاتصال وطلبات المعلومات: تنبيه أصحابها لا حذف."""
    from marsad.models.engines import Notification

    days = retention(db).get(key)
    if key not in RETENTION_KINDS or not days:
        raise PdplError("لا مدة احتفاظ محددة لهذا النوع")
    done = 0
    if key in ("contacts", "foi"):
        owners: dict[int, int] = {}
        for row in db.scalars(_candidates(db, key, days, now)[0]):
            if row.owner_id:
                owners[row.owner_id] = owners.get(row.owner_id, 0) + 1
        what = "جهة اتصال لم تتواصل معها" if key == "contacts" else "طلب معلومات لم يتغير"
        for uid, n in owners.items():
            db.add(Notification(user_id=uid, kind="pdpl.retention",
                                text=f"حماية البيانات: {n} {what} منذ أكثر من {days} يومًا. راجعها واحذف ما لم تعد تحتاجه."))
            done += n
    else:
        for q in _candidates(db, key, days, now):
            for row in db.scalars(q).all():
                db.delete(row)
                done += 1
    record(db, actor, "pdpl.retention_run", "retention", key, None, {"days": days, "rows": done})
    db.flush()
    return {"key": key, "rows": done}


# ---------- التسرّب ----------

def create_breach(db: Session, actor, title: str, description: str = "", discovered_at=None) -> BreachIncident:
    t = " ".join((title or "").split())
    if len(t) < 3:
        raise PdplError("اكتب وصفًا قصيرًا للحادثة")
    b = BreachIncident(title=t[:300], description=(description or "")[:4000], discovered_at=discovered_at or utcnow(),
                       created_by=actor.id, checklist={})
    db.add(b)
    db.flush()
    record(db, actor, "pdpl.breach", "breach", str(b.id), None, {"title": b.title})
    return b


def tick_step(db: Session, actor, b: BreachIncident, step: str, done: bool = True) -> BreachIncident:
    if step not in {k for k, _, _ in BREACH_STEPS}:
        raise PdplError("خطوة غير معروفة")
    cl = dict(b.checklist or {})
    if done:
        cl[step] = {"done_at": utcnow().isoformat(timespec="seconds"), "by": actor.id}
    else:
        cl.pop(step, None)
    b.checklist = cl
    if step == "authority":
        b.authority_notified_at = utcnow() if done else None
    if step == "subjects":
        b.subjects_notified_at = utcnow() if done else None
    if all(k in cl for k, _, _ in BREACH_STEPS):
        b.status = "closed"
    elif "contain" in cl:
        b.status = "contained"
    else:
        b.status = "open"
    record(db, actor, "pdpl.breach_step", "breach", str(b.id), None, {"step": step, "done": done})
    return b


def breach_view(b: BreachIncident, now=None) -> dict:
    now = now or utcnow()
    disc = b.discovered_at if b.discovered_at.tzinfo else b.discovered_at.replace(tzinfo=now.tzinfo)
    hours = (now - disc).total_seconds() / 3600
    clocks = []
    for h in (24, 72):
        steps = [k for k, _, d in BREACH_STEPS if d == h]
        met = all(k in (b.checklist or {}) for k in steps)
        clocks.append({"hours": h, "deadline": (disc + timedelta(hours=h)).isoformat(), "left_hours": round(h - hours, 1),
                       "met": met, "late": not met and hours > h})
    return {"id": b.id, "title": b.title, "description": b.description, "discovered_at": b.discovered_at.isoformat(),
            "status": b.status, "notes": b.notes, "clocks": clocks,
            "steps": [{"key": k, "text": t, "within_hours": d or None, "done": k in (b.checklist or {}),
                       "done_at": (b.checklist or {}).get(k, {}).get("done_at")} for k, t, d in BREACH_STEPS]}


# ---------- سجل أنشطة المعالجة ----------

def processing_records(db: Session) -> list[dict]:
    ret = retention(db)

    def keep(k: str, fallback: str) -> str:
        return f"{ret[k]} يومًا" if ret.get(k) else fallback

    return [
        {"activity": "رصد الأخبار والمنشورات العامة", "purpose": "التحقق من المعلومات المتداولة", "data": "نصوص منشورة للعامة وأسماء من وردوا فيها",
         "subjects": "كتّاب وأشخاص عامون", "retention": "ما دام المصدر متابعًا", "safeguards": "مصادر عامة فقط؛ لا تُنشر تقييمات المواقع"},
        {"activity": "الشائعات والأحكام", "purpose": "التحقق والنشر بعد المراجعة الثنائية", "data": "نص الشائعة وقائلها والأدلة",
         "subjects": "قائلو الشائعات (غالبًا جهات وشخصيات عامة)", "retention": "أرشيف دائم",
         "safeguards": "علامة «يذكر أشخاصًا عاديين» تحجب الأسماء عن كل ما يُنشر"},
        {"activity": "بلاغات الجمهور", "purpose": "استقبال ما يشك فيه الجمهور والرد عليه", "data": "نص البلاغ وملفه ومعرّف المحادثة",
         "subjects": "المُبلِّغون", "retention": f"معرّف المحادثة 90 يومًا؛ البلاغ {keep('tips', 'دون حد محدد')}",
         "safeguards": "المعرّف مشفّر؛ لا رد إلا بضغطة محرّر"},
        {"activity": "دفتر المصادر (جهات الاتصال)", "purpose": "تواصل الصحفي مع مصادره", "data": "الاسم ووسائل التواصل والملاحظات",
         "subjects": "مصادر الصحفيين", "retention": keep("contacts", "يقرره صاحب الدفتر"),
         "safeguards": "مشفّر لكل صحفي برمزه؛ لا يقرؤه المدير؛ لا يُرسل إلى محركات سحابية"},
        {"activity": "طلبات الحصول على المعلومات", "purpose": "متابعة طلبات الصحفيين للجهات", "data": "نص الطلب وردود الجهات",
         "subjects": "موظفو الجهات", "retention": keep("foi", "يقرره صاحب الطلب"), "safeguards": "خاصة بصاحبها"},
        {"activity": "التدريب والصفوف", "purpose": "تعليم التحقق وتقييمه", "data": "أسماء الطلاب وإجاباتهم ودرجاتهم",
         "subjects": "الطلاب والمتدربون", "retention": keep("students", "حتى يحذفها المدرّس"), "safeguards": "يراها المدرّس وصاحبها"},
        {"activity": "الحسابات وسجل العمليات", "purpose": "الدخول والأمان والمساءلة", "data": "الاسم والبريد وعناوين الشبكة",
         "subjects": "مستخدمو البرنامج", "retention": "ما دام الحساب قائمًا؛ السجل لا يُحذف", "safeguards": "التحقق بخطوتين وتنبيه الدخول"},
        {"activity": "المحركات (الذكاء الاصطناعي)", "purpose": "المساعدة في التحليل", "data": "نصوص يرسلها الصحفي",
         "subjects": "من وردوا في النصوص", "retention": "سجل التشغيل",
         "safeguards": "بيانات التحقيقات والمصادر والبلاغات لا تُرسل إلى خدمات سحابية افتراضيًا؛ النموذج المحلي أولًا"},
    ]


def records_doc(db: Session):
    from marsad.core.exports import Doc, Table

    cfg = config(db)
    t = Table("سجل أنشطة المعالجة", [("activity", "النشاط"), ("purpose", "الغرض"), ("data", "البيانات"), ("subjects", "أصحابها"),
                                    ("retention", "مدة الاحتفاظ"), ("safeguards", "الحماية")], processing_records(db))
    return Doc("سجل أنشطة معالجة البيانات الشخصية", [
        ("notice", DISCLAIMER),
        ("kv", [("مسؤول حماية البيانات", cfg["dpo_name"] or "لم يُحدَّد بعد"), ("وسيلة التواصل معه", cfg["dpo_contact"] or "—"),
                ("مدة الرد على طلبات أصحاب البيانات", f"{cfg['dsr_days']} يومًا")]),
        ("table", t)], {"name": "سجل أنشطة المعالجة"})


def due_notifications(db: Session, now=None) -> int:
    """تنبيه المدراء بالطلبات التي يقترب موعدها (يومان) أو فات، مرة واحدة لكل طلب وحالة."""
    from marsad.models.engines import Notification

    now = now or utcnow()
    n = 0
    for r in db.scalars(select(DataSubjectRequest).where(DataSubjectRequest.status.in_(["open", "in_progress"]))):
        v = request_view(r, now)
        flag = "late" if v["late"] else "soon" if v["days_left"] <= 2 else ""
        if not flag or any(x.get("flag") == flag for x in (r.log or [])):
            continue
        r.log = [*(r.log or []), {"at": now.isoformat(timespec="seconds"), "by": None, "flag": flag,
                                  "text": "فات الموعد" if flag == "late" else "يقترب الموعد"}]
        db.add(Notification(kind="pdpl.due", text=f"طلب صاحب بيانات {r.code} ({v['kind_ar']}): "
                                                   f"{'فات موعده' if flag == 'late' else 'موعده بعد يومين أو أقل'}. /admin/privacy"))
        n += 1
    return n
