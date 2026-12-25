"""جلب الصفحات بأدب: هوية واضحة، احترام robots.txt، مهلة بين طلبات الموقع الواحد."""

from __future__ import annotations

import ipaddress
import os
import re
import socket
import threading
import time
from urllib.parse import urlparse, urlsplit
from urllib.robotparser import RobotFileParser

import httpcore
import httpx

# الرصد الدوري يعرّف نفسه برنامجًا (أخلاقيات robots.txt)، دون رابط مستودع أو اسم مطوّر (r2 B10).
# فحص الروابط المشبوهة يستعمل ترويسة متصفح عادية (deskx/links.BROWSER_UA).
USER_AGENT = "MarsadBot/0.1 (journalism monitoring)"
TIMEOUT = httpx.Timeout(25.0, connect=10.0)
HOST_DELAY = 1.5  # ثوانٍ بين طلبين لنفس الموقع
MAX_BYTES = 8 * 1024 * 1024
MAX_REDIRECTS = 10
TRANSPORT: httpx.BaseTransport | None = None  # للاختبارات فقط

_last: dict[str, float] = {}
_robots: dict[str, tuple[float, RobotFileParser | None]] = {}
_lock = threading.Lock()


# رمز الخطأ ← رسالة بالعربية البسيطة تقول ما حدث والخطوة التالية. النص التقني في details (خلف «تفاصيل»).
# الرسائل تحتفظ بكلمات يتعرّف بها discover.explain_error («robots»، «proxy»، «مهلة»، «أكبر»، «اتصال»).
MESSAGES = {
    "proxy": "لم نستطع الخروج إلى الإنترنت من هذا الجهاز: إعدادات الشبكة أو الوكيل (proxy) تمنع الاتصال. "
             "تأكد من الإنترنت أو اطلب المساعدة من مسؤول الشبكة، ثم حاول ثانية.",
    "dns": "لم نجد هذا الموقع على الإنترنت. تأكد من كتابة الرابط ومن الاتصال بالإنترنت، ثم حاول ثانية.",
    "timeout": "الموقع لم يردّ في المهلة المعتادة؛ قد يكون بطيئًا أو متوقفًا الآن. حاول ثانية بعد قليل.",
    "refused": "الموقع لم يقبل الاتصال الآن؛ قد يكون متوقفًا. حاول ثانية بعد قليل، أو تأكد من الرابط.",
    "robots": "هذا الموقع يطلب من برامج الرصد ألّا تقرأ هذه الصفحة (robots.txt)، ونحن نحترم طلبه. "
              "جرّب صفحة أخرى من الموقع، أو تابعه يدويًا.",
    "http_403": "الموقع رفض طلبنا (بعض المواقع تحجب برامج الرصد). يمكنك إضافته رغم ذلك، وسيحاول الرصد ثانية بانتظام.",
    "http_404": "الموقع يقول إن هذه الصفحة غير موجودة. تأكد من الرابط، أو جرّب الصفحة الرئيسية للموقع.",
    "http_4xx": "الموقع لم يقبل الطلب. تأكد من الرابط ثم حاول ثانية.",
    "http_5xx": "الموقع نفسه فيه عطل الآن. حاول ثانية بعد قليل؛ الرصد سيعيد المحاولة وحده.",
    "too_large": "الصفحة أكبر من أن تُقرأ. جرّب الصفحة الرئيسية للموقع أو صفحة أخبار أصغر.",
    "not_html": "هذا الرابط ليس صفحة ويب (قد يكون ملفًا أو صورة). افتحه في المتصفح لتعرف ما هو، أو ارفعه ملفًا.",
    "blocked_address": "هذا الرابط يشير إلى عنوان داخلي (هذا الجهاز أو شبكة محلية)، والبرنامج لا يفتح هذه العناوين "
                       "حمايةً للشبكة. تأكد من الرابط، أو اكتب رابط الموقع على الإنترنت.",
    "error": "تعذّرت قراءة هذا الرابط. تأكد منه ثم حاول ثانية.",
}
# الأخطاء التي يُعرض معها «أضِفه رغم ذلك» (قد تزول وحدها فيعيد الرصد المحاولة)
FORCEABLE = {"timeout", "refused", "http_403", "http_5xx", "dns", "proxy", "error"}


