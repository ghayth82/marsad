"""O2: «خطة تحقق» على بطاقة الشائعة، وبطاقة «المساعد يطلب إذنك»، و«الإدارة ← المساعد الذكي» و«وكلاء التحقق»،
و«تفضيلاتي ← ما سمحت به للمساعد». بعد test_foundation، بقاعدة قد تحوي بيانات سابقة."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}
HOST = urlsplit(BASE).hostname or "localhost"


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    stamp = str(int(time.time()))[-6:]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(ignore_https_errors=INSECURE, viewport={"width": 1440, "height": 900})
        req = ctx.request
        if req.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert req.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert req.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        # شائعة فيها رابط إلى موقع غير معروف للقواعد (هذا الخادم نفسه): «فتح رابط» = «اسأل»
        link = f"http://{HOST}:{urlsplit(BASE).port or 80}/public/check?e2e={stamp}"
        cid = req.post(f"{BASE}/api/claims", data={"text": f"انتشر رابط {link} يوزع 50 دينارًا على كل أسرة باسم وزارة التنمية ({stamp})"},
                       headers=H).json()["id"]
        page.goto(f"{BASE}/claims/{cid}")
        panel = page.locator("[data-plan-panel]")
        if not panel.is_visible():
            page.get_by_role("tab", name="العمل").click()
        expect(panel.get_by_role("heading", name="خطة تحقق")).to_be_visible()
        panel.get_by_role("button", name="خطة أساسية دون مساعد").click()
        active = panel.locator("[data-plan-active]")
        expect(active).to_be_visible()
        step = panel.locator("[data-plan-step]").filter(has_text="افحص الرابط").first
        expect(step).to_be_visible()
        # «عدّلها»: افتح من البرنامج بدل «دون فتح»
        step.get_by_role("button", name="عدّلها").click()
        step.locator("[data-param=mode] input[value=direct]").check()  # «طريقة الفحص» خيارات عربية لا رمز يُكتب (r6 #6)
        step.get_by_role("button", name="احفظ الخطوة").click()
        expect(step.locator("[data-step-status]")).to_have_text("مقترحة")
        step.get_by_role("button", name="نفّذ هذه الخطوة").click()
        card = page.locator("[data-permission-ask]")
        expect(card).to_be_visible()
        expect(card.get_by_text("فتح رابط من البرنامج")).to_be_visible()
        expect(card.get_by_text(HOST, exact=False).first).to_be_visible()
        expect(card.locator("[data-pa-url]")).to_contain_text(f"e2e={stamp}")  # الرابط كاملًا وطريقة فتحه (r3 #5)
        page.screenshot(path=SHOTS / "270-permission-ask.png")
        card.get_by_role("button", name="مرة واحدة").click()
        expect(card).to_have_count(0)
        expect(step.locator("[data-step-status]")).to_have_text("نُفّذت", timeout=30000)
        expect(step.locator("[data-step-result]")).to_contain_text("فحص الرابط")
        # «ارفض» في المرة الثانية: يُسأل من جديد ولا يُنفَّذ (بعد لحظة: ضغطتان متتاليتان على الزر نفسه = طلب واحد)
        page.wait_for_timeout(1000)
        step.get_by_role("button", name="أعد التنفيذ").click()  # بعد التنفيذ: «أعد التنفيذ» لا «نفّذ هذه الخطوة» (r1 #10)
        expect(card).to_be_visible()
        card.get_by_role("button", name="ارفض").click()
        expect(panel.get_by_text("رفضتَ طلب المساعد، فلم يُنفَّذ شيء.")).to_be_visible()
        # «دائمًا لهذا»: قاعدة شخصية تظهر في «تفضيلاتي»
        page.wait_for_timeout(1000)
        step.get_by_role("button", name="أعد التنفيذ").click()  # بعد التنفيذ: «أعد التنفيذ» لا «نفّذ هذه الخطوة» (r1 #10)
        card.get_by_role("button", name="دائمًا لهذا").click()
        expect(step.locator("[data-step-status]")).to_have_text("نُفّذت", timeout=30000)
        n_ev = len(req.get(f"{BASE}/api/claims/{cid}").json()["evidence"])
        step.get_by_role("button", name="اقبله دليلًا").click()
        expect(step.locator("[data-step-status]")).to_have_text("أُضيف دليلها")
        ev = req.get(f"{BASE}/api/claims/{cid}").json()["evidence"]
        assert len(ev) == n_ev + 1 and ev[-1]["data"]["suggested_by"] == "assistant" and ev[-1]["grade"] == "", ev[-1]
        other = panel.locator("[data-plan-step]").filter(has_text="اسأل مصدرًا بشريًا").first
        other.get_by_role("button", name="تخطَّها").click()
        expect(other.locator("[data-step-status]")).to_have_text("تُخطّيت")
        panel.screenshot(path=SHOTS / "271-plan-active.png")
        page.goto(f"{BASE}/me")
        page.locator("details.pref-fold").first.wait_for(timeout=30000)
        page.evaluate("() => document.querySelectorAll('details.pref-fold').forEach((d) => { d.open = true; })")  # «تفضيلاتي» مطوية (r2 P3-7)
        mine = page.locator("[data-my-assistant-rules]")
        rule = mine.locator("[data-my-rule]").filter(has_text=HOST)
        expect(rule).to_be_visible()
        rule.get_by_role("button", name="احذفها").click()
        expect(rule).to_have_count(0)

        # «الإدارة ← المساعد الذكي»: قاعدة «امنع» تُحفظ، و«جرّب» يقول أثرها
        page.goto(f"{BASE}/admin/assistant/rules")
        rules = page.locator("[data-assistant-rules]")
        expect(rules.get_by_role("heading", name="ما يُسمح للمساعد الذكي")).to_be_visible()
        before = rules.locator("[data-rule-row]").count()
        rules.get_by_role("button", name="أضف قاعدة").click()
        row = rules.locator(f"[data-rule-row='{before}']")
        # المورد بأسماء عربية: «نطاق أو نمط آخر…» يفتح خانة النمط (r6 #19)
        expect(row.get_by_label("الموقع", exact=True).locator("option", has_text="المواقع الرسمية الموثّقة")).to_have_count(1)
        row.get_by_label("الموقع", exact=True).select_option(label="نطاق أو نمط آخر…")
        row.get_by_label("النطاق أو النمط").fill("*.blocked-e2e.example")
        row.get_by_label("القاعدة").select_option("deny")
        rules.get_by_role("button", name="احفظ القواعد").click()
        expect(rules.get_by_text("حُفظت القواعد")).to_be_visible()
        rules.get_by_label("المورد للتجربة").fill("news.blocked-e2e.example")
        rules.get_by_role("button", name="ماذا يحدث؟").click()
        expect(rules.locator("[data-rule-test-result]")).to_contain_text("امنع")
        rules.screenshot(path=SHOTS / "272-assistant-rules.png")
        # نظّف القاعدة (القاعدة قد تُستعمل في تشغيل لاحق)
        cur = req.get(f"{BASE}/api/assistant/rules").json()["rules"]
        keep = [r for r in cur if r["resource"] != "*.blocked-e2e.example"]
        assert req.put(f"{BASE}/api/assistant/rules", data={"rules": keep}, headers=H).ok

        # «الإدارة ← وكلاء التحقق»: الأمثلة الأربعة متوقفة، والمحرر يعرض الأخطاء بأرقام الأسطر
        page.goto(f"{BASE}/admin/assistant/agents")
        ag = page.locator("[data-agents-admin]")
        img = ag.locator("[data-agent='وكيل الروابط والمواقع']")
        expect(img).to_be_visible()
        for n in ("وكيل الصور", "وكيل التصريحات الرسمية", "وكيل الأرقام والإحصاءات"):
            expect(ag.locator(f"[data-agent='{n}']")).to_be_visible()
        if img.get_by_role("button", name="شغّله").count():
            img.get_by_role("button", name="شغّله").click()
        expect(img.get_by_text("يعمل", exact=True)).to_be_visible()
        ag.get_by_role("button", name="وكيل جديد").click()
        ed = page.locator("[data-agent-editor]")
        src = ed.locator("[data-agent-source]")
        src.fill("---\nالاسم:\nالأدوات: أداة غير موجودة\n---\nقصير")
        expect(ed.get_by_text("صحّح قبل الحفظ")).to_be_visible()
        expect(ed.get_by_text("السطر 3", exact=False)).to_be_visible()
        expect(ed.get_by_role("button", name="احفظ الوكيل")).to_be_disabled()
        name = f"وكيل فحص {stamp}"
        src.fill(f"---\nالاسم: {name}\nالوصف: للفحص\nالنوع: رئيسي\nالخطوات: 3\nالأدوات: search_archive, link_check\nالصلاحيات:\n  fetch_url *: امنع\n---\n\nابدأ بالأرشيف ثم افحص الرابط.\n")
        expect(ed.locator("[data-agent-preview]").get_by_text(name)).to_be_visible()
        ed.screenshot(path=SHOTS / "273-agent-editor.png")
        ed.get_by_role("button", name="احفظ الوكيل").click()
        mine_ag = ag.locator(f"[data-agent='{name}']")
        expect(mine_ag).to_be_visible()
        expect(mine_ag.get_by_text("متوقف", exact=True)).to_be_visible()
        mine_ag.get_by_role("button", name="شغّله").click()
        expect(mine_ag.get_by_text("يعمل", exact=True)).to_be_visible()
        exp = req.get(f"{BASE}/api/agents/{next(a['id'] for a in req.get(f'{BASE}/api/agents').json()['agents'] if a['name'] == name)}/export")
        assert exp.ok and f"الاسم: {name}" in exp.text()

        # محركان وهميان يقترحان خطتين مختلفتين: تُعرضان جنبًا إلى جنب والصحفي يختار
        st0 = req.get(f"{BASE}/api/engines").json()["settings"]
        mk = lambda nm, out: req.post(f"{BASE}/api/engines", headers=H, data={  # noqa: E731
            "name": nm, "provider": "fake", "model": "fake", "options": {"fake_output": json.dumps(out, ensure_ascii=False)}}).json()["id"]
        a = mk(f"خطة أ {stamp}", {"steps": [{"tool": "search_archive", "title": "ابحث في الأرشيف", "why": "سياق"},
                                            {"tool": "link_check", "title": "افحص الرابط", "why": "إلى أين يصل"}]})
        b = mk(f"خطة ب {stamp}", {"steps": [{"tool": "link_check", "title": "الرابط أولًا", "why": "إلى أين يصل"},
                                            {"tool": "factcheck_archive", "title": "منصات التحقق", "why": "ليست من أدوات الوكيل فلا تُقبل"}]})
        assert req.put(f"{BASE}/api/engines/settings/current", headers=H,
                       data={"mode": "multi", "multi_engine_ids": [a, b], "default_engine_id": a, "enabled": True}).ok
        try:
            cid2 = req.post(f"{BASE}/api/claims", data={"text": f"وزارة التربية تعلن تعطيل الدوام غدًا في كل المدارس ({stamp})"}, headers=H).json()["id"]
            page.goto(f"{BASE}/claims/{cid2}")
            panel = page.locator("[data-plan-panel]")
            if not panel.is_visible():
                page.get_by_role("tab", name="العمل").click()
            panel.get_by_label("وكيل التحقق").select_option(label=name)
            panel.get_by_role("button", name="اقترح خطة تحقق").click()
            props = panel.locator("[data-plan-proposals]")
            expect(props.locator("[data-plan-differ]")).to_contain_text("القرار لك", timeout=30000)
            expect(props.locator("[data-plan-proposal='basic']")).to_be_visible()
            pa = props.locator(f"[data-plan-proposal='خطة أ {stamp}']")
            expect(pa.get_by_text("ابحث في الأرشيف")).to_be_visible()
            page.screenshot(path=SHOTS / "274-plan-proposals.png", full_page=True)
            pa.get_by_role("button", name="اعتمد هذه الخطة").click()
            expect(panel.locator("[data-plan-active]")).to_contain_text(f"خطة أ {stamp}")
            # قاعدة الوكيل «fetch_url *: امنع»: الرابط يُفحص «دون فتح»؛ الخطوة الثانية بلا رابط ← «تعذّرت»
            s2 = panel.locator("[data-plan-step='2']")
            s2.get_by_role("button", name="نفّذ هذه الخطوة").click()
            expect(s2.locator("[data-step-status]")).to_have_text("تعذّرت")
            panel.get_by_role("button", name="أغلق الخطة").click()
            expect(panel.get_by_text("خطط سابقة", exact=False)).to_be_visible()
            # الهاتف
            page.set_viewport_size({"width": 390, "height": 844})
            page.goto(f"{BASE}/claims/{cid}")
            if not page.locator("[data-plan-panel]").is_visible():
                page.get_by_role("tab", name="العمل").click()
            expect(page.locator("[data-plan-panel]")).to_be_visible()
            wide = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2")
            assert not wide, "تمرير أفقي على الهاتف"
            page.locator("[data-plan-panel]").screenshot(path=SHOTS / "275-plan-mobile.png")
            page.goto(f"{BASE}/admin/assistant/agents")
            expect(page.locator("[data-agents-admin]")).to_be_visible()
            assert not page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2"), "تمرير أفقي في وكلاء التحقق"
            page.screenshot(path=SHOTS / "276-agents-mobile.png")
        finally:
            req.put(f"{BASE}/api/engines/settings/current", headers=H,
                    data={k: st0[k] for k in ("mode", "multi_engine_ids", "default_engine_id", "merge_engine_id", "enabled") if k in st0})
            for eid in (a, b):
                req.put(f"{BASE}/api/engines/{eid}", headers=H, data={"name": f"(فحص) {eid}", "provider": "fake", "model": "fake", "enabled": False})
        audit = req.get(f"{BASE}/api/admin/audit", params={"action": "plan"}).json()
        assert any(r["action_ar"] == "اختيار «خطة تحقق»" for r in audit)
        assert not errors, errors
        browser.close()
    print("E2E agents: كل الخطوات نجحت")
    return 0


if __name__ == "__main__":
    sys.exit(main())
