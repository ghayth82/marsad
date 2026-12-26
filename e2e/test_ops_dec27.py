"""الموثوقية والتشغيل (المراجعة الرابعة، 27 ديسمبر) في المتصفح:
- «بدء البرنامج آخر مرة» في بطاقة «الجهاز» (صحة النظام ← التحديث والجهاز)، على 1440 و390.
- الدليل و«التقط من الميدان» يفتحان دون اتصال من أول فتح للبرنامج (عامل الخدمة يحفظ ملفاتهما عند تثبيته).
- البحث العام يجيب ولا يقول «أبطأ من المعتاد» ما دام كل قسم في حده.

التشغيل: الخادم يعمل على MARSAD_E2E_URL بقاعدة فيها حساب المدير (بعد test_foundation.py).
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
expect.set_options(timeout=int(os.environ.get("MARSAD_E2E_TIMEOUT", "15000")))


def login(ctx) -> None:
    if ctx.request.get(f"{BASE}/api/setup").json()["needs_setup"]:
        assert ctx.request.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
    else:
        assert ctx.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(ignore_https_errors=INSECURE, viewport={"width": 1440, "height": 900})
        login(ctx)
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        # 1) مدة البدء في بطاقة «الجهاز»
        page.goto(f"{BASE}/admin/system/updates")
        dev = page.locator("[data-ops-device]")
        expect(dev).to_contain_text("البرنامج كله يستهلك", timeout=20000)
        expect(dev.locator("[data-ops-startup]")).to_contain_text("بدء البرنامج آخر مرة")
        expect(dev.locator("[data-ops-startup]")).to_contain_text("ث")
        page.screenshot(path=str(SHOTS / "q5-device-1440.png"), full_page=True)
        m = browser.new_context(viewport={"width": 390, "height": 844}, storage_state=ctx.storage_state(), ignore_https_errors=INSECURE)
        mp = m.new_page()
        mp.goto(f"{BASE}/admin/system/updates")
        expect(mp.locator("[data-ops-startup]")).to_be_visible(timeout=20000)
        assert mp.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), "تمرير أفقي على 390"
        mp.screenshot(path=str(SHOTS / "q5-device-390.png"), full_page=True)
        m.close()

        # 2) البحث العام: جواب دون «أبطأ من المعتاد»
        r = ctx.request.get(f"{BASE}/api/search/all", params={"q": "الحكومة"}).json()
        assert "groups" in r and not r.get("slow"), r

        # 3) دون اتصال من أول فتح: الصفحة الرئيسية مرة واحدة، ثم الدليل و«التقط من الميدان» دون شبكة
        off = browser.new_context(ignore_https_errors=INSECURE, viewport={"width": 1440, "height": 900}, storage_state=ctx.storage_state())
        op = off.new_page()
        op.goto(f"{BASE}/")
        op.wait_for_function("navigator.serviceWorker && navigator.serviceWorker.controller !== null || "
                             "(navigator.serviceWorker && navigator.serviceWorker.ready.then(() => true))", timeout=30000)
        op.evaluate("navigator.serviceWorker.ready")
        # الملفات المحفوظة عند التثبيت موجودة في ذاكرة الواجهة
        cached = op.evaluate("""async () => { const ks = await caches.keys(); const k = ks.find((x) => x.startsWith('marsad-shell-'));
            if (!k) return []; const c = await caches.open(k); return (await c.keys()).map((r) => new URL(r.url).pathname); }""")
        if not any("/assets/" in x for x in cached):  # التثبيت لم ينته بعد: انتظار قصير
            op.wait_for_timeout(3000)
            cached = op.evaluate("""async () => { const ks = await caches.keys(); const k = ks.find((x) => x.startsWith('marsad-shell-'));
                if (!k) return []; const c = await caches.open(k); return (await c.keys()).map((r) => new URL(r.url).pathname); }""")
        assert any("ManualPage" in x for x in cached), cached
        assert any("DeskTools" in x for x in cached), cached
        op.reload()  # الصفحة الآن تحت عامل الخدمة
        off.set_offline(True)
        op.evaluate("history.pushState({}, '', '/help/manual'); dispatchEvent(new PopStateEvent('popstate'))")
        expect(op.locator("text=تعذّر تحميل هذه الصفحة")).to_have_count(0)
        expect(op.locator("main")).to_contain_text("الدليل", timeout=20000)
        op.screenshot(path=str(SHOTS / "q5-offline-manual-1440.png"), full_page=False)
        off.set_offline(False)
        off.close()

        assert not errors, errors
        browser.close()
    print("test_ops_dec27: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
