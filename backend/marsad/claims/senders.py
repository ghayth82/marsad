"""أرقام مرسلي رسائل واتساب الملصوقة (قرار غيث D2، 24 ديسمبر).

- الحفظ يختاره المدير: «يُحفظ مشفّرًا» (الافتراضي)، أو «بصمة» (لمعرفة أن المرسل نفسه أرسل من قبل دون حفظ الرقم)،
  أو «لا يُحفظ». تغيير الحفظ يسري من لحظته؛ والتحويل إلى طريقة أقل حفظًا يسأل: احذف المحفوظ الآن أم أبقِه حتى تنتهي
  مدة الاحتفاظ («حماية البيانات ← مدد الاحتفاظ»).
- الرؤية منفصلة: «لا أحد» (الافتراضي)، أو «المدير والمحرّرون»، أو «الجميع»، ومعها صلاحية خاصة «رؤية أرقام المرسلين»
  لشخص أو لدور بمدة اختيارية. تغيير الرؤية يسري فورًا على كل المحفوظ (قبله وبعده). كل إظهار يُكتب في سجل العمليات.
- لا يبقى الرقم في نص الشائعة ولا في «النص الأصلي» المحفوظ: يحل محله «المرسل 1»، «المرسل 2».
"""

from __future__ import annotations

import hashlib
import hmac
import re
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from marsad import crypto
from marsad.audit import record
from marsad.db import utcnow
from marsad.models import User
from marsad.models.privacy import ClaimSender, SenderViewGrant
from marsad.rbac.service import get_setting, set_setting

KEY = "privacy.senders"
STORE = {"encrypted": "يُحفظ مشفّرًا", "hash": "بصمة: اسم مستعار قابل للعكس لمن يملك مفتاح البرنامج (لمعرفة تكرار المرسل)", "none": "لا يُحفظ"}
VIEW = {"none": "لا أحد", "editors": "المدير والمحرّرون", "all": "الجميع"}
PERMISSION_AR = "رؤية أرقام المرسلين"
_LESS = {("encrypted", "hash"), ("encrypted", "none"), ("hash", "none")}
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


class SenderError(Exception):
    pass


def config(db: Session) -> dict:
    c = get_setting(db, KEY, {}) or {}
    store = c.get("store") if c.get("store") in STORE else "encrypted"
    view = c.get("view") if c.get("view") in VIEW else "none"
    return {"store": store, "view": view}


def normalize(sender: str) -> str:
    """صيغة واحدة للمقارنة: الرقم الأردني بصيغة +9627XXXXXXXX، وأي رقم آخر أرقامًا فقط، والاسم بأحرف موحّدة."""
    s = (sender or "").translate(DIGITS).strip()
    d = re.sub(r"\D", "", s)
    if len(d) >= 8 and len(d) >= len(re.sub(r"[\s\-+()‎‏\u202a-\u202e]", "", s)) - 1:
        if d.startswith("00"):
            d = d[2:]
        if d.startswith("0") and len(d) == 10:
            d = "962" + d[1:]
        elif len(d) == 9 and d.startswith("7"):
            d = "962" + d
        return "+" + d
    from marsad.text import normalize_ar

    return normalize_ar(s).lower()


def phone_variants(term: str) -> list[str]:
    """للبحث في النصوص: 0791234567 و+962791234567 و791234567 وغيرها."""
    n = normalize(term)
    if not n.startswith("+"):
        return []
    d = n[1:]
    out = {n, d, "00" + d}
    if d.startswith("962"):
        out |= {"0" + d[3:], d[3:]}
    return sorted(out, key=len)


def fingerprint(sender: str) -> str:
    key = hashlib.sha256(("marsad-sender:" + crypto.master_secret()).encode()).digest()
    return hmac.new(key, normalize(sender).encode(), hashlib.sha256).hexdigest()


def strip_phones(text: str) -> tuple[str, int]:
    """رقم هاتف داخل نص الشائعة («انشروها للأمانة 0791234567») يُحذف منه ويبقى في «الأرقام» المستخرجة."""
    from marsad.claims.parse import _PHONE

    t = text.translate(DIGITS)
    n = len(_PHONE.findall(t))
    if not n:
        return text, 0
    out = _PHONE.sub(" ", t)
    out = re.sub(r"[ \t]+", " ", out)
    out = re.sub(r"\s+([،,.:؛!؟])", r"\1", out)
    out = re.sub(r"(?:على\s+(?:الرقم|رقم)|الرقم|رقم|هاتف|للتواصل|تواصل)\s*[:：]?\s*(?=$|[\n.،])", "", out)
    return "\n".join(" ".join(x.split()) for x in out.split("\n")).strip(" -–—:،"), n


