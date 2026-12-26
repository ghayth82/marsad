"""خادم MCP للقراءة فقط (‎/api/mcp) وإعداده في «الإدارة ← الوصول البرمجي». المنطق في marsad.org.mcp_server."""

from __future__ import annotations

import json
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from marsad.api.deps import require
from marsad.db import get_db
from marsad.models import User
from marsad.models.org import ApiToken
from marsad.org import mcp_server as mcp

router = APIRouter(tags=["mcp"])
manage = require("api.manage")
MAX_BODY = 256 * 1024


def _rpc_error(status: int, message: str, headers: dict | None = None, code: int = -32001) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": code, "message": message}}, status_code=status,
                        headers=headers)


def _origin_ok(request: Request) -> bool:
    """المواصفة توجب فحص Origin (هجوم إعادة ربط DNS): طلب من صفحة متصفح على موقع آخر يُرفض. الأدوات لا ترسل Origin."""
    o = request.headers.get("origin")
    if not o:
        return True
    return (urlparse(o).netloc or "").lower() == (request.headers.get("host") or "").lower()


@router.post(mcp.PATH, include_in_schema=False)
async def mcp_post(request: Request, db: Session = Depends(get_db)):
    if not _origin_ok(request):
        return _rpc_error(403, "طلب من موقع آخر مرفوض")
    pv = request.headers.get("mcp-protocol-version")
    if pv and pv not in mcp.PROTOCOLS:
        return _rpc_error(400, f"نسخة بروتوكول غير مدعومة: {pv[:20]}", code=-32600)
    raw = await request.body()
    if len(raw) > MAX_BODY:
        return _rpc_error(413, "الطلب كبير جدًا", code=-32600)
    try:
        t = mcp.guard(db, request.headers.get("authorization"), request.client.host if request.client else "")
    except mcp.Refused as e:
        return _rpc_error(e.status, e.message, e.headers)
    try:
        body = json.loads(raw or b"null")
    except ValueError:
        return _rpc_error(400, "JSON غير صالح", code=-32700)
    if isinstance(body, list):  # دفعة رسائل (نسخة 2025-03-26 من البروتوكول؛ حُذفت من المواصفة في 2025-06-18)
        if not body:
            return _rpc_error(400, "دفعة فارغة", code=-32600)
        if pv in BATCHLESS:
            return _rpc_error(400, f"الدفعات غير مدعومة في نسخة البروتوكول {pv}: أرسل كل رسالة وحدها.", code=-32600)
        if len(body) > MAX_BATCH:
            return _rpc_error(400, f"الدفعة أكبر من {MAX_BATCH} رسائل.", code=-32600)
        out = [r for r in (_counted(db, t, m, i) for i, m in enumerate(body)) if r is not None]
    else:
        out = mcp.handle(db, t, body)
    db.commit()
    if out is None or out == []:
        return Response(status_code=202)  # إشعارات فقط
    return JSONResponse(out, headers={"Cache-Control": "no-store"})


MAX_BATCH = 5
BATCHLESS = ("2025-06-18", "2025-11-25")  # نسخ البروتوكول التي لا دفعات فيها


def _counted(db: Session, t, m, i: int):
    """كل «tools/call» في الدفعة يُعدّ على حد القراءة كطلب مستقل (r3 #6)؛ الأول عُدّ في guard."""
    from marsad.org import public_api

    if i > 0 and isinstance(m, dict) and m.get("method") == "tools/call" and not public_api.read_rate_ok(t):
        return {"jsonrpc": "2.0", "id": m.get("id"),
                "error": {"code": -32001, "message": f"تجاوز الرمز حد القراءة ({public_api.READS_PER_MINUTE} طلبًا في الدقيقة). انتظر دقيقة."}}
    return mcp.handle(db, t, m)


@router.api_route(mcp.PATH, methods=["GET", "DELETE"], include_in_schema=False)
def mcp_other():
    """لا بث SSE ولا جلسات: كل شيء بطلبات POST (تسمح المواصفة بذلك)."""
    return Response(status_code=405, headers={"Allow": "POST"})


