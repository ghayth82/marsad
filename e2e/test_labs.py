"""فحص المتصفح للمختبرات: صورة نصها عربي ← فحوص بدرجاتها؛ نسخة أعيد نشرها ← مؤشر قوي ← إرفاق بادّعاء؛ تسجيل صوتي بموجته."""

from __future__ import annotations

import io
import math
import os
import re
import struct
import sys
import tempfile
import wave
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
CHROME = os.environ.get("MARSAD_E2E_CHROME")
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}
FIX = Path(__file__).resolve().parent.parent / "backend" / "tests" / "fixtures"


def scene_jpeg(size=(640, 420), q=90) -> bytes:
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (640, 420), (40, 90, 140))
    d = ImageDraw.Draw(im)
    for i in range(12):
        d.ellipse((i * 47 % 560, i * 83 % 340, i * 47 % 560 + 60 + i * 5, i * 83 % 340 + 50 + i * 4), fill=(i * 20 % 255, 200 - i * 9, i * 30 % 255))
    if size != im.size:
        im = im.resize(size)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=q)
    return b.getvalue()


def tone_wav(path: Path, seconds=6):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        frames = bytearray()
        for i in range(16000 * seconds):
            on = (i // 6000) % 4 != 3
            v = (0.3 * math.sin(2 * math.pi * (300 + 200 * ((i // 8000) % 5)) * i / 16000)) if on else 0.0
            frames += struct.pack("<h", int(v * 32767))
        w.writeframes(bytes(frames))


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    (tmp / "original.jpg").write_bytes(scene_jpeg())
    (tmp / "viral.jpg").write_bytes(scene_jpeg((420, 276), 65))
    tone_wav(tmp / "rec.wav")
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, ignore_https_errors=INSECURE)
        page = ctx.new_page()
        if ctx.request.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert ctx.request.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert ctx.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok

        # 1) صورة فيها نص عربي
        page.goto(f"{BASE}/media-lab")
        page.get_by_label("الملف", exact=True).set_input_files(str(FIX / "arabic_text.png"))  # الفحص يبدأ فور اختيار الملف
        expect(page.get_by_role("heading", name="الفحوص")).to_be_visible(timeout=60000)
        expect(page.get_by_text("وزارة الصحة تعلن إغلاق المدارس").first).to_be_visible()
        expect(page.locator("[data-check=c2pa]")).to_contain_text("لا توجد شهادة محتوى")
        page.screenshot(path=SHOTS / "40-media-lab-ocr.png", full_page=True)

        # 2) الأصل ثم نسخة أعيد ضغطها ونشرها بتاريخ لاحق ← نسخة مشابهة أقدم في الأرشيف: «مؤشر قوي» (النسخة المشتقة لا تكون «قاطع»)
        page.get_by_role("button", name="ملف جديد").click()
        page.get_by_label("الملف", exact=True).set_input_files(str(tmp / "original.jpg"))
        expect(page.get_by_role("heading", name="الفحوص")).to_be_visible(timeout=60000)
        page.get_by_role("button", name="ملف جديد").click()
        # الحقل يوم/شهر/سنة والساعة منفصلة؛ التاريخ قبل الملف: الفحص يبدأ فور اختياره
        page.get_by_label("التاريخ المدّعى").fill("1/1/2030")
        page.get_by_label("الساعة (اختياري)").fill("10:00")
        page.get_by_label("الملف", exact=True).set_input_files(str(tmp / "viral.jpg"))
        result = page.get_by_label("النتيجة")
        # الشارة نفسها لا جملة التنبيه («… دون دليل قاطع») التي تظهر في كل نتيجة
        expect(result.locator(".pill").first).to_have_text("مؤشر قوي", timeout=60000)
        expect(page.locator("[data-check=archive]")).to_contain_text("نسخة مشابهة (معاد ضغطها أو مصغّرة) أقدم في أرشيفنا")
        expect(page.locator("[data-check=archive]")).to_contain_text("قبل التاريخ المدّعى")
        claim = ctx.request.post(f"{BASE}/api/claims", data={"text": "صورة اليوم لاحتفال في الساحة العامة"}, headers=H).json()
        # اختيار الادّعاء بالبحث في نصه بدل كتابة رقمه
        page.get_by_label("اختر الشائعة").fill("احتفال في الساحة")
        page.get_by_role("option", name="صورة اليوم لاحتفال في الساحة العامة").first.click()
        expect(page.get_by_label("الشائعة المختارة")).to_contain_text("صورة اليوم لاحتفال")
        page.get_by_role("button", name="أرفق بالشائعة").click()
        expect(page.get_by_text(f"أُرفق بالشائعة #{claim['id']} بدرجة «مؤشر قوي»")).to_be_visible()
        page.get_by_text("المكان والوقت (الشمس والظل)").click()
        page.get_by_label("رابط المكان أو الإحداثيات").fill("31.95, 35.93")
        page.get_by_label("تاريخ الصورة").fill("2026-06-21")
        page.get_by_label("طول الظل مقسومًا على ارتفاع الشيء").fill("1")
        page.get_by_role("button", name="احسب الأوقات المحتملة").click()
        expect(page.get_by_label("نتيجة المكان والوقت")).to_contain_text("ارتفاع الشمس")
        page.screenshot(path=SHOTS / "41-media-lab-archive.png", full_page=True)
        rep = ctx.request.get(f"{BASE}{page.get_by_role('link', name='تقرير التحقق').get_attribute('href')}")
        assert rep.ok and "سلسلة الحفظ" in rep.text()

        # 3) صورة فيها موقع وتاريخ: تُعرض بالعربية، والموقع يملأ حاسبة الشمس بدل عمّان الافتراضية
        page.goto(f"{BASE}/media-lab")
        page.get_by_role("button", name="جرّب بمثال").click()
        where = page.get_by_label("متى وأين التُقطت")
        expect(where).to_contain_text("15/1/2026، 10:30 ص", timeout=60000)
        expect(where.get_by_role("link", name="افتح في الخريطة")).to_be_visible()
        expect(page.get_by_label("خط العرض")).to_have_value("31.95")
        expect(page.get_by_label("خط الطول")).to_have_value("35.93")
        expect(page.get_by_label("تاريخ الصورة")).to_have_value("15/1/2026")  # حقل التاريخ يوم/شهر/سنة
        page.screenshot(path=SHOTS / "43-media-lab-gps.png", full_page=True)
        # الملف نفسه مرة ثانية: السجل نفسه
        first = page.url
        page.get_by_role("button", name="ملف جديد").click()
        page.get_by_role("button", name="جرّب بمثال").click()
        page.wait_for_url(first)

        # 4) مختبر الصور يقبل التسجيل الصوتي ويحوّله إلى مختبر الصوت
        page.goto(f"{BASE}/media-lab")
        page.get_by_label("الملف", exact=True).set_input_files(str(tmp / "rec.wav"))
        page.wait_for_url(re.compile(r".*/audio-lab/\d+"), timeout=60000)
        expect(page.get_by_role("img", name="موجة الصوت")).to_be_visible(timeout=60000)
        expect(page.get_by_role("heading", name="تفريغ الكلام إلى نص (غير مفعّل بعد)")).to_be_visible()
        expect(page.get_by_text("صوتي»")).to_have_count(0)
        expect(page.get_by_text("تحليل الضغط والبيانات الوصفية")).to_have_count(0)
        expect(page.locator("[data-check=synthetic]")).to_contain_text("لا يُعطى حكم")
        page.screenshot(path=SHOTS / "42-audio-lab.png", full_page=True)

        # 5) «شوهدت من قبل»: نسخة مصغّرة ومضغوطة (كما يفعل واتساب) من صورة هي دليل في ادّعاء الخطوة 2
        (tmp / "wa.jpg").write_bytes(scene_jpeg((480, 315), 55))
        page.goto(f"{BASE}/media-lab")
        page.get_by_label("الملف", exact=True).set_input_files(str(tmp / "wa.jpg"))
        seen = page.locator("[data-origin] [data-seen-before]")
        expect(seen).to_contain_text(f"الشائعة #{claim['id']}", timeout=60000)
        expect(seen).to_contain_text("شبيهة جدًا")
        expect(page.locator("[data-origin]").get_by_role("link", name="افحص في SynthID Detector")).to_be_visible()
        expect(page.get_by_role("link", name="تحقق من شهادة المحتوى (Content Credentials Verify)")).to_be_visible()
        # الفحوص الفنية مطوية، وكل جملة مرة واحدة
        expect(page.locator("[data-tech-checks]")).to_be_visible()
        expect(page.locator("[data-check=c2pa]")).to_be_hidden()
        page.screenshot(path=SHOTS / "44-media-lab-seen-before.png", full_page=True)
        # من الدليل في البطاقة: «اختر الادّعاء» ممتلئ، و«وجدتُها منشورة قبل…» يُرفق دليلًا بدرجته
        mid = re.search(r"/media-lab/(\d+)", page.url).group(1)
        page.goto(f"{BASE}/media-lab/{mid}?claim={claim['id']}")
        origin = page.locator("[data-origin]")
        expect(origin.get_by_label("الشائعة المختارة")).to_contain_text("صورة اليوم لاحتفال", timeout=30000)
        origin.get_by_role("button", name="وجدتُها منشورة قبل…").click()
        origin.get_by_label("رابط المنشور الأقدم").fill("https://example.com/2019/festival")
        origin.get_by_label("تاريخ النشر").fill("15/3/2019")
        origin.get_by_role("button", name="احفظ").click()
        expect(origin.get_by_role("status").filter(has_text="مؤشر قوي")).to_be_visible(timeout=30000)
        # الإدخال الذكي: الصورة نفسها تُظهر الشريط نفسه، و«سجّلها شائعة وأرفقها» خطوة واحدة
        page.goto(f"{BASE}/")
        page.get_by_label("الإدخال الذكي", exact=True).locator("input[type=file]").set_input_files(str(tmp / "wa.jpg"))
        expect(page.locator("[data-seen-before]")).to_contain_text(f"الشائعة #{claim['id']}", timeout=30000)
        page.get_by_role("button", name=re.compile("سجّلها شائعة وأرفقها")).click()
        page.get_by_label("ما الذي يُقال عن هذا الملف؟ اكتبه جملة واحدة كما ورد.").fill("صورة احتفال في الساحة العامة مساء أمس")
        page.get_by_role("button", name="سجّل الشائعة وأرفق الملف").click()
        page.wait_for_url(re.compile(r".*/claims/\d+"), timeout=60000)
        expect(page.get_by_label("الأدلة").locator("[data-evidence]")).to_have_count(1, timeout=30000)
        # الإدارة: قائمة الجهات الموثوقة لشهادة المصدر مضمَّنة
        page.goto(f"{BASE}/admin/assistant/lab")  # «المساعد الذكي ← أدوات المختبر» (E5)
        expect(page.locator("[data-c2pa-trust]")).to_contain_text("القائمة الرسمية", timeout=30000)
        expect(page.locator("[data-lab-tools]")).to_contain_text("مطفأة")
        page.screenshot(path=SHOTS / "45-admin-lab-tools.png", full_page=True)
        mob = browser.new_context(viewport={"width": 390, "height": 844}, ignore_https_errors=INSECURE, storage_state=ctx.storage_state())
        mp = mob.new_page()
        mp.goto(f"{BASE}/media-lab/{mid}")
        expect(mp.locator("[data-seen-before]")).to_be_visible(timeout=30000)
        w = mp.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
        assert w[0] <= w[1] + 1, f"المختبر على الهاتف أعرض من الشاشة {w}"
        mp.screenshot(path=SHOTS / "46-media-lab-seen-390.png", full_page=True)
        mob.close()
        browser.close()
    print("E2E المختبرات: كل الخطوات نجحت")
    return 0


if __name__ == "__main__":
    sys.exit(main())
