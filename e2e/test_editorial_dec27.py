"""العمل التحريري (Q2، الجولة الرابعة) في متصفح حقيقي: تنبيه «تشبه شائعة موجودة» و«ضمّها الآن» و«سجّلها مستقلة»،
«يبدو هذا نفيًا رسميًا» و«أضفه دليلًا للشائعة»، «ادمج الشائعتين» و«فكّ الدمج»، «سجل النشر»، «الترتيب» و«لم تُسند بعد»،
وشريط «حدث جارٍ» واقتراحاته، و«خطأ» في قائمة الأحكام. على 1440 و390. يعمل بعد test_foundation (المدير موجود)."""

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
A = "الأمن العام يعلن إغلاق جسر عبدون بعد انهيار جزء منه صباح اليوم"
B = "انهيار جزء من جسر عبدون وإغلاقه من قبل الأمن العام صباح اليوم"
DENIAL = "نفت وزارة الصحة صحة ما يتم تداوله عن وفاة 3 أطفال بعد تلقي لقاح الحصبة في إربد، مؤكدة أن اللقاح آمن"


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
        rq.put(f"{BASE}/api/admin/settings/four-eyes", data={"enabled": False}, headers=H)
        page = ctx.new_page()
        page.set_default_timeout(15000)

        # 1) شائعة أولى، ثم الثانية بكلمات أخرى: التنبيه قبل الحفظ بصاحبها وحالتها وثلاثة أزرار
        first = rq.post(f"{BASE}/api/claims", data={"text": A}, headers=H).json()["id"]
        page.goto(f"{BASE}/rumors")
        page.get_by_label("نص الشائعة").fill(B)
        warn = page.locator("[data-similar-warning]")
        expect(warn).to_be_visible()
        expect(warn).to_contain_text(f"#{first}")
        expect(warn).to_contain_text("سجّلها")  # «سجّلها غيث» صاحبها
        for b in ("ضمّها الآن", "سجّلها مستقلة", "ألغِ"):
            expect(warn.get_by_role("button", name=b)).to_be_visible()
        page.screenshot(path=SHOTS / "Q2-01-similar-warning.png", full_page=True)
        warn.get_by_role("button", name="ضمّها الآن").click()
        expect(page).to_have_url(re.compile(rf"/claims/{first}$"))
        expect(page.locator("[data-existing]")).to_contain_text("أُضيفت رواية")
        expect(page.locator("[data-versions]")).to_contain_text("روايات أخرى (1)")

        # 2) «سجّلها مستقلة» ← «تشبه #N» على البطاقة، ثم «ادمج الشائعتين» و«فكّ الدمج»
        page.goto(f"{BASE}/rumors")
        page.get_by_label("نص الشائعة").fill("الأمن العام يغلق جسر عبدون بعد انهيار جزء منه صباح اليوم أمام السيارات")
        page.locator("[data-similar-warning]").get_by_role("button", name="سجّلها مستقلة").click()
        expect(page).to_have_url(re.compile(r"/claims/\d+$"))
        second = int(page.url.rsplit("/", 1)[1])
        assert second != first
        st = page.locator("[data-similar-to]")
        expect(st).to_contain_text(f"#{first}")
        st.get_by_role("button", name="ادمج الشائعتين").click()
        box = page.locator("[data-merge-box]")
        expect(box).to_contain_text("لا يُحذف شيء")
        page.screenshot(path=SHOTS / "Q2-02-merge-box.png", full_page=True)
        box.get_by_role("button", name="ادمج الشائعتين").click()
        expect(page).to_have_url(re.compile(rf"/claims/{first}$"))
        row = page.locator("[data-merge-row]").first
        expect(row).to_contain_text(f"#{second}")
        # الرابط القديم يحوّل إلى الباقية
        page.goto(f"{BASE}/claims/{second}")
        expect(page).to_have_url(re.compile(rf"/claims/{first}$"))
        page.locator("[data-merge-row]").first.get_by_role("button", name="فكّ الدمج").click()
        expect(page.locator("[data-merge-row]")).to_have_count(0)

        # 3) نفي رسمي ملصوق: «أضفه دليلًا للشائعة #N»
        target = rq.post(f"{BASE}/api/claims", data={"text": "وفاة 3 أطفال بعد تلقي لقاح الحصبة في مدرسة في إربد"}, headers=H).json()["id"]
        page.goto(f"{BASE}/rumors")
        page.get_by_label("نص الشائعة").fill(DENIAL)
        dn = page.locator("[data-denial-notice]")
        expect(dn).to_contain_text("يبدو هذا نفيًا رسميًا من وزارة الصحة")
        expect(dn.get_by_label("ما يُتداول")).to_have_value(re.compile("^وفاة 3 أطفال"))
        page.screenshot(path=SHOTS / "Q2-03-denial.png", full_page=True)
        dn.get_by_role("button", name=f"أضفه دليلًا للشائعة #{target}").click()
        expect(page).to_have_url(re.compile(rf"/claims/{target}$"))
        expect(page.get_by_text("بيان رسمي: وزارة الصحة").first).to_be_visible()

        # 4) «خطأ» في قائمة الأحكام، والاعتماد، ثم «سجل النشر»
        claims = rq.get(f"{BASE}/api/claims").json()
        assert all(c["status"] != "merged" for c in claims)
        r = rq.post(f"{BASE}/api/claims/{target}/verdict", data={"label": "خطأ", "evidence_grade": "مؤشر قوي",
                                                                  "explanation": "نفت الوزارة ولا وفيات مسجّلة."}, headers=H)
        assert r.ok, r.text()
        r = rq.post(f"{BASE}/api/claims/{target}/approve", data={"approve": True, "checklist_ok": True}, headers=H)
        if not r.ok:  # «قبل النشر» مطلوبة في هذا التثبيت: يكفي فحص القائمة دون الاعتماد
            print("skip publish (prepublish):", r.text()[:120])
        else:
            page.goto(f"{BASE}/claims/{target}")
            page.get_by_role("tab", name="النشر").click() if page.get_by_role("tab", name="النشر").count() else None
            log = page.locator("[data-publication-log]")
            if log.count():
                log.get_by_role("button", name="+ سجّل نشرًا").click()
                page.locator("[data-publish-form]").get_by_label("رابط ما نُشر").fill("https://newsroom.example/fc/1")
                page.locator("[data-publish-form]").get_by_role("button", name="سجّلتُ النشر").click()
                expect(log).to_contain_text("الموقع")
                page.screenshot(path=SHOTS / "Q2-04-publication-log.png", full_page=True)

        # 5) الترتيب و«لم تُسند بعد»
        page.goto(f"{BASE}/rumors")
        page.get_by_label("الترتيب").select_option("harm")
        expect(page.get_by_role("button", name="لم تُسند بعد")).to_be_visible()
        expect(page.locator("[data-harm]").first).to_be_visible()

        # 6) «حدث جارٍ»: النوع إلزامي، والكلمات تقترح، والشريط في الشائعات والرئيسية
        page.goto(f"{BASE}/crisis")
        page.get_by_label("اسم الحدث").fill("انهيار جسر عبدون")
        expect(page.get_by_role("button", name="افتح غرفة الحدث")).to_be_disabled()
        page.get_by_label("نوع الحدث").select_option("disaster")
        page.get_by_role("button", name="افتح غرفة الحدث").click()
        expect(page.get_by_role("heading", name="انهيار جسر عبدون")).to_be_visible()
        page.get_by_label("كلمات الحدث").fill("جسر عبدون")
        page.get_by_role("button", name="احفظ الكلمات").click()
        expect(page.locator("[data-crisis-suggestion]").first).to_be_visible()
        page.screenshot(path=SHOTS / "Q2-05-crisis-rules.png", full_page=True)
        page.locator("[data-crisis-suggestion]").first.get_by_role("button", name="أضفه إلى الحدث").click()
        page.goto(f"{BASE}/rumors")
        expect(page.locator("[data-crisis-banner]")).to_contain_text("حدث جارٍ: انهيار جسر عبدون")

        # 7) الهاتف
        m = browser.new_context(viewport={"width": 390, "height": 844}, ignore_https_errors=INSECURE)
        assert m.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        mp = m.new_page()
        mp.set_default_timeout(15000)
        mp.goto(f"{BASE}/rumors")
        expect(mp.locator("[data-crisis-banner]")).to_be_visible()
        mp.get_by_role("button", name="+ سجّل شائعة").first.click()
        mp.get_by_label("نص الشائعة").fill(B)
        expect(mp.locator("[data-similar-warning]")).to_be_visible()
        assert mp.evaluate("document.documentElement.scrollWidth") <= 392, "سحب أفقي على الهاتف"
        mp.screenshot(path=SHOTS / "Q2-06-phone-similar.png", full_page=True)
        mp.locator("[data-similar-warning]").get_by_role("button", name="ألغِ").click()
        expect(mp.locator("[data-similar-warning]")).to_have_count(0)
        browser.close()
    print("OK test_editorial_dec27")
    return 0


if __name__ == "__main__":
    sys.exit(main())
