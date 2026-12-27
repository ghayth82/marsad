"""فحص من طرف إلى طرف في متصفح حقيقي (Playwright) لمسار الأساس:
أول تشغيل ← إضافة مستخدم بدورين ← قبول الدعوة ← واجهة كل مستخدم ← «عرض كـ» ← صلاحية فردية.

التشغيل: الخادم يعمل على MARSAD_E2E_URL (افتراضيًا http://localhost:8000) بقاعدة فارغة.
    python e2e/test_foundation.py
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
CHROME = os.environ.get("MARSAD_E2E_CHROME")  # مسار Chrome محلي إن وُجد
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"  # شهادة داخلية (خادم الشبكة الداخلية)
# جهاز مزدحم (CI): إنشاء حساب المدير وحده قد يتجاوز مهلة Playwright الافتراضية (5 ثوانٍ)
expect.set_options(timeout=int(os.environ.get("MARSAD_E2E_TIMEOUT", "15000")))


def nav_items(page) -> list[str]:
    """وجهات القائمة الجانبية (سبع على الأكثر)."""
    return [t.strip() for t in page.locator("nav.nav a .nav-tx").all_inner_texts()]


def sub_tabs(page, path: str) -> list[str]:
    """تبويبات الوجهة التي ينتمي إليها المسار، كما تظهر تحت عنوان الصفحة."""
    page.goto(f"{BASE}{path}")
    bar = page.get_by_role("navigation", name="الأقسام الفرعية")
    expect(bar).to_be_visible()
    return [t.strip() for t in bar.get_by_role("link").all_inner_texts()]


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch()
        def page(w: int, h: int):
            return browser.new_context(viewport={"width": w, "height": h}, ignore_https_errors=INSECURE).new_page()

        admin = page(1440, 900)

        # 1) أول تشغيل: إنشاء المدير
        admin.goto(BASE)
        expect(admin.get_by_text("أنشئ حساب المدير لتبدأ")).to_be_visible()
        admin.get_by_label("الاسم").fill("غيث")
        admin.get_by_label("البريد").fill("ghayth@example.com")
        admin.get_by_label("كلمة المرور (10 أحرف على الأقل)").fill("correct-horse-1")
        admin.get_by_label("تأكيد كلمة المرور").fill("correct-horse-1")
        if os.environ.get("MARSAD_E2E_SETUP_CODE"):  # الخادم: رمز الإعداد الذي طبعه التثبيت
            admin.get_by_label("رمز الإعداد").fill(os.environ["MARSAD_E2E_SETUP_CODE"])
        else:
            expect(admin.get_by_label("رمز الإعداد")).to_have_count(0)  # الجهاز لا يطلبه
        admin.get_by_role("button", name="إنشاء حساب المدير").click()
        # الجولة التعريفية تُفتح وحدها بعد إنشاء الحساب، فوق الرئيسية (لا «تفضيلاتي»)، ثم لا تعود
        tour = admin.get_by_role("dialog")
        expect(tour.get_by_role("heading", name="أهلًا بك في مرصد التحقق")).to_be_visible()
        expect(admin).to_have_url(re.compile(r"/\?welcome=1$"))
        tour.get_by_role("button", name="التالي").click()
        expect(tour.get_by_role("heading", name="أضف مصادرك")).to_be_visible()  # المدير يدير المصادر
        while tour.get_by_role("button", name="التالي").count():
            tour.get_by_role("button", name="التالي").click()
        expect(tour.get_by_text("زر المصباح")).to_be_visible()
        expect(tour.get_by_text("زر «»")).to_have_count(0)
        tour.get_by_role("button", name="ابدأ العمل").click()
        expect(admin.get_by_role("dialog")).to_have_count(0)
        admin.reload()
        expect(admin.get_by_role("dialog")).to_have_count(0)
        # القائمة سبع وجهات بأيقونات مرسومة، ولكل وجهة تبويبات تحت عنوان الصفحة
        expect(admin.locator("nav.nav a", has_text="الإعدادات")).to_have_count(1)  # ينتظر اكتمال القائمة
        expect(admin.locator("nav.nav a svg.ic")).to_have_count(len(nav_items(admin)))
        assert nav_items(admin) == ["الرئيسية", "الأخبار", "التحقق", "التحقيقات", "التقارير", "تعلّم", "الإعدادات"], nav_items(admin)
        assert sub_tabs(admin, "/rumors") == ["الشائعات", "الحملات المنسّقة", "الصور والفيديو", "الصوت", "أدوات التحقق"]
        expect(admin.locator("nav.nav a.on")).to_have_text("التحقق")  # بند واحد نشط
        assert sub_tabs(admin, "/live") == ["الرصد", "القصص", "المصادر"]
        assert sub_tabs(admin, "/me") == ["المساعد الذكي", "الإدارة", "تفضيلاتي"]
        admin.goto(f"{BASE}/claims")  # قائمة الادّعاءات هي «الشائعات»
        expect(admin).to_have_url(f"{BASE}/rumors")
        # تبويبات الإدارة روابط ثابتة: التنقل بينها لا يُطيل العنوان ولا يعرض صفحة فارغة
        # «الإدارة» الجديدة (E5): الرابط القديم يتحوّل، والقائمة الجانبية بعناوين المجموعات
        admin.goto(f"{BASE}/admin/users")
        expect(admin).to_have_url(f"{BASE}/admin/team/users")
        tabs = admin.get_by_role("navigation", name="أقسام الإدارة")
        tabs.get_by_role("link", name="الأدوار", exact=True).click()
        expect(admin).to_have_url(f"{BASE}/admin/team/roles")
        tabs.get_by_role("link", name="التخزين", exact=True).click()
        expect(admin).to_have_url(f"{BASE}/admin/data/storage")
        tabs.get_by_role("link", name="المستخدمون", exact=True).click()
        expect(admin).to_have_url(f"{BASE}/admin/team/users")
        expect(admin.get_by_role("heading", name="إضافة مستخدم")).to_be_visible()
        # «/» يضع المؤشر في البحث العام، والنتيجة الفارغة تقول ذلك بوضوح
        admin.evaluate("document.activeElement && document.activeElement.blur()")  # لا حقل نشط (النقر على زاوية قد يقع على شريط ثابت)
        admin.keyboard.press("/")
        expect(admin.get_by_role("searchbox", name="بحث")).to_be_focused()
        admin.keyboard.type("كلمةلاتوجد")
        admin.keyboard.press("Enter")
        expect(admin).to_have_url(re.compile(r"/search\?q="))
        expect(admin.get_by_text(re.compile(r'لا نتائج لـ[«"]كلمةلاتوجد[»"]\. جرّب كلمة أخرى'))).to_be_visible()
        expect(admin.get_by_text("أضف مصدرًا")).to_have_count(0)
        expect(admin.get_by_role("button", name="التنبيهات")).to_be_visible()
        # التلميحات: سطر تعريف الصفحة وفقاعة عند الوقوف، وتُخفى وتُظهر بزر 💡
        admin.goto(f"{BASE}/sources")
        expect(admin.locator(".page-intro")).to_contain_text("المواقع والقنوات التي يتابعها فريقك")
        admin.get_by_role("button", name="افحص الرابط").hover()
        expect(admin.get_by_role("tooltip")).to_contain_text("الصق رابط الموقع أو القناة في الخانة أولًا")  # سبب تعطّل الزر
        admin.get_by_role("heading", name="حالة الرصد").hover()
        expect(admin.get_by_role("tooltip")).to_contain_text("عدد المصادر حسب حالتها")
        admin.screenshot(path=SHOTS / "01b-hints.png")
        with admin.expect_response(lambda r: "/api/me/preferences" in r.url and r.request.method == "PATCH"):
            admin.get_by_role("button", name="التلميحات").click()  # ننتظر حفظ الاختيار قبل إعادة التحميل
        expect(admin.locator(".page-intro")).to_have_count(0)
        admin.get_by_role("heading", name="حالة الرصد").hover()
        expect(admin.get_by_role("tooltip")).to_have_count(0)
        admin.reload()
        expect(admin.locator(".page-intro")).to_have_count(0)  # الاختيار محفوظ
        bulb = admin.get_by_role("button", name="التلميحات").first
        expect(bulb).to_have_attribute("aria-pressed", "false")  # التفضيلات المحفوظة وصلت قبل الضغط
        bulb.click()
        expect(bulb).to_have_attribute("aria-pressed", "true")
        expect(admin.locator(".page-intro")).to_be_visible(timeout=15000)
        # زر «؟» يفتح شرح هذه الشاشة، والرئيسية فيها «ابدأ من هنا» و«ماذا تريد أن تفعل؟»
        admin.get_by_role("button", name="شرح هذه الشاشة").click()
        # الشرح يفتح في لوحة جانبية فوق الشاشة، ومنها «افتح الدليل كاملًا»
        admin.get_by_role("link", name="افتح الدليل كاملًا").click()
        expect(admin).to_have_url(re.compile(r"/help\?topic=sources"))
        expect(admin.get_by_role("heading", name="معاني الكلمات")).to_be_visible()
        admin.goto(BASE)
        expect(admin.get_by_role("heading", name="ماذا تريد أن تفعل؟")).to_be_visible()
        expect(admin.locator("[data-start]")).to_contain_text("ابدأ من هنا")
        # البداية لم تكتمل: بطاقة الصورة تفتح «وضع المهمة» خطوة بخطوة
        admin.get_by_role("link", name="أتحقق من صورة أو فيديو").click()
        expect(admin).to_have_url(f"{BASE}/mission?job=image")
        admin.goto(f"{BASE}/me")
        expect(admin.get_by_role("navigation", name="الأقسام الفرعية").get_by_role("link", name="الإدارة")).to_have_count(1)  # ينتظر اكتمال القائمة
        admin.screenshot(path=SHOTS / "01-admin-preferences-c.png", full_page=True)

        # 2) المظهر يتغير ويُحفظ: زر الداكن في الأعلى، والخط والألوان من «تفضيلاتي»
        app = admin.locator(".app")
        start_dark = app.get_attribute("data-dark") == "1"
        admin.get_by_role("button", name="الوضع الفاتح" if start_dark else "الوضع الداكن").click()
        expect(app).to_have_attribute("data-dark", "0" if start_dark else "1")
        if not start_dark:
            admin.screenshot(path=SHOTS / "02-dark.png", full_page=True)
        admin.goto(f"{BASE}/me")
        admin.locator("details.pref-fold").first.wait_for(timeout=30000)
        admin.evaluate("() => document.querySelectorAll('details.pref-fold').forEach((d) => { d.open = true; })")  # «تفضيلاتي» مطوية (r2 P3-7)
        admin.get_by_label("الوضع", exact=True).select_option("dark")
        expect(app).to_have_attribute("data-dark", "1")
        admin.get_by_role("button", name="أزرق", exact=True).click()
        expect(app).to_have_attribute("data-accent", "blue")
        admin.get_by_label("نوع الخط", exact=True).select_option("naskh")
        admin.get_by_label("كثافة العرض", exact=True).select_option("compact")
        admin.get_by_label("تباين عالٍ", exact=True).check()
        admin.screenshot(path=SHOTS / "02-appearance.png", full_page=True)
        admin.wait_for_load_state("networkidle")  # كل اختيار يُحفظ فور تغييره؛ ننتظر وصوله قبل إعادة التحميل
        admin.reload()
        expect(app).to_have_attribute("data-accent", "blue")
        expect(app).to_have_attribute("data-density", "compact")
        expect(app).to_have_attribute("data-contrast", "1")
        assert "Naskh" in app.evaluate("e => getComputedStyle(e).fontFamily")
        admin.locator("details.pref-fold").first.wait_for(timeout=30000)
        admin.evaluate("() => document.querySelectorAll('details.pref-fold').forEach((d) => { d.open = true; })")  # مطوية بعد إعادة التحميل
        admin.get_by_role("button", name="إرجاع المظهر الافتراضي").click()
        expect(app).to_have_attribute("data-accent", "teal")
        expect(app).to_have_attribute("data-density", "comfortable")

        # 3) إضافة مستخدم بدوري صحفي وباحث
        admin.goto(f"{BASE}/admin/users")
        form = admin.locator("section.card", has=admin.get_by_role("heading", name="إضافة مستخدم"))
        form.get_by_label("الاسم").fill("سارة")
        form.get_by_label("البريد").fill("sara@example.com")
        form.get_by_role("checkbox", name="الباحث").check()  # الصحفي مختار افتراضيًا
        form.get_by_role("button", name="إنشاء ودعوة").click()
        link = form.locator("code.blk").inner_text()
        assert "/invite?token=" in link
        admin.screenshot(path=SHOTS / "03-admin-users.png", full_page=True)

        # 4) سارة تقبل الدعوة من جهاز آخر
        sara = page(1440, 900)
        sara.goto(link)
        sara.get_by_label("كلمة المرور (10 أحرف على الأقل)").fill("sara-password-1")
        sara.get_by_label("تأكيد كلمة المرور").fill("sara-password-1")
        sara.get_by_role("button", name="متابعة").click()
        expect(sara.get_by_role("dialog").get_by_role("heading", name="أهلًا بك في مرصد التحقق")).to_be_visible()
        expect(sara).to_have_url(re.compile(r"/\?welcome=1$"))  # بعد قبول الدعوة: الرئيسية مع الجولة
        # الجولة على قدر صلاحياتها: الصحفية لا تُطلب منها إضافة مصادر
        sara.get_by_role("button", name="التالي").click()
        expect(sara.get_by_role("dialog").get_by_role("heading", name="مصادر الفريق")).to_be_visible()
        sara.get_by_role("button", name="تخطَّ الجولة").click()
        expect(sara.get_by_role("dialog")).to_have_count(0)
        expect(sara.locator("nav.nav a", has_text="التقارير")).to_have_count(1)  # ينتظر اكتمال القائمة
        items = nav_items(sara)
        assert "التحقق" in items and "التقارير" in items and "التحقيقات" in items, items
        assert "تقييم المواقع" in sub_tabs(sara, "/reports")
        assert "الإدارة" not in sub_tabs(sara, "/me")
        # «اقرأ أول خبر» لم يُشطب لأن المدير فعل شيئًا: خطوات سارة لها وحدها
        sara.goto(BASE)
        live_tile = sara.locator("[data-goals] a.goal", has_text="أقرأ آخر الأخبار")
        expect(live_tile).to_be_visible()
        expect(live_tile).not_to_have_class(re.compile(r"\bdone\b"))  # لا ✓: سارة لم تقرأ خبرًا بعد
        # واجهة سارة مستقلة عن واجهة المدير (المدير غيّر لونه وكثافته، وسارة على الافتراضي)
        expect(sara.locator(".app")).to_have_attribute("data-accent", "teal")

        # 5) «عرض كـ» الباحث يخفي أقسام الصحفي
        # يُحفظ الاختيار على الخادم؛ ننتظر الحفظ قبل الانتقال حتى لا يُلغى الطلب بالانتقال
        with sara.expect_response(lambda r: "/api/me/preferences" in r.url and r.request.method == "PATCH"):
            sara.get_by_label("عرض كـ").select_option("researcher")
        expect(sara.get_by_label("عرض كـ")).to_have_value("researcher")
        # «عرض كـ» يُحفظ في تفضيلات الخادم ثم يُطبَّق؛ ننتظر تطبيقه بدل قراءة التبويبات فورًا (أبطأ على الخادم)
        sub_tabs(sara, "/rumors")
        expect(sara.get_by_role("navigation", name="الأقسام الفرعية").get_by_role("link", name="الصور والفيديو")).to_have_count(0)
        sub_tabs(sara, "/reports")
        expect(sara.get_by_role("navigation", name="الأقسام الفرعية").get_by_role("link", name="تقييم المواقع")).to_have_count(1)
        sara.screenshot(path=SHOTS / "04-sara-view-as-researcher.png", full_page=True)
        with sara.expect_response(lambda r: "/api/me/preferences" in r.url and r.request.method == "PATCH"):
            sara.get_by_label("عرض كـ").select_option("")

        # 6) المدير يسحب صلاحية «عرض تقييم المواقع» من سارة فرديًا
        admin.goto(f"{BASE}/admin/users")
        admin.locator("tr", has_text="sara@example.com").get_by_role("button", name="تعديل").click()
        row = admin.locator("label.chk", has_text="عرض تقييم المواقع")
        row.locator("select").select_option("deny")
        expect(admin.get_by_text("حُفظ الاستثناء.")).to_be_visible()
        admin.screenshot(path=SHOTS / "05-admin-user-overrides.png", full_page=True)
        sara.reload()
        expect(sara.locator("nav.nav a", has_text="التقارير")).to_have_count(1)
        sub_tabs(sara, "/reports")
        expect(sara.get_by_role("navigation", name="الأقسام الفرعية").get_by_role("link", name="تقييم المواقع")).to_have_count(0)

        # 7) المحرّر لا يرى الإدارة، ورابطها المباشر يقول له ذلك بوضوح بدل العودة الصامتة للرئيسية
        sara.goto(f"{BASE}/admin/users")
        expect(sara.get_by_role("heading", name="ليست لديك صلاحية لفتح هذه الصفحة")).to_be_visible()
        sara.get_by_role("link", name="إلى الرئيسية").click()
        expect(sara).to_have_url(f"{BASE}/")

        # 8) عرض الهاتف
        phone = page(390, 844)
        phone.goto(BASE)
        phone.get_by_label("البريد").fill("ghayth@example.com")
        phone.get_by_label("كلمة المرور").fill("correct-horse-1")
        phone.get_by_role("button", name="دخول").click()
        expect(phone.locator("nav.nav")).to_be_visible()
        expect(phone.get_by_role("button", name="المزيد")).to_be_visible()  # الشريط السفلي: خمس وجهات و«المزيد»
        phone.get_by_role("button", name="المزيد").click()
        expect(phone.get_by_role("dialog", name="المزيد").get_by_role("link", name="الإدارة")).to_be_visible()
        phone.get_by_role("dialog", name="المزيد").get_by_role("button", name="إغلاق").click()
        phone.screenshot(path=SHOTS / "06-phone.png", full_page=True)

        browser.close()
    print("E2E: كل الخطوات نجحت")
    return 0


if __name__ == "__main__":
    sys.exit(main())
