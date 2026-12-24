"""ذاكرة قصيرة لنتائج الحساب الثقيل (الإحصاءات، الرادار).

المفتاح: اسم الحساب ومعاملاته وقاعدة البيانات و«بصمة» البيانات (أعلى المعرّفات وعدد الأحكام المعتمدة...)،
فأي خبر أو ادّعاء أو حكم جديد يُبطل النتيجة فورًا، والمدة (5 دقائق افتراضيًا) حد أعلى لما لا تلتقطه البصمة.
في عملية الخادم نفسها؛ لا Redis.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

TTL = 300.0
MAX_ENTRIES = 64

_lock = threading.Lock()
_store: OrderedDict[tuple, tuple[float, Any, Any]] = OrderedDict()  # key → (وقت الحساب، المحرك، القيمة)
_busy: dict[tuple, threading.Lock] = {}


def clear() -> None:
    with _lock:
        _store.clear()


def _bind(db: Session):
    return db.get_bind()


def fingerprint(db: Session, *exprs) -> tuple:
    """قيم رخيصة تتغير حين تتغير البيانات (أعلى معرّف، عدد صغير) في استعلام واحد."""
    return tuple(db.execute(select(*exprs)).one()) if exprs else ()


def get(db: Session, key: tuple, compute: Callable[[], Any], ttl: float = TTL, fresh: bool = False) -> tuple[Any, float, bool]:
    """يعيد (القيمة، وقت حسابها، هل جاءت من الذاكرة). حسابان متزامنان للمفتاح نفسه: الثاني ينتظر الأول."""
    bind = _bind(db)
    full = (id(bind), *key)
    now = time.time()
    if not fresh:
        with _lock:
            hit = _store.get(full)
            if hit and hit[1] is bind and now - hit[0] < ttl:
                _store.move_to_end(full)
                return hit[2], hit[0], True
    with _lock:
        lk = _busy.setdefault(full, threading.Lock())
    with lk:
        if not fresh:
            with _lock:
                hit = _store.get(full)
                if hit and hit[1] is bind and time.time() - hit[0] < ttl:
                    return hit[2], hit[0], True
        val = compute()
        at = time.time()
        with _lock:
            _store[full] = (at, bind, val)  # المحرك محفوظ مع القيمة: فلا يُعاد استخدام معرّفه لقاعدة أخرى
            _store.move_to_end(full)
            while len(_store) > MAX_ENTRIES:
                _store.popitem(last=False)
            _busy.pop(full, None)
    return val, at, False
