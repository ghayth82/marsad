"""آخر نشاط للصحفي في الواجهة (في الذاكرة فقط): تنتظره الأعمال الثقيلة المجدولة (النسخة الاحتياطية) فلا تبطئ عمله.

الاستطلاع الدوري الذي تفعله الواجهة وحدها (الإشعارات، الحضور، شريط الحالة، لوحة اليوم) لا يُعدّ نشاطًا.
على الخادم يعمل العامل في عملية أخرى فلا يرى هذا النشاط: يُعدّ الجهاز هادئًا دائمًا (النسخ هناك ليلًا)."""

from __future__ import annotations

import time

POLL_PREFIXES = ("/api/presence", "/api/dashboard", "/api/ops/status", "/api/me/notifications", "/api/health",
                 "/api/startup", "/api/net")
_LAST = {"at": None}


def is_poll(path: str) -> bool:
    return path.startswith(POLL_PREFIXES)


def touch(path: str = "", now: float | None = None) -> None:
    if path and is_poll(path):
        return
    _LAST["at"] = time.monotonic() if now is None else now


def idle_seconds(now: float | None = None) -> float:
    """منذ كم ثانية لم يطلب أحد شيئًا من الواجهة (لا نشاط أبدًا = هادئ تمامًا)."""
    at = _LAST["at"]
    if at is None:
        return float("inf")
    return (time.monotonic() if now is None else now) - at
