"""إعدادات الوصول والأعداد المجمّعة.

الأعداد: صف واحد لكل (يوم، صفحة، مقياس) يزيد رقمه فقط. لا يُحفظ عنوان زائر ولا ملف تعريف ولا بصمة جهاز،
ولا يُعدّ زوار المعاينة الآلية (واتساب، فيسبوك، إكس، تيليغرام...) ولا من دخل البرنامج.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from marsad.db import utcnow
from marsad.models.reach import ReachCount
from marsad.rbac.service import get_setting, set_setting

KEY = "reach.settings"
DEFAULTS = {
    "feedback": True,  # «هل ساعدك هذا؟» على صفحات الأحكام (أعداد فقط)
    "share_links": True,  # «أرسلها لمن أرسلها لك» على صفحات الأحكام والحدث الجاري
    "about_page": False,  # /public/about «من نحن ومنهجيتنا»
    "public_search": False,  # «ابحث في أحكامنا» واقتراحات نموذج البلاغات (r1 N2): متوقف افتراضيًا
    "index": False,  # «اسمح لمحركات البحث بفهرسة صفحات الأحكام» (ومعه ClaimReview في الصفحة)
    "links_mode": "article",  # article: رابط المقال إن وُجد وإلا صفحة الحكم | both: الرابطان معًا
    "license": "CC BY-SA 4.0",  # سطر الرخصة في حزمة إعادة النشر للشركاء
    "tts": False,  # الرد الصوتي (تجريبي)
    "ai_detectors": False,  # كاشفات الصور المولّدة المحلية الاختيارية
    "landmarks": False,  # البحث بالمعالم في مستخرج OpenStreetMap
}
LINKS_MODES = ("article", "both")
CHANNELS = {"wa": "واتساب", "tg": "تيليغرام", "x": "إكس", "fb": "فيسبوك", "qr": "رمز QR", "print": "مطبوع", "copy": "رابط منسوخ"}
WHERE = {"wa": "واتساب", "fb": "فيسبوك", "tt": "تيك توك", "tg": "تيليغرام", "person": "شخص أخبرني", "other": "غير ذلك"}
BOTS = re.compile(r"whatsapp|facebookexternalhit|facebot|twitterbot|telegrambot|slackbot|discordbot|linkedinbot|skypeuripreview|"
                  r"googlebot|bingbot|yandex|baiduspider|applebot|embedly|pinterest|vkshare|redditbot|bot\b|crawler|spider|preview",
                  re.I)


def settings(db: Session) -> dict:
    s = get_setting(db, KEY, {}) or {}
    out = dict(DEFAULTS)
    for k, v in s.items():
        if k in out:
            out[k] = v
    if out["links_mode"] not in LINKS_MODES:
        out["links_mode"] = "article"
    return out


def save(db: Session, actor, changes: dict) -> dict:
    s = settings(db)
    for k, v in (changes or {}).items():
        if k not in DEFAULTS or v is None:
            continue
        if isinstance(DEFAULTS[k], bool):
            s[k] = bool(v)
        elif k == "links_mode":
            s[k] = v if v in LINKS_MODES else "article"
        elif k == "license":
            from marsad.text import clean_input

            s[k] = clean_input(str(v))[:80] or DEFAULTS["license"]
    set_setting(db, KEY, s, actor)
    db.flush()
    return s


def is_bot(ua: str) -> bool:
    try:
        from marsad.core.public_page import is_preview_bot

        if is_preview_bot(ua):
            return True
    except ImportError:
        pass
    return not ua or bool(BOTS.search(ua))


def day(db: Session, when: datetime | None = None) -> str:
    from marsad.core.exports import context

    return (when or utcnow()).astimezone(context(db).tz).strftime("%Y-%m-%d")


def bump(db: Session, scope: str, ref: int, metric: str, n: int = 1) -> None:
    """يزيد العدّاد في جلسة الطلب نفسها (لا جلسة ثانية: SQLite). الخطأ لا يوقف الصفحة."""
    d = day(db)
    row = db.scalar(select(ReachCount).where(ReachCount.day == d, ReachCount.scope == scope, ReachCount.ref == ref,
                                             ReachCount.metric == metric[:24]))
    if row is None:
        try:
            with db.begin_nested():
                db.add(ReachCount(day=d, scope=scope, ref=ref, metric=metric[:24], n=n))
                db.flush()
            return
        except IntegrityError:
            row = db.scalar(select(ReachCount).where(ReachCount.day == d, ReachCount.scope == scope, ReachCount.ref == ref,
                                                     ReachCount.metric == metric[:24]))
            if row is None:
                return
    row.n = (row.n or 0) + n
    db.flush()


def totals(db: Session, scope: str, ref: int | None = None, since: str | None = None, until: str | None = None) -> dict[str, int]:
    q = select(ReachCount.metric, func.sum(ReachCount.n)).where(ReachCount.scope == scope)
    if ref is not None:
        q = q.where(ReachCount.ref == ref)
    if since:
        q = q.where(ReachCount.day >= since)
    if until:
        q = q.where(ReachCount.day <= until)
    return {m: int(n or 0) for m, n in db.execute(q.group_by(ReachCount.metric)).all()}


def month_totals(db: Session, months: int = 6) -> list[dict]:
    """للصفحة العامة «من نحن»: مجموع كل شهر لكل صفحات الأحكام (مشاهدات، ساعدني، لم يساعدني، مشاركات)."""
    since = (utcnow() - timedelta(days=31 * months)).strftime("%Y-%m-01")
    month = func.substr(ReachCount.day, 1, 7).label("month")  # بالاسم: PostgreSQL يرفض تعبيرين بمعاملين مختلفين
    rows = db.execute(select(month, ReachCount.metric, func.sum(ReachCount.n))
                      .where(ReachCount.scope.in_(("verdict", "live", "prebunk")), ReachCount.day >= since)
                      .group_by(month, ReachCount.metric)).all()
    by: dict[str, dict] = {}
    for m, metric, n in rows:
        x = by.setdefault(m, {"month": m, "views": 0, "yes": 0, "no": 0, "shares": 0})
        if metric == "view":
            x["views"] += int(n or 0)
        elif metric == "helpful_yes":
            x["yes"] += int(n or 0)
        elif metric == "helpful_no":
            x["no"] += int(n or 0)
        elif metric.startswith("share_"):
            x["shares"] += int(n or 0)
    return [by[k] for k in sorted(by, reverse=True)]


def base_url(db: Session, fallback: str = "") -> str:
    """عنوان الصفحات العامة كما يضبطه المدير («عنوان الصفحات العامة»)، وإلا عنوان الطلب نفسه."""
    for key in ("public.base_url", "public_pages.base_url"):
        v = get_setting(db, key, "")
        if isinstance(v, dict):
            v = v.get("url") or v.get("base_url") or ""
        if isinstance(v, str) and v.startswith(("http://", "https://")):
            return v.rstrip("/")
    s = get_setting(db, "public_pages", {}) or {}
    for k in ("base_url", "public_base", "address"):
        v = s.get(k) if isinstance(s, dict) else ""
        if isinstance(v, str) and v.startswith(("http://", "https://")):
            return v.rstrip("/")
    try:
        from marsad.deskx import pages

        fn = getattr(pages, "public_base", None) or getattr(pages, "base_url", None)
        if callable(fn):
            v = fn(db)
            if isinstance(v, str) and v.startswith(("http://", "https://")):
                return v.rstrip("/")
    except Exception:  # noqa: BLE001 — الإعداد اختياري؛ يُستعمل عنوان الطلب
        pass
    return (fallback or "").rstrip("/")


def base_is_local(url: str) -> bool:
    from urllib.parse import urlparse

    h = (urlparse(url).hostname or "").lower()
    return not h or h in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or h.endswith(".local") or h.startswith(("10.", "192.168.", "127."))\
        or bool(re.match(r"172\.(1[6-9]|2\d|3[01])\.", h))