# ---------- الإدارة ----------

def _base(request: Request) -> str:
    return str(request.base_url).rstrip("/")


@router.get("/api/admin/mcp")
def admin_view(request: Request, _: User = Depends(manage), db: Session = Depends(get_db)):
    return mcp.overview(db, _base(request))


class EnabledIn(BaseModel):
    enabled: bool


@router.put("/api/admin/mcp")
def admin_set(body: EnabledIn, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    mcp.set_enabled(db, user, body.enabled)
    db.commit()
    return mcp.overview(db, _base(request))


class McpTokenIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    owner_id: int | None = None  # الصحفي الذي يستعمل الرمز: قفله السريع أو إيقاف حسابه يوقف الرمز
    expires_days: int | None = Field(180, ge=1, le=3650)
    allow_ips: str = Field("", max_length=2000)


@router.post("/api/admin/mcp/tokens")
def admin_token(body: McpTokenIn, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    from marsad.org import public_api, sensitive

    owner = db.get(User, body.owner_id) if body.owner_id else None
    if body.owner_id and owner is None:
        raise HTTPException(422, "المستخدم غير موجود")
    try:
        sensitive.gate(db, user, "api.token.create", f"إنشاء رمز وصول «{body.name.strip()[:80]}» ({mcp.SCOPE})",
                       {"name": body.name.strip(), "scopes": [mcp.SCOPE]})
    except sensitive.NeedsApproval as e:
        db.commit()
        return sensitive.accepted(e)
    try:
        t, raw = public_api.create_token(db, user, body.name, [mcp.SCOPE], body.expires_days, 200, body.allow_ips)
    except public_api.ApiError_ as e:
        raise HTTPException(422, str(e)) from None
    if owner is not None:
        mcp.set_owner(db, user, t.id, owner.id)
    db.commit()
    url = _base(request) + mcp.PATH
    return {**public_api.token_view(t), "token": raw, "configs": mcp.client_configs(url, raw),
            "note": "انسخ الرمز والإعداد الآن؛ لن يظهر الرمز مرة أخرى."}


class OwnerIn(BaseModel):
    owner_id: int | None = None


@router.put("/api/admin/mcp/tokens/{tid}/owner")
def admin_owner(tid: int, body: OwnerIn, request: Request, user: User = Depends(manage), db: Session = Depends(get_db)):
    t = db.get(ApiToken, tid)
    if t is None or mcp.SCOPE not in (t.scopes or []):
        raise HTTPException(404, "غير موجود")
    if body.owner_id and db.get(User, body.owner_id) is None:
        raise HTTPException(422, "المستخدم غير موجود")
    mcp.set_owner(db, user, t.id, body.owner_id)
    db.commit()
    return mcp.overview(db, _base(request))


@router.post("/api/admin/mcp/try")
def admin_try(request: Request, _: User = Depends(manage), db: Session = Depends(get_db)):
    """«جرّب الآن»: المصافحة نفسها التي تجريها أداة الذكاء الاصطناعي (initialize ثم tools/list)، دون رمز ودون أثر."""
    init = mcp.handle(db, None, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                 "params": {"protocolVersion": mcp.PROTOCOLS[0], "capabilities": {},
                                            "clientInfo": {"name": "marsad-admin", "version": "1"}}})
    tools = mcp.handle(db, None, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    sample = mcp.call_tool(db, None, "recent_verdicts", {"days": 30, "limit": 3}, audit=False)
    s = mcp.settings(db)
    warn = [] if s["enabled"] else ["القراءة مطفأة الآن: الأدوات تُرفض حتى تفعّل المفتاح."]
    if not [t for t in mcp.tokens(db) if t.revoked_at is None]:
        warn.append("لا رمز MCP فعّال بعد: أنشئ رمزًا من هذا القسم.")
    return {"ok": True, "server": init["result"]["serverInfo"], "protocol": init["result"]["protocolVersion"],
            "tools": tools["result"]["tools"], "sample": sample["content"][0]["text"], "warnings": warn}
