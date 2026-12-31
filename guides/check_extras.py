"""Check guides/extras/*.json against the manual: every lesson covered once, only known keys."""
import json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
KEYS = {"متى تستعمله", "نصائح وأخطاء شائعة", "needs", "expected", "test_steps", "illustrations"}
bad = 0
for f in sorted((ROOT / "guides" / "extras").glob("*.json")):
    d = json.loads(f.read_text(encoding="utf-8"))
    sec = f.stem
    titles = re.findall(r"(?m)^### (.+)$", (ROOT / "frontend/src/manual" / f"{sec}.md").read_text(encoding="utf-8"))
    miss, extra = set(titles) - set(d), set(d) - set(titles)
    keys = {k for v in d.values() for k in v} - KEYS
    if miss or extra or keys:
        bad += 1
    print(sec, len(d), "/", len(titles), "missing:", sorted(miss)[:5], "extra:", sorted(extra)[:5], "bad keys:", keys)
sys.exit(1 if bad else 0)
