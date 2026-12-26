"""فحص المتصفح لبطاقة الادّعاء: تسجيل ← صورة تُرفق من البطاقة ← اقتراحات المحركات داخل البطاقة ← دليل قاطع ← اقتراح حكم ← اعتماد ← ClaimReview."""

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


def field(page, label):
    import re

    return page.locator("label.fld").filter(has_text=re.compile(rf"^\s*{label}"))


def gps_jpeg(path: Path) -> None:
    """صورة فيها تاريخ التقاط قديم وموقع (عمّان) في بياناتها الوصفية."""
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (640, 420), (60, 110, 160))
    d = ImageDraw.Draw(im)
    for i in range(10):
        d.ellipse((i * 53 % 540, i * 71 % 320, i * 53 % 540 + 90, i * 71 % 320 + 70), fill=(i * 25 % 255, 180 - i * 11, i * 37 % 255))
    ex = Image.Exif()
    ex[0x010F], ex[0x0110] = "TestCam", "X1"
    ex.get_ifd(0x8769)[0x9003] = "2023:02:14 09:15:00"
    g = ex.get_ifd(0x8825)
    g[1], g[2], g[3], g[4] = "N", (31.0, 57.0, 0.0), "E", (35.0, 55.0, 48.0)
    im.save(path, "JPEG", quality=90, exif=ex)


def engine_body(e: dict, enabled: bool) -> dict:
    """جسم تعديل المحرك من بياناته العامة (المفتاح لا يُرسل فيبقى كما هو)."""
    keys = ("name", "provider", "model", "base_url", "price_in", "price_out", "monthly_limit_usd", "options")
    return {**{k: e.get(k) for k in keys if k in e}, "enabled": enabled, "options": e.get("options") or {}}


