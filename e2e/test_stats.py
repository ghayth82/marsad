"""الحالات 49–52 من الواجهة: صفحة «الإحصاءات» بلوحاتها الخمس، والنقر على رقم يفتح ما حُسب منه، وتقرير الأثر."""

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


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(ignore_https_errors=INSECURE, viewport={"width": 1440, "height": 900})
        if ctx.request.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert ctx.request.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert ctx.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        text = "ادّعاء لفحص الإحصاءات: ارتفاع البطالة إلى ثلاثين بالمئة"
        cid = ctx.request.post(f"{BASE}/api/claims", data={"text": text}, headers=H).json()["id"]
        api = ctx.request.get(f"{BASE}/api/stats?days=7").json()
        assert cid in api["verification"]["claims"]["drill"]["ids"]
        # كل تبويب يطلب لوحته وحدها، والثانية من الذاكرة ما لم تتغير البيانات
        pj = ctx.request.get(f"{BASE}/api/stats/panel/verification?days=7").json()
        assert pj["verification"]["claims"]["n"] == api["verification"]["claims"]["n"] and pj["computed_at"]
        assert ctx.request.get(f"{BASE}/api/stats/panel/verification?days=7").json()["cached"] is True
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"{BASE}/stats?days=7")
        expect(page.get_by_role("heading", name="توزيع الأحكام")).to_be_visible()
        page.get_by_role("button", name="ادّعاءات ظهرت في الفترة").click()
        dialog = page.get_by_role("dialog")
        expect(dialog.get_by_role("link", name=text)).to_be_visible()
        page.screenshot(path=SHOTS / "100-stats-drill.png", full_page=True)
        dialog.get_by_role("button", name="إغلاق").click()
        expect(page.get_by_text("حُسبت الساعة")).to_be_visible()
        page.get_by_role("button", name="أعد الحساب الآن").click()
        expect(page.get_by_role("heading", name="توزيع الأحكام")).to_be_visible()
        page.set_viewport_size({"width": 390, "height": 844})
        page.screenshot(path=SHOTS / "100-stats-mobile.png", full_page=True)
        page.set_viewport_size({"width": 1440, "height": 900})
        # الموضوع: «اقتصاد» يُبقي الادّعاء، و«صحة» يخفيه
        page.get_by_label("الموضوع").select_option("اقتصاد")
        expect(page.get_by_role("button", name="ادّعاءات ظهرت في الفترة")).to_contain_text(str(
            ctx.request.get(f"{BASE}/api/stats?days=7&topic=اقتصاد").json()["verification"]["claims"]["n"]))
        page.get_by_label("الموضوع").select_option("")
        for tab, heading in (("الانتشار", "ساعات الذروة في النشر"), ("المصادر", "المصادر"), ("الفريق", "حجم العمل"), ("الأثر", "الطريقة")):
            page.get_by_role("navigation", name="اللوحات").get_by_role("link", name=tab).click()
            expect(page.get_by_role("heading", name=heading, exact=True)).to_be_visible()
        page.screenshot(path=SHOTS / "101-stats-impact.png", full_page=True)
        r = ctx.request.get(f"{BASE}/api/stats/impact/print?days=7")
        assert r.ok and "تقرير الأثر" in r.text()
        # قائمة التصدير: تقرير الأثر CSV، وجدول الادّعاءات Excel من اليمين بعناوين عربية
        page.get_by_role("button", name="تصدير").last.click()
        dlg = page.get_by_role("dialog", name="تصدير: تقرير الأثر")
        dlg.get_by_text("CSV", exact=True).click()
        with page.expect_download() as dl:
            dlg.get_by_role("link", name="نزّل ملف CSV").click()
        body = Path(dl.value.path()).read_text(encoding="utf-8")
        assert body.startswith("\ufeffالمؤشر,القيمة") and dl.value.suggested_filename.endswith(".csv")
        page.keyboard.press("Escape")
        # «تصدير» في رأس الصفحة يصدّر الإحصاءات نفسها (ورقة لكل لوحة)، لا قائمة الادّعاءات
        page.get_by_role("button", name="تصدير").first.click()
        dlg = page.get_by_role("dialog", name="تصدير: الإحصاءات")
        page.screenshot(path=SHOTS / "102-stats-export.png")
        with page.expect_download() as dl:
            dlg.get_by_role("link", name="نزّل ملف Excel").click()
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(Path(dl.value.path()).read_bytes()))
        assert wb.sheetnames[0] == "ملخص" and "توزيع الأحكام" in wb.sheetnames and "المصادر" in wb.sheetnames, wb.sheetnames
        assert all(w.sheet_view.rightToLeft for w in wb.worksheets)
        summary = " ".join(str(c.value) for row in wb["ملخص"].iter_rows() for c in row if c.value)
        assert "ادّعاءات ظهرت في الفترة" in summary and "وسيط زمن التحقق" in summary
        page.keyboard.press("Escape")
        assert not errors, errors
        browser.close()
    print("E2E الإحصاءات: كل الخطوات نجحت")
    return 0


if __name__ == "__main__":
    sys.exit(main())
