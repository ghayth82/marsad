"""Write the «متى تستعمله» and «نصائح وأخطاء شائعة» fields from guides/extras into the in-app manual.

Idempotent: a lesson that already has a field keeps it. Run after editing guides/extras/*.json.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANUAL = ROOT / "frontend" / "src" / "manual"
EXTRAS = Path(__file__).resolve().parent / "extras"


def inject(md: str, extras: dict) -> tuple[str, int]:
    parts = re.split(r"(?m)^(?=### )", md)
    changed = 0
    for i, part in enumerate(parts):
        if not part.startswith("### "):
            continue
        title = part.split("\n", 1)[0][4:].strip()
        ex = extras.get(title)
        if not ex:
            continue
        when, tips = ex.get("متى تستعمله", "").strip(), ex.get("نصائح وأخطاء شائعة", "").strip()
        new = part
        if when and "**متى تستعمله:**" not in new:
            m = re.search(r"(?m)^\*\*لماذا:\*\*.*\n", new)
            line = f"\n**متى تستعمله:** {when}\n"
            if m:
                new = new[: m.end()] + line + new[m.end():]
            else:
                head, _, rest = new.partition("\n")
                new = head + "\n" + line + rest
        if tips and "**نصائح وأخطاء شائعة:**" not in new:
            m = re.search(r"(?m)^\*\*تمرين[^*]*:\*\*", new)
            block = f"**نصائح وأخطاء شائعة:** {tips}\n\n"
            if m:
                new = new[: m.start()] + block + new[m.start():]
            else:
                new = new.rstrip("\n") + "\n\n" + block
        if new != part:
            parts[i] = new
            changed += 1
    return "".join(parts), changed


def main() -> None:
    total = 0
    for f in sorted(EXTRAS.glob("s*.json")):
        md_path = MANUAL / f"{f.stem}.md"
        extras = json.loads(f.read_text(encoding="utf-8"))
        md, n = inject(md_path.read_text(encoding="utf-8"), extras)
        md = re.sub(r"\n{3,}", "\n\n", md)
        md_path.write_text(md, encoding="utf-8")
        total += n
        print(f.stem, n)
    print("lessons updated:", total)


if __name__ == "__main__":
    main()
