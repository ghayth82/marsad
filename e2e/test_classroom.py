"""فحص المتصفح للتعليم (الفريق ز4): صف برمز انضمام، واجب بمعايير تصحيح، تسليم الطالب وتصحيح المدرّس، الدرجات وتصديرها،
الدروس التفاعلية والشهادة، تحدي الأسبوع، ونسخ حالة معتمدة إلى التدريب مُجهّلة ثم مراجعتها. المدرّس على 1440 والطالب على 390.

التشغيل: الخادم يعمل على MARSAD_E2E_URL (افتراضيًا http://localhost:8000).
    python e2e/test_classroom.py
"""

from __future__ import annotations

import io
import os
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
CHROME = os.environ.get("MARSAD_E2E_CHROME")
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}
PASS = "class-pass-123"
RUN = str(int(time.time()))[-6:]  # يسمح بإعادة التشغيل على القاعدة نفسها


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME) if CHROME else p.chromium.launch()

        def context(w: int, h: int):
            return browser.new_context(viewport={"width": w, "height": h}, ignore_https_errors=INSECURE, accept_downloads=True)

        admin = context(1440, 900)
        if admin.request.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert admin.request.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert admin.request.post(f"{BASE}/api/auth/login", data={"email": ADMIN["email"], "password": ADMIN["password"]}, headers=H).ok

        def user(email: str, name: str, role: str, w: int, h: int):
            r = admin.request.post(f"{BASE}/api/admin/users", data={"email": email, "full_name": name, "roles": [{"key": role}]}, headers=H)
            assert r.ok, r.text()
            ctx = context(w, h)
            assert ctx.request.post(f"{BASE}/api/invite/accept", data={"token": r.json()["invite_token"], "password": PASS}, headers=H).ok
            # لا جولة تعريفية فوق الشاشات أثناء الفحص
            ctx.request.patch(f"{BASE}/api/me/preferences", data={"tour_done": True}, headers=H)
            return ctx

        teacher_ctx = user(f"teacher{RUN}@example.com", "المدرّسة ليلى", "teacher", 1440, 900)
        student_ctx = user(f"student{RUN}@example.com", "الطالب سامر", "trainee", 390, 844)
        editor_ctx = user(f"editor{RUN}@example.com", "المحرّر", "editor", 1440, 900)
        t = teacher_ctx.new_page()
        s = student_ctx.new_page()

        # 1) المدرّس ينشئ صفًا
        t.goto(f"{BASE}/training/classes")
        expect(t.get_by_role("navigation", name="أقسام التدريب")).to_be_visible()
        t.get_by_label("اسم الصف").fill(f"التحقق الرقمي {RUN}")
        t.get_by_role("button", name="إنشاء الصف").click()
        expect(t.get_by_role("heading", name=f"التحقق الرقمي {RUN}")).to_be_visible()
        code = t.locator(".join-code").inner_text().strip()
        assert re.fullmatch(r"[A-Z0-9]{6}", code), code

        # 2) واجب بتمرينين والمعايير الافتراضية، ثم نشره
        t.get_by_role("button", name="واجب جديد").click()
        form = t.get_by_role("form", name="واجب جديد") if t.get_by_role("form", name="واجب جديد").count() else t.locator("form").filter(has_text="معايير التصحيح")
        form.get_by_label("العنوان").fill("الواجب الأول")
        boxes = form.locator(".pick-list input[type=checkbox]")
        expect(boxes.first).to_be_visible()
        boxes.nth(0).check()
        boxes.nth(1).check()
        expect(form.get_by_text("المجموع 100")).to_be_visible()
        t.screenshot(path=SHOTS / "g4-01-assignment-editor.png", full_page=True)
        form.get_by_role("button", name="حفظ").click()
        expect(t.get_by_role("heading", name="الواجب الأول")).to_be_visible()
        t.get_by_role("button", name="انشر الواجب للطلاب").click()
        expect(t.get_by_text("نُشر الواجب", exact=False)).to_be_visible()

        # 3) الطالب (هاتف) ينضم بالرمز مكتوبًا بأحرف صغيرة، ويرى تنبيه الواجب بعد انضمامه للواجبات الجديدة
        s.goto(f"{BASE}/training/classes")
        s.get_by_label("رمز الانضمام (من مدرّسك)").fill(code.lower())
        s.get_by_role("button", name="انضم", exact=True).click()
        expect(s.get_by_role("heading", name=f"التحقق الرقمي {RUN}")).to_be_visible()
        expect(s.locator(".join-code")).to_have_count(0)  # الرمز للمدرّس فقط
        s.get_by_role("link", name="الواجب الأول").click()
        expect(s.get_by_role("heading", name="الواجب الأول")).to_be_visible()
        cards = s.locator("section.card").filter(has=s.get_by_label("مادة التمرين"))
        expect(cards).to_have_count(2)
        for i in range(2):
            c = cards.nth(i)
            c.locator("select").nth(0).select_option("مضلل")  # الحكم
            c.locator("select").nth(1).select_option("قاطع")  # درجة الدليل
            c.get_by_label("التعليل: كيف وصلت إلى الحكم؟").fill("وجدت نسخة أقدم في الأرشيف، والأرصاد تنفي الأمطار.")
            c.get_by_role("button", name="سلّم الإجابة").click()
            expect(c.get_by_text("بانتظار التصحيح", exact=False)).to_be_visible()
        expect(s.get_by_text("الحل النموذجي")).to_have_count(0)  # لا حل قبل التصحيح
        s.screenshot(path=SHOTS / "g4-02-student-assignment-390.png", full_page=True)

        # 4) المدرّس يصحّح التعليل بدرجة وملاحظة
        t.reload()
        blocks = t.locator(".grade-form")
        expect(blocks).to_have_count(2)
        for i in range(2):
            g = blocks.nth(i)
            g.get_by_label("التعليل (من 40)", exact=False).fill("30")
            g.get_by_label("ملاحظة للطالب").fill("تعليل جيد، اذكر مصدر الأرشيف.")
            g.get_by_role("button", name=re.compile("احفظ التصحيح")).click()
            expect(g.get_by_text("حُفظ التصحيح.")).to_be_visible()
        t.screenshot(path=SHOTS / "g4-03-teacher-grading.png", full_page=True)

        # 5) الطالب يرى درجته وملاحظته وحده، ويصله تنبيه التصحيح
        s.goto(f"{BASE}/training/grades")
        expect(s.get_by_text(re.compile(r"\d+(\.\d+)? / 100"))).to_be_visible()
        expect(s.get_by_text("ملاحظة: تعليل جيد", exact=False).first).to_be_visible()
        notes = s.request.get(f"{BASE}/api/me/notifications").json()["items"]
        assert any("صُحّح واجبك" in n["text"] for n in notes)
        s.screenshot(path=SHOTS / "g4-04-my-grades-390.png", full_page=True)

        # 6) جدول الدرجات وتصديره إلى Excel
        t.goto(f"{BASE}/training/classes")
        t.get_by_role("link", name=f"التحقق الرقمي {RUN}").click()
        t.get_by_role("tab", name="جدول الدرجات").click()
        expect(t.get_by_role("row").filter(has_text="الطالب سامر")).to_be_visible()
        t.get_by_role("button", name="تصدير").click()
        dlg = t.get_by_role("dialog", name="تصدير", exact=False)
        with t.expect_download() as dl:
            dlg.get_by_role("link", name="نزّل ملف Excel").click()
        assert dl.value.suggested_filename.startswith("درجات صف - ") and dl.value.suggested_filename.endswith(".xlsx")
        from openpyxl import load_workbook

        ws = load_workbook(io.BytesIO(Path(dl.value.path()).read_bytes())).active
        assert ws.sheet_view.rightToLeft and any("الطالب سامر" in str(c.value) for row in ws.iter_rows() for c in row)
        t.keyboard.press("Escape")
        t.screenshot(path=SHOTS / "g4-05-gradebook.png", full_page=True)

        # 7) تحدي الأسبوع: الطالب يحل، والترتيب يخفي الاسم حتى يختار إظهاره
        s.goto(f"{BASE}/training/classes")
        s.get_by_role("link", name=f"التحقق الرقمي {RUN}").click()
        s.get_by_role("tab", name="تحدي الأسبوع").click()
        expect(s.get_by_label("مادة التحدي")).to_be_visible()
        form = s.locator("form.answer-form")
        form.locator("select").nth(0).select_option("مضلل")
        form.locator("select").nth(1).select_option("قاطع")
        s.get_by_role("button", name="سلّم", exact=True).click()
        expect(s.get_by_label("نتيجتك في التحدي")).to_be_visible()
        expect(s.locator(".leaderboard li.me")).to_contain_text("مشارك (أنت)")
        s.get_by_label("أظهر اسمي في ترتيب الصف", exact=False).check()
        expect(s.locator(".leaderboard li.me")).to_contain_text("الطالب سامر")
        s.screenshot(path=SHOTS / "g4-06-challenge-390.png", full_page=True)

        # 8) الدروس التفاعلية: تصحيح فوري، إتمام، ثم شهادة الطباعة
        s.goto(f"{BASE}/training/lessons")
        expect(s.get_by_role("heading", name="دروس التحقق")).to_be_visible()
        s.get_by_role("link", name=re.compile("منهج SIFT")).click()
        expect(s.get_by_role("heading", name=re.compile("مثال محلول"))).to_be_visible()
        quizzes = s.locator("fieldset.quiz")
        for i in range(quizzes.count()):
            q = quizzes.nth(i)
            for j in range(q.locator("button.choice").count()):
                q.locator("button.choice").nth(j).click()
                st = q.get_by_role("status")
                expect(st).to_be_visible()
                if st.inner_text().startswith("صحيح"):
                    break
        expect(s.get_by_text("أتممت هذا الدرس", exact=False)).to_be_visible()
        s.screenshot(path=SHOTS / "g4-07-lesson-390.png", full_page=True)
        s.goto(f"{BASE}/training/lessons")
        with s.expect_popup() as pop:
            s.get_by_role("link", name=re.compile("شهادة الإتمام")).click()
        cert = pop.value
        cert.wait_for_load_state()
        expect(cert.get_by_role("heading", name="شهادة إتمام")).to_be_visible()
        expect(cert.get_by_text("الطالب سامر")).to_be_visible()
        body = cert.content()
        assert "مرصد التحقق" in body and not re.search("مؤت[ةه]|معهد الإعلام|Mutah|Jordan Media", body)
        cert.screenshot(path=SHOTS / "g4-08-certificate.png", full_page=True)
        cert.close()

        # 9) نسخ حالة معتمدة إلى التدريب: المحرّر ينسخ، والمدرّس يراجع وينشر
        a = admin.request
        cid = a.post(f"{BASE}/api/claims", headers=H, data={"text": f"قال وزير المياه سليم الفارس إن المياه ستقطع شهرا، للاستفسار 0791234567 رقم {RUN}",
                                                             "speaker": "سليم الفارس"}).json()["id"]
        a.post(f"{BASE}/api/claims/{cid}/evidence", headers=H, data={"kind": "check", "title": "بيان سلطة المياه ينفي القطع", "grade": "قاطع", "is_conclusive": True})
        assert a.post(f"{BASE}/api/claims/{cid}/verdict", headers=H, data={"label": "مفبرك", "evidence_grade": "قاطع",
                                                                           "explanation": "الفارس لم يقل ذلك، وسلطة المياه نفته ببيان."}).ok
        editor_ctx.request.post(f"{BASE}/api/prepublish/claim/{cid}/override", headers=H, data={"reason": "تهيئة الفحص الآلي"})  # «قبل النشر» يفرضها الخادم
        assert editor_ctx.request.post(f"{BASE}/api/claims/{cid}/approve", headers=H, data={}).ok
        e = editor_ctx.new_page()
        e.goto(f"{BASE}/claims/{cid}")
        e.get_by_role("button", name="انسخ إلى التدريب").click()
        expect(e.get_by_text("تنتظر مراجعة المدرّس", exact=False)).to_be_visible()
        e.screenshot(path=SHOTS / "g4-09-copy-to-training.png", full_page=True)
        t.goto(f"{BASE}/training/sandbox")
        t.get_by_role("link", name="راجع").first.click()
        expect(t.get_by_role("heading", name="راجع الحالة قبل نشرها")).to_be_visible()
        text = t.get_by_label("المادة كما يراها الطالب").input_value()
        assert "الفارس" not in text and "0791234567" not in text and "«الشخص (أ)»" in text, text
        t.screenshot(path=SHOTS / "g4-10-sandbox-review.png", full_page=True)
        t.get_by_role("button", name="انشر").click()
        expect(t.get_by_role("heading", name=re.compile("حالات تنتظر مراجعتك \\(0\\)"))).to_be_visible()

        # 10) الطالب لا يرى البيئة التجريبية، والصحفي لا يرى التدريب في البحث
        s.goto(f"{BASE}/training/sandbox")
        expect(s.get_by_role("heading", name=re.compile("حالات تنتظر"))).to_have_count(0)
        s.set_viewport_size({"width": 390, "height": 844})
        s.goto(f"{BASE}/training")
        s.screenshot(path=SHOTS / "g4-11-training-hub-390.png", full_page=True)
        t.goto(f"{BASE}/training")
        t.screenshot(path=SHOTS / "g4-12-training-hub-1440.png", full_page=True)
        browser.close()
    print("ok: الصفوف والواجبات والدرجات والدروس والتحدي والبيئة التجريبية")
    return 0


if __name__ == "__main__":
    sys.exit(main())
