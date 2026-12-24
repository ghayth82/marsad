"""النص النمطي المكرر في المقالات: فقرة «تابعونا على…» أو إخلاء مسؤولية أو توقيع يتكرر في أخبار عن أحداث مختلفة.

إن بقي في البصمة جمع أخبارًا لا علاقة بينها في قصة واحدة أو «حملة منسّقة» واحدة (فحص 24 ديسمبر: عشرة أخبار عن ستة
أحداث صارت قصة واحدة). الجملة نمطية إذا ظهرت في 3 أخبار أو أكثر عناوينها مختلفة (أحداث مختلفة)؛ الأخبار المنسوخة
عن الحدث نفسه عناوينها متقاربة، فتبقى جملها المشتركة دليلًا على النسخ."""

from __future__ import annotations

import re
import time
from collections import defaultdict
from itertools import combinations

from marsad.text import normalize_ar

MIN_ITEMS = 3
MIN_LEN = 30  # جملة قصيرة («حسب المصدر») لا تُعدّ
TITLE_SAME = 0.34  # تشابه كلمات العنوانين: فوقه «الحدث نفسه»
_SPLIT = re.compile(r"(?<=[.!؟?])\s+|\n+")
_cache: dict = {"at": 0.0, "key": None, "set": frozenset()}


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SPLIT.split(text or "") if s.strip()]


def _words(t: str) -> set[str]:
    return {w for w in normalize_ar(t).split() if len(w) > 2}


def _different_events(titles: list[set[str]]) -> bool:
    """أغلب أزواج العناوين غير متقاربة: الجملة نفسها في أخبار عن أحداث مختلفة."""
    titles = [t for t in titles if t]  # منشورات بلا عنوان (حملة على منصة): لا يُعرف أنها أحداث مختلفة، فلا يُحذف شيء
    pairs = list(combinations(titles[:12], 2))
    if len(titles) < MIN_ITEMS or not pairs:
        return False
    far = sum(1 for a, b in pairs if len(a & b) / len(a | b) < TITLE_SAME)
    return far >= 0.7 * len(pairs)


def common(rows: list[tuple[str, str]]) -> frozenset[str]:
    """[(العنوان، النص)] ← الجمل النمطية (موحّدة)."""
    where: dict[str, list[int]] = defaultdict(list)
    for k, (_, text) in enumerate(rows):
        for s in set(normalize_ar(x) for x in sentences(text) if len(x) >= MIN_LEN):
            where[s].append(k)
    out = set()
    for s, ks in where.items():
        if len(ks) >= MIN_ITEMS and _different_events([_words(rows[k][0]) for k in ks]):
            out.add(s)
    return frozenset(out)


def strip(text: str, bp: frozenset[str]) -> str:
    if not bp or not text:
        return text
    kept = [s for s in sentences(text) if normalize_ar(s) not in bp]
    return "\n".join(kept)


def recent(db, window: int = 3000, ttl: float = 300) -> frozenset[str]:
    """الجمل النمطية في آخر 3000 خبر، محفوظة خمس دقائق."""
    from sqlalchemy import func, select

    from marsad.models.monitoring import Item

    now = time.monotonic()
    bind = (id(db.get_bind()), str(db.get_bind().url)) if db is not None else None  # قاعدة أخرى (اختبار آخر): حساب جديد
    if _cache["key"] == bind and now - _cache["at"] < ttl:
        return _cache["set"]  # تُحسب كل خمس دقائق على الأكثر، لا مع كل خبر جديد
    try:
        db.scalar(select(func.max(Item.id)))
    except Exception:  # noqa: BLE001 — قراءة اختيارية؛ دونها تبقى البصمة كما كانت
        return frozenset()
    rows = [(t or "", x or "") for t, x in db.execute(select(Item.title, Item.text).order_by(Item.id.desc()).limit(window)).all()]
    bp = common(rows)
    _cache.update(at=now, key=bind, set=bp)
    return bp
