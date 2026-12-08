"""لقطات مفتاحية من فيديو للبحث العكسي: عند كل تغيّر مشهد، وكل N ثانية، بحد أقصى ~12 لقطة.

كل لقطة تُحفظ في مجلد «الصور والفيديو» باسم مفهوم (عبر naming)، وتُسجَّل MediaFile بنوع keyframe مرتبطة
بالفيديو، فتُطابق مع الأرشيف بالبصمة الإدراكية ويُبحث عن أصلها في المحركات العامة بضغطة من الصحفي.
"""

from __future__ import annotations

import hashlib
import math
import re
import subprocess
import tempfile
from pathlib import Path

CAP = 12
SCENE = 0.3  # عتبة تغيّر المشهد في ffmpeg (0–1)


def auto_every(duration: float, cap: int = CAP) -> float:
    """الفاصل الافتراضي بالثواني: يغطي الفيديو كله بنحو cap لقطة، ولا يقل عن ثانيتين."""
    return float(max(2, math.ceil((duration or 0) / cap))) if duration else 5.0


def _spread(items: list, cap: int) -> list:
    """أبقِ cap عنصرًا موزعة بالتساوي (الأول دائمًا)."""
    if len(items) <= cap:
        return items
    idx = sorted({round(k * (len(items) - 1) / (cap - 1)) for k in range(cap)})
    return [items[i] for i in idx]


def extract(src: Path, duration: float, every: float | None = None, cap: int = CAP, width: int = 640) -> list[dict]:
    """[{t, reason, raw}] — reason: «بداية» أو «تغيّر مشهد» أو «كل N ثانية». فشل ffmpeg يعطي قائمة فارغة."""
    every = float(every) if every else auto_every(duration, cap)
    every = min(max(every, 0.5), 3600.0)
    expr = f"isnan(prev_selected_t)+gt(scene\\,{SCENE})+gte(t-prev_selected_t\\,{every:.3f})"
    with tempfile.TemporaryDirectory() as d:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(src),
                            "-vf", f"select='{expr}',showinfo,scale='min({width},iw)':-2",
                            "-fps_mode", "vfr", "-frames:v", str(cap * 6), "-q:v", "3", str(Path(d) / "k%04d.jpg")],
                           capture_output=True, timeout=600)
        log = r.stderr.decode("utf-8", "replace")
        times = [float(x) for x in re.findall(r"\bpts_time:\s*([-\d.]+)", log)]
        files = sorted(Path(d).glob("k*.jpg"))
        rows: list[dict] = []
        last = None
        for n, f in enumerate(files):
            t = times[n] if n < len(times) else n * every
            if last is None:
                reason = "بداية الفيديو"
            elif t - last >= every - 0.05:
                reason = f"كل {every:g} ثانية"
            else:
                reason = "تغيّر مشهد"
            rows.append({"t": round(max(t, 0.0), 2), "reason": reason, "raw": f.read_bytes()})
            last = t
    return _spread(rows, cap)


def save_named(raw: bytes, video_name: str, t: float, when) -> tuple[str, str]:
    """يحفظ اللقطة في «الصور والفيديو/السنة-الشهر/لقطات من الفيديو» ويعيد (المسار النسبي، البصمة)."""
    from marsad.core import naming

    sha = hashlib.sha256(raw).hexdigest()
    stem = Path(video_name or "فيديو").stem or "فيديو"
    mm, ss = divmod(int(t), 60)
    name = naming.file_name("لقطة", f"{stem} عند {mm}د{ss:02d}ث", sha, when, ".jpg")
    return naming.save("media", f"{when:%Y-%m}", "لقطات من الفيديو", name=name, raw=raw), sha
