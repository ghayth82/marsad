"""فحص المتصفح لبطاقة الشائعة ومكتب الاعتماد بعد الجولة الرابعة (27 ديسمبر):

- صندوق العمل الواحد: «اقترح الحكم» للصحفي ← «بانتظار اعتمادك» للمحرّر (ومعه «ما سيُنشر» و«راجعتُها كلها») ← «شارك الحكم».
- الاعتماد من البطاقة ضغطتان فقط (كان تسعًا)، ومن المكتب ضغطتان، و«A» يعمل والتخطيط العربي مفعّل.
- «+ سجّل شائعة» في رأس القائمة وزر عائم على الهاتف؛ المكتب لا يزيح الصفحة جانبًا على 390.
- «خطة تحقق»: «خطة أساسية دون مساعد» هي الزر الرئيسي حين لا مساعد، و«عدّلها» بخيارات عربية، و«أعد التنفيذ» بعد التنفيذ.
- وضع المهمة: رقم الشائعة في الرابط، والخطوات تُبنى من الخادم في تبويب جديد.
- «تفضيلاتي» مطوية، و/me#security يفتح «الأمان».
"""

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
J = {"email": "sara.card@example.com", "password": "journalist-pass-1"}


def login_admin(ctx):
    if ctx.request.get(f"{BASE}/api/setup").json()["needs_setup"]:
        assert ctx.request.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
    else:
        r = ctx.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H)
        assert r.ok, r.text()


def journalist(admin_req, browser, viewport):
    """صحفية «سارة» بدعوة من المدير (أو دخول إن كانت موجودة)."""
    ctx = browser.new_context(viewport=viewport, ignore_https_errors=INSECURE)
    r = admin_req.post(f"{BASE}/api/admin/users", headers=H, data={"email": J["email"], "full_name": "سارة", "roles": [{"key": "journalist"}]})
    if r.ok:
        tok = r.json()["invite_token"]
        # الاسم الذي كتبه المدير يُملأ في صفحة الدعوة (r2 P3-2)
        page = ctx.new_page()
        page.goto(f"{BASE}/invite?token={tok}")
        expect(page.get_by_text("اختر كلمة مرورك لتبدأ")).to_be_visible()
        expect(page.locator("input[name=full_name]")).to_have_value("سارة")
        page.close()
        assert ctx.request.post(f"{BASE}/api/invite/accept", headers=H, data={"token": tok, "password": J["password"], "full_name": "سارة"}).ok
    else:
        assert ctx.request.post(f"{BASE}/api/auth/login", headers=H, data=J).ok
    return ctx


