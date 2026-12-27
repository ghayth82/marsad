"""أدوات المكتب (J5) من الواجهة: افحص الرابط، حدث جارٍ وصفحته المتجددة، مكتب الانتخابات، التقط من الميدان،
المخاطر القانونية وحق الرد على بطاقة الشائعة، انسخ للمقال وصفحة «كيف تحققنا»، الصفحات العامة والطقس في الإدارة،
نموذج البلاغات العام، وسرعة الاستجابة. على 1440 و390. يعمل بعد test_foundation (المدير موجود)."""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}


def _png() -> bytes:
    from PIL import Image

    b = io.BytesIO()
    Image.new("RGB", (60, 40), (20, 120, 200)).save(b, "PNG")
    return b.getvalue()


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
        cid = rq.post(f"{BASE}/api/claims", data={"text": "الوزير قال إن صرف الرواتب سيتأخر شهرًا كاملًا", "speaker": "وزير المالية"}, headers=H).json()["id"]
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        # ---- أدوات التحقق: الروابط الجديدة
        page.goto(f"{BASE}/tools")
        for k in ("link-check", "crisis", "election", "field", "legal"):
            expect(page.locator(f"[data-desk-link='{k}']")).to_be_visible()

        # ---- الإدارة: الصفحات العامة والطقس
        page.goto(f"{BASE}/admin/public/pages")
        expect(page.get_by_role("heading", name="الصفحات العامة", exact=True)).to_be_visible()
        expect(page.get_by_text("(الافتراضي، دون مفتاح)")).to_be_visible()
        page.get_by_text("Copernicus ERA5", exact=False).first.click()
        expect(page.get_by_text("مفتاح Copernicus (من صفحة حسابك المجاني")).to_be_visible()
        page.get_by_text("Open-Meteo (أرشيف الطقس التاريخي)").click()
        page.get_by_label("صفحة «كيف تحققنا» لكل حكم منشور، والصفحة المتجددة للحدث الجاري").check()
        page.get_by_label("نموذج البلاغات العام (بديل مجاني حتى يجهز حساب واتساب للأعمال)").check()
        expect(page.get_by_role("img", name="رمز QR لنموذج البلاغات")).to_be_visible()
        # «عنوان الصفحات العامة» (r5 B11): دونه تنبيه، والعنوان الداخلي يُنبَّه له صراحة
        expect(page.get_by_text("لم يُكتب «عنوان الصفحات العامة»").first).to_be_visible()
        page.get_by_label("عنوان الصفحات العامة").fill("http://127.0.0.1:8000")
        page.get_by_label("أرقام رسمية مسموحة في النص العام").fill("06 5600600")
        page.get_by_role("button", name="احفظ العنوان والأرقام").click()
        expect(page.get_by_text("هذا عنوان داخلي").first).to_be_visible()
        page.screenshot(path=SHOTS / "500-desk-admin.png", full_page=True)
        page.get_by_label("عنوان الصفحات العامة").fill("")
        page.get_by_role("button", name="احفظ العنوان والأرقام").click()
        expect(page.get_by_text("لم يُكتب «عنوان الصفحات العامة»").first).to_be_visible()

        # ---- افحص الرابط (عنوان رقمي: لا سجل نطاقات)
        page.goto(f"{BASE}/link-check")
        page.get_by_label("الرابط", exact=True).fill(f"{BASE.replace('localhost', '127.0.0.1')}/api/health")
        page.get_by_role("button", name="افحص الرابط").click()
        expect(page.get_by_role("status", name="نتيجة فحص الرابط")).to_be_visible(timeout=30000)
        expect(page.get_by_text("عنوان رقمي لا اسم موقع").first).to_be_visible()
        expect(page.get_by_text("مؤشر: لا يكفي وحده للحكم")).to_be_visible()
        page.screenshot(path=SHOTS / "501-link-check.png", full_page=True)
        # «دون فتح» (r2 B10): لا طلب إلى الرابط، و«@» في الرابط تنبيه صريح
        page.get_by_label("دون فتح").check()
        page.get_by_label("الرابط", exact=True).fill("https://moh.gov.jo@evil.xyz/grant")
        page.get_by_role("button", name="افحص الرابط").click()
        expect(page.get_by_text("ما قبلها (moh.gov.jo) ليس الموقع").first).to_be_visible(timeout=30000)
        expect(page.get_by_text("لم يُفتح الرابط نفسه").first).to_be_visible()

        # ---- حدث جارٍ
        page.goto(f"{BASE}/crisis")
        page.get_by_label("اسم الحدث").fill("منخفض 24 كانون الأول")
        page.get_by_label("نوع الحدث").select_option("storm")  # لا نوع افتراضي (r5 #7)
        page.get_by_role("button", name="افتح غرفة الحدث").click()
        expect(page.get_by_role("heading", name="منخفض 24 كانون الأول")).to_be_visible()
        page.get_by_label("ما نعرفه").fill("أغلقت الأمانة نفق الصويفية")
        page.get_by_role("button", name="احفظ الملخص").click()
        expect(page.get_by_text("حُفظ.")).to_be_visible()
        page.get_by_role("button", name="اعتمد الملخص للصفحة العامة").click()
        expect(page.get_by_text("الملخص معتمد ويظهر أعلى الصفحة العامة.")).to_be_visible()
        page.get_by_role("combobox", name="اختر الشائعة").click()
        page.get_by_role("listbox", name="الشائعات").get_by_role("option").first.click()
        page.get_by_role("button", name="أضف", exact=True).first.click()
        expect(page.locator("[data-crisis-link]")).to_have_count(1)
        page.get_by_label("سطر جديد").fill("لا صحة لتأخير الرواتب، والصرف في موعده.")
        page.locator("[aria-label='الصفحة المتجددة'] button", has_text="أضف").click()
        expect(page.locator("[data-entry='draft']")).to_have_count(1)
        page.get_by_role("button", name="اعتمد", exact=True).click()
        expect(page.locator("[data-entry='approved']")).to_have_count(1)
        page.get_by_label("الصفحة العامة مفعّلة").check()
        link = page.get_by_role("link", name="/public/live/")
        expect(link).to_be_visible()
        page.get_by_role("button", name="جهّز تسليم المناوبة").click()
        expect(page.get_by_label("تسليم المناوبة")).to_contain_text("ما لم يُتحقق منه بعد")
        page.screenshot(path=SHOTS / "502-crisis-room.png", full_page=True)
        pub_live = link.get_attribute("href")
        anon = browser.new_context(viewport={"width": 390, "height": 844})
        ap = anon.new_page()
        ap.goto(f"{BASE}{pub_live}")
        expect(ap.get_by_text("لا صحة لتأخير الرواتب")).to_be_visible()
        expect(ap.get_by_role("heading", name="ما نعرفه")).to_be_visible()
        expect(ap.get_by_text("آخر تحديث").first).to_be_visible()
        ap.screenshot(path=SHOTS / "503-crisis-public-390.png", full_page=True)

        # ---- بطاقة الشائعة: حق الرد والمتحدث والمخاطر القانونية
        rq.post(f"{BASE}/api/claims/{cid}/verdict", data={"label": "مفبرك", "evidence_grade": "مؤشر قوي", "explanation": "لم يصرّح الوزير بذلك، والرواتب تُصرف في موعدها."}, headers=H)
        page.goto(f"{BASE}/claims/{cid}")
        page.get_by_role("tab", name="العمل").click()
        expect(page.locator("[data-reply-right]")).to_be_visible()
        page.get_by_label("اسم المتحدث").fill("وزير المالية")
        page.locator("[data-speaker-panel]").get_by_role("button", name="اربط", exact=True).click()
        expect(page.locator("[data-speaker-panel]").get_by_role("link", name="وزير المالية")).to_be_visible()
        page.get_by_role("button", name="سجّل إنذارًا أو شكوى").click()
        page.locator("[data-legal]").get_by_label("العنوان").fill("إنذار من محامي جهة ما")
        page.locator("[data-legal]").get_by_label("ضع «حفظًا قانونيًا» الآن").check()
        page.locator("[data-legal]").get_by_role("button", name="سجّل", exact=True).click()
        expect(page.locator("[data-risk]")).to_have_count(1)
        expect(page.locator("[data-legal] .pill", has_text="حفظ قانوني")).to_be_visible()
        page.screenshot(path=SHOTS / "504-claim-desk-work.png", full_page=True)

        # ---- النشر: انسخ للمقال وصفحة «كيف تحققنا»
        rq.post(f"{BASE}/api/prepublish/claim/{cid}/override", data={"reason": "فحص آلي للواجهة"}, headers=H)
        r = rq.post(f"{BASE}/api/claims/{cid}/approve", data={"approve": True}, headers=H)
        assert r.ok, r.text()
        page.reload()
        page.get_by_role("tab", name="النشر").click()
        sn = page.locator("[data-snippet]")
        sn.get_by_label("رابط المقال المنشور").fill("https://example.org/fact/1")
        sn.get_by_role("button", name="جهّز النص").click()
        expect(page.get_by_label("نص المقال بصيغة HTML")).to_contain_text("ClaimReview")
        pv = page.locator("[data-verdict-page]")
        pv.get_by_role("button", name="انشر صفحة الحكم").click()
        if pv.get_by_text("راجع الخصوصية").count():
            pass  # أسماء تحتاج قرارًا: القرار للمحرّر من «فحص الخصوصية»
        else:
            expect(pv.get_by_role("img", name="رمز QR لصفحة الحكم")).to_be_visible()
            href = pv.get_by_role("link", name="/public/v/").get_attribute("href")
            ap.goto(href)
            expect(ap.get_by_text("مفبرك").first).to_be_visible()
            ap.screenshot(path=SHOTS / "505-verdict-page-390.png", full_page=True)
        page.screenshot(path=SHOTS / "506-claim-desk-publish.png", full_page=True)

        # ---- مكتب الانتخابات
        page.goto(f"{BASE}/election")
        expect(page.get_by_role("heading", name="مكتب الانتخابات")).to_be_visible()
        expect(page.get_by_role("link", name="وزير المالية")).to_be_visible()
        page.get_by_role("button", name="أضف الهيئة المستقلة للانتخاب إلى المصادر").click()
        expect(page.get_by_text("الهيئة المستقلة للانتخاب في المصادر الرسمية.")).to_be_visible()
        page.screenshot(path=SHOTS / "507-election.png", full_page=True)

        # ---- التقط من الميدان (390)
        mob = browser.new_context(viewport={"width": 390, "height": 844}, ignore_https_errors=INSECURE)
        assert mob.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        mp = mob.new_page()
        mp.on("pageerror", lambda e: errors.append(str(e)))
        mp.goto(f"{BASE}/field")
        mp.get_by_role("combobox", name="اختر الشائعة").click()
        mp.get_by_role("listbox", name="الشائعات").get_by_role("option").first.click()
        mp.get_by_label("التقط صورة أو فيديو").set_input_files({"name": "ميدان.png", "mimeType": "image/png", "buffer": _png()})
        expect(mp.get_by_text("ما لم يتغير في الطريق: 1 من 1")).to_be_visible(timeout=20000)
        mp.screenshot(path=SHOTS / "508-field-390.png", full_page=True)

        # ---- نموذج البلاغات العام (390، دون دخول)
        ap.goto(f"{BASE}/public/tip")
        ap.get_by_label("ما الذي وصلك؟").fill("رسالة تقول إن الدوام معطل غدًا في كل المدارس")
        ap.wait_for_timeout(3200)  # النموذج لا يُرسل قبل 3 ثوانٍ من فتحه (حماية من البرامج الآلية)
        ap.get_by_role("button", name="أرسل البلاغ").click()
        expect(ap.get_by_text("وصل بلاغك، شكرًا لك")).to_be_visible()
        ap.screenshot(path=SHOTS / "509-public-tip-390.png", full_page=True)
        # على هاتف حقيقي (is_mobile، 360): الحقل الخفي لا يوسّع الصفحة (r5 B1)
        phone = browser.new_context(viewport={"width": 360, "height": 740}, is_mobile=True, device_scale_factor=2, has_touch=True,
                                    ignore_https_errors=INSECURE)
        pp = phone.new_page()
        pp.goto(f"{BASE}/public/tip")
        sw, iw = pp.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
        assert sw <= iw, (sw, iw)
        pp.get_by_label("ما الذي وصلك؟").fill("صورة تقول إن الجسر انهار")
        pp.wait_for_timeout(3200)
        pp.get_by_role("button", name="أرسل البلاغ").click()
        expect(pp.get_by_text("وصل بلاغك، شكرًا لك")).to_be_visible()
        pp.screenshot(path=SHOTS / "509b-public-tip-mobile-360.png", full_page=True)

        # ---- سرعة الاستجابة
        page.goto(f"{BASE}/stats?tab=turnaround")
        expect(page.get_by_role("heading", name="سرعة الاستجابة")).to_be_visible()
        expect(page.get_by_text("الوسيط من أول ظهور الشائعة إلى اعتماد حكمها")).to_be_visible()
        page.screenshot(path=SHOTS / "510-turnaround.png", full_page=True)

        # ---- طقس ذلك اليوم في المكان والوقت (المصدر ظاهر)
        page.goto(f"{BASE}/media-lab")
        assert not errors, errors
        browser.close()
    print("desk tools e2e: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
