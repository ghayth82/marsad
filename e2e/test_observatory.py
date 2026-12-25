"""فحص المتصفح للمرصد العام (الفريق ز5):
بطاقة الادّعاء: المحافظة والموضوع مقترحان من النص ويغيّرهما الصحفي؛ «كيف تحققنا» بعد اعتماد الحكم يُراجع ويُعتمد؛
النشرة الأسبوعية: «أنشئ الآن» ← تحرير قسم ← معاينة ← اعتماد ← تصدير؛
خريطة الإشاعات: المحافظة الملونة بعددها، ونقرها يعرض ادّعاءاتها، والجدول البديل والمفتاح؛
المواسم: القواعد الجاهزة، قاعدة جديدة، و«متوقع هذا الأسبوع» في الرئيسية؛ 1440 و390.
لا اتصال بالإنترنت. يحتاج الخادم على MARSAD_E2E_URL."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
CHROME = os.environ.get("MARSAD_E2E_CHROME")
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}


def no_overflow(page) -> None:
    w = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    assert w <= 2, f"تمرير أفقي بعرض {w}px"


def claim(req, text: str, label: str = "مضلل", note: str = "") -> int:
    cid = req.post(f"{BASE}/api/claims", data={"text": text}, headers=H).json()["id"]
    if note:
        assert req.post(f"{BASE}/api/claims/{cid}/evidence", data={"kind": "note", "title": note, "grade": "مؤشر قوي"}, headers=H).ok
    assert req.post(f"{BASE}/api/claims/{cid}/verdict", data={"label": label, "evidence_grade": "مؤشر قوي",
                                                              "explanation": "شرح الحكم بجمل بسيطة."}, headers=H).ok
    req.post(f"{BASE}/api/prepublish/claim/{cid}/override", data={"reason": "تهيئة الفحص الآلي"}, headers=H)  # «قبل النشر» يفرضها الخادم
    r = req.post(f"{BASE}/api/claims/{cid}/approve", data={}, headers=H)
    assert r.ok, r.text()
    return cid


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, ignore_https_errors=INSECURE)
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        req = ctx.request
        if req.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert req.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert req.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        req.put(f"{BASE}/api/admin/settings/four-eyes", data={"enabled": False}, headers=H)

        cid = claim(req, "انقطاع المياه عن الزرقاء والرصيفة ثلاثة أيام", note="اتصلت بشركة المياه فنفت أي انقطاع مبرمج")
        claim(req, "ارتفاع أسعار البنزين في الزرقاء الأسبوع القادم", label="مفبرك")
        claim(req, "تعطيل المدارس في إربد بسبب الثلوج", label="صحيح")

        # 1) بطاقة الادّعاء: المكان والموضوع، و«كيف تحققنا»
        page.goto(f"{BASE}/claims/{cid}")
        page.get_by_role("tab", name="العمل").click()  # «المزيد» في بطاقة الادّعاء
        # المكان والموضوع مطويّان تحت «تفاصيل التحرير»: لا يظهران قبل فتحها
        place = page.get_by_role("region", name="المكان والموضوع")
        expect(place).to_be_hidden()
        page.locator("details[data-secondary-fold] > summary").filter(has_text="تفاصيل التحرير").click()
        expect(place.get_by_label("المحافظة")).to_have_value("الزرقاء")
        expect(place.get_by_role("combobox", name="الموضوع", exact=True)).to_have_value("الخدمات")
        expect(place.get_by_text(re.compile("اقتراح من النص"))).to_be_visible()
        place.get_by_label("المحافظة").select_option("عمّان")
        expect(place.get_by_text("حددهما الصحفي.")).to_be_visible()
        place.get_by_role("button", name=re.compile("عُد إلى الاقتراح")).click()
        expect(place.get_by_label("المحافظة")).to_have_value("الزرقاء")
        how = page.get_by_role("region", name="كيف تحققنا")
        expect(how.get_by_text("مسودة", exact=True)).to_be_visible()
        box = how.get_by_label("نص «كيف تحققنا»")
        expect(box).to_have_value(re.compile("اتصلنا بشركة المياه"))
        box.fill("تواصلنا مع شركة المياه فنفت أي انقطاع مبرمج في الزرقاء والرصيفة.")
        how.get_by_role("button", name="حفظ").click()
        expect(how.get_by_text("حُفظ. راجعه ثم اعتمده.")).to_be_visible()
        how.get_by_role("button", name="اعتمد الشرح").click()
        expect(how.get_by_text("معتمد", exact=True)).to_be_visible()
        assert "تواصلنا مع شركة المياه" in req.get(f"{BASE}/api/claims/{cid}/card").json()["how"]
        page.screenshot(path=SHOTS / "G5-01-claim-place-howwe.png", full_page=True)

        # 2) النشرة الأسبوعية
        page.goto(f"{BASE}/observatory")
        expect(page).to_have_url(re.compile(r"/observatory/bulletin"))
        expect(page.get_by_role("link", name="المرصد العام").first).to_be_visible()
        page.get_by_role("button", name="أنشئ الآن").click()
        expect(page).to_have_url(re.compile(r"/observatory/bulletin/\d+$"))
        ed = page.get_by_role("region", name="تحرير النشرة")
        expect(ed.get_by_text("مسودة: لا تُنشر قبل أن يعتمدها المحرّر.")).to_be_visible()
        # المحرر المرئي: النص كما سيُنشر (قائمة وعريض) لا رموز «- » و«**»
        verdicts = ed.get_by_label("نص القسم: أحكام الأسبوع")
        expect(verdicts.locator("li", has_text="انقطاع المياه عن الزرقاء")).to_have_count(1)
        expect(verdicts).to_contain_text("تواصلنا مع شركة المياه")  # «الحكم: … : الحقيقة» أولًا (25 ديسمبر، r5 B10)
        expect(verdicts.locator("b").first).to_be_visible()
        assert "**" not in verdicts.inner_text()
        closing = ed.get_by_label("نص القسم: قبل أن تشارك")
        closing.fill("أرسل إلينا ما يصلك قبل مشاركته.")
        closing.press("End")
        ed.get_by_role("button", name=re.compile("بند قائمة في القسم 6")).click()
        expect(closing.locator("li")).to_have_text("أرسل إلينا ما يصلك قبل مشاركته.")
        ed.get_by_role("button", name="حفظ التعديلات").click()
        expect(ed.get_by_text("حُفظ.", exact=True)).to_be_visible()
        ed.get_by_role("button", name="معاينة").click()
        expect(ed.get_by_role("heading", name="أحكام الأسبوع")).to_be_visible()
        expect(ed.get_by_role("listitem").filter(has_text="أرسل إلينا ما يصلك")).to_be_visible()
        assert "تقييم" not in ed.inner_text()
        ed.get_by_role("button", name="اعتماد النشرة").click()
        expect(ed.get_by_text(re.compile("اعتمدها غيث"))).to_be_visible()
        expect(page.get_by_text("معتمدة", exact=True).first).to_be_visible()
        bid = page.url.rsplit("/", 1)[1]
        # «أنشئ الآن» مرة ثانية للأسبوع نفسه: سؤال لا نسخة مكررة (المعتمدة لا تُعدّ، فننشئ مسودة ثم نسأل)
        page.get_by_role("button", name="أنشئ الآن").click()
        expect(page).not_to_have_url(re.compile(rf"/observatory/bulletin/{bid}$"))
        draft_url = page.url
        page.get_by_role("button", name="أنشئ الآن").click()
        ask = page.get_by_role("alertdialog", name="مسودة موجودة")
        expect(ask).to_contain_text("توجد مسودة لهذا الأسبوع")
        ask.get_by_role("button", name="افتح المسودة").click()
        expect(page).to_have_url(draft_url)
        # الموعد بنظام 24 ساعة
        page.get_by_role("combobox", name="الساعة", exact=True).select_option("21")
        page.get_by_role("button", name="حفظ الموعد").click()
        expect(page.get_by_text("حُفظ الموعد.")).to_be_visible()
        assert req.get(f"{BASE}/api/observatory/bulletins").json()["schedule"]["time"].startswith("21:")
        page.goto(f"{BASE}/observatory/bulletin/{bid}")
        ed = page.get_by_role("region", name="تحرير النشرة")
        r = req.get(f"{BASE}/api/observatory/bulletins/{bid}/export?fmt=docx")
        assert r.ok and r.body()[:2] == b"PK"
        assert "• أرسل إلينا ما يصلك" in req.get(f"{BASE}/api/observatory/bulletins/{bid}/export?fmt=text").text()
        ed.get_by_role("button", name="تصدير").click()
        expect(page.get_by_role("dialog")).to_be_visible()
        page.screenshot(path=SHOTS / "G5-02-bulletin.png", full_page=True)
        page.keyboard.press("Escape")

        # 3) خريطة الشائعات
        page.goto(f"{BASE}/observatory/map")
        expect(page.get_by_label("من", exact=True)).to_have_value(re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$"))  # يوم/شهر/سنة لا شهر/يوم
        expect(page.locator("svg text").filter(has_text=re.compile("^جرش \\d+$"))).to_have_count(1)  # الأسماء الصغيرة في عمود بخط إشارة
        # الافتراضي: ما حُكم بأنه مفبرك أو مضلل؛ هنا كل الادّعاءات
        expect(page.get_by_role("combobox", name="ما يُعدّ")).to_have_value("false")
        page.get_by_role("combobox", name="ما يُعدّ").select_option("all")
        z = page.locator('path[data-gov="الزرقاء"]')
        expect(z).to_have_attribute("aria-label", re.compile("الزرقاء: شائعتان"))
        expect(page.locator('path[data-gov="إربد"]')).to_have_attribute("aria-label", re.compile("شائعة واحدة"))
        expect(page.get_by_label("مفتاح الألوان")).to_be_visible()
        z.hover()
        expect(page.locator(".ob-tip")).to_contain_text("الزرقاء")
        z.click()
        side = page.get_by_role("region", name="الزرقاء")
        expect(side.get_by_role("link", name=re.compile("انقطاع المياه عن الزرقاء"))).to_be_visible()
        table = page.get_by_role("region", name="الأرقام في جدول")
        expect(table.get_by_role("row", name=re.compile("الزرقاء 2"))).to_be_visible()
        page.get_by_role("combobox", name="الموضوع", exact=True).select_option("الاقتصاد")
        expect(z).to_have_attribute("aria-label", re.compile("الزرقاء: شائعة واحدة"))
        page.screenshot(path=SHOTS / "G5-03-map.png", full_page=True)

        # 4) المواسم
        page.goto(f"{BASE}/observatory/seasons")
        for n in ("التوجيهي", "الرواتب", "المنخفضات والثلوج", "رمضان والأعياد", "الامتحانات الجامعية", "أسعار المحروقات"):
            expect(page.locator(".ob-rules").get_by_text(n, exact=True)).to_be_visible()
        page.get_by_role("button", name="قاعدة جديدة").click()
        form = page.get_by_role("form", name="قاعدة جديدة")
        form.get_by_label("اسم الموسم").fill("موسم الزيتون")
        form.get_by_label("كانون الأول").check()
        form.get_by_label("الاقتصاد").check()
        form.get_by_label(re.compile("الكلمات التي يُراقب ذكرها")).fill("الزيتون، معاصر الزيتون، زيت الزيتون")
        form.get_by_role("button", name="حفظ").click()
        expect(page.get_by_text("أُضيفت القاعدة.")).to_be_visible()
        expect(page.locator(".ob-rules").get_by_text("موسم الزيتون", exact=True)).to_be_visible()
        exp = page.get_by_role("region", name="متوقع هذا الأسبوع")
        expect(exp.get_by_text("موسم الزيتون", exact=True)).to_be_visible()
        page.screenshot(path=SHOTS / "G5-04-seasons.png", full_page=True)
        page.goto(BASE)
        expect(page.get_by_role("region", name="متوقع هذا الأسبوع")).to_be_visible()
        page.screenshot(path=SHOTS / "G5-05-home-expected.png", full_page=True)

        # 5) الهاتف
        m = browser.new_context(viewport={"width": 390, "height": 844}, ignore_https_errors=INSECURE)
        m.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H)
        mp = m.new_page()
        mp.on("pageerror", lambda e: errors.append(str(e)))
        for path, name in ((f"/observatory/bulletin/{bid}", "bulletin"), ("/observatory/map", "map"), ("/observatory/seasons", "seasons"),
                           (f"/claims/{cid}", "claim")):
            mp.goto(f"{BASE}{path}")
            mp.wait_for_load_state("networkidle")
            no_overflow(mp)
            mp.screenshot(path=SHOTS / f"G5-06-mobile-{name}.png", full_page=True)
        expect(mp.locator('path[data-gov="الزرقاء"]')).to_have_count(0)  # آخر صفحة: الادّعاء
        # نموذج قاعدة بفترة تواريخ وأيام هجرية على الهاتف: لا تمرير أفقي (كان 471px)
        mp.goto(f"{BASE}/observatory/seasons")
        mp.get_by_role("button", name="قاعدة جديدة").click()
        f = mp.get_by_role("form", name="قاعدة جديدة")
        f.get_by_label("متى يأتي؟").select_option("hijri")
        f.get_by_role("button", name="إضافة أيام").click()
        f.get_by_role("button", name="إضافة فترة").click()
        f.get_by_label("من", exact=True).fill("1/3/2027")
        expect(f.get_by_label("من", exact=True)).to_have_value("1/3/2027")
        no_overflow(mp)
        mp.screenshot(path=SHOTS / "G5-07-mobile-season-form.png", full_page=True)
        browser.close()
        assert not errors, errors
    print("المرصد العام: نجح")
    return 0


if __name__ == "__main__":
    sys.exit(main())
