"""ترويسات الأمان وقائمة أسماء المضيف المسموحة، من البرنامج نفسه (نسخة الجهاز ليس أمامها Caddy).

- HostAllowlist: يرفض طلبًا ترويسة Host فيه ليست من أسماء البرنامج (localhost و127.0.0.1، واسم نطاق الخادم)،
  فلا تستطيع صفحة من موقع آخر الوصول إلى الخادم المحلي بإعادة ربط اسمها بعنوان 127.0.0.1 (DNS rebinding).
- SecurityHeaders: CSP للواجهة، ومنع التضمين في إطار، وسياسة المُحيل والصلاحيات، وnosniff. الرد الذي يضع ترويسة
  بنفسه (ملفات المختبر والمرفقات) يبقى على ما وضعه.
"""

from __future__ import annotations

import os

from marsad.config import get_settings

LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]", "::1", "testserver", "ipc.localhost", "tauri.localhost"}

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https:; "
       "font-src 'self' data:; media-src 'self' blob: data:; connect-src 'self'{extra}; worker-src 'self'; manifest-src 'self'; "
       "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
# الملفات والمرفقات التي تُعرض كما هي (صفحة مؤرشفة، وثيقة): لا سكربت ولا اتصال
ATTACHMENT_CSP = "default-src 'none'; img-src 'self' data:; media-src 'self'; style-src 'unsafe-inline'; sandbox"

BASE = {
    b"x-content-type-options": b"nosniff",
    b"x-frame-options": b"DENY",
    b"referrer-policy": b"same-origin",
    b"permissions-policy": b"camera=(), microphone=(self), geolocation=(), payment=(), usb=(), interest-cohort=()",
    b"cross-origin-opener-policy": b"same-origin",
}
# صفحة «التقط من الميدان» وحدها تطلب الموقع (بإذن الصحفي لكل لقطة)؛ بقية الصفحات يبقى الموقع فيها مغلقًا.
# سياسة الصلاحيات تتبع الصفحة التي فُتحت أولًا، فالواجهة تفتح /field فتحًا كاملًا حين لا يسمح المستند الحالي بالموقع.
FIELD_PATHS = ("/field",)
FIELD_POLICY = b"camera=(), microphone=(self), geolocation=(self), payment=(), usb=(), interest-cohort=()"


def permissions_policy(path: str) -> bytes:
    return FIELD_POLICY if any(path == p or path.startswith(p + "/") or path.startswith(p + "?") for p in FIELD_PATHS) \
        else BASE[b"permissions-policy"]


def allowed_hosts() -> set[str] | None:
    """None = كل الأسماء (خادم لم يُضبط له نطاق). الجهاز والنسخة المحمولة: الأسماء المحلية فقط."""
    extra = {h.strip().lower() for h in (os.environ.get("MARSAD_ALLOWED_HOSTS", "") + "," + os.environ.get("MARSAD_DOMAIN", "")).split(",")
             if h.strip()}
    mode = get_settings().mode
    if mode == "server":
        return (LOCAL_HOSTS | extra) if extra else None
    return LOCAL_HOSTS | extra


def _host_name(raw: bytes) -> str:
    h = raw.decode("latin-1").strip().lower()
    if h.startswith("["):  # [::1]:8080
        return h.split("]")[0] + "]"
    return h.rsplit(":", 1)[0] if h.count(":") == 1 else h


class HostAllowlist:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        allow = allowed_hosts()
        if allow is not None:
            host = next((v for k, v in scope.get("headers") or [] if k == b"host"), b"")
            if _host_name(host) not in allow:
                from fastapi.responses import PlainTextResponse

                return await PlainTextResponse("اسم المضيف غير مسموح", status_code=421)(scope, receive, send)
        return await self.app(scope, receive, send)


class SecurityHeaders:
    def __init__(self, app):
        self.app = app
        extra = " ipc: http://ipc.localhost" if get_settings().mode != "server" else ""
        self.csp = CSP.format(extra=extra).encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def wrapped(msg):
            if msg["type"] == "http.response.start":
                headers = list(msg.get("headers") or [])
                have = {k.lower() for k, _ in headers}
                for k, v in BASE.items():
                    if k not in have:
                        headers.append((k, permissions_policy(scope.get("path", "")) if k == b"permissions-policy" else v))
                if scope.get("path", "").startswith("/api/") and b"x-marsad-version" not in have:
                    from marsad.version import version

                    headers.append((b"x-marsad-version", version().encode()))  # الشركاء والدعم يعرفون الإصدار
                if b"content-security-policy" not in have:
                    ctype = next((v for k, v in headers if k.lower() == b"content-type"), b"")
                    if ctype.startswith(b"text/html") or not scope.get("path", "").startswith("/api/"):
                        headers.append((b"content-security-policy", self.csp))
                msg = {**msg, "headers": headers}
            await send(msg)

        return await self.app(scope, receive, wrapped)


