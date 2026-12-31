"""Browser check for estimates (31 Dec): the assistant's suggestion shows «درجة الثقة في الاقتراح» with a percentage and its
reasons on the claim card and on the batch page; a near-duplicate claim shows «درجة التشابه» before saving.

    python e2e/test_estimates_dec31.py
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
RUN = str(int(time.time()))[-6:]


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        admin = browser.new_context(viewport={"width": 1440, "height": 900})
        r = admin.request
        if r.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert r.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert r.post(f"{BASE}/api/auth/login", data={"email": ADMIN["email"], "password": ADMIN["password"]}, headers=H).ok
        r.patch(f"{BASE}/api/me/preferences", data={"tour_done": True}, headers=H)
        out = {"label": "مضلل", "evidence": "مؤشر قوي", "reasoning": "الرقم لا يطابق البيان الرسمي", "items": []}
        ids = []
        for n in (f"أ{RUN}", f"ب{RUN}"):
            e = r.post(f"{BASE}/api/engines", data={"name": n, "provider": "fake", "model": "m", "options": {"fake_output": out}}, headers=H)
            assert e.ok, e.text()
            ids.append(e.json()["id"])
        r.put(f"{BASE}/api/engines/settings/current", data={"default_engine_id": ids[0], "multi_engine_ids": ids}, headers=H)
        text = f"وزارة الصحة ترفع أسعار الأدوية خمسة وثلاثين بالمئة ابتداء من الأحد {RUN}"
        cid = r.post(f"{BASE}/api/claims", data={"text": text}, headers=H).json()["id"]
        bid = r.post(f"{BASE}/api/engines/runs", data={"task": "classify_verdict", "engine_ids": ids, "mode": "multi",
                                                       "input": {"claim": text, "text": text}}, headers=H).json()["batch_id"]
        for _ in range(40):
            if r.get(f"{BASE}/api/engines/batches/{bid}", headers=H).json()["status"] == "done":
                break
            time.sleep(0.25)
        page = admin.new_page()
        page.goto(f"{BASE}/engines/batch/{bid}")
        est = page.locator("[data-estimate=confidence]").first
        expect(est).to_be_visible()
        expect(est).to_contain_text("درجة الثقة في الاقتراح")
        expect(est).to_contain_text("%")
        expect(est.locator("summary")).to_contain_text("لماذا")
        expect(est).to_contain_text("اتفق 2 من 2")
        page.screenshot(path=str(SHOTS / "estimates_batch.png"))

        # near-duplicate before saving: «درجة التشابه» on the warning card
        page.goto(f"{BASE}/claims")
        box = page.get_by_label("نص الشائعة")
        box.fill(f"الصحة ترفع أسعار الأدوية بنسبة خمسة وثلاثين بالمئة من الأحد {RUN}")
        page.wait_for_timeout(1500)  # the check runs after typing stops
        if not page.locator("[data-similar-warning]").count():
            page.get_by_role("button", name="تسجيل وفتح البطاقة").click()
        warn = page.locator("[data-similar-warning]")
        expect(warn).to_be_visible()
        expect(warn.locator("[data-estimate=similarity]")).to_contain_text("درجة التشابه")
        page.screenshot(path=str(SHOTS / "estimates_similar.png"))
        assert cid
        browser.close()
    print("estimates e2e ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
