"""الجهاز نفسه: ذاكرة البرنامج كله (لا عملية بايثون وحدها)، نوع القرص، المدة منذ البدء، وآخر إطفاء غير سليم،
و«جهاز متواضع» (ذاكرة أقل من 12 غيغابايت أو قرص HDD) الذي يخفف البرنامج نفسه عليه.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

STARTED_AT = time.time()
LOW_RAM = 12 * 1024 ** 3
# عمليات البرنامج على الجهاز: الخادم الداخلي، القاعدة، محرك البحث، المحرك المحلي، نافذة البرنامج
APP_PROCS = ("marsad-server", "postgres", "meilisearch", "llama-server", "marsad", "msedgewebview2")


def app_memory() -> dict:
    """مجموع ذاكرة عمليات البرنامج (RSS) والذاكرة الكلية: «البرنامج كله يستهلك 1.1 غيغابايت من 8»."""
    try:
        import psutil
    except ImportError:
        return {"bytes": None, "total": None, "by": {}}
    me = psutil.Process()
    total = psutil.virtual_memory().total
    by: dict[str, int] = {}
    roots = {str(Path(p)).lower() for p in (os.environ.get("MARSAD_HOME", ""), os.environ.get("MARSAD_STATIC_DIR", "")) if p}
    for p in psutil.process_iter(["name", "exe", "memory_info", "pid"]):
        try:
            name = (p.info.get("name") or "").lower().removesuffix(".exe")
            mine = p.info["pid"] == me.pid
            ours = name in APP_PROCS and (name != "msedgewebview2" or os.name == "nt")
            exe = (p.info.get("exe") or "").lower()
            if not mine and not ours and not any(r and exe.startswith(r) for r in roots):
                continue
            if name in ("postgres",) and os.environ.get("MARSAD_MODE") == "server":
                continue  # الخادم: القاعدة في حاوية أخرى
            by[name or "?"] = by.get(name or "?", 0) + int(p.info["memory_info"].rss)
        except (psutil.Error, AttributeError, KeyError):
            continue
    return {"bytes": sum(by.values()) or None, "total": total, "by": by}


_KIND: dict[str, tuple[float, str]] = {}


def disk_kind(path: Path) -> str:
    key = str(path)
    hit = _KIND.get(key)
    if hit and time.monotonic() - hit[0] < 3600:
        return hit[1]
    k = _disk_kind(path)
    _KIND[key] = (time.monotonic(), k)
    return k


def _disk_kind(path: Path) -> str:
    """ssd | hdd | unknown. ويندوز: نوع القرص الفعلي الذي عليه المجلد؛ لينكس: /sys/block/*/queue/rotational."""
    try:
        if os.name == "nt":
            import subprocess

            letter = str(Path(path).resolve().anchor)[:1]
            ps = (f"$d=(Get-Partition -DriveLetter {letter} -ErrorAction Stop).DiskNumber;"
                  "(Get-PhysicalDisk | Where-Object {$_.DeviceId -eq \"$d\"}).MediaType")
            out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True,
                                 timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip().lower()
            return "ssd" if "ssd" in out else "hdd" if "hdd" in out else "unknown"
        import psutil

        dev = ""
        best = ""
        for part in psutil.disk_partitions(all=False):
            if str(Path(path).resolve()).startswith(part.mountpoint) and len(part.mountpoint) >= len(best):
                best, dev = part.mountpoint, part.device
        name = Path(dev).name.rstrip("0123456789")
        if name.startswith("nvme"):
            return "ssd"
        f = Path(f"/sys/block/{name}/queue/rotational")
        if f.exists():
            return "hdd" if f.read_text().strip() == "1" else "ssd"
    except Exception:  # noqa: BLE001 — معلومة تشخيص
        pass
    return "unknown"


def profile(data_root: Path) -> dict:
    """هل الجهاز متواضع؟ يُحسب مرة عند البدء (marsad-server prepare) ويقرؤه غلاف ويندوز."""
    try:
        import psutil

        ram = psutil.virtual_memory().total
    except Exception:  # noqa: BLE001
        ram = None
    kind = disk_kind(data_root)
    low = bool((ram and ram < LOW_RAM) or kind == "hdd")
    return {"ram_total": ram, "disk": kind, "low": low}


def unclean_shutdown(logs: Path) -> str | None:
    """آخر إطفاء غير سليم (انقطاع الكهرباء): سطر PostgreSQL «database system was interrupted» في سجله."""
    f = logs / "postgres.log"
    try:
        size = f.stat().st_size
        with open(f, "rb") as h:
            h.seek(max(0, size - 512 * 1024))
            text = h.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    hits = [ln for ln in text.splitlines() if "was interrupted" in ln or "not properly shut down" in ln]
    return hits[-1][:40].strip() if hits else None


def crashes(logs: Path) -> dict:
    try:
        return json.loads((logs / "crashes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def startup_state(logs: Path) -> dict:
    try:
        return json.loads((logs / "startup.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def summary(paths) -> dict:
    import shutil

    disks = []
    for label, p in (("البيانات", paths.root), ("النسخ الاحتياطي", paths.backups)):
        try:
            free = shutil.disk_usage(p).free
        except OSError:
            free = None
        disks.append({"label": label, "path": str(p), "free": free, "kind": disk_kind(p)})
    return {"app_memory": app_memory(), "uptime_s": int(time.time() - STARTED_AT), "disks": disks,
            "unclean_shutdown": unclean_shutdown(paths.logs), "crashes": crashes(paths.logs), "startup_s": _startup_s()}


def _startup_s() -> float | None:
    from marsad.ops import startup

    return startup.LAST["startup_s"]
