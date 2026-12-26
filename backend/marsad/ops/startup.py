"""مراحل بدء الخادم لغلاف ويندوز (logs/startup.json): ما يحدث الآن ونسبته، ووقت آخر تقدّم.

الغلاف كان يقتل الخادم بعد 120 ثانية دون رد، حتى أثناء نسخة الأمان قبل الترقية أو الترحيل على حاسوب بقرص بطيء،
فلا يكتمل التحديث أبدًا. الآن يقرأ هذا الملف: ما دامت المرحلة تتقدّم (والعملية حية) ينتظر ويعرض نصها على شاشة البدء.
"""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone

_lock = threading.Lock()
_state: dict = {}
_last_write = [0.0]
_beat: list[threading.Thread | None] = [None]
_gen = [0]


def _path():
    from marsad.core.paths import ensure_storage

    return ensure_storage().logs / "startup.json"


def _write(force: bool = False) -> None:
    now = time.monotonic()
    if not force and now - _last_write[0] < 2:
        return
    _last_write[0] = now
    try:
        p = _path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps({**_state, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "pid": os.getpid()},
                                  ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        pass


def phase(name: str, text: str, pct: int | None = None, beat: bool = False) -> None:
    """مرحلة جديدة. beat=True: مرحلة لا يُقاس تقدّمها (ترحيل القاعدة)، فتُكتب نبضة كل خمس ثوانٍ ما دامت."""
    with _lock:
        _gen[0] += 1
        gen = _gen[0]
        _state.clear()
        _state.update(phase=name, text=text, pct=pct, done=0)
        _write(force=True)
    if beat:
        def run(my=gen):
            while _gen[0] == my:
                time.sleep(5)
                with _lock:
                    if _gen[0] == my:
                        _write(force=True)

        t = threading.Thread(target=run, name="startup-beat", daemon=True)
        _beat[0] = t
        t.start()


def tick(n: int = 1) -> None:
    """تقدّم داخل المرحلة (قطعة نُسخت). يُكتب مرة كل ثانيتين على الأكثر."""
    if not _state or _state.get("phase") in (None, "ready"):
        return
    with _lock:
        _state["done"] = int(_state.get("done", 0)) + n
        _write()


LAST = {"startup_s": None}


def _process_started() -> float:
    """وقت بدء العملية نفسها (قبل استيراد المكتبات)، وإلا وقت تحميل هذا الملف."""
    try:
        import psutil

        return psutil.Process().create_time()
    except Exception:  # noqa: BLE001 — تقدير فقط
        return _LOADED


_LOADED = time.time()


def ready() -> None:
    """البدء اكتمل: تُحفظ مدته («بدء البرنامج: 18 ث» في «صحة النظام») فيظهر أي بطء جديد."""
    LAST["startup_s"] = round(max(0.0, time.time() - _process_started()), 1)
    phase("ready", "جاهز")
    with _lock:
        _state["startup_s"] = LAST["startup_s"]
        _write(force=True)


def end(name: str) -> None:
    """انتهت مرحلة لها نبضة (دون أن يكتمل البدء بعد)."""
    if _state.get("phase") == name:
        phase(name + "-done", "")
