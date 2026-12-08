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
DENSE = 20  # لقطات زمنية لكل لقطة نهائية على الأكثر قبل التوزيع (فاصل قصير جدًا على فيديو طويل يُوسَّع)
MAX_FRAMES = 2000
TIMEOUT = 600


class KeyframeError(ValueError):
    """رسالة عربية للصحفي (مثلًا: الفيديو أطول من أن تُستخرج لقطاته في الوقت المتاح)."""


def auto_every(duration: float, cap: int = CAP) -> float:
    """الفاصل الافتراضي بالثواني: يغطي الفيديو كله بنحو cap لقطة، ولا يقل عن ثانيتين."""
    return float(max(2, math.ceil((duration or 0) / cap))) if duration else 5.0


def _spread(items: list, cap: int) -> list:
    """أبقِ cap عنصرًا موزعة بالتساوي (الأول دائمًا)."""
    if len(items) <= cap:
        return items
    idx = sorted({round(k * (len(items) - 1) / (cap - 1)) for k in range(cap)})
    return [items[i] for i in idx]


def plan(duration: float, every: float | None, cap: int = CAP) -> tuple[float, int]:
    """(الفاصل الفعلي، أقصى عدد إطارات لـffmpeg) بحيث تغطي اللقطات الفيديو كله.

    الحد الأقصى يُحسب من المدة والفاصل (لا رقم ثابت يقطع الفيديو بعد ثوانٍ حين يكون الفاصل قصيرًا)،
    والفاصل القصير جدًا على فيديو طويل يُوسَّع إلى ما يكفي للتوزيع، فاللقطات النهائية cap على أي حال."""
    every = float(every) if every else auto_every(duration, cap)
    every = min(max(every, 0.5), 3600.0)
    if duration and duration / every > cap * DENSE:
        every = math.ceil(duration / (cap * DENSE) * 10) / 10
    expected = math.ceil(duration / every) + 1 if duration else cap * 6
    return every, int(min(MAX_FRAMES, expected + cap * 10))  # ومتسع لتغيّرات المشهد


def _run(src: Path, d: str, expr: str, limit: int, width: int) -> tuple[list[float], list[Path]]:
    for f in Path(d).glob("k*.jpg"):
        f.unlink()
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(src),
                            "-vf", f"select='{expr}',showinfo,scale='min({width},iw)':-2",
                            "-fps_mode", "vfr", "-frames:v", str(limit), "-q:v", "3", str(Path(d) / "k%04d.jpg")],
                           capture_output=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise KeyframeError("استغرق استخراج اللقطات وقتًا أطول من المسموح (10 دقائق). جرّب فاصلًا أطول، "
                            "أو قصّ الجزء المهم من الفيديو وارفعه وحده.") from None
    log = r.stderr.decode("utf-8", "replace")
    return [float(x) for x in re.findall(r"\bpts_time:\s*([-\d.]+)", log)], sorted(Path(d).glob("k*.jpg"))


def extract(src: Path, duration: float, every: float | None = None, cap: int = CAP, width: int = 640) -> list[dict]:
    """[{t, reason, raw}] — reason: «بداية» أو «تغيّر مشهد» أو «كل N ثانية». فشل ffmpeg يعطي قائمة فارغة،
    وتجاوز المهلة يرفع KeyframeError برسالة عربية."""
    every, limit = plan(duration, every, cap)
    expr = f"isnan(prev_selected_t)+gt(scene\\,{SCENE})+gte(t-prev_selected_t\\,{every:.3f})"
    with tempfile.TemporaryDirectory() as d:
        times, files = _run(src, d, expr, limit, width)
        if duration and len(files) >= limit and times and times[min(len(files), len(times)) - 1] < duration * 0.9:
            # تغيّرات مشهد كثيرة استنفدت الحد قبل نهاية الفيديو: لقطات بالفاصل وحده على المدة كلها
            times, files = _run(src, d, f"isnan(prev_selected_t)+gte(t-prev_selected_t\\,{every:.3f})", limit, width)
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
            rows.append({"t": round(max(t, 0.0), 2), "reason": reason, "file": f})
            last = t
        out = _spread(rows, cap)  # تُقرأ اللقطات المختارة فقط
        return [{"t": x["t"], "reason": x["reason"], "raw": x["file"].read_bytes()} for x in out]


def save_named(raw: bytes, video_name: str, t: float, when) -> tuple[str, str]:
    """يحفظ اللقطة في «الصور والفيديو/السنة-الشهر/لقطات من الفيديو» ويعيد (المسار النسبي، البصمة)."""
    from marsad.core import naming

    sha = hashlib.sha256(raw).hexdigest()
    stem = Path(video_name or "فيديو").stem or "فيديو"
    mm, ss = divmod(int(t), 60)
    name = naming.file_name("لقطة", f"{stem} عند {mm}د{ss:02d}ث", sha, when, ".jpg")
    return naming.save("media", f"{when:%Y-%m}", "لقطات من الفيديو", name=name, raw=raw), sha
