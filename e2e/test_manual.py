"""دليل التدريب (27 ديسمبر): «ابدأ هنا: أول يوم»، والبحث في الدليل الكامل و«الأساسي فقط»، و«؟ ← الخطوات بالتفصيل»
يفتح وحدة الشاشة نفسها، و«حزمة التدريب» تُنزَّل، على 1440 و390."""

from __future__ import annotations

import os
import re
import sys
import zipfile
from io import BytesIO
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(ignore_https_errors=INSECURE, viewport={"width": 1440, "height": 900})
        if ctx.request.get(f"{BASE}/api/setup").json()["needs_setup"]:
            body = {**ADMIN, "setup_code": os.environ.get("MARSAD_E2E_SETUP_CODE", "")}
            assert ctx.request.post(f"{BASE}/api/setup", data=body, headers=H).ok
        else:
            assert ctx.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        # «حزمة التدريب» تُنزَّل وفيها صورتا التمرين 2
        r = ctx.request.get(f"{BASE}/downloads/marsad-training-kit.zip")
        assert r.ok, r.status
        names = zipfile.ZipFile(BytesIO(r.body())).namelist()
        assert any(n.endswith("نفق-الأصل-2023.jpg") for n in names), names

        # «الدليل»: «ابدأ هنا» والحزمة، والبحث المختصر يحيل إلى الدليل الكامل
        page.goto(f"{BASE}/help")
        expect(page.get_by_role("link", name="ابدأ هنا: أول يوم")).to_be_visible()
        expect(page.locator("[data-kit]").first).to_be_visible()
        page.get_by_label("ابحث في الدليل").fill("رمز الإعداد")
        page.locator("[data-manual-search-link]").click()
        expect(page).to_have_url(re.compile(r"/help/manual\?q="))
        expect(page.locator("[data-manual-count]")).to_contain_text("تطابق")
        expect(page.locator(".manual mark").first).to_be_visible()
        expect(page.locator(".manual h3", has_text="التشغيل على خادم للفريق")).to_be_visible()
        page.screenshot(path=SHOTS / "290-manual-search.png")

        # «الأساسي فقط» يخفي المتقدم، وإزالته تُظهره
        page.goto(f"{BASE}/help/manual")
        basic = page.locator("[data-basic-only]")
        if not basic.is_checked():
            basic.check()
        expect(page.locator("[data-level=advanced]")).to_have_count(0)
        n_basic = page.locator("[data-unit]").count()
        basic.uncheck()
        expect(page.locator("[data-level=advanced]").first).to_be_visible()
        assert page.locator("[data-unit]").count() > n_basic * 1.5
        expect(page.locator(".manual-adv").first).to_have_text("متقدم")
        basic.check()

        # «ابدأ هنا: أول يوم»: صفحة المدير
        page.goto(f"{BASE}/help/start")
        expect(page.get_by_role("heading", name="ابدأ هنا: المدير")).to_be_visible()
        expect(page.locator("[data-unit]")).not_to_have_count(0)
        page.screenshot(path=SHOTS / "291-help-start.png")

        # «؟» على «الأرقام الرسمية» ← «الخطوات بالتفصيل» يفتح وحدتها في الدليل
        page.goto(f"{BASE}/tools/figures")
        page.get_by_role("button", name="شرح هذه الشاشة").first.click()
        page.locator("[data-manual-unit]").click()
        expect(page).to_have_url(re.compile(r"/help/manual#"))
        expect(page.locator("h3#m-الأرقام-الرسمية")).to_be_in_viewport()
        # وحدة متقدمة: «الأساسي فقط» يُزال وحده لتظهر
        page.goto(f"{BASE}/stories")
        page.get_by_role("button", name="شرح هذه الشاشة").first.click()
        page.locator("[data-manual-unit]").click()
        expect(page.locator("[data-basic-only]")).not_to_be_checked()
        expect(page.get_by_role("heading", name="«القصص»: قائمة القصص")).to_be_in_viewport()

        # الهاتف: «إلى الأعلى» والبحث
        phone = browser.new_context(ignore_https_errors=INSECURE, viewport={"width": 390, "height": 844}, storage_state=ctx.storage_state())
        m = phone.new_page()
        m.on("pageerror", lambda e: errors.append(str(e)))
        m.goto(f"{BASE}/help/manual")
        expect(m.locator("[data-unit]").first).to_be_visible(timeout=30000)
        expect(m.get_by_role("link", name="إلى الأعلى")).to_have_count(0)  # لا يغطي البحث في أول الصفحة
        m.mouse.wheel(0, 4000)
        expect(m.get_by_role("link", name="إلى الأعلى")).to_be_visible()
        m.get_by_role("link", name="إلى الأعلى").click()
        m.locator("[data-manual-search]").fill("عربيزي")
        expect(m.locator("[data-manual-count]")).to_contain_text("تطابق")
        assert m.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), "الصفحة تتسع أفقيًا على الهاتف"
        m.screenshot(path=SHOTS / "292-manual-390.png")
        m.goto(f"{BASE}/help/start")
        expect(m.get_by_role("heading", name="ابدأ هنا: المدير")).to_be_visible()
        m.screenshot(path=SHOTS / "293-start-390.png", full_page=True)

        assert not errors, errors
        browser.close()
    print("test_manual: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
