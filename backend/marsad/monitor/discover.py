"""لصق رابط ← معرفة نوعه وطريقة قراءته واسم الجهة وشعارها وصفحاتها على المنصات."""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

from lxml import html as lxml_html

from marsad.monitor import fetch, readers


# ---------- قراءة الروابط كما يكتبها الناس ----------
# الرابط يُقبل بأشكاله الشائعة: «alghad.com»، «www.x.com/name»، «@channel»، «تيليغرام @name»، نطاق عربي،
# رابط فيه مسافات، رابط بين أقواس أو علامات تنصيص. ويُحفظ كما كُتب للجلب، وله «صيغة موحّدة» لكشف التكرار فقط.

HANDLE_HOSTS = {"telegram": "t.me", "x": "x.com", "youtube": "www.youtube.com", "instagram": "www.instagram.com",
                "tiktok": "www.tiktok.com", "facebook": "www.facebook.com"}
_PLATFORM_WORDS = [
    (re.compile(r"(تيليغرام|تيلغرام|تلغرام|تليجرام|تلجرام|telegram|tg)\b", re.I), "telegram"),
    (re.compile(r"(تويتر|إكس|اكس|twitter|\bx\b)", re.I), "x"),
    (re.compile(r"(يوتيوب|يوتوب|youtube|yt)\b", re.I), "youtube"),
    (re.compile(r"(انستغرام|إنستغرام|انستجرام|instagram|insta)\b", re.I), "instagram"),
    (re.compile(r"(تيك ?توك|tiktok)\b", re.I), "tiktok"),
    (re.compile(r"(فيسبوك|فيس بوك|facebook|fb)\b", re.I), "facebook"),
]
_HANDLE = re.compile(r"^@([A-Za-z0-9_.\-]{2,64})$")
_TRIM = " \t\r\n\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff\"'«»“”‘’<>()[]{}،,;؛"
_TRACKING = re.compile(r"^(utm_[a-z]+|fbclid|gclid|igshid|mc_cid|mc_eid|ref_src|si|feature)$", re.I)
_DOMAIN = re.compile(r"^[^\s/@:]+\.[^\s/@:.]{2,}(:\d+)?(/.*)?$")


def handle_url(text: str) -> str | None:
    """«@name» أو «تيليغرام @name» أو «x: @name» ← رابط الحساب. «@name» وحده يُقرأ قناة تيليغرام (الأكثر رصدًا)."""
    t = text.strip(_TRIM.replace("@", ""))
    platform = "telegram"
    for rx, k in _PLATFORM_WORDS:
        if rx.search(t):
            platform = k
            t = rx.sub(" ", t)
            break
    t = t.strip(" :：-–—\t" + _TRIM.replace("@", ""))
    m = _HANDLE.match(t)
    if not m:
        return None
    name = m.group(1)
    host = HANDLE_HOSTS[platform]
    if platform in ("youtube", "tiktok"):
        return f"https://{host}/@{name}"
    return f"https://{host}/{name}"