class FetchError(Exception):
    """خطأ جلب مفهوم: str(e) ورسالة message بالعربية البسيطة مع الخطوة التالية؛ code للبرامج؛ details للنص التقني.

    للتوافق: FetchError("نص") ما زال يعمل (code="error" والرسالة هي النص نفسه)."""

    def __init__(self, message: str = "", status: int | None = None, *, code: str = "", details: str = ""):
        code = code or (_code_for_status(status) if status else "error")
        message = message or MESSAGES.get(code, MESSAGES["error"])
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or message

    @property
    def can_force(self) -> bool:
        return self.code in FORCEABLE

    @classmethod
    def of(cls, code: str, details: str = "", status: int | None = None) -> "FetchError":
        msg = MESSAGES[code]
        if status and code.startswith("http_"):  # رقم الخطأ يفيد من يساعدك تقنيًا، في آخر الرسالة
            msg = f"{msg} (رمز الخطأ {status})"
        return cls(msg, status, code=code, details=details)


def _code_for_status(status: int) -> str:
    if status == 403 or status == 401 or status == 429:
        return "http_403"
    if status == 404 or status == 410:
        return "http_404"
    if status >= 500:
        return "http_5xx"
    return "http_4xx"


def classify(err: Exception) -> FetchError:
    """خطأ httpx ← FetchError برمزه. نفحص الصنف ثم نص الخطأ الأصلي (رسائل نظام التشغيل تختلف بين ويندوز ولينكس)."""
    tech = f"{err.__class__.__name__}: {err}".strip()
    low = tech.lower()
    if isinstance(err, httpx.ProxyError) or "proxy" in low or "407" in low:
        return FetchError.of("proxy", tech)
    if isinstance(err, httpx.TimeoutException):
        return FetchError.of("timeout", tech)
    if any(x in low for x in ("name or service not known", "nodename nor servname", "getaddrinfo", "name resolution",
                              "no address associated", "11001", "11004", "dns")):
        return FetchError.of("dns", tech)
    if any(x in low for x in ("refused", "10061", "errno 111", "reset by peer", "10054", "unreachable")):
        return FetchError.of("refused", tech)
    if isinstance(err, httpx.TooManyRedirects):
        return FetchError("الموقع يعيد توجيهنا في حلقة لا تنتهي. افتح الرابط في المتصفح وانسخ العنوان النهائي.",
                          code="error", details=tech)
    if "certificate" in low or "ssl" in low:
        return FetchError("شهادة أمان الموقع غير صالحة، فلم نفتحه حمايةً لك. تأكد من الرابط (https) أو جرّب لاحقًا.",
                          code="refused", details=tech)
    return FetchError.of("refused" if isinstance(err, httpx.ConnectError) else "error", tech)


def _throttle(host: str) -> None:
    with _lock:
        wait = _last.get(host, 0) + HOST_DELAY - time.monotonic()
        _last[host] = max(time.monotonic(), _last.get(host, 0) + HOST_DELAY)
    if wait > 0:
        time.sleep(wait)


def _client() -> httpx.Client:
    # إعادة التوجيه تُتبع يدويًا (_open) ليُفحص كل عنوان قبل فتحه، والاتصال نفسه بعنوان مفحوص (_pinned_transport)
    return httpx.Client(headers={"User-Agent": USER_AGENT, "Accept-Language": "ar,en;q=0.8"},
                        timeout=TIMEOUT, follow_redirects=False, transport=TRANSPORT or _pinned_transport())


