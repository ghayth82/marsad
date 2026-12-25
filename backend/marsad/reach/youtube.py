"""صور YouTube المصغّرة للبحث العكسي (r1 I3) دون yt-dlp، وتاريخ الرفع من بيانات الصفحة (ld+json) بضغطة فقط.

لا تُرسل أي صورة إلى محرك بحث إلا حين يضغط الصحفي الرابط بنفسه (كما في روابط البحث العكسي الحالية).
"""

from __future__ import annotations

import json
import re
from html import unescape

ID_RX = re.compile(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})")
THUMBS = [("maxresdefault", "أكبر مقاس"), ("hqdefault", "المصغّرة الرئيسية"), ("1", "لقطة 1"), ("2", "لقطة 2"), ("3", "لقطة 3")]


def video_id(url: str) -> str | None:
    m = ID_RX.search(url or "")
    return m.group(1) if m else None


def thumbnails(url: str) -> dict:
    from marsad.labs.media import reverse_search_links

    vid = video_id(url)
    if not vid:
        raise ValueError("ليس رابط فيديو على YouTube.")
    rows = []
    for key, ar in THUMBS:
        img = f"https://i.ytimg.com/vi/{vid}/{key}.jpg"
        rows.append({"label": ar, "url": img, "search": reverse_search_links(img)})
    return {"video_id": vid, "watch": f"https://www.youtube.com/watch?v={vid}", "thumbnails": rows,
            "note": "اضغط محرك بحث لترسل رابط الصورة المصغّرة إليه. الصور المصغّرة يختارها الناشر وقد لا تكون من الفيديو نفسه."}


def page_facts(html: str) -> dict:
    """تاريخ الرفع والعنوان والقناة من ld+json أو وسوم الصفحة."""
    out = {"upload_date": "", "title": "", "channel": "", "duration": ""}
    for m in re.finditer(r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>', html or "", re.S):
        try:
            d = json.loads(m.group(1))
        except ValueError:
            continue
        for x in d if isinstance(d, list) else [d]:
            if isinstance(x, dict) and x.get("@type") == "VideoObject":
                out["upload_date"] = (x.get("uploadDate") or "")[:25]
                out["title"] = x.get("name", "")
                a = x.get("author") or {}
                out["channel"] = a.get("name", "") if isinstance(a, dict) else ""
                out["duration"] = x.get("duration", "")
    if not out["upload_date"]:
        m = re.search(r'itemprop="(?:uploadDate|datePublished)"\s+content="([^"]+)"', html or "")
        if m:
            out["upload_date"] = m.group(1)[:25]
    if not out["title"]:
        m = re.search(r'<meta\s+(?:property|name)="og:title"\s+content="([^"]*)"', html or "")
        out["title"] = unescape(m.group(1)) if m else ""
    return out


def fetch_facts(url: str) -> dict:
    from marsad.monitor import fetch

    vid = video_id(url)
    if not vid:
        raise ValueError("ليس رابط فيديو على YouTube.")
    r = fetch.get(f"https://www.youtube.com/watch?v={vid}", max_bytes=3 * 1024 * 1024, check_robots=False)
    html, _ = fetch.decode_bytes(r.content, r.headers.get("content-type", ""))
    return page_facts(html)
