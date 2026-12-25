"""الخصوصية (J1): أرقام مرسلي رسائل واتساب الملصوقة ومن يراها (قرار غيث D2)، وطريقة الرد على المبلّغين (D1)."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from marsad.api.deps import current_user, require
from marsad.claims import senders
from marsad.db import get_db
from marsad.models import User
from marsad.models.claims import Claim
from marsad.rbac.service import effective_permissions

router = APIRouter(prefix="/api", tags=["privacy"])
admin = require("users.manage")
CLAIMS = {"claims.create", "verdicts.propose", "verdicts.approve"}


def _claim(db: Session, cid: int, user: User) -> Claim:
    if not CLAIMS & effective_permissions(user):
        raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
    c = db.get(Claim, cid)
    if c is None:
        raise HTTPException(404, "غير موجود")
    return c


@router.get("/claims/{cid}/senders")
def claim_senders(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _claim(db, cid, user)
    return {"senders": senders.for_claim(db, c, user), "can_view": senders.can_view(db, user),
            "store": senders.config(db)["store"]}


class RevealIn(BaseModel):
    position: int | None = None
    reason: str = Field(..., min_length=5, max_length=300)  # سبب مكتوب لكل إظهار (K2، r2 I4)


@router.post("/claims/{cid}/senders/reveal")
def reveal(cid: int, body: RevealIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _claim(db, cid, user)
    try:
        out = senders.reveal(db, user, c, body.position)
    except senders.SenderError as e:
        db.rollback()
        raise HTTPException(403 if "لا تملك" in str(e) else 422, str(e)) from None
    from marsad.audit import record
    from marsad.org import sensitive

    record(db, user, "sender.reveal_reason", "claim", str(c.id), None, {"reason": body.reason.strip()})
    sensitive.alert(db, user, "sender.reveal", f"أظهر رقم مرسل في الشائعة #{c.id} — السبب: {body.reason.strip()[:200]}")
    db.commit()
    return {"senders": out, "note": "سُجّل هذا الإظهار في سجل العمليات."}


@router.get("/admin/privacy")
def privacy_admin(_: User = Depends(admin), db: Session = Depends(get_db)):
    from marsad.tools import tips

    return {"senders": senders.admin_view(db), "tips": {"mode": tips.reply_mode(db), "modes": tips.REPLY_MODES}}


class SendersIn(BaseModel):
    store: str | None = None
    view: str | None = None
    delete_existing: bool | None = None


@router.put("/admin/privacy/senders")
def privacy_senders(body: SendersIn, user: User = Depends(admin), db: Session = Depends(get_db)):
    try:
        r = senders.set_config(db, user, body.store, body.view, body.delete_existing)
    except senders.SenderError as e:
        db.rollback()
        msg = str(e)
        if msg.startswith("ASK|"):
            from fastapi.responses import JSONResponse

            return JSONResponse({"detail": msg[4:], "ask": "delete_existing", "counts": senders.counts(db)}, status_code=409)
        raise HTTPException(422, msg) from None
    db.commit()
    return r


class GrantIn(BaseModel):
    subject: str = Field(..., pattern="^(user|role)$")
    subject_id: int
    expires_at: str | None = None  # يوم/شهر/سنة أو ISO؛ فارغ = دون انتهاء


def _date(s: str | None) -> datetime | None:
    if not s or not s.strip():
        return None
    s = s.strip()
    try:
        if "/" in s:
            d, m, y = (int(x) for x in s.split("/"))
            return datetime(y, m, d, 23, 59, tzinfo=timezone.utc)
        x = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return x if x.tzinfo else x.replace(tzinfo=timezone.utc)
    except ValueError:
        raise HTTPException(422, "التاريخ بصيغة يوم/شهر/سنة، مثل 31/1/2027") from None


@router.post("/admin/privacy/senders/grants")
def add_grant(body: GrantIn, user: User = Depends(admin), db: Session = Depends(get_db)):
    from marsad.org import sensitive

    try:  # موافقة شخص ثانٍ إن فعّلها المدير في «الأمان» (K2)
        sensitive.gate(db, user, "senders.grant", f"منح «رؤية أرقام المرسلين» ({body.subject} {body.subject_id})",
                       {"subject": body.subject, "subject_id": body.subject_id})
    except sensitive.NeedsApproval as e:
        db.commit()
        return sensitive.accepted(e)
    try:
        senders.grant(db, user, body.subject, body.subject_id, _date(body.expires_at))
    except senders.SenderError as e:
        db.rollback()
        raise HTTPException(422, str(e)) from None
    db.commit()
    return senders.admin_view(db)


@router.delete("/admin/privacy/senders/grants/{gid}")
def del_grant(gid: int, user: User = Depends(admin), db: Session = Depends(get_db)):
    try:
        senders.revoke(db, user, gid)
    except senders.SenderError as e:
        raise HTTPException(404, str(e)) from None
    db.commit()
    return senders.admin_view(db)


@router.get("/claims/{cid}/reach")
def claim_reach(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """«من وصله الحكم السابق» بعد التصحيح، بإجراء لكل صف (r1 I8)."""
    from marsad.observatory import public_out

    return public_out.reach(db, _claim(db, cid, user))


@router.post("/claims/{cid}/copied")
def claim_copied(cid: int, what: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    """نُسخ نص عام أو نُزّلت بطاقة: يُسجَّل ليعرف «من وصله الحكم السابق» أين خرج إن صُحّح."""
    from marsad.audit import record

    c = _claim(db, cid, user)
    record(db, user, "public.copy", "claim", str(c.id), None, {"what": what[:20]})
    db.commit()
    return {"ok": True}


@router.get("/admin/privacy/precision")
def privacy_precision(days: int = 90, _: User = Depends(admin), db: Session = Depends(get_db)):
    """«دقة قواعد الخصوصية» (r3 I8): كم مرة أبقى المحررون ما أبرزته كل قاعدة. أرقام فقط، ولا يتغير شيء آليًا."""
    from marsad.observatory import public_out

    return {"days": max(1, min(days, 365)), "rules": public_out.rule_precision(db, max(1, min(days, 365)))}