class _PinnedBackend(httpcore.SyncBackend):
    """الحماية من «إعادة ربط DNS»: الاسم يُحلّ هنا لحظة الاتصال، ويُرفض إن أشار إلى عنوان داخلي، ويُتصل بالعنوان
    المفحوص نفسه (لا حلّ ثانٍ قد يعطي عنوانًا آخر). شهادة الأمان (SNI) تبقى باسم الموقع لأن httpcore يأخذها من الرابط.
    عبر وكيل (proxy) لا يمر الاتصال من هنا: الوكيل يحلّ الأسماء بنفسه."""

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        if private_allowed():
            return super().connect_tcp(host, port, timeout, local_address, socket_options)
        addrs = _resolve_checked(host, port)
        last: Exception | None = None
        for ip in addrs:
            try:
                return super().connect_tcp(str(ip), port, timeout, local_address, socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as e:
                last = e
        raise last or httpcore.ConnectError(f"no address for {host}")


def _pinned_transport() -> httpx.BaseTransport:
    t = httpx.HTTPTransport()
    pool = getattr(t, "_pool", None)
    if pool is not None and hasattr(pool, "_network_backend"):
        pool._network_backend = _PinnedBackend()
    return t


# ---------- العناوين الداخلية (حماية من SSRF) ----------

def private_allowed() -> bool:
    """MARSAD_ALLOW_PRIVATE_FETCH=1 يسمح بالعناوين الداخلية (موقع على شبكة المؤسسة الداخلية، أو الاختبارات).
    الافتراضي المنع، على الجهاز وعلى الخادم."""
    return os.environ.get("MARSAD_ALLOW_PRIVATE_FETCH", "").strip().lower() in ("1", "true", "yes", "on")


def _blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip.sixtofour:
            ip = ip.sixtofour
        elif ip in ipaddress.ip_network("64:ff9b::/96"):  # NAT64: العنوان الرابع في آخره
            ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local
            or ip.is_private or ip.is_unspecified)


def _via_proxy(scheme: str, host: str) -> bool:
    from urllib.request import getproxies, proxy_bypass

    try:
        return bool(getproxies().get(scheme)) and not proxy_bypass(host)
    except Exception:  # noqa: BLE001
        return False


def check_address(url: str) -> None:
    """يرفض ما ليس http/https، وكل اسم يُحلّ إلى عنوان داخلي: هذا الجهاز، الشبكة المحلية، عنوان بيانات السحابة
    (169.254.169.254)، والعناوين المحجوزة. يُستدعى قبل كل طلب وقبل كل إعادة توجيه."""
    try:
        p = urlsplit(url)
        host, port = p.hostname, p.port
    except ValueError:
        raise FetchError("الرابط غير صحيح. انسخه كاملًا من المتصفح ثم حاول ثانية.", code="error", details=url) from None
    if p.scheme not in ("http", "https") or not host:
        raise FetchError("نقرأ روابط المواقع فقط (تبدأ بـ http أو https).", code="error", details=url)
    if private_allowed():
        return
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
        addrs = [ip]
    except ValueError:
        if host.rstrip(".").lower() in ("localhost", "localhost.localdomain") or host.rstrip(".").lower().endswith(".localhost"):
            raise FetchError.of("blocked_address", f"{host}") from None
        try:
            infos = socket.getaddrinfo(host, port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM)
        except (socket.gaierror, UnicodeError, OSError) as e:
            if _via_proxy(p.scheme, host):
                return  # الجهاز لا يحلّ الأسماء بنفسه بل الوكيل (شبكات مؤسسات): القرار للوكيل
            raise FetchError.of("dns", f"{e.__class__.__name__}: {e}") from None
        addrs = []
        for info in infos:
            try:
                addrs.append(ipaddress.ip_address(str(info[4][0]).split("%")[0]))
            except ValueError:
                continue
        if not addrs:
            raise FetchError.of("dns", host)
    bad = [str(a) for a in addrs if _blocked_ip(a)]
    if bad:
        raise FetchError.of("blocked_address", f"{host} → {', '.join(bad)}")


def _resolve_checked(host: str, port: int) -> list:
    """العناوين التي يُحلّ إليها الاسم، بعد التأكد أن أيًّا منها ليس داخليًا (وإلا FetchError)."""
    try:
        addrs = [ipaddress.ip_address(host.split("%")[0])]
    except ValueError:
        if host.rstrip(".").lower() in ("localhost", "localhost.localdomain") or host.rstrip(".").lower().endswith(".localhost"):
            raise FetchError.of("blocked_address", host) from None
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except (socket.gaierror, UnicodeError, OSError) as e:
            raise FetchError.of("dns", f"{e.__class__.__name__}: {e}") from None
        addrs = []
        for info in infos:
            try:
                ip = ipaddress.ip_address(str(info[4][0]).split("%")[0])
            except ValueError:
                continue
            if ip not in addrs:
                addrs.append(ip)
        if not addrs:
            raise FetchError.of("dns", host)
    bad = [str(a) for a in addrs if _blocked_ip(a)]
    if bad:
        raise FetchError.of("blocked_address", f"{host} → {', '.join(bad)}")
    return addrs


def _origin(url: str) -> tuple[str, str, int | None]:
    p = urlparse(url)
    return (p.scheme.lower(), (p.hostname or "").lower(), p.port or {"http": 80, "https": 443}.get(p.scheme.lower()))


