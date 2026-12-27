"""فحص المتصفح للحملات المنسّقة و«أرسل إلى المرصد»:
ثلاثة مواقع محلية تنشر النص نفسه تقريبًا ← «افحص الحملات الآن» ← المجموعة بنصها وحساباتها وتوقيتها ← «افتح ادّعاءً منها»؛
«عودة إشاعة» في الإدخال الذكي (إن أُعطي ملف القاعدة MARSAD_E2E_DB لتقديم تاريخ حكم قديم)؛
رمز شخصي من «تفضيلاتي» يظهر مرة واحدة ← إرسال كما تفعل الإضافة (أصل chrome-extension) ← ادّعاء جديد ← إلغاء الرمز؛
التطبيق على الهاتف: ملف التطبيق وعامل الخدمة و«مشاركة» تفتح الإدخال الذكي جاهزًا؛ رابط تنزيل الإضافة في الدليل؛ 1440 و390.
لا اتصال بالإنترنت. يحتاج الخادم على MARSAD_E2E_URL."""

from __future__ import annotations

import os
import re
import sqlite3
import sys
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
CHROME = os.environ.get("MARSAD_E2E_CHROME")
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"
# ثلاثة عناوين مختلفة (المصدر الواحد يُعرف بعنوانه دون المنفذ)
SITE_HOSTS = os.environ.get("MARSAD_E2E_SITE_HOSTS", "127.0.0.1,127.0.0.2,127.0.0.3").split(",")
DB = os.environ.get("MARSAD_E2E_DB", "")  # ملف SQLite للخادم (اختياري): لتقديم تاريخ حكم في خطوة «عودة إشاعة»
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}
SHARED = ("عاجل: الحكومة تقرر قطع المياه عن كل أحياء العاصمة لمدة أسبوع كامل ابتداءً من صباح الغد بسبب عطل كبير في "
          "خط الناقل الرئيسي، انشروا الخبر قبل حذفه")
EXT_ORIGIN = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"


