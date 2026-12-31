"""صور «الدليل المصوّر للمستخدم الجديد»: تُلتقط من البرنامج نفسه على قاعدة فارغة، كما يراه من يفتحه أول مرة.

    MARSAD_E2E_URL=http://127.0.0.1:8000 MARSAD_GUIDE_SHOTS=/tmp/guide python e2e/guide_shots.py

يكتب الصور JPEG ومعها captions.json (الاسم، العنوان، الشرح). كل لقطة مستقلة: إن تعذّرت واحدة تُسجَّل وتكمل البقية.
لا يُرسل شيء خارج الجهاز."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://127.0.0.1:8000")
OUT = Path(os.environ.get("MARSAD_GUIDE_SHOTS", "/tmp/guide"))
H = {"X-Marsad": "1"}
ADMIN = {"email": "admin@example.com", "password": "correct-horse-1", "full_name": "سلمى"}
VIEW = {"width": 1280, "height": 800}
PHONE = {"width": 390, "height": 844}
CAPS: list[dict] = []
FAILED: list[str] = []


def settle(page) -> None:
    for t in ("جارٍ التحميل", "يُحمَّل…"):
        try:
            expect(page.get_by_text(t, exact=False)).to_have_count(0, timeout=15000)
        except AssertionError:
            pass
    page.wait_for_timeout(700)


def snap(page, name: str, title: str, text: str, target=None, full: bool = False) -> None:
    try:
        settle(page)
        OUT.mkdir(parents=True, exist_ok=True)
        path = OUT / f"{name}.jpg"
        if target is not None:
            target.scroll_into_view_if_needed()
            target.screenshot(path=str(path), type="jpeg", quality=72)
        else:
            page.screenshot(path=str(path), type="jpeg", quality=72, full_page=full)
        CAPS.append({"name": name, "title": title, "text": text})
        print("✓", name)
    except Exception as e:  # noqa: BLE001 — لقطة واحدة لا توقف الدليل
        FAILED.append(f"{name}: {e}")
        print("✗", name, e)


def step(name: str, fn) -> None:
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        FAILED.append(f"{name}: {e}")
        print("✗", name, e)


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport=VIEW, locale="ar")
        page = ctx.new_page()

        # ---- 1. أول تشغيل: إنشاء حساب المدير
        page.goto(BASE)
        page.wait_for_timeout(1500)
        snap(page, "01-setup", "أول شاشة: إنشاء حساب المدير",
             "عند أول تشغيل يطلب البرنامج اسمك وبريدك وكلمة مرور. هذا الحساب هو المدير. احفظ كلمة المرور في مكان آمن.")
        if ctx.request.get(f"{BASE}/api/setup").json().get("needs_setup"):
            assert ctx.request.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert ctx.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok

        # ---- 2. الرئيسية أول مرة، والجولة
        page.goto(BASE)
        page.wait_for_timeout(1500)
        snap(page, "02-tour", "الجولة التعريفية",
             "بعد الدخول تظهر جولة قصيرة تعرّفك بأقسام البرنامج. اضغط «التالي» حتى نهايتها، أو «تخطَّ» إن أردت.")
        ctx.request.patch(f"{BASE}/api/me/preferences", data={"tour_done": True}, headers=H)
        page.goto(BASE)
        snap(page, "03-home-empty", "الرئيسية قبل أي إعداد",
             "الشريط أعلى الصفحة يقول «أكمل الإعداد». القائمة الجانبية فيها الوجهات: الرئيسية، والأخبار، والتحقق، والتحقيقات، والتقارير، والإعدادات.")

        # ---- 3. الإعداد الأول
        def setup_page():
            page.goto(f"{BASE}/admin/setup")
            snap(page, "04-setup-steps", "«الإعداد الأول»: سبع خطوات",
                 "الاسم، ونسخة على قرص آخر، وعبارة مرور النسخ، ومن يعتمد الأحكام، والمصادر المقترحة، والبلد، والسياسة التحريرية. كلها اختيارية، وكل خطوة تُحفظ وحدها.")
            wz = page.locator("[data-setup-wizard]")
            if wz.count():
                name = wz.get_by_label("الاسم")
                if name.count():
                    name.first.fill("غرفة أخبار الشمال")
                snap(page, "05-setup-name", "الخطوة 1: اسم غرفة الأخبار",
                     "اكتب اسم غرفتكم ورابط موقعكم إن وُجد، ثم «احفظ». الاسم يظهر على البطاقات والتقارير.", target=wz)
                save = wz.get_by_role("button", name="احفظ")
                if save.count():
                    save.first.click()
        step("setup", setup_page)

        # ---- 4. الإدارة: يحتاج انتباهك
        page.goto(f"{BASE}/admin")
        snap(page, "06-admin-home", "«الإدارة»: يحتاج انتباهك",
             "أول ما تراه في الإدارة: ما يحتاج عملًا الآن (النسخ الاحتياطي، خطوات الإعداد الباقية…)، وكل بطاقة فيها زر إلى مكان إصلاحها. الإعدادات في سبع مجموعات على الجانب، وخانة «ابحث في الإعدادات» تصل إلى أي إعداد باسمه.")

        # ---- 5. المساحة التجريبية
        def sample():
            page.goto(f"{BASE}/admin/data/sample")
            snap(page, "07-sample", "جرّب على بيانات تجريبية",
                 "«الإدارة ← البيانات والنسخ ← البيانات التجريبية» ثم «حمّل المساحة التجريبية». تظهر شائعات وأحكام وهمية للتدريب، ولا يخرج منها شيء من البرنامج. أزلها بالزر نفسه بعد التدريب.")
            r = ctx.request.post(f"{BASE}/api/newsroom/sample", headers=H)
            print("sample", r.status)
        step("sample", sample)

        page.goto(BASE)
        snap(page, "08-home-sample", "الرئيسية بعد تحميل البيانات التجريبية",
             "تظهر الآن بطاقات: ما يحتاج تحققك، وما ينتظر اعتمادك، وآخر الأحكام. اللافتة الصفراء تذكّرك أن هذه بيانات تجريبية.")

        # ---- 6. أول تحقق في 5 دقائق
        def first_check():
            page.goto(f"{BASE}/first-check")
            snap(page, "09-first-check", "«ابدأ بأول تحقق في 5 دقائق»",
                 "جولة عملية قصيرة: تلصق خبرًا متداولًا، وتضيف دليلًا، وتقترح حكمًا. أفضل بداية لكل صحفي جديد.")
        step("first-check", first_check)

        # ---- 7. الشائعات
        page.goto(f"{BASE}/rumors")
        snap(page, "10-rumors", "قائمة «الشائعات»",
             "كل ما يُتحقق منه. رتّبها بـ«الترتيب» (الأحدث، الأوسع انتشارًا، الأخطر، الأقرب مهلة)، وفي كل سطر المسؤول والمهلة. زر «+ سجّل شائعة» أعلى القائمة.")

        def new_rumor():
            claims = ctx.request.get(f"{BASE}/api/claims?limit=50", headers=H).json()
            items = claims.get("items", claims) if isinstance(claims, dict) else claims
            existing = items[0]["text"] if items else "وزارة التربية تعلن تعطيل المدارس غدًا"
            page.goto(f"{BASE}/rumors")
            btn = page.get_by_role("button", name="+ سجّل شائعة")
            if btn.count():
                btn.first.click()
            box = page.get_by_label("نص الشائعة")
            if not box.count():
                box = page.locator("textarea").first
            box.first.fill(existing)
            page.wait_for_timeout(2500)
            snap(page, "11-duplicate", "تنبيه «تشبه شائعة موجودة»",
                 "إن كتبت شائعة تشبه شائعة مسجّلة يظهر التنبيه قبل الحفظ: «ضمّها الآن» (تُضاف رواية للموجودة)، أو «سجّلها مستقلة»، أو «ألغِ». هكذا لا يعمل زميلان على الشائعة نفسها.")
        step("new-rumor", new_rumor)

        # ---- 8. بطاقة الشائعة
        def card():
            proposed = ctx.request.get(f"{BASE}/api/claims?status=proposed&limit=5", headers=H).json()
            items = proposed.get("items", proposed) if isinstance(proposed, dict) else proposed
            allc = ctx.request.get(f"{BASE}/api/claims?limit=50", headers=H).json()
            alli = allc.get("items", allc) if isinstance(allc, dict) else allc
            open_one = next((c for c in alli if c.get("status") in ("new", "open", "in_progress", "investigating")), alli[0] if alli else None)
            if open_one:
                page.goto(f"{BASE}/claims/{open_one['id']}")
                snap(page, "12-card", "بطاقة الشائعة",
                     "أعلى البطاقة «صندوق العمل»، وهو يتغيّر مع حالة الشائعة: «اقترح الحكم» ثم «بانتظار الاعتماد» ثم «شارك الحكم». تحته الأدلة و«خطة تحقق». بقية الأدوات في «المزيد» (العمل، النشر، السجل).")
                plan = page.locator("[data-plan]")
                basic = page.get_by_role("button", name="خطة أساسية دون مساعد")
                if basic.count():
                    basic.first.click()
                    page.wait_for_timeout(1500)
                    snap(page, "13-plan", "«خطة تحقق»",
                         "خطوات مقترحة مرتبطة بأدوات البرنامج: هل ظهرت من قبل؟ الحساب الرسمي، البحث بالصورة… لا تُنفَّذ خطوة إلا حين تضغط «نفّذ هذه الخطوة».",
                         target=plan.first if plan.count() else None)
            if items:
                page.goto(f"{BASE}/claims/{items[0]['id']}")
                snap(page, "14-approve", "اعتماد الحكم: «ما سيُنشر»",
                     "المحرّر يرى في صندوق العمل الحكم المقترح وأدلته، و«ما سيُنشر» (البطاقة والرد الجاهز). «راجعتُها كلها» ثم «اعتماد»: ضغطتان فقط.")
        step("card", card)

        # ---- 9. الرصد والمصادر
        page.goto(f"{BASE}/sources")
        snap(page, "15-sources", "«المصادر»",
             "المواقع والحسابات التي يرصدها البرنامج. أضف مصدرًا بـ«الصق رابطًا»، أو اختر من المصادر المقترحة لبلدك.")
        page.goto(f"{BASE}/live")
        snap(page, "16-monitor", "«الرصد»",
             "كل ما نشرته المصادر، الأحدث أولًا. اضغط خبرًا لتقرأه، ثم «تحقق من هذا الخبر» لتحويله إلى شائعة.")

        # ---- 10. مختبر الصور
        def lab():
            page.goto(f"{BASE}/media-lab")
            snap(page, "17-media-lab", "«الصور والفيديو»",
                 "ارفع صورة أو فيديو: يقرأ البرنامج بيانات الملف، ويبحث في أرشيفكم، ويعطيك أزرار البحث العكسي (Google Lens وYandex وTinEye وBing). الصورة لا تُرسل لأي جهة إلا حين تلصقها أنت في محرك البحث.")
        step("lab", lab)

        # ---- 11. الفريق
        page.goto(f"{BASE}/admin/team/users")
        snap(page, "18-users", "دعوة الزملاء",
             "«الإدارة ← الفريق والأدوار ← المستخدمون» ثم «إنشاء ودعوة». يعطيك البرنامج رابط دعوة ترسله أنت للزميل، فيختار كلمة مروره ويدخل.")

        # ---- 12. النسخ الاحتياطي
        page.goto(f"{BASE}/admin/data/backup")
        snap(page, "19-backup", "النسخ الاحتياطي",
             "النسخ تُؤخذ تلقائيًا. اختر قرصًا آخر أو فلاشة في «الإعداد الأول»، واضغط مرة «جرّب الاسترداد في نسخة مؤقتة» لتتأكد أن النسخ تعمل.")

        # ---- 13. المزايا
        page.goto(f"{BASE}/admin/features")
        snap(page, "20-features", "«المزايا»: أطفئ ما لا تحتاجه",
             "إن كانت غرفتكم صغيرة أطفئ ما لا تستعملونه (التحقيقات، مكتب الانتخابات، البث الصوتي…)، فتختفي من القوائم. البيانات تبقى، وتعود بضغطة «شغّل».")

        # ---- 14. تفضيلاتي والدليل
        page.goto(f"{BASE}/me")
        snap(page, "21-preferences", "«تفضيلاتي»",
             "المظهر (ثلاثة أنماط، والوضع الليلي، و«واجهة كبيرة وبسيطة»)، وما تراه في الرئيسية، والتنبيهات، والأمان (التحقق بخطوتين).")
        page.goto(f"{BASE}/help/start")
        snap(page, "22-help-start", "«الدليل ← ابدأ هنا»",
             "صفحة لكل دور (الصحفي، المحرّر، المدير، المتدرّب) بالخطوات الأولى. و«دليل التدريب الكامل» فيه كل الوحدات، مع بحث و«الأساسي فقط». زر «؟» أعلى أي صفحة يشرحها.")

        # ---- 15. الهاتف
        ph = browser.new_context(viewport=PHONE, locale="ar", storage_state=ctx.storage_state())
        pp = ph.new_page()
        pp.goto(BASE)
        snap(pp, "23-phone", "على الهاتف",
             "البرنامج نفسه يعمل في متصفح الهاتف على الشبكة نفسها. القائمة من زر ☰، و«التقط من الميدان» يعمل حتى دون إنترنت.")
        ph.close()

        browser.close()
    (OUT / "captions.json").write_text(json.dumps({"shots": CAPS, "failed": FAILED}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"done: {len(CAPS)} shots, {len(FAILED)} failed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
