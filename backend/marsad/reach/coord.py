"""المشاركة المنسّقة بالرابط (r1 N7): الرابط الخارجي نفسه (بعد فك الروابط المختصرة) من عدة حسابات في نافذة قصيرة.

يُضاف إلى «الحملات المنسّقة» إشارة ثالثة بجانب النص والصورة: «الرابط نفسه». مؤشر لا حكم، و«ليست حملة» تبقى.
"""

from __future__ import annotations

import re
from datetime import timedelta
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

URL_RX = re.compile(r"https?://[^\s<>\"'«»()]+", re.I)
SHORTENERS = {"bit.ly", "t.co", "tinyurl.com", "goo.gl", "ow.ly", "is.gd", "cutt.ly", "rb.gy", "shorturl.at", "tiny.cc", "buff.ly",
              "lnkd.in", "s.id", "shorturl.asia", "t.ly", "rebrand.ly", "bl.ink", "short.gy", "wa.link"}
SKIP = {"twitter.com", "x.com", "facebook.com", "m.facebook.com", "instagram.com", "t.me", "youtube.com", "youtu.be", "tiktok.com",
        "wa.me", "whatsapp.com", "google.com", "linktr.ee"}  # روابط المنصات نفسها لا تدل على وجهة مشتركة
TRACK = re.compile(r"^(utm_|fbclid$|gclid$|igshid$|mc_|ref$|ref_src$|s$|si$)")
LABEL = "الرابط نفسه من حسابات مختلفة"
_CACHE: dict[str, str] = {}


def normalize(url: str) -> str:
    u = urlparse(url.strip().rstrip(".,،؛!؟)"))
    host = (u.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    q = urlencode([(k, v) for k, v in parse_qsl(u.query) if not TRACK.match(k.lower())])
    path = u.path.rstrip("/") or "/"
    return urlunparse(("https", host, path, "", q, ""))


def expand(url: str) -> str:
    """فك الرابط المختصر خطوة خطوة بالأداة الآمنة (دون JavaScript)، ويُحفظ في الذاكرة."""
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    if host not in SHORTENERS:
        return url
    if url in _CACHE:
        return _CACHE[url]
    try:
        from marsad.deskx.links import redirect_chain

        final = redirect_chain(url).get("final") or url
    except Exception:  # noqa: BLE001 — دون شبكة يبقى الرابط المختصر نفسه مفتاحًا
        final = url
    if len(_CACHE) > 20000:
        _CACHE.clear()
    _CACHE[url] = final
    return final


def links_of(p, expand_short: bool = True) -> list[str]:
    own = (urlparse(p.url or "").hostname or "").lower().removeprefix("www.")
    out = []
    for raw in URL_RX.findall(p.text or ""):
        u = expand(raw) if expand_short else raw
        n = normalize(u)
        h = urlparse(n).hostname or ""
        if not h or h == own or h in SKIP or h.endswith(tuple("." + s for s in SKIP)):
            continue
        out.append(n)
    return list(dict.fromkeys(out))[:5]


def detect_links(posts: list, window_hours: float, min_accounts: int, expand_short: bool = True) -> list[dict]:
    from marsad.campaigns import _cluster, minhash, shingles

    by: dict[str, list[int]] = {}
    for i, p in enumerate(posts[:20000]):
        for u in links_of(p, expand_short):
            by.setdefault(u, []).append(i)
    window = timedelta(hours=window_hours)
    out = []
    for url, idx in by.items():
        ps = sorted((posts[i] for i in idx), key=lambda p: (p.when, p.id))
        # أطول تتابع ضمن النافذة بحسابات مختلفة
        best: list = []
        j = 0
        for k in range(len(ps)):
            while ps[k].when - ps[j].when > window:
                j += 1
            run = ps[j:k + 1]
            if len({p.account for p in run}) > len({p.account for p in best}):
                best = run
        if len({p.account for p in best}) >= min_accounts:
            c = _cluster(best, [minhash(shingles(p.text)) for p in best])
            c["tier"], c["link"] = "link", url
            if not c["text"].strip():
                c["text"] = url
            out.append(c)
    return out
