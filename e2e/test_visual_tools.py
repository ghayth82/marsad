"""فحص المتصفح لأدوات التحقق البصري (إضافات 8 ديسمبر، ز1):
«ابحث عن أصل الصورة» لصورة محلية (صفحات الرفع، دون أي طلب إلى المحركات) ولدليل برابط عام (روابط البحث بالرابط)،
لقطات الفيديو مع البحث و«أرفقها دليلًا»، و«المكان والوقت» من رابط خريطة وقرص الظل حتى إرفاق الحساب بادّعاء.
على 1440 و390."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
CHROME = os.environ.get("MARSAD_E2E_CHROME")
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}
ENGINE_HOSTS = ("google.", "yandex.", "tineye.", "bing.")


def no_overflow(page, where: str):
    w = page.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
    assert w[0] <= w[1] + 1, f"{where}: الصفحة أعرض من الشاشة {w}"


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    video = tmp / "فيديو الفيضان.mp4"
    if shutil.which("ffmpeg"):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=12:size=320x240:rate=10", "-pix_fmt", "yuv420p",
                        "-c:v", "libx264", "-preset", "veryfast", str(video)], check=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, ignore_https_errors=INSECURE)
        ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=BASE)
        outside: list[str] = []
        ctx.on("request", lambda r: outside.append(r.url) if any(h in r.url for h in ENGINE_HOSTS) else None)
        page = ctx.new_page()
        if ctx.request.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert ctx.request.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert ctx.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        claim = ctx.request.post(f"{BASE}/api/claims", data={"text": "صورة الطابور أمام المخبز التقطت ظهر اليوم في عمّان"}, headers=H).json()

        # 1) صورة محلية: «ابحث عن أصل الصورة» يعرض صفحات الرفع ولا يرسل شيئًا
        page.goto(f"{BASE}/media-lab")
        page.get_by_role("button", name="جرّب بمثال").click()
        origin = page.get_by_label("البحث عن أصل الصورة")
        expect(origin).to_be_visible(timeout=60000)
        origin.get_by_role("button", name="ابحث عن أصل الصورة").click()
        panel = origin.get_by_role("region", name="البحث العكسي عن أصل الصورة")
        expect(panel).to_contain_text("على جهازك فقط")
        for name, href in (("Google Lens", "https://images.google.com/"), ("Yandex", "https://yandex.com/images/"),
                           ("TinEye", "https://tineye.com/"), ("Bing", "https://www.bing.com/visualsearch")):
            link = panel.get_by_role("link", name=name, exact=True)
            expect(link).to_have_attribute("href", href)
            expect(link).to_have_attribute("target", "_blank")
        dl = panel.get_by_role("link", name="نزّل الصورة")
        assert dl.get_attribute("download", timeout=5000).endswith(".jpg")
        assert ctx.request.get(f"{BASE}{dl.get_attribute('href')}").ok
        panel.get_by_role("button", name="انسخ الصورة").click()
        expect(panel.get_by_role("status")).to_be_visible()
        page.screenshot(path=SHOTS / "60-reverse-local.png", full_page=True)

        # 2) المكان والوقت: من رابط خريطة، وقرص الظل، وطول الظل، والوقت المدّعى
        pt = page.get_by_label("المكان والوقت", exact=True)
        expect(page.get_by_label("خط العرض")).to_have_value("31.95")  # من بيانات الصورة
        pt.get_by_label("رابط المكان أو الإحداثيات").fill("https://www.google.com/maps/place/Amman/@31.9539494,35.910635,13z/data=!3m1!4b1!8m2!3d31.9539494!4d35.910635")
        expect(pt).to_contain_text("فُهم المكان: 31.9539494")
        expect(page.get_by_label("خط الطول")).to_have_value("35.910635")
        expect(pt.get_by_role("link", name="افتح المكان في OpenStreetMap")).to_have_attribute("href", "https://www.openstreetmap.org/?mlat=31.953949&mlon=35.910635#map=17/31.953949/35.910635")
        pt.get_by_label("رابط المكان أو الإحداثيات").fill("https://maps.app.goo.gl/xyz")
        expect(pt).to_contain_text("رابط مختصر")
        pt.get_by_label("تاريخ الصورة").fill("2026-06-21")
        dial = pt.get_by_role("slider", name="قرص اتجاه الظل")
        box = dial.bounding_box()
        dial.click(position={"x": 8, "y": box["height"] / 2})  # يسار القرص = غرب
        expect(pt.get_by_label("اتجاه الظل بالدرجات")).to_have_value("270")
        dial.press("ArrowRight")
        expect(pt.get_by_label("اتجاه الظل بالدرجات")).to_have_value("275")
        pt.get_by_label("طول الظل مقسومًا على ارتفاع الشيء").fill("1")
        pt.get_by_label("الوقت المدّعى").fill("13:00")
        pt.get_by_role("button", name="احسب الأوقات المحتملة").click()
        res = pt.get_by_label("نتيجة المكان والوقت")
        expect(res).to_contain_text("مؤشر (لا يكفي وحده للحكم)")
        expect(res.locator("[data-window]")).to_have_count(1)  # الظل غربًا: صباحًا فقط
        expect(res.locator("[data-window]")).to_contain_text("ص")
        expect(res.locator("[data-compare]")).to_contain_text("الوقت المدّعى (1:00 م) خارج الأوقات المحتملة")
        res.get_by_text("كيف حُسب؟").click()
        expect(res).to_contain_text("SunCalc")
        res.get_by_label("اختر الادّعاء").fill("الطابور أمام المخبز")
        res.get_by_role("option", name="صورة الطابور أمام المخبز").first.click()
        res.get_by_role("button", name="أرفق بالادّعاء").click()
        expect(res.get_by_role("status").filter(has_text="أُرفق الحساب دليلًا")).to_be_visible()
        page.screenshot(path=SHOTS / "61-place-time.png", full_page=True)

        # 3) بطاقة الادّعاء: الحساب دليل بدرجة «مؤشر»، ودليل صورة برابط عام يبحث بالرابط
        assert ctx.request.post(f"{BASE}/api/claims/{claim['id']}/evidence", headers=H,
                                data={"kind": "link", "title": "الصورة المتداولة", "url": "https://example.com/photos/bakery.jpg"}).ok
        page.goto(f"{BASE}/claims/{claim['id']}")
        ev = page.get_by_label("الأدلة")
        pt_row = ev.locator("[data-evidence]").filter(has_text="المكان والوقت")
        expect(pt_row).to_contain_text("مؤشر (لا يكفي وحده للحكم)")
        expect(pt_row).to_contain_text("خارج الأوقات المحتملة")
        pt_row.get_by_text("كيف حُسب «المكان والوقت»؟").click()
        expect(pt_row).to_contain_text("مُسح اليوم دقيقة بدقيقة")
        img_row = ev.locator("[data-evidence]").filter(has_text="الصورة المتداولة")
        img_row.get_by_role("button", name="ابحث عن أصل الصورة").click()
        lens = img_row.get_by_role("link", name="Google Lens")
        expect(lens).to_have_attribute("href", "https://lens.google.com/uploadbyurl?url=https%3A%2F%2Fexample.com%2Fphotos%2Fbakery.jpg")
        expect(img_row.get_by_role("link", name="TinEye")).to_have_attribute("href", "https://tineye.com/search?url=https%3A%2F%2Fexample.com%2Fphotos%2Fbakery.jpg")
        page.screenshot(path=SHOTS / "62-claim-reverse.png", full_page=True)

        # 4) فيديو: شبكة لقطات، بحث عكسي للقطة، وإرفاقها دليلًا، وإعادة الاستخراج بفاصل
        if video.exists():
            page.goto(f"{BASE}/media-lab")
            page.get_by_label("الملف", exact=True).set_input_files(str(video))
            page.get_by_role("button", name="افحص").click()
            grid = page.get_by_label("اللقطات المفتاحية")
            expect(grid.locator("[data-keyframe]").first).to_be_visible(timeout=120000)
            n = grid.locator("[data-keyframe]").count()
            assert 3 <= n <= 12, n
            first = grid.locator("[data-keyframe]").first
            expect(first.get_by_role("img")).to_have_js_property("complete", True)
            assert first.get_by_role("img").evaluate("i => i.naturalWidth") > 0
            first.get_by_role("button", name="ابحث عن أصل الصورة").click()
            expect(first.get_by_role("link", name="TinEye")).to_have_attribute("href", "https://tineye.com/")
            first.get_by_role("button", name="أرفقها دليلًا").click()
            first.get_by_label("اختر الادّعاء").fill("الطابور")
            first.get_by_role("option").first.click()
            first.get_by_role("button", name="أرفق", exact=True).click()
            expect(first.get_by_role("status").filter(has_text="أُرفقت دليلًا")).to_be_visible()
            grid.get_by_label("لقطة كل كم ثانية").fill("1")
            grid.get_by_role("button", name="استخرج اللقطات من جديد").click()
            expect(grid.get_by_role("button", name="استخرج اللقطات من جديد")).to_be_enabled(timeout=120000)
            expect(grid.locator("[data-keyframe]")).to_have_count(12, timeout=120000)
            page.screenshot(path=SHOTS / "63-keyframes.png", full_page=True)
            page.goto(f"{BASE}/claims/{claim['id']}")
            frame_row = page.get_by_label("الأدلة").locator("[data-evidence]").filter(has_text="لقطة من «فيديو الفيضان.mp4»")
            expect(frame_row.get_by_role("img")).to_be_visible()
            expect(frame_row.get_by_role("button", name="ابحث عن أصل الصورة")).to_be_visible()
            expect(frame_row.get_by_role("link", name="افتح في المختبر")).to_be_visible()
        else:
            print("تنبيه: ffmpeg غير مثبت، تخطّينا خطوة الفيديو")

        # 5) الهاتف 390
        m = browser.new_context(viewport={"width": 390, "height": 844}, ignore_https_errors=INSECURE, storage_state=ctx.storage_state())
        mp = m.new_page()
        mp.on("request", lambda r: outside.append(r.url) if any(h in r.url for h in ENGINE_HOSTS) else None)
        mp.goto(f"{BASE}/media-lab")
        mp.get_by_role("button", name="جرّب بمثال").click()
        o = mp.get_by_label("البحث عن أصل الصورة")
        expect(o).to_be_visible(timeout=60000)
        o.get_by_role("button", name="ابحث عن أصل الصورة").click()
        expect(o.get_by_role("link", name="Bing")).to_be_visible()
        no_overflow(mp, "المختبر على الهاتف")
        ptm = mp.get_by_label("المكان والوقت", exact=True)
        ptm.scroll_into_view_if_needed()
        ptm.get_by_label("تاريخ الصورة").fill("2026-03-20")
        ptm.get_by_label("اتجاه الظل بالكلمات").select_option(label="شمال")
        ptm.get_by_label("دقة القياس").select_option("دقيق")
        ptm.get_by_role("button", name="احسب الأوقات المحتملة").click()
        expect(ptm.get_by_label("نتيجة المكان والوقت").locator("[data-window]")).to_have_count(1)
        no_overflow(mp, "المكان والوقت على الهاتف")
        mp.screenshot(path=SHOTS / "64-visual-mobile.png", full_page=True)
        mp.goto(f"{BASE}/claims/{claim['id']}")
        expect(mp.get_by_label("الأدلة")).to_contain_text("المكان والوقت")
        no_overflow(mp, "بطاقة الادّعاء على الهاتف")
        mp.screenshot(path=SHOTS / "65-claim-mobile.png", full_page=True)
        m.close()

        assert not outside, f"طلبات إلى محركات البحث دون ضغطة: {outside[:3]}"
        browser.close()
    print("E2E أدوات التحقق البصري: كل الخطوات نجحت")
    return 0


if __name__ == "__main__":
    sys.exit(main())
