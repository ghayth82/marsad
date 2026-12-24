from __future__ import annotations

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from marsad.auth.service import user_from_session  # noqa: F401 — يستورده api/auth.py من هنا
from marsad.db import get_db
from marsad.models import User
from marsad.rbac.service import effective_permissions

SESSION_COOKIE = "marsad_session"


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    from marsad.auth.service import IDLE_MESSAGE, session_state

    user, why = session_state(db, request.cookies.get(SESSION_COOKIE))
    if user is None:
        raise HTTPException(401, IDLE_MESSAGE if why == "idle" else "سجّل الدخول أولًا")
    return user


def require(*permissions: str):
    """يتطلب كل الصلاحيات المذكورة."""

    def dep(user: User = Depends(current_user)) -> User:
        perms = effective_permissions(user)
        missing = [p for p in permissions if p not in perms]
        if missing:
            raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
        return user

    return dep


def read_upload(f, limit: int, too_big: str) -> bytes:
    """يقرأ ملفًا مرفوعًا من مكانه المؤقت (يكتبه الخادم على القرص أثناء الرفع) دون تجاوز الحد،
    ويرفض الأكبر برسالة too_big. للمسارات العادية (def) التي تعمل خارج حلقة الخادم."""
    fh = f.file
    fh.seek(0, 2)
    size = fh.tell()
    fh.seek(0)
    if size > limit:
        raise HTTPException(413, too_big)
    return fh.read(limit + 1)
