"""الصفوف الدراسية والواجبات والدرجات، والبيئة التجريبية ونسخ الحالات مُجهّلة، والدروس التفاعلية والتحدي والشهادة."""

from datetime import datetime, timedelta, timezone

import io

from openpyxl import load_workbook

from tests.conftest import invite_user


def _teacher(admin, make_client):
    return invite_user(admin, make_client, "teacher@example.com", ["teacher"])


def _class(t, name="صف التحقق 1"):
    r = t.post("/api/classroom/classes", json={"name": name})
    assert r.status_code == 200, r.text
    return r.json()


def _exercise_ids(t):
    rows = t.get("/api/classroom/exercises").json()
    assert len(rows) >= 3  # التمارين الأولى تُزرع
    return [r["id"] for r in rows if r["published"]][:2]


def test_teacher_role_class_join_and_permissions(admin, make_client):
    t, _ = _teacher(admin, make_client)
    roles = {r["key"]: r for r in admin.get("/api/admin/roles").json()}
    assert "teacher" in roles
    c = _class(t)
    assert len(c["join_code"]) == 6
    st, sid = invite_user(admin, make_client, "s1@example.com", ["trainee"])
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    # الصحفي دون تدريب لا ينضم؛ الرمز الخطأ برسالة؛ الرمز بأحرف صغيرة ومسافات يُقبل
    assert j.post("/api/classroom/join", json={"code": c["join_code"]}).status_code == 403
    assert st.post("/api/classroom/join", json={"code": "ZZZZZZ"}).status_code == 422
    code = c["join_code"].lower()
    r = st.post("/api/classroom/join", json={"code": f" {code[:3]} {code[3:]} "})
    assert r.status_code == 200 and "join_code" not in r.json()  # الطالب لا يرى الرمز
    assert st.post("/api/classroom/join", json={"code": code}).status_code == 200  # مرتين لا يكرر
    d = t.get(f"/api/classroom/classes/{c['id']}").json()
    assert [m["user_id"] for m in d["members"]] == [sid]
    # الطالب لا يرى قائمة الطلاب ولا يدير الصف
    sd = st.get(f"/api/classroom/classes/{c['id']}").json()
    assert "members" not in sd and sd["students"] == 1
    assert st.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "x", "exercise_ids": [1]}).status_code == 403
    assert st.post("/api/classroom/classes", json={"name": "صفي"}).status_code == 403
    # مدرّس آخر لا يرى صف غيره
    t2, _ = invite_user(admin, make_client, "t2@example.com", ["teacher"])
    assert t2.get(f"/api/classroom/classes/{c['id']}").status_code == 403
    # تغيير الرمز يبطل القديم
    new = t.post(f"/api/classroom/classes/{c['id']}/code").json()["join_code"]
    assert new != c["join_code"]
    s2, _ = invite_user(admin, make_client, "s2@example.com", ["trainee"])
    assert s2.post("/api/classroom/join", json={"code": c["join_code"]}).status_code == 422


def test_invite_by_email_creates_trainee_only(admin, make_client):
    t, _ = _teacher(admin, make_client)
    c = _class(t)
    r = t.post(f"/api/classroom/classes/{c['id']}/invite", json={"email": "new@example.com", "full_name": "سلمى"})
    assert r.status_code == 200 and r.json()["status"] == "invited" and r.json()["invite_token"]
    users = {u["email"]: u for u in admin.get("/api/admin/users").json()}
    assert [x["key"] for x in users["new@example.com"]["roles"]] == ["trainee"]
    s = make_client()
    assert s.post("/api/invite/accept", json={"token": r.json()["invite_token"], "password": "student-pass-1"}).status_code == 200
    assert [x["id"] for x in s.get("/api/classroom/classes").json()["enrolled"]] == [c["id"]]
    invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert t.post(f"/api/classroom/classes/{c['id']}/invite", json={"email": "j@example.com"}).status_code == 409
    assert t.post(f"/api/classroom/classes/{c['id']}/invite", json={"email": "bad"}).status_code == 422
    assert any(a["action"] == "class.invite" for a in admin.get("/api/admin/audit").json())


