"""فحص المتصفح لجودة التحليل العربي (K3): شائعة «شبيهة لكن تختلف في: الاتجاه» لا تمنع التسجيل، الجملة القابلة للتحقق
المقترحة، كشف العربيزي و«حوّله إلى العربية» (دون محرك: رسالة مفهومة)، نوع العربية على البطاقة، نوع الجهة «منصة تحقق»،
وصفحة «الإدارة ← جودة التحليل العربي» وتشغيل الفحص. لا اتصال بالإنترنت. يحتاج الخادم على MARSAD_E2E_URL، بعد test_foundation."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
CHROME = os.environ.get("MARSAD_E2E_CHROME")
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, ignore_https_errors=INSECURE)
        page = ctx.new_page()
        if ctx.request.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert ctx.request.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert ctx.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        r = ctx.request.post(f"{BASE}/api/claims", data={"text": "الحكومة ترفع سعر ربطة الخبز إلى 50 قرشًا اعتبارًا من الشهر المقبل"}, headers=H)
        assert r.ok, r.text()

        # 1) «شبيهة لكن تختلف في: الاتجاه»: تظهر ولا تمنع التسجيل
        page.goto(f"{BASE}/claims")
        box = page.get_by_label("نص الشائعة")
        box.fill("الحكومة تخفض سعر ربطة الخبز إلى 50 قرشًا اعتبارًا من الشهر المقبل")
        near = page.locator("[data-near-different]")
        expect(near).to_contain_text("شبيهة لكن تختلف في: الاتجاه")
        expect(page.get_by_role("button", name="تسجيل وفتح البطاقة")).to_be_visible()
        page.screenshot(path=SHOTS / "K3-01-near-different.png", full_page=True)

        # 2) الجملة القابلة للتحقق المقترحة
        box.fill("السلام عليكم 🚨 عاجل: الحكومة رح ترفع سعر الخبز الشهر الجاي، انشروها قبل ما تنحذف")
        sug = page.locator("[data-checkable]")
        expect(sug).to_contain_text("جملة قابلة للتحقق مقترحة: «الحكومة رح ترفع سعر الخبز الشهر الجاي»")
        sug.get_by_role("button", name="استعملها").click()
        expect(box).to_have_value("الحكومة رح ترفع سعر الخبز الشهر الجاي")

        # 3) العربيزي: يُكشف، و«حوّله إلى العربية» دون محرك يقول السبب
        box.fill("bokra 3otle lal madares 3ashan el monkhafad ya jama3a")
        az = page.locator("[data-arabizi]")
        expect(az).to_contain_text("النص مكتوب بحروف لاتينية (عربيزي)")
        az.get_by_role("button", name="حوّله إلى العربية").click()
        expect(az).to_contain_text("المساعد الذكي")
        page.screenshot(path=SHOTS / "K3-02-arabizi.png", full_page=True)

        # 4) شائعة بالعامية: نوع العربية على البطاقة
        box.fill("رح يقطعوا الكهربا عن عمان كلها يوم الجمعة شو بدهم يعملوا")
        page.get_by_role("button", name="تسجيل وفتح البطاقة").click()
        expect(page.locator("[data-dialect]")).to_have_text("شامية")
        expect(page.locator("[data-relative-dates]")).to_contain_text("يُرجَّح")
        page.screenshot(path=SHOTS / "K3-03-card-dialect.png", full_page=True)

        # 5) صفحة «جودة التحليل العربي»: شغّل الفحص
        page.goto(f"{BASE}/admin/assistant/quality")
        expect(page.get_by_role("heading", name="جودة التحليل العربي")).to_be_visible()
        page.get_by_role("button", name="شغّل الفحص").click()
        expect(page.locator("[data-task=dates]")).to_contain_text("100")
        expect(page.locator("[data-task=match]")).to_contain_text("حسب اللهجة")
        page.screenshot(path=SHOTS / "K3-04-quality.png", full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        page.reload()
        expect(page.get_by_role("button", name="شغّل الفحص")).to_be_visible()
        page.screenshot(path=SHOTS / "K3-05-quality-390.png", full_page=True)
        page.set_viewport_size({"width": 1440, "height": 900})

        # 6) نوع الجهة «منصة تحقق» في المصادر
        o = ctx.request.post(f"{BASE}/api/outlets", data={"name": "منصة تحقق تجريبية", "kind": "factcheck"}, headers=H)
        assert o.ok, o.text()
        page.goto(f"{BASE}/sources")
        row = page.locator("details.row", has_text="منصة تحقق تجريبية").first
        expect(row.locator("[data-outlet-factcheck]")).to_have_text("منصة تحقق")
        row.locator("summary").click()
        expect(row.get_by_label(re.compile("نوع منصة تحقق تجريبية"))).to_have_value("factcheck")
        page.screenshot(path=SHOTS / "K3-06-outlet-factcheck.png", full_page=True)
        browser.close()
    print("OK: جودة التحليل العربي في المتصفح")
    return 0


if __name__ == "__main__":
    sys.exit(main())
