"""يبني ملف التحديث ‎.marsad-update من مجلد موارد نسخة ويندوز (marsad-server/ وweb/ فقط: ما يتغيّر بين الإصدارات).

    python scripts/make_update.py RESOURCES_DIR OUT_DIR [--notes "ما الجديد"]

- manifest.json: الإصدار (من backend/marsad/VERSION) وبصمة SHA-256 لكل ملف.
- signature.json: توقيع Ed25519 للقائمة، إن وُجد المفتاح الخاص في المتغيّر MARSAD_UPDATE_SIGNING_KEY (base64 لبذرة
  من 32 بايتًا) — يُحفظ في GitHub Secrets فقط، لا في المستودع.
- بجانبه FILE.sha256: البصمة التي تُنشر مع الإصدار ويقارنها المدير في «صحة النظام ← التحديث».
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import zipfile
from datetime import datetime, timezone
from pathlib import Path

PARTS = ("marsad-server", "web")


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def main() -> int:
    import sys

    for stream in (sys.stdout, sys.stderr):  # طرفية ويندوز (cp1252) لا تطبع العربية
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("resources")
    ap.add_argument("out")
    ap.add_argument("--notes", default="")
    a = ap.parse_args()
    res, out = Path(a.resources), Path(a.out)
    version = (Path(__file__).resolve().parents[1] / "backend" / "marsad" / "VERSION").read_text().strip()
    files = {}
    for part in PARTS:
        for f in sorted((res / part).rglob("*")):
            if f.is_file():
                files[f.relative_to(res).as_posix()] = sha(f)
    if not files:
        raise SystemExit(f"لا ملفات في {res}/marsad-server أو {res}/web")
    manifest = {"app": "marsad", "version": version, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "commit": os.environ.get("GITHUB_SHA", "")[:12], "notes": a.notes, "files": files}
    raw = json.dumps(manifest, ensure_ascii=False, indent=1).encode()
    out.mkdir(parents=True, exist_ok=True)
    dest = out / f"Marsad-{version}.marsad-update"
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("manifest.json", raw)
        key = os.environ.get("MARSAD_UPDATE_SIGNING_KEY", "").strip()
        if key:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import (
                Ed25519PrivateKey,
            )

            sk = Ed25519PrivateKey.from_private_bytes(base64.b64decode(key))
            z.writestr("signature.json", json.dumps({"alg": "ed25519", "sig": base64.b64encode(sk.sign(raw)).decode()}))
        for rel in files:
            z.write(res / rel, rel)
    fp = sha(dest)
    (out / (dest.name + ".sha256")).write_text(f"{fp}  {dest.name}\n", encoding="utf-8")
    print(f"{dest} ({dest.stat().st_size // 1024 // 1024} ميغابايت)\nالبصمة: {' '.join(fp[i:i + 4] for i in range(0, 64, 4))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
