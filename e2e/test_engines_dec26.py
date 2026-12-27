"""فحص المتصفح لبنود 26 ديسمبر (O1): إعادة المحاولة مع المزوّد، قائمة الأسعار العامة، قاموس المصطلحات.

- محرك وهمي يفشل مرتين (429 ثم 503) ثم ينجح: يظهر «ينتظر المزوّد…» أثناء الانتظار، ثم «أعيدت المحاولة مرتين».
- «خيارات متقدمة ← إضافة محرك»: اختيار نموذج يملأ السعر «من قائمة الأسعار العامة، بتاريخ …»، وتعديله «أدخلها المدير».
  «حدّث قائمة الأسعار» بعنوان لا يصل: تبقى القائمة الحالية برسالة واضحة (لا اتصال بالإنترنت في الفحص).
- «الإدارة ← قاموس المصطلحات»: إضافة «المصطلح المفضّل»، القواعد المضمّنة، والتصدير.
- ترجمة دليل لم يحترم فيها المساعد المصطلح: «لم يُحترم مصطلح واحد من مصطلحات القاموس»، ثم التعديل يزيل التنبيه.
- الصحفي يقترح مصطلحًا من لوحة الترجمة، والمحرّر يعتمده.

يحتاج خادمًا على MARSAD_E2E_URL. يُشغَّل بعد test_foundation أو وحده.
"""

