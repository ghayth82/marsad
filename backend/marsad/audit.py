"""سجل التدقيق: كل عملية حساسة تُسجَّل هنا.

السجل متسلسل البصمات (يكشف التلاعب): العامل يختم السطور بالترتيب، وبصمة كل سطر = sha256(بصمة السابق + محتواه).
من يعدّل سطرًا أو يحذفه من القاعدة مباشرة يكسر السلسلة عند ذلك السطر، ومن يحذف آخر السطور يختلف عمّا حُفظ
في «رأس السجل» (يُكتب في كل نسخة احتياطية ويُختم زمنيًا مرة في اليوم إن فعّل المدير جهة الختم).
"""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad.models import AuditLog

GENESIS = "0" * 64
HEAD_KEY = "audit.head"
ANCHOR_KEY = "audit.anchor"
SEAL_AFTER = timedelta(minutes=2)  # لا يُختم سطر قبل أن تنتهي معاملته (طلب طويل على PostgreSQL)


def record(db: Session, actor, action: str, target_type: str = "", target_id: str = "",
           before: dict | None = None, after: dict | None = None, ip: str = "") -> None:
    # الحقول بطول أعمدتها: بريد طويل في محاولة دخول خاطئة لا يكسر السجل (PostgreSQL) ولا يملؤه (SQLite)
    db.add(AuditLog(actor_id=getattr(actor, "id", None), action=action[:80], target_type=(target_type or "")[:40],
                    target_id=str(target_id)[:64], before=before, after=after, ip=(ip or "")[:64]))


def quiet_setting(db: Session, key: str, value) -> None:
    """حالة داخلية تُكتب دون سطر في سجل العمليات (رأس السجل، عدّادات، حالة القفل السريع): كتابتها في السجل
    تُنتج سطرًا جديدًا كل مرة، وبعضها بصمات لا معنى لعرضها."""
    from marsad.models import SystemSetting

    row = db.get(SystemSetting, key)
    if row is None:
        db.add(SystemSetting(key=key, value=value))
        db.flush()  # دون autoflush لا يراه db.get التالي
    else:
        row.value = value


def _canon(a: AuditLog) -> bytes:
    at = a.at if a.at.tzinfo else a.at.replace(tzinfo=timezone.utc)
    body = [a.id, at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"), a.actor_id, a.action, a.target_type or "",
            a.target_id or "", a.before, a.after, a.ip or ""]
    return json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode()


def link(prev: str, a: AuditLog) -> str:
    return hashlib.sha256(prev.encode() + b"|" + _canon(a)).hexdigest()


def _last_sealed(db: Session) -> AuditLog | None:
    return db.scalar(select(AuditLog).where(AuditLog.chain_hash != "").order_by(AuditLog.id.desc()).limit(1))


def seal(db: Session, now=None, limit: int = 5000) -> int:
    """يختم ما لم يُختم بعد بالترتيب (العامل يستدعيه كل دورة). يُرجع عدد السطور المختومة."""
    from marsad.db import utcnow

    now = now or utcnow()
    last = _last_sealed(db)
    prev, after_id = (last.chain_hash, last.id) if last is not None else (GENESIS, 0)
    rows = db.scalars(select(AuditLog).where(AuditLog.chain_hash == "", AuditLog.id > after_id, AuditLog.at <= now - SEAL_AFTER)
                      .order_by(AuditLog.id).limit(limit)).all()
    for a in rows:
        prev = a.chain_hash = link(prev, a)
    if rows:
        quiet_setting(db, HEAD_KEY, {"id": rows[-1].id, "hash": prev, "at": now.isoformat(timespec="seconds")})
        db.flush()
    return len(rows)


def head(db: Session) -> dict:
    from marsad.rbac.service import get_setting

    return get_setting(db, HEAD_KEY, {}) or {}


def verify(db: Session) -> dict:
    """«تحقق من سلامة السجل»: يعيد حساب السلسلة كلها ويقارنها بالمختوم وبالرأس المحفوظ."""
    prev, n, broken = GENESIS, 0, None
    for a in db.scalars(select(AuditLog).where(AuditLog.chain_hash != "").order_by(AuditLog.id).execution_options(yield_per=2000)):
        want = link(prev, a)
        if want != a.chain_hash and broken is None:
            broken = {"id": a.id, "at": a.at.isoformat(), "action": a.action}
        prev = a.chain_hash
        n += 1
    h = head(db)
    last = _last_sealed(db)
    tail_cut = bool(h) and (last is None or last.id < int(h.get("id") or 0)
                            or (last.id == int(h.get("id") or 0) and last.chain_hash != h.get("hash")))
    late = 0
    if last is not None:
        late = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.chain_hash == "", AuditLog.id < last.id)) or 0
    pending = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.chain_hash == "")) or 0
    ok = broken is None and not tail_cut
    if broken:
        msg = (f"السلسلة مكسورة عند السطر {broken['id']}: عُدّل هذا السطر أو حُذف سطر قبله مباشرة من القاعدة. "
               "احتفظ بالنسخ الاحتياطية وقارن بها.")
    elif tail_cut:
        msg = "آخر السجل لا يطابق الرأس المحفوظ: حُذفت سطور من آخره. قارن بالرأس المكتوب في النسخ الاحتياطية."
    else:
        from marsad.core.arabic import count_ar

        line = ("سطر", "سطران", "أسطر", "سطرًا", False)
        msg = (f"السجل سليم: {count_ar(n, line)}، كلها مختومة ومتسلسلة." if n else "السجل سليم: لا سطر مختومًا بعد.") + (
            f" ما ينتظر الختم (خلال دقائق): {count_ar(pending, line)}." if pending else "")
    return {"ok": ok, "checked": n, "broken": broken, "tail_cut": tail_cut, "pending": pending, "late": late, "head": h,
            "message": msg}


def anchor_daily(db: Session, now=None) -> bool:
    """مرة في اليوم: ختم زمني لرأس السجل من الجهة التي وضعها المدير (مجانية، مثل freetsa.org). مطفأ إن لم توضع."""
    from marsad.db import utcnow
    from marsad.rbac.service import get_setting

    now = now or utcnow()
    h = head(db)
    if not h.get("hash"):
        return False
    last = get_setting(db, ANCHOR_KEY, {}) or {}
    if last.get("day") == now.date().isoformat() or last.get("hash") == h["hash"]:
        return False
    try:
        from marsad.labs import extras

        if not extras.settings(db).get("tsa_url"):
            return False
        s = extras.stamp(db, None, "audit", int(h["id"]), h["hash"])
    except Exception:  # noqa: BLE001 — الختم اختياري: فشل الشبكة لا يوقف العامل، ويُعاد غدًا
        quiet_setting(db, ANCHOR_KEY, {**last, "day": now.date().isoformat(), "error": True})
        return False
    quiet_setting(db, ANCHOR_KEY, {"day": now.date().isoformat(), "hash": h["hash"], "id": h["id"], "stamp_id": s.id,
                                 "at": s.gen_time.isoformat() if s.gen_time else None})
    return True


def engine_head(engine) -> dict:
    """رأس السجل مباشرة من القاعدة (للنسخة الاحتياطية)."""
    from sqlalchemy.orm import Session as S

    try:
        with S(engine) as db:
            last = _last_sealed(db)
            return {"id": last.id, "hash": last.chain_hash} if last is not None else {}
    except Exception:  # noqa: BLE001 — قاعدة قديمة بلا العمود: النسخة تُكمل دون الرأس
        return {}