def capture(db: Session, c, info: dict) -> None:
    """بعد إنشاء الشائعة من نص ملصوق: يُحفظ المرسل بالطريقة التي اختارها المدير، ويُستبدل في البيانات المحفوظة بـ«المرسل N»،
    ويُحذف أي رقم هاتف من نص الشائعة نفسه (s10 #4)."""
    meta = dict(c.meta or {})
    intake = dict(meta.get("intake") or {})
    wa = info.get("whatsapp")
    if c.origin not in ("auto",) and not c.first_item_id:
        t, n = strip_phones(c.text)
        if n and len(t) >= 10:
            from marsad.text import normalize_ar

            c.text, c.norm = t, normalize_ar(t)
            intake.setdefault("original", info.get("original", ""))
            intake["removed"] = [*(intake.get("removed") or []), "أرقام الهواتف (محفوظة منفصلة)"]
            intake["phones"] = info.get("phones") or intake.get("phones") or []
    if wa:
        cfg = config(db)
        senders = [s for s in (wa.get("senders") or [wa.get("sender")]) if s]
        original = intake.get("original") or info.get("original") or ""
        labels = {}
        for i, s in enumerate(senders, 1):
            labels[s] = f"المرسل {i}"
            if cfg["store"] != "none":
                db.add(ClaimSender(claim_id=c.id, position=i, sender_hash=fingerprint(s),
                                   sender_enc=crypto.encrypt(s) if cfg["store"] == "encrypted" else None))
        for s, lab in sorted(labels.items(), key=lambda x: -len(x[0])):
            original = original.replace(s, lab)
        intake["original"] = original
        intake["whatsapp"] = {**wa, "sender": labels.get(wa.get("sender") or "", "المرسل 1"), "senders": list(labels.values()),
                              "stored": cfg["store"]}
    if intake != (meta.get("intake") or {}):
        meta["intake"] = intake
        c.meta = meta
    db.flush()


# ---------- من يرى ----------

def _grants(db: Session, now: datetime | None = None) -> list[SenderViewGrant]:
    now = now or utcnow()
    rows = db.scalars(select(SenderViewGrant)).all()
    return [g for g in rows if g.expires_at is None or (g.expires_at if g.expires_at.tzinfo else g.expires_at.replace(tzinfo=now.tzinfo)) > now]


def can_view(db: Session, user: User) -> bool:
    from marsad.rbac.service import active_roles, effective_permissions

    v = config(db)["view"]
    if v == "all":
        return True
    if v == "editors" and {"verdicts.approve", "users.manage"} & effective_permissions(user):
        return True
    roles = {r.id for r in active_roles(user)}
    return any((g.subject == "user" and g.subject_id == user.id) or (g.subject == "role" and g.subject_id in roles) for g in _grants(db))


def for_claim(db: Session, c, user: User) -> list[dict]:
    """للبطاقة: المرسلون دون أرقامهم، وكم مرة أرسل كل واحد شائعات أخرى، وهل يستطيع المستخدم إظهار الرقم."""
    rows = db.scalars(select(ClaimSender).where(ClaimSender.claim_id == c.id).order_by(ClaimSender.position)).all()
    if not rows:
        return []
    allowed = can_view(db, user)
    out = []
    for r in rows:
        others = list(db.scalars(select(ClaimSender.claim_id).where(ClaimSender.sender_hash == r.sender_hash,
                                                                    ClaimSender.claim_id != c.id).distinct().limit(20)))
        out.append({"position": r.position, "label": f"المرسل {r.position}", "stored": "encrypted" if r.sender_enc else "hash",
                    "others": others, "can_reveal": bool(allowed and r.sender_enc)})
    return out