def test_assignment_grading_gradebook_and_notifications(admin, make_client):
    t, _ = _teacher(admin, make_client)
    c = _class(t)
    st, sid = invite_user(admin, make_client, "s1@example.com", ["trainee"])
    st2, sid2 = invite_user(admin, make_client, "s2@example.com", ["trainee"])
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    for s in (st, st2):
        s.post("/api/classroom/join", json={"code": c["join_code"]})
    ids = _exercise_ids(t)
    # المعايير قابلة للتعديل، وتُرفض غير الصالحة
    bad = t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "و1", "exercise_ids": ids,
                                                                         "rubric": [{"name": "", "max": 10}]})
    assert bad.status_code == 422
    rubric = [{"name": "صحة الحكم", "max": 50, "auto": "verdict"}, {"name": "التعليل", "max": 30}, {"name": "المصادر", "max": 20}]
    due = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    a = t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "الواجب الأول", "exercise_ids": ids, "rubric": rubric,
                                                                       "due_at": due}).json()
    assert [r["key"] for r in a["rubric"]] == ["verdict", "c2", "c3"] and a["rubric_total"] == 100
    # غير المنشور لا يراه الطالب
    assert st.get(f"/api/classroom/assignments/{a['id']}").status_code == 404
    assert t.post(f"/api/classroom/assignments/{a['id']}/publish").json()["notified"] == 2
    notes = st.get("/api/me/notifications").json()
    items = notes["items"] if isinstance(notes, dict) else notes
    assert any("الواجب الأول" in n["text"] and n["link"] == f"/training/assignments/{a['id']}" for n in items)
    jn = j.get("/api/me/notifications").json()
    assert not any("الواجب" in n["text"] for n in (jn["items"] if isinstance(jn, dict) else jn))  # الصحفي لا يرى تنبيهات الصفوف

    view = st.get(f"/api/classroom/assignments/{a['id']}").json()
    assert all("answer" not in e for e in view["exercises"])  # لا حل نموذجي قبل التسليم
    # إجابة صحيحة الحكم للأول، وخطأ للثاني
    correct = t.get(f"/api/classroom/exercises/{ids[0]}").json()["answer"]
    assert st.post(f"/api/classroom/assignments/{a['id']}/answers", json={"exercise_id": ids[0], "label": "x", "grade": "قاطع"}).status_code == 422
    r = st.post(f"/api/classroom/assignments/{a['id']}/answers", json={"exercise_id": ids[0], "label": correct["label"], "grade": correct["grade"],
                                                                       "reasoning": "وجدت نسخة أقدم في الأرشيف"})
    assert r.status_code == 200 and "scores" not in r.json()  # الدرجة بعد التصحيح فقط
    other = next(lb for lb in view["labels"] if lb != t.get(f"/api/classroom/exercises/{ids[1]}").json()["answer"]["label"])
    st.post(f"/api/classroom/assignments/{a['id']}/answers", json={"exercise_id": ids[1], "label": other, "grade": "لا يكفي", "reasoning": "لا أعرف"})
    assert st2.get(f"/api/classroom/assignments/{a['id']}/answers").status_code == 403  # الطالب لا يرى إجابات غيره

    ans = t.get(f"/api/classroom/assignments/{a['id']}/answers").json()
    rows = [x for x in ans["answers"] if x["user_id"] == sid]
    first = next(x for x in rows if x["exercise_id"] == ids[0])
    second = next(x for x in rows if x["exercise_id"] == ids[1])
    assert first["scores"]["verdict"] == 50 and second["scores"]["verdict"] == 0  # التصحيح الآلي للحكم
    # التصحيح اليدوي: درجة لكل معيار يدوي، وتعليق
    assert t.post(f"/api/classroom/answers/{first['id']}/grade", json={"scores": {"c2": 40}, "comment": ""}).status_code == 422  # فوق الحد
    assert t.post(f"/api/classroom/answers/{first['id']}/grade", json={"scores": {"c2": 25}, "comment": ""}).status_code == 422  # معيار ناقص
    g = t.post(f"/api/classroom/answers/{first['id']}/grade", json={"scores": {"c2": 25, "c3": 15}, "comment": "تعليل جيد"}).json()
    assert g["total"] == 90 and g["assignment_done"] is False
    mid = st.get("/api/classroom/my-grades").json()[0]["assignments"][0]
    assert mid["status"] == "pending" and mid["percent"] is None
    g2 = t.post(f"/api/classroom/answers/{second['id']}/grade", json={"scores": {"c2": 10, "c3": 5}, "comment": "راجع المصادر"}).json()
    assert g2["assignment_done"] is True
    notes = st.get("/api/me/notifications").json()
    assert any("صُحّح واجبك" in n["text"] for n in (notes["items"] if isinstance(notes, dict) else notes))
    # المصحّح لا يُعدَّل، والطالب يرى درجته وتعليقه والحل النموذجي
    assert st.post(f"/api/classroom/assignments/{a['id']}/answers", json={"exercise_id": ids[0], "label": correct["label"],
                                                                          "grade": correct["grade"]}).status_code == 422
    view = st.get(f"/api/classroom/assignments/{a['id']}").json()
    assert view["exercises"][0]["mine"]["total"] == 90 and view["exercises"][0]["answer"]["label"] == correct["label"]
    mine = st.get("/api/classroom/my-grades").json()
    assert mine[0]["assignments"][0]["percent"] == 52.5 and "راجع المصادر" in mine[0]["assignments"][0]["comments"]
    # جدول الدرجات للمدرّس وحده، وتصدير Excel
    assert st.get(f"/api/classroom/classes/{c['id']}/gradebook").status_code == 403
    gb = t.get(f"/api/classroom/classes/{c['id']}/gradebook").json()
    by = {r["user_id"]: r for r in gb["rows"]}
    assert by[sid]["average"] == 52.5 and by[sid2]["cells"][str(a["id"])]["status"] == "missing"
    x = t.get(f"/api/classroom/classes/{c['id']}/gradebook/export", params={"fmt": "xlsx"})
    assert x.status_code == 200 and "spreadsheetml" in x.headers["content-type"]
    ws = load_workbook(io.BytesIO(x.content)).active
    values = [[c.value for c in row] for row in ws.iter_rows()]
    assert any("الواجب الأول (من 100)" in [str(v) for v in r] for r in values)
    assert any(52.5 in r for r in values) and any("لم يسلّم" in r for r in values)
    # تعديل المعايير بعد التصحيح: الآلي يُعاد، والمعيار اليدوي الجديد يعيد الإجابة إلى «بانتظار التصحيح»
    r = t.put(f"/api/classroom/assignments/{a['id']}", json={"title": "الواجب الأول", "exercise_ids": ids, "due_at": due,
                                                            "rubric": rubric + [{"name": "اللغة", "max": 10}]})
    assert r.status_code == 200
    assert st.get("/api/classroom/my-grades").json()[0]["assignments"][0]["status"] == "pending"