def claim_with_proposal(req, text: str) -> int:
    cid = req.post(f"{BASE}/api/claims", headers=H, data={"text": text}).json()["id"]
    assert req.post(f"{BASE}/api/claims/{cid}/evidence", headers=H, data={"kind": "official", "title": "بيان الوزارة ينفي القرار",
                                                                          "url": "https://moe.gov.jo/ar/node/7", "grade": "مؤشر قوي"}).ok
    r = req.post(f"{BASE}/api/claims/{cid}/verdict", headers=H, data={"label": "مضلل", "evidence_grade": "مؤشر قوي",
                                                                     "explanation": "نفت الوزارة القرار في بيانها، ولم يصدر أي تعميم.",
                                                                     "headline": "لا قرار بتعطيل المدارس: الوزارة تنفي"})
    assert r.ok, r.text()
    return cid


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch()
        actx = browser.new_context(viewport={"width": 1440, "height": 900}, ignore_https_errors=INSECURE)
        login_admin(actx)
        areq = actx.request
        jctx = journalist(areq, browser, {"width": 1440, "height": 900})
        jreq = jctx.request

        # ---- 1) الصحفية: «+ سجّل شائعة» في رأس القائمة، ثم «اقترح الحكم» في صندوق العمل
        jp = jctx.new_page()
        jp.goto(f"{BASE}/rumors")
        jp.get_by_role("button", name="+ سجّل شائعة").first.click()
        box = jp.get_by_label("نص الشائعة")
        expect(box).to_be_focused()
        box.fill("وزارة التربية تقرر تعطيل المدارس غدًا بسبب المنخفض الجوي في كل المحافظات")
        jp.get_by_role("button", name="تسجيل وفتح البطاقة").click()
        ab = jp.locator("[data-action-box]")
        expect(ab).to_have_attribute("data-action-box", "propose", timeout=20000)
        expect(ab.get_by_role("heading", name="اقترح الحكم")).to_be_visible()
        cid1 = int(jp.url.rstrip("/").rsplit("/", 1)[-1])
        # الصندوق فوق الأدلة في العمود العريض، و«المزيد» مطويّ (لا لوحة مفتوحة)
        assert ab.bounding_box()["y"] < jp.get_by_label("الأدلة").bounding_box()["y"]
        expect(jp.locator("[data-more-open]")).to_have_attribute("data-more-open", "")
        assert jreq.post(f"{BASE}/api/claims/{cid1}/evidence", headers=H, data={"kind": "official", "title": "بيان الوزارة ينفي التعطيل",
                                                                              "url": "https://moe.gov.jo/ar/node/1", "grade": "مؤشر قوي"}).ok
        jp.reload()
        ab.get_by_label("الحكم", exact=True).select_option("مضلل")
        ab.get_by_label("درجة الدليل", exact=True).select_option("مؤشر قوي")
        ab.get_by_label("الشرح", exact=True).fill("نفت الوزارة التعطيل في بيانها الرسمي، والدوام قائم.")
        ab.get_by_label("العنوان المقترح (اختياري)").fill("لا تعطيل للمدارس غدًا: الوزارة تنفي")
        jp.screenshot(path=SHOTS / "card27-1440-propose.png", full_page=True)
        ab.get_by_role("button", name="أرسل الحكم للاعتماد").click()
        expect(ab).to_have_attribute("data-action-box", "waiting", timeout=20000)
        expect(ab.locator("[data-verdict-sent]")).to_contain_text("بانتظار الاعتماد")

        # ---- 2) المحرّر: «بانتظار اعتمادك» ومعه «ما سيُنشر»؛ الاعتماد ضغطتان
        ap = actx.new_page()
        ap.goto(f"{BASE}/claims/{cid1}")
        ab2 = ap.locator("[data-action-box]")
        expect(ab2).to_have_attribute("data-action-box", "approve", timeout=20000)
        expect(ab2.get_by_role("heading", name="بانتظار اعتمادك")).to_be_visible()
        wp = ab2.locator("[data-will-publish]")
        expect(wp.locator("[data-wp-headline]")).to_contain_text("لا تعطيل للمدارس غدًا")
        expect(wp.locator("[data-wp-whatsapp]")).to_contain_text("يُتداول")
        expect(wp.locator("[data-wp-how]")).to_contain_text("كيف تحققنا")
        expect(wp.locator("[data-howwe-not-approved]")).to_be_visible()
        expect(ab2.get_by_label("الحكم", exact=True)).to_have_count(0)  # لا نموذج حكم فارغ أمام المعتمِد
        ap.screenshot(path=SHOTS / "card27-1440-approve.png", full_page=True)
        clicks = 0
        ab2.get_by_label("راجعتُها كلها").click(); clicks += 1
        expect(ab2.locator("[data-checklist-toggle]")).to_have_attribute("data-checklist-toggle", "done", timeout=15000)
        ab2.get_by_role("button", name="اعتماد", exact=True).click(); clicks += 1
        expect(ab2).to_have_attribute("data-action-box", "share", timeout=20000)
        assert clicks <= 4, clicks
        expect(ab2.get_by_role("heading", name="شارك الحكم")).to_be_visible()
        expect(ab2.locator("[data-reply-templates]")).to_contain_text("انسخ نص واتساب")
        # الردود لا تتكرر في «النشر»، ومصطلحات الويب للمحرّر تحت «للمحرّر: النشر على الويب»
        ab2.get_by_role("button", name="بطاقة النتيجة وبقية النشر").click()
        expect(ap.locator("[data-more-open]")).to_have_attribute("data-more-open", "publish")
        expect(ap.locator("[data-reply-templates]")).to_have_count(1)
        expect(ap.locator("[data-web-publish]")).to_contain_text("للمحرّر: النشر على الويب")
        assert "ClaimReview" not in ap.locator("[data-web-publish] summary").inner_text()
        ap.screenshot(path=SHOTS / "card27-1440-share.png", full_page=True)
        # الصحفية: لا «للمحرّر: النشر على الويب»
        jp.reload()
        jp.get_by_role("tab", name="النشر").click()
        expect(jp.locator("[data-web-publish]")).to_have_count(0)

        # ---- 3) المكتب: «راجعتُها كلها» ثم A بالتخطيط العربي («ش»)
        cid2 = claim_with_proposal(jreq, "منح كل أسرة مبلغ مئتي دينار قبل نهاية الشهر بقرار من الحكومة")
        ap.goto(f"{BASE}/claims/desk")
        row = ap.locator(f"[data-desk-row='{cid2}']")
        expect(row).to_be_visible(timeout=20000)
        expect(row.locator("[data-desk-facts]")).not_to_contain_text("واحد واحد")
        expect(row.get_by_role("button", name="اعتماد")).to_be_disabled()
        expect(row.locator("[data-will-publish] summary")).to_contain_text("ما سيُنشر")
        row.locator("[data-review-all] input").click()
        expect(row.locator("[data-review-all]")).to_have_count(0, timeout=15000)
        expect(row.get_by_role("button", name="اعتماد")).to_be_enabled()
        row.click(position={"x": 10, "y": 10})
        ap.evaluate("""() => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ش', code: 'KeyA', bubbles: true }))""")
        expect(ap.get_by_role("status").filter(has_text="اعتُمد")).to_be_visible(timeout=15000)
        expect(ap.locator(f"[data-desk-row='{cid2}']")).to_have_count(0)

        # ---- 4) خطة التحقق دون مساعد
        jp.goto(f"{BASE}/claims/{cid1}")
        plan = jp.locator("[data-plan-panel]")
        expect(plan).to_be_visible(timeout=20000)
        basic = plan.locator("[data-plan-basic]")
        ai = plan.locator("[data-plan-propose]")
        if not ai.count() or ai.is_disabled():  # لا مساعد جاهز (قاعدة جديدة): الخطة الأساسية هي الزر الرئيسي
            assert "pri" in (basic.get_attribute("class") or "")
            if ai.count():
                assert "pri" not in (ai.get_attribute("class") or "")
        basic.click()
        expect(plan.locator("[data-plan-active]")).to_be_visible(timeout=20000)
        assert "(الحد" not in plan.inner_text()
        first = plan.locator("[data-plan-step='1']")
        assert "pri" in (first.locator("[data-step-run]").get_attribute("class") or "")
        first.locator("[data-step-run]").click()
        expect(first.locator("[data-step-status]")).to_have_attribute("data-step-status", "done", timeout=20000)
        expect(first.locator("[data-step-run]")).to_have_count(0)  # لا «نفّذ هذه الخطوة» بعد التنفيذ
        expect(first.locator("[data-step-rerun]")).to_be_visible()
        expect(first.locator("[data-step-result]")).to_be_visible()
        # سطر النتيجة يظهر دائمًا: إما «لا دليل يُرفق من هذه الخطوة» وإما «اقبله دليلًا» (قاعدة فيها شائعات سابقة)
        expect(first.locator("[data-step-no-evidence], [data-step-accept]").first).to_be_visible()
        # «عدّلها»: «افحص الرابط» بخيارات عربية، و«طقس ذلك اليوم» بالمدينة والتقويم
        step2 = plan.locator("[data-plan-step='2']")
        step2.locator("[data-step-edit]").click()
        form = step2.locator("form")
        form.get_by_label("الأداة").select_option(label="افحص الرابط")
        expect(form.locator("[data-param='mode']")).to_contain_text("دون فتح")
        expect(form.locator("[data-param='mode']")).not_to_contain_text("offline")
        form.get_by_label("الأداة").select_option(label="طقس ذلك اليوم")
        form.locator("[data-param='place'] select").select_option("إربد")
        expect(form.get_by_label("التاريخ", exact=True)).to_be_visible()
        expect(form.locator("text=yyyy")).to_have_count(0)
        jp.screenshot(path=SHOTS / "card27-1440-plan.png", full_page=True)
        form.get_by_role("button", name="إلغاء").click()

        # ---- 5) وضع المهمة: رقم الشائعة في الرابط، والخطوات من الخادم في تبويب جديد
        mp = jctx.new_page()
        mp.goto(f"{BASE}/mission?job=whatsapp")
        expect(mp.get_by_role("heading", name="وضع المهمة: تحقق من رسالة أو منشور")).to_be_visible(timeout=20000)
        mp.get_by_label("النص المتداول").fill("الحكومة تقرر منح إجازة رسمية لثلاثة أيام بمناسبة رأس السنة")
        mp.get_by_role("button", name="سجّلها شائعة").click()
        mp.wait_for_url("**claim=*", timeout=20000)
        url = mp.url
        mcid = int(url.split("claim=")[1].split("&")[0])
        assert jreq.post(f"{BASE}/api/claims/{mcid}/evidence", headers=H, data={"kind": "link", "title": "بيان رئاسة الوزراء", "grade": "مؤشر قوي"}).ok
        mp2 = jctx.new_page()
        mp2.goto(url)
        expect(mp2.get_by_label("النص المتداول")).to_have_value("الحكومة تقرر منح إجازة رسمية لثلاثة أيام بمناسبة رأس السنة", timeout=20000)
        expect(mp2.get_by_text("رقم الشائعة في رابط هذه الصفحة")).to_be_visible()
        # الدليل أُرفق من مكان آخر: الخطوة 2 تامة، والخطوة 3 بتسميتين ظاهرتين فوق القائمتين
        expect(mp2.locator("[data-step='2'].done")).to_be_visible()
        expect(mp2.locator("[data-step='3'] label.fld", has_text="درجة الدليل")).to_be_visible()
        mp.close(); mp2.close()

        # ---- 6) «تفضيلاتي» مطوية
        jp.goto(f"{BASE}/me")
        expect(jp.locator("[data-pref-fold='security']")).not_to_have_attribute("open", "")
        jp.goto(f"{BASE}/me#security")
        expect(jp.locator("[data-pref-fold='security']")).to_have_attribute("open", "")
        expect(jp.get_by_text("اسمك الكامل كما يراه زملاؤك")).to_be_visible()

        # ---- 7) الهاتف 390: المكتب دون انزياح، والزر العائم، والأشرطة قصيرة
        cid3 = claim_with_proposal(jreq, "صورة لفيضان يغمر وسط البلد في عمّان صباح اليوم بعد الأمطار")
        phone = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, ignore_https_errors=INSECURE)
        login_admin(phone)
        pp = phone.new_page()
        pp.goto(f"{BASE}/claims/desk")
        expect(pp.locator(f"[data-desk-row='{cid3}']")).to_be_visible(timeout=20000)
        sw = pp.evaluate("() => document.documentElement.scrollWidth")
        assert sw <= 390, f"المكتب يزيح الصفحة جانبًا: {sw}"
        expect(pp.locator("[data-kbd-hint]")).to_be_hidden()
        pp.screenshot(path=SHOTS / "card27-390-desk.png", full_page=True)
        pp.goto(f"{BASE}/claims/{cid3}")
        expect(pp.locator("[data-action-box]")).to_be_visible(timeout=20000)
        sw = pp.evaluate("() => document.documentElement.scrollWidth")
        assert sw <= 390, f"البطاقة تزيح الصفحة جانبًا: {sw}"
        h2 = pp.locator(".claim-head h2").first.bounding_box()
        btn = pp.locator(".claim-head .claim-head-btns").first.bounding_box()
        assert btn["y"] >= h2["y"] + h2["height"] - 2, "أزرار العنوان تحت العنوان على الهاتف"
        pp.screenshot(path=SHOTS / "card27-390-card.png", full_page=True)
        jphone = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, ignore_https_errors=INSECURE)
        assert jphone.request.post(f"{BASE}/api/auth/login", headers=H, data=J).ok
        jpp = jphone.new_page()
        jpp.goto(f"{BASE}/rumors")
        fab = jpp.locator(".fab-new")
        expect(fab).to_be_visible(timeout=20000)
        banners = jpp.evaluate("""() => [...document.querySelectorAll('#main > .app-banner, #main > [data-sample-band], #main > .page-intro')]
            .reduce((s, e) => s + e.getBoundingClientRect().height, 0)""")
        assert banners <= 844 * 0.15, f"الأشرطة تأخذ {banners}px من الشاشة الأولى"
        fab.click()
        ta = jpp.get_by_label("نص الشائعة")
        expect(ta).to_be_focused()
        assert ta.bounding_box()["y"] < 844, "بطاقة «شائعة جديدة» في الشاشة الأولى بعد الضغط"
        jpp.screenshot(path=SHOTS / "card27-390-new-rumor.png")
        # «واجهة كبيرة وبسيطة» تطوي فعلًا: النص وصندوق العمل والأدلة وحدها ظاهرة، والباقي في «المزيد ← العمل»
        assert jphone.request.patch(f"{BASE}/api/me/preferences", headers=H, data={"appearance": {"big": True}}).ok
        jpp.goto(f"{BASE}/claims/{cid1}")
        expect(jpp.locator("[data-action-box]")).to_be_visible(timeout=20000)
        expect(jpp.get_by_role("heading", name="شجرة الانتشار")).to_be_hidden()
        expect(jpp.locator("[data-plan-panel]")).to_have_count(0)
        jpp.get_by_role("tab", name="العمل").click()
        expect(jpp.locator("[data-plan-panel]")).to_be_visible()
        jpp.screenshot(path=SHOTS / "card27-390-big.png", full_page=True)
        assert jphone.request.patch(f"{BASE}/api/me/preferences", headers=H, data={"appearance": {"big": False}}).ok
        browser.close()
    print("OK: بطاقة الشائعة ومكتب الاعتماد (27 ديسمبر)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
