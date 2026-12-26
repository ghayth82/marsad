"""أرشيف التحققات العربية محليًا: أحكام منصات التحقق التي نرصدها (مسبار، فتبيّنوا، تحقق فرانس برس، متصدقش، أكيد…).

- حين يُرصد خبر من جهة نوعها «منصة تحقق» تُقرأ علامة ClaimReview (JSON-LD) في صفحته: الادّعاء، والتقييم كما كتبته
  المنصة، والتاريخ، والرابط، والكاتب، وصورة الخبر الرئيسية (بصمتها البصرية pHash إن أمكن جلبها).
- صفحة بلا علامة: العنوان والفقرة الأولى.
- التقييم يُحوَّل إلى أحد أحكامنا الخمسة «اقتراحًا» فقط.
- يُبحث فيه دون شبكة من «هل تحقق منها أحد قبلي؟» ومن «شوهدت من قبل» (الصور)، باسم المنصة وتاريخها.
- داخلي فقط: لا يُعاد نشره باسمنا، ولا يُعدّ مصدرًا أوليًا (حكم جهة تحقق أخرى «مؤشر قوي» على الأكثر).
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.text import dialect_norm, normalize_ar

log = logging.getLogger(__name__)

SCAN = 5000
# تقييمات المنصات (عربية وإنجليزية) ← أحكامنا، اقتراحًا فقط
_RATING = [
    ("مفبرك", ("مفبرك", "ملفق", "مزيف", "fake", "fabricated", "pants on fire", "doctored", "manipulated")),
    ("خطأ", ("خطأ", "خاطئ", "زائف", "كاذب", "غير صحيح", "false", "incorrect", "wrong")),
    ("مضلل", ("مضلل", "مضللة", "misleading", "خارج سياق", "سياق مضلل", "missing context", "out of context", "منقوص", "قديم")),
    ("صحيح جزئيًا", ("صحيح جزئيا", "صحيح جزئيًا", "نصف صحيح", "partly", "mixture", "half true", "partially")),
    ("صحيح", ("صحيح", "true", "correct", "accurate", "حقيقي")),
    ("غير مؤكد", ("غير مؤكد", "unproven", "unverified", "لا دليل", "غير مثبت")),
]


def suggest_label(rating: str, title: str = "") -> str:
    """تقييم المنصة أو عنوانها ← أقرب أحكامنا (اقتراح يراه الصحفي، لا حكم)."""
    t = normalize_ar(f"{rating} {'' if rating else title}").lower()
    for label, words in _RATING:
        for w in words:
            if normalize_ar(w).lower() in t:
                if label == "صحيح" and re.search(r"غير\s+صحيح|ليس\s+صحيح", t):
                    continue
                return label
    return ""


def _walk(node):
    if isinstance(node, list):
        for x in node:
            yield from _walk(x)
    elif isinstance(node, dict):
        yield node
        for k in ("@graph", "mainEntity", "review", "hasPart"):
            if k in node:
                yield from _walk(node[k])


def _name(x) -> str:
    if isinstance(x, list):
        x = x[0] if x else ""
    if isinstance(x, dict):
        return str(x.get("name") or "")
    return str(x or "")


def parse_claimreview(html: str | bytes) -> list[dict]:
    """علامات ClaimReview في صفحة: [{claim, rating, url, author, date, image}]."""
    if isinstance(html, bytes):
        html = html.decode("utf-8", "replace")
    out = []
    for raw in re.findall(r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", html or "", re.S | re.I):
        try:
            data = json.loads(raw.strip())
        except ValueError:
            continue
        for node in _walk(data):
            t = node.get("@type")
            types = t if isinstance(t, list) else [t]
            if "ClaimReview" not in types:
                continue
            rr = node.get("reviewRating") or {}
            rating = str(rr.get("alternateName") or rr.get("name") or rr.get("ratingValue") or "") if isinstance(rr, dict) else ""
            img = node.get("image") or ((node.get("itemReviewed") or {}).get("image") if isinstance(node.get("itemReviewed"), dict) else "")
            out.append({"claim": str(node.get("claimReviewed") or "")[:2000], "rating": rating[:200],
                        "url": str(node.get("url") or "")[:1000], "author": _name(node.get("author"))[:200],
                        "date": str(node.get("datePublished") or ""), "image": (_name(img) if isinstance(img, dict) else
                                                                                 str(img[0] if isinstance(img, list) and img else img or ""))[:1000]})
    return out


def _date(s: str) -> datetime | None:
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _image_phash(url: str) -> str:
    """بصمة الصورة الرئيسية (للمطابقة في «شوهدت من قبل»). فارغة إن تعذّر الجلب؛ الأرشيف يعمل دونها."""
    if not url:
        return ""
    try:
        import io

        from PIL import Image

        from marsad.labs.media import phash
        from marsad.monitor import fetch

        r = fetch.get(url, check_robots=False, max_bytes=8 * 1024 * 1024)
        with Image.open(io.BytesIO(r.content)) as im:
            im.load()
            return phash(im)
    except Exception:  # noqa: BLE001 — الصورة اختيارية: شبكة أو ملف تالف لا يوقف الأرشفة
        log.debug("factcheck image hash skipped", exc_info=True)
        return ""


def harvest(db: Session, item, html: str | bytes | None = None, fetch_images: bool = True) -> list:
    """يحفظ أحكام خبر من منصة تحقق في الأرشيف المحلي (مرة واحدة لكل رابط). يُستدعى عند رصد الخبر."""
    from marsad.models import FactcheckReview

    o = item.source.outlet if getattr(item, "source", None) is not None else None
    if o is None or o.kind != "factcheck":
        return []
    reviews = parse_claimreview(html) if html else []
    lead_img = next((m.get("url") for m in (item.media or []) if m.get("type") == "image" and m.get("url")), "")
    rows = []
    if not reviews:  # صفحة بلا ClaimReview: العنوان والفقرة الأولى
        first = re.split(r"\n+|(?<=[.!؟])\s+", (item.text or "").strip())[0][:400] if item.text else ""
        reviews = [{"claim": f"{item.title or ''}. {first}".strip(". "), "rating": "", "url": item.url, "author": item.author or "",
                    "date": "", "image": lead_img, "_src": "title"}]
    for rv in reviews:
        url = rv.get("url") or item.url
        if db.scalar(select(FactcheckReview.id).where(FactcheckReview.url == url, FactcheckReview.claim_reviewed == rv["claim"])):
            continue
        img = rv.get("image") or lead_img
        row = FactcheckReview(item_id=item.id, outlet_id=o.id, outlet_name=o.name, claim_reviewed=rv["claim"],
                              rating_text=rv.get("rating", ""), label_suggested=suggest_label(rv.get("rating", ""), item.title or ""),
                              url=url, author=rv.get("author", ""), image_url=img,
                              image_phash=_image_phash(img) if fetch_images else "",
                              source=rv.get("_src", "claimreview"), sig=dialect_norm(f"{rv['claim']} {item.title or ''}")[:4000],
                              published_at=_date(rv.get("date", "")) or item.published_at)
        db.add(row)
        rows.append(row)
    db.flush()
    return rows


def search(db: Session, text: str, limit: int = 5, threshold: float = 0.3) -> list[dict]:
    """أقرب أحكام المنصات الأخرى إلى نص الشائعة، دون شبكة: كلمات مشتركة بعد التوحيد والعامية، مع فحوص
    «شبيهة لكن تختلف» (الرقم/الاتجاه/المحافظة)."""
    from marsad.claims.guards import differences, differs_ar
    from marsad.models import FactcheckReview

    words = {w for w in dialect_norm(text).split() if len(w) >= 3}
    if len(words) < 2:
        return []
    out = []
    for r in db.scalars(select(FactcheckReview).order_by(FactcheckReview.id.desc()).limit(SCAN)):
        rw = {w for w in (r.sig or "").split() if len(w) >= 3}
        if not rw:
            continue
        common = words & rw
        s = len(common) / min(len(words), len(rw))
        if s < threshold:
            continue
        diffs = differences(text, r.claim_reviewed)
        out.append({"id": r.id, "claim": r.claim_reviewed, "outlet": r.outlet_name, "rating": r.rating_text,
                    "suggested": r.label_suggested, "url": r.url, "score": round(s, 2),
                    "date": r.published_at.isoformat() if r.published_at else None, "source": r.source,
                    **({"differs": diffs, "differs_ar": differs_ar(diffs)} if diffs else {})})
    return sorted(out, key=lambda x: (bool(x.get("differs")), -x["score"]))[:limit]


def image_matches(db: Session, hashes: list[str], max_distance: int | None = None) -> list[dict]:
    """صور في أحكام منصات التحقق تشبه بصريًا هذه الصورة («شوهدت من قبل»)."""
    from marsad.labs.media import HAMMING_MATCH, hamming
    from marsad.models import FactcheckReview

    hs = [h for h in hashes if h]
    if not hs:
        return []
    md = HAMMING_MATCH if max_distance is None else max_distance
    out = []
    for r in db.scalars(select(FactcheckReview).where(FactcheckReview.image_phash != "").order_by(FactcheckReview.id.desc()).limit(SCAN)):
        d = min(hamming(h, r.image_phash) for h in hs)
        if d <= md:
            out.append({"id": r.id, "claim": r.claim_reviewed, "outlet": r.outlet_name, "rating": r.rating_text, "url": r.url,
                        "date": r.published_at.isoformat() if r.published_at else None, "distance": d})
    return sorted(out, key=lambda x: x["distance"])[:10]


def stats(db: Session) -> dict:
    from sqlalchemy import func

    from marsad.models import FactcheckReview

    rows = db.execute(select(FactcheckReview.outlet_name, func.count()).group_by(FactcheckReview.outlet_name)).all()
    return {"total": sum(n for _, n in rows), "by_outlet": {k: n for k, n in rows}}
