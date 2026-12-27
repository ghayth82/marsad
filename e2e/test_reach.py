"""الوصول والتفاعل وأدوات التحقق الجديدة (K6، 25 ديسمبر) من الواجهة: «الوصول والتفاعل» في الإدارة، «أثر هذا الحكم» والبطاقة
الطولية 4:5 و«انسخ النص البديل» ورمز التحقق، صفحة الحكم العامة على هاتف حقيقي (المشاركة و«هل ساعدك هذا؟» ومعاينة الرابط)،
«تحقق من بطاقة»، «من نحن ومنهجيتنا»، «تنبيه مسبق»، «أدوات الصور الإضافية» (قارن صورتين، الظل، YouTube، المعالم)،
«فحوص إضافية ومكبّر»، «البث الصوتي»، و«مواقع يديرها الطرف نفسه؟». على 1440 و390. يعمل بعد test_foundation."""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}
EDITOR = {"email": "editor-reach@example.com", "password": "editor-password-1"}
PHONE = {"viewport": {"width": 360, "height": 740}, "is_mobile": True, "device_scale_factor": 2, "has_touch": True,
         "user_agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36"}


def _jpg(seed: int, crop: bool = False) -> bytes:
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (480, 320), (240, 240, 235))
    d = ImageDraw.Draw(im)
    for i in range(24):
        x, y = (i * 37 + seed * 13) % 440, (i * 53 + seed * 7) % 280
        d.rectangle([x, y, x + 30 + i % 20, y + 20 + i % 30], fill=((i * 40) % 255, (i * 90) % 255, (i * 20 + seed) % 255))
    if crop:
        im = im.crop((60, 0, 480, 320))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=85)
    return b.getvalue()


