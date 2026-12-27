"""إدارة غرفة الأخبار (K5) في متصفح حقيقي: المساحة التجريبية وشريطها، لوحة سير العمل بالإسناد الجماعي و«حسب الشخص»،
السياسة التحريرية، ملف الاعتماد، الأثر بالمقارنة، الشفافية المنظمة، إيقاف موظف بنقل عمله، تسليم المناوبة، وإزالة المساحة.

التشغيل: الخادم يعمل على MARSAD_E2E_URL بقاعدة فارغة (بعد test_foundation).
    python e2e/test_newsroom.py
"""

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


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ar", ignore_https_errors=INSECURE)
        if ctx.request.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert ctx.request.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert ctx.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        rq = ctx.request
        # صحفي سيُوقف لاحقًا
        inv = rq.post(f"{BASE}/api/admin/users", data={"email": "leaving-e2e@example.com", "full_name": "صحفي مغادر",
                                                       "roles": [{"key": "journalist"}]}, headers=H)
        leaving = inv.json()["user"]["id"] if inv.ok else next(u["id"] for u in rq.get(f"{BASE}/api/admin/users").json()
                                                                 if u["email"] == "leaving-e2e@example.com")

        # المساحة التجريبية (إن كان التثبيت بلا شائعات)، وإلا شائعات قليلة حقيقية للاختبار
        page.goto(f"{BASE}/admin/data/sample")  # «البيانات والنسخ ← البيانات التجريبية» (E5)
        expect(page.get_by_role("heading", name="جرّب على بيانات تجريبية")).to_be_visible()
        sample = page.get_by_role("button", name="حمّل المساحة التجريبية")
        loaded = sample.is_enabled()
        if loaded:
            sample.click()
            expect(page.get_by_text("حُمّلت المساحة التجريبية")).to_be_visible()
            page.reload()
            expect(page.locator("[data-sample-band]")).to_contain_text("مساحة تجريبية — لا شيء هنا حقيقي")
        else:
            for t in ("خبر عن تعطيل الدوام في المدارس غدًا بسبب المنخفض", "خبر عن رفع أسعار الخبز في الأسبوع المقبل"):
                rq.post(f"{BASE}/api/claims", data={"text": t}, headers=H)
        page.screenshot(path=SHOTS / "k5-01-newsroom.png", full_page=True)

        # لوحة سير العمل: تحديد شائعتين وإسنادهما للصحفي دفعة واحدة، ثم «حسب الشخص»
        page.goto(f"{BASE}/tools/workflow")
        board = page.locator("[data-workflow-board]")
        expect(board).to_be_visible()
        boxes = board.get_by_role("checkbox")
        boxes.nth(0).check()
        boxes.nth(1).check()
        bulk = page.locator("[data-bulk]")
        expect(bulk).to_contain_text("2 محددة")
        bulk.get_by_label("أسند إلى…").select_option(label="صحفي مغادر")
        expect(page.get_by_text("نُفّذ الإجراء على الشائعات المحددة.")).to_be_visible()
        page.get_by_role("button", name="حسب الشخص").click()
        expect(page.locator("[data-by-person]")).to_contain_text("صحفي مغادر")
        page.screenshot(path=SHOTS / "k5-02-board.png", full_page=True)

        # إيقاف الصحفي: يُعرض عمله المفتوح، ويُنقل إلى «جديد» ثم يُوقف
        rq.put(f"{BASE}/api/admin/users/{leaving}/active", data={"active": False}, headers=H)
        page.goto(f"{BASE}/")
        expect(page.get_by_role("region", name="يحتاج قرارك")).to_contain_text("مُسندة لحساب موقوف")
        page.goto(f"{BASE}/tools/workflow")
        expect(page.locator("[data-orphaned]").first).to_be_visible()
        r = rq.post(f"{BASE}/api/newsroom/users/{leaving}/hand-over", data={"to_user_id": None}, headers=H)
        assert r.ok and r.json()["claims"] >= 2, r.text
        page.reload()
        expect(page.locator("[data-orphaned]")).to_have_count(0)

        # السياسة التحريرية وملف الاعتماد والأثر
        page.goto(f"{BASE}/admin/public/policy")
        expect(page.locator("[data-policy]")).to_contain_text("المراجعة الثنائية")
        page.screenshot(path=SHOTS / "k5-03-policy.png", full_page=True)
        page.goto(f"{BASE}/admin/public/accreditation")
        expect(page.locator("[data-accreditation]")).to_contain_text("يراجع الحكم غير كاتبه")
        page.screenshot(path=SHOTS / "k5-04-accreditation.png", full_page=True)
        page.goto(f"{BASE}/stats?tab=impact")
        expect(page.locator("[data-impact-compare]")).to_be_visible()
        page.screenshot(path=SHOTS / "k5-05-impact.png", full_page=True)

        # الشفافية المنظمة
        page.goto(f"{BASE}/admin/public/transparency")
        sec = page.locator("[data-transparency-structured]")
        sec.get_by_role("button", name="أضف ممولًا").click()
        sec.get_by_label("اسم الجهة").fill("مؤسسة مانحة تجريبية")
        sec.get_by_label("النسبة ٪").fill("60")
        sec.get_by_role("button", name="احفظ الحقول المنظمة").click()
        expect(sec.get_by_text("حُفظت الحقول المنظمة.")).to_be_visible()

        # تسليم المناوبة: ما بقي مفتوحًا وملاحظة، ثم يظهر في الرئيسية حتى «استلمتُ»
        page.goto(f"{BASE}/my-day")
        hb = page.locator("[data-handoff]")
        expect(hb).to_contain_text("للمناوبة التالية")
        hb.get_by_label("ملاحظة للمناوب التالي").fill("تابعوا بيان الأرصاد مساءً")
        hb.get_by_role("button", name="سلّم المناوبة").click()
        expect(hb.get_by_text("سُلّمت المناوبة")).to_be_visible()

        # الهاتف
        m = browser.new_context(viewport={"width": 390, "height": 844}, locale="ar", storage_state=ctx.storage_state())
        mp = m.new_page()
        mp.on("pageerror", lambda e: errors.append(str(e)))
        for path, name in (("/admin/data/sample", "k5-06-mobile-newsroom"), ("/tools/workflow", "k5-07-mobile-board")):
            mp.goto(f"{BASE}{path}")
            mp.wait_for_load_state("networkidle")
            mp.screenshot(path=SHOTS / f"{name}.png", full_page=True)
        m.close()

        if loaded:  # إزالة المساحة التجريبية تعيد التثبيت كما كان
            assert rq.delete(f"{BASE}/api/newsroom/sample", headers=H).ok
            page.goto(f"{BASE}/")
            expect(page.locator("[data-sample-band]")).to_have_count(0)
        browser.close()
    if errors:
        print("أخطاء الصفحة:", errors)
        return 1
    print("OK newsroom")
    return 0


if __name__ == "__main__":
    sys.exit(main())