_HOST_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def clean_url(raw: str) -> str:
    """يُصلح الرابط كما كُتب: يُزيل الزوائد، يضيف https، يحوّل النطاق العربي (IDN)، ويرمّز المسافات."""
    from urllib.parse import quote, urlsplit, urlunsplit

    url = (raw or "").strip(_TRIM)
    if url.startswith("gdelt:"):
        return url
    if "@" in url and "://" not in url and "/" not in url:
        h = handle_url(raw)
        if h:
            return h
    url = re.sub(r"^(https?):/+", lambda m: m.group(1).lower() + "://", url, flags=re.I)
    url = url.rstrip(".،")
    explicit = bool(re.match(r"^https?://", url, re.I))  # «http://localhost:8000»: اسم دون نقطة مقبول مع البروتوكول فقط
    if not explicit:
        url = "https://" + url.lstrip("/")
    p = urlsplit(url)
    host = p.hostname or ""
    # الأرقام العربية والفارسية في اسم موقع لاتيني (news٩٩٩.com) ورقم المنفذ ← أرقام لاتينية.
    # اسم عربي بأرقامه (موقع۱۲.jo) نطاق IDN صحيح كما هو، فيبقى إن قبله التحويل.
    latin = host.translate(_HOST_DIGITS)
    if latin != host:
        keep = False
        if not latin.isascii():
            try:
                host.encode("idna")
                keep = True
            except UnicodeError:
                pass
        if not keep:
            host = latin
    netloc_port = p.netloc.rsplit(":", 1)
    if len(netloc_port) == 2 and "]" not in netloc_port[1]:
        p = p._replace(netloc=netloc_port[0] + ":" + netloc_port[1].translate(_HOST_DIGITS))
    bare_ok = explicit and re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,62})", host.lower() or "-") is not None
    if not host or ("." not in host.strip(".") and not bare_ok) or " " in host:
        raise ValueError("الرابط غير صحيح")
    try:
        port = p.port
    except ValueError:
        raise ValueError("رقم المنفذ في الرابط غير صحيح") from None
    try:
        ascii_host = host.encode("idna").decode("ascii") if not host.isascii() else host.lower()
    except UnicodeError:
        raise ValueError("اسم الموقع في الرابط غير صحيح") from None
    netloc = ascii_host + (f":{port}" if port else "")
    path = quote(p.path, safe="/%:@!$&'()*+,;=-._~")
    query = quote(p.query, safe="=&%:@!$'()*+,;/?-._~")
    return urlunsplit((p.scheme.lower(), netloc, path, query, p.fragment))


def normalize_url(url: str) -> str:
    return clean_url(url)


