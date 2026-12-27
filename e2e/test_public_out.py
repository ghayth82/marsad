"""ما يخرج للجمهور والشركاء (فريق J1، 24 ديسمبر مساءً): فحص الخصوصية قبل النسخ والتنزيل، البطاقة بالحقيقة أولًا وأنماطها،
«ردود جاهزة للإرسال» للمبلّغين، أرقام مرسلي واتساب ومن يراها، ومعاينة ما يخرج إلى الشركاء. بقاعدة جديدة أو بعد test_foundation.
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
EDITOR = {"email": "editor-pub@example.com", "password": "editor-password-1"}
NAME = "أحمد سليم الخطيب"
PHONE = "0791234567"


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
        rq = ctx.request
        rq.put(f"{BASE}/api/admin/privacy/senders", data={"view": "none", "store": "encrypted"}, headers=H)  # الافتراضي، ولو أُعيد الفحص
        # شائعة باسم شخص عادي ورقم هاتف في الشرح، يعتمدها محرّر ثانٍ
        cid = rq.post(f"{BASE}/api/claims", data={"text": f"عاجل: وزارة التربية تعلن تعطيل المدارس غدًا انشروها {PHONE}"}, headers=H).json()["id"]
        assert rq.post(f"{BASE}/api/claims/{cid}/verdict", headers=H, data={
            "label": "مفبرك", "evidence_grade": "مؤشر قوي",
            "explanation": f"الوزارة نفت التعطيل في بيان رسمي. الرسالة نشرها المواطن {NAME} ورقمه {PHONE}."}).ok
        ed = user(browser, ctx, EDITOR, "editor", "محرّر النشر")
        ed.request.post(f"{BASE}/api/prepublish/claim/{cid}/override", data={"reason": "تهيئة الفحص الآلي"}, headers=H)
        r = ed.request.post(f"{BASE}/api/claims/{cid}/approve", data={"approve": True}, headers=H)
        assert r.ok, r.text()
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        # ---- النشر: فحص الخصوصية يوقف النسخ والتنزيل
        page.goto(f"{BASE}/claims/{cid}")
        page.get_by_role("tab", name="النشر").click()
        card = page.locator("[data-result-card]")
        expect(card).to_be_visible()
        gate = card.locator("[data-privacy-gate='open']")
        expect(gate).to_contain_text(NAME)
        expect(card.get_by_role("button", name="نزّل البطاقة", exact=False)).to_be_disabled()
        expect(card.get_by_role("button", name="انسخ النص للمشاركة")).to_be_disabled()
        rt = page.locator("[data-reply-templates]")
        wa = rt.get_by_label("واتساب").input_value()
        assert NAME not in wa and PHONE not in wa and wa.startswith("*مفبرك*: الوزارة نفت"), wa
        expect(rt.get_by_role("button", name="انسخ نص واتساب")).to_be_disabled()
        expect(page.locator("[data-out-hints]").first).to_contain_text("فريق التحقق")
        page.screenshot(path=SHOTS / "j1-01-privacy-gate.png", full_page=True)
        gate.get_by_role("button", name="استبدله بـ«مواطن»").click()
        expect(card.get_by_role("button", name="راجعتُ الخصوصية")).to_be_enabled()
        card.get_by_role("button", name="راجعتُ الخصوصية").click()
        expect(card.locator("[data-privacy-gate='done']")).to_be_visible()
        page.reload()
        page.get_by_role("tab", name="النشر").click()
        card = page.locator("[data-result-card]")
        expect(card.get_by_role("button", name="نزّل البطاقة", exact=False)).to_be_enabled()
        # زر تنزيل واحد، والنمط يغيّر الصورة
        assert page.get_by_role("button", name="نزّل البطاقة", exact=False).count() == 1
        expect(page.get_by_role("button", name="تنزيل الصورة")).to_have_count(0)
        canvas = card.get_by_role("img", name=re.compile(r"^بطاقة(: | تحقق من .+: الحكم «)مفبرك"))
        page.wait_for_timeout(600)
        a = canvas.evaluate("c => c.toDataURL('image/png').length")
        card.get_by_role("button", name="الليلي").click()
        page.wait_for_timeout(600)
        b = canvas.evaluate("c => c.toDataURL('image/png').length")
        assert a != b, "النمط لا يغيّر البطاقة"
        with page.expect_download() as dl:
            card.get_by_role("button", name="نزّل البطاقة", exact=False).click()
        assert dl.value.suggested_filename.endswith(".png")
        expect(page.locator("[data-reply-templates]").get_by_role("button", name="انسخ نص واتساب")).to_be_enabled()
        page.screenshot(path=SHOTS / "j1-02-card-truth-first.png", full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        page.screenshot(path=SHOTS / "j1-03-card-390.png", full_page=True)
        page.set_viewport_size({"width": 1440, "height": 900})

        # ---- رسالة واتساب ملصوقة: «المرسل 1» دون رقمه، ولا زر إظهار افتراضيًا
        wa_text = "[24/12/2026, 10:15:00] +962 79 123 4567: الحكومة تقرر قطع المياه عن كل أحياء العاصمة لمدة أسبوع كامل"
        c2 = rq.post(f"{BASE}/api/claims", data={"text": wa_text}, headers=H).json()["id"]
        page.goto(f"{BASE}/claims/{c2}")
        sp = page.locator("[data-senders]")
        expect(sp).to_contain_text("المرسل 1")
        expect(sp).to_contain_text("محفوظ مشفّرًا ومخفي")
        expect(page.get_by_text("123 4567")).to_have_count(0)
        expect(sp.get_by_role("button", name="أظهر الرقم", exact=False)).to_have_count(0)
        # المدير: من يرى
        page.goto(f"{BASE}/admin/security/privacy")
        adm = page.locator("[data-senders-admin]")
        expect(adm).to_be_visible()
        adm.get_by_label("المدير والمحرّرون").check()
        expect(adm.get_by_role("status")).to_contain_text("المدير والمحرّرون")
        adm.get_by_label("لا يُحفظ").check()
        expect(adm.get_by_role("alertdialog")).to_contain_text("احذفها الآن")
        adm.get_by_role("button", name="أبقِها حتى تنتهي مدة الاحتفاظ").click()
        expect(adm.get_by_role("status")).to_contain_text("تبقى المحفوظة")
        page.screenshot(path=SHOTS / "j1-04-senders-admin.png", full_page=True)
        adm.get_by_label("يُحفظ مشفّرًا").check()
        page.goto(f"{BASE}/claims/{c2}")
        page.get_by_label("سبب إظهار الرقم").fill("التواصل مع المرسل لطلب الصورة الأصلية")
        page.get_by_role("button", name="أظهر الرقم (يُسجَّل)").click()
        expect(page.locator("[data-senders]")).to_contain_text("+962 79 123 4567")

        # ---- ما يخرج إلى الشركاء
        page.goto(f"{BASE}/admin/connect/api")
        pp = page.locator("[data-partner-preview]")
        expect(pp).to_contain_text(f"#{cid}")
        pp.get_by_role("button", name="ما يراه الشريك").first.click()
        expect(pp.locator("pre").first).not_to_contain_text(PHONE)
        page.screenshot(path=SHOTS / "j1-05-partner-preview.png", full_page=True)

        # ---- البلاغات: «ردود جاهزة للإرسال» وطريقة الرد
        page.goto(f"{BASE}/tools/tips")
        expect(page.locator("[data-tip-replies]")).to_contain_text("بضغطة المحرّر")
        page.screenshot(path=SHOTS / "j1-06-tip-replies.png", full_page=True)
        assert not errors, errors
        browser.close()
    print("ok: test_public_out")
    return 0


if __name__ == "__main__":
    sys.exit(main())