def _open(c: httpx.Client, url: str, headers: dict | None = None, max_bytes: int = MAX_BYTES) -> httpx.Response:
    """GET يتبع إعادة التوجيه بنفسه (ويفحص كل عنوان)، ويتوقف إن تجاوز الحجم max_bytes دون أن يحمّل الباقي.
    حين ينتقل التوجيه إلى مصدر آخر (مخطط أو مضيف أو منفذ مختلف) لا تُرسل ترويسات الاعتماد (Authorization وCookie)،
    كما تفعل httpx وrequests: رمز الشريك لا يصل أبدًا إلى عنوان لم يُعطَ له."""
    origin = _origin(url)
    for _ in range(MAX_REDIRECTS + 1):
        check_address(url)
        with c.stream("GET", url, headers=headers) as r:
            if r.is_redirect and r.next_request is not None:
                url = str(r.next_request.url)
                if headers and _origin(url) != origin:
                    headers = {k: v for k, v in headers.items() if k.lower() not in ("authorization", "cookie", "proxy-authorization")}
                continue
            cl = r.headers.get("content-length", "")
            if cl.isdigit() and int(cl) > max_bytes:
                raise FetchError.of("too_large", f"Content-Length {cl} > {max_bytes}")
            buf = bytearray()
            for chunk in r.iter_bytes():
                buf += chunk
                if len(buf) > max_bytes:
                    raise FetchError.of("too_large", f"> {max_bytes} بايت")
            r._content = bytes(buf)  # كما يفعل r.read()، لكن بحد أعلى
            return r
    raise httpx.TooManyRedirects("Exceeded maximum allowed redirects.")


def allowed(url: str) -> bool:
    """robots.txt: نحترم منع الزواحف. إن تعذّرت قراءته نعتبره مسموحًا (السلوك المعتاد)."""
    p = urlparse(url)
    key = f"{p.scheme}://{p.netloc}"
    now = time.time()
    cached = _robots.get(key)
    if cached is None or now - cached[0] > 6 * 3600:
        rp: RobotFileParser | None = RobotFileParser()
        try:
            with _client() as c:
                r = _open(c, f"{key}/robots.txt", max_bytes=512 * 1024)
            if r.status_code >= 400:
                rp = None
            else:
                rp.parse(r.text.splitlines())
        except (httpx.HTTPError, FetchError):
            rp = None
        _robots[key] = (now, rp)
        cached = _robots[key]
    rp = cached[1]
    return True if rp is None else rp.can_fetch(USER_AGENT, url)


def get(url: str, *, etag: str = "", last_modified: str = "", check_robots: bool = True,
        max_bytes: int = MAX_BYTES) -> httpx.Response:
    check_address(url)
    if check_robots and not allowed(url):
        raise FetchError.of("robots", f"robots.txt يمنع {USER_AGENT.split(' ')[0]} من {url}", 403)
    _throttle(urlparse(url).netloc)
    headers = {}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified
    try:
        with _client() as c:
            r = _open(c, url, headers, max_bytes)
    except httpx.HTTPError as e:
        raise classify(e) from None
    _account(r)
    if r.status_code >= 400:
        raise FetchError.of(_code_for_status(r.status_code), f"HTTP {r.status_code} {r.reason_phrase}", r.status_code)
    return r


def _account(r: httpx.Response) -> None:
    """استهلاك البيانات (عدّاد «صحة النظام») وترويسة Date (هل ساعة الجهاز مضبوطة؟)."""
    try:
        from marsad.ops import netstate

        netstate.count_bytes(len(r.content or b"") + 400)  # 400 بايت تقريبًا للترويسات
        netstate.note_date_header(r.headers.get("date"))
    except Exception:  # noqa: BLE001 — العدّاد لا يوقف الجلب
        pass


