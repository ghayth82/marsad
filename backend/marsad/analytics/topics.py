"""تصنيف موضوع الادّعاء أو المادة بكلمات مفتاحية ثابتة، والمحافظات الأردنية.

التصنيف قواعد شفافة لا محرك: الصحفي يرى لماذا صُنّف الادّعاء، ووسوم الادّعاء اليدوية تسبق التصنيف الآلي.
"""

from __future__ import annotations

import re

from marsad.text import normalize_ar

# الموضوعات هي قائمة بطاقة الشائعة نفسها (observatory/places.py)، فتتفق البطاقة والإحصاءات والخريطة والنشرة (24 ديسمبر)
from marsad.observatory.places import LEGACY_TOPICS, TOPIC_WORDS  # noqa: E402

TOPICS: dict[str, list[str]] = {k: list(v) for k, v in TOPIC_WORDS.items()}
OTHER = "أخرى"

GOVERNORATES: dict[str, list[str]] = {
    "العاصمة": ["عمان", "العاصمه"],
    "إربد": ["اربد"],
    "الزرقاء": ["الزرقاء", "الزرقا"],
    "البلقاء": ["البلقاء", "السلط"],
    "مادبا": ["مادبا"],
    "الكرك": ["الكرك"],
    "الطفيلة": ["الطفيله"],
    "معان": ["معان"],
    "العقبة": ["العقبه"],
    "المفرق": ["المفرق"],
    "جرش": ["جرش"],
    "عجلون": ["عجلون"],
}

_N_TOPICS = {k: [normalize_ar(w) for w in ws] for k, ws in TOPICS.items()}
_N_GOV = {k: [normalize_ar(w) for w in ws] for k, ws in GOVERNORATES.items()}
_PRE = r"(?:^|\s)(?:و|ب|ل|ف)?(?:ال)?"
_RX: dict[str, re.Pattern] = {}


def _rx(word: str) -> re.Pattern:
    p = _RX.get(word)
    if p is None:
        p = _RX[word] = re.compile(rf"{_PRE}{re.escape(word)}(?:\s|$)")
    return p


def _has(norm: str, word: str) -> bool:
    # كلمة كاملة مع السوابق الشائعة (و، ب، ل، ال). فحص الوجود أولًا يتجنب التعبير النمطي لأغلب الكلمات الغائبة
    return word in norm and _rx(word).search(norm) is not None


def canonical(topic: str | None) -> str | None:
    """اسم موضوع قديم أو موحّد ← الاسم الموحّد (للفلاتر والروابط المحفوظة قبل التوحيد)."""
    if not topic:
        return topic
    t = topic.strip()
    return t if t in TOPICS or t == OTHER else LEGACY_TOPICS.get(t, t)


def topic_of(text: str, tags: list[str] | None = None) -> str:
    """موضوع النص: وسم يدوي من القائمة (أو اسم قديم لها) يسبق، ثم الاقتراح الآلي نفسه الذي تعرضه البطاقة."""
    for t in tags or []:
        c = canonical(t)
        if c in TOPICS:
            return c
    from marsad.observatory.places import suggest

    return suggest(text or "")["topic"] or OTHER


def claim_topic(db, cid: int, text: str, tags: list[str] | None = None) -> str:
    """موضوع الشائعة كما في بطاقتها: ما اختاره الصحفي في «المكان والموضوع» إن حُفظ، وإلا الاقتراح الآلي."""
    from marsad.models.observatory import ClaimPlace

    p = db.get(ClaimPlace, cid)
    if p is not None and p.topic:
        return p.topic
    return topic_of(text, tags)


# اسم المحافظة في البطاقة ← اسمها في الإحصاءات والخريطة
_CARD_TO_STATS = {"عمّان": "العاصمة"}


def governorates_in(norm: str) -> list[str]:
    """المحافظات في النص بكاشف واحد لكل الشاشات (observatory/places.governorates): «سلطنة عمان» ليست العاصمة،
    و«معانٍ كثيرة» ليست معان."""
    from marsad.observatory.places import governorates

    return [_CARD_TO_STATS.get(g, g) for g in governorates(norm)]
