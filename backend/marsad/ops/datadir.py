"""حارس مكان مجلد البيانات: قرص ثابت في الجهاز، لا ذاكرة USB ولا مجلد مزامنة سحابية ولا مجلد شبكة.

- مجلد يزامنه OneDrive أو Dropbox أو Google Drive: المزامنة تفسد قاعدة البيانات وهي تعمل، وترفع بيانات التحقيقات
  السرية إلى سحابة طرف ثالث (يخالف «الخصوصية أولًا»).
- ذاكرة USB أو بطاقة SD: يتوقف البرنامج حين تُنزع. (للنسخ الاحتياطي القرص الخارجي هو المطلوب.)
- مجلد على الشبكة: القاعدة لا تعمل عليه بأمان.
"""

from __future__ import annotations

import os
from pathlib import Path

CLOUD_NAMES = ("onedrive", "dropbox", "google drive", "googledrive", "my drive", "icloud drive", "iclouddrive", "box sync", "pcloud")
CLOUD_MARKERS = (".dropbox", ".dropbox.cache", "desktop.ini.gdrive", ".tmp.drivedownload")
DRIVE_REMOVABLE, DRIVE_FIXED, DRIVE_REMOTE = 2, 3, 4


def _drive_type(p: Path) -> int | None:
    if os.name != "nt":
        return None
    try:
        import ctypes

        return int(ctypes.windll.kernel32.GetDriveTypeW(str(Path(p).anchor or p)))  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001 — غير ويندوز أو تعذّر السؤال
        return None


def cloud_reason(p: Path, env=None) -> str:
    env = os.environ if env is None else env
    s = str(p).replace("\\", "/").lower().rstrip("/")
    for k in ("OneDrive", "OneDriveCommercial", "OneDriveConsumer"):
        v = (env.get(k) or "").replace("\\", "/").lower().rstrip("/")
        if v and (s == v or s.startswith(v + "/")):
            return "OneDrive"
    parts = [x.lower() for x in Path(p).parts]
    for name in CLOUD_NAMES:
        if any(x == name or x.startswith(name + " -") or x.startswith(name + " (") for x in parts):
            return name.title()
    cur = Path(p)
    for d in [cur, *cur.parents]:
        if any((d / m).exists() for m in CLOUD_MARKERS):
            return "Dropbox" if (d / ".dropbox").exists() else "مزامنة سحابية"
    return ""


def check(path: str, purpose: str = "data") -> str:
    """رسالة رفض بالعربية، أو "" إن كان المكان مقبولًا. purpose: data | backup."""
    if not path:
        return ""
    from marsad.core.paths import expand_path

    p = expand_path(path)
    cloud = cloud_reason(p)
    if cloud:
        what = "مجلد البيانات" if purpose == "data" else "مجلد النسخ الاحتياطي"
        return (f"هذا المجلد تزامنه {cloud} مع السحابة. لا تضع {what} فيه: المزامنة تفسد قاعدة البيانات وهي تعمل، "
                "وترفع بيانات التحقيقات السرية إلى خادم شركة أخرى. اختر مجلدًا على قرص الجهاز خارج مجلد المزامنة، مثل D:\\Marsad.")
    s = str(p)
    if purpose == "data" and (s.startswith("\\\\") or _drive_type(p) == DRIVE_REMOTE):
        return "هذا مجلد على الشبكة. قاعدة البيانات لا تعمل عليه بأمان: اختر مجلدًا على قرص هذا الجهاز."
    if purpose == "data" and _drive_type(p) == DRIVE_REMOVABLE:
        return ("هذا قرص قابل للنزع (ذاكرة USB أو بطاقة SD). يتوقف البرنامج حين يُنزع: اختر قرصًا ثابتًا في الجهاز. "
                "القرص الخارجي مكانه «النسخ الاحتياطي».")
    return ""
