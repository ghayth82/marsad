"""جلب الصفحات بأدب: هوية واضحة، احترام robots.txt، مهلة بين طلبات الموقع الواحد."""

from __future__ import annotations

import threading
import time
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

USER_AGENT = "MarsadBot/0.1 (+https://github.com/ghayth82/marsad; journalism monitoring)"
TIMEOUT = httpx.Timeout(25.0, connect=10.0)
HOST_DELAY = 1.5  # ثوانٍ بين طلبين لنفس الموقع
MAX_BYTES = 8 * 1024 * 1024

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
    return httpx.Client(headers={"User-Agent": USER_AGENT, "Accept-Language": "ar,en;q=0.8"},
                        timeout=TIMEOUT, follow_redirects=True)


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
                r = c.get(f"{key}/robots.txt")
            if r.status_code >= 400:
                rp = None
            else:
                rp.parse(r.text.splitlines())
        except httpx.HTTPError:
            rp = None
        _robots[key] = (now, rp)
        cached = _robots[key]
    rp = cached[1]
    return True if rp is None else rp.can_fetch(USER_AGENT, url)


def get(url: str, *, etag: str = "", last_modified: str = "", check_robots: bool = True) -> httpx.Response:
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
            r = c.get(url, headers=headers)
    except httpx.HTTPError as e:
        raise classify(e) from None
    if len(r.content) > MAX_BYTES:
        raise FetchError.of("too_large", f"{len(r.content)} بايت > {MAX_BYTES}")
    if r.status_code >= 400:
        raise FetchError.of(_code_for_status(r.status_code), f"HTTP {r.status_code} {r.reason_phrase}", r.status_code)
    return r


def require_html(r: httpx.Response) -> httpx.Response:
    """لمن يتوقع صفحة ويب: يرفض الملفات والصور برسالة مفهومة."""
    ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
    if ctype and not any(x in ctype for x in ("html", "xml", "text/plain")):
        raise FetchError.of("not_html", f"Content-Type: {ctype}")
    return r


def parse_html(r: httpx.Response):
    """يحلل الصفحة بترميزها الصحيح: من ترويسة HTTP إن وُجد، وإلا من داخل الصفحة."""
    from lxml import html as lxml_html

    ctype = r.headers.get("content-type", "").lower()
    if "charset=" in ctype:
        try:
            return lxml_html.fromstring(r.text)
        except ValueError:  # نص فيه إعلان ترميز XML
            pass
    return lxml_html.fromstring(r.content)
