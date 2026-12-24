"""حالة مهام الخلفية (الاستيراد الكبير): «جارٍ الاستيراد: 40%» ثم النتيجة."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from marsad.api.deps import current_user
from marsad.core import jobs
from marsad.models import User
from marsad.rbac.service import effective_permissions

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.get("/{job_id}")
def job_status(job_id: str, user: User = Depends(current_user)):
    s = jobs.status(job_id[:40]) if job_id.isalnum() else None
    if s is None or (s.get("owner") != user.id and "system.manage" not in effective_permissions(user)):
        raise HTTPException(404, "غير موجود")
    return s
