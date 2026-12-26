"""يحوّل بيانات models.dev (ملفات TOML لكل مزوّد ونموذج) إلى قائمة أسعار صغيرة يحملها البرنامج معه:
backend/marsad/engines/model_catalog.json.gz

مصدر البيانات: https://github.com/sst/models.dev (رخصة MIT، © 2025 models.dev). نأخذ منه المزوّدين الذين يعمل معهم
البرنامج فقط، والنماذج النصية فقط، والحقول التي نحتاجها: الاسم، سعر المدخل والمخرج لكل مليون رمز، حد السياق وحد المخرج،
تاريخ المعرفة والإصدار، وأنواع المدخل والمخرج.

الاستعمال (على جهاز فيه إنترنت):
    git clone --depth 1 https://github.com/sst/models.dev /tmp/md
    python scripts/update_model_catalog.py /tmp/md

لا يتصل السكربت بالإنترنت بنفسه: يقرأ النسخة المنسوخة فقط.
"""

from __future__ import annotations

import gzip
import json
import subprocess
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "backend" / "marsad" / "engines" / "model_catalog.json.gz"

# مزوّد models.dev ← ما يعرضه البرنامج. المتوافقة مع OpenAI يُطابقها البرنامج بعنوان المزوّد (host).
PROVIDERS = {
    "anthropic": {"hosts": ["api.anthropic.com"]},
    "openai": {"hosts": ["api.openai.com"]},
    "google": {"hosts": ["generativelanguage.googleapis.com"]},
    "openrouter": {"hosts": ["openrouter.ai"]},
    "groq": {"hosts": ["api.groq.com"]},
    "mistral": {"hosts": ["api.mistral.ai"]},
    "deepseek": {"hosts": ["api.deepseek.com"]},
    "togetherai": {"hosts": ["api.together.xyz", "api.together.ai"]},
}


def _load(p: Path) -> dict:
    with p.open("rb") as f:
        return tomllib.load(f)


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _price(cost: dict, side: str) -> float | None:
    """schema 2: cost.text.input.price؛ schema 1: cost.input."""
    t = (cost.get("text") or {}).get(side)
    if isinstance(t, dict) and isinstance(t.get("price"), (int, float)):
        return float(t["price"])
    v = cost.get(side)
    return float(v) if isinstance(v, (int, float)) else None


def _kinds(mods: list) -> list[str]:
    return sorted({str(m).split("/")[0] for m in mods or []})


# نماذج لا تصلح لمهام النص (تضمين، صوت، صور...) كما في providers._NOT_CHAT
NOT_CHAT = ("embed", "tts", "whisper", "dall-e", "moderation", "image", "audio", "realtime", "transcribe", "imagen",
            "veo", "live", "search-api")


def model_row(root: Path, provider: str, path: Path, mid: str) -> dict | None:
    if any(x in mid.lower() for x in NOT_CHAT):
        return None
    d = _load(path)
    if d.get("base_model"):
        base = root / "models" / f"{d['base_model']}.toml"
        if base.exists():
            d = _merge(_load(base), d)
    mods = d.get("modalities") or {}
    out_kinds = _kinds(mods.get("output") or ["text"])
    if out_kinds != ["text"]:
        return None  # صور أو صوت أو تضمين: لا تصلح لمهام البرنامج النصية
    cost = d.get("cost") or {}
    pin, pout = _price(cost, "input"), _price(cost, "output")
    limit = d.get("limit") or {}
    if pin is None and pout is None and not limit.get("context"):
        return None
    row = {"name": str(d.get("name") or mid), "in": pin, "out": pout,
           "context": int(limit["context"]) if limit.get("context") else None,
           "output": int(limit["output"]) if limit.get("output") else None,
           "input_kinds": _kinds(mods.get("input") or ["text"])}
    for k in ("knowledge", "release_date"):
        if d.get(k):
            row[k] = str(d[k])
    if d.get("status") in ("deprecated", "beta", "alpha"):
        row["status"] = d["status"]
    return row


def build(root: Path) -> dict:
    prov_out: dict = {}
    for pid, extra in PROVIDERS.items():
        pdir = root / "providers" / pid
        if not pdir.exists():
            continue
        meta = _load(pdir / "provider.toml")
        models: dict = {}
        for f in sorted((pdir / "models").rglob("*.toml")):
            mid = f.relative_to(pdir / "models").with_suffix("").as_posix()
            try:
                row = model_row(root, pid, f, mid)
            except (tomllib.TOMLDecodeError, OSError, ValueError):
                continue
            if row:
                models[mid] = row
        prov_out[pid] = {"name": meta.get("name", pid), "hosts": extra["hosts"], "models": models}
    try:
        commit = subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%H %cI"], capture_output=True,
                                text=True, check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        commit = ["", ""]
    return {"format": 1,
            "source": {"name": "models.dev", "repo": "https://github.com/sst/models.dev", "license": "MIT",
                       "commit": commit[0] if commit else "", "date": (commit[1] if len(commit) > 1 else "")[:10],
                       "built_at": datetime.now(timezone.utc).date().isoformat()},
            "providers": prov_out}


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    data = build(Path(sys.argv[1]))
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
    OUT.write_bytes(gzip.compress(raw, mtime=0))
    n = sum(len(p["models"]) for p in data["providers"].values())
    print(f"{OUT.name}: {n} نموذجًا من {len(data['providers'])} مزوّدين، {OUT.stat().st_size // 1024} ك.ب، "
          f"المصدر {data['source']['commit'][:8]} بتاريخ {data['source']['date']}")


if __name__ == "__main__":
    main()