def post(url: str, *, content: bytes | None = None, files: dict | None = None, data: dict | None = None,
         headers: dict | None = None, max_bytes: int = 2 * 1024 * 1024) -> httpx.Response:
    """POST بقواعد الحماية نفسها (لا عناوين داخلية، الاتصال بالعنوان المفحوص، دون تتبع إعادة التوجيه)، بحد لحجم الرد.
    لموصلات يضيفها المدير (ختم زمني RFC 3161، كاشف توليد الصور)."""
    check_address(url)
    try:
        with _client() as c:
            with c.stream("POST", url, content=content, files=files, data=data, headers=headers) as r:
                buf = bytearray()
                for chunk in r.iter_bytes():
                    buf += chunk
                    if len(buf) > max_bytes:
                        raise FetchError.of("too_large", f"> {max_bytes} بايت")
                r._content = bytes(buf)
    except httpx.HTTPError as e:
        raise classify(e) from None
    if r.status_code >= 400:
        raise FetchError.of(_code_for_status(r.status_code), f"HTTP {r.status_code} {r.reason_phrase}", r.status_code)
    return r


def require_html(r: httpx.Response) -> httpx.Response:
    """لمن يتوقع صفحة ويب: يرفض الملفات والصور برسالة مفهومة."""
    ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
    if ctype and not any(x in ctype for x in ("html", "xml", "text/plain")):
        raise FetchError.of("not_html", f"Content-Type: {ctype}")
    return r


_META_CHARSET = re.compile(rb"""<meta[^>]+charset\s*=\s*["']?\s*([A-Za-z0-9_\-:.]+)""", re.I)
_XML_DECL = re.compile(r"^\s*<\?xml[^>]*\?>", re.I)


def _codec(name: str) -> str | None:
    import codecs

    n = (name or "").strip().strip("\"'").lower()
    if not n:
        return None
    n = {"windows-1256": "cp1256", "x-user-defined": "cp1252", "iso-8859-6": "iso8859_6", "utf8": "utf-8"}.get(n, n)
    try:
        return codecs.lookup(n).name
    except LookupError:
        return None


def decode_bytes(raw: bytes, content_type: str = "") -> tuple[str, str]:
    """نص الصفحة بترميزها الصحيح: (النص، الترميز).

    الترتيب: ترويسة HTTP ← <meta charset> ← BOM ← UTF-8 صارم ← cp1256 (أكثر ترميز قديم شيوعًا في المواقع العربية)
    ← charset_normalizer. الموقع الذي لا يعلن ترميزه لا يُقرأ latin-1 فتظهر أسماؤه «ÙÙÙØ¹»."""
    raw = raw or b""
    cands: list[str] = []
    m = re.search(r"charset\s*=\s*([^\s;]+)", content_type or "", re.I)
    if m and _codec(m.group(1)):
        cands.append(_codec(m.group(1)))  # type: ignore[arg-type]
    mm = _META_CHARSET.search(raw[:4096])
    if mm and _codec(mm.group(1).decode("ascii", "ignore")):
        cands.append(_codec(mm.group(1).decode("ascii", "ignore")))  # type: ignore[arg-type]
    for bom, enc in ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16")):
        if raw.startswith(bom):
            return raw.decode(enc, errors="replace"), enc
    for enc in cands:
        # موقع يعلن latin-1 وهو في الحقيقة UTF-8 (خطأ شائع): الإعلان الغربي لا يُصدَّق إن كان النص UTF-8 سليمًا
        if enc in ("latin-1", "iso8859-1", "cp1252", "ascii"):
            try:
                return raw.decode("utf-8"), "utf-8"
            except UnicodeDecodeError:
                pass
        try:
            return raw.decode(enc), enc
        except (UnicodeDecodeError, LookupError):
            continue
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        t = raw.decode("cp1256")
        if sum(1 for ch in t if "\u0600" <= ch <= "\u06ff") >= max(3, len(t) // 200):
            return t, "cp1256"
    except UnicodeDecodeError:
        pass
    try:
        from charset_normalizer import from_bytes

        best = from_bytes(raw[:200_000]).best()
        if best is not None and best.encoding:
            return raw.decode(best.encoding, errors="replace"), best.encoding
    except Exception:  # noqa: BLE001
        pass
    return raw.decode("utf-8", errors="replace"), "utf-8"


def decode_html(r: httpx.Response) -> str:
    return decode_bytes(r.content, r.headers.get("content-type", ""))[0]


def parse_html(r: httpx.Response):
    """يحلل الصفحة بترميزها الصحيح (decode_bytes)، ثم يحلل النص نفسه لا البايتات."""
    from lxml import html as lxml_html

    text = _XML_DECL.sub("", decode_html(r), count=1)
    if not text.strip():
        return lxml_html.fromstring("<html></html>")
    return lxml_html.fromstring(text)
