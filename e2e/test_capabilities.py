"""قدرات 24 ديسمبر من الواجهة: حماية البيانات الشخصية، المراصد الشريكة والمطابقة بالمعنى، «الأجدر بالتحقق»،
الجلسة المباشرة، وضع المهمة حتى الرد الجاهز بعد اعتماد محرّر ثانٍ، «ماذا فعلتُ اليوم»، العربية الميسّرة،
و«أول تحقق في 5 دقائق» للمتدرّب. على 1440 و390."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}
REVIEWER = {"email": "reviewer-e2e@example.com", "password": "reviewer-password-1"}
TRAINEE = {"email": "trainee-cap@example.com", "password": "trainee-password-1"}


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
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        # ---- حماية البيانات الشخصية
        page.goto(f"{BASE}/admin/security/privacy")
        expect(page.get_by_text("مراجعة محامٍ").first).to_be_visible()
        page.get_by_label("صاحب الطلب").fill("سامي العبدالله")
        page.get_by_role("button", name="سجّل الطلب").click()
        expect(page.get_by_text("سامي العبدالله").first).to_be_visible()
        page.get_by_label("وصف الحادثة").fill("فُقد حاسوب فيه نسخة من دفتر المصادر")
        page.get_by_role("button", name="سجّل حادثة الآن").click()
        expect(page.get_by_text("24 ساعة: بقي").first).to_be_visible()
        expect(page.get_by_text("72 ساعة: بقي").first).to_be_visible()
        page.screenshot(path=SHOTS / "300-privacy.png", full_page=True)

        # ---- المراصد الشريكة والمطابقة بالمعنى
        page.goto(f"{BASE}/admin/assistant/semantic")  # المطابقة بالمعنى صفحة في «المساعد الذكي» (E5)
        expect(page.get_by_role("heading", name="المطابقة بالمعنى (اللهجات والصياغات المختلفة)")).to_be_visible()
        page.goto(f"{BASE}/admin/connect/partners")
        expect(page.get_by_text("مطفأ", exact=True)).to_be_visible()
        page.get_by_role("button", name="افتح الموجز").click()
        expect(page.get_by_text("الرمز يظهر مرة واحدة")).to_be_visible()
        page.screenshot(path=SHOTS / "301-partners.png", full_page=True)
        page.get_by_role("button", name="أطفئ الموجز").click()
        expect(page.get_by_role("button", name="افتح الموجز")).to_be_visible()

        # ---- «الأجدر بالتحقق» في الرصد (أخبار من فحص الرصد إن وُجدت)
        page.goto(f"{BASE}/live")
        page.get_by_role("button", name="الأجدر بالتحقق").click()
        expect(page.get_by_role("button", name="الأجدر بالتحقق")).to_have_attribute("aria-pressed", "true")
        page.wait_for_timeout(600)
        page.screenshot(path=SHOTS / "302-live-worthy.png", full_page=True)

        # ---- الجلسة المباشرة (كتابة: التفريغ غير موصول في الفحص)
        page.goto(f"{BASE}/live-session")
        page.get_by_label("عنوان الجلسة").fill("مؤتمر وزارة العمل")
        page.get_by_role("button", name="ابدأ بالكتابة أو اللصق").click()
        expect(page.get_by_role("heading", name="مؤتمر وزارة العمل")).to_be_visible()
        page.get_by_label("نص يُضاف إلى الجلسة").fill("نرحب بكم جميعًا في هذا المؤتمر. ارتفعت نسبة البطالة إلى 22% هذا العام حسب وزارة العمل.")
        page.get_by_role("button", name="أضف", exact=True).click()
        expect(page.get_by_text("يستحق التحقق:")).to_be_visible()
        page.locator("[data-segment]").filter(has_text="البطالة").get_by_role("button", name="سجّلها شائعة").click()
        expect(page.get_by_text("سُجّلت شائعة")).to_be_visible()
        page.screenshot(path=SHOTS / "303-live-session.png", full_page=True)

        # ---- وضع المهمة: رسالة واتساب حتى الرد الجاهز
        # نص الاعتماد يتبع قاعدة الجهة: المراجعة الثنائية مفعّلة هنا صراحةً (لا تُترك لما فعلته الفحوص السابقة)
        fe_before = ctx.request.get(f"{BASE}/api/admin/settings/four-eyes").json()["enabled"]
        assert ctx.request.put(f"{BASE}/api/admin/settings/four-eyes", data={"enabled": True}, headers=H).ok
        page.goto(f"{BASE}/mission?job=whatsapp")
        page.get_by_label("النص المتداول").fill("عاجل: قرار بإغلاق جميع المدارس في المملكة غدًا بسبب العاصفة، انشروها")
        page.get_by_role("button", name="سجّلها شائعة").click()
        link = page.locator("[data-step='1'] a").first
        expect(link).to_be_visible()
        cid = int(link.inner_text().split("#")[1])
        page.get_by_label("ما هو").fill("بيان وزارة التربية")
        page.get_by_label("الرابط").fill("https://moe.example.gov/notice")
        page.get_by_role("button", name="أضف الدليل").click()
        page.get_by_label("السبب في سطر واحد").fill("لم يصدر أي قرار بالإغلاق عن الوزارة اليوم")
        page.get_by_role("button", name="اقترح الحكم").click()
        expect(page.get_by_text("يبقى مسودة حتى يعتمده محرّر")).to_be_visible()
        expect(page.get_by_text("الحكم مسودة حتى يعتمده محرّر غير كاتبه (المراجعة الثنائية)")).to_be_visible()
        # كاتب الحكم لا يعتمده بنفسه، ومحرّر آخر يعتمده
        assert not ctx.request.post(f"{BASE}/api/claims/{cid}/approve", data={"approve": True}, headers=H).ok
        rv = user(browser, ctx, REVIEWER, "editor", "المراجع")
        rv.request.post(f"{BASE}/api/prepublish/claim/{cid}/override", data={"reason": "تهيئة الفحص الآلي"}, headers=H)
        assert rv.request.post(f"{BASE}/api/claims/{cid}/approve", data={"approve": True}, headers=H).ok
        assert ctx.request.put(f"{BASE}/api/admin/settings/four-eyes", data={"enabled": fe_before}, headers=H).ok
        page.get_by_role("button", name="تحقّق من الاعتماد").click()
        expect(page.get_by_role("button", name="انسخ نص واتساب")).to_be_visible()
        expect(page.get_by_text("من 280 حرفًا")).to_be_visible()
        page.screenshot(path=SHOTS / "304-mission.png", full_page=True)

        # الردود الجاهزة على بطاقة الادّعاء، بعد بطاقة النتيجة
        page.goto(f"{BASE}/claims/{cid}")
        page.get_by_role("tab", name="النشر").click()
        expect(page.get_by_role("heading", name="ردود جاهزة للنشر")).to_be_visible()
        page.get_by_role("button", name="الليلي").click()
        page.screenshot(path=SHOTS / "305-reply-templates.png", full_page=True)

        # ---- ماذا فعلتُ اليوم
        page.goto(f"{BASE}/my-day")
        expect(page.get_by_role("heading", name="ماذا فعلتُ اليوم")).to_be_visible()
        expect(page.get_by_role("heading", name="شائعات عملتَ عليها", exact=False).first).to_be_visible()
        page.screenshot(path=SHOTS / "306-my-day.png", full_page=True)

        # ---- العربية الميسّرة
        page.goto(f"{BASE}/me")
        page.locator("details.pref-fold").first.wait_for(timeout=30000)
        page.evaluate("() => document.querySelectorAll('details.pref-fold').forEach((d) => { d.open = true; })")  # «تفضيلاتي» مطوية (r2 P3-7)
        page.get_by_label("وضع العربية الميسّرة").check()
        expect(page.locator(".app[data-easy='1']")).to_have_count(1)
        page.get_by_label("وضع العربية الميسّرة").uncheck()
        expect(page.locator(".app[data-easy='1']")).to_have_count(0)

        # ---- الهاتف 390
        phone = browser.new_context(viewport={"width": 390, "height": 844}, ignore_https_errors=INSECURE)
        assert phone.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        pp = phone.new_page()
        pp.on("pageerror", lambda e: errors.append(str(e)))
        for path, shot in (("/mission?job=image", "307-mission-390.png"), ("/admin/security/privacy", "308-privacy-390.png"),
                           ("/live-session", "309-live-session-390.png")):
            pp.goto(f"{BASE}{path}")
            pp.wait_for_timeout(500)
            width = pp.evaluate("() => document.documentElement.scrollWidth")
            assert width <= 400, (path, width)
            pp.screenshot(path=SHOTS / shot, full_page=True)

        # ---- المتدرّب: «أول تحقق في 5 دقائق»
        tr = user(browser, ctx, TRAINEE, "trainee", "متدرّب")
        tp = tr.new_page()
        tp.on("pageerror", lambda e: errors.append(str(e)))
        tp.goto(f"{BASE}/")
        expect(tp.get_by_role("heading", name="ابدأ بأول تحقق في 5 دقائق")).to_be_visible()
        tp.get_by_role("link", name="ابدأ الآن").click()
        tp.get_by_label("الصورة لفيضان في وسط البلد اليوم، والماء وصل للطابق الأول").check()
        tp.get_by_role("button", name="التالي: الأدلة").click()
        tp.get_by_text("البحث العكسي: الصورة نفسها").click()
        tp.get_by_role("button", name="التالي", exact=True).click()
        expect(tp.get_by_text("شوهدت من قبل:")).to_be_visible()
        tp.get_by_role("button", name="التالي: الحكم").click()
        tp.get_by_role("button", name="مضلل", exact=True).click()
        tp.get_by_role("button", name="التالي: الرد").click()
        tp.get_by_role("button", name="أنهيت التجربة").click()
        expect(tp.get_by_text("أحسنت! أكملت أول تحقق")).to_be_visible()
        tp.screenshot(path=SHOTS / "310-first-check.png", full_page=True)
        tp.goto(f"{BASE}/")
        expect(tp.get_by_role("heading", name="ابدأ بأول تحقق في 5 دقائق")).to_have_count(0)

        assert not errors, errors
        browser.close()
    print("E2E القدرات الجديدة: كل الخطوات نجحت")
    return 0


if __name__ == "__main__":
    sys.exit(main())
