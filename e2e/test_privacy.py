"""الجولة الرابعة (Q1، 27 ديسمبر): الأمان والخصوصية في المتصفح.

- «شائعة جديدة»: «سيُحفظ هكذا» يعرض ما سيُحفظ فعلًا (لا اسم المرسل ولا رقمه)، والجملة المقترحة دون ترويسة واتساب (r6 #4).
- بطاقة الشائعة: علامة «سرية» في «الخصوصية فيما يُنشر»، وشارة «مرتبطة بتحقيق» من البيانات نفسها، ورفض الصفحة العامة (r3 #1).
- «تفضيلاتي ← ما سمحت به للمساعد»: «دائمًا لهذا» لا يقبل نمطًا (r3 #2).
- لقطات 1440 و390.

بعد test_foundation، بقاعدة قد تحوي بيانات سابقة.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    stamp = str(int(time.time()))[-6:]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(ignore_https_errors=INSECURE, viewport={"width": 1440, "height": 900})
        req = ctx.request
        if req.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert req.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert req.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        # ---------- 1. «سيُحفظ هكذا» (r6 #4): تمرين الدليل s3 ----------
        msg = (f"[24/12/2026, 9:15 م] أبو محمد: عاجل: وزارة الصحة تعلن رفع أسعار الأدوية 37% بكرا!! "
               f"انشروها 0791234567 ({stamp})")
        page.goto(f"{BASE}/rumors")
        box = page.get_by_label("نص الشائعة")
        expect(box).to_be_visible(timeout=15000)
        box.fill(msg)
        preview = page.locator(".smart-clean")
        expect(preview).to_be_visible(timeout=15000)
        expect(page.get_by_text("وقت رسالة المرسل 1", exact=False)).to_be_visible()
        assert "0791234567" not in preview.inner_text() and "أبو محمد" not in preview.inner_text(), preview.inner_text()
        form = page.locator("form.card", has=page.get_by_label("نص الشائعة"))
        assert "أبو محمد" not in form.inner_text(), form.inner_text()
        chk = page.locator("[data-checkable]")
        if chk.count():
            assert "[24/12/2026" not in chk.inner_text() and "أبو محمد" not in chk.inner_text()
        page.screenshot(path=SHOTS / "300-new-rumor-preview.png", full_page=True)

        # ---------- 2. علامة «سرية» وشارة «مرتبطة بتحقيق» (r3 #1) ----------
        cid = req.post(f"{BASE}/api/claims", headers=H,
                       data={"text": f"تسريب: البلدية تبيع أراضي الحدائق العامة لمستثمر خاص ({stamp})"}).json()["id"]
        page.goto(f"{BASE}/claims/{cid}")
        flag = page.locator("[data-testid=claim-confidential]")
        if not flag.is_visible():
            for name in ("المزيد", "النشر", "العمل"):
                t = page.get_by_role("tab", name=name)
                if t.count():
                    t.first.click()
                    if flag.is_visible():
                        break
        expect(flag).to_be_visible(timeout=15000)
        flag.check()
        expect(flag).to_be_checked()
        assert req.get(f"{BASE}/api/claims/{cid}/privacy", headers=H).json()["confidential"] is True
        flag.scroll_into_view_if_needed()
        page.screenshot(path=SHOTS / "301-claim-confidential-1440.png")
        page.set_viewport_size({"width": 390, "height": 844})
        flag.scroll_into_view_if_needed()
        page.screenshot(path=SHOTS / "302-claim-confidential-390.png")
        page.set_viewport_size({"width": 1440, "height": 900})
        # الحكم المعتمد لشائعة «سرية»: لا صفحة عامة، والسبب واضح
        assert req.post(f"{BASE}/api/claims/{cid}/verdict", headers=H, data={"label": "مضلل", "evidence_grade": "مؤشر قوي",
                                                                             "explanation": "البلدية نفت والبيع غير مسجّل."}).ok
        req.post(f"{BASE}/api/prepublish/claim/{cid}/override", headers=H, data={"reason": "فحص الصفحة العامة في المتصفح"})
        assert req.post(f"{BASE}/api/claims/{cid}/approve", headers=H, data={"approve": True}).ok
        req.put(f"{BASE}/api/admin/public-pages", headers=H, data={"verdict_pages": True})
        r = req.post(f"{BASE}/api/claims/{cid}/public-page", headers=H)
        assert r.status == 409 and "سرية" in r.json()["detail"], r.text()
        # المحرّر (المدير هنا) يرفع العلامة من البطاقة
        page.reload()
        flag = page.locator("[data-testid=claim-confidential]")
        if not flag.is_visible():
            for name in ("المزيد", "النشر", "العمل"):
                t = page.get_by_role("tab", name=name)
                if t.count():
                    t.first.click()
                    if flag.is_visible():
                        break
        expect(flag).to_be_checked(timeout=15000)
        flag.uncheck()
        expect(flag).not_to_be_checked()

        # ---------- 3. «دائمًا لهذا» لا يقبل نمطًا (r3 #2) ----------
        bad = req.post(f"{BASE}/api/assistant/permissions/answer", headers=H,
                       data={"action": "send_cloud", "resource": "**", "reply": "always"})
        assert bad.status in (409, 422), bad.text()
        page.goto(f"{BASE}/me")
        page.wait_for_timeout(500)
        assert "**" not in page.content()

        if errors:
            print("أخطاء في الصفحة:", errors)
            return 1
        browser.close()
    print("test_privacy: نجح")
    return 0


if __name__ == "__main__":
    sys.exit(main())
