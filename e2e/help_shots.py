"""صور الخطوات لصفحات المهام في «الدليل» (بطاقات الخطوات المصوّرة): تُلتقط من البرنامج نفسه على قاعدة فارغة،
وتُحفظ في frontend/public/help/<المهمة>-<الرقم>.jpg (JPEG صغيرة، دون خدمة خارجية). تُعاد بعد كل تغيير في الشاشات:

    MARSAD_E2E_URL=http://localhost:8000 python e2e/help_shots.py

الخادم على قاعدة فارغة (ينشئ السكربت المدير والزملاء والمثال). لا يُرسل شيء خارج الجهاز."""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
OUT = Path(os.environ.get("MARSAD_HELP_SHOTS", Path(__file__).resolve().parent.parent / "frontend" / "public" / "help"))
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}
EDITOR = {"email": "editor-help@example.com", "password": "editor-password-1"}
TEACHER = {"email": "teacher-help@example.com", "password": "teacher-password-1"}
VIEW = {"width": 960, "height": 640}


def shot(page, name: str, target=None) -> None:
    """صورة الخطوة: العنصر المعني وحده، أو منطقة المحتوى الظاهرة (دون القائمة الجانبية) بعد انتهاء التحميل."""
    OUT.mkdir(parents=True, exist_ok=True)
    for t in ("جارٍ التحميل", "يُحمَّل…"):
        try:
            expect(page.get_by_text(t, exact=False)).to_have_count(0, timeout=15000)
        except AssertionError:
            pass
    page.wait_for_timeout(400)
    if target is not None:
        target.scroll_into_view_if_needed()
        target.screenshot(path=str(OUT / f"{name}.jpg"), type="jpeg", quality=58)
    else:
        box = page.locator("div.main").bounding_box()
        clip = {"x": box["x"], "y": 0, "width": box["width"], "height": VIEW["height"]} if box else None
        page.screenshot(path=str(OUT / f"{name}.jpg"), type="jpeg", quality=58, **({"clip": clip} if clip else {}))
    print("✓", name)


def account(browser, admin_ctx, who, role, name):
    c = browser.new_context(viewport=VIEW, locale="ar")
    if not c.request.post(f"{BASE}/api/auth/login", data=who, headers=H).ok:
        inv = admin_ctx.request.post(f"{BASE}/api/admin/users", data={"email": who["email"], "full_name": name, "roles": [{"key": role}]},
                                     headers=H).json()
        assert c.request.post(f"{BASE}/api/invite/accept", data={"token": inv["invite_token"], "password": who["password"]}, headers=H).ok
    c.request.patch(f"{BASE}/api/me/preferences", data={"tour_done": True, "appearance": {"hints": False}}, headers=H)
    return c