def test_late_submission_flag(admin, make_client):
    t, _ = _teacher(admin, make_client)
    c = _class(t)
    st, _ = invite_user(admin, make_client, "s1@example.com", ["trainee"])
    st.post("/api/classroom/join", json={"code": c["join_code"]})
    ids = _exercise_ids(t)
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    a = t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "متأخر", "exercise_ids": ids[:1], "due_at": past}).json()
    t.post(f"/api/classroom/assignments/{a['id']}/publish")
    r = st.post(f"/api/classroom/assignments/{a['id']}/answers", json={"exercise_id": ids[0], "label": "مضلل", "grade": "قاطع"})
    assert r.status_code == 200 and r.json()["late"] is True
    # بعد الموعد لا تُعدَّل الإجابة (الحل النموذجي يظهر بعد الموعد)
    assert st.post(f"/api/classroom/assignments/{a['id']}/answers", json={"exercise_id": ids[0], "label": "صحيح", "grade": "قاطع"}).status_code == 422
    gb = t.get(f"/api/classroom/classes/{c['id']}/gradebook").json()
    assert gb["rows"][0]["cells"][str(a["id"])]["late"] is True


def _approved_claim(admin, make_client):
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    text = ("قال وزير الطاقة صالح الخرابشة إن الكهرباء ستنقطع أسبوعًا، للاستفسار 0791234567 أو ahmad@example.com "
            "وتابعوا @energy_news على https://example.com/post/1")
    cid = admin.post("/api/claims", json={"text": text, "speaker": "صالح الخرابشة"}).json()["id"]
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "check", "title": "بيان شركة الكهرباء الوطنية ينفي الانقطاع",
                                                   "grade": "قاطع", "is_conclusive": True, "note": "اتصلنا بالخرابشة فنفى"})
    admin.post(f"/api/claims/{cid}/verdict", json={"label": "مفبرك", "evidence_grade": "قاطع",
                                                   "explanation": "لم يقل الخرابشة ذلك، وبيان شركة الكهرباء الوطنية نفاه."})
    return ed, cid