def reveal(db: Session, user: User, c, position: int | None = None) -> list[dict]:
    """يُظهر الرقم لمن يُسمح له، ويُكتب كل إظهار في سجل العمليات (من، متى، أي شائعة)."""
    if not can_view(db, user):
        raise SenderError("لا تملك «رؤية أرقام المرسلين». يمنحها المدير من «الإدارة ← حماية البيانات الشخصية».")
    q = select(ClaimSender).where(ClaimSender.claim_id == c.id, ClaimSender.sender_enc.is_not(None)).order_by(ClaimSender.position)
    if position is not None:
        q = q.where(ClaimSender.position == position)
    rows = db.scalars(q).all()
    if not rows:
        raise SenderError("لا رقم محفوظ لهذه الشائعة (طريقة الحفظ «بصمة» أو «لا يُحفظ»، أو حُذف بعد انتهاء المدة).")
    out = []
    for r in rows:
        try:
            out.append({"position": r.position, "label": f"المرسل {r.position}", "sender": crypto.decrypt(r.sender_enc)})
        except ValueError:
            out.append({"position": r.position, "label": f"المرسل {r.position}", "sender": "", "error": "تعذّر فك التشفير"})
    record(db, user, "sender.reveal", "claim", str(c.id), None, {"positions": [x["position"] for x in out]})
    return out


# ---------- إعدادات المدير ----------

def counts(db: Session) -> dict:
    total = db.scalar(select(func.count()).select_from(ClaimSender)) or 0
    enc = db.scalar(select(func.count()).select_from(ClaimSender).where(ClaimSender.sender_enc.is_not(None))) or 0
    return {"total": total, "encrypted": enc}


def admin_view(db: Session) -> dict:
    from marsad.models import Role

    names = {u.id: u.full_name or u.email for u in db.scalars(select(User))}
    roles = {r.id: r.name_ar for r in db.scalars(select(Role))}
    now = utcnow()
    grants = []
    for g in db.scalars(select(SenderViewGrant).order_by(SenderViewGrant.id)).all():
        exp = g.expires_at if (g.expires_at is None or g.expires_at.tzinfo) else g.expires_at.replace(tzinfo=now.tzinfo)
        grants.append({"id": g.id, "subject": g.subject, "subject_id": g.subject_id,
                       "name": (names if g.subject == "user" else roles).get(g.subject_id, "—"),
                       "expires_at": exp.isoformat() if exp else None, "expired": bool(exp and exp <= now)})
    return {**config(db), "stores": STORE, "views": VIEW, "permission": PERMISSION_AR, "grants": grants, "counts": counts(db),
            "note": "الرؤية تسري فورًا على كل الأرقام المحفوظة، قبل التغيير وبعده. طريقة الحفظ تسري من لحظة تغييرها. كل إظهار يُسجَّل."}


def set_config(db: Session, user: User, store: str | None = None, view: str | None = None, delete_existing: bool | None = None) -> dict:
    cur = config(db)
    new = dict(cur)
    if store is not None:
        if store not in STORE:
            raise SenderError("طريقة الحفظ: يُحفظ مشفّرًا، أو بصمة، أو لا يُحفظ")
        new["store"] = store
    if view is not None:
        if view not in VIEW:
            raise SenderError("من يرى: لا أحد، أو المدير والمحرّرون، أو الجميع")
        new["view"] = view
    less = (cur["store"], new["store"]) in _LESS
    have = counts(db)
    needs = have["encrypted"] if new["store"] == "hash" else have["total"]
    if less and needs and delete_existing is None:
        raise SenderError("ASK|" + ("في البرنامج أرقام محفوظة من قبل. احذفها الآن، أو أبقِها حتى تنتهي مدة الاحتفاظ؟"))
    deleted = 0
    if less and delete_existing:
        if new["store"] == "none":
            deleted = db.execute(delete(ClaimSender)).rowcount or 0
        else:
            for r in db.scalars(select(ClaimSender).where(ClaimSender.sender_enc.is_not(None))):
                r.sender_enc = None
                deleted += 1
    set_setting(db, KEY, new, user)
    record(db, user, "senders.config", "setting", KEY, cur, {**new, **({"deleted": deleted} if less else {})})
    db.flush()
    return {**admin_view(db), "deleted": deleted}


