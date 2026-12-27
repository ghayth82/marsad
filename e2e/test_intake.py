"""فحص المتصفح للإدخال الذكي: لصق قائمة روابط في الرئيسية، استيراد جدول بعناوين عربية مع المعاينة،
رسالة واتساب تُنظَّف وتحذير الادّعاء المشابه، صورة تُسحب إلى الخانة فتُفتح في المختبر، رابط لا يُوصل إليه برسالة مفهومة،
ورسالة من لا يملك إضافة المصادر. لا اتصال بالإنترنت. يحتاج الخادم على MARSAD_E2E_URL."""

from __future__ import annotations

import io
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
WA = """[12/11/2026, 9:41:05 PM] أبو أحمد: *تمت إعادة التوجيه عدة مرات*
🚨🚨 عاجل!!!! وزارة التربية تعلن تعطيل المدارس في كل المحافظات يوم ١٥/١١/٢٠٢٦ بسبب المنخفض 😱😱
للاستفسار ٠٧٩٥١٢٣٤٥٦
<الصورة مستبعدة>"""


def jpeg() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (320, 200), (40, 120, 200)).save(buf, "JPEG", quality=85)
    return buf.getvalue()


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

        # 1) قائمة روابط تُلصق في الرئيسية ← «أضفها كلها مصادر» ← نتيجة لكل رابط
        page.goto(BASE)
        box = page.get_by_role("region", name="الإدخال الذكي")
        expect(box.get_by_label("الإدخال الذكي")).to_have_attribute("placeholder", "الصق رابطًا أو نصًا، أو اسحب ملفًا هنا")
        box.get_by_label("الإدخال الذكي").fill("alghad-e2e.com\nhttps://www.royanews-e2e.tv/\nalghad-e2e.com/")
        expect(box.get_by_text("قائمة روابط (2)")).to_be_visible()
        expect(box.get_by_text("مكرر في القائمة: 1")).to_be_visible()
        page.screenshot(path=SHOTS / "B1-01-home-links.png", full_page=True)
        box.get_by_role("button", name=re.compile("أضفها كلها مصادر")).click()
        expect(box.get_by_text("أُضيف مصدران")).to_be_visible()

        # 2) جدول بعناوين عربية وفاصلة منقوطة وترميز ويندوز العربي ← معاينة ← إضافة الجديد فقط
        page.goto(f"{BASE}/sources")
        csv = "الاسم;الرابط;الوسوم\nالغد;https://alghad-e2e.com;محلي\nصحيفة جديدة;jadeed-e2e.net;محلي|يومي\nخطأ;ليس رابطًا;\n"
        page.get_by_label("ملف قائمة المصادر").set_input_files(files=[{"name": "مصادر.csv", "mimeType": "text/csv", "buffer": csv.encode("cp1256")}])
        prev = page.get_by_label("معاينة الاستيراد")
        expect(prev.get_by_text("فاصلة منقوطة")).to_be_visible()
        expect(prev.get_by_role("cell", name="مضاف مسبقًا")).to_be_visible()
        expect(prev.get_by_role("cell", name=re.compile("الرابط غير صحيح"))).to_be_visible()
        expect(prev.get_by_role("cell", name="صحيفة جديدة")).to_be_visible()
        page.screenshot(path=SHOTS / "B1-02-import-preview.png", full_page=True)
        prev.get_by_role("button", name="أضف المصدر الجديد").click()
        expect(page.get_by_text("أُضيف مصدر واحد من القائمة.").first).to_be_visible()
        page.get_by_role("dialog", name="استيراد المصادر").get_by_role("button", name="إغلاق").click()
        expect(page.get_by_role("dialog", name="استيراد المصادر")).to_have_count(0)
        expect(page.get_by_text("صحيفة جديدة").first).to_be_visible()

        # 3) رابط لا يُوصل إليه: رسالة مفهومة، «تفاصيل»، و«أضِفه رغم ذلك»
        page.get_by_label("رابط المصدر").fill("127.0.0.1:9/news")
        page.get_by_role("button", name="افحص الرابط").click()
        expect(page.get_by_text("لم نستطع الوصول إلى الموقع. تأكد من الرابط ومن اتصال الإنترنت، ثم حاول ثانية.")).to_be_visible()
        expect(page.get_by_text("تفاصيل")).to_be_visible()
        page.screenshot(path=SHOTS / "B1-03-human-error.png")
        page.get_by_role("button", name="أضِفه رغم ذلك").click()
        expect(page.get_by_text("دون فحص").first).to_be_visible()

        # 4) رسالة واتساب في الشائعات: تُنظَّف قبل الحفظ، ثم تحذير الادّعاء المشابه
        page.goto(f"{BASE}/rumors")
        page.get_by_label("نص الشائعة").fill("قصير")
        expect(page.get_by_text("اكتب جملة كاملة: 10 أحرف على الأقل")).to_be_visible()
        page.get_by_label("نص الشائعة").fill(WA)
        expect(page.get_by_text("سيُحفظ هكذا")).to_be_visible()
        expect(page.locator(".smart-clean")).not_to_contain_text("تمت إعادة التوجيه")
        expect(page.locator(".smart-clean")).to_contain_text("😱")  # الرموز داخل الجملة تبقى (7f98f9c)؛ بادئة «🚨🚨 عاجل!» تُحذف (ف6)
        expect(page.locator(".smart-clean")).not_to_contain_text("عاجل")
        page.get_by_role("button", name="تسجيل وفتح البطاقة").click()
        expect(page).to_have_url(re.compile(r"/claims/\d+$"))
        first = page.url
        expect(page.get_by_text("وزارة التربية تعلن تعطيل المدارس").first).to_be_visible()
        page.goto(f"{BASE}/rumors")
        page.get_by_label("نص الشائعة").fill("وزاره التربيه تعلن تعطيل المدارس في كل المحافظات يوم 15/11 بسبب المنخفض")
        warn = page.get_by_role("alert").filter(has_text="تشبه شائعة موجودة")
        expect(warn).to_be_visible()
        expect(warn.get_by_role("button", name="سجّلها مستقلة")).to_be_visible()
        expect(warn.get_by_role("button", name="ضمّها الآن")).to_be_visible()
        page.screenshot(path=SHOTS / "B1-04-similar.png", full_page=True)
        warn.get_by_role("link", name="افتحها").click()
        expect(page).to_have_url(first)

        # 5) الرئيسية: رسالة واتساب ← «رسالة منسوخة من واتساب» ← التسجيل يحذّر من المشابه
        page.goto(BASE)
        box = page.get_by_role("region", name="الإدخال الذكي")
        box.get_by_label("الإدخال الذكي").fill(WA)
        expect(box.get_by_text("رسالة منسوخة من واتساب")).to_be_visible()
        expect(box.get_by_text("المرسل: أبو أحمد")).to_be_visible()
        box.get_by_role("button", name=re.compile("سجّله شائعة للتحقق")).click()
        expect(box.get_by_text(re.compile("تشبه شائعة موجودة"))).to_be_visible()

        # 6) صورة في الخانة ← «صورة (JPEG) من واتساب» ← مختبر الصور
        box.get_by_role("button", name="مسح").click()
        box.locator("input[type=file]").set_input_files(files=[{"name": "IMG-20261112-WA0003.jpg", "mimeType": "image/jpeg", "buffer": jpeg()}])
        expect(box.get_by_text("صورة (JPEG) من واتساب")).to_be_visible()
        page.screenshot(path=SHOTS / "B1-05-home-image.png", full_page=True)
        box.get_by_role("button", name=re.compile("افحصه في مختبر الصور والفيديو")).click()
        expect(page).to_have_url(re.compile(r"/media-lab/\d+$"))

        # 7) شاشة الهاتف
        m = browser.new_context(viewport={"width": 390, "height": 844}, ignore_https_errors=INSECURE)
        mp = m.new_page()
        assert m.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        mp.goto(BASE)
        mbox = mp.get_by_role("region", name="الإدخال الذكي")
        mbox.get_by_label("الإدخال الذكي").fill("https://t.me/jonews/55")
        expect(mbox.get_by_text("منشور في قناة تيليغرام")).to_be_visible()
        mp.screenshot(path=SHOTS / "B1-06-home-mobile.png", full_page=True)
        mp.goto(f"{BASE}/sources")
        mp.get_by_label("ملف قائمة المصادر").set_input_files(files=[{"name": "l.txt", "mimeType": "text/plain", "buffer": b"alghad-e2e.com\nnew-mobile-e2e.org\n"}])
        expect(mp.get_by_label("معاينة الاستيراد").get_by_text("بلا سطر عناوين")).to_be_visible()
        mp.screenshot(path=SHOTS / "B1-07-sources-mobile.png", full_page=True)
        m.close()

        # 8) صحفي بلا صلاحية إدارة المصادر
        r = ctx.request.post(f"{BASE}/api/admin/users", data={"email": "b1-j@example.com", "full_name": "صحفي", "roles": [{"key": "journalist"}]}, headers=H)
        assert r.ok, r.text()
        j = browser.new_context(viewport={"width": 1440, "height": 900}, ignore_https_errors=INSECURE)
        assert j.request.post(f"{BASE}/api/invite/accept", data={"token": r.json()["invite_token"], "password": "user-password-1"}, headers=H).ok
        jp = j.new_page()
        jp.goto(f"{BASE}/sources")
        expect(jp.get_by_text("إضافة المصادر يقوم بها المحرّر؛ اطلبها منه.")).to_be_visible()
        jp.goto(BASE)
        jbox = jp.get_by_role("region", name="الإدخال الذكي")
        jbox.get_by_label("الإدخال الذكي").fill("alghad-e2e.com/news/2026/11/1234-story.html")
        expect(jbox.get_by_role("button", name=re.compile("تحقق من هذا الخبر"))).to_be_visible()
        expect(jbox.get_by_role("button", name=re.compile("تابع هذا الموقع"))).to_have_count(0)
        expect(jbox.get_by_text("يقوم بها المحرّر")).to_be_visible()
        j.close()
        browser.close()
    print("E2E الإدخال الذكي: كل الخطوات نجحت")
    return 0


if __name__ == "__main__":
    sys.exit(main())
