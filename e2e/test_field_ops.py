"""الميدان والأجهزة المتواضعة (K4) في متصفح حقيقي:
- «أضف موقعي الآن»: المتصفح يسمح بالموقع في /field وحدها (ولو فُتحت من داخل البرنامج).
- «التقط من الميدان» دون اتصال بعد إعادة الفتح: الهوية المحفوظة، والصفحات الأخرى «تحتاج اتصالًا».
- ملف صفحة لم يصل: «تعذّر تحميل هذه الصفحة» و«أعد المحاولة» بدل شاشة بيضاء.
- «صحة النظام»: الإصدار والتحديث (ملف بلا بصمة مطابقة يُرفض)، «اتصال محدود» وشارته، الصيانة الليلية، الجهاز.

التشغيل: الخادم على MARSAD_E2E_URL بعد test_foundation.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}


def update_file(d: Path) -> Path:
    files = {"marsad-server/marsad-server.exe": b"MZ", "web/index.html": b"<html></html>"}
    m = {"app": "marsad", "version": "99.0.0", "notes": "تجربة", "files": {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}}
    p = d / "Marsad-99.0.0.marsad-update"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("manifest.json", json.dumps(m))
        for k, v in files.items():
            z.writestr(k, v)
    return p


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="marsad-k4-"))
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

        # 1) الموقع مسموح في /field وحدها
        r = ctx.request.get(f"{BASE}/field")
        assert "geolocation=(self)" in r.headers["permissions-policy"], r.headers["permissions-policy"]
        assert "geolocation=()" in ctx.request.get(f"{BASE}/").headers["permissions-policy"]
        page.goto(f"{BASE}/tools")
        page.wait_for_load_state("networkidle")
        page.evaluate("() => { history.pushState({}, '', '/field'); dispatchEvent(new PopStateEvent('popstate')); }")
        page.wait_for_url(f"{BASE}/field")
        expect(page.get_by_role("heading", name="التقط من الميدان")).to_be_visible(timeout=15000)
        page.wait_for_load_state("networkidle")
        for _ in range(3):  # عامل الخدمة قد يعيد تحميل الصفحة مرة عند أول تثبيت: نعيد السؤال بعد التحميل
            try:
                allowed = page.evaluate("() => (document.permissionsPolicy || document.featurePolicy)?.allowsFeature('geolocation')")
                break
            except Exception:  # noqa: BLE001
                page.wait_for_load_state("load")
        assert allowed is True, f"الموقع غير مسموح بعد فتح /field من داخل البرنامج: {allowed}"

        # 2) دون اتصال بعد إعادة الفتح: الهوية المحفوظة
        page.goto(f"{BASE}/field")
        expect(page.get_by_role("heading", name="التقط من الميدان")).to_be_visible()
        page.wait_for_function("() => navigator.serviceWorker && navigator.serviceWorker.controller", timeout=20000)
        page.wait_for_timeout(1500)
        ctx.set_offline(True)
        page.reload()
        expect(page.locator("[data-banner=offline-mode]")).to_be_visible(timeout=15000)
        expect(page.get_by_label("التقط صورة أو فيديو")).to_be_attached()
        page.screenshot(path=str(SHOTS / "k4-field-offline-1440.png"))
        page.goto(f"{BASE}/rumors")
        expect(page.locator("[data-needs-connection]")).to_be_visible(timeout=15000)
        ctx.set_offline(False)
        page.goto(f"{BASE}/")
        expect(page.locator("[data-banner=offline-mode]")).to_have_count(0, timeout=20000)

        # 3) ملف صفحة لم يصل: لا شاشة بيضاء (دون عامل الخدمة، فالطلب يمر من الشبكة)
        c3 = browser.new_context(viewport={"width": 1440, "height": 900}, storage_state=ctx.storage_state(),
                                 service_workers="block", ignore_https_errors=INSECURE)
        p3 = c3.new_page()
        blocked = {"on": True}
        p3.route("**/assets/Stats-*.js", lambda route: route.abort() if blocked["on"] else route.continue_())
        p3.goto(f"{BASE}/stats")
        expect(p3.locator("[data-error-boundary]")).to_be_visible(timeout=20000)
        expect(p3.get_by_text("تعذّر تحميل هذه الصفحة")).to_be_visible()
        expect(p3.locator("nav.nav")).to_be_visible()  # القائمة باقية
        p3.screenshot(path=str(SHOTS / "k4-chunk-retry-1440.png"))
        blocked["on"] = False
        p3.get_by_role("button", name="أعد المحاولة").first.click()
        expect(p3.locator("[data-error-boundary]")).to_have_count(0, timeout=20000)
        c3.close()

        # 4) صحة النظام: الإصدار والتحديث والاتصال والصيانة والجهاز
        page.goto(f"{BASE}/admin/system/updates")  # الإصدار والاتصال والجهاز: «التحديث والجهاز» (E5)
        up = page.locator("[data-ops-update]")
        expect(up).to_be_visible(timeout=20000)
        expect(up.get_by_text("الإصدار الحالي")).to_be_visible()
        f = update_file(tmp)
        up.get_by_label("ملف التحديث").set_input_files(str(f))
        up.get_by_role("button", name="افحص الملف").click()
        res = page.locator("[data-update-inspect]")
        expect(res).to_contain_text("99.0.0")
        expect(res).to_contain_text("البصمة")
        up.get_by_label("البصمة المنشورة (SHA-256)").fill(hashlib.sha256(f.read_bytes()).hexdigest())
        up.get_by_role("button", name="افحص الملف").click()
        expect(res).to_contain_text("البصمة مطابقة")
        expect(up.get_by_role("button", name="طبّق التحديث (نسخة أمان أولًا)")).to_be_visible()
        expect(page.locator("[data-ops-maintenance]")).to_contain_text("تذكير طلبات المعلومات")
        expect(page.locator("[data-ops-device]")).to_contain_text("البرنامج كله يستهلك")
        net = page.locator("[data-ops-net]")
        net.get_by_label("اتصال محدود (إنترنت الهاتف أو باقة)").select_option("on")
        expect(net).to_contain_text("يعمل الآن")
        page.screenshot(path=str(SHOTS / "k4-health-1440.png"), full_page=True)
        page.goto(f"{BASE}/")
        expect(page.get_by_text("اتصال محدود", exact=True)).to_be_visible(timeout=15000)
        expect(page.locator("[data-banner=external-backup]")).to_be_visible()
        assert ctx.request.put(f"{BASE}/api/admin/ops/metered", data={"mode": "auto"}, headers=H).ok

        # 5) الهاتف 390
        m = browser.new_context(viewport={"width": 390, "height": 844}, storage_state=ctx.storage_state(), ignore_https_errors=INSECURE)
        mp = m.new_page()
        mp.goto(f"{BASE}/admin/system/updates")
        expect(mp.locator("[data-ops-update]")).to_be_visible(timeout=20000)
        mp.screenshot(path=str(SHOTS / "k4-health-390.png"), full_page=True)
        mp.goto(f"{BASE}/field")
        expect(mp.get_by_role("heading", name="التقط من الميدان")).to_be_visible()
        mp.screenshot(path=str(SHOTS / "k4-field-390.png"))
        bad = [e for e in errors if "Failed to fetch dynamically imported module" not in e and "net::" not in e]
        assert not bad, bad
        browser.close()
    print("E2E الميدان والأجهزة المتواضعة: كل الخطوات نجحت")
    return 0


if __name__ == "__main__":
    sys.exit(main())
