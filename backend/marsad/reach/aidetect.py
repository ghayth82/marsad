"""كاشفات الصور المولّدة المحلية الاختيارية (r1 N12): نموذج مفتوح (ONNX) يضعه المدير في مجلد النماذج ← ai-image،
مثل نماذج TrueMedia المفتوحة (رخصة MIT). متوقف افتراضيًا، ويعمل دون إنترنت حين يُفعَّل ويوجد النموذج و onnxruntime.

النتيجة دائمًا «لا يكفي» أو «مؤشر»، مع تحذير ثابت: إعادة الضغط والتصغير تُخطئ الكاشفات كثيرًا.
"""

from __future__ import annotations

from pathlib import Path

CAUTION = "كاشفات التوليد تخطئ كثيرًا مع الصور المعاد ضغطها أو المصغّرة (مثل صور واتساب). النتيجة مؤشر لا يكفي وحده للحكم."


def model() -> Path | None:
    from marsad.core.paths import ensure_storage

    d = ensure_storage().models / "ai-image"
    if not d.exists():
        return None
    m = sorted(d.glob("*.onnx"))
    return m[0] if m else None


def availability(enabled: bool) -> dict:
    if not enabled:
        return {"available": False, "reason": "الكاشف المحلي متوقف. يفعّله المدير من «الإدارة ← الوصول والتفاعل» بعد وضع النموذج."}
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        return {"available": False, "reason": "مكتبة onnxruntime غير مضمّنة في هذه النسخة."}
    if model() is None:
        return {"available": False, "reason": "ضع نموذج ONNX مفتوحًا لكشف الصور المولّدة في مجلد النماذج ← ai-image."}
    return {"available": True, "reason": "", "model": model().stem}


def detect(path: Path) -> dict:
    import numpy as np
    import onnxruntime as ort
    from PIL import Image, ImageOps

    sess = ort.InferenceSession(str(model()), providers=["CPUExecutionProvider"])
    inp = sess.get_inputs()[0]
    shape = [d if isinstance(d, int) and d > 0 else 224 for d in inp.shape]
    nchw = len(shape) == 4 and shape[1] in (1, 3)
    h, w = (shape[2], shape[3]) if nchw else (shape[1], shape[2])
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB").resize((w, h))
    x = (np.asarray(im, dtype=np.float32) / 255.0 - np.array([0.485, 0.456, 0.406], dtype=np.float32)) / np.array([0.229, 0.224, 0.225], dtype=np.float32)
    x = x.transpose(2, 0, 1)[None] if nchw else x[None]
    out = np.asarray(sess.run(None, {inp.name: x.astype(np.float32)})[0]).ravel()
    if out.size == 1:
        p = float(1 / (1 + np.exp(-out[0]))) if not 0 <= out[0] <= 1 else float(out[0])
    else:
        e = np.exp(out - out.max())
        p = float((e / e.sum())[-1])  # آخر صنف: «مولَّد» في نماذج التصنيف الثنائي الشائعة
    grade = "مؤشر" if p >= 0.8 or p <= 0.2 else "لا يكفي"
    return {"score": round(p, 3), "grade": grade, "model": model().stem, "caution": CAUTION,
            "summary": f"الكاشف المحلي ({model().stem}): احتمال التوليد {round(p * 100)}٪. {CAUTION}"}
