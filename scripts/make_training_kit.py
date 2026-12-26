#!/usr/bin/env python3
"""«حزمة التدريب»: الملفات التي تحتاجها تمارين دليل التدريب دون إنترنت، في ملف مضغوط واحد يُنزَّل من البرنامج.

يكتب frontend/public/downloads/marsad-training-kit.zip (يُضمَّن في الواجهة فيعمل دون شبكة على الجهاز والخادم).
كل ما فيه مصنوع هنا للتدريب: صور مرسومة، وأرقام «مثال تدريبي» لا إحصاءات حقيقية، وأصوات نغمات.
أعد تشغيله بعد أي تعديل:  python scripts/make_training_kit.py
"""
from __future__ import annotations

import io
import math
import struct
import sys
import wave
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "frontend" / "public" / "downloads" / "marsad-training-kit.zip"
STAMP = (2026, 12, 27, 0, 0, 0)  # تاريخ ثابت لكل ملف داخل الحزمة: الحزمة نفسها تُبنى بالبصمة نفسها كل مرة

# عمّان، قرب الدوار السابع (للتمرين 2)
LAT, LON = 31.9539, 35.8466


def _dms(v: float) -> tuple[float, float, float]:
    v = abs(v)
    d = int(v)
    m = int((v - d) * 60)
    s = round(((v - d) * 60 - m) * 60, 2)
    return (float(d), float(m), s)


def tunnel(w: int = 960, h: int = 640) -> Image.Image:
    """صورة نفق مرسومة: طريق وجدران وإنارة. لا أشخاص ولا لوحات سيارات."""
    im = Image.new("RGB", (w, h), (120, 150, 185))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, w, h // 3], fill=(150, 180, 210))  # السماء
    d.polygon([(0, h), (w, h), (w * 0.62, h * 0.42), (w * 0.38, h * 0.42)], fill=(70, 70, 75))  # الطريق
    for k in range(8):  # خطوط الطريق
        y0 = h * 0.45 + k * (h * 0.07)
        d.rectangle([w / 2 - 3 - k, y0, w / 2 + 3 + k, y0 + 12 + k * 3], fill=(230, 220, 120))
    d.polygon([(0, h * 0.2), (w * 0.38, h * 0.42), (w * 0.38, h * 0.62), (0, h)], fill=(160, 150, 135))  # جدار أيمن
    d.polygon([(w, h * 0.2), (w * 0.62, h * 0.42), (w * 0.62, h * 0.62), (w, h)], fill=(150, 140, 128))  # جدار أيسر
    d.arc([w * 0.25, h * 0.05, w * 0.75, h * 0.8], 180, 360, fill=(90, 85, 80), width=28)  # فتحة النفق
    for k in range(6):  # إنارة
        x = w * 0.30 + k * w * 0.08
        d.ellipse([x, h * 0.16, x + 14, h * 0.16 + 10], fill=(255, 245, 200))
    return im.filter(ImageFilter.GaussianBlur(0.6))


def original_jpeg() -> bytes:
    im = tunnel()
    ex = Image.Exif()
    ex[0x010F] = "TrainingCam"  # Make
    ex[0x0110] = "Model T1"  # Model
    ex[0x0132] = "2023:01:18 08:40:12"  # DateTime
    sub = ex.get_ifd(0x8769)
    sub[0x9003] = "2023:01:18 08:40:12"  # DateTimeOriginal
    sub[0x9004] = "2023:01:18 08:40:12"  # DateTimeDigitized
    gps = ex.get_ifd(0x8825)
    gps[1], gps[2], gps[3], gps[4] = "N", _dms(LAT), "E", _dms(LON)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92, exif=ex)
    return buf.getvalue()


def doctored_jpeg() -> bytes:
    """الصورة نفسها مقصوصة، فوق طريقها «مياه» لصقت من ملف بجودة مختلفة، ثم حُفظت بجودة واتساب دون بيانات وصفية."""
    im = tunnel().crop((60, 40, 900, 600))
    water = Image.new("RGB", (520, 150), (60, 110, 150))
    dw = ImageDraw.Draw(water)
    for k in range(0, 520, 26):
        dw.arc([k, 20, k + 52, 60], 0, 180, fill=(150, 190, 215), width=4)
        dw.arc([k + 13, 80, k + 65, 120], 0, 180, fill=(120, 170, 200), width=3)
    tmp = io.BytesIO()
    water.save(tmp, "JPEG", quality=40)  # تاريخ ضغط مختلف عن بقية الصورة: ما تكشفه «خريطة مواضع التعديل»
    im.paste(Image.open(io.BytesIO(tmp.getvalue())), (160, 380))
    im = im.resize((640, 427))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=70)  # بلا exif: كما تخرج من واتساب
    return buf.getvalue()


def tones(seconds: float, cut: tuple[float, float] | None = None, rate: int = 8000) -> bytes:
    """تسجيل تدريبي من نغمات متتابعة (لا كلام). cut=(من، إلى) يحذف مقطعًا من الوسط، كما يفعل برنامج تحرير."""
    n = int(seconds * rate)
    frames = []
    for i in range(n):
        t = i / rate
        f = 300 + 40 * int(t)  # نغمة تتغيّر كل ثانية: القص يظهر قفزة في التسلسل
        v = 0.4 * math.sin(2 * math.pi * f * t) + 0.05 * math.sin(2 * math.pi * 50 * t)
        frames.append(int(v * 32767))
    if cut:
        a, b = int(cut[0] * rate), int(cut[1] * rate)
        frames = frames[:a] + frames[b:]
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack(f"<{len(frames)}h", *frames))
    return buf.getvalue()


