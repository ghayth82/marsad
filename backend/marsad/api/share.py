"""«أرسل إلى المرصد»: الرموز الشخصية (من «تفضيلاتي») ونقطة الاستقبال للإضافة.

- /api/me/share-tokens: بجلسة المستخدم نفسه (ككل الواجهة).
- /api/share/*: برمز شخصي فقط في Authorization: Bearer، دون ملفات تعريف الارتباط. يُسمح لها بطلبات من أصل
  إضافة المتصفح (chrome-extension:// وما يشبهه) دون Access-Control-Allow-Credentials، ولا يُسمح بأي أصل آخر.
"""

from __future__ import annotations

import json
import mimetypes

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from marsad import share
from marsad.api.deps import current_user
from marsad.db import get_db
from marsad.models import User

router = APIRouter(tags=["share"])
mimetypes.add_type("application/manifest+json", ".webmanifest")  # ملف التطبيق على الهاتف


@router.post("/share-target", include_in_schema=False)
def share_target_fallback():
    """المشاركة وصلت قبل أن يعمل عامل الخدمة على الجهاز (أول تثبيت): لا نقرأها هنا، بل نطلب إعادتها."""
    from fastapi.responses import RedirectResponse

    return RedirectResponse("/share?nosw=1", status_code=303)
CORS_PATHS = ("/api/share/receive", "/api/share/ping")


@router.get("/api/me/share-tokens")
def my_tokens(user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.rbac.service import has_permission

    return {"tokens": [share.view(t) for t in share.my_tokens(db, user)], "scope": share.SCOPE_AR, "expiry_days": share.EXPIRY_DAYS,
            "allowed": has_permission(user, "claims.create"), "max_active": share.MAX_ACTIVE}


class TokenIn(BaseModel):
    name: str
    expires_days: int = 90


@router.post("/api/me/share-tokens")
def new_token(body: TokenIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        t, raw = share.create(db, user, body.name, body.expires_days)
    except share.ShareError as e:
        raise HTTPException(403 if isinstance(e, share.ShareForbidden) else 422, str(e)) from None
    db.commit()
    return {**share.view(t), "token": raw, "note": "انسخ الرمز الآن والصقه في الإضافة؛ لن يظهر مرة أخرى."}


@router.delete("/api/me/share-tokens/{tid}")
def revoke_token(tid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        t = share.revoke(db, user, tid)
    except LookupError:
        raise HTTPException(404, "غير موجود") from None
    db.commit()
    return share.view(t)


# ---------- الاستقبال (برمز شخصي) ----------

def _auth(db: Session, authorization: str | None):
    try:
        t, owner = share.authenticate(db, authorization)
    except PermissionError as e:
        code, msg = str(e).split("|", 1)
        raise HTTPException(int(code), msg) from None
    return t, owner


@router.get("/api/share/ping")
def ping(authorization: str | None = Header(None), db: Session = Depends(get_db)):
    """للإضافة: هل الخادم والرمز يعملان؟"""
    t, owner = _auth(db, authorization)
    db.commit()
    return {"ok": True, "user": owner.full_name or owner.email, "token": t.name,
            "expires_at": t.expires_at.isoformat() if t.expires_at else None}


@router.post("/api/share/receive", status_code=201)
async def receive(request: Request, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    from starlette.concurrency import run_in_threadpool

    t, owner = await run_in_threadpool(_auth, db, authorization)
    ctype = (request.headers.get("content-type") or "").lower()
    files: list[tuple[str, bytes]] = []
    if ctype.startswith("multipart/form-data"):
        from starlette.exceptions import HTTPException as StarletteHTTPException
        from starlette.formparsers import MultiPartException

        try:
            form = await request.form(max_files=share.FILES_MAX, max_fields=20)
        except (MultiPartException, StarletteHTTPException) as e:  # «Too many files…» بالإنجليزية ← رسالة عربية
            many = "files" in str(getattr(e, "detail", e)).lower()
            raise HTTPException(413 if many else 422, f"أرسل {share.FILES_MAX} ملفات على الأكثر في المرة الواحدة." if many
                                else "تعذّرت قراءة الطلب. أعد الإرسال.") from None
        fields = {k: v for k, v in form.items() if isinstance(v, str)}
        for _, v in form.multi_items():
            if not isinstance(v, str):
                raw = await v.read(share.FILE_MAX + 1)
                files.append((v.filename or "ملف", raw))
    else:
        raw = await request.body()
        if len(raw) > 2 * 1024 * 1024:
            raise HTTPException(413, "الطلب كبير جدًا")
        try:
            fields = json.loads(raw or b"{}")
        except ValueError:
            raise HTTPException(422, "صيغة الطلب غير مفهومة") from None
        if not isinstance(fields, dict):
            raise HTTPException(422, "صيغة الطلب غير مفهومة")
    bad = [k for k in ("kind", "title", "text", "url", "link", "image_url", "via") if fields.get(k) is not None and not isinstance(fields.get(k), str)]
    if bad:
        raise HTTPException(422, "كل حقل يُرسل نصًا (العنوان والنص والرابط).")
    s = {k: str(fields.get(k) or "") for k in ("kind", "title", "text", "url", "link", "image_url", "via")}
    return await run_in_threadpool(_receive, db, t, owner, s, files)


def _receive(db: Session, t, owner: User, s: dict, files: list) -> dict:
    """الحفظ والفحص وجلب الصورة خارج حلقة الخادم، فلا يتجمد لغيره."""
    try:
        c, hits = share.receive(db, t, owner, kind=s["kind"], title=s["title"], text=s["text"], url=s["url"], link=s["link"],
                                image_url=s["image_url"], files=files, via=s["via"] if s["via"] in ("extension", "phone") else "extension")
    except share.ShareError as e:
        db.rollback()
        raise HTTPException(413 if "أكبر" in str(e) else 422, str(e)) from None
    db.commit()
    similar = (c.meta or {}).get("similar_on_receive") or []
    msg = "وصل إلى المرصد، وصار ادّعاءً جديدًا ينتظر التحقق."
    if hits:
        msg += " يشبه ادّعاءً حُكم عليه من قبل؛ افتحه لترى الحكم."
    elif similar:
        msg += " ادّعاء مشابه موجود في المرصد من قبل؛ افتحه قبل أن تبدأ."
    return {"id": c.id, "text": c.text, "link": f"/claims/{c.id}", "rumor_return": hits, "similar": similar, "message": msg}


def install(app) -> None:
    """CORS لأصل إضافة المتصفح فقط، وعلى مسارات الاستقبال وحدها، ودون ملفات تعريف الارتباط."""

    @app.middleware("http")
    async def extension_cors(request: Request, call_next):
        path = request.url.path
        origin = request.headers.get("origin")
        if path not in CORS_PATHS:
            return await call_next(request)
        ok = share.extension_origin(origin)
        if request.method == "OPTIONS":
            if not ok:
                return Response(status_code=403)
            return Response(status_code=204, headers={
                "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                "Access-Control-Allow-Headers": "Authorization, Content-Type", "Access-Control-Max-Age": "600", "Vary": "Origin"})
        resp = await call_next(request)
        if ok:
            resp.headers["Access-Control-Allow-Origin"] = origin
            resp.headers["Vary"] = "Origin"
        return resp
