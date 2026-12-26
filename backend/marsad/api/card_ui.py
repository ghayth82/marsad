"""بطاقة الشائعة ومكتب الاعتماد (Q3، الجولة الرابعة): «ما سيُنشر» قبل الاعتماد."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from marsad.api.deps import current_user
from marsad.db import get_db
from marsad.models import User
from marsad.models.claims import Claim
from marsad.rbac.service import effective_permissions

router = APIRouter(prefix="/api", tags=["card"])
WORK = {"claims.create", "verdicts.propose", "verdicts.approve"}


@router.get("/claims/{cid}/approve-preview")
def approve_preview(cid: int, verdict_id: int | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """ما سيخرج للجمهور إن اعتُمد هذا الاقتراح: البطاقة والردود و«كيف تحققنا». قراءة فقط."""
    from marsad.api.claims import _travel
    from marsad.claims import approve_preview as ap

    if not WORK & effective_permissions(user):
        raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
    c = db.get(Claim, cid)
    if c is None or not _travel([c], db, user):
        raise HTTPException(404, "الشائعة غير موجودة")
    try:
        return ap.preview(db, c, verdict_id)
    except ap.PreviewError as e:
        raise HTTPException(422, str(e)) from None