def user(browser, admin_ctx, who, role, name):
    c = browser.new_context(viewport={"width": 1440, "height": 900}, ignore_https_errors=INSECURE)
    if not c.request.post(f"{BASE}/api/auth/login", data=who, headers=H).ok:
        inv = admin_ctx.request.post(f"{BASE}/api/admin/users", data={"email": who["email"], "full_name": name,
                                                                     "roles": [{"key": role}]}, headers=H).json()
        assert c.request.post(f"{BASE}/api/invite/accept", data={"token": inv["invite_token"], "password": who["password"]}, headers=H).ok
    return c


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(ignore_https_errors=INSECURE, viewport={"width": 1440, "height": 900})
        if ctx.request.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert ctx.request.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert ctx.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        rq = ctx.request
        assert rq.put(f"{BASE}/api/admin/public-pages", data={"verdict_pages": True, "tip_form": True}, headers=H).ok
        cid = rq.post(f"{BASE}/api/claims", data={"text": "عاجل: مصدر مطلع يؤكد انهيار جسر عبدون الليلة، انشروها قبل الحذف"}, headers=H).json()["id"]
        assert rq.post(f"{BASE}/api/claims/{cid}/verdict", headers=H, data={
            "label": "مفبرك", "evidence_grade": "مؤشر قوي", "explanation": "الجسر سليم ومفتوح، والصورة من حادث في بلد آخر عام 2019."}).ok
        ed = user(browser, ctx, EDITOR, "editor", "محرّر الوصول")
        ed.request.post(f"{BASE}/api/prepublish/claim/{cid}/override", data={"reason": "تهيئة الفحص الآلي"}, headers=H)
        assert ed.request.post(f"{BASE}/api/claims/{cid}/approve", data={"approve": True}, headers=H).ok
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        # ---- الإدارة: الوصول والتفاعل
        page.goto(f"{BASE}/admin/public/pages")
        box = page.locator("[data-reach-admin]")
        expect(box.get_by_role("heading", name="الوصول والتفاعل")).to_be_visible()
        rq.put(f"{BASE}/api/reach/settings", data={"about_page": False, "public_search": False}, headers=H)  # بداية ثابتة ولو أُعيد الفحص
        page.reload()
        box.get_by_label("صفحة «من نحن ومنهجيتنا» العامة", exact=False).check()
        expect(box.get_by_text("حُفظ.")).to_be_visible()
        box.get_by_label("«ابحث في أحكامنا» للجمهور", exact=False).check()
        page.wait_for_timeout(600)
        st = rq.get(f"{BASE}/api/reach/settings", headers=H).json()
        assert st["about_page"] and st["public_search"], st
        page.screenshot(path=SHOTS / "k6-01-reach-admin.png", full_page=True)

        # ---- بطاقة الشائعة: إشارات التلاعب، النشر، أثر الحكم، البطاقة 4:5 والنص البديل
        page.goto(f"{BASE}/claims/{cid}")
        page.get_by_role("tab", name="العمل").click()  # إشارات التلاعب في «المزيد ← العمل»
        cues = page.locator("[data-cues]")
        expect(cues).to_be_visible()
        cues.locator("summary").click()
        expect(cues.locator("mark[data-cue]").first).to_be_visible()
        page.get_by_role("tab", name="النشر").click()
        page.locator("[data-verdict-page]").get_by_role("button", name="انشر صفحة الحكم").click()
        expect(page.locator("[data-verdict-page] a[dir='ltr']").first).to_be_visible()
        path = page.locator("[data-verdict-page] a[dir='ltr']").first.get_attribute("href").split(BASE.split("//")[1], 1)[-1]
        path = path[path.index("/public/"):]
        page.reload()
        page.get_by_role("tab", name="النشر").click()
        imp = page.locator("[data-impact]")
        expect(imp).to_be_visible()
        expect(imp.locator("[data-og-card]")).to_contain_text("صورة معاينة الرابط جاهزة", timeout=15000)
        card = page.locator("[data-result-card]")
        card.get_by_role("button", name="طولية 4:5").click()
        expect(card.get_by_role("button", name="نزّل البطاقة (طولية 4:5", exact=False)).to_be_visible()
        expect(card.locator("[data-alt-copy]")).to_be_visible()
        with page.expect_download() as dl:
            card.get_by_role("button", name="نزّل البطاقة", exact=False).click()
        raw = Path(dl.value.path()).read_bytes()
        assert raw[:4] == b"\x89PNG" and b"iTXt" in raw[:4000], "النص البديل داخل ملف البطاقة"
        page.screenshot(path=SHOTS / "k6-02-impact-card.png", full_page=True)
        codes = rq.get(f"{BASE}/api/reach/claims/{cid}", headers=H).json()["codes"]
        assert codes, "رمز التحقق صدر مع التنزيل"

        # ---- صفحة الحكم على هاتف حقيقي (360، is_mobile): لا تتسع، المشاركة و«هل ساعدك هذا؟»
        ph = browser.new_context(ignore_https_errors=INSECURE, **PHONE)
        pp = ph.new_page()
        pp.goto(f"{BASE}{path}?c=qr")
        expect(pp.locator("h1")).to_contain_text("مفبرك")
        expect(pp.locator("[data-def]")).to_contain_text("مختلق عمدًا من أساسه")
        expect(pp.locator("[data-share]")).to_contain_text("أرسلها لمن أرسل لك الشائعة")
        assert pp.locator("meta[property='og:image']").count() == 1, "معاينة الرابط بصورة البطاقة"
        sw, iw = pp.evaluate("[document.documentElement.scrollWidth, innerWidth]")
        assert sw <= iw, (sw, iw)
        pp.screenshot(path=SHOTS / "k6-03-verdict-mobile.png", full_page=True)
        pp.locator("[data-feedback]").get_by_label("أين وصلتك الشائعة؟", exact=False).select_option("wa")
        pp.locator("[data-feedback]").get_by_role("button", name="نعم").click()
        expect(pp.locator("[data-feedback]")).to_contain_text("شكرًا لك")
        pp.goto(f"{BASE}/public/check?code={codes[0]['code']}")
        expect(pp.get_by_text("هذه البطاقة صادرة عنّا", exact=False)).to_be_visible()
        pp.screenshot(path=SHOTS / "k6-04-check-mobile.png", full_page=True)
        pp.goto(f"{BASE}/public/about")
        expect(pp.get_by_role("heading", name="ماذا تعني أحكامنا")).to_be_visible()
        sw, iw = pp.evaluate("[document.documentElement.scrollWidth, innerWidth]")
        assert sw <= iw, (sw, iw)
        pp.screenshot(path=SHOTS / "k6-05-about-mobile.png", full_page=True)
        pp.goto(f"{BASE}/public/search?q=انهيار جسر عبدون الليلة")
        expect(pp.locator("[data-matches]")).to_contain_text("مفبرك")
        imp_n = rq.get(f"{BASE}/api/reach/claims/{cid}", headers=H).json()["impact"]
        assert imp_n["helpful_yes"] == 1 and imp_n["views"] >= 1 and imp_n["via"].get("رمز QR") == 1, imp_n

        # ---- تنبيه مسبق
        page.goto(f"{BASE}/prebunk")
        expect(page.get_by_role("heading", name="تنبيه مسبق: توقّعوا هذه الشائعة")).to_be_visible()
        page.get_by_label("العنوان").fill("قبل نتائج التوجيهي: روابط النتائج المزيفة")
        page.get_by_label("الحيلة").select_option("short_link")
        page.get_by_label("النص (الحقيقة أولًا)").fill("كل عام تنتشر روابط تزعم عرض النتائج قبل موعدها. النتائج تُعلن على الموقع الرسمي فقط.")
        page.get_by_role("button", name="احفظ المسودة").click()
        expect(page.locator("[data-prebunk='draft']").first).to_be_visible()
        page.screenshot(path=SHOTS / "k6-06-prebunk.png", full_page=True)
        edp = ed.new_page()
        edp.goto(f"{BASE}/prebunk")
        edp.locator("[data-prebunk='draft']").first.get_by_role("button", name="اعتمد وانشر").click()
        expect(edp.locator("[data-prebunk='approved']").first.get_by_role("link", name="الصفحة العامة")).to_be_visible()
        pub = edp.locator("[data-prebunk='approved']").first.get_by_role("link", name="الصفحة العامة").get_attribute("href")
        pp.goto(f"{BASE}{pub}")
        expect(pp.get_by_text("كيف تتحقق بنفسك في دقيقة", exact=False)).to_be_visible()
        pp.screenshot(path=SHOTS / "k6-07-prebunk-mobile.png", full_page=True)

        # ---- المختبر: فحوص إضافية ومكبّر، وقارن صورتين
        a = rq.post(f"{BASE}/api/labs/media", multipart={"file": {"name": "أصل.jpg", "mimeType": "image/jpeg", "buffer": _jpg(1)}}, headers=H).json()["id"]
        b = rq.post(f"{BASE}/api/labs/media", multipart={"file": {"name": "مشتبه.jpg", "mimeType": "image/jpeg", "buffer": _jpg(1, True)}}, headers=H).json()["id"]
        page.goto(f"{BASE}/media-lab/{b}")
        ex = page.locator("[data-image-extras]")
        expect(ex).to_be_visible()
        ex.get_by_role("button", name="×4").click()
        ex.locator("[data-forensics]").click()
        expect(ex.get_by_text("حُفظت آخر مرة غالبًا", exact=False)).to_be_visible(timeout=20000)
        page.screenshot(path=SHOTS / "k6-08-image-extras.png", full_page=True)
        page.goto(f"{BASE}/lab-tools/compare?a={a}&b={b}")
        cmp_ = page.locator("[data-compare]")
        cmp_.get_by_label("الأصل").select_option(str(a))
        cmp_.get_by_label("المشتبه بها").select_option(str(b))
        cmp_.get_by_role("button", name="قارن").click()
        expect(cmp_.get_by_text("قُصّت", exact=False)).to_be_visible(timeout=30000)
        cmp_.get_by_role("button", name="شريط منزلق").click()
        expect(cmp_.locator("[data-slider]")).to_be_visible()
        page.screenshot(path=SHOTS / "k6-09-compare.png", full_page=True)
        page.goto(f"{BASE}/lab-tools/youtube")
        page.get_by_label("رابط الفيديو").fill("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        page.get_by_role("button", name="اعرض الصور المصغّرة").click()
        expect(page.locator("[data-youtube] figure")).to_have_count(5)
        page.goto(f"{BASE}/lab-tools/landmarks")
        expect(page.get_by_text("البحث بالمعالم متوقف", exact=False)).to_be_visible()
        page.goto(f"{BASE}/lab-tools/shadow")
        expect(page.get_by_role("heading", name="أين قد تكون الصورة؟ (من الظل)")).to_be_visible()

        # ---- البث الصوتي وأدوات التحقق والتقييم
        page.goto(f"{BASE}/audio-sources")
        expect(page.get_by_role("heading", name="البث الصوتي: إذاعة وبودكاست وبث مباشر")).to_be_visible()
        page.get_by_role("button", name="بث مباشر").click()
        page.get_by_label("الاسم").fill("برنامج الصباح")
        page.get_by_label("رابط البث", exact=False).fill("https://radio.example.org/live.mp3")
        page.get_by_label("نوافذ التسجيل", exact=False).fill("07:00-10:00")
        page.get_by_role("button", name="أضف", exact=True).click()
        expect(page.locator("[data-audio-source]").first).to_contain_text("برنامج الصباح")
        page.screenshot(path=SHOTS / "k6-10-audio-sources.png", full_page=True)
        page.goto(f"{BASE}/tools")
        for k in ("prebunk", "lab-tools"):
            expect(page.locator(f"[data-desk-link='{k}']")).to_be_visible()
        page.goto(f"{BASE}/ratings")
        expect(page.locator("[data-site-networks]")).to_be_visible()

        # ---- 390
        m = browser.new_context(ignore_https_errors=INSECURE, viewport={"width": 390, "height": 844})
        m.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H)
        mp = m.new_page()
        mp.on("pageerror", lambda e: errors.append(str(e)))
        for url, shot in ((f"/claims/{cid}", "k6-11-claim-390.png"), ("/prebunk", "k6-12-prebunk-390.png"), ("/lab-tools/compare", "k6-13-labtools-390.png"),
                          ("/admin/public/pages", "k6-14-admin-390.png")):
            mp.goto(f"{BASE}{url}")
            if url.startswith("/claims"):
                mp.get_by_role("tab", name="النشر").click()
                expect(mp.locator("[data-impact]")).to_be_visible()
            mp.wait_for_timeout(400)
            sw, iw = mp.evaluate("[document.documentElement.scrollWidth, innerWidth]")
            assert sw <= iw + 1, (url, sw, iw)
            mp.screenshot(path=SHOTS / shot, full_page=True)
        assert not errors, errors
        browser.close()
    print("E2E الوصول والتفاعل: كل الخطوات نجحت")
    return 0


if __name__ == "__main__":
    sys.exit(main())
