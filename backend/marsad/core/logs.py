"""سجلات التشغيل: ملفات بحد أعلى (10 ميغابايت × 5) في مجلد «logs»، دون أرقام هواتف ولا عناوين بريد.

السجل قد يحمل نص خطأ فيه رابط أو جملة من شائعة أو رقم مرسل؛ الأرقام والبريد تُستبدل قبل الكتابة، ولا يكبر الملف
بلا حد على جهاز الصحفي. «نزّل ملف التشخيص» (صحة النظام) يجمع آخر 2 ميغابايت من كل سجل بعد التنقية نفسها.
"""

from __future__ import annotations

import logging
import logging.handlers
import re
from pathlib import Path

MAX_BYTES = 10 * 1024 * 1024
BACKUPS = 5
FILE = "marsad.log"

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# رقم هاتف: ما يشبه الهاتف فقط — يبدأ بـ + أو 00 أو 0 (رقم محلي)، أو 7 بتسعة أرقام (جوال أردني دون الصفر)،
# من 9 إلى 15 رقمًا (مع مسافات أو شرطات بينها). لا تُمسح الأوقات (1735123456) ولا أرقام المهام ولا «مفتاح=رقم».
_PHONE = re.compile(r"(?<![A-Za-z0-9_/:.=])\+?\d[\d \-]{6,}\d(?![A-Za-z0-9_/])")  # «و0791…» العربية لا تحميه


def _phone_like(s: str) -> bool:
    digits = "".join(c for c in s if c.isdigit())
    if not 9 <= len(digits) <= 15:
        return False
    st = s.lstrip()
    if st.startswith("+") or digits.startswith("00") or (digits.startswith("0") and len(digits) >= 9):
        return True
    return len(digits) == 9 and digits[0] == "7" and digits[1] in "789"


def scrub(text: str) -> str:
    if not text:
        return text
    t = _EMAIL.sub("[بريد]", text)
    return _PHONE.sub(lambda m: "[رقم]" if _phone_like(m.group(0)) else m.group(0), t)


class ScrubFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:  # noqa: BLE001 — سجل بصيغة خاطئة: يُكتب كما هو
            return True
        clean = scrub(msg)
        if clean != msg:
            record.msg, record.args = clean, None
        if record.exc_info and not record.exc_text:
            record.exc_text = scrub(logging.Formatter().formatException(record.exc_info))
        elif record.exc_text:
            record.exc_text = scrub(record.exc_text)
        return True


def setup(logs_dir: Path | None = None, level: int = logging.INFO) -> logging.Handler:
    """سجل البرنامج: ملف دوّار في logs_dir (الجهاز)، أو المخرج القياسي (الخادم: docker logs)، والتنقية في الحالتين."""
    root = logging.getLogger()
    for h in list(root.handlers):
        if getattr(h, "_marsad", False):
            root.removeHandler(h)
    if logs_dir is not None:
        logs_dir.mkdir(parents=True, exist_ok=True)
        h: logging.Handler = logging.handlers.RotatingFileHandler(logs_dir / FILE, maxBytes=MAX_BYTES, backupCount=BACKUPS,
                                                                  encoding="utf-8")
    else:
        h = logging.StreamHandler()
    h._marsad = True  # type: ignore[attr-defined]
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    h.addFilter(ScrubFilter())
    root.addHandler(h)
    root.setLevel(level)
    return h


def tail(path: Path, limit: int = 2 * 1024 * 1024) -> str:
    """آخر limit بايت من الملف نصًا، بعد التنقية."""
    try:
        size = path.stat().st_size
        with open(path, "rb") as f:
            if size > limit:
                f.seek(size - limit)
            data = f.read()
    except OSError:
        return ""
    return scrub(data.decode("utf-8", errors="replace"))


def diagnostics(health: dict) -> bytes:
    """ملف التشخيص (zip): آخر 2 ميغابايت من كل سجل، والإصدار، وصفحة «صحة النظام» نفسها. لا صفوف بيانات."""
    import io
    import json
    import platform
    import zipfile
    from datetime import datetime, timezone

    from marsad.core.paths import ensure_storage

    logs = ensure_storage().logs
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        info = {"created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "python": platform.python_version(),
                "system": f"{platform.system()} {platform.release()}", "health": health}
        from marsad.version import info as _ver

        info["version"] = _ver()  # الرقم والالتزام وتاريخ البناء (marsad/VERSION)
        z.writestr("health.json", json.dumps(info, ensure_ascii=False, indent=1, default=str))
        if logs.is_dir():
            for p in sorted(logs.glob("*.log")):
                z.writestr(f"logs/{p.name}", tail(p))
    return buf.getvalue()