def site(name: str, extra: str, host: str) -> str:
    pages: dict[str, tuple[str, str]] = {}

    class Hd(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            ctype, body = pages.get(self.path, ("text/html", ""))
            b = body.encode()
            self.send_response(200 if self.path in pages else 404)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.end_headers()
            self.wfile.write(b)

    srv = ThreadingHTTPServer(("0.0.0.0", 0), Hd)
    u = f"http://{host}:{srv.server_address[1]}"
    pages["/robots.txt"] = ("text/plain", "User-agent: *\nAllow: /\n")
    pages["/"] = ("text/html", f'<html><head><meta property="og:site_name" content="{name}"><link rel="alternate" '
                               'type="application/rss+xml" href="/rss"></head><body>الرئيسية</body></html>')
    title = SHARED[:70] + extra
    pages["/rss"] = ("application/rss+xml", f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>{name}</title>'
                                            f"<item><title>{title}</title><link>{u}/news/2026/100-water</link></item></channel></rss>")
    pages["/news/2026/100-water"] = ("text/html", f"<html><body><article><h1>{title}</h1><p>{SHARED}{extra}</p></article></body></html>")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return u


def no_overflow(page) -> None:
    w = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    assert w <= 2, f"تمرير أفقي بعرض {w}px"


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    sites = [site(n, x, h) for (n, x), h in zip((("صفحة الخبر الأول", ""), ("شبكة الأخبار الثانية", "!"), ("موقع ثالث للأخبار", " .")), SITE_HOSTS)]
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, ignore_https_errors=INSECURE)
        page = ctx.new_page()
        req = ctx.request
        if req.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert req.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert req.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok

        # المواقع الثلاثة مصادر، واحدًا بعد واحد: ننتظر خبر كل موقع قبل إضافة التالي
        for u in sites:
            r = req.post(f"{BASE}/api/sources", data={"url": u}, headers=H)
            assert r.ok, r.text()
            sid = r.json()["source"]["id"]
            for k in range(40):
                page.wait_for_timeout(1000)
                outs = req.get(f"{BASE}/api/outlets").json()
                outs = outs.get("outlets", outs) if isinstance(outs, dict) else outs
                src = next((s for o in outs for s in o["sources"] if s["id"] == sid), None)
                if src and src["last_item_at"]:
                    break
                if k in (12, 25) and src and not src["checking"]:  # الفحص الأول لم يحفظ شيئًا: فحص ثانٍ
                    req.post(f"{BASE}/api/sources/{sid}/check?wait=true", headers=H, timeout=120_000)
            else:
                raise AssertionError(f"لم يُقرأ خبر من {u}")

        # 1) الحملات المنسّقة: فحص الآن ← المجموعة ← التفاصيل ← ادّعاء
        page.goto(f"{BASE}/campaigns")
        expect(page.get_by_role("heading", name="الحملات المنسّقة المحتملة")).to_be_visible()
        expect(page.get_by_text("مؤشر على نشر منسّق محتمل، لا حكم").first).to_be_visible()
        expect(page.get_by_role("link", name="الحملات المنسّقة").first).to_be_visible()
        for _ in range(15):
            page.get_by_role("button", name="افحص الحملات الآن").click()
            expect(page.get_by_role("button", name="افحص الحملات الآن")).to_be_enabled()
            if page.get_by_role("list", name="المجموعات").get_by_role("listitem").count():
                break
            page.wait_for_timeout(1500)
        groups = page.get_by_role("list", name="المجموعات").get_by_role("listitem")
        expect(groups).to_have_count(1)
        expect(groups.first.get_by_text(re.compile("3 حسابات"))).to_be_visible()
        groups.first.get_by_role("button").click()
        expect(page).to_have_url(re.compile(r"/campaigns/\d+$"))
        detail = page.locator("[data-campaign]")
        expect(detail.get_by_role("heading", name="النص المشترك")).to_be_visible()
        expect(detail.get_by_text("قطع المياه").first).to_be_visible()
        expect(detail.get_by_role("heading", name="أول من نشر")).to_be_visible()
        expect(detail.get_by_role("img", name=re.compile("منحنى الانتشار"))).to_be_visible()
        expect(detail.get_by_text("صفحة الخبر الأول").first).to_be_visible()
        page.screenshot(path=SHOTS / "G2-01-campaigns.png", full_page=True)
        detail.get_by_label("ملاحظة (اختيارية)").fill("ثلاثة مواقع نشرت النص نفسه خلال دقائق")
        detail.get_by_role("button", name="افتح شائعة منها").click()
        expect(page).to_have_url(re.compile(r"/claims/\d+$"))
        expect(page.get_by_text("قطع المياه").first).to_be_visible()
        page.go_back()
        expect(page.locator("[data-campaign]").get_by_role("link", name="افتح بطاقة الشائعة")).to_be_visible()
        expect(page.get_by_role("list", name="المجموعات").get_by_text("فُحصت")).to_be_visible()

        # 2) «عودة إشاعة»: ادّعاء حُكم عليه قبل 40 يومًا، ونص يشبهه في الإدخال الذكي
        old_text = "وزارة التربية تقرر تعطيل المدارس الحكومية أسبوعين بسبب انتشار الإنفلونزا في المحافظات"
        cid = req.post(f"{BASE}/api/claims", data={"text": old_text}, headers=H).json()["id"]
        assert req.post(f"{BASE}/api/claims/{cid}/verdict", data={"label": "مفبرك", "evidence_grade": "مؤشر قوي",
                                                                  "explanation": "الوزارة نفت ولا قرار منشورًا بذلك."}, headers=H).ok
        req.post(f"{BASE}/api/prepublish/claim/{cid}/override", data={"reason": "تهيئة الفحص الآلي"}, headers=H)  # «قبل النشر» يفرضها الخادم
        # فحوص سابقة أضافت محرّرًا ثانيًا: «المراجعة الثنائية» تمنع اعتماد غيث حكمه، فتُوقف لهذه الخطوة ثم تُعاد
        req.put(f"{BASE}/api/admin/settings/four-eyes", data={"enabled": False}, headers=H)
        ok = req.post(f"{BASE}/api/claims/{cid}/approve", data={}, headers=H).ok
        req.put(f"{BASE}/api/admin/settings/four-eyes", data={"enabled": True}, headers=H)
        assert ok
        if DB:
            old = (datetime.now(timezone.utc) - timedelta(days=40)).strftime("%Y-%m-%d %H:%M:%S.%f")
            with sqlite3.connect(DB) as con:
                con.execute("UPDATE verdicts SET approved_at = ? WHERE claim_id = ?", (old, cid))
            page.goto(BASE)
            box = page.get_by_role("region", name="الإدخال الذكي")
            box.get_by_label("الإدخال الذكي").fill("عاجل: التربية تقرر تعطيل المدارس الحكومية لمدة أسبوعين بسبب انتشار الانفلونزا")
            banner = box.locator("[data-rumor-return]")
            expect(banner).to_be_visible(timeout=15000)
            expect(banner.get_by_text(re.compile("حُكم عليها قبل 40 يومًا"))).to_be_visible()
            expect(banner.get_by_role("link", name="افتح التحقق السابق")).to_have_attribute("href", f"/claims/{cid}")
            page.screenshot(path=SHOTS / "G2-02-rumor-return.png", full_page=True)
        else:
            print("تخطّي شريط «عودة إشاعة» في الواجهة: MARSAD_E2E_DB غير محدد")

        # 3) رمز شخصي من «تفضيلاتي» ← إرسال كما تفعل الإضافة ← إلغاء
        page.goto(f"{BASE}/me")
        page.locator("details.pref-fold").first.wait_for(timeout=30000)
        page.evaluate("() => document.querySelectorAll('details.pref-fold').forEach((d) => { d.open = true; })")  # «تفضيلاتي» مطوية (r2 P3-7)
        sec = page.get_by_role("region", name="أرسل إلى المرصد")
        sec.get_by_label("اسم يذكّرك بمكانه").fill("متصفح المكتب")
        sec.get_by_role("button", name="أنشئ رمزًا").click()
        token = sec.locator("[data-token]").inner_text().strip()
        assert token.startswith("mrs_"), token
        expect(sec.get_by_text("لن يظهر مرة أخرى").first).to_be_visible()
        page.screenshot(path=SHOTS / "G2-03-share-token.png", full_page=True)
        sec.get_by_role("button", name="تم").click()
        expect(sec.locator("[data-token]")).to_have_count(0)
        expect(sec.get_by_text("فعّال")).to_be_visible()
        ext = p.request.new_context()
        auth = {"Authorization": f"Bearer {token}", "Origin": EXT_ORIGIN}
        pre = ext.fetch(f"{BASE}/api/share/receive", method="OPTIONS", headers={"Origin": EXT_ORIGIN, "Access-Control-Request-Method": "POST",
                                                                             "Access-Control-Request-Headers": "authorization,content-type"})
        assert pre.status == 204 and pre.headers["access-control-allow-origin"] == EXT_ORIGIN
        assert ext.get(f"{BASE}/api/share/ping", headers=auth).json()["user"] == "غيث"
        r = ext.post(f"{BASE}/api/share/receive", headers=auth, data={"kind": "selection", "url": "https://news.example/bread",
                                                                     "title": "خبر عن الخبز", "text": "الحكومة ترفع سعر ربطة الخبز إلى دينارين ابتداءً من الأسبوع المقبل"})
        assert r.status == 201, r.text()
        assert r.headers["access-control-allow-origin"] == EXT_ORIGIN
        sent = r.json()
        page.goto(f"{BASE}{sent['link']}")
        expect(page.get_by_text("ربطة الخبز").first).to_be_visible()
        expect(page.get_by_text("الصفحة التي أُرسل منها").first).to_be_visible()
        # النص نفسه مرة ثانية: يصل، ويُقال إن ادّعاءً مشابهًا موجود
        for _ in range(4):  # 503 «البرنامج مشغول» مع Retry-After: القاعدة محجوزة لحظة بكتابة أخرى، فيُعاد الطلب
            ra = ext.post(f"{BASE}/api/share/receive", headers=auth, data={"kind": "selection", "text": "الحكومة ترفع سعر ربطة الخبز إلى دينارين ابتداءً من الأسبوع المقبل"})
            if ra.status != 503:
                break
            page.wait_for_timeout(3000)
        again = ra.json()
        assert again["similar"] and again["similar"][0]["id"] == sent["id"] and "شائعة مشابهة موجودة" in again["message"]
        # صورة وملف PDF من صفحة مقال: الصورة تظهر مصغّرة في البطاقة، ورابط المقال لا يُرسل إلى البحث العكسي، والملف يُنزَّل
        import io as _io

        from PIL import Image as _Image

        buf = _io.BytesIO()
        _Image.new("RGB", (60, 40), (200, 30, 30)).save(buf, "PNG")
        r2 = ext.post(f"{BASE}/api/share/receive", headers=auth, multipart={
            "kind": "image", "title": "صورة متداولة لحريق في سوق الخضار", "url": "https://news.example/article/77",
            "files": {"name": "fire.png", "mimeType": "image/png", "buffer": buf.getvalue()}})
        assert r2.status == 201, r2.text()
        r3 = ext.post(f"{BASE}/api/share/receive", headers=auth, multipart={
            "kind": "file", "title": "تقرير منسوب إلى وزارة الصحة عن الحريق", "url": "https://news.example/article/77",
            "files": {"name": "تقرير.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4 test"}})
        assert r3.status == 201, r3.text()
        page.goto(f"{BASE}{r2.json()['link']}")
        ev = page.locator("[data-evidence]").filter(has_text="fire.png")
        expect(ev.locator("img.ev-thumb")).to_be_visible()
        assert "article/77" not in (ev.inner_html())  # لا رابط المقال في روابط البحث العكسي
        page.screenshot(path=SHOTS / "G2-03b-share-evidence.png", full_page=True)
        page.goto(f"{BASE}{r3.json()['link']}")
        dl = page.get_by_role("link", name="نزّل الملف")
        expect(dl).to_be_visible()
        got = req.get(BASE + dl.get_attribute("href"))
        assert got.ok and got.body().startswith(b"%PDF") and "attachment" in got.headers["content-disposition"]
        page.goto(f"{BASE}/me")
        page.locator("details.pref-fold").first.wait_for(timeout=30000)
        page.evaluate("() => document.querySelectorAll('details.pref-fold').forEach((d) => { d.open = true; })")  # «تفضيلاتي» مطوية (r2 P3-7)
        sec = page.get_by_role("region", name="أرسل إلى المرصد")
        expect(sec.get_by_text("آخر استعمال")).to_be_visible()
        sec.get_by_role("button", name="ألغِه").click()
        page.get_by_role("alertdialog", name="إلغاء الرمز").get_by_role("button", name="ألغِ الرمز").click()
        expect(sec.get_by_text("ملغى")).to_be_visible()
        bad = ext.get(f"{BASE}/api/share/ping", headers=auth)
        assert bad.status == 401 and "ملغى" in bad.json()["detail"]
        # رمز جديد يُلغى فورًا: صندوق «انسخه الآن» يختفي
        sec.get_by_label("اسم يذكّرك بمكانه").fill("هاتف مؤقت")
        sec.get_by_role("button", name="أنشئ رمزًا").click()
        expect(sec.locator("[data-token]")).to_be_visible()
        sec.get_by_role("listitem").filter(has_text="هاتف مؤقت").get_by_role("button", name="ألغِه").click()
        page.get_by_role("alertdialog", name="إلغاء الرمز").get_by_role("button", name="ألغِ الرمز").click()
        expect(sec.locator("[data-token]")).to_have_count(0)

        # 4) الدليل: تنزيل الإضافة وخطوات التثبيت
        page.goto(f"{BASE}/help?topic=send-to-marsad")
        link = page.get_by_role("link", name="نزّل الإضافة")
        expect(link).to_be_visible()
        z = req.get(BASE + link.get_attribute("href"))
        assert z.ok and z.body()[:2] == b"PK"
        expect(page.get_by_text("تحميل إضافة غير مضغوطة")).to_be_visible()
        page.screenshot(path=SHOTS / "G2-04-help.png", full_page=True)

        # 5) التطبيق على الهاتف: ملف التطبيق، عامل الخدمة، و«مشاركة» تفتح الإدخال الذكي جاهزًا
        m = req.get(f"{BASE}/manifest.webmanifest")
        assert m.ok and "manifest+json" in m.headers["content-type"] and m.json()["share_target"]["action"] == "/share-target"
        page.goto(BASE)
        assert page.evaluate("() => navigator.serviceWorker.ready.then(r => !!r.active)")
        page.reload()
        page.wait_for_function("() => !!navigator.serviceWorker.controller")
        status = page.evaluate("""async () => {
            const f = new FormData();
            f.append('title', 'رسالة من واتساب');
            f.append('text', 'يتداول الناس أن الامتحانات أُجّلت شهرًا كاملًا بقرار من الوزارة');
            f.append('url', 'https://news.example/exams');
            const r = await fetch('/share-target', { method: 'POST', body: f });
            return r.url;
        }""")
        assert status.endswith("/share"), status
        page.goto(f"{BASE}/share")
        box = page.get_by_role("region", name="الإدخال الذكي")
        expect(box.get_by_label("الإدخال الذكي")).to_have_value(re.compile("الامتحانات أُجّلت"))
        expect(box.get_by_text("تعرّفنا عليه")).to_be_visible()
        page.screenshot(path=SHOTS / "G2-05-share-target.png", full_page=True)
        page.goto(f"{BASE}/share")  # يُقرأ مرة واحدة
        expect(page.get_by_text("لا شيء وصل من المشاركة")).to_be_visible()
        # ملفان من الهاتف: كلاهما يبقى في الصفحة ويُعالج واحدًا بعد الآخر
        page.evaluate("""async () => {
            const f = new FormData();
            f.append('title', 'صور من واتساب');
            f.append('files', new File([new Uint8Array([137,80,78,71])], 'a.png', { type: 'image/png' }));
            f.append('files', new File([new Uint8Array([137,80,78,71])], 'b.png', { type: 'image/png' }));
            await fetch('/share-target', { method: 'POST', body: f });
        }""")
        page.goto(f"{BASE}/share")
        expect(page.get_by_text("وصل ملفان")).to_be_visible()
        expect(page.get_by_role("button", name="b.png")).to_be_visible()
        page.get_by_role("button", name="الملف التالي ←").click()
        expect(page.get_by_role("button", name="b.png")).to_have_attribute("aria-current", "true")

        # 6) الهاتف 390
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(f"{BASE}/campaigns")
        expect(page.get_by_role("heading", name="الحملات المنسّقة المحتملة")).to_be_visible()
        no_overflow(page)
        page.screenshot(path=SHOTS / "G2-06-campaigns-390.png", full_page=True)
        page.get_by_role("list", name="المجموعات").get_by_role("listitem").first.get_by_role("button").click()
        expect(page.locator("[data-campaign]").get_by_role("heading", name="النص المشترك")).to_be_visible()
        no_overflow(page)
        page.goto(f"{BASE}/me")
        page.locator("details.pref-fold").first.wait_for(timeout=30000)
        page.evaluate("() => document.querySelectorAll('details.pref-fold').forEach((d) => { d.open = true; })")  # «تفضيلاتي» مطوية (r2 P3-7)
        expect(page.get_by_role("region", name="أرسل إلى المرصد")).to_be_visible()
        no_overflow(page)
        page.screenshot(path=SHOTS / "G2-07-me-390.png", full_page=True)
        page.goto(f"{BASE}/help?topic=send-to-marsad")
        no_overflow(page)
        browser.close()
    print("E2E الحملات و«أرسل إلى المرصد»: كل الخطوات نجحت")
    return 0


if __name__ == "__main__":
    sys.exit(main())