FIGURES_CSV = """المؤشر,القيمة,الوحدة,التاريخ,الجهة,الرابط,الكلمات,ملاحظة
معدل البطالة,21.4,%,30/9/2026,دائرة الإحصاءات العامة (مثال تدريبي),https://example.org/training/unemployment,البطالة|العاطلين,رقم تدريبي للتمرين 3 وليس إحصاءً حقيقيًا
معدل البطالة,21.0,%,30/6/2026,دائرة الإحصاءات العامة (مثال تدريبي),https://example.org/training/unemployment-q2,البطالة|العاطلين,الربع السابق (تدريبي)
ارتفاع أسعار الأدوية السنوي,4.2,%,2026,المؤسسة العامة للغذاء والدواء (مثال تدريبي),https://example.org/training/medicine,أسعار الأدوية,رقم تدريبي لشائعة الأدوية وليس إحصاءً حقيقيًا
"""

MESSAGES = """نصوص التمارين جاهزة للنسخ واللصق (دليل التدريب ← تمارين تطبيقية كاملة)
كلها مختلقة للتدريب. الأرقام والأسماء والروابط ليست حقيقية.

— التحقق: تسجيل شائعة جديدة (رسالة واتساب) —
[24/12/2026, 9:15 م] أبو محمد: تم إعادة توجيهه — عاجل: وزارة الصحة تؤكد أن أسعار الأدوية سترتفع 35% بكرا!! انشروها 0791234567

— التمرين 1: رسالة واتساب —
تمت إعادة توجيهه
عاجل: وزارة التربية تعلن تعطيل المدارس يوم الأحد القادم في كل المحافظات بسبب المنخفض. انشروها للأمانة 0791234567
رابط الدليل التدريبي: https://example.org/training/moe-statement

— التمرين 2: الصورة المتداولة —
صورة لغرق نفق الدوار السابع في عمّان صباح اليوم بعد المنخفض
المنشور الأقدم (تدريبي): https://example.org/training/tunnel-2023  تاريخه 18/1/2023

— التمرين 3: رقم في تصريح —
عاجل: البطالة تقفز إلى 30٪ هذا العام بحسب مصادر

— التمرين 4: حملة منسّقة —
عاجل: الحكومة تقرر قطع المياه عن كل أحياء العاصمة لمدة أسبوع كامل ابتداءً من صباح الغد بسبب عطل كبير في خط الناقل الرئيسي، انشروا الخبر قبل حذفه

— التمرين 6 (يحتاج إنترنت) —
شاهدوا صور الثلوج في وسط عمّان صباح اليوم https://bit.ly/3xYzAbc

— جلسة مباشرة —
صباح الخير. ارتفعت نسبة البطالة إلى 30٪ هذا العام. نشكركم على الحضور.
"""

README = """حزمة التدريب — مرصد التحقق
============================
ملفات جاهزة لتمارين «دليل التدريب» تعمل دون إنترنت. كلها مصنوعة للتدريب: الصور مرسومة، والأرقام «مثال تدريبي»، والتسجيلات نغمات بلا كلام.

نفق-الأصل-2023.jpg
    التمرين 2، و«متى وأين التُقطت». فيها تاريخ التقاط 18/1/2023 الساعة 8:40 صباحًا، وموقع GPS في عمّان.
نفق-متداولة.jpg
    التمرين 2، و«خريطة مواضع التعديل المحتملة». الصورة نفسها مقصوصة ومصغّرة، فوقها «مياه» مضافة، ودون بيانات وصفية (كما تصل من واتساب).
ارقام-رسمية-تدريب.csv
    التمرين 3، و«الأرقام الرسمية». افتح «أدوات التحقق ← الأرقام الرسمية» ثم «أو أضف جدولًا كاملًا» واختر الملف.
تسجيل-كامل.wav و تسجيل-مقصوص.wav
    «الصوت: فحص تسجيل ومقارنة تسجيلين». الثاني هو الأول بعد حذف 5 ثوانٍ من وسطه.
نصوص-التمارين.txt
    الرسائل المتداولة لكل تمرين، جاهزة للنسخ.

تمارين تحتاج إنترنت (لا تكفيها الحزمة): التمرين 6 (رابط مختصر وطقس)، والبحث العكسي، وYouTube، والمعالم.
"""


def build() -> bytes:
    files = {
        "اقرأني.txt": README.encode("utf-8"),
        "نفق-الأصل-2023.jpg": original_jpeg(),
        "نفق-متداولة.jpg": doctored_jpeg(),
        "ارقام-رسمية-تدريب.csv": ("\ufeff" + FIGURES_CSV).encode("utf-8"),  # BOM: يفتحه Excel بالعربية
        "تسجيل-كامل.wav": tones(20),
        "تسجيل-مقصوص.wav": tones(20, cut=(8, 13)),
        "نصوص-التمارين.txt": MESSAGES.encode("utf-8"),
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            info = zipfile.ZipInfo("حزمة-التدريب/" + name, STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.flag_bits |= 0x800  # أسماء UTF-8
            z.writestr(info, data)
    return buf.getvalue()


if __name__ == "__main__":
    data = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(data)
    print(f"{OUT.relative_to(ROOT)}: {len(data) // 1024} كيلوبايت")
    sys.exit(0)
