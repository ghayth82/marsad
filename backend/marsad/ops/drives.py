"""الأقراص الخارجية للنسخ الاحتياطي: تُعرف بعلامة عليها لا بحرفها، ويُنسخ إليها حين تُوصل.

ذاكرة USB التي كانت «E:» قد تعود «F:». حين تنجح نسخة إلى قرص نكتب عليه ملف علامة صغيرًا في مجلد النسخ
(marsad-backup-id.json) فيه رقم الباقة؛ وحين لا يوجد المكان المحفوظ نبحث عن العلامة في الأقراص الموصولة الآن
بالمسار النسبي نفسه، فإن وُجدت تُنسخ الباقة إليها وحدها.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

log = logging.getLogger("marsad.drives")

DRIVE_MARKER = "marsad-backup-id.json"
FAT_TYPES = {"fat", "fat32", "vfat", "msdos", "fat16"}
FAT_LIMIT = 4 * 1024 ** 3 - 1


def _parts() -> list:
    try:
        import psutil

        return list(psutil.disk_partitions(all=False))
    except Exception:  # noqa: BLE001 — منصة لا يعرفها psutil
        return []


def _under(p: str, mp: str) -> bool:
    if os.name == "nt":
        p, mp = p.lower(), mp.lower()
    base = mp if mp.endswith(("/", "\\")) else mp + os.sep
    return p == mp.rstrip("/\\") or p == mp or p.startswith(base)


def mount_of(path: Path) -> dict:
    """القرص الذي عليه المسار: نقطة الربط، نوع نظام الملفات، وهل هو قابل للنزع."""
    p = str(Path(path).resolve() if Path(path).exists() else Path(path))
    best = None
    for part in _parts():
        if _under(p, part.mountpoint) and (best is None or len(part.mountpoint) > len(best.mountpoint)):
            best = part
    if best is None:
        anchor = Path(p).anchor or "/"
        return {"mount": anchor, "fstype": "", "removable": False}
    opts = (best.opts or "").lower()
    removable = "removable" in opts or best.mountpoint.startswith(("/media/", "/run/media/", "/Volumes/"))
    return {"mount": best.mountpoint, "fstype": (best.fstype or "").lower(), "removable": removable}


def rel_to_mount(path: Path, mount: str) -> str:
    try:
        return str(Path(path).relative_to(Path(mount)))
    except ValueError:
        return str(Path(path).relative_to(Path(path).anchor)) if Path(path).anchor else str(path)


def write_marker(folder: Path, pkg: dict) -> None:
    """علامة القرص: كل الباقات التي تنسخ إلى هذا المجلد."""
    m = folder / DRIVE_MARKER
    try:
        cur = json.loads(m.read_text(encoding="utf-8")) if m.exists() else {}
    except (OSError, ValueError):
        cur = {}
    pk = dict(cur.get("packages") or {})
    pk[pkg["id"]] = pkg.get("name", "")
    try:
        folder.mkdir(parents=True, exist_ok=True)
        m.write_text(json.dumps({"app": "marsad", "packages": pk}, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        log.info("تعذّرت كتابة علامة القرص: %s", e)


def has_marker(folder: Path, pid: str) -> bool:
    try:
        d = json.loads((folder / DRIVE_MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return pid in (d.get("packages") or {})


def target_info(dest_dir: Path) -> dict:
    mi = mount_of(dest_dir)
    return {"target_mount": mi["mount"], "target_rel": rel_to_mount(dest_dir, mi["mount"]), "target_fs": mi["fstype"],
            "target_removable": mi["removable"]}


def locate(pkg: dict, root_name: str) -> str | None:
    """قرص موصول عليه علامة الباقة بالمسار النسبي نفسه ← المكان الجديد (dest)، أو None."""
    rel = pkg.get("target_rel")
    if not rel:
        return None
    for part in _parts():
        cand = Path(part.mountpoint) / rel
        if has_marker(cand, pkg["id"]):
            # dest هو المكان الذي اختاره المدير؛ مجلد النسخ (ROOT_NAME) تحته
            return str(cand.parent if cand.name == root_name else cand)
    return None


def fat_risk(dest_dir: Path, expected_bytes: int | None) -> bool:
    """قرص FAT32 لا يقبل ملفًا أكبر من 4 غيغابايت."""
    if not expected_bytes or expected_bytes < FAT_LIMIT * 0.9:
        return False
    return mount_of(dest_dir)["fstype"] in FAT_TYPES


def same_disk(a: Path, b: Path) -> bool:
    return mount_of(a)["mount"] == mount_of(b)["mount"]
