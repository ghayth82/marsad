"""المواسم والتصنيف الشهري من الذاكرة القصيرة (analytics.cache): الصفحة الرئيسية لا تنتظر حساب المواسم في كل فتح.

المفتاح: اليوم المحلي، وبصمة البيانات (أي خبر أو شائعة أو حكم جديد يبطلها فورًا)، وبصمة قواعد المواسم (تعديل
قاعدة يبطلها). المدة 5 دقائق حد أعلى لما لا تلتقطه البصمة."""

from __future__ import annotations

import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session


def rules_fp(db: Session) -> str:
    from marsad.models.observatory import SeasonRule

    rows = db.execute(select(SeasonRule.id, SeasonRule.name, SeasonRule.active, SeasonRule.window, SeasonRule.topics,
                             SeasonRule.keywords).order_by(SeasonRule.id)).all()
    return hashlib.sha1(json.dumps([list(r) for r in rows], ensure_ascii=False, default=str, sort_keys=True).encode()).hexdigest()


def _key(db: Session, name: str, *extra) -> tuple:
    from marsad.analytics.core import data_version
    from marsad.observatory.seasons import _local_today

    return (name, _local_today(db).isoformat(), data_version(db), rules_fp(db), *extra)


def get(db: Session, name: str, compute, *extra):
    from marsad.analytics import cache

    val, _at, _hit = cache.get(db, _key(db, name, *extra), compute)
    return val
