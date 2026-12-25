"""رقم الإصدار: مصدر واحد هو الملف marsad/VERSION (يُضمَّن في المُثبِّت وصورة الخادم كما هو).

البناء (GitHub Actions) يكتب بجانبه _build.json فيه الالتزام وتاريخ البناء، ويختم به tauri.conf.json، فيرى
الجميع الرقم نفسه: «صحة النظام»، «؟ ← عن البرنامج»، ملف التشخيص، ملف النقل، وترويسة X-Marsad-Version.
MARSAD_VERSION في البيئة يتقدّم على الملف إن كان رقم إصدار؛ وإن كان بصمة التزام (صورة الخادم) فهو الالتزام.
"""

from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _read(name: str) -> str:
    try:
        return (HERE / name).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


@lru_cache(maxsize=1)
def info() -> dict:
    build = {}
    raw = _read("_build.json")
    if raw:
        try:
            build = json.loads(raw)
        except ValueError:
            build = {}
    env = (os.environ.get("MARSAD_VERSION") or "").strip()
    # صورة الخادم تحمل MARSAD_VERSION = بصمة الالتزام (marsad update يثبّت الصورة بها): التزام لا رقم إصدار
    env_commit = env if re.fullmatch(r"[0-9a-f]{7,40}", env) else ""
    env_ver = env if env and not env_commit and env != "dev" else ""
    ver = env_ver or build.get("version") or _read("VERSION") or "0.0.0"
    commit = (os.environ.get("MARSAD_COMMIT") or env_commit or build.get("commit") or "")[:12]
    return {"version": ver, "commit": commit, "built_at": build.get("built_at", ""),
            "label": f"{ver} ({commit[:7]})" if commit else ver}


def version() -> str:
    return info()["version"]


def parse(v: str) -> tuple[int, ...]:
    """«0.2.10» ← (0, 2, 10). ما ليس رقمًا يُهمل (0.2.0-rc1 ← 0.2.0)."""
    out = []
    for part in (v or "").strip().lstrip("v").split("-")[0].split("."):
        out.append(int(part) if part.isdigit() else 0)
    return tuple(out + [0] * (3 - len(out)))


def newer(a: str, b: str) -> bool:
    """a أحدث من b؟"""
    return parse(a) > parse(b)
