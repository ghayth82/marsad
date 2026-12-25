"""أدوات مشتركة لوحدات إدارة غرفة الأخبار."""

from __future__ import annotations

import re
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.models import User

MANAGE = {"users.manage", "system.manage"}
VIEW = MANAGE | {"verdicts.approve", "stats.team"}
_AR = re.compile(r"[\u0600-\u06FF]")
_LAT = re.compile(r"[A-Za-z]")


class NewsroomError(ValueError):
    """رسالة تُعرض للمستخدم كما هي."""


def lang_of_text(text: str) -> str:
    """العربية أو الإنجليزية من الحروف: يكفي للتمييز بين مكتب عربي وآخر إنجليزي."""
    a, b = len(_AR.findall(text or "")), len(_LAT.findall(text or ""))
    return "en" if b > a * 2 and b >= 8 else "ar"


def claim_lang(c) -> str:
    """لغة الشائعة: ما حدده المحرّر (أو فريق ClaimReview في claim.lang) وإلا من حروف النص."""
    for v in (getattr(c, "lang", None), (c.meta or {}).get("lang")):
        if v in ("ar", "en"):
            return v
    return lang_of_text(c.text)


def names(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: (u.full_name or u.email) for u in db.scalars(select(User).where(User.id.in_(ids)))}


def tz(db: Session):
    from marsad.core.exports import context

    return context(db).tz


def iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def aware(d: datetime | None) -> datetime | None:
    from zoneinfo import ZoneInfo

    if d is None:
        return None
    return d if d.tzinfo else d.replace(tzinfo=ZoneInfo("UTC"))