def grant(db: Session, user: User, subject: str, subject_id: int, expires_at: datetime | None) -> SenderViewGrant:
    from marsad.models import Role

    if subject not in ("user", "role"):
        raise SenderError("امنحها لشخص أو لدور")
    if (db.get(User, subject_id) if subject == "user" else db.get(Role, subject_id)) is None:
        raise SenderError("غير موجود")
    if expires_at is not None and expires_at <= utcnow():
        raise SenderError("تاريخ الانتهاء مضى")
    from marsad.rbac.service import active_roles

    self_grant = (subject == "user" and subject_id == user.id) or (subject == "role" and subject_id in {r.id for r in active_roles(user)})
    g = SenderViewGrant(subject=subject, subject_id=subject_id, expires_at=expires_at, granted_by=user.id)
    db.add(g)
    db.flush()
    record(db, user, "senders.grant", subject, str(subject_id), None,
           {"permission": PERMISSION_AR, "expires_at": expires_at.isoformat() if expires_at else None,
            **({"self": True} if self_grant else {})})
    if self_grant:  # مدير يمنح نفسه رؤية الأرقام: يُبلَّغ المدراء الآخرون (r2 I4)
        _tell_admins(db, user, f"🔐 منح {user.full_name or user.email} نفسه «{PERMISSION_AR}»"
                     + (f" حتى {expires_at.date().isoformat()}" if expires_at else " دون تاريخ انتهاء")
                     + ". راجع «الإدارة ← أرقام المرسلين» وسجل العمليات.\n/admin/audit")
    return g


def _tell_admins(db: Session, actor: User, text: str) -> int:
    """تنبيه داخل البرنامج لكل مدير آخر (من يملك إدارة المستخدمين)، لا لصاحب الفعل."""
    from marsad.models.engines import Notification
    from marsad.rbac.service import effective_permissions

    n = 0
    for u in db.scalars(select(User).where(User.is_active.is_(True), User.id != actor.id)).all():
        if "users.manage" in effective_permissions(u):
            db.add(Notification(user_id=u.id, kind="senders.self_grant", text=text))
            n += 1
    return n


def revoke(db: Session, user: User, gid: int) -> None:
    g = db.get(SenderViewGrant, gid)
    if g is None:
        raise SenderError("غير موجود")
    record(db, user, "senders.revoke", g.subject, str(g.subject_id), {"permission": PERMISSION_AR}, None)
    db.delete(g)
    db.flush()


# ---------- مدة الاحتفاظ و«بيانات الشخص» ----------

def purge_older(db: Session, days: int, now: datetime | None = None, dry: bool = False) -> int:
    from datetime import timedelta

    cut = (now or utcnow()) - timedelta(days=days)
    q = select(ClaimSender).where(ClaimSender.created_at < cut)
    rows = db.scalars(q).all()
    if not dry:
        for r in rows:
            db.delete(r)
        db.flush()
    return len(rows)


def find(db: Session, terms: list[str], user: User | None) -> list[str]:
    """بيانات الشخص: الشائعات التي أرسل رسالتها صاحب هذا الرقم (بالبصمة، فلا حاجة لفك التشفير للبحث).
    الرقم نفسه لا يظهر إلا لمن يملك «رؤية أرقام المرسلين»، ويُسجَّل إظهاره."""
    hashes = {fingerprint(t) for t in terms if t.strip()}
    if not hashes:
        return []
    rows = db.scalars(select(ClaimSender).where(ClaimSender.sender_hash.in_(hashes)).order_by(ClaimSender.claim_id).limit(200)).all()
    show = user is not None and can_view(db, user)
    # كل بحث برقم يُسجَّل، وجد شيئًا أم لا: من بحث ومتى وكم وجد (r2 B7)
    record(db, user, "sender.match", "dsr", "lookup", None, {"found": len(rows), "can_view": show})
    if not rows:
        return []
    if not show:  # دون «رؤية أرقام المرسلين»: عدد فقط، بلا أرقام شائعات تكشف من أرسل ماذا
        from marsad.core.arabic import count_ar

        return [f"الرقم موجود بين مرسلي رسائل واتساب ملصوقة ({count_ar(len({r.claim_id for r in rows}), 'claim')}). "
                f"أرقام الشائعات تظهر لمن يملك «{PERMISSION_AR}» فقط."]
    out = []
    for r in rows:
        num = ""
        if show and r.sender_enc:
            try:
                num = " — " + crypto.decrypt(r.sender_enc)
            except ValueError:
                num = ""
        out.append(f"#{r.claim_id}: المرسل {r.position} لرسالة واتساب ملصوقة"
                   f" ({'الرقم محفوظ مشفّرًا' if r.sender_enc else 'بصمة فقط'}){num}")
    if show and any(r.sender_enc for r in rows):
        record(db, user, "sender.reveal", "dsr", "lookup", None, {"claims": sorted({r.claim_id for r in rows})})
    return out
