"""الإعداد الأول وجاهزية غرفة الأخبار، ونمط الواجهة الافتراضي، ولوحة الحصة وكشف الحل، وصفحة «غير متاحة» للجمهور (24 ديسمبر، الدفعة الثانية)."""

from tests.conftest import invite_user


def test_public_pages_unavailable_are_html_not_json(admin, make_client):
    anon = make_client()
    for url in ("/public/bulletins", "/public/bulletins/99", "/public/corrections", "/public/bulletins/99/share/whatsapp"):
        r = anon.get(url, follow_redirects=False)
        assert r.status_code == 404, url
        assert r.headers["content-type"].startswith("text/html"), url
        assert "هذه الصفحة غير متاحة الآن" in r.text and '"detail"' not in r.text
        assert "default-src 'none'" in r.headers.get("content-security-policy", "")


def test_readiness_checks_and_fix_links(admin, make_client):
    r = admin.get("/api/onboarding/readiness")
    assert r.status_code == 200
    d = r.json()
    keys = {c["key"] for c in d["checks"]}
    assert {"newsroom", "backup_offdisk", "backup_tested", "passphrase_saved", "approvers", "two_step", "transparency",
            "worker", "disk", "sources"} <= keys
    assert d["wizard_open"] is True and d["total"] == len(d["checks"])
    by = {c["key"]: c for c in d["checks"]}
    assert not by["newsroom"]["ok"] and not by["sources"]["ok"] and not by["approvers"]["ok"]
    assert all(c["fix"].startswith("/") for c in d["checks"])
    # «أعمل وحدي» يكمل فحص الاعتماد، و«حفظتها خارج الجهاز» يكمل العبارة
    assert admin.post("/api/onboarding/ack", json={"key": "solo"}).status_code == 200
    assert admin.post("/api/onboarding/ack", json={"key": "passphrase_saved"}).status_code == 200
    assert admin.post("/api/onboarding/ack", json={"key": "drop_tables"}).status_code == 422
    by = {c["key"]: c for c in admin.get("/api/onboarding/readiness").json()["checks"]}
    assert by["approvers"]["ok"] and "اعتماد ذاتي" in by["approvers"]["detail"] and by["passphrase_saved"]["ok"]
    admin.post("/api/onboarding/ack", json={"key": "wizard_done"})
    assert admin.get("/api/onboarding/readiness").json()["wizard_open"] is False
    # غير المدير لا يرى الجاهزية
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.get("/api/onboarding/readiness").status_code == 403
    assert j.post("/api/onboarding/ack", json={"key": "solo"}).status_code == 403


def test_newsroom_name_feeds_branding_and_blocks_reserved_names(admin):
    assert admin.post("/api/onboarding/newsroom", json={"name": "جامعة مؤتة", "url": ""}).status_code == 422
    assert admin.post("/api/onboarding/newsroom", json={"name": "غرفة أخبار الشمال", "url": "ftp://x"}).status_code == 422
    r = admin.post("/api/onboarding/newsroom", json={"name": "غرفة أخبار الشمال", "url": "https://north.example"})
    assert r.status_code == 200
    by = {c["key"]: c for c in admin.get("/api/onboarding/readiness").json()["checks"]}
    assert by["newsroom"]["ok"] and "غرفة أخبار الشمال" in by["newsroom"]["detail"]
    assert admin.get("/api/claims/claimreview-author").json()["name"] == "غرفة أخبار الشمال"
    rows = admin.get("/api/admin/audit").json()
    items = rows["items"] if isinstance(rows, dict) else rows
    assert any(x.get("action") == "onboarding.newsroom" for x in items)


