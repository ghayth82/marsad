"""عمليات llama-server التي يشغّلها البرنامج (نموذج الدردشة ونموذج المعنى): تُسجَّل في logs/llama.pid، ويُوقف عند البدء
ما بقي منها من تشغيل سابق، ويُفرَّغ النموذج من الذاكرة بعد ربع ساعة دون طلبات.

على ويندوز يقتل الغلاف الخادم الداخلي بـ TerminateProcess عند الخروج أو إعادة التشغيل، فلا يعمل atexit ويبقى
llama-server محمّلًا (5–6 غيغابايت لنموذج 7B)؛ وبعد إعادة التشغيل تُحمَّل نسخة ثانية فيبطؤ الجهاز كله.
الغلاف يضع عملياته في Job Object يقتلها معه (main.rs)، وهذا الملف هو الضمان الثاني."""

from __future__ import annotations

import json
import logging
import os
import threading
import time

log = logging.getLogger("marsad.llama")
_lock = threading.Lock()
IDLE_MIN_DEFAULT = 15
LOW_SPEC_CONTEXT = 8192


def _file():
    from marsad.core.paths import ensure_storage

    return ensure_storage().logs / "llama.pid"


def _read() -> dict:
    try:
        v = json.loads(_file().read_text(encoding="utf-8"))
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(v: dict) -> None:
    try:
        p = _file()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(v), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        pass


def register(pid: int, kind: str) -> None:
    with _lock:
        v = _read()
        v[str(pid)] = {"kind": kind, "at": time.time(), "owner": os.getpid()}
        _write(v)


def unregister(pid: int | None) -> None:
    if not pid:
        return
    with _lock:
        v = _read()
        if v.pop(str(pid), None) is not None:
            _write(v)


def reap_stale() -> int:
    """عند البدء: كل llama-server سجّله تشغيل سابق (عملية أخرى غير هذه) ولا يزال يعمل يُوقف. يُرجع عددها."""
    v = _read()
    if not v:
        return 0
    n = 0
    try:
        import psutil
    except ImportError:  # psutil مضمّن في نسخة الجهاز؛ دونه لا نقتل شيئًا بالرقم وحده
        _write({})
        return 0
    for pid_s, meta in list(v.items()):
        if meta.get("owner") == os.getpid():
            continue
        try:
            p = psutil.Process(int(pid_s))
            if "llama" in (p.name() or "").lower():  # الرقم أُعيد استعماله لبرنامج آخر؟ لا يُمس
                p.kill()
                n += 1
        except (psutil.Error, ValueError):
            pass
        v.pop(pid_s, None)
    _write(v)
    if n:
        log.warning("أُوقف %d من llama-server بقيت من تشغيل سابق", n)
    return n


def context_cap() -> int:
    """حد السياق: 16384، و8192 على «الجهاز المتواضع» (ذاكرة KV أقل)."""
    return LOW_SPEC_CONTEXT if os.environ.get("MARSAD_LOW_SPEC") == "1" else 16384


def idle_seconds() -> float:
    """بعد كم ثانية دون طلبات يُفرَّغ النموذج (MARSAD_LLAMA_IDLE_MIN، والصفر يوقف التفريغ)."""
    try:
        m = float(os.environ.get("MARSAD_LLAMA_IDLE_MIN", IDLE_MIN_DEFAULT))
    except ValueError:
        m = IDLE_MIN_DEFAULT
    return max(0.0, m * 60)


class IdleReaper:
    """خيط واحد لكل مشغّل: كل دقيقة، إن مرّ على آخر طلب أكثر من idle_seconds يُوقف النموذج (يُحمَّل من جديد عند الطلب)."""

    def __init__(self, runner, every: float = 60.0):
        self.runner, self.every = runner, every
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.thread = threading.Thread(target=self._loop, name="llama-idle", daemon=True)
        self.thread.start()

    def check(self, now: float | None = None) -> bool:
        limit = idle_seconds()
        r = self.runner
        if not limit or r.proc is None or r.proc.poll() is not None:
            return False
        if (now or time.monotonic()) - r.last_used < limit:
            return False
        if not r.lock.acquire(blocking=False):  # يُحمَّل أو يُبدَّل الآن
            return False
        try:
            log.info("لا طلبات منذ %d دقيقة: يُفرَّغ النموذج المحلي من الذاكرة", int(limit // 60))
            r.stop()
        finally:
            r.lock.release()
        return True

    def _loop(self) -> None:
        while True:
            time.sleep(self.every)
            try:
                self.check()
            except Exception:  # noqa: BLE001 — المراقب لا يوقف البرنامج
                log.debug("idle check", exc_info=True)
