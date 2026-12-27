"""عمل الصحفي اليومي من الواجهة: دفتر المصادر (إضافة، سجل تواصل، ربط بادّعاء، استيراد)، طلبات المعلومات
(طلب متأخر، رد ومرفق)، قائمة «قبل النشر» قبل الاعتماد (إيقاف ثم تجاوز بسبب)، و«ترجم» في القارئ وفي الأدلة.
على 1440 و390."""

from __future__ import annotations

import os
import sys
import threading
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

AMMAN_TODAY = datetime.now(ZoneInfo("Asia/Amman")).date()
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"
SITE_HOST = os.environ.get("MARSAD_E2E_SITE_HOST", "127.0.0.1")
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}
REVIEWER = {"email": "reviewer-e2e@example.com", "password": "reviewer-password-1"}
TAG = uuid.uuid4().hex[:6]
EN = ("The water ministry said that 45 pumping stations stopped working on Monday because of a power cut. "
      "Officials in the capital denied that the outage would last for more than three days. ") * 3
TRANSLATION = "قالت وزارة المياه إن 45 محطة ضخ توقفت عن العمل يوم الاثنين بسبب انقطاع الكهرباء."


def site() -> str:
    pages: dict[str, tuple[str, str]] = {}

    class Hd(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            ctype, body = pages.get(self.path, ("text/html", ""))
            self.send_response(200 if self.path in pages else 404)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode())

    srv = ThreadingHTTPServer(("0.0.0.0", 0), Hd)
    u = f"http://{SITE_HOST}:{srv.server_address[1]}"
    pages["/robots.txt"] = ("text/plain", "User-agent: *\nAllow: /\n")
    title = f"Pumping stations stop in the capital {TAG}"
    pages["/rss"] = ("application/rss+xml", f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Foreign Wire</title>'
                                            f"<item><title>{title}</title><link>{u}/news/{TAG}-water</link></item></channel></rss>")
    pages[f"/news/{TAG}-water"] = ("text/html", f'<html lang="en"><body><article><h1>{title}</h1><p>{EN}</p><p>{EN}</p></article></body></html>')
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return u


def login(ctx):
    if ctx.request.get(f"{BASE}/api/setup").json()["needs_setup"]:
        assert ctx.request.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
    else:
        assert ctx.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok


def reviewer(browser, admin_ctx, **kw):
    r = browser.new_context(ignore_https_errors=INSECURE, **kw)
    if not r.request.post(f"{BASE}/api/auth/login", data=REVIEWER, headers=H).ok:
        inv = admin_ctx.request.post(f"{BASE}/api/admin/users", data={"email": REVIEWER["email"], "full_name": "المراجع",
                                                                     "roles": [{"key": "editor"}]}, headers=H).json()
        assert r.request.post(f"{BASE}/api/invite/accept", data={"token": inv["invite_token"], "password": REVIEWER["password"]}, headers=H).ok
    return r


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    url = site()
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, ignore_https_errors=INSECURE)
        login(ctx)
        req = ctx.request
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))

        # ---------- دفتر المصادر ----------
        name = f"سامر الخطيب {TAG}"
        cl_text = f"توقف 45 محطة ضخ مياه في العاصمة {TAG}"
        claim = req.post(f"{BASE}/api/claims", data={"text": cl_text}, headers=H).json()["id"]
        page.goto(f"{BASE}/contacts")
        expect(page.get_by_text("جهات اتصالك خاصة بك")).to_be_visible()
        page.get_by_role("button", name="مصدر جديد").click()
        page.get_by_label("الاسم", exact=True).fill(name)
        page.get_by_label("الصفة", exact=True).fill("مهندس في سلطة المياه")
        page.get_by_label("الجهة", exact=True).fill("سلطة المياه")
        page.get_by_label("المجال", exact=True).fill("مياه")
        page.get_by_label("الطريقة 1", exact=True).fill("0790000000")
        page.get_by_label("الموثوقية", exact=True).select_option("4")
        page.get_by_label("سبب التقدير").fill("صدقت معلوماته في ثلاث قصص")
        page.get_by_role("button", name="حفظ", exact=True).click()
        view = page.locator("[data-contact-view]")
        expect(view.get_by_role("heading", name=name)).to_be_visible()
        expect(view.get_by_role("link", name="0790000000")).to_have_attribute("href", "tel:0790000000")
        expect(page.locator("[data-contact]", has_text=name)).to_be_visible()
        view.get_by_label("ماذا قال أو ماذا طلبت").fill("أكد توقف المحطات وقال إن العدد 45")
        view.get_by_role("button", name="سجّل التواصل").click()
        expect(page.get_by_text("سُجّل التواصل.")).to_be_visible()
        expect(view.get_by_text("أكد توقف المحطات")).to_be_visible()
        view.get_by_role("combobox", name="اختر الشائعة").fill(TAG)
        page.get_by_role("option").filter(has_text=cl_text).first.click()
        view.get_by_role("button", name="اربط بالشائعة").click()
        expect(view.get_by_role("link", name=cl_text)).to_be_visible()
        page.screenshot(path=SHOTS / "140-contacts.png", full_page=True)
        # استيراد CSV بعناوين عربية: معاينة ثم إضافة
        page.get_by_role("button", name="استيراد").click()
        csv = f"الاسم,الجهة,الجوال\nهند علي {TAG},مستشفى البشير,0780000000\n".encode()
        page.locator(".desk-dialog input[type=file]").set_input_files({"name": "مصادر.csv", "mimeType": "text/csv", "buffer": csv})
        expect(page.get_by_text("سيُضاف")).to_be_visible()
        page.get_by_role("button", name="أضف مصدرًا واحدًا").click()
        expect(page.get_by_text("أُضيف مصدر واحد إلى جهات اتصالك.")).to_be_visible()
        expect(page.locator("[data-contact]", has_text=f"هند علي {TAG}")).to_be_visible()
        # البحث داخل الدفتر
        page.get_by_label("ابحث في جهات الاتصال").fill(f"البشير {TAG}")
        expect(page.locator("[data-contact]")).to_have_count(1)
        page.get_by_label("ابحث في جهات الاتصال").fill("")

        # ---------- طلبات المعلومات ----------
        page.goto(f"{BASE}/foi")
        page.get_by_role("button", name="طلب جديد").click()
        page.get_by_label("الجهة", exact=True).fill("أمانة عمّان")
        page.get_by_label("الموضوع", exact=True).fill(f"رخص الأبنية في 2025 {TAG}")
        page.get_by_label("تاريخ التقديم").fill((AMMAN_TODAY - timedelta(days=12)).isoformat())  # الأيام تُعدّ بتقويم عمّان
        page.get_by_label("المهلة القانونية (أيام)").fill("10")
        page.get_by_role("button", name="سجّل الطلب").click()
        row = page.locator("[data-foi]", has_text=TAG)
        expect(row.get_by_text("متأخر", exact=True)).to_be_visible()
        expect(row.get_by_text("متأخر يومان")).to_be_visible()
        fv = page.locator("[data-foi-view]")
        fv.get_by_label("الحالة", exact=True).select_option("partial")
        fv.get_by_label("نص الرد أو ملخصه").fill("أرسلت الأمانة جدولًا بالرخص دون أسماء المالكين")
        fv.get_by_role("button", name="حفظ الحالة").click()
        expect(fv.locator(".pill", has_text="رُدّ جزئيًا")).to_be_visible()
        fv.locator("input[type=file]").set_input_files({"name": "رد الأمانة.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4 e2e"})
        expect(fv.get_by_role("link", name="تنزيل")).to_be_visible()
        expect(fv.locator(".row", has_text="رد الأمانة.pdf").first).to_be_visible()
        expect(page.get_by_role("button", name="تصدير")).to_be_visible()
        page.screenshot(path=SHOTS / "141-foi.png", full_page=True)

        # ---------- قبل النشر: الاعتماد يمر بالقائمة ----------
        req.post(f"{BASE}/api/claims/{claim}/verdict", data={"label": "صحيح", "evidence_grade": "مؤشر قوي",
                                                             "explanation": "أكد مهندس في سلطة المياه التوقف."}, headers=H)
        rv = reviewer(browser, ctx, viewport={"width": 1440, "height": 900})
        rp = rv.new_page()
        rp.on("pageerror", lambda e: errors.append(str(e)))
        rp.goto(f"{BASE}/claims/{claim}")
        rp.get_by_role("button", name="افتح البنود").click()  # البنود مطوية تحت «راجعتُها كلها» في صندوق العمل
        panel = rp.locator("[data-prepublish=claim]")
        expect(panel.get_by_text("قائمة تذكير وليست رأيًا قانونيًا.")).to_be_visible()
        expect(panel.get_by_text("أرقام في النص لا نجدها في الأدلة: 45")).to_be_visible()
        expect(rp.locator("[data-consulted]")).to_be_visible()
        expect(rp.locator("[data-consulted]").get_by_text(name)).to_have_count(0)  # مصدر غيث خاص به
        rp.get_by_role("button", name="اعتماد", exact=True).click()
        expect(rp.get_by_text("قبل الاعتماد: راجع قائمة «قبل النشر»")).to_be_visible()
        panel.get_by_role("button", name="تجاوز مع سبب").click()
        panel.get_by_label("لماذا تتجاوز القائمة؟ (يُحفظ مع اسمك)").fill("الرقم مؤكد من مصدر بشري موثوق")
        panel.get_by_role("button", name="تجاوز", exact=True).click()
        expect(panel.get_by_text("تُجووزت بسبب")).to_be_visible()
        rp.get_by_role("button", name="اعتماد", exact=True).click()
        expect(rp.get_by_text("اعتُمد الحكم وسُجّل اسمك ووقته.")).to_be_visible()
        rp.screenshot(path=SHOTS / "142-prepublish.png", full_page=True)
        # غيث يرى مصدره المستشار في البطاقة
        page.goto(f"{BASE}/claims/{claim}")
        expect(page.locator("[data-consulted]").get_by_role("link", name=name)).to_be_visible()

        # ---------- الترجمة ----------
        settings = req.get(f"{BASE}/api/engines", headers=H).json()["settings"]
        eng = req.post(f"{BASE}/api/engines", headers=H, data={"name": f"مترجم تجريبي {TAG}", "provider": "fake", "model": "fake-model",
                                                               "options": {"fake_output": {"translation": TRANSLATION, "source_lang": "en"}}}).json()["id"]
        try:
            assert req.put(f"{BASE}/api/engines/settings/current", headers=H,
                           data={"mode": "single", "default_engine_id": eng, "task_engines": {**settings.get("task_engines", {}), "translate": eng},
                                 "enabled": True}).ok
            # دليل بالإنجليزية في بطاقة الادّعاء
            req.post(f"{BASE}/api/claims/{claim}/evidence", headers=H, data={"kind": "note", "title": "Ministry statement", "note": EN[:200]})
            page.goto(f"{BASE}/claims/{claim}")
            page.get_by_role("button", name="ترجم (من الإنجليزية)").first.click()
            box = page.locator("[data-translation=evidence]")
            expect(box.get_by_text(TRANSLATION)).to_be_visible(timeout=20000)
            expect(box.get_by_text("الأصل (الإنجليزية)")).to_be_visible()
            # خبر أجنبي في القارئ
            assert req.post(f"{BASE}/api/sources", headers=H, data={"url": f"{url}/rss", "kind": "rss", "outlet_name": f"Foreign Wire {TAG}"}).ok
            iid = None
            for _ in range(20):
                found = req.get(f"{BASE}/api/items", params={"q": TAG}, headers=H).json()
                rows = found.get("items", found) if isinstance(found, dict) else found
                if rows:
                    iid = rows[0]["id"]
                    break
                page.wait_for_timeout(1500)
            assert iid, "لم يُرصد الخبر الأجنبي"
            page.goto(f"{BASE}/live?item={iid}")
            reader = page.get_by_role("complementary", name="قارئ الخبر")
            reader.get_by_role("button", name="ترجم (من الإنجليزية)").click()
            tr = reader.locator("[data-translation=item]")
            expect(tr.get_by_text(TRANSLATION)).to_be_visible(timeout=20000)
            expect(tr.get_by_text("الأصل (الإنجليزية)")).to_be_visible()
            page.screenshot(path=SHOTS / "143-translate.png", full_page=True)
            page.reload()  # الترجمة محفوظة مع الخبر
            expect(page.get_by_role("complementary", name="قارئ الخبر").locator("[data-translation=item]").get_by_text(TRANSLATION)).to_be_visible()
            # المساعد متوقف: رسالة واضحة
            req.put(f"{BASE}/api/engines/settings/current", headers=H, data={"enabled": False})
            page.goto(f"{BASE}/claims/{claim}")
            ev2 = req.post(f"{BASE}/api/claims/{claim}/evidence", headers=H, data={"kind": "note", "title": "Second statement",
                                                                                 "note": "The minister said nothing more."})
            assert ev2.ok
            page.reload()
            page.locator("[data-evidence]", has_text="Second statement").get_by_role("button", name="ترجم (من الإنجليزية)").click()
            expect(page.get_by_text("المساعد الذكي متوقف الآن، فلا ترجمة.")).to_be_visible()
        finally:
            req.put(f"{BASE}/api/engines/settings/current", headers=H, data=settings)
            req.delete(f"{BASE}/api/engines/{eng}", headers=H)

        # ---------- الهاتف (390) ----------
        phone = browser.new_context(viewport={"width": 390, "height": 844}, ignore_https_errors=INSECURE, is_mobile=True, has_touch=True)
        login(phone)
        mp = phone.new_page()
        mp.on("pageerror", lambda e: errors.append(str(e)))
        mp.goto(f"{BASE}/contacts")
        mp.locator("[data-contact]", has_text=name).click()
        expect(mp.locator("[data-contact-view]").get_by_role("heading", name=name)).to_be_visible()
        expect(mp.get_by_role("button", name="→ إلى القائمة")).to_be_visible()
        assert mp.evaluate("() => document.documentElement.scrollWidth <= innerWidth + 1"), "عرض أكبر من الشاشة في دفتر المصادر"
        mp.screenshot(path=SHOTS / "144-contacts-phone.png", full_page=True)
        mp.goto(f"{BASE}/foi")
        mp.locator("[data-foi]", has_text=TAG).click()
        expect(mp.locator("[data-foi-view]")).to_be_visible()
        assert mp.evaluate("() => document.documentElement.scrollWidth <= innerWidth + 1"), "عرض أكبر من الشاشة في طلبات المعلومات"
        mp.screenshot(path=SHOTS / "145-foi-phone.png", full_page=True)
        mp.goto(f"{BASE}/claims/{claim}")
        expect(mp.locator("[data-translation=evidence]").or_(mp.get_by_role("button", name="اعرض الترجمة")).first).to_be_visible()
        assert mp.evaluate("() => document.documentElement.scrollWidth <= innerWidth + 1"), "عرض أكبر من الشاشة في بطاقة الادّعاء"
        mp.screenshot(path=SHOTS / "146-claim-phone.png", full_page=True)
        assert not errors, errors
        browser.close()
    print("E2E عمل الصحفي اليومي: كل الخطوات نجحت")
    return 0


if __name__ == "__main__":
    sys.exit(main())
