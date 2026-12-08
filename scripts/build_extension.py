"""إضافة «أرسل إلى المرصد» للمتصفح (Chrome وEdge): الأيقونات ثم ملف ZIP يُنزَّل من «الدليل».

    python scripts/build_extension.py            # يرسم الأيقونات (للإضافة وللتطبيق على الهاتف) ويبني الملف
    python scripts/build_extension.py --check    # يتأكد أن الملف المحفوظ يطابق مصدر الإضافة (للفحص الآلي)

الناتج: frontend/public/downloads/marsad-extension.zip (يُنسخ إلى الواجهة عند بنائها فيُنزَّل من /downloads/).
الأيقونات تُرسم هنا محليًا (عدسة رصد وعلامة صح)، دون أي شعار لجهة.
"""

from __future__ import annotations

import argparse
import io
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "extension"
PUBLIC = ROOT / "frontend" / "public"
OUT = PUBLIC / "downloads" / "marsad-extension.zip"
STAMP = (2026, 12, 8, 0, 0, 0)  # تاريخ ثابت داخل الملف: البناء نفسه يعطي الملف نفسه
ACCENT = (15, 118, 110)  # لون التمييز في النمط «ج»


def draw_icon(size: int, maskable: bool = False):
    from PIL import Image, ImageDraw

    s = size * 4
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if maskable:  # الخلفية تملأ المربع، والرسم داخل المنطقة الآمنة (80٪)
        d.rectangle([0, 0, s, s], fill=ACCENT)
        k = 0.8
    else:
        d.rounded_rectangle([0, 0, s - 1, s - 1], radius=int(s * 0.22), fill=ACCENT)
        k = 1.0
    c, w = s / 2, s * k
    r = w * 0.27
    lw = max(2, int(w * 0.075))
    cx, cy = c - w * 0.04, c - w * 0.04
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline="white", width=lw)
    # مقبض العدسة
    import math

    a = math.radians(45)
    x1, y1 = cx + r * math.cos(a), cy + r * math.sin(a)
    x2, y2 = cx + (r + w * 0.2) * math.cos(a), cy + (r + w * 0.2) * math.sin(a)
    d.line([x1, y1, x2, y2], fill="white", width=int(lw * 1.4))
    # علامة صح داخل العدسة
    pts = [(cx - r * 0.45, cy + r * 0.02), (cx - r * 0.1, cy + r * 0.38), (cx + r * 0.5, cy - r * 0.35)]
    d.line(pts, fill="white", width=int(lw * 0.9), joint="curve")
    return im.resize((size, size), Image.LANCZOS)


def icons() -> list[Path]:
    made = []
    for n in (16, 32, 48, 128):
        p = EXT / "icons" / f"icon-{n}.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        draw_icon(n).save(p, optimize=True)
        made.append(p)
    for n, mask in ((192, False), (512, False), (512, True)):
        p = PUBLIC / "icons" / f"icon-{n}{'-maskable' if mask else ''}.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        draw_icon(n, mask).save(p, optimize=True)
        made.append(p)
    p = PUBLIC / "icons" / "apple-touch-icon.png"
    draw_icon(180, True).save(p, optimize=True)
    made.append(p)
    return made


def sources() -> list[Path]:
    return sorted(p for p in EXT.rglob("*") if p.is_file() and not p.name.startswith(".") and "__pycache__" not in p.parts)


def build_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sources():
            info = zipfile.ZipInfo(p.relative_to(EXT).as_posix(), STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, p.read_bytes())
    return buf.getvalue()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="لا يكتب شيئًا؛ يفشل إن كان الملف المحفوظ قديمًا")
    a = ap.parse_args(argv)
    if a.check:
        # نقارن المحتوى لا بايتات الضغط: مكتبة الضغط تختلف بين إصدارات بايثون فيختلف الناتج والمحتوى واحد
        def entries(raw: bytes) -> dict[str, bytes]:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                return {n: z.read(n) for n in z.namelist()}

        ok = OUT.is_file() and entries(OUT.read_bytes()) == entries(build_zip())
        print("الملف مطابق للمصدر" if ok else "ملف الإضافة قديم: شغّل python scripts/build_extension.py")
        return 0 if ok else 1
    icons()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    raw = build_zip()
    OUT.write_bytes(raw)
    print(f"{OUT.relative_to(ROOT)} ({len(raw) // 1024} كيلوبايت، {len(sources())} ملفًا)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
