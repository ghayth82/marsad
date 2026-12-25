"""«رد صوتي» (r1 N11، تجريبي): يقرأ نص الرد بالحقيقة أولًا (بعد فحص الخصوصية) بصوت عربي محلي مجاني (Piper)،
فينتج ملف OGG/Opus أقل من 60 ثانية يراجعه المحرّر ويرسله بنفسه. لا يُرسل البرنامج شيئًا.

يعمل إن وُجد برنامج piper (أو MARSAD_PIPER_CLI) ونموذج صوت عربي في مجلد النماذج (models/piper/*.onnx، مثل ar_JO-kareem).
وإلا يقول بوضوح ما ينقص. النطق قد يحتاج تشكيلًا: لذلك يبقى «تجريبيًا» ويُسمع قبل الإرسال.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

MAX_SECONDS = 60
MAX_CHARS = 700


def binary() -> str | None:
    return os.environ.get("MARSAD_PIPER_CLI") or shutil.which("piper")


def voice() -> Path | None:
    from marsad.core.paths import ensure_storage

    d = ensure_storage().models / "piper"
    if not d.exists():
        return None
    v = sorted(d.glob("ar_*.onnx")) or sorted(d.glob("*.onnx"))
    return v[0] if v else None


def availability() -> dict:
    if not binary():
        return {"available": False, "reason": "الرد الصوتي يحتاج برنامج Piper المجاني على الجهاز (غير مضمّن في هذه النسخة بعد)."}
    if not voice():
        return {"available": False, "reason": "نزّل صوتًا عربيًا لـ Piper (مثل ar_JO-kareem) وضعه في مجلد النماذج ← piper."}
    if not shutil.which("ffmpeg"):
        return {"available": False, "reason": "برنامج ffmpeg غير موجود لتحويل الصوت إلى صيغة واتساب."}
    return {"available": True, "reason": "", "voice": voice().stem}


def speakable(text: str) -> str:
    """دون الروابط والرموز والنجوم، وبحد أقصى للطول."""
    import re

    t = re.sub(r"https?://\S+", "", text or "")
    t = re.sub(r"[*_#~`🔴🟢🟠⚠️«»]", "", t)
    return " ".join(t.split())[:MAX_CHARS]


def synth(text: str) -> bytes:
    import tempfile

    from marsad.core.paths import ensure_storage

    a = availability()
    if not a["available"]:
        raise RuntimeError(a["reason"])
    d = Path(tempfile.mkdtemp(prefix="tts-", dir=str(ensure_storage().tmp)))
    try:
        wav, ogg = d / "r.wav", d / "r.ogg"
        subprocess.run([binary(), "--model", str(voice()), "--output_file", str(wav)], input=speakable(text).encode("utf-8"),
                       check=True, timeout=120, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(wav), "-t", str(MAX_SECONDS), "-c:a", "libopus",
                        "-b:a", "24k", str(ogg)], check=True, timeout=120)
        return ogg.read_bytes()
    finally:
        shutil.rmtree(d, ignore_errors=True)
