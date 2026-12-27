"""الأمان من الواجهة (24 ديسمبر): الجلسات والأجهزة وسجل الأمان، صحة النسخ وعرض عبارة التشفير واختبار الاسترداد،
صحة النظام، وخزنة دفتر المصادر برمز الاسترداد. لقطات بعرض 1440 و390."""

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
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for w, h in ((1440, 900), (390, 844)):
            ctx = browser.new_context(ignore_https_errors=INSECURE, viewport={"width": w, "height": h})
            if ctx.request.get(f"{BASE}/api/setup").json()["needs_setup"]:
                assert ctx.request.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
            else:
                assert ctx.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
            page = ctx.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))

            # تفضيلاتي: الجلسات والأجهزة وسجل الأمان
            page.goto(f"{BASE}/me#sessions")
            card = page.locator("#sessions")
            expect(card.get_by_role("heading", name="الجلسات والأجهزة")).to_be_visible()
            expect(card).to_contain_text("هذا الجهاز")
            card.get_by_text("سجل الأمان الخاص بي").click()
            expect(card).to_contain_text("دخول")
            sec = page.locator("#security")
            expect(sec.get_by_role("heading", name="الأمان")).to_be_visible()
            card.scroll_into_view_if_needed()
            page.screenshot(path=str(SHOTS / f"security-sessions-{w}.png"), full_page=False)

            # صحة النسخ: النسخة اليومية مشفّرة، وعبارتها تُعرض بكلمة المرور
            page.goto(f"{BASE}/admin/data/backup")
            health = page.get_by_role("region", name="صحة النسخ")
            expect(health).to_contain_text("النسخة اليومية")
            expect(health).to_contain_text("مشفّرة")
            if health.get_by_role("button", name="اعرض عبارة المرور").count():
                health.get_by_role("button", name="اعرض عبارة المرور").first.click()
                health.get_by_label("كلمة مرورك (لعرض عبارة التشفير)").fill(ADMIN["password"])
                health.locator("form").get_by_role("button", name="اعرض عبارة المرور").click()
                expect(health).to_contain_text("احفظها في مكان آمن")
                page.screenshot(path=str(SHOTS / f"security-backup-passphrase-{w}.png"))
                health.get_by_role("button", name="حفظتها").click()
            page.locator("[data-pkg='النسخة اليومية']").get_by_role("button", name="انسخ الآن").click()
            row = health.locator("[data-health='النسخة اليومية']")
            expect(row.get_by_role("button", name="اختبر الاسترداد")).to_be_enabled(timeout=30000)
            row.get_by_role("button", name="اختبر الاسترداد").click()
            expect(health).to_contain_text("نجح اختبار الاسترداد", timeout=30000)
            page.screenshot(path=str(SHOTS / f"security-backup-health-{w}.png"))

            # صحة النظام
            page.goto(f"{BASE}/admin/system/health")
            expect(page.get_by_role("region", name="صحة النظام")).to_contain_text("ما يحتاج إصلاحًا")
            page.locator("details[data-tech] > summary").click()  # التفاصيل التقنية مطوية (E5)
            expect(page.get_by_role("region", name="القاعدة والأقراص")).to_contain_text("قاعدة البيانات")
            expect(page.get_by_role("region", name="أبطأ الطلبات")).to_contain_text("/api/")  # أبطأ عشرة، أيًا كانت الطريقة
            page.screenshot(path=str(SHOTS / f"security-system-health-{w}.png"), full_page=True)

            # خزنة الدفتر: رمز الاسترداد يظهر مرة واحدة، وما يراه المدير مكتوب
            page.goto(f"{BASE}/contacts")
            vault = page.get_by_label("خزنة الدفتر")
            expect(vault).to_be_visible()
            if vault.get_by_role("button", name="أنشئ رمز الاسترداد").count():
                vault.get_by_role("button", name="أنشئ رمز الاسترداد").click()
                expect(vault).to_contain_text("لن يظهر مرة أخرى")
                page.screenshot(path=str(SHOTS / f"security-vault-code-{w}.png"))
                vault.get_by_role("button", name="كتبته").click()
            vault.get_by_text("ماذا يرى المدير ومن يملك النسخ؟").click()
            expect(vault).to_contain_text("لا يقرؤها المدير")
            page.screenshot(path=str(SHOTS / f"security-vault-{w}.png"))
            assert not errors, errors
            ctx.close()
        browser.close()
    print("E2E الأمان: كل الخطوات نجحت")
    return 0


if __name__ == "__main__":
    sys.exit(main())