def attachment_headers(extra: dict | None = None) -> dict:
    """ترويسات ملف يُنزَّل أو يُعرض كما هو (مرفق طلب معلومات، وثيقة تحقيق، دليل)."""
    return {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": ATTACHMENT_CSP, **(extra or {})}


SAFE_INLINE = {"image/png", "image/jpeg", "image/gif", "image/webp", "application/pdf", "text/plain", "audio/mpeg", "audio/ogg",
               "audio/wav", "video/mp4", "video/webm"}


def safe_media_type(guess: str | None) -> str:
    """النوع المعروف كما هو؛ وما عداه (HTML وSVG وغير المعروف) application/octet-stream فلا يُفتح صفحةً في المتصفح."""
    g = (guess or "").split(";")[0].strip().lower()
    return g if g in SAFE_INLINE else "application/octet-stream"


# ---------- أبطأ الطلبات (لصفحة «صحة النظام») ----------

import threading  # noqa: E402
import time  # noqa: E402

_TIMES_LOCK = threading.Lock()
_TIMES: dict[str, list[tuple[float, float]]] = {}  # «GET /api/claims/{cid}» → [(وقت، مدة بالثواني)]
_MAX_PER_ROUTE = 500
_MAX_ROUTES = 400


class Timing:
    """يقيس مدة كل طلب إلى /api/ باسم مساره العام (لا بالأرقام ولا بالنصوص)، في الذاكرة فقط، آخر 24 ساعة."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope.get("path", "").startswith("/api/"):
            return await self.app(scope, receive, send)
        from marsad.ops import activity

        activity.touch(scope.get("path", ""))  # النسخ المجدولة تنتظر هدوء الواجهة (Q5)
        t0 = time.perf_counter()
        try:
            return await self.app(scope, receive, send)
        finally:
            route = scope.get("route")
            name = f"{scope.get('method', '')} {getattr(route, 'path', None) or '(غير معروف)'}"
            dt = time.perf_counter() - t0
            now = time.time()
            with _TIMES_LOCK:
                lst = _TIMES.get(name)
                if lst is None:
                    if len(_TIMES) >= _MAX_ROUTES:
                        return
                    lst = _TIMES[name] = []
                lst.append((now, dt))
                if len(lst) > _MAX_PER_ROUTE:
                    del lst[: len(lst) - _MAX_PER_ROUTE]


def slowest(n: int = 10, hours: int = 24) -> list[dict]:
    cut = time.time() - hours * 3600
    out = []
    with _TIMES_LOCK:
        for name, lst in _TIMES.items():
            d = sorted(x for t, x in lst if t >= cut)
            if not d:
                continue
            out.append({"route": name, "count": len(d), "p95_ms": round(d[min(len(d) - 1, int(len(d) * 0.95))] * 1000),
                        "max_ms": round(d[-1] * 1000)})
    return sorted(out, key=lambda r: -r["p95_ms"])[:n]


class ApiGZip:
    """ضغط ردود /api/ (JSON) على الجهاز والشبكة المحلية، حيث لا Caddy يضغطها كما على الخادم: قائمة 5000 جهة كانت
    3.6 ميغابايت تمر على شبكة المكتب كما هي. الملفات المنزَّلة لا تُضغط (أغلبها مضغوط أصلًا، وبعضها كبير)."""

    SKIP = ("/file", "/download", "/export", "/archive", "/media", "/backup", "/offsite", "/diagnostics", "/attachment",
            "/stream", "/events")

    def __init__(self, app, minimum_size: int = 2048):
        from starlette.middleware.gzip import GZipMiddleware

        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=minimum_size)

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "") if scope["type"] == "http" else ""
        if path.startswith("/api/") and not any(s in path for s in self.SKIP):
            return await self.gzip(scope, receive, send)
        return await self.app(scope, receive, send)
