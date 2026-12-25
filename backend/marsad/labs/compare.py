"""«قارن صورتين» (الأصل والمشتبه بها)، وفحوص إضافية للصور، دون إنترنت (PIL وnumpy فقط).

- المقارنة: محاذاة تلقائية بالمقاس والقص والانعكاس (بحث خشن على نسخة مصغّرة)، ثم عرض جنبًا إلى جنب، وصورة متناوبة
  (GIF)، وخريطة فروق، وجمل مثل «قُصّت 18٪ من اليسار، عُكست أفقيًا، تغيّرت منطقة في الأعلى».
  الدرجة «مؤشر قوي» على الأكثر ما لم يتطابق الملفان بايتًا ببايت (قرار غيث: النسخة المعاد ضغطها لا تبلغ «قاطع»).
- جداول التكميم في JPEG: تقدير الجودة وهل الجداول قياسية (كاميرا/برنامج شائع) أم خاصة، «حُفظت آخر مرة غالبًا بـ…».
- خريطة «الشبح» (ضغط مزدوج) بعدة درجات جودة، وخريطة بقايا الضجيج.
كلها «مؤشر» أو «لا يكفي»، والحكم للصحفي.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageChops, ImageFilter, ImageOps

MAX_GRADE = "مؤشر قوي"
SMALL = 192


@dataclass
class Match:
    scale: float
    x: float
    y: float
    w: float
    h: float
    mirrored: bool
    mad: float


def _gray(im: Image.Image, w: int) -> np.ndarray:
    h = max(1, round(im.height * w / im.width))
    return np.asarray(im.convert("L").resize((w, h), Image.BILINEAR), dtype=np.float32)


def _best_window(big: np.ndarray, tpl: np.ndarray, stride: int = 2) -> tuple[float, int, int]:
    H, W = big.shape
    h, w = tpl.shape
    best = (1e9, 0, 0)
    tz = tpl - tpl.mean()
    for y in range(0, H - h + 1, stride):
        for x in range(0, W - w + 1, stride):
            win = big[y:y + h, x:x + w]
            d = float(np.abs((win - win.mean()) - tz).mean())
            if d < best[0]:
                best = (d, x, y)
    return best


def align(orig: Image.Image, sus: Image.Image) -> Match:
    """أين تقع الصورة المشتبه بها داخل الأصل (قص، تصغير، انعكاس). mad: متوسط الفرق بعد المحاذاة (0–255)."""
    big = _gray(orig, SMALL)
    best: Match | None = None
    for mirrored in (False, True):
        s = ImageOps.mirror(sus) if mirrored else sus
        for r in np.linspace(0.35, 1.0, 14):
            tw = max(8, round(SMALL * r))
            th = max(8, round(s.height * tw / s.width))
            if th > big.shape[0] or tw > big.shape[1]:
                continue
            tpl = _gray(s, tw)[:th, :tw]
            mad, x, y = _best_window(big, tpl, 2 if r < 0.9 else 1)
            if best is None or mad < best.mad - 0.3:
                best = Match(float(r), x / big.shape[1], y / big.shape[0], tw / big.shape[1], th / big.shape[0], mirrored, mad)
    if best is None:  # الصورة المشتبه بها أعرض من الأصل: قارن كما هي
        return Match(1.0, 0, 0, 1, 1, False, 255.0)
    return best


def _pct(v: float) -> str:
    return f"{round(v * 100)}٪"


def compare(orig_raw: bytes, sus_raw: bytes) -> dict:
    """{findings, grade, same_bytes, match, images: {side, flicker, diff} (بايتات PNG/GIF)}."""
    same = orig_raw == sus_raw
    a = Image.open(io.BytesIO(orig_raw))
    a = ImageOps.exif_transpose(a).convert("RGB")
    b = ImageOps.exif_transpose(Image.open(io.BytesIO(sus_raw))).convert("RGB")
    m = align(a, b)
    findings: list[str] = []
    if same:
        findings.append("الملفان متطابقان بايتًا ببايت.")
    left, top = m.x, m.y
    right, bottom = max(0.0, 1 - m.x - m.w), max(0.0, 1 - m.y - m.h)
    crop = [(f"{_pct(v)} من {side}") for v, side in ((right, "اليمين"), (left, "اليسار"), (top, "الأعلى"), (bottom, "الأسفل")) if v >= 0.03]
    if crop and m.mad < 40:
        findings.append("قُصّت " + "، و".join(crop) + ".")
    if m.mirrored and m.mad < 40:
        findings.append("عُكست الصورة أفقيًا.")
    # المنطقة المقابلة في الأصل بمقاس الصورة المشتبه بها
    box = (round(m.x * a.width), round(m.y * a.height), round((m.x + m.w) * a.width), round((m.y + m.h) * a.height))
    ref = a.crop(box) if m.mad < 40 else a
    sb = ImageOps.mirror(b) if m.mirrored and m.mad < 40 else b
    W = min(900, sb.width)
    H = max(1, round(sb.height * W / sb.width))
    ra, rb = ref.resize((W, H), Image.LANCZOS), sb.resize((W, H), Image.LANCZOS)
    diff = np.asarray(ImageChops.difference(ra, rb), dtype=np.float32).max(axis=2)
    blur = np.asarray(Image.fromarray(diff.astype(np.uint8)).filter(ImageFilter.BoxBlur(4)), dtype=np.float32)
    mask = blur > 38
    changed = float(mask.mean())
    if m.mad >= 40:
        findings.append("لم نجد مكان الصورة المشتبه بها داخل الأصل: قد تكونان صورتين مختلفتين، فالمقارنة البصرية للنظر فقط.")
    elif changed >= 0.004:
        ys, xs = np.nonzero(mask)
        cy, cx = ys.mean() / H, xs.mean() / W
        where = ("في الأعلى" if cy < 0.33 else "في الأسفل" if cy > 0.66 else "في الوسط") + \
                (" يمينًا" if cx > 0.66 else " يسارًا" if cx < 0.33 else "")
        findings.append(f"تختلف منطقة {where} (نحو {_pct(changed)} من الصورة): ربما أُضيف نص أو شيء أو حُذف.")
    shift = np.asarray(rb, dtype=np.float32).mean(axis=(0, 1)) - np.asarray(ra, dtype=np.float32).mean(axis=(0, 1))
    if m.mad < 40 and float(np.abs(shift).max()) > 18:
        findings.append("تغيّرت الألوان أو الإضاءة في الصورة كلها (مرشّح أو تعديل ألوان).")
    if not findings:
        findings.append("لا فرق ظاهر بعد المحاذاة غير ما يسببه الضغط وتغيير المقاس.")
    if same:
        grade = "قاطع"
    elif m.mad < 40 and (crop or m.mirrored or changed >= 0.004):
        grade = MAX_GRADE
    elif m.mad < 40:
        grade = "مؤشر"
    else:
        grade = "لا يكفي"
    heat = ImageOps.colorize(Image.fromarray(np.clip(diff * 3, 0, 255).astype(np.uint8)), "#000000", "#ff3b30")
    side = Image.new("RGB", (W * 2 + 12, H), "white")
    side.paste(rb, (0, 0))  # الاتجاه من اليمين: الأصل يمينًا، والمشتبه بها يسارًا
    side.paste(ra, (W + 12, 0))
    out = {}
    for k, im in (("side", side), ("diff", heat), ("orig", ra), ("sus", rb)):
        buf = io.BytesIO()
        im.save(buf, "PNG")
        out[k] = buf.getvalue()
    buf = io.BytesIO()
    small = [x.resize((min(W, 600), max(1, round(H * min(W, 600) / W)))) for x in (ra, rb)]
    small[0].save(buf, "GIF", save_all=True, append_images=[small[1]], duration=700, loop=0)
    out["flicker"] = buf.getvalue()
    return {"findings": findings, "grade": grade, "same_bytes": same, "changed": round(changed, 4),
            "match": {"scale": round(m.scale, 2), "x": round(m.x, 3), "y": round(m.y, 3), "w": round(m.w, 3), "h": round(m.h, 3),
                      "mirrored": m.mirrored, "mad": round(m.mad, 1)},
            "note": "المقارنة مؤشر: ما لم يتطابق الملفان تمامًا لا تبلغ «قاطع».", "images": out}


# ---------- جداول التكميم ----------

STD_LUMA = np.array([16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56, 14, 17, 22, 29, 51, 87,
                     80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92, 49, 64, 78, 87, 103, 121, 120, 101, 72, 92,
                     95, 98, 112, 100, 103, 99], dtype=np.float64)


def _std_table(q: int) -> np.ndarray:
    s = 5000 / q if q < 50 else 200 - 2 * q
    return np.clip(np.floor((STD_LUMA * s + 50) / 100), 1, 255)


def quant_tables(raw: bytes) -> dict:
    """تقدير جودة JPEG من جدول الإضاءة، وهل يطابق الجداول القياسية (libjpeg) أم جدولًا خاصًا."""
    try:
        im = Image.open(io.BytesIO(raw))
    except Exception:  # noqa: BLE001
        return {"available": False}
    q = getattr(im, "quantization", None)
    if im.format != "JPEG" or not q:
        return {"available": False, "summary": "جداول التكميم تخص صور JPEG فقط."}
    luma = np.array(q.get(0) or next(iter(q.values())), dtype=np.float64)
    if luma.size != 64:
        return {"available": False}
    from PIL import JpegImagePlugin  # noqa: F401 — الترتيب المتعرّج متسق مع PIL الحديث

    best_q, best_err = 0, 1e9
    for qq in range(1, 101):
        err = float(np.abs(np.sort(_std_table(qq)) - np.sort(luma)).mean())
        if err < best_err:
            best_q, best_err = qq, err
    standard = best_err < 0.6
    sw = ""
    info = im.info or {}
    app = [k for k in getattr(im, "applist", []) or []]
    markers = " ".join(str(a[0]) for a in app)
    if "Adobe" in str(info.get("adobe", "")) or "APP14" in markers or "photoshop" in info:
        sw = "برنامج تحرير (مثل Photoshop)"
    elif standard and 70 <= best_q <= 85 and max(im.size) <= 1600:
        sw = "تطبيق مراسلة أو منصة تواصل (مثل واتساب) بعد تصغيرها"
    elif standard and best_q >= 90:
        sw = "كاميرا أو برنامج حفظ بجودة عالية"
    elif not standard:
        sw = "جدول خاص (كاميرا هاتف أو برنامج معيّن)"
    else:
        sw = "برنامج حفظ شائع"
    return {"available": True, "quality": best_q, "standard": standard, "likely": sw, "grade": "مؤشر",
            "summary": f"جودة الحفظ نحو {best_q}٪، و{'الجداول قياسية' if standard else 'الجدول خاص'}؛ حُفظت آخر مرة غالبًا بـ{sw}. مؤشر فقط."}


def ghost_map(raw: bytes, qualities: tuple[int, ...] = (60, 70, 80, 90)) -> dict:
    """«الشبح»: يُعاد ضغط الصورة بعدة درجات؛ منطقة ضُغطت سابقًا بجودة مختلفة تظهر أدكن في إحدى الخرائط. مؤشر بصري."""
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    if max(im.size) > 1400:
        im.thumbnail((1400, 1400))
    base = np.asarray(im, dtype=np.float32)
    tiles = []
    for q in qualities:
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=q)
        rec = np.asarray(Image.open(io.BytesIO(buf.getvalue())), dtype=np.float32)
        d = ((base - rec) ** 2).mean(axis=2)
        d = np.asarray(Image.fromarray(np.clip(d, 0, 255).astype(np.uint8)).filter(ImageFilter.BoxBlur(6)), dtype=np.float32)
        d = (d - d.min()) / max(1e-6, d.max() - d.min()) * 255
        t = Image.fromarray(d.astype(np.uint8)).resize((360, max(1, round(360 * im.height / im.width))))
        tiles.append((q, t))
    W = 360 * len(tiles) + 8 * (len(tiles) - 1)
    H = tiles[0][1].height
    sheet = Image.new("L", (W, H), 255)
    for i, (_q, t) in enumerate(reversed(tiles)):  # من اليمين: الجودة الأدنى أولًا
        sheet.paste(t, (i * 368, 0))
    buf = io.BytesIO()
    ImageOps.colorize(sheet, "#000000", "#8be9fd").save(buf, "PNG")
    return {"image": buf.getvalue(), "qualities": list(qualities), "grade": "لا يكفي",
            "summary": "خرائط «الشبح» بجودات " + "، ".join(f"{q}٪" for q in qualities) + " (من اليمين): ابحث عن منطقة تختفي في جودة واحدة "
                       "وتظهر في غيرها. أداة نظر فقط."}


def noise_map(raw: bytes) -> dict:
    """بقايا الضجيج: الصورة ناقص نسختها المنعّمة. منطقة ملصوقة من صورة أخرى قد يختلف ضجيجها عمّا حولها."""
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("L")
    if max(im.size) > 1400:
        im.thumbnail((1400, 1400))
    a = np.asarray(im, dtype=np.float32)
    med = np.asarray(im.filter(ImageFilter.MedianFilter(3)), dtype=np.float32)
    r = np.abs(a - med)
    r = np.asarray(Image.fromarray(np.clip(r * 8, 0, 255).astype(np.uint8)).filter(ImageFilter.BoxBlur(3)))
    buf = io.BytesIO()
    ImageOps.colorize(Image.fromarray(r), "#000000", "#ffffff").save(buf, "PNG")
    h, w = r.shape
    blocks = r[: h // 32 * 32, : w // 32 * 32].reshape(h // 32, 32, w // 32, 32).mean(axis=(1, 3)) if h >= 32 and w >= 32 else r
    spread = float(blocks.std() / (blocks.mean() + 1e-6)) if blocks.size else 0.0
    return {"image": buf.getvalue(), "spread": round(spread, 2), "grade": "لا يكفي",
            "summary": "خريطة بقايا الضجيج: منطقة أنعم أو أخشن بوضوح من مثيلاتها قد تكون ملصوقة. الصور المضغوطة بشدة تعطي خرائط مضللة."}