def verdict(label, grade, why):
    return {"label": label, "evidence": grade, "reasoning": why, "items": []}


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    import tempfile

    tmp = Path(tempfile.mkdtemp())
    gps_jpeg(tmp / "طوابير.jpg")
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, ignore_https_errors=INSECURE)
        page = ctx.new_page()
        if ctx.request.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert ctx.request.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert ctx.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        page.goto(f"{BASE}/rumors")
        page.get_by_label("نص الشائعة").fill("صورة تُظهر طوابير طويلة أمام محطات الوقود صباح اليوم")
        page.get_by_role("button", name="تسجيل وفتح البطاقة").click()
        expect(page.get_by_text("«صورة تُظهر طوابير طويلة أمام محطات الوقود صباح اليوم»")).to_be_visible()
        cid = int(page.url.rstrip("/").rsplit("/", 1)[-1])

        # 1) صورة تُرفق من البطاقة نفسها: تُفحص وتُرفق في خطوة، بتاريخ التقاطها وموقعها
        page.get_by_role("tab", name="أرفق صورة أو فيديو أو تسجيلًا").click()
        expect(page.get_by_text("الصور حتى 30 ميغابايت", exact=False)).to_be_visible()
        page.get_by_label("ملف الدليل").set_input_files(str(tmp / "طوابير.jpg"))
        res = page.get_by_label("نتيجة الفحص")
        expect(res).to_contain_text("فُحص الملف وأُرفق دليلًا", timeout=90000)
        expect(res).to_contain_text("الصورة أقدم من الادّعاء بـ")
        expect(res).to_contain_text("مؤشر (لا يكفي وحده للحكم)")
        expect(res.get_by_role("link", name="موقع الالتقاط على الخريطة")).to_have_attribute("href", re.compile(r"openstreetmap\.org/\?mlat=31\.95&mlon=35\.93"))
        ev = page.get_by_label("الأدلة")
        expect(ev.locator("[data-evidence]")).to_have_count(1)
        expect(ev.locator("[data-evidence]")).to_contain_text("مؤشر (لا يكفي وحده للحكم)")
        page.screenshot(path=SHOTS / "33-claim-attach-image.png", full_page=True)
        # الملف نفسه مرة ثانية: لا يُرفق مرتين
        page.get_by_label("ملف الدليل").set_input_files(str(tmp / "طوابير.jpg"))
        expect(res).to_contain_text("مرفق بهذه الشائعة من قبل", timeout=60000)
        expect(ev.locator("[data-evidence]")).to_have_count(1)

        # 2) اقتراح الحكم داخل البطاقة: بلا محرك ← رسالة واضحة؛ بمحركين مختلفين ← الخلاف ظاهر والقرار للصحفي
        # ما بقي مفعّلًا من فحص سابق (test_engines) يُعطَّل مؤقتًا ثم يُعاد كما كان
        req = ctx.request
        left = [e for e in req.get(f"{BASE}/api/engines").json()["engines"] if e["enabled"]]
        for e in left:
            assert req.put(f"{BASE}/api/engines/{e['id']}", headers=H, data=engine_body(e, enabled=False)).ok
        if left:
            page.reload()
        expect(page.get_by_label("قرار الصحفي").get_by_text("غير جاهز: لم تُختر خدمة بعد")).to_be_visible()  # وفي «خطة تحقق» سببها أيضًا
        expect(page.get_by_role("link", name="افتح «المساعد الذكي»")).to_have_attribute("href", "/engines")
        before = req.get(f"{BASE}/api/engines").json()["settings"]
        eids = [req.post(f"{BASE}/api/engines", headers=H, data={"name": n, "provider": "fake", "model": "fake", "options": {"fake_output": o}}).json()["id"]
                for n, o in [("المحرك الأول", verdict("مضلل", "مؤشر قوي", "الصورة أقدم من التاريخ المدّعى.")),
                             ("المحرك الثاني", verdict("صحيح", "لا يكفي", "لا دليل على أنها قديمة."))]]
        assert req.put(f"{BASE}/api/engines/settings/current", headers=H, data={"mode": "multi", "multi_engine_ids": eids, "merge_engine_id": None}).ok
        page.reload()
        page.get_by_role("button", name="اقترح حكمًا بالمساعد الذكي").click()
        panel = page.get_by_label("اقتراحات المساعد الذكي")
        expect(panel.get_by_role("status")).to_contain_text("اقتراحات المساعد الذكي مختلفة", timeout=30000)
        expect(panel.get_by_role("status")).to_contain_text("القرار لك")
        expect(panel).to_contain_text("المحرك الأول")
        expect(panel).to_contain_text("المحرك الثاني")
        assert "$" not in panel.inner_text() and "@1.0" not in panel.inner_text() and "fake" not in panel.inner_text()
        assert page.url.endswith(f"/claims/{cid}")  # لم يغادر البطاقة
        page.screenshot(path=SHOTS / "34-claim-engines.png", full_page=True)
        panel.get_by_role("button", name="انقل اقتراح المحرك الأول إلى النموذج").click()
        expect(field(page, "الحكم").locator("select")).to_have_value("مضلل")
        assert req.put(f"{BASE}/api/engines/settings/current", headers=H, data=before).ok
        for e in eids:
            req.delete(f"{BASE}/api/engines/{e}", headers=H)
        for e in left:
            assert req.put(f"{BASE}/api/engines/{e['id']}", headers=H, data=engine_body(e, enabled=True)).ok

        # 3) دليل مكتوب ثم الحكم
        page.get_by_role("tab", name="اكتب دليلًا").click()
        page.get_by_label("ما الذي وجدته وما الذي يثبته؟").fill("البصمة البصرية تطابق صورة منشورة في مارس 2024")
        # «قاطع» يُكتسب: الملاحظة دون رابط لا تكون «قاطع» (الخيار معطّل وسببه ظاهر)، ونتيجة الفحص تكون
        opt = page.locator("#ev-grade option[value='قاطع']")
        assert opt.evaluate("o => o.disabled"), opt.evaluate("o => o.outerHTML + ' | ' + document.querySelector('#ev-kind').value")
        page.get_by_label("نوع الدليل").select_option("check")
        page.get_by_label("درجة هذا الدليل", exact=True).select_option("قاطع")
        page.get_by_role("button", name="إضافة دليل").click()
        expect(page.get_by_text("أُضيف الدليل.")).to_be_visible()
        expect(page.get_by_label("خطوات التحقق")).to_contain_text("الأدلة")  # ١ الأدلة ← ٢ الحكم ← ٣ قبل النشر ← ٤ الاعتماد
        field(page, "الحكم").locator("select").select_option("مضلل")
        page.get_by_label("وصف إضافي للحكم").select_option("مجتزأ / خارج السياق")  # يرجع إلى «مضلل» في الإحصاءات
        field(page, "درجة الدليل").locator("select").select_option("قاطع")
        field(page, "الشرح").locator("textarea").fill("الصورة من مارس 2024، وأُعيد نشرها على أنها من اليوم.")
        page.get_by_role("button", name="أرسل الحكم للاعتماد").click()
        expect(page.locator("[data-verdict-sent]")).to_contain_text("بانتظار الاعتماد")  # النموذج يُطوى إلى ملخص
        expect(page.get_by_role("button", name="ارفض الاقتراح وأعده للكاتب")).to_be_visible()  # لا «رفض» ملتبس
        # الاعتماد قبل إكمال القائمة: تنفتح القائمة ويقف المؤشر على أول بند، والتنبيه يزول حين تُتجاوز
        page.get_by_role("button", name="اعتماد", exact=True).click()
        expect(page.locator("[data-msg=approve]")).to_contain_text("قبل الاعتماد")
        expect(page.locator("[data-prepublish=claim] input[type=checkbox]:focus")).to_have_count(1)
        expect(page.get_by_role("button", name="علّم الكل")).to_have_count(0)
        page.screenshot(path=SHOTS / "30a-claim-prepublish-focus.png", full_page=True)
        # مكتب الاعتماد: الحكم ينتظر هنا مع أدلته وتنبيهاته
        page.goto(f"{BASE}/claims/desk")
        row = page.locator(f"[data-desk-row='{cid}']")
        expect(row).to_contain_text("مضلل (مجتزأ / خارج السياق)")
        expect(row).to_contain_text("الأدلة")
        page.screenshot(path=SHOTS / "30b-approval-desk.png", full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        page.screenshot(path=SHOTS / "30b-approval-desk-390.png", full_page=True)
        page.goto(f"{BASE}/claims/{cid}")
        expect(page.get_by_role("toolbar", name="قرار المحرّر")).to_be_visible()  # شريط الاعتماد على الهاتف
        page.screenshot(path=SHOTS / "30c-claim-mobile-bar-390.png")
        page.set_viewport_size({"width": 1440, "height": 900})
        assert req.post(f"{BASE}/api/prepublish/claim/{cid}/override", data={"reason": "الدليل قاطع (فحص آلي)"}, headers=H).ok  # قائمة «قبل النشر»
        page.reload()
        page.get_by_role("button", name="اعتماد", exact=True).click()
        expect(page.get_by_text("حكم معتمد")).to_be_visible()
        expect(page.locator("[data-verdict-done]")).to_contain_text("مضلل")  # بعد الاعتماد: الحكم ملخّصًا ونموذج التصحيح مطوي
        expect(page.get_by_role("button", name="أرسل التصحيح للاعتماد")).to_have_count(0)
        page.get_by_role("tab", name="السجل").click()
        expect(page.locator("[data-prepublish-record]")).to_contain_text("تجاوزها")  # سجل «قبل النشر» يبقى للقراءة في «المزيد ← السجل»
        page.get_by_role("tab", name="النشر").click()
        # ClaimReview برابط المقال المنشور فقط: دونه تنبيه، ومعه زر التنزيل (ولا عنوان داخلي في الملف)
        page.locator("[data-web-publish] summary").click()  # «للمحرّر: النشر على الويب»
        cr = page.get_by_label("لمواقع التحقق")
        expect(cr.get_by_role("note")).to_contain_text("رابط المقال المنشور")
        cr.get_by_label("رابط المقال المنشور").fill("https://fact.example.org/2026/12/fuel-queues")
        cr.get_by_role("button", name="احفظ الرابط").click()
        expect(cr.get_by_role("button", name="نزّل ملف مواقع التحقق")).to_be_visible()
        body = req.get(f"{BASE}/api/claims/{cid}").json()["claimreview"]
        assert body["url"].startswith("https://fact.example.org") and "localhost" not in str(body) and "127.0.0.1" not in str(body), body
        assert body["reviewRating"]["alternateName"] == "مجتزأ / خارج السياق"
        # حزمة جاهزة للنشر: ملف واحد فيه البطاقتان ونص المشاركة والنص البديل وتقرير Word وClaimReview
        with page.expect_download() as dl:
            page.get_by_role("button", name="حزمة جاهزة للنشر").click()
        import zipfile

        z = zipfile.ZipFile(dl.value.path())
        names = z.namelist()
        assert dl.value.suggested_filename.startswith("حزمة جاهزة للنشر - ") and len(names) == 6, names
        assert any(n.startswith("نص بديل - ") for n in names), names
        assert sum(n.endswith(".png") for n in names) == 2 and any(n.endswith(".docx") for n in names) and any(n.endswith(".json") for n in names)
        # بيان توضيحي من الحكم المعتمد: مسودة يعدّلها الصحفي ويعتمدها، ولا يُنشر شيء
        sp = page.get_by_label("بيان توضيحي")
        sp.get_by_role("button", name="اكتب المسودة").click()
        expect(sp.get_by_label("نص البيان")).to_have_value(re.compile(r"^بيان توضيحي"))
        sp.get_by_role("button", name="اعتمد المسودة").click()
        expect(sp.get_by_role("status")).to_contain_text("لم يُنشر شيء")
        page.screenshot(path=SHOTS / "30-claim-card.png", full_page=True)
        # بطاقة النتيجة بلون الحكم: «مضلل» أحمر لا أخضر
        # اسم البطاقة لقارئ الشاشة هو نصها البديل: «بطاقة تحقق من {الجهة}: الحكم «مضلل». …»
        canvas = page.get_by_role("img", name=re.compile(r"^بطاقة(: | تحقق من .+: الحكم «)مضلل"))
        expect(canvas).to_be_visible()
        page.wait_for_timeout(500)
        r, g, b = page.evaluate("""() => { const c = document.querySelector('canvas[role="img"][aria-label*="مضلل"]');
            return Array.from(c.getContext('2d').getImageData(540, 6, 1, 1).data).slice(0, 3); }""")
        assert r > 150 and g < 120 and b < 80, (r, g, b)
        ctx.grant_permissions(["clipboard-read", "clipboard-write"])
        page.get_by_role("button", name="انسخ النص للمشاركة").click()
        expect(page.get_by_text("نُسخ النص.", exact=False).or_(page.get_by_label("نص المشاركة"))).to_be_visible()
        # تقرير الادّعاء: Word ثم صفحة الطباعة
        page.get_by_role("button", name="تقرير الشائعة").click()
        dlg = page.get_by_role("dialog", name="تصدير: تقرير الشائعة")
        expect(dlg).to_be_visible()
        page.screenshot(path=SHOTS / "31-claim-export-dialog.png")
        with page.expect_download() as dl:
            dlg.get_by_role("link", name="نزّل ملف Word").click()
        d = dl.value
        assert d.suggested_filename.startswith("تقرير ادعاء - ") and d.suggested_filename.endswith(".docx"), d.suggested_filename
        import docx
        from docx.oxml.ns import qn

        doc = docx.Document(d.path())
        paras = [x for x in doc.paragraphs if x.text.strip()]
        assert any("مضلل" in x.text for x in paras) and all(x._p.pPr.find(qn("w:bidi")) is not None for x in paras)
        dlg.get_by_text("PDF", exact=True).click()
        with page.expect_popup() as pop:
            dlg.get_by_role("link", name="افتح للطباعة أو PDF").click()
        pv = pop.value
        pv.wait_for_load_state()
        expect(pv.get_by_role("heading", name="تقرير الشائعة")).to_be_visible()
        expect(pv.get_by_role("button", name="اطبع أو احفظ PDF")).to_be_visible()
        pv.screenshot(path=SHOTS / "32-claim-print.png", full_page=True)
        pv.close()
        dlg.get_by_role("button", name="إغلاق").last.click()
        expect(dlg).to_be_hidden()

        # تفاصيل لا وجود لها ومسار مجهول: صفحة تقول ذلك وطريق للعودة، دون أخطاء في الصفحة
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"{BASE}/claims/99999999")
        expect(page.get_by_role("heading", name="الشائعة غير موجودة")).to_be_visible()
        expect(page.get_by_role("link", name="إلى الشائعات")).to_have_attribute("href", "/rumors")
        page.goto(f"{BASE}/item/abc")
        expect(page.get_by_role("heading", name="الخبر غير موجود")).to_be_visible()
        page.goto(f"{BASE}/no-such-page")
        expect(page.locator("[data-notfound]").get_by_role("heading", name="الصفحة غير موجودة")).to_be_visible()
        expect(page).to_have_title("الصفحة غير موجودة · مرصد التحقق")  # العنوان والإعلان لا «الرئيسية»
        expect(page.locator("[data-notfound]").get_by_role("link", name="إلى الرئيسية")).to_have_attribute("href", "/")
        page.goto(f"{BASE}/learn")  # رابط قريب يتحول إلى مكانه
        expect(page).to_have_url(re.compile(r"/training"))
        expect(page.locator("[data-notfound]")).to_have_count(0)
        page.goto(f"{BASE}/media-lab/999999")  # ملف لا وجود له في المختبر: «غير موجود» لا صفحة رفع فارغة
        expect(page.get_by_role("heading", name="الملف غير موجود")).to_be_visible()
        expect(page).to_have_title("الصور والفيديو · مرصد التحقق")
        assert not errors, errors

        # «القائمة | البطاقة» على الشاشة العريضة: الشائعة تُفتح بجانب القائمة، و«إغلاق» يعيد القائمة وحدها
        page.set_viewport_size({"width": 1440, "height": 900})
        page.goto(f"{BASE}/rumors")
        page.locator(".row a").first.click()
        pane = page.get_by_role("region", name="بطاقة الشائعة")
        expect(pane).to_be_visible()
        expect(page.locator("[data-split=rumors] [role=separator]")).to_have_attribute("aria-valuemin", re.compile(r"^\d+$"))
        expect(pane.get_by_role("link", name="افتح في صفحة كاملة")).to_have_attribute("href", re.compile(r"^/claims/\d+$"))
        page.screenshot(path=SHOTS / "33-rumors-split.png", full_page=False)
        pane.get_by_role("button", name="إغلاق البطاقة").click()
        expect(pane).to_be_hidden()
        browser.close()
    print("E2E الادّعاء: كل الخطوات نجحت")
    return 0


if __name__ == "__main__":
    sys.exit(main())