def test_copy_to_training_anonymizes_and_needs_review(admin, make_client):
    ed, cid = _approved_claim(admin, make_client)
    t, _ = _teacher(admin, make_client)
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    st, _ = invite_user(admin, make_client, "s1@example.com", ["trainee"])
    assert ed.post(f"/api/claims/{cid}/to-training").status_code == 422  # قبل الاعتماد
    assert j.post(f"/api/claims/{cid}/to-training").status_code == 403  # الصحفي لا ينسخ
    assert ed.post(f"/api/claims/{cid}/approve", json={}).status_code == 200
    r = ed.post(f"/api/claims/{cid}/to-training")
    assert r.status_code == 200, r.text
    eid = r.json()["id"]
    assert r.json()["can_review"] is False and "رقم هاتف" in r.json()["anonymized"]
    assert ed.post(f"/api/claims/{cid}/to-training").status_code == 422  # مرة واحدة
    e = t.get(f"/api/classroom/exercises/{eid}").json()
    blob = e["material"]["text"] + e["answer"]["explanation"] + e["title"]
    for secret in ("الخرابشة", "صالح", "0791234567", "ahmad@example.com", "@energy_news", "example.com"):
        assert secret not in blob, secret
    assert "«الشخص (أ)»" in blob and "[رقم هاتف محذوف]" in blob
    assert e["answer"]["label"] == "مفبرك" and e["answer"]["grade"] == "قاطع"  # الحل النموذجي من الحكم المعتمد
    assert e["published"] is False and e["from_case"] and not e["reviewed"]
    # المدرّس يُنبَّه شخصيًا، والصحفي لا
    tn = t.get("/api/me/notifications").json()
    assert any("تنتظر مراجعتك" in n["text"] for n in (tn["items"] if isinstance(tn, dict) else tn))
    jn = j.get("/api/me/notifications").json()
    assert not any("التدريب" in n["text"] for n in (jn["items"] if isinstance(jn, dict) else jn))
    # المسودة لا تظهر للطالب ولا تدخل واجبًا قبل المراجعة
    assert st.get(f"/api/training/{eid}").status_code == 404
    c = _class(t)
    assert t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "و", "exercise_ids": [eid]}).status_code == 422
    assert t.get("/api/classroom/overview").json()["drafts"] == 1
    # المراجعة والنشر للصفوف فقط
    body = {"title": "حالة انقطاع الكهرباء", "level": "متوسط", "instructions": e["instructions"], "text": e["material"]["text"],
            "answer": e["answer"], "scope": "class", "published": True}
    assert t.put(f"/api/classroom/exercises/{eid}", json=body).json()["reviewed"] is True
    assert t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "و", "exercise_ids": [eid]}).status_code == 200
    # نطاق الصف: لا يظهر في قائمة التمارين العامة للطالب
    assert eid not in [x["id"] for x in st.get("/api/training").json()]
    assert st.get(f"/api/training/{eid}").status_code == 404
    assert any(a["action"] == "training.copy" for a in admin.get("/api/admin/audit").json())