def canonical_url(url: str) -> str:
    """الصيغة الموحّدة لكشف التكرار: نطاق بحروف صغيرة دون www. وm.، دون / الأخيرة ولا متغيرات التتبع ولا #."""
    from urllib.parse import parse_qsl, urlencode, urlsplit

    try:
        u = clean_url(url)
    except ValueError:
        return (url or "").strip().lower()
    if u.startswith("gdelt:"):
        return "gdelt:" + " ".join(u[6:].split()).lower()
    p = urlsplit(u)
    host = (p.hostname or "").lower()
    for pre in ("www.", "m.", "mobile."):
        host = host.removeprefix(pre)
    if host in ("telegram.me", "telegram.dog"):
        host = "t.me"
    if host == "twitter.com":
        host = "x.com"
    path = re.sub(r"/+$", "", p.path)
    if host == "t.me" and path.startswith("/s/"):
        path = path[2:]
    if host in ("t.me", "x.com", "instagram.com", "tiktok.com", "facebook.com", "youtube.com"):
        path = path.lower()  # أسماء الحسابات لا تفرّق بين الحروف
    q = urlencode([(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not _TRACKING.match(k)])
    # منفذ غير المعتاد يعني موقعًا آخر (خادمان على جهاز واحد): لا يُعدّ تكرارًا
    try:
        port = p.port
    except ValueError:
        port = None
    if port and port not in (80, 443):
        host = f"{host}:{port}"
    return f"{host}{path}" + (f"?{q}" if q else "")


def host_of(url: str) -> str:
    c = canonical_url(url)
    return c.split("/", 1)[0].split("?", 1)[0]


def looks_like_url(token: str) -> bool:
    t = (token or "").strip(_TRIM)
    if not t:
        return False
    if re.match(r"^https?://", t, re.I) or t.startswith("gdelt:"):
        return True
    if _HANDLE.match(t):
        return True
    return bool(_DOMAIN.match(t)) and not re.match(r"^[\d.]+$", t.split("/")[0]) and not t.split("/")[0].endswith(".")


_FEED_PATH = re.compile(r"(/feed/?$|/feeds?/|/rss|\.rss$|\.xml$|/atom|format=rss|/sitemap)", re.I)
_MEDIA_EXT = {"jpg": "image", "jpeg": "image", "png": "image", "webp": "image", "gif": "image", "heic": "image",
              "mp4": "video", "mov": "video", "webm": "video", "mkv": "video",
              "mp3": "audio", "m4a": "audio", "ogg": "audio", "opus": "audio", "wav": "audio", "aac": "audio",
              "pdf": "document", "doc": "document", "docx": "document", "xls": "document", "xlsx": "document"}


def guess_kind(url: str) -> dict:
    """تخمين نوع الرابط دون اتصال: {kind (للمصدر)، what (للعرض)، label بالعربية، platform}."""
    try:
        u = clean_url(url)
    except ValueError:
        return {"kind": "", "what": "invalid", "label": "نص لا يبدو رابطًا", "platform": ""}
    if u.startswith("gdelt:"):
        return {"kind": "gdelt", "what": "gdelt", "label": "أخبار العالم (GDELT)", "platform": ""}
    p = urlparse(u)
    path = p.path or "/"
    ext = path.rsplit(".", 1)[-1].lower() if "." in path.rsplit("/", 1)[-1] else ""
    sk = readers.social_kind(u)
    names = {"telegram": "تيليغرام", "youtube": "يوتيوب", "x": "X (تويتر)", "facebook": "فيسبوك",
             "instagram": "إنستغرام", "tiktok": "تيك توك"}
    if sk:
        prof = profile_url(u)
        if sk == "telegram":
            post = re.match(r"^/(?:s/)?[^/]+/\d+", path)
            return {"kind": "telegram", "what": "post" if post else "channel", "platform": sk,
                    "label": "منشور في قناة تيليغرام" if post else "قناة تيليغرام"}
        if sk == "youtube":
            if prof:
                return {"kind": "youtube", "what": "channel", "platform": sk, "label": "قناة يوتيوب"}
            return {"kind": "youtube", "what": "post", "platform": sk, "label": "فيديو على يوتيوب"}
        if prof:
            return {"kind": "social", "what": "channel", "platform": sk, "label": f"صفحة على {names[sk]}"}
        return {"kind": "social", "what": "post", "platform": sk, "label": f"منشور على {names[sk]}"}
    if ext in _MEDIA_EXT:
        lbl = {"image": "رابط صورة", "video": "رابط فيديو", "audio": "رابط تسجيل صوتي", "document": "رابط ملف"}[_MEDIA_EXT[ext]]
        return {"kind": "page", "what": _MEDIA_EXT[ext], "platform": "", "label": lbl}
    if _FEED_PATH.search(path + ("?" + p.query if p.query else "")):
        return {"kind": "sitemap" if "sitemap" in path.lower() else "rss", "what": "feed", "platform": "",
                "label": "خريطة موقع" if "sitemap" in path.lower() else "خلاصة أخبار (RSS)"}
    article = bool(re.search(r"/\d{3,}|/20\d\d/|\.html?$|/article|/news/.+|/story/|-\d+$", path)) and len(path) > 12
    if article:
        return {"kind": "page", "what": "article", "platform": "", "label": "رابط خبر في موقع إخباري"}
    return {"kind": "page", "what": "site", "platform": "", "label": "رابط موقع إخباري"}


PLATFORM_AR = {"telegram": "تيليغرام", "youtube": "يوتيوب", "x": "إكس", "facebook": "فيسبوك", "instagram": "إنستغرام",
               "tiktok": "تيك توك"}


def platform_account(url: str) -> tuple[str, str] | None:
    """(المنصة، اسم القناة أو الحساب) إن كان الرابط قناة أو حسابًا على منصة مشتركة، وإلا None."""
    try:
        p = profile_url(url)
    except Exception:  # noqa: BLE001
        p = None
    if not p:
        return None
    k, link = p
    path = urlparse(link).path.strip("/")
    for pre in ("channel/", "c/", "user/"):
        if path.startswith(pre):
            path = path[len(pre):]
    handle = path.lstrip("@")
    return (k, handle) if handle else None


def outlet_name_from_host(url: str) -> str:
    """اسم الجهة المقترح: اسم الموقع، أو اسم القناة/الحساب على المنصات (لا «t.me» لكل القنوات)."""
    acc = platform_account(url)
    if acc:
        return f"{acc[1]} على {PLATFORM_AR.get(acc[0], acc[0])}"
    h = host_of(url)
    return h or url


def outlet_kind_for(url: str, given: str = "news") -> str:
    """نوع الجهة: القنوات والحسابات على المنصات «channel» ما لم يحدده المستخدم بغير الافتراضي."""
    if (given or "news") == "news" and (platform_account(url) or readers.social_kind(url)):
        return "channel"
    return given or "news"


# روابط ليست صفحة جهة: فيديو منفرد، مشاركة، تضمين، منشور واحد
_NOT_PROFILE = {
    "youtube": re.compile(r"^/(watch|embed|shorts|live|playlist|results|redirect|share|v/)", re.I),
    "x": re.compile(r"^/(intent|share|home|hashtag|search|i/)|/status/", re.I),
    "facebook": re.compile(r"^/(sharer|share|dialog|plugins|tr|photo|watch|groups/[^/]+/posts)|/posts/|/videos/", re.I),
    "instagram": re.compile(r"^/(p|reel|reels|stories|explore)/", re.I),
    "tiktok": re.compile(r"/video/|^/(share|embed)", re.I),
    "telegram": re.compile(r"^/(share|joinchat|addstickers|\+)", re.I),
}


def profile_url(href: str) -> tuple[str, str] | None:
    """يُرجع (المنصة، رابط الصفحة الموحّد) إن كان الرابط صفحة جهة على منصة، وإلا None."""
    k = readers.social_kind(href)
    if not k:
        return None
    p = urlparse(href if "://" in href else "https://" + href.lstrip("/"))
    path = re.sub(r"/+$", "", p.path)
    if not path or (k == "youtube" and p.netloc.lower().endswith("youtu.be")):
        return None
    if _NOT_PROFILE.get(k) and _NOT_PROFILE[k].search(path):
        return None
    if k == "youtube":  # الصفحة نفسها: /@اسم أو /channel/… أو /c/… أو /user/…
        m = re.match(r"^/(@[^/]+|channel/[^/]+|c/[^/]+|user/[^/]+)", path)
        if not m:
            return None
        path = m.group(1) if m.group(1).startswith("@") else m.group(0)
        path = path if path.startswith("/") else "/" + path
    else:
        parts = path.strip("/").split("/")
        if k == "telegram" and parts[0] == "s" and len(parts) > 1:
            parts = parts[1:]
        path = "/" + parts[0]
    host = p.netloc.lower().removeprefix("www.").removeprefix("m.")
    return k, f"https://{host}{path}"


def discover(url: str) -> dict:
    """يُرجع: kind، read_url، title، outlet_name، logo_url، feeds، social (روابط المنصات المكتشفة)، meta."""
    url = normalize_url(url)
    if url.startswith("gdelt:"):
        q = url[6:].strip()
        if not q:
            raise ValueError("اكتب استعلام GDELT بعد gdelt:")
        return {"url": url, "kind": "gdelt", "read_url": readers.gdelt_url(q), "title": f"تغطية عالمية: {q}",
                "outlet_name": f"تغطية عالمية: {q}", "logo_url": "", "feeds": [], "social": [], "meta": {"query": q}}

    sk = readers.social_kind(url)
    if sk == "telegram":
        ch = readers.telegram_channel(url)
        if not ch:
            raise ValueError("لم أتعرف على اسم قناة تيليغرام في الرابط")
        title, logo = ch, ""
        try:
            doc = fetch.parse_html(fetch.get(f"{readers.TELEGRAM_BASE}/s/{ch}", check_robots=False))
            t = doc.xpath("//meta[@property='og:title']/@content")
            i = doc.xpath("//meta[@property='og:image']/@content")
            title, logo = (t[0] if t else ch), (i[0] if i else "")
        except fetch.FetchError:
            pass
        return {"url": f"https://t.me/{ch}", "kind": "telegram", "read_url": f"{readers.TELEGRAM_BASE}/s/{ch}", "title": title,
                "outlet_name": title, "logo_url": logo, "feeds": [], "social": [], "meta": {"channel": ch}}
    if sk == "youtube":
        cid = readers.youtube_channel_id(url)
        if not cid:
            raise ValueError("تعذّر تحديد قناة يوتيوب من الرابط")
        feed = f"{readers.YOUTUBE_BASE}/feeds/videos.xml?channel_id={cid}"
        title = cid
        try:
            import feedparser

            f = feedparser.parse(fetch.get(feed, check_robots=False).content)
            title = f.feed.get("title") or cid
        except fetch.FetchError:
            pass
        return {"url": f"https://www.youtube.com/channel/{cid}", "kind": "youtube", "read_url": feed, "title": title,
                "outlet_name": title, "logo_url": "", "feeds": [feed], "social": [], "meta": {"channel_id": cid}}
    if sk in ("facebook", "instagram", "x", "tiktok"):
        name = urlparse(url).path.strip("/").split("/")[0] or url
        return {"url": url, "kind": "social", "read_url": "", "title": name, "outlet_name": name, "logo_url": "",
                "feeds": [], "social": [], "meta": {"platform": sk, "handle": name},
                "note": "تُرصد عبر موصل المنصة حين يُضاف مزوّد البيانات أو الوصول البحثي (البند 9)."}

    r = fetch.get(url)
    ctype = r.headers.get("content-type", "")
    body = r.content
    if "xml" in ctype or body.lstrip()[:5] in (b"<?xml", b"<rss ", b"<feed"):
        import feedparser

        f = feedparser.parse(body)
        if f.entries or f.feed.get("title"):
            return {"url": url, "kind": "rss", "read_url": str(r.url), "title": f.feed.get("title", url),
                    "outlet_name": f.feed.get("title", urlparse(url).netloc), "logo_url": (f.feed.get("image") or {}).get("href", ""),
                    "feeds": [str(r.url)], "social": [], "meta": {}}
        return {"url": url, "kind": "sitemap", "read_url": str(r.url), "title": urlparse(url).netloc,
                "outlet_name": urlparse(url).netloc, "logo_url": "", "feeds": [], "social": [], "meta": {}}

    doc = fetch.parse_html(r)
    base = str(r.url)
    feeds = [urljoin(base, h) for h in doc.xpath(
        "//link[@rel='alternate' and (contains(@type,'rss') or contains(@type,'atom'))]/@href")]
    name = (doc.xpath("//meta[@property='og:site_name']/@content") or doc.xpath("//title/text()") or [urlparse(base).netloc])[0]
    name = re.split(r"\s[|\-–—]\s", name.strip())[0][:200]
    icons = doc.xpath("//meta[@property='og:image']/@content") or doc.xpath(
        "//link[contains(@rel,'apple-touch-icon')]/@href") or doc.xpath("//link[contains(@rel,'icon')]/@href")
    logo = urljoin(base, icons[0]) if icons else ""
    social, seen = [], set()
    for h in doc.xpath("//a[@href]/@href"):
        pr = profile_url(h.strip())
        if pr and pr[1].lower() not in seen:
            seen.add(pr[1].lower())
            social.append({"platform": pr[0], "url": pr[1]})
    sitemap = ""
    if not feeds:
        try:
            robots = fetch.get(f"{urlparse(base).scheme}://{urlparse(base).netloc}/robots.txt", check_robots=False).text
            sm = re.findall(r"(?im)^sitemap:\s*(\S+)", robots)
            news = [s for s in sm if "news" in s.lower()]
            sitemap = (news or sm or [""])[0]
        except fetch.FetchError:
            pass
    if feeds:
        kind, read = "rss", feeds[0]
    elif sitemap:
        kind, read = "sitemap", sitemap
    else:
        kind, read = "page", base
    return {"url": base, "kind": kind, "read_url": read, "title": name, "outlet_name": name, "logo_url": logo,
            "feeds": feeds, "sitemap": sitemap, "social": social[:12], "meta": {}}


# ---------- أخطاء مفهومة ----------

def explain_error(err: Exception) -> dict:
    """خطأ الجلب أو الرابط ← رسالة عربية بسيطة مع الخطوة التالية، والنص التقني منفصلًا لزر «تفاصيل».

    code: invalid | proxy | dns | timeout | robots | forbidden | not_found | server | too_big | unknown
    can_force: هل يُعرض «أضِفه رغم ذلك» (يُحفظ دون فحص ويُعاد فحصه في الرصد)."""
    tech = str(err) or err.__class__.__name__
    status = getattr(err, "status", None)
    if isinstance(err, ValueError):
        return {"code": "invalid", "message": "هذا لا يبدو رابطًا صحيحًا. انسخ الرابط كاملًا من شريط العنوان في المتصفح، "
                "مثل: alghad.com أو https://t.me/اسم_القناة", "details": tech, "can_force": False}
    low = tech.lower()
    if getattr(err, "code", "") == "blocked_address":
        return {"code": "blocked_address", "message": str(err), "details": getattr(err, "details", tech), "can_force": False}
    if "robots" in low:
        code, msg = "robots", ("هذا الموقع يطلب من برامج الرصد عدم قراءة هذه الصفحة، ونحن نحترم طلبه. "
                               "جرّب رابط خلاصة الأخبار (RSS) للموقع إن وُجد، أو تابعه يدويًا.")
    elif "proxy" in low:
        code, msg = "proxy", ("لم نستطع الخروج إلى الإنترنت من هذا الجهاز (إعدادات الشبكة أو الوكيل تمنع الاتصال). "
                              "تأكد من اتصال الإنترنت أو اطلب المساعدة من مسؤول الشبكة، ثم حاول ثانية.")
    elif "مهلة" in tech or "timeout" in low:
        code, msg = "timeout", "الموقع لم يردّ في الوقت المعتاد؛ قد يكون بطيئًا أو متوقفًا الآن. حاول ثانية بعد قليل."
    elif status == 404:
        code, msg = "not_found", "الموقع يقول إن هذه الصفحة غير موجودة. تأكد من الرابط، أو جرّب رابط الصفحة الرئيسية للموقع."
    elif status in (401, 403, 429):
        code, msg = "forbidden", ("الموقع رفض طلبنا (يحجب برامج الرصد أحيانًا). يمكنك إضافته رغم ذلك، "
                                  "وسيحاول الرصد ثانية بانتظام.")
    elif status and status >= 500:
        code, msg = "server", "الموقع نفسه فيه عطل الآن. حاول ثانية بعد قليل، أو أضِفه رغم ذلك ليحاول الرصد لاحقًا."
    elif "أكبر" in tech:
        code, msg = "too_big", "الصفحة أكبر من أن تُقرأ. جرّب رابط الصفحة الرئيسية للموقع أو خلاصة أخباره."
    elif "connect" in low or "اتصال" in tech or "name" in low or "dns" in low:
        code, msg = "dns", "لم نستطع الوصول إلى الموقع. تأكد من الرابط ومن اتصال الإنترنت، ثم حاول ثانية."
    else:
        code, msg = "unknown", "تعذّرت قراءة هذا الرابط. تأكد منه ثم حاول ثانية، أو أضِفه رغم ذلك ليحاول الرصد لاحقًا."
    return {"code": code, "message": msg, "details": tech, "can_force": True}
