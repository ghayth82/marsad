"""«افحص الرابط»: سلسلة إعادة التوجيه، والنطاق النهائي وتاريخ تسجيله (RDAP المجاني)، والنطاقات المقلِّدة، والروابط المختصرة.

- لا تُفتح الصفحة في متصفح الصحفي، ولا يُشغَّل فيها JavaScript: الطلبات من البرنامج عبر طبقة الجلب الآمنة نفسها
  (كل عنوان يُفحص قبل فتحه، ولا عناوين داخلية)، ويُقرأ من الصفحة الأخيرة أول 64 كيلوبايت فقط لاكتشاف
  «إعادة توجيه داخل الصفحة» (meta refresh).
- كل ما يظهر «مؤشر» لا حكم. لا يُرفع شيء إلى أي خدمة فحص خارجية.
- «ملف التحقيق» (r2 B10): الفحص يُرسل ترويسة متصفح عادية، لا اسم البرنامج ولا حساب مطوّره، ودون لغة تكشف الجهة. صاحب
  الرابط قد يعرف مع ذلك أن أحدًا فتحه ومن أين، فيمكن الفحص «دون فتح» (تحليل الرابط وحده) أو «عبر الأرشيف» (نسأل أرشيف
  الإنترنت عن نسخة محفوظة، فلا يصل أي طلب إلى موقع الرابط).
- «من المواقع المعروفة» (r2 B9) للمواقع الرسمية والإخبارية الموثّقة فقط. المنصات التي يستضيف عليها أي أحد (Google Forms
  وSites، فيسبوك، تيليغرام…) محايدة، والمواقع التي تتابعونه في البرنامج محايدة أيضًا: المتابعة لا تعني الثقة.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from html import unescape
from urllib.parse import quote, urljoin, urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.core.arabic import count_ar, date_ar
from marsad.monitor import fetch

MAX_HOPS = 10
PEEK = 64 * 1024
GRADE = "مؤشر"
SITE = ("موقع", "موقعين", "مواقع", "موقعًا", False)
SIGN = ("علامة", "علامتان", "علامات", "علامة", True)

SHORTENERS = {
    "bit.ly", "bitly.com", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "buff.ly", "rebrand.ly", "cutt.ly", "shorturl.at",
    "rb.gy", "tiny.cc", "t.ly", "s.id", "lnkd.in", "fb.me", "wa.me", "t.me", "youtu.be", "bl.ink", "v.gd", "shorte.st", "adf.ly",
    "linktr.ee", "qrco.de", "surl.li", "u.to", "clck.ru", "did.li", "trib.al", "dlvr.it", "amzn.to", "tiny.one", "rotf.lol",
}
# مواقع رسمية وإخبارية معروفة تُقارن بها النطاقات (إلى جانب مواقع المصادر المضافة في البرنامج)
KNOWN = [
    "petra.gov.jo", "jordan.gov.jo", "pm.gov.jo", "moh.gov.jo", "moe.gov.jo", "psd.gov.jo", "jaf.mil.jo", "cbj.gov.jo",
    "iec.jo", "dos.gov.jo", "mof.gov.jo", "sanad.gov.jo", "jordan.jo", "royalcourt.jo", "rhc.jo", "ammancity.gov.jo",
    "almamlakatv.com", "jrtv.gov.jo", "alrai.com", "addustour.com", "alghad.com", "roya.tv", "jordantimes.com",
    "aljazeera.net", "bbc.com", "alarabiya.net", "skynewsarabia.com", "who.int", "un.org", "unicef.org", "unhcr.org",
    "facebook.com", "whatsapp.com", "instagram.com", "telegram.org", "google.com", "youtube.com", "twitter.com", "x.com",
    "paypal.com", "apple.com", "microsoft.com", "amazon.com", "aramex.com", "dhl.com", "fedex.com",
]
# منصات يستضيف عليها أي أحد صفحته: النطاق لا يقول من صاحب الصفحة
PLATFORMS = {
    "google.com", "forms.gle", "goo.gl", "facebook.com", "fb.com", "fb.me", "instagram.com", "whatsapp.com", "wa.me", "telegram.org",
    "t.me", "telegram.me", "youtube.com", "youtu.be", "twitter.com", "x.com", "tiktok.com", "snapchat.com", "linkedin.com",
    "blogspot.com", "blogger.com", "wordpress.com", "medium.com", "substack.com", "github.io", "netlify.app", "vercel.app",
    "pages.dev", "web.app", "firebaseapp.com", "weebly.com", "wixsite.com", "wix.com", "000webhostapp.com", "glitch.me",
    "notion.site", "linktr.ee", "carrd.co", "sites.google.com", "docs.google.com", "drive.google.com", "bit.ly",
}
PLATFORM_NOTE = "الصفحة على منصة عامة يستطيع أي أحد أن ينشئ عليها صفحة: تحقّق من صاحب الحساب أو النموذج، لا من النطاق."
MONITORED_NOTE = "«{d}» موقع تتابعونه في البرنامج، والمتابعة لا تعني أنه موثوق."
OPENED_WARNING = "صاحب الرابط قد يعرف أن أحدًا فتحه، ومن أين. للروابط المرسلة إليكم خصيصًا افحص «دون فتح» أو «عبر الأرشيف»."
# «ملف التحقيق»: ترويسة متصفح شائعة، دون اسم البرنامج
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
MODES = {"direct": "افتح الرابط من البرنامج", "archive": "عبر الأرشيف", "offline": "دون فتح"}
# لواحق من مقطعين (com.jo، gov.jo، co.uk...): النطاق المسجَّل ثلاثة مقاطع
TWO_LEVEL = {"com", "gov", "edu", "org", "net", "mil", "co", "ac", "sch", "info", "name", "nic"}
# حروف تتشابه في الشكل: يُكتب النطاق بأقرب حرف لاتيني قبل المقارنة
HOMO = {
    "0": "o", "1": "l", "3": "e", "5": "s", "7": "t", "@": "a", "$": "s",
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "і": "i", "ј": "j", "ԁ": "d", "ӏ": "l", "ɡ": "g",
    "ο": "o", "α": "a", "ν": "v", "ρ": "p", "τ": "t", "ι": "i", "κ": "k", "ѕ": "s", "һ": "h", "ԛ": "q", "ԝ": "w",
}
_META = re.compile(r"""<meta[^>]+http-equiv\s*=\s*["']?refresh["']?[^>]*content\s*=\s*["']?\s*\d*\s*;?\s*url\s*=\s*([^"'>\s]+)""", re.I)
_JS_LOC = re.compile(r"""(?:window\.|document\.)?location(?:\.href)?\s*=\s*["']([^"']+)["']""", re.I)


class LinkError(ValueError):
    pass


def normalize_url(raw: str) -> str:
    u = (raw or "").strip().strip("<>«»\"'")
    if not u:
        raise LinkError("الصق الرابط الذي تريد فحصه.")
    if not re.match(r"^[a-z][a-z0-9+.-]*://", u, re.I):
        u = "https://" + u
    p = urlsplit(u)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise LinkError("نفحص روابط المواقع فقط (تبدأ بـ http أو https).")
    if len(u) > 2000:
        raise LinkError("الرابط أطول من أن يُفحص.")
    return u


def host_of(url: str) -> str:
    h = (urlsplit(url).hostname or "").rstrip(".").lower()
    try:
        return h.encode("ascii").decode("idna") if "xn--" in h else h
    except UnicodeError:
        return h


def registrable(host: str) -> str:
    """النطاق المسجَّل تقريبًا: example.com، petra.gov.jo، bbc.co.uk."""
    if re.fullmatch(r"[\d.]+", host) or ":" in host:
        return host  # عنوان رقمي: لا نطاق مسجَّل
    parts = [p for p in host.split(".") if p]
    if len(parts) <= 2:
        return ".".join(parts)
    if parts[-2] in TWO_LEVEL and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def skeleton(s: str) -> str:
    s = unicodedata.normalize("NFKC", s.lower())
    s = "".join(HOMO.get(ch, ch) for ch in s)
    s = s.replace("rn", "m").replace("vv", "w").replace("cl", "d")
    return re.sub(r"[^a-z0-9]", "", s)


def _lev(a: str, b: str, cap: int = 3) -> int:
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _brand(domain: str) -> str:
    """الاسم المميز في النطاق: petra.gov.jo ← petra، bbc.co.uk ← bbc."""
    return domain.split(".")[0]


def _outlet_domains(db: Session | None, official: bool) -> list[str]:
    if db is None:
        return []
    from marsad.models.monitoring import Outlet

    q = select(Outlet.website).where(Outlet.website != "")
    q = q.where(Outlet.kind.in_(("official", "institution"))) if official else q.where(Outlet.kind.notin_(("official", "institution")))
    if official:  # الجهة الرسمية «بانتظار التوثيق» لا تصير موقعًا موثّقًا (K2، r2 I2)
        from marsad.org.officials import pending_ids

        pend = pending_ids(db)
        if pend:
            q = q.where(Outlet.id.notin_(pend))
    out = []
    for w in db.scalars(q).all():
        h = host_of(w if "://" in w else "https://" + w)
        if h:
            out.append(registrable(h.removeprefix("www.")))
    return out


def known_domains(db: Session | None) -> list[str]:
    """المواقع الموثّقة التي يُقارن بها كل رابط: القائمة المضمّنة والجهات الرسمية المضافة في البرنامج.
    المواقع التي تُتابَع فقط (إخبارية أو غيرها) لا تدخل هنا: قد تكون هي نفسها مقلِّدة (r2 B9)."""
    return list(dict.fromkeys(list(KNOWN) + _outlet_domains(db, True)))


def monitored_domains(db: Session | None) -> set[str]:
    return set(_outlet_domains(db, False))


def is_platform(host: str) -> bool:
    h = host.removeprefix("www.")
    dom = registrable(h)
    return h in PLATFORMS or dom in PLATFORMS or any(h.endswith("." + p) for p in PLATFORMS)


def authority_tricks(url: str) -> list[str]:
    """حيل في أول الرابط: «https://moh.gov.jo@evil.xyz/» (ما قبل @ ليس الموقع)، والنطاق بترميز punycode،
    و«gov.jo» في وسط النطاق لا في آخره."""
    out = []
    p = urlsplit(url)
    if "@" in (p.netloc or ""):
        out.append(f"في الرابط «@»: ما قبلها ({p.netloc.split('@')[0][:60]}) ليس الموقع، والموقع الحقيقي «{p.hostname}».")
    raw = (p.hostname or "").lower()
    if "xn--" in raw:
        out.append("النطاق مكتوب بترميز خاص (punycode): قد يُعرض بحروف تشبه موقعًا معروفًا.")
    if re.search(r"(?:^|\.)gov\.jo\.", raw):
        out.append("«gov.jo» في وسط النطاق لا في آخره: الموقع الحقيقي هو ما في آخر النطاق، لا الجهة الحكومية.")
    return out


def lookalikes(host: str, known: list[str]) -> list[dict]:
    """نطاق يشبه نطاقًا معروفًا وليس هو: تبديل حروف متشابهة، فرق حرف أو حرفين، أو اسم الجهة في نطاق آخر."""
    dom = registrable(host)
    if dom in known or any(host == k or host.endswith("." + k) for k in known):
        return []
    out = []
    sk = skeleton(_brand(dom))
    full_sk = skeleton(host)
    for k in known:
        kb = _brand(k)
        if len(kb) < 3:
            continue
        ks = skeleton(kb)
        why = ""
        if sk == ks:
            why = f"يشبه «{k}» بحروف متشابهة الشكل أو بلاحقة أخرى"
        elif len(ks) >= 5 and _lev(sk, ks) <= (1 if len(ks) < 8 else 2):
            why = f"يختلف عن «{k}» بحرف أو حرفين"
        elif len(ks) >= 4 and ks in full_sk:
            why = f"يحمل اسم «{kb}» في نطاق ليس نطاقه ({k})"
        if why:
            out.append({"domain": k, "why": why})
    if re.search(r"gov[-_.]?jo|jo[-_.]?gov", host) and not host.endswith(".gov.jo"):
        out.append({"domain": "gov.jo", "why": "يوحي بموقع حكومي أردني، والمواقع الحكومية الأردنية تنتهي بـ gov.jo"})
    return out[:5]


def _flags(host: str) -> list[str]:
    out = []
    raw = host
    if any(ord(ch) > 127 for ch in raw):
        scripts = {unicodedata.name(ch, "?").split()[0] for ch in raw if ch.isalpha()}
        out.append("النطاق بحروف غير لاتينية" + (" مختلطة" if len(scripts) > 1 else "") + ": قد يقلّد نطاقًا معروفًا بحروف متشابهة.")
    if re.fullmatch(r"[\d.]+", host) or ":" in host:
        out.append("الرابط عنوان رقمي لا اسم موقع: المواقع الرسمية لا تُرسل هكذا.")
    if host.count("-") >= 3 or len(host) > 40:
        out.append("نطاق طويل أو كثير الشرطات: صفة شائعة في روابط الاحتيال.")
    if registrable(host).rsplit(".", 1)[-1] in {"xyz", "top", "click", "icu", "live", "online", "site", "buzz", "info", "shop", "rest", "monster"}:
        out.append("لاحقة النطاق رخيصة وشائعة في روابط «الدعم» و«المنح» المزيفة.")
    return out


def _peek_html(r: httpx.Response) -> str:
    buf = bytearray()
    for chunk in r.iter_bytes():
        buf += chunk
        if len(buf) >= PEEK:
            break
    return bytes(buf[:PEEK]).decode(r.encoding or "utf-8", errors="replace")


def redirect_chain(url: str, hop_check=None) -> dict:
    """يتبع إعادة التوجيه خطوة خطوة (كل عنوان يُفحص قبل فتحه)، ولا يُشغّل JavaScript. يعيد الخطوات والعنوان النهائي.
    hop_check(url): يُسأل قبل فتح كل عنوان بعد الأول (قواعد «فتح رابط» للمساعد، r3 #5): يعيد رسالة لإيقاف السلسلة،
    أو يرفع طلب إذن، أو None للمتابعة."""
    hops: list[dict] = []
    seen: set[str] = set()
    error = ""
    with fetch._client() as c:
        c.headers["User-Agent"] = BROWSER_UA  # «ملف التحقيق»: لا اسم البرنامج ولا حساب مطوّره (r2 B10)
        c.headers.pop("Accept-Language", None)
        for _ in range(MAX_HOPS + 1):
            if url in seen:
                error = "الرابط يعيد التوجيه في حلقة."
                break
            seen.add(url)
            if hop_check is not None and hops:
                stop = hop_check(url)
                if stop:
                    hops.append({"url": url, "host": host_of(url), "status": None, "how": "", "error": stop, "stopped": True})
                    error = stop
                    break
            try:
                fetch.check_address(url)
                with c.stream("GET", url, headers={"Accept": "text/html,*/*;q=0.5"}) as r:
                    hop = {"url": url, "host": host_of(url), "status": r.status_code, "how": ""}
                    if r.is_redirect and r.next_request is not None:
                        hop["how"] = "إعادة توجيه من الخادم"
                        hops.append(hop)
                        url = str(r.next_request.url)
                        continue
                    nxt = ""
                    if "html" in (r.headers.get("content-type") or "") and r.status_code < 400:
                        page = _peek_html(r)
                        m = _META.search(page) or _JS_LOC.search(page)
                        if m:
                            nxt = urljoin(url, unescape(m.group(1).strip()))
                    hops.append(hop)
                    if nxt and nxt != url and nxt.lower().startswith(("http://", "https://")):
                        hop["how"] = "إعادة توجيه داخل الصفحة"
                        url = nxt
                        continue
                    break
            except fetch.FetchError as e:
                hops.append({"url": url, "host": host_of(url), "status": None, "how": "", "error": e.message})
                error = e.message
                break
            except httpx.HTTPError as e:
                fe = fetch.classify(e)
                hops.append({"url": url, "host": host_of(url), "status": None, "how": "", "error": fe.message})
                error = fe.message
                break
        else:
            error = "إعادة توجيه أكثر من 10 مرات: علامة شائعة في روابط الاحتيال."
    return {"hops": hops, "final": hops[-1]["url"] if hops else url, "error": error}


def rdap(domain: str) -> dict:
    """تاريخ تسجيل النطاق من RDAP (خدمة عامة مجانية دون مفتاح: rdap.org يحوّل إلى سجل النطاق)."""
    import json

    try:
        r = fetch.get(f"https://rdap.org/domain/{quote(domain)}", check_robots=False, max_bytes=512 * 1024)
        data = json.loads(r.text)
    except fetch.FetchError as e:
        return {"ok": False, "message": "تعذّر معرفة تاريخ تسجيل النطاق الآن" + (" (لا اتصال بالإنترنت)." if e.code in ("dns", "proxy", "timeout", "refused") else ".")}
    except ValueError:
        return {"ok": False, "message": "رد سجل النطاقات غير مفهوم."}
    reg = next((e.get("eventDate") for e in data.get("events") or [] if e.get("eventAction") == "registration"), None)
    if not reg:
        return {"ok": False, "message": "سجل النطاقات لا يذكر تاريخ التسجيل لهذا النطاق."}
    try:
        when = datetime.fromisoformat(reg.replace("Z", "+00:00"))
    except ValueError:
        return {"ok": False, "message": "تاريخ التسجيل غير مفهوم."}
    days = (datetime.now(timezone.utc) - when).days
    return {"ok": True, "registered": when.date().isoformat(), "registered_ar": date_ar(when), "age_days": days, "source": "RDAP (rdap.org)"}


def age_signals(age: dict) -> list[dict]:
    if not age.get("ok"):
        return []
    d = age["age_days"]
    if d < 90:
        return [{"level": "warn", "text": f"النطاق سُجّل قبل {count_ar(d, 'day', genitive=True)} فقط: المواقع الرسمية والإخبارية أقدم عادة."}]
    if d < 365:
        return [{"level": "info", "text": "النطاق سُجّل هذا العام تقريبًا (أقل من سنة)."}]
    return []


def via_archive(url: str) -> dict:
    """أحدث نسخة محفوظة في أرشيف الإنترنت (واجهة «available» المجانية): لا يصل أي طلب إلى موقع الرابط نفسه."""
    import json

    try:
        r = fetch.get(f"https://archive.org/wayback/available?url={quote(url, safe='')}", check_robots=False, max_bytes=256 * 1024)
        snap = (json.loads(r.text).get("archived_snapshots") or {}).get("closest") or {}
    except (fetch.FetchError, ValueError):
        return {"ok": False, "message": "تعذّر سؤال أرشيف الإنترنت الآن."}
    if not snap.get("available") or not snap.get("url"):
        return {"ok": False, "message": "لا نسخة محفوظة لهذا الرابط في أرشيف الإنترنت."}
    ts = str(snap.get("timestamp") or "")
    when = f"{int(ts[6:8])}/{int(ts[4:6])}/{ts[:4]}" if len(ts) >= 8 and ts[:8].isdigit() else ""
    return {"ok": True, "url": str(snap["url"]).replace("http://", "https://", 1), "date": when}


def inspect(db: Session | None, raw: str, *, network: bool = True, mode: str = "direct", hop_check=None) -> dict:
    url = normalize_url(raw)
    if mode not in MODES:
        mode = "direct"
    first_host = host_of(url)
    known = known_domains(db)
    signals: list[dict] = []
    short = registrable(first_host) in SHORTENERS or first_host in SHORTENERS
    opened = network and mode == "direct"
    if short:
        signals.append({"level": "info", "text": "رابط مختصر: لا يظهر الموقع الحقيقي إلا بعد فتحه. فتحناه هنا دون متصفحك."
                        if opened else "رابط مختصر: لا يظهر الموقع الحقيقي إلا بعد فتحه، ولم نفتحه."})
    for t in authority_tricks(url):
        signals.append({"level": "warn", "text": t})
    archived = via_archive(url) if network and mode == "archive" else None
    chain = redirect_chain(url, hop_check) if opened else {"hops": [], "final": url, "error": "" if mode != "direct" or not network else "الفحص دون اتصال"}
    final = chain["final"]
    fh = host_of(final)
    dom = registrable(fh.removeprefix("www."))
    hosts = list(dict.fromkeys([first_host] + [h["host"] for h in chain["hops"]]))
    if len({registrable(h) for h in hosts}) > 2:
        signals.append({"level": "warn", "text": f"يمرّ الرابط عبر {count_ar(len(hosts), SITE)} قبل أن يصل: علامة شائعة في روابط الإعلانات والاحتيال."})
    for f in _flags(fh):
        signals.append({"level": "warn", "text": f})
    looks = []
    for h in dict.fromkeys([fh, first_host] if not short else [fh]):
        looks += [{**x, "host": h} for x in lookalikes(h, known)]
    for x in looks:
        signals.append({"level": "warn", "text": f"«{x['host']}» {x['why']}."})
    age = rdap(dom) if network and dom and not re.fullmatch(r"[\d.]+", dom) else {"ok": False, "message": "لم يُفحص تاريخ التسجيل."}
    signals += age_signals(age)
    if is_platform(fh):
        signals.append({"level": "info", "text": PLATFORM_NOTE})
    elif not looks and (dom in known or any(fh == k or fh.endswith("." + k) for k in known)) and not authority_tricks(final):
        signals.append({"level": "ok", "text": f"النطاق النهائي «{dom}» من المواقع الرسمية أو الإخبارية الموثّقة في البرنامج."})
    elif dom in monitored_domains(db):
        signals.append({"level": "info", "text": MONITORED_NOTE.format(d=dom)})
    if archived is not None:
        signals.append({"level": "info", "text": (f"نسخة محفوظة في أرشيف الإنترنت بتاريخ {archived['date']}: افتحها بدل الرابط نفسه."
                                                  if archived["ok"] else archived["message"])})
    if chain["error"]:
        signals.append({"level": "info", "text": chain["error"]})
    return {
        "url": url, "final": final, "final_host": fh, "domain": dom, "short": short, "hops": chain["hops"],
        "age": age, "lookalikes": looks, "signals": signals, "grade": GRADE,
        "archive": f"https://web.archive.org/web/*/{quote(final, safe=':/')}",
        "offline": bool(chain["error"]) and not chain["hops"][1:] and any(h.get("error") for h in chain["hops"]),
        "mode": mode, "mode_ar": MODES[mode], "archived": archived, "opened_warning": OPENED_WARNING if opened else "",
        "note": ("كل ما هنا «مؤشر» لا حكم. فُتح الرابط من البرنامج دون متصفحك ودون تشغيل أي شيفرة، بترويسة متصفح عادية لا اسم البرنامج، "
                 "ولم يُرسل إلى أي خدمة فحص." if opened else
                 "كل ما هنا «مؤشر» لا حكم. لم يُفتح الرابط نفسه: حلّلنا شكله" + ("، وسألنا أرشيف الإنترنت عن نسخة محفوظة." if mode == "archive" else ".")),
    }


def summary(r: dict) -> str:
    warn = [s["text"] for s in r["signals"] if s["level"] == "warn"]
    head = f"فحص الرابط: يصل إلى «{r['domain'] or r['final_host']}»"
    if r["age"].get("ok"):
        head += f"، مسجَّل منذ {date_ar(datetime.fromisoformat(r['age']['registered']))}"
    return head + (f" — {count_ar(len(warn), SIGN)} تستحق الانتباه" if len(warn) > 2 else f" — {'؛ '.join(warn)}" if warn else "")
