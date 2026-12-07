"""فحص المتصفح لبطاقة الادّعاء: تسجيل ← دليل قاطع ← اقتراح حكم ← اعتماد ← ClaimReview."""

from __future__ import annotations

import os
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


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, ignore_https_errors=INSECURE)
        page = ctx.new_page()
        if ctx.request.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert ctx.request.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert ctx.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        page.goto(f"{BASE}/rumors")
        page.get_by_label("نص الادّعاء").fill("صورة تُظهر طوابير طويلة أمام محطات الوقود صباح اليوم")
        page.get_by_role("button", name="تسجيل وفتح البطاقة").click()
        expect(page.get_by_text("«صورة تُظهر طوابير طويلة أمام محطات الوقود صباح اليوم»")).to_be_visible()
        page.get_by_label("عنوان الدليل").fill("البصمة البصرية تطابق صورة منشورة في مارس 2024")
        page.get_by_label("نوع الدليل").select_option("check")
        page.get_by_label("درجة الدليل", exact=True).select_option("قاطع")
        page.get_by_role("checkbox", name="دليل قاطع (نتيجة فحص)").check()
        page.get_by_role("button", name="إضافة دليل").click()
        expect(page.get_by_text("أُضيف الدليل.")).to_be_visible()
        field(page, "الحكم").locator("select").select_option("مضلل")
        field(page, "درجة الدليل").locator("select").select_option("قاطع")
        field(page, "الشرح").locator("textarea").fill("الصورة من مارس 2024، وأُعيد نشرها على أنها من اليوم.")
        page.get_by_role("button", name="اقتراح الحكم").click()
        expect(page.get_by_text("بانتظار الاعتماد")).to_be_visible()
        page.get_by_role("button", name="اعتماد", exact=True).click()
        expect(page.get_by_text("حكم معتمد")).to_be_visible()
        expect(page.locator("summary", has_text="ClaimReview")).to_be_visible()
        page.screenshot(path=SHOTS / "30-claim-card.png", full_page=True)
        # بطاقة النتيجة بلون الحكم: «مضلل» أحمر لا أخضر
        canvas = page.get_by_role("img", name="بطاقة: مضلل")
        expect(canvas).to_be_visible()
        page.wait_for_timeout(500)
        r, g, b = page.evaluate("""() => { const c = document.querySelector('canvas[aria-label="بطاقة: مضلل"]');
            return Array.from(c.getContext('2d').getImageData(540, 6, 1, 1).data).slice(0, 3); }""")
        assert r > 150 and g < 120 and b < 80, (r, g, b)
        ctx.grant_permissions(["clipboard-read", "clipboard-write"])
        page.get_by_role("button", name="انسخ النص للمشاركة").click()
        expect(page.get_by_text("نُسخ النص.", exact=False).or_(page.get_by_label("نص المشاركة"))).to_be_visible()
        # تقرير الادّعاء: Word ثم صفحة الطباعة
        page.get_by_role("button", name="تقرير الادّعاء").click()
        dlg = page.get_by_role("dialog", name="تصدير: تقرير الادّعاء")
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
        expect(pv.get_by_role("heading", name="تقرير الادّعاء")).to_be_visible()
        expect(pv.get_by_role("button", name="اطبع أو احفظ PDF")).to_be_visible()
        pv.screenshot(path=SHOTS / "32-claim-print.png", full_page=True)
        pv.close()
        dlg.get_by_role("button", name="إغلاق").last.click()
        expect(dlg).to_be_hidden()
        browser.close()
    print("E2E الادّعاء: كل الخطوات نجحت")
    return 0


if __name__ == "__main__":
    sys.exit(main())