def test_sandbox_stays_out_of_real_data(admin, make_client):
    """التمارين لا تظهر في البحث العام ولا قائمة الادّعاءات ولا الإحصاءات."""
    ed, cid = _approved_claim(admin, make_client)
    ed.post(f"/api/claims/{cid}/approve", json={})
    t, _ = _teacher(admin, make_client)
    eid = ed.post(f"/api/claims/{cid}/to-training").json()["id"]
    e = t.get(f"/api/classroom/exercises/{eid}").json()
    t.put(f"/api/classroom/exercises/{eid}", json={"title": "تمرين صندوق الرمل الفريد", "level": "متوسط", "instructions": "",
                                                    "text": "نص تدريبي فريد جدا عن قمر صناعي برتقالي", "answer": e["answer"],
                                                    "scope": "open", "published": True})
    claims_before = len(admin.get("/api/claims").json())
    res = admin.get("/api/search/all", params={"q": "برتقالي"}).json()
    assert all(g.get("items") == [] or not any("برتقالي" in str(i) for i in g.get("items", [])) for g in res["groups"])
    assert not any("برتقالي" in c["text"] for c in admin.get("/api/claims", params={"q": "برتقالي"}).json())
    assert len(admin.get("/api/claims").json()) == claims_before
    stats = admin.get("/api/rumors/stats")
    assert "برتقالي" not in stats.text


def test_lessons_instant_feedback_progress_and_certificate(admin, make_client):
    st, _ = invite_user(admin, make_client, "s1@example.com", ["trainee"])
    ls = st.get("/api/classroom/lessons").json()
    assert [x["key"] for x in ls] == ["sift", "lateral", "images", "numbers", "quotes", "deepfakes"]
    assert st.get("/api/classroom/certificate").status_code == 422  # لا شهادة قبل أي درس
    d = st.get("/api/classroom/lessons/sift").json()
    assert d["explain"] and d["example"]["steps"] and all("answer" not in q and "why" not in q for q in d["practice"])
    from marsad.classroom import lessons

    full = lessons.get("sift")
    assert {q["answer"] for d2 in lessons.all_lessons() for q in d2["practice"]} != {1}  # الخيار الصحيح ليس في موضع واحد دائمًا
    for i, q in enumerate(full["practice"]):
        wrong = (q["answer"] + 1) % len(q["choices"])
        r = st.post("/api/classroom/lessons/sift/check", json={"question": i, "choice": wrong}).json()
        assert r["correct"] is False and r["why"] and r["answer"] == q["answer"]
        r = st.post("/api/classroom/lessons/sift/check", json={"question": i, "choice": q["answer"]}).json()
        assert r["correct"] is True
    assert r["completed"] is True
    assert st.post("/api/classroom/lessons/sift/check", json={"question": 99, "choice": 0}).status_code == 404
    assert st.get("/api/classroom/lessons/nope").status_code == 404
    row = next(x for x in st.get("/api/classroom/lessons").json() if x["key"] == "sift")
    assert row["completed_at"] and row["first_try"] == 0 and row["solved"] == row["total"]
    html = st.get("/api/classroom/certificate").text
    assert "شهادة إتمام" in html and "s1" in html and "منهج SIFT" in html and "مرصد التحقق" in html
    for banned in ("مؤتة", "مؤته", "معهد الإعلام", "Mutah", "Jordan Media"):
        assert banned not in html
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.get("/api/classroom/lessons").status_code == 403