def test_default_pattern_applies_until_user_chooses(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.get("/api/me").json()["preferences"]["pattern"] == "c"
    assert j.put("/api/admin/ui-default", json={"pattern": "b"}).status_code == 403
    assert admin.put("/api/admin/ui-default", json={"pattern": "x"}).status_code == 422
    assert admin.put("/api/admin/ui-default", json={"pattern": "b"}).status_code == 200
    assert j.get("/api/ui-default").json()["pattern"] == "b"
    assert j.get("/api/me").json()["preferences"]["pattern"] == "b"
    # من اختار نمطه يبقى عليه
    assert j.patch("/api/me/preferences", json={"pattern": "a"}).status_code == 200
    admin.put("/api/admin/ui-default", json={"pattern": "c"})
    assert j.get("/api/me").json()["preferences"]["pattern"] == "a"
    # «واجهة كبيرة وبسيطة» و«أفضّل الخطوات المرقّمة» تُحفظان
    r = j.patch("/api/me/preferences", json={"appearance": {"big": True, "easy": True, "contrast": True}, "font_scale": 1.3, "guided": True})
    assert r.status_code == 200, r.text
    p = j.get("/api/me").json()["preferences"]
    assert p["appearance"]["big"] and p["guided"] and p["font_scale"] == 1.3


def _class_with_student(admin, make_client):
    t, _ = invite_user(admin, make_client, "teacher@example.com", ["teacher"])
    c = t.post("/api/classroom/classes", json={"name": "صف الحصة"}).json()
    st, _ = invite_user(admin, make_client, "s1@example.com", ["trainee"])
    st2, _ = invite_user(admin, make_client, "s2@example.com", ["trainee"])
    for s in (st, st2):
        assert s.post("/api/classroom/join", json={"code": c["join_code"]}).json()["my_role"] == "student"
    ids = [r["id"] for r in t.get("/api/classroom/exercises").json() if r["published"]][:1]
    a = t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "تمرين الحصة", "exercise_ids": ids}).json()
    t.post(f"/api/classroom/assignments/{a['id']}/publish")
    return t, st, st2, c, a, ids


def test_class_board_counts_without_names_per_verdict(admin, make_client):
    t, st, st2, c, a, ids = _class_with_student(admin, make_client)
    b = t.get(f"/api/classroom/classes/{c['id']}/board").json()
    assert b["students"] == 2 and len(b["joined"]) == 2 and b["assignment"]["id"] == a["id"]
    assert b["assignment"]["answers"] == 0 and len(b["assignment"]["waiting"]) == 2
    st.post(f"/api/classroom/assignments/{a['id']}/answers", json={"exercise_id": ids[0], "label": "مضلل", "grade": "مؤشر قوي", "reasoning": "نسخة أقدم"})
    b = t.get(f"/api/classroom/classes/{c['id']}/board").json()["assignment"]
    assert b["labels"] == {"مضلل": 1} and len(b["submitted"]) == 1 and len(b["waiting"]) == 1
    assert st.get(f"/api/classroom/classes/{c['id']}/board").status_code == 403  # للمدرّس وحده


def test_reveal_solution_for_submitters_and_locks_their_answer(admin, make_client):
    t, st, st2, c, a, ids = _class_with_student(admin, make_client)
    st.post(f"/api/classroom/assignments/{a['id']}/answers", json={"exercise_id": ids[0], "label": "مضلل", "grade": "مؤشر قوي", "reasoning": "نسخة أقدم"})
    assert st.post(f"/api/classroom/assignments/{a['id']}/solution", json={"reveal": True}).status_code == 403
    assert t.post(f"/api/classroom/assignments/{a['id']}/solution", json={"reveal": True}).status_code == 200
    mine = st.get(f"/api/classroom/assignments/{a['id']}").json()["exercises"][0]
    assert mine.get("answer")  # من سلّم يرى الحل
    other = st2.get(f"/api/classroom/assignments/{a['id']}").json()["exercises"][0]
    assert not other.get("answer")  # من لم يسلّم لا يراه قبل التسليم
    again = st.post(f"/api/classroom/assignments/{a['id']}/answers", json={"exercise_id": ids[0], "label": "مفبرك", "grade": "قاطع", "reasoning": "x"})
    assert again.status_code == 422 and "كشف المدرّس" in again.json()["detail"]
    assert t.get(f"/api/classroom/classes/{c['id']}/board").json()["assignment"]["solution_shown"] is True


