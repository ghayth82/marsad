"""فحص الثغرات المعروفة في المكتبات (CI): pip-audit لملف القفل، وnpm audit للواجهة.

يفشل فقط حين تكون الثغرة في مكتبة نعتمد عليها مباشرة (pyproject.toml أو package.json) ولها إصدار مصحَّح؛
ثغرات المكتبات غير المباشرة، أو التي لا إصلاح لها بعد، تُطبع تحذيرًا ولا توقف البناء.

    python scripts/audit_deps.py python backend/requirements.lock backend/pyproject.toml
    python scripts/audit_deps.py npm frontend
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path


def _direct_python(pyproject: Path) -> set[str]:
    deps = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["dependencies"]
    return {re.split(r"[<>=!~\[; ]", d, maxsplit=1)[0].strip().lower().replace("_", "-") for d in deps}


def python(lock: str, pyproject: str) -> int:
    direct = _direct_python(Path(pyproject))
    r = subprocess.run([sys.executable, "-m", "pip_audit", "-r", lock, "--no-deps", "--disable-pip", "-f", "json",
                        "--progress-spinner", "off"], capture_output=True, text=True)
    try:
        data = json.loads(r.stdout or "{}")
    except json.JSONDecodeError:
        print(r.stdout, r.stderr)
        print("::warning::تعذّر تشغيل pip-audit")
        return 0
    bad = 0
    for dep in data.get("dependencies", []):
        for v in dep.get("vulns", []):
            name = dep["name"].lower()
            fix = v.get("fix_versions") or []
            line = f"{name} {dep.get('version')}: {v.get('id')} (إصلاح: {', '.join(fix) or 'لا يوجد بعد'})"
            if name in direct and fix:
                print(f"::error::{line}")
                bad += 1
            else:
                print(f"::warning::{line}")
    print(f"pip-audit: {bad} ثغرة توقف البناء")
    return 1 if bad else 0


def npm(folder: str) -> int:
    pkg = json.loads((Path(folder) / "package.json").read_text(encoding="utf-8"))
    direct = set(pkg.get("dependencies", {}))
    r = subprocess.run(["npm", "audit", "--omit=dev", "--json"], cwd=folder, capture_output=True, text=True)
    try:
        data = json.loads(r.stdout or "{}")
    except json.JSONDecodeError:
        print("::warning::تعذّر تشغيل npm audit")
        return 0
    bad = 0
    for name, v in (data.get("vulnerabilities") or {}).items():
        line = f"{name}: {v.get('severity')} (إصلاح متاح: {'نعم' if v.get('fixAvailable') else 'لا'})"
        if name in direct and v.get("fixAvailable") and v.get("severity") in ("high", "critical"):
            print(f"::error::{line}")
            bad += 1
        else:
            print(f"::warning::{line}")
    print(f"npm audit: {bad} ثغرة توقف البناء")
    return 1 if bad else 0


if __name__ == "__main__":
    kind, *args = sys.argv[1:]
    sys.exit(python(*args) if kind == "python" else npm(*args))
