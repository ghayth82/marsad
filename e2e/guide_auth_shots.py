"""Screens before sign-in for the guide: first run (create the admin), accept an invitation, sign in.

Run against a fresh server with an EMPTY database, after the main capture, with the same output folder:
    MARSAD_E2E_URL=http://127.0.0.1:8000 MARSAD_GUIDE_OUT=/tmp/gshots python e2e/guide_auth_shots.py
It adds pictures for lessons 1.4 and 1.5 to capture.json.
"""
import json
import sys

from playwright.sync_api import sync_playwright

import guide_capture as G

FIRST_RUN = ("01-04", "أول تشغيل: إنشاء حساب المدير", [("1", None), ("2", "الاسم"), ("3", "كلمة المرور (10 أحرف على الأقل)"), ("5", "إنشاء حساب المدير"), ("6", "تنقل من جهاز سابق؟ افتح ملف النقل")])
INVITE = ("01-05", "قبول الدعوة وتسجيل الدخول", [("1", None), ("2", "اسمك الكامل (يراه زملاؤك)"), ("3", "كلمة المرور (10 أحرف على الأقل)"), ("4", "متابعة")])
LOGIN = ("01-05", [("5", "دخول")])


def shots(page, key, title, steps, rec):
    for n, label in steps:
        img = f"{key}-{n}.jpg"
        if label is None:
            G.shoot_plain(page, G.OUT / img)
            rec.append({"n": n, "image": img, "controls": [], "plain": True})
            continue
        el = G.find(page, label)
        if el is None:
            print(title, n, "not found:", label)
            continue
        G.shoot(page, el, n, G.OUT / img)
        rec.append({"n": n, "image": img, "controls": [label], "label": label})


def main() -> int:
    recs = {}
    with sync_playwright() as p:
        b = p.chromium.launch()
        c = b.new_context(viewport=G.VIEW, locale="ar")
        pg = c.new_page()
        pg.goto(G.BASE + "/")
        G.settle(pg)
        recs["01-04"] = []
        shots(pg, *FIRST_RUN, recs["01-04"])
        r = c.request
        assert r.post(f"{G.BASE}/api/setup", data=G.ADMIN, headers=G.H).ok
        resp = r.post(f"{G.BASE}/api/admin/users", data={"email": "ghayth.journalist@guide.invalid", "full_name": "غيث — صحفي (تجريبي)",
                                                         "roles": [{"key": "researcher"}]}, headers=G.H)
        token = resp.json()["invite_token"]
        c2 = b.new_context(viewport=G.VIEW, locale="ar")
        p2 = c2.new_page()
        p2.goto(f"{G.BASE}/invite?token={token}")
        G.settle(p2)
        recs["01-05"] = []
        shots(p2, INVITE[0], INVITE[1], INVITE[2], recs["01-05"])
        c3 = b.new_context(viewport=G.VIEW, locale="ar")
        p3 = c3.new_page()
        p3.goto(G.BASE + "/")
        G.settle(p3)
        shots(p3, "01-05", INVITE[1], LOGIN[1], recs["01-05"])
        b.close()
    path = G.OUT / "capture.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for rec in data:
        if rec["key"] in recs:
            got = {s["n"]: s for s in recs[rec["key"]]}
            rec["steps"] = [got[s["n"]] if s["n"] in got else {**s, "image": None, "plain": False} for s in rec["steps"]]
            print(rec["key"], sum(1 for s in rec["steps"] if s["image"]), "/", len(rec["steps"]))
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