def test_observer_knows_role_and_invite_wording_neutral(admin, make_client):
    t, _ = invite_user(admin, make_client, "teacher@example.com", ["teacher"])
    c = t.post("/api/classroom/classes", json={"name": "صف المراقب"}).json()
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist", "trainee"])
    r = j.post("/api/classroom/join", json={"code": c["join_code"]}).json()
    assert r["my_role"] == "observer" and r["my_role_ar"] == "مراقب"
    assert j.get(f"/api/classroom/classes/{c['id']}").json()["my_role"] == "observer"
    s, _ = invite_user(admin, make_client, "s9@example.com", ["trainee"])
    t.post(f"/api/classroom/classes/{c['id']}/invite", json={"email": "s9@example.com"})
    notes = s.get("/api/me/notifications").json()
    items = notes["items"] if isinstance(notes, dict) else notes
    assert any(n["text"].startswith("دعوة من ") for n in items) and not any("دعاك" in n["text"] for n in items)


def test_engine_edit_keeps_options_when_not_sent(admin):
    r = admin.post("/api/engines", json={"name": "تجريبي", "provider": "fake", "model": "m", "enabled": True, "options": {"x": 1}})
    assert r.status_code == 200, r.text
    eid = r.json()["id"]
    assert admin.put(f"/api/engines/{eid}", json={"name": "تجريبي 2", "provider": "fake", "model": "m", "enabled": True}).status_code == 200
    e = next(x for x in admin.get("/api/engines").json()["engines"] if x["id"] == eid)
    assert e["options"] == {"x": 1} and e["name"] == "تجريبي 2"


def test_reasoning_paraphrase_gets_credit_but_keyword_salad_does_not():
    from marsad.reports import training as t

    kp = ["نسخة أقدم من الصورة|نسخة أقدم|قبل أربع سنوات|منشورة من قبل|في الأرشيف", "نشرة الأرصاد تنفي المطر|الأرصاد|لا أمطار|لم تمطر",
          "غياب البيانات الوصفية لا يكفي|البيانات الوصفية|بيانات الصورة"]
    share, hit, note = t.reasoning_score("الصورة أقدم بأربع سنوات، ونشرة الأرصاد تنفي الأمطار.", kp)
    assert note == "" and len(hit) == 2 and round(share, 2) == 0.67
    assert t.reasoning_score("نسخة أقدم نشرة الأرصاد تنفي المطر غياب البيانات الوصفية", kp)[0] == 0.0


def test_weekly_challenge_exercise_not_solvable_in_practice_before_challenge(admin, make_client):
    t, _ = invite_user(admin, make_client, "teacher@example.com", ["teacher"])
    c = t.post("/api/classroom/classes", json={"name": "صف التحدي"}).json()
    st, _ = invite_user(admin, make_client, "s1@example.com", ["trainee"])
    st.post("/api/classroom/join", json={"code": c["join_code"]})
    rows = t.get("/api/classroom/exercises").json()
    eid = next(r["id"] for r in rows if r["published"] and r.get("scope") == "open")
    assert t.post(f"/api/classroom/classes/{c['id']}/challenge", json={"exercise_id": eid}).status_code == 200
    r = st.post(f"/api/training/{eid}/submit", json={"label": "مضلل", "grade": "قاطع", "reasoning": ""})
    assert r.status_code == 422 and "تحدي الأسبوع" in r.json()["detail"]
    other = next(r["id"] for r in rows if r["published"] and r.get("scope") == "open" and r["id"] != eid)
    assert st.post(f"/api/training/{other}/submit", json={"label": "مضلل", "grade": "قاطع", "reasoning": ""}).status_code == 200


def test_my_day_leaves_out_logins(admin, make_client):
    from tests.conftest import ADMIN

    for _ in range(2):
        c = make_client()
        assert c.post("/api/auth/login", json={"email": ADMIN["email"], "password": ADMIN["password"]}).status_code == 200
    d = admin.get("/api/me/day").json()
    labels = [x["label"] for g in d["groups"] for x in g["items"]]
    assert "دخول" not in labels
