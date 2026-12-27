"""E5 (الجولة الرابعة): «الإدارة» الجديدة في متصفح حقيقي.

«يحتاج انتباهك» أولًا، والقائمة الجانبية بعناوين المجموعات السبع، و«ابحث في الإعدادات» يجد إعدادًا باسمه داخل صفحة،
و«إعدادات مرتبطة»، و«الإعداد الأول» صفحة وحدها بسبع خطوات، و«صحة النظام» بلغة بسيطة والتفاصيل التقنية مطوية،
والروابط القديمة تتحوّل، و«المزايا»: إطفاء «حدث جارٍ» يخفيه من الأدوات ويرفضه الخادم ثم يعود ببياناته.
وعلى الهاتف 390: قائمة خطوة خطوة، ولا تمرير أفقي في «النسخ الاحتياطي».
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}
GROUPS = ["الفريق والأدوار", "المساعد الذكي", "النشر والجمهور", "الربط والشركاء", "الأمان والخصوصية", "البيانات والنسخ", "النظام والتحديثات"]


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

        # 1) «يحتاج انتباهك» أولًا، والقائمة الجانبية بعناوين المجموعات
        page.goto(f"{BASE}/admin")
        att = page.locator("[data-attention]")
        expect(att.get_by_role("heading", name="يحتاج انتباهك")).to_be_visible(timeout=15000)
        expect(att.locator("[data-att=backup]")).to_be_visible()
        expect(att.locator("[data-att=setup]")).to_contain_text("خطوات الإعداد")
        side = page.get_by_role("navigation", name="أقسام الإدارة")
        for g in GROUPS:
            expect(side.get_by_text(g, exact=True)).to_be_visible()
        expect(page.locator(".tabs a", has_text="المستخدمون")).to_have_count(0)  # لا 17 زرًا بعد اليوم
        page.screenshot(path=SHOTS / "q4-01-admin-home-1440.png")

        # 2) البحث في كل إعداد باسمه: «تيليغرام» يفتح «الخدمات الخارجية» ويُبرز البطاقة
        search = page.get_by_role("searchbox", name="اعثر على إعداد")
        search.fill("تيليغرام")
        hits = page.get_by_role("list", name="نتائج البحث في الإعدادات")
        expect(hits).to_contain_text("الخدمات الخارجية")
        hits.locator("button[data-hit='connect/services']").first.click()
        expect(page).to_have_url(re.compile(r"/admin/connect/services"))
        expect(page.locator(".adm-found")).to_have_count(1, timeout=8000)
        expect(page.get_by_role("navigation", name="إعدادات مرتبطة")).to_be_visible()
        search.fill("الطقس")
        hits.locator("button[data-hit='public/pages']").first.click()
        expect(page).to_have_url(re.compile(r"/admin/public/pages"))
        search.fill("زززز")
        expect(hits).to_contain_text("لا إعداد بهذا الاسم")
        search.fill("")

        # 3) الروابط القديمة تتحوّل
        for old, new in (("/admin/health#setup", "/admin/setup"), ("/admin/settings", "/admin/data/storage"),
                         ("/admin/newsroom/policy", "/admin/public/policy"), ("/admin/newsroom", "/admin/data/sample"),
                         ("/admin/backup", "/admin/data/backup"), ("/admin/glossary", "/admin/assistant/glossary")):
            page.goto(f"{BASE}{old}")
            expect(page).to_have_url(re.compile(re.escape(new) + r"$"))

        # 4) «الإعداد الأول» صفحة وحدها: سبع خطوات وفحوص الجاهزية؛ الشريط يعدّ الاثنين
        page.goto(f"{BASE}/admin/setup")
        wz = page.locator("[data-setup-wizard]")
        expect(wz).to_be_visible()
        expect(wz.get_by_role("list", name="خطوات الإعداد").get_by_role("listitem")).to_have_count(7)
        expect(page.get_by_role("heading", name="فحوص الجاهزية")).to_be_visible()
        page.goto(f"{BASE}/")
        banner = page.locator("[data-banner=setup]")
        if banner.count():
            expect(banner).to_contain_text(re.compile(r"خطوات الإعداد \d+ من 7 · فحوص الجاهزية \d+ من \d+"))
            banner.get_by_role("link", name="أكمل الإعداد").click()
            expect(page).to_have_url(re.compile(r"/admin/setup$"))

        # 5) «صحة النظام» بلغة بسيطة أولًا، والتقني مطوي
        page.goto(f"{BASE}/admin/system/health")
        expect(page.get_by_role("region", name="صحة النظام")).to_contain_text("ما يحتاج إصلاحًا", timeout=15000)
        expect(page.get_by_role("region", name="أبطأ الطلبات")).to_have_count(0)
        page.locator("details[data-tech] > summary").click()
        expect(page.get_by_role("region", name="أبطأ الطلبات")).to_be_visible()
        page.screenshot(path=SHOTS / "q4-02-health-1440.png", full_page=True)

        # 6) «المزايا»: إطفاء «حدث جارٍ» يخفيه ويرفضه الخادم، ثم يعود
        page.goto(f"{BASE}/admin/features")
        row = page.locator("[data-feature=crisis]")
        expect(row).to_contain_text("تعمل")
        row.get_by_role("button", name="أطفئ حدث جارٍ").click()
        page.get_by_role("alertdialog").get_by_role("button", name="أطفئها").click()
        expect(page.get_by_text("أُطفئت «حدث جارٍ»")).to_be_visible()
        expect(row).to_contain_text("مطفأة")
        page.screenshot(path=SHOTS / "q4-03-features-1440.png", full_page=True)
        assert ctx.request.get(f"{BASE}/api/crisis").status == 404
        page.goto(f"{BASE}/tools")
        expect(page.locator("[data-desk-link=link-check]")).to_be_visible()
        expect(page.locator("[data-desk-link=crisis]")).to_have_count(0)
        page.goto(f"{BASE}/crisis")
        expect(page.get_by_role("heading", name="هذه الميزة مطفأة في البرنامج")).to_be_visible()
        page.goto(f"{BASE}/admin/features")
        row.get_by_role("button", name="شغّل حدث جارٍ").click()
        expect(page.get_by_text("عادت «حدث جارٍ»")).to_be_visible()
        assert ctx.request.get(f"{BASE}/api/crisis").status == 200
        log = ctx.request.get(f"{BASE}/api/admin/audit?action=feature.disable").json()
        assert any(r["target"] == "ميزة «حدث جارٍ»" for r in log), log[:2]

        # 7) الهاتف 390: خطوة خطوة، ولا تمرير أفقي
        m = browser.new_context(viewport={"width": 390, "height": 844}, storage_state=ctx.storage_state(), ignore_https_errors=INSECURE)
        mp = m.new_page()
        mp.on("pageerror", lambda e: errors.append(str(e)))
        mp.goto(f"{BASE}/admin")
        expect(mp.get_by_role("heading", name="أقسام الإدارة")).to_be_visible(timeout=15000)
        expect(mp.get_by_role("navigation", name="أقسام الإدارة")).to_have_count(0)  # لا قائمة جانبية على الهاتف
        mp.screenshot(path=SHOTS / "q4-04-admin-home-390.png", full_page=True)
        mp.locator("a[data-group=team]").click()
        expect(mp).to_have_url(re.compile(r"/admin/team$"))
        mp.locator("a[data-page='team/users']").click()
        expect(mp.get_by_role("heading", name="إضافة مستخدم")).to_be_visible()
        mp.get_by_role("link", name="› الإدارة").click()
        expect(mp).to_have_url(re.compile(r"/admin$"))
        for path in ("/admin", "/admin/data/backup", "/admin/system/health", "/admin/features", "/admin/setup"):
            mp.goto(f"{BASE}{path}")
            mp.wait_for_timeout(800)
            wide = mp.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2")
            assert not wide, f"تمرير أفقي في {path}"
        mp.goto(f"{BASE}/admin/data/backup")
        mp.wait_for_timeout(800)
        mp.screenshot(path=SHOTS / "q4-05-backup-390.png", full_page=True)

        bad = [e for e in errors if "Failed to fetch dynamically imported module" not in e]
        assert not bad, bad
        browser.close()
    print("E2E الإدارة الجديدة (E5): كل الخطوات نجحت")
    return 0


if __name__ == "__main__":
    sys.exit(main())