def png_bytes() -> bytes:
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (640, 420), (120, 150, 180))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 300, 640, 420], fill=(70, 90, 120))
    d.ellipse([440, 40, 540, 140], fill=(240, 220, 160))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport=VIEW, locale="ar")
        if ctx.request.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert ctx.request.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert ctx.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        ctx.request.patch(f"{BASE}/api/me/preferences", data={"tour_done": True, "appearance": {"hints": False}}, headers=H)
        page = ctx.new_page()

        # ---- الإعداد الأول (المدير)
        page.goto(BASE)
        expect(page.locator("[data-banner=setup]")).to_be_visible()
        shot(page, "setup-1")
        page.goto(f"{BASE}/admin/health#setup")
        wz = page.locator("[data-setup-wizard]")
        expect(wz).to_be_visible()
        wz.get_by_label("الاسم").fill("غرفة أخبار الشمال")
        wz.get_by_label("رابط موقعكم (اختياري)").fill("https://north.example")
        shot(page, "setup-2", wz)
        wz.get_by_role("button", name="احفظ").click()
        wz.get_by_role("button", name="2. نسخة على قرص آخر").click()
        shot(page, "setup-3", wz)
        wz.get_by_role("button", name="3. عبارة مرور النسخ").click()
        shot(page, "setup-4", wz)
        wz.get_by_role("button", name="4. من يعتمد الأحكام").click()
        shot(page, "setup-5", wz)

        # ---- المصادر
        page.goto(f"{BASE}/sources")
        expect(page.locator("[data-sources-empty]")).to_be_visible()
        shot(page, "sources-1")
        page.get_by_role("button", name="الصق رابطًا").click()
        page.get_by_label("رابط المصدر").fill("https://example.org/news")
        shot(page, "sources-2")
        shot(page, "sources-3")

        # ---- رسالة واتساب في «وضع المهمة»
        page.goto(BASE)
        expect(page.locator("[data-goals]")).to_be_visible()
        shot(page, "whatsapp-1", page.locator("[data-goals]"))
        page.goto(f"{BASE}/mission?job=whatsapp")
        page.get_by_label("النص المتداول").fill("عاجل: وزارة التربية تعلن تعطيل المدارس غدًا في كل المحافظات بسبب المنخفض، انشروها\n(تمت إعادة توجيهه عدة مرات)")
        shot(page, "whatsapp-2", page.locator("[data-step='1']"))
        page.get_by_role("button", name="سجّلها شائعة").click()
        step2 = page.locator("[data-step='2']")
        expect(step2.get_by_label("ما هو")).to_be_visible()
        step2.get_by_label("ما هو").fill("بيان وزارة التربية على موقعها ينفي التعطيل")
        step2.get_by_label("الرابط").fill("https://moe.example/statement")
        shot(page, "whatsapp-3", step2)
        step2.get_by_role("button", name="أضف الدليل").click()
        step3 = page.locator("[data-step='3']")
        step3.get_by_label("الحكم").select_option("مفبرك")
        step3.get_by_label("درجة الدليل").select_option("مؤشر قوي")
        step3.get_by_label("السبب في سطر واحد").fill("الوزارة نفت التعطيل في بيان رسمي على موقعها")
        shot(page, "whatsapp-4", step3)
        step3.get_by_role("button", name="اقترح الحكم").click()
        expect(page.locator("[data-step='4']").get_by_role("status").first).to_be_visible()
        shot(page, "whatsapp-5", page.locator("[data-step='4']"))

        # ---- الاعتماد (محرّر آخر)
        ed = account(browser, ctx, EDITOR, "editor", "سلمى المحرّرة").new_page()
        ed.goto(f"{BASE}/claims/desk")
        ed.wait_for_load_state("networkidle")
        shot(ed, "approve-1")
        ed.keyboard.press("Enter")
        ed.wait_for_timeout(800)
        shot(ed, "approve-2")
        ed.goto(f"{BASE}/rumors")
        ed.get_by_role("link").filter(has_text="تعطيل المدارس").first.click()
        expect(ed.locator('section[aria-label="قرار الصحفي"]')).to_be_visible(timeout=20000)  # صندوق العمل
        shot(ed, "approve-3")
        shot(ed, "approve-4", ed.locator('section[aria-label="قرار الصحفي"]'))
        ed.get_by_role("tab", name="النشر").click()
        shot(ed, "approve-5")

        # ---- الصور
        page.goto(f"{BASE}/media-lab")
        shot(page, "image-1")
        page.locator("input[type=file]").first.set_input_files({"name": "فيضان.jpg", "mimeType": "image/jpeg", "buffer": png_bytes()})
        page.wait_for_url("**/media-lab/*", timeout=60000)
        page.wait_for_load_state("networkidle")
        shot(page, "image-2")
        page.mouse.wheel(0, 700)
        shot(page, "image-3")
        page.mouse.wheel(0, 900)
        shot(page, "image-4")

        # ---- الأرشفة
        page.goto(BASE)
        shot(page, "archive-1", page.locator("[data-goals]"))
        page.goto(f"{BASE}/mission?job=archive")
        page.get_by_label("رابط الصفحة").fill(f"{BASE}/certificate/verify/MRS-EXAMPLE")
        shot(page, "archive-2", page.locator("[data-step='1']"))
        page.locator("[data-step='1'] button.btn.pri").click()
        page.wait_for_timeout(4000)
        shot(page, "archive-3")

        # ---- الصف في أسبوعه الأول (المدرّس)
        tc = account(browser, ctx, TEACHER, "teacher", "ليلى المدرّسة")
        t = tc.new_page()
        t.goto(f"{BASE}/training/classes")
        t.get_by_label("اسم الصف").fill("التحقق الرقمي — الشعبة 1")
        shot(t, "class-week1-1")
        t.get_by_role("button", name="إنشاء الصف").click()
        t.wait_for_url("**/training/classes/*")
        t.get_by_role("button", name="اعرض للصف").click()
        expect(t.locator("[data-show-class]")).to_be_visible()
        shot(t, "class-week1-2")
        t.keyboard.press("Escape")
        t.get_by_role("button", name="واجب جديد").click()
        t.wait_for_timeout(600)
        shot(t, "class-week1-3")
        t.get_by_role("tab", name="لوحة الحصة").click()
        expect(t.locator("[data-class-board]")).to_be_visible()
        shot(t, "class-week1-4")
        browser.close()
    print("الصور في", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
