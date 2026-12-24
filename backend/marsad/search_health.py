"""صحة فهرس البحث: هل في Meilisearch كل ما في القاعدة؟

إن تعطّل Meilisearch أثناء الرصد تبقى المواد خارج البحث بصمت. هنا:
- counts(): عدد الوثائق في كل فهرس مقابل عددها في القاعدة (لصفحة «صحة النظام»).
- reconcile(): كل ليلة (وبزر «أعد بناء الفهرس»): فهرس ينقصه شيء يُعاد بناؤه من القاعدة، وتُحفظ النتيجة.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

log = logging.getLogger(__name__)
SETTING = "search.health"
LABELS = {"items": "الأخبار", "claims": "الشائعات", "entities": "الأشخاص والجهات", "stories": "القصص"}


def _models():
    from marsad.models.analysis import Entity, Story
    from marsad.models.claims import Claim
    from marsad.models.monitoring import Item

    return {"items": Item, "claims": Claim, "entities": Entity, "stories": Story}


def index_count(kind: str) -> int | None:
    """عدد الوثائق في الفهرس، أو None إن تعذّر الوصول إلى Meilisearch."""
    from marsad.search import _meili

    m = _meili()
    if not m:
        return None
    base, h = m
    try:
        r = httpx.get(f"{base}/indexes/{kind}/stats", headers=h, timeout=5)
        if r.status_code == 404:
            return 0
        r.raise_for_status()
        return int(r.json().get("numberOfDocuments") or 0)
    except (httpx.HTTPError, ValueError):
        return None


def counts(db: Session) -> dict:
    """{available, reachable, kinds: [{kind, label, db, index, lag}], last}"""
    from marsad.rbac.service import get_setting
    from marsad.search import available

    out = {"available": available(), "reachable": None, "kinds": [], "last": get_setting(db, SETTING, None)}
    if not out["available"]:
        return out
    reachable = True
    for kind, model in _models().items():
        n_db = db.scalar(select(func.count()).select_from(model)) or 0
        n_ix = index_count(kind)
        if n_ix is None:
            reachable = False
        out["kinds"].append({"kind": kind, "label": LABELS[kind], "db": n_db, "index": n_ix,
                             "lag": max(0, n_db - n_ix) if n_ix is not None else None})
    out["reachable"] = reachable
    return out


def _save(db: Session, value: dict) -> None:
    """حالة تشغيل لا تغيير إعداد: تُكتب دون سجل العمليات."""
    from marsad.models import SystemSetting

    row = db.get(SystemSetting, SETTING)
    if row is None:
        db.add(SystemSetting(key=SETTING, value=value))
    else:
        row.value = value
    db.commit()


def reconcile(db: Session, force: bool = False) -> dict:
    """يعيد بناء كل فهرس ينقصه شيء (أو كلها مع force). يحفظ الوقت والنتيجة. لا يفعل شيئًا دون Meilisearch."""
    from marsad.search import _ready, available, rebuild

    if not available():
        return {"skipped": "لا يعمل Meilisearch: البحث من قاعدة البيانات، ولا فهرس يُوفَّق"}
    before = counts(db)
    if before["reachable"] is False:
        res = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "ok": False,
               "message": "تعذّر الوصول إلى Meilisearch"}
        _save(db, res)
        return res
    todo = [k["kind"] for k in before["kinds"] if force or (k["lag"] or 0) > 0]
    rebuilt = {}
    if todo:
        for k in todo:
            _ready.discard(k)
        rebuilt = rebuild(db, todo)
    res = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "ok": True, "rebuilt": rebuilt,
           "lag_before": {k["kind"]: k["lag"] for k in before["kinds"]}}
    _save(db, res)
    if todo:
        log.info("توفيق فهرس البحث: أُعيد بناء %s", rebuilt)
    return res
