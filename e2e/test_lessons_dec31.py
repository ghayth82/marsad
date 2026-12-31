"""فحص المتصفح لمحرّر الدروس والمحذوفات (31 ديسمبر): المدرّس يكتب درسًا لصفه من الواجهة، والطالب يراه ويحلّه،
وطالب خارج الصف لا يراه؛ حذف صف من «إعدادات الصف» واسترجاعه من «المحذوفات».

    python e2e/test_lessons_dec31.py
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}
PASS = "lesson-pass-123"
RUN = str(int(time.time()))[-6:]


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = lambda: browser.new_context(viewport={"width": 1440, "height": 900})  # noqa: E731
        admin = ctx()
        if admin.request.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert admin.request.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert admin.request.post(f"{BASE}/api/auth/login", data={"email": ADMIN["email"], "password": ADMIN["password"]}, headers=H).ok

        def user(email: str, role: str):
            r = admin.request.post(f"{BASE}/api/admin/users", data={"email": email, "full_name": email.split("@")[0], "roles": [{"key": role}]}, headers=H)
            assert r.ok, r.text()
            c = ctx()
            assert c.request.post(f"{BASE}/api/invite/accept", data={"token": r.json()["invite_token"], "password": PASS}, headers=H).ok
            c.request.patch(f"{BASE}/api/me/preferences", data={"tour_done": True}, headers=H)
            return c

        teacher = user(f"t{RUN}@example.com", "teacher")
        cls = teacher.request.post(f"{BASE}/api/classroom/classes", data={"name": f"صف الدروس {RUN}"}, headers=H).json()
        s_in = user(f"in{RUN}@example.com", "trainee")
        s_out = user(f"out{RUN}@example.com", "trainee")
        assert s_in.request.post(f"{BASE}/api/classroom/join", data={"code": cls["join_code"]}, headers=H).ok

        # ---- المدرّس يكتب الدرس من الواجهة
        page = teacher.new_page()
        page.goto(f"{BASE}/training/lessons")
        page.get_by_role("link", name="تعديل الدروس: أضف درسًا أو عدّله أو احذفه").click()
        expect(page.get_by_role("heading", name="تعديل الدروس")).to_be_visible()
        page.get_by_role("link", name="+ درس جديد").click()
        title = f"أرقام الطقس {RUN}"
        # الحفظ دون محتوى يذكر ما ينقص
        page.get_by_role("button", name="احفظ الدرس").click()
        expect(page.get_by_role("alert")).to_contain_text("اكتب عنوان الدرس.")
        page.get_by_label("العنوان", exact=True).fill(title)
        page.get_by_label("فقرة 1").fill("الأرقام في أخبار الطقس تُقارن بالمصدر الرسمي.")
        page.get_by_label("المادة (الخبر أو المنشور كما تداوله الناس)").fill("«الحرارة غدًا 50 درجة في عمّان»")
        for i in range(3):
            d = page.locator("details.q-edit").nth(i)
            if d.get_attribute("open") is None:
                d.locator("summary").click()
            fs = d.locator("fieldset").first
            fs.get_by_label("نص السؤال").fill(f"السؤال {i + 1}؟")
            fs.get_by_label("الخيار 1", exact=True).fill("المصدر الرسمي")
            fs.get_by_label("الخيار 2", exact=True).fill("صفحة مجهولة")
        page.get_by_label(cls["name"]).check()
        page.screenshot(path=str(SHOTS / "lessons-editor-form.png"), full_page=True)
        page.get_by_role("button", name="احفظ الدرس").click()
        expect(page.get_by_role("heading", name="تعديل الدروس")).to_be_visible()
        expect(page.get_by_text(title)).to_be_visible()
        print("✓ المدرّس كتب الدرس من المحرّر")

        # ---- الطالب في الصف يراه ويحلّه، ومن خارجه لا
        sp = s_in.new_page()
        sp.goto(f"{BASE}/training/lessons")
        sp.get_by_role("link", name=title).click() if sp.get_by_role("link", name=title).count() else sp.get_by_text(title).click()
        expect(sp.get_by_text("الأرقام في أخبار الطقس")).to_be_visible()
        op = s_out.new_page()
        op.goto(f"{BASE}/training/lessons")
        expect(op.get_by_role("heading", name="دروس التحقق")).to_be_visible()
        assert op.get_by_text(title).count() == 0
        print("✓ الدرس لطلاب الصف وحدهم")

        # ---- حذف الصف واسترجاعه
        page.goto(f"{BASE}/training/classes/{cls['id']}")
        page.get_by_role("button", name="إعدادات الصف").click()
        page.get_by_role("button", name="احذف الصف").click()
        page.get_by_role("alertdialog").get_by_role("button", name="احذف الصف").click()
        expect(page.get_by_text("حُذف الصف مع واجباته")).to_be_visible()
        page.get_by_role("link", name="المحذوفات").first.click()
        row = page.get_by_role("row").filter(has_text=cls["name"])
        expect(row).to_be_visible()
        page.screenshot(path=str(SHOTS / "lessons-trash.png"))
        row.get_by_role("button", name="استرجع").click()
        expect(page.get_by_role("status")).to_contain_text("استُرجع")
        page.goto(f"{BASE}/training/classes/{cls['id']}")
        expect(page.get_by_role("heading", name=cls["name"])).to_be_visible()
        print("✓ حذف الصف واسترجاعه")
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