def test_lesson_files_are_valid():
    from marsad.classroom import lessons

    lessons._load.cache_clear()
    for d in lessons.all_lessons():
        assert d["title"] and d["explain"] and d["steps"] and d["example"]["result"]
        for q in d["practice"]:
            lens = [len(c) for c in q["choices"]]
            assert len(q["choices"]) == 4 and max(lens) - min(lens) <= 12, (d["key"], q["q"])


def test_weekly_challenge_and_leaderboard(admin, make_client):
    t, _ = _teacher(admin, make_client)
    c = _class(t)
    st, _ = invite_user(admin, make_client, "s1@example.com", ["trainee"])
    st2, _ = invite_user(admin, make_client, "s2@example.com", ["trainee"])
    outsider, _ = invite_user(admin, make_client, "s3@example.com", ["trainee"])
    for s in (st, st2):
        s.post("/api/classroom/join", json={"code": c["join_code"]})
    ids = _exercise_ids(t)
    ch = st.get(f"/api/classroom/classes/{c['id']}/challenge").json()
    assert ch["challenge"] and "answer" not in ch["challenge"]  # عشوائي من البيئة التجريبية، دون الحل
    assert outsider.get(f"/api/classroom/classes/{c['id']}/challenge").status_code == 403
    # المدرّس يختار قبل أن يبدأ أحد
    ch = t.post(f"/api/classroom/classes/{c['id']}/challenge", json={"exercise_id": ids[1]}).json()
    assert ch["challenge"]["id"] and ch["challenge"]["answer"]
    chid = ch["challenge"]["challenge_id"]
    ans = ch["challenge"]["answer"]
    r = st.post(f"/api/classroom/challenges/{chid}/answer", json={"label": ans["label"], "grade": ans["grade"], "reasoning": ""})
    assert r.status_code == 200, r.text
    r = r.json()
    assert r["mine"]["score"] >= 75 and r["challenge"]["answer"]
    assert st.post(f"/api/classroom/challenges/{chid}/answer", json={"label": ans["label"], "grade": ans["grade"]}).status_code == 422
    st2.post(f"/api/classroom/challenges/{chid}/answer", json={"label": "صحيح", "grade": "لا يكفي", "reasoning": ""})
    assert t.post(f"/api/classroom/classes/{c['id']}/challenge", json={"exercise_id": ids[0]}).status_code == 422  # بدأ الحل
    lb = st2.get(f"/api/classroom/classes/{c['id']}/challenge").json()["leaderboard"]
    assert [x["name"] for x in lb] == ["مشارك", "مشارك"] and lb[1]["me"]  # الأسماء مخفية افتراضيًا
    st.put(f"/api/classroom/classes/{c['id']}/me", json={"show_name": True})
    lb = st2.get(f"/api/classroom/classes/{c['id']}/challenge").json()["leaderboard"]
    assert lb[0]["name"] == "s1" and lb[1]["name"] == "مشارك"


def test_week_starts_sunday():
    from datetime import date

    from marsad.classroom.core import week_start

    assert week_start(date(2026, 12, 8)) == date(2026, 12, 6)  # الثلاثاء ← الأحد
    assert week_start(date(2026, 12, 6)) == date(2026, 12, 6)
    assert week_start(date(2026, 12, 5)) == date(2026, 11, 29)  # السبت آخر الأسبوع


def test_anonymizer_rules():
    from marsad.classroom.anonymize import Anonymizer, collect_names

    t = "قال وزير الطاقة صالح الخرابشة إن الرقم 2019-2020 و15000 دينار، واتصلوا على +962 7 9123 4567 ثم أكد للخرابشة ووزارة الطاقة"
    a = Anonymizer(collect_names([t]))
    out = a(t)
    assert "الخرابشة" not in out and "صالح" not in out and "9123" not in out
    assert "2019-2020" in out and "15000" in out  # الأعوام والمبالغ تبقى
    assert "ل«الشخص (أ)»" in out and "«المسؤول (أ)»" in out and "«الجهة (أ)»" in out