from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
CHROME = os.environ.get("MARSAD_E2E_CHROME")
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}
TAG = str(int(time.time()))[-6:]
TRANSLATION = f"قالت الوزارة إن 12 حالة سُجّلت اليوم {TAG}."


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, ignore_https_errors=INSECURE)
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        req = ctx.request
        if req.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert req.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert req.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        before = req.get(f"{BASE}/api/engines", headers=H).json()["settings"]

        # ---------- 1. إعادة المحاولة ----------
        flaky = req.post(f"{BASE}/api/engines", headers=H, data={
            "name": f"مزوّد متقطع {TAG}", "provider": "fake", "model": "fake",
            "options": {"fake_flaky": [429, 503], "fake_output": {"summary": "ملخص بعد الإعادة", "points": []}}}).json()["id"]
        translator = req.post(f"{BASE}/api/engines", headers=H, data={
            "name": f"مترجم القاموس {TAG}", "provider": "fake", "model": "fake",
            "options": {"fake_output": {"translation": TRANSLATION, "source_lang": "en", "notes": ""}}}).json()["id"]
        try:
            assert req.put(f"{BASE}/api/engines/settings/current", headers=H, data={
                "mode": "single", "default_engine_id": flaky, "enabled": True,
                "task_engines": {**before.get("task_engines", {}), "translate": translator}}).ok
            bid = req.post(f"{BASE}/api/engines/runs", headers=H,
                           data={"task": "summarize", "input": {"text": f"نص للتلخيص {TAG}"}}).json()["batch_id"]
            page.goto(f"{BASE}/engines/batch/{bid}")
            # الانتظار الأول ثانيتان والثاني أربع: يظهر سطر الانتظار أثناءهما
            expect(page.locator("[data-waiting]").first).to_contain_text(re.compile(r"ينتظر المزوّد… \(المحاولة [23] من 3\)"),
                                                                       timeout=15000)
            page.screenshot(path=SHOTS / "190a-retry-waiting.png", full_page=True)
            expect(page.get_by_text("ملخص بعد الإعادة").first).to_be_visible(timeout=30000)
            expect(page.locator("[data-retries='3']")).to_contain_text("أعيدت المحاولة مرتين")
            page.screenshot(path=SHOTS / "190b-retry-done.png", full_page=True)

            # ---------- 2. قائمة الأسعار العامة ----------
            page.goto(f"{BASE}/engines/settings")
            card = page.locator("[data-price-list]")
            expect(card.get_by_text(re.compile(r"النسخة المضمّنة مع البرنامج: .* نموذجًا، بتاريخ \d{1,2}/\d{1,2}/\d{4}"))).to_be_visible()
            page.get_by_role("button", name="OpenAI", exact=True).click()
            page.locator("label.fld", has_text="اسم النموذج").locator("input").fill("gpt-4.1")
            src = page.locator("[data-price-source]")
            expect(src).to_contain_text(re.compile(r"من قائمة الأسعار العامة، بتاريخ \d{1,2}/\d{1,2}/\d{4}"))
            assert page.locator("label.fld", has_text="سعر المُدخل").locator("input").input_value() != ""
            expect(page.locator("[data-context-limit]")).to_contain_text("يقبل هذا النموذج نصًا حتى")
            page.screenshot(path=SHOTS / "191a-price-from-catalog.png", full_page=True)
            page.locator("label.fld", has_text="سعر الناتج").locator("input").fill("9")
            expect(src).to_have_text("أدخلها المدير")
            page.get_by_role("button", name="إلغاء").click()
            card.locator("label.fld", has_text="عنوان القائمة").locator("input").fill("https://127.0.0.1:9/api.json")
            card.get_by_role("button", name="حدّث قائمة الأسعار").click()
            expect(card.get_by_text(re.compile("بقيت القائمة الحالية"))).to_be_visible(timeout=40000)
            page.screenshot(path=SHOTS / "191b-price-refresh-offline.png", full_page=True)
            req.put(f"{BASE}/api/engines/prices/url", headers=H, data={"url": ""})

            # ---------- 3. قاموس المصطلحات في الإدارة ----------
            page.goto(f"{BASE}/admin/assistant/glossary")
            admin = page.locator("[data-glossary-admin]")
            expect(admin.get_by_role("heading", name="قاموس المصطلحات")).to_be_visible()
            expect(page.locator("[data-glossary-builtin]").get_by_text("لا يُترجم: الروابط")).to_be_visible()
            form = admin.locator("form").first
            form.locator("label.fld", has_text="المصطلح في الأصل").locator("input").fill(f"Ministry of Health {TAG}")
            form.locator("label.fld", has_text="المصطلح المفضّل").locator("input").fill("وزارة الصحة")
            form.get_by_role("button", name="أضف").click()
            expect(admin.get_by_text("أُضيف إلى القاموس واعتُمد.")).to_be_visible()
            expect(admin.get_by_role("cell", name=f"Ministry of Health {TAG}")).to_be_visible()
            page.screenshot(path=SHOTS / "192a-glossary-admin.png", full_page=True)
            md = req.get(f"{BASE}/api/glossary/export", params={"format": "md"}, headers=H)
            assert md.ok and f"Ministry of Health {TAG}" in md.text()

            # ---------- 4. الترجمة تنبّه إلى ما لم يُحترم ----------
            claim = req.post(f"{BASE}/api/claims", headers=H, data={"text": f"شائعة عن حالات جديدة {TAG}"}).json()["id"]
            assert req.post(f"{BASE}/api/claims/{claim}/evidence", headers=H, data={
                "kind": "note", "title": f"Statement {TAG}",
                "note": f"The Ministry of Health {TAG} said 12 cases were recorded today."}).ok
            page.goto(f"{BASE}/claims/{claim}")
            page.get_by_role("button", name="ترجم (من الإنجليزية)").first.click()
            box = page.locator("[data-translation=evidence]")
            expect(box.get_by_text(TRANSLATION)).to_be_visible(timeout=20000)
            note = box.locator("[data-glossary-violations]")
            expect(note).to_contain_text("لم يُحترم مصطلح واحد من مصطلحات القاموس")
            expect(note).to_contain_text("وزارة الصحة")
            expect(box.get_by_text("لم نصحّح شيئًا وحدنا")).to_be_visible()
            page.screenshot(path=SHOTS / "193a-translate-glossary.png", full_page=True)
            box.get_by_role("button", name="عدّل الترجمة").click()
            box.get_by_role("textbox", name="الترجمة").fill(f"قالت وزارة الصحة إن 12 حالة سُجّلت اليوم {TAG}.")
            box.get_by_role("button", name="احفظ الترجمة").click()
            expect(box.locator("[data-glossary-violations]")).to_have_count(0)
            # اقتراح مصطلح من لوحة الترجمة
            box.get_by_role("button", name="اقترح مصطلحًا للقاموس").click()
            gf = box.locator("[data-glossary-form]")
            gf.locator("label.fld", has_text="النوع").locator("select").select_option("keep")
            gf.locator("label.fld", has_text="المصطلح الذي لا يُترجم").locator("input").fill(f"WhatsApp{TAG}")
            gf.get_by_role("button", name="أرسل الاقتراح").click()
            expect(box.get_by_text("أُضيف إلى القاموس واعتُمد.")).to_be_visible()  # المدير يعتمد مباشرة

            # ---------- 5. الشاشة الصغيرة ----------
            phone = browser.new_context(viewport={"width": 390, "height": 844}, ignore_https_errors=INSECURE)
            phone.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H)
            pp = phone.new_page()
            pp.on("pageerror", lambda e: errors.append(str(e)))
            pp.goto(f"{BASE}/admin/assistant/glossary")
            expect(pp.locator("[data-glossary-admin]").get_by_role("heading", name="قاموس المصطلحات")).to_be_visible()
            pp.screenshot(path=SHOTS / "192b-glossary-admin-390.png", full_page=True)
            pp.goto(f"{BASE}/engines/settings")
            expect(pp.locator("[data-price-list]")).to_be_visible()
            pp.screenshot(path=SHOTS / "191c-price-list-390.png", full_page=True)
            phone.close()
        finally:
            req.put(f"{BASE}/api/engines/settings/current", headers=H, data={
                "mode": before.get("mode", "single"), "default_engine_id": before.get("default_engine_id"),
                "task_engines": before.get("task_engines", {}), "enabled": before.get("enabled", True),
                "multi_engine_ids": before.get("multi_engine_ids", []), "merge_engine_id": before.get("merge_engine_id")})
            req.delete(f"{BASE}/api/engines/{flaky}", headers=H)
            req.delete(f"{BASE}/api/engines/{translator}", headers=H)
        browser.close()
    assert not errors, errors
    print("O1 e2e: إعادة المحاولة، قائمة الأسعار، قاموس المصطلحات — ناجح")
    return 0


if __name__ == "__main__":
    sys.exit(main())
