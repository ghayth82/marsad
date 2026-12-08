"""البحث العكسي عن أصل الصورة في المحركات العامة (Google Lens وYandex وTinEye وBing).

لا يرسل البرنامج أي صورة بنفسه. صورة لها رابط عام: يُبنى رابط «ابحث بهذا الرابط» لكل محرك ويفتحه الصحفي
بضغطة. صورة محلية: يفتح الصحفي صفحة الرفع في المحرك الذي يختاره ويسحب الصورة أو يلصقها بنفسه.
"""

from __future__ import annotations

import ipaddress
from urllib.parse import quote, urlparse

ENGINES = [
    {"key": "google", "name": "Google Lens", "by_url": "https://lens.google.com/uploadbyurl?url={u}",
     "upload": "https://images.google.com/",
     "howto": "اضغط أيقونة الكاميرا (البحث بالصورة)، ثم الصق الصورة أو اسحبها إلى المربع."},
    {"key": "yandex", "name": "Yandex", "by_url": "https://yandex.com/images/search?rpt=imageview&url={u}",
     "upload": "https://yandex.com/images/",
     "howto": "اضغط أيقونة الكاميرا بجانب مربع البحث، ثم اسحب الصورة أو الصقها أو اخترها من جهازك."},
    {"key": "tineye", "name": "TinEye", "by_url": "https://tineye.com/search?url={u}",
     "upload": "https://tineye.com/",
     "howto": "اسحب الصورة إلى الصفحة أو الصقها (Ctrl+V)، أو اضغط زر الرفع واخترها."},
    {"key": "bing", "name": "Bing", "by_url": "https://www.bing.com/images/search?view=detailv2&iss=sbi&q=imgurl:{u}",
     "upload": "https://www.bing.com/visualsearch",
     "howto": "اسحب الصورة إلى المربع أو الصقها، أو اضغط «تصفح» واخترها."},
]


def is_public_url(url: str) -> bool:
    """رابط http(s) يستطيع محرك عام أن يفتحه: لا عنوان داخلي ولا اسم محلي."""
    try:
        u = urlparse((url or "").strip())
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    if u.scheme not in ("http", "https") or not host or "." not in host or host.endswith((".local", ".internal", ".lan", ".localhost")):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True
    return ip.is_global


def links(url: str) -> list[dict]:
    if not is_public_url(url):
        return []
    u = quote(url.strip(), safe="")
    return [{"name": e["name"], "key": e["key"], "url": e["by_url"].format(u=u)} for e in ENGINES]
