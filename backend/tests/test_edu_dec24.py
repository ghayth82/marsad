"""التدريب (مراجعة 24 ديسمبر): التحدي لا يُخدع، الشهادة بدرجة نجاح ورقم يُتحقق منه، أسئلة بديلة وإعادة، المراقبون،
الدرجات، الأدلة المنفصلة والتلميحات، الدعوات دون كشف الحسابات، تحليل الأسئلة، تقييم الزملاء، ملف الإنجاز، «حقق بنفسك»."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tests.conftest import invite_user
from tests.test_classroom import _class, _exercise_ids, _qs, _teacher


def _db():
    from marsad.db import get_db

    return next(get_db())


def _student(admin, make_client, email, name="", code=None):
    c, uid = invite_user(admin, make_client, email, ["trainee"])
    if name:
        c.put("/api/me/name", json={"full_name": name})
    if code:
        assert c.post("/api/classroom/join", json={"code": code}).status_code == 200
    return c, uid


# ---------- التحدي الأسبوعي ----------

def test_challenge_reasoning_keywords_dont_win(admin, make_client):
    t, _ = _teacher(admin, make_client)
    c = _class(t)
    st, _ = _student(admin, make_client, "s1@example.com", code=c["join_code"])
    st2, _ = _student(admin, make_client, "s2@example.com", code=c["join_code"])
    ids = _exercise_ids(t)
    ch = t.post(f"/api/classroom/classes/{c['id']}/challenge", json={"exercise_id": ids[1]}).json()
    chid, ans = ch["challenge"]["challenge_id"], ch["challenge"]["answer"]
    gamed = st.post(f"/api/classroom/challenges/{chid}/answer", json={"label": ans["label"], "grade": ans["grade"],
                                                                       "reasoning": "رسمي اتصال عكسي بيان نفت لا أثر حسابات منسق"}).json()
    real = st2.post(f"/api/classroom/challenges/{chid}/answer", json={
        "label": ans["label"], "grade": ans["grade"],
        "reasoning": "لم ينشر أي موقع إخباري التصريح، وبيان الوزارة الرسمي نفاه صراحة، وانتشر من حسابات حديثة بالنص نفسه خلال دقائق."}).json()
    assert gamed["mine"]["score"] <= 75 and real["mine"]["score"] > gamed["mine"]["score"]
    lb = st.get(f"/api/classroom/classes/{c['id']}/challenge").json()["leaderboard"]
    assert lb[0]["me"] is False  # صاحب الكلمات المرصوصة ليس الأول


def test_reasoning_needs_real_sentences_and_phrases():
    from marsad.reports.training import reasoning_score

    pts = ["التحقق من تاريخ المادة|نسخة أقدم|منشورة من قبل"]
    assert reasoning_score("رسمي اتصال عكسي", pts)[0] == 0
    assert reasoning_score("الخبر له تاريخ سابق قديم ولا أعرف عنه شيئًا آخر حقًا", pts)[0] == 0  # جذوع عامة لا تكفي
    assert reasoning_score("وجدنا نسخة أقدم من الصورة منشورة قبل سنتين في بلد آخر، فهي لا تخص الحدث", pts)[0] == 1


def test_challenge_excludes_exercises_the_class_already_saw(admin, make_client):
    from marsad.classroom import core
    from marsad.models.classroom import TrainingClass

    t, _ = _teacher(admin, make_client)
    c = _class(t)
    _student(admin, make_client, "s1@example.com", code=c["join_code"])
    ids = [r["id"] for r in t.get("/api/classroom/exercises").json()]
    a = t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "و", "exercise_ids": ids[:2]}).json()
    t.post(f"/api/classroom/assignments/{a['id']}/publish")
    db = _db()
    seen = core.seen_by_class(db, db.get(TrainingClass, c["id"]))
    assert set(ids[:2]) <= seen
    ch = core.challenge_for(db, db.get(TrainingClass, c["id"]))
    assert ch.exercise_id not in ids[:2]
    db.close()


# ---------- الدروس والشهادة ----------

def test_guessing_gives_no_certificate_retake_after_24h_with_other_variants(admin, make_client):
    from marsad.models.classroom import LessonProgress

    st, uid = _student(admin, make_client, "s1@example.com", name="سلمى خالد")
    before = [q["q"] for q in _qs(st, "sift")]
    for i, q in enumerate(_qs(st, "sift")):
        wrong = (q["answer"] + 1) % 4
        st.post("/api/classroom/lessons/sift/check", json={"question": i, "choice": wrong})
        st.post("/api/classroom/lessons/sift/check", json={"question": i, "choice": wrong})
    row = next(x for x in st.get("/api/classroom/lessons").json() if x["key"] == "sift")
    assert row["passed"] is False and row["retake_at"] and row["can_retake"] is False
    html = st.get("/api/classroom/certificate").text
    assert "شهادة إتمام" not in html and "شهادة مشاركة" not in html and "لم تبلغ درجة النجاح" in html
    r = st.post("/api/classroom/lessons/sift/retake")
    assert r.status_code == 422 and "بعد" in r.json()["detail"]
    db = _db()
    p = db.query(LessonProgress).filter_by(user_id=uid, lesson_key="sift").first()
    p.completed_at = datetime.now(timezone.utc) - timedelta(hours=25)
    db.commit()
    db.close()
    r = st.post("/api/classroom/lessons/sift/retake")
    assert r.status_code == 200 and r.json()["round"] == 1 and r.json()["completed_at"] is None
    after = [q["q"] for q in _qs(st, "sift")]
    assert after != before and all(a != b for a, b in zip(after, before))  # صيغ أخرى لكل سؤال
    for i, q in enumerate(_qs(st, "sift")):
        st.post("/api/classroom/lessons/sift/check", json={"question": i, "choice": q["answer"]})
    html = st.get("/api/classroom/certificate").text
    assert "شهادة مشاركة" in html and "منهج SIFT" in html and "3 من 3 من أول محاولة" in html
    code = html.split("MRS-")[1][:8]
    v = make_client().get(f"/certificate/verify/MRS-{code}")
    assert v.status_code == 200 and "الشهادة صحيحة" in v.text and "سلمى خالد" in v.text and "s1@example.com" not in v.text
    assert "لا توجد شهادة" in make_client().get("/certificate/verify/MRS-XXXXXXXX").text
    assert st.get("/api/classroom/certificate").text.count(f"MRS-{code}") >= 1  # الرقم نفسه ما لم يتغيّر شيء


def test_choice_order_differs_per_student_and_correct_not_fixed(admin, make_client):
    from marsad.classroom import lessons

    d = lessons.get("images")
    pos = {lessons.question(d, uid, qi)["answer"] for uid in range(1, 40) for qi in range(3)}
    assert len(pos) >= 3  # الصحيح في مواضع مختلفة
    a = [lessons.question(d, 1, 0)["choices"] for _ in range(2)]
    assert a[0] == a[1]  # ثابت للطالب نفسه


def test_certificate_shows_class_and_teacher_only_if_teacher_agrees(admin, make_client):
    t, _ = _teacher(admin, make_client)
    t.put("/api/me/name", json={"full_name": "نادر يوسف"})
    c = _class(t, "صف الصحافة الرقمية")
    st, _ = _student(admin, make_client, "s1@example.com", name="ليلى سامي", code=c["join_code"])
    for i, q in enumerate(_qs(st, "lateral")):
        st.post("/api/classroom/lessons/lateral/check", json={"question": i, "choice": q["answer"]})
    assert "نادر يوسف" not in st.get("/api/classroom/certificate").text
    t.put(f"/api/classroom/classes/{c['id']}", json={"cert_show_teacher": True})
    html = st.get("/api/classroom/certificate").text
    assert "صف الصحافة الرقمية" in html and "نادر يوسف" in html and "تشهد هذه الوثيقة لـ" in html


def test_glossary_and_partial_credit():
    from marsad.classroom.glossary import glossary, verdict_credit

    g = glossary()
    assert [v["label"] for v in g["verdicts"]] == ["صحيح", "صحيح جزئيًا", "مضلل", "خطأ", "مفبرك", "غير مؤكد"]
    assert verdict_credit("صحيح جزئيًا", "مضلل") == 0.5 and verdict_credit("مضلل", "صحيح جزئيًا") == 0.5
    assert verdict_credit("صحيح", "مفبرك") == 0 and verdict_credit("مضلل", "مضلل") == 1


def test_lessons_agree_with_verdict_scale():
    """الدرس الرابع والتمرين الجاهز الثالث على السلم نفسه: رقم حقيقي في فئة أو زمن غير فئته «مضلل»."""
    from marsad.classroom import lessons
    from marsad.reports.training import SEED

    assert next(e for e in SEED if "البطالة" in e["title"])["answer"]["label"] == "مضلل"
    assert lessons.get("numbers")["example"]["result"].startswith("الحكم: مضلل")
    assert lessons.get("sift")["example"]["result"].startswith("الحكم: صحيح جزئيًا")
    q3 = lessons.get("numbers")["practice"][2]["variants"][0]
    assert q3["choices"][q3["answer"]].startswith("مضلل")
    shadow = " ".join(v["why"] for v in lessons.get("images")["practice"][2]["variants"])
    assert "الشتاء" in shadow and "الصباح أو المساء" not in shadow


# ---------- الصف والدرجات ----------

def test_staff_join_as_observers_out_of_gradebook(admin, make_client):
    t, _ = _teacher(admin, make_client)
    c = _class(t)
    st, sid = _student(admin, make_client, "s1@example.com", code=c["join_code"])
    j, jid = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.post("/api/classroom/join", json={"code": c["join_code"]}).status_code == 200
    mem = {m["user_id"]: m for m in t.get(f"/api/classroom/classes/{c['id']}").json()["members"]}
    assert mem[jid]["role"] == "observer" and mem[sid]["role"] == "student"
    gb = t.get(f"/api/classroom/classes/{c['id']}/gradebook").json()
    assert [r["user_id"] for r in gb["rows"]] == [sid]
    assert "j@example.com" not in t.get(f"/api/classroom/classes/{c['id']}/gradebook/export", params={"fmt": "csv"}).text
    assert t.put(f"/api/classroom/classes/{c['id']}/members/{jid}", json={"role": "student"}).json()["role"] == "student"
    assert jid in [r["user_id"] for r in t.get(f"/api/classroom/classes/{c['id']}/gradebook").json()["rows"]]


def test_average_dash_when_only_zero_counted_and_work_pending(admin, make_client):
    t, _ = _teacher(admin, make_client)
    c = _class(t)
    st, sid = _student(admin, make_client, "s1@example.com", code=c["join_code"])
    ids = _exercise_ids(t)
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    a1 = t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "انتهى", "exercise_ids": ids[:1], "due_at": past}).json()
    a2 = t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "مفتوح", "exercise_ids": ids[:1]}).json()
    t.post(f"/api/classroom/assignments/{a1['id']}/publish", json={"confirm_past": True})
    t.post(f"/api/classroom/assignments/{a2['id']}/publish")
    st.post(f"/api/classroom/assignments/{a2['id']}/answers", json={"exercise_id": ids[0], "label": "مضلل", "grade": "قاطع",
                                                                    "reasoning": "تعليل ينتظر المدرّس"})
    row = t.get(f"/api/classroom/classes/{c['id']}/gradebook").json()["rows"][0]
    assert row["average"] is None and "بانتظار تصحيح" in row["average_note"]
    x = t.get(f"/api/classroom/classes/{c['id']}/gradebook/export", params={"fmt": "csv"}).text
    assert "رقم الطالب" in x and "انتهى: الحالة" in x


def test_evidence_split_hints_cost_and_teacher_release(admin, make_client):
    t, _ = _teacher(admin, make_client)
    c = _class(t)
    st, _ = _student(admin, make_client, "s1@example.com", code=c["join_code"])
    ex = next(e for e in t.get("/api/classroom/exercises").json() if "فيضان" in e["title"])
    a = t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "و", "exercise_ids": [ex["id"]]}).json()
    t.post(f"/api/classroom/assignments/{a['id']}/publish")
    v = st.get(f"/api/classroom/assignments/{a['id']}").json()["exercises"][0]
    assert "نتيجة المختبر" not in v["material"]["text"] and v["material"]["evidence"] == [] and v["evidence_hidden"] == 3
    h = st.post(f"/api/classroom/assignments/{a['id']}/hint", json={"exercise_id": ex["id"]}).json()
    assert h["hints"] == 1 and len(h["material"]["evidence"]) == 1 and "نتيجة المختبر" in h["material"]["evidence"][0]
    assert t.post(f"/api/classroom/assignments/{a['id']}/release", json={"exercise_id": ex["id"], "count": 2}).json()["released"]
    v = st.get(f"/api/classroom/assignments/{a['id']}").json()["exercises"][0]
    assert len(v["material"]["evidence"]) == 3  # دليلان كشفهما المدرّس + تلميح الطالب
    st.post(f"/api/classroom/assignments/{a['id']}/answers", json={"exercise_id": ex["id"], "label": "مضلل", "grade": "قاطع",
                                                                   "reasoning": "x"})
    ans = t.get(f"/api/classroom/assignments/{a['id']}/answers").json()["answers"][0]
    assert ans["response"]["hints"] == 1 and ans["total"] == 55.0  # 40 + 20 ثم خصم 5٪ من 100


def test_partial_verdict_credit_in_assignment(admin, make_client):
    t, _ = _teacher(admin, make_client)
    c = _class(t)
    st, _ = _student(admin, make_client, "s1@example.com", code=c["join_code"])
    ex = next(e for e in t.get("/api/classroom/exercises").json() if "البطالة" in e["title"])
    assert ex["answer"]["label"] == "مضلل"
    a = t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "و", "exercise_ids": [ex["id"]]}).json()
    t.post(f"/api/classroom/assignments/{a['id']}/publish")
    st.post(f"/api/classroom/assignments/{a['id']}/answers", json={"exercise_id": ex["id"], "label": "صحيح جزئيًا", "grade": "لا يكفي"})
    ans = t.get(f"/api/classroom/assignments/{a['id']}/answers").json()["answers"][0]
    assert ans["scores"]["verdict"] == 20.0  # نصف 40


def test_copy_claim_keeps_public_bodies_and_splits_evidence(admin, make_client):
    from tests.test_classroom import _approved_claim

    ed, cid = _approved_claim(admin, make_client)
    ed.post(f"/api/claims/{cid}/approve", json={})
    eid = ed.post(f"/api/claims/{cid}/to-training").json()["id"]
    t, _ = _teacher(admin, make_client)
    e = t.get(f"/api/classroom/exercises/{eid}").json()
    assert "ما وجده الفريق" not in e["material"]["text"] and e["material"]["evidence"]
    assert "وزير الطاقة" in e["material"]["text"] and "الخرابشة" not in e["material"]["text"]


def test_publish_past_due_warns(admin, make_client):
    t, _ = _teacher(admin, make_client)
    c = _class(t)
    ids = _exercise_ids(t)
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    a = t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "و", "exercise_ids": ids[:1], "due_at": past}).json()
    r = t.post(f"/api/classroom/assignments/{a['id']}/publish")
    assert r.status_code == 409 and r.json()["past_due"]
    assert t.post(f"/api/classroom/assignments/{a['id']}/publish", json={"confirm_past": True}).json()["published"] is True


# ---------- الدعوات ----------

def test_invite_response_is_the_same_for_every_email(admin, make_client):
    t, _ = _teacher(admin, make_client)
    c = _class(t)
    invite_user(admin, make_client, "known@example.com", ["trainee"])
    invite_user(admin, make_client, "staff@example.com", ["researcher"])
    out = [t.post(f"/api/classroom/classes/{c['id']}/invite", json={"email": e}).json()
           for e in ("known@example.com", "staff@example.com", "nobody@example.com")]
    shapes = [(o["status"], o["message"], sorted(o["invite"]), o["invite"]["status_ar"]) for o in out]
    assert shapes[0] == shapes[1] == shapes[2]
    assert all("known" not in str(o).replace("known@example.com", "") for o in out)
    # لا يُضاف أحد دون موافقته، ولا حساب يُنشأ لبريد خارج النطاقات المسموح بها
    assert t.get(f"/api/classroom/classes/{c['id']}").json()["members"] == []
    assert "nobody@example.com" not in {u["email"] for u in admin.get("/api/admin/users").json()}
    admin.put("/api/classroom/settings/domains", json={"domains": ["school.example"]})
    t.post(f"/api/classroom/classes/{c['id']}/invite", json={"email": "pupil@school.example"})
    assert "pupil@school.example" in {u["email"] for u in admin.get("/api/admin/users").json()}
    # صاحب الحساب يعتذر
    k = make_client()
    k.post("/api/auth/login", json={"email": "known@example.com", "password": "user-password-1"})
    inv = k.get("/api/classroom/invites").json()["invites"]
    assert inv and k.post(f"/api/classroom/invites/{inv[0]['id']}/answer", json={"accept": False}).json()["status"] == "declined"
    assert t.get(f"/api/classroom/classes/{c['id']}").json()["members"] == []


# ---------- تحليل الأسئلة وتقييم الزملاء وملف الإنجاز و«حقق بنفسك» ----------

def test_item_analysis_peer_review_and_portfolio(admin, make_client):
    t, _ = _teacher(admin, make_client)
    c = _class(t)
    st, sid = _student(admin, make_client, "s1@example.com", name="أمل سعيد", code=c["join_code"])
    st2, sid2 = _student(admin, make_client, "s2@example.com", name="رامي فؤاد", code=c["join_code"])
    q = _qs(st, "sift")[0]
    st.post("/api/classroom/lessons/sift/check", json={"question": 0, "choice": (q["answer"] + 1) % 4})
    ex = next(e for e in t.get("/api/classroom/exercises").json() if "البطالة" in e["title"])
    a = t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "تقييم زملاء", "exercise_ids": [ex["id"]], "peer_review": True}).json()
    assert a["peer_review"] is True
    t.post(f"/api/classroom/assignments/{a['id']}/publish")
    for s, lab in ((st, "صحيح"), (st2, "مضلل")):
        s.post(f"/api/classroom/assignments/{a['id']}/answers", json={"exercise_id": ex["id"], "label": lab, "grade": "مؤشر قوي",
                                                                      "reasoning": f"تعليل {lab} مفصل بما وجدته في الأرقام الرسمية"})
    an = t.get(f"/api/classroom/classes/{c['id']}/analysis").json()
    sift = next(x for x in an["lessons"] if x["key"] == "sift")["questions"][0]
    assert sift["answered"] == 1 and sift["first_try_pct"] == 0 and sift["common_wrong"]["choice"]
    e1 = next(x for x in an["exercises"] if x["exercise_id"] == ex["id"])
    assert e1["verdict_pct"] == 50 and e1["common_wrong"]["label"] == "صحيح"
    tasks = st.get(f"/api/classroom/assignments/{a['id']}/peer").json()
    assert len(tasks["tasks"]) == 1 and "رامي" not in str(tasks) and tasks["tasks"][0]["label"] == "زميل 1"
    xid = tasks["tasks"][0]["answer_id"]
    assert st.post(f"/api/classroom/peer/{xid}", json={"scores": {"reasoning": 30}, "comment": "واضح"}).json()["ok"]
    mine_id = next(x for x in t.get(f"/api/classroom/assignments/{a['id']}/answers").json()["answers"] if x["user_id"] == sid)["id"]
    assert st.post(f"/api/classroom/peer/{mine_id}", json={"scores": {"reasoning": 40}}).status_code == 403  # لا يقيّم نفسه
    peer = next(x for x in t.get(f"/api/classroom/assignments/{a['id']}/answers").json()["answers"] if x["user_id"] == sid2)["peer"]
    assert peer[0]["by"] == "أمل سعيد" and peer[0]["comment"] == "واضح"  # المدرّس يرى من قيّم
    html = st.get("/api/classroom/portfolio").text
    assert "ملف إنجاز: أمل سعيد" in html and "تعليل صحيح مفصل" in html and "شفافية المصادر" in html and "رامي" not in html
    assert "ifcn" in t.get("/api/classroom/rubric-templates").json()


def test_investigate_yourself_steps_are_graded(admin, make_client):
    t, _ = _teacher(admin, make_client)
    c = _class(t)
    st, _ = _student(admin, make_client, "s1@example.com", code=c["join_code"])
    ex = next(e for e in t.get("/api/classroom/exercises").json() if "فيضان" in e["title"])
    full = t.get(f"/api/classroom/exercises/{ex['id']}").json()
    body = {"title": full["title"], "level": full["level"], "instructions": full["instructions"], "text": full["material"]["text"],
            "answer": full["answer"], "scope": "class", "published": True, "investigate": ["reverse", "metadata", "sun"],
            "lab": {"exif": "التاريخ: 2022-03-01 · الجهاز: هاتف", "lat": 31.95, "lon": 35.91, "when": "2026-12-24 09:00"}}
    assert t.put(f"/api/classroom/exercises/{ex['id']}", json=body).status_code == 200
    rubric = [{"name": "صحة الحكم", "max": 50, "auto": "verdict"}, {"name": "خطوات التحقق", "max": 50, "auto": "steps"}]
    a = t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "حقق بنفسك", "exercise_ids": [ex["id"]], "rubric": rubric}).json()
    t.post(f"/api/classroom/assignments/{a['id']}/publish")
    v = st.get(f"/api/classroom/assignments/{a['id']}").json()["exercises"][0]
    assert [x["key"] for x in v["investigate"]] == ["reverse", "metadata", "sun"] and "exif" not in v["lab"]
    assert "2022" in st.post(f"/api/classroom/exercises/{ex['id']}/lab/metadata").json()["exif"]
    sun = st.post("/api/classroom/tools/sun", json={"lat": 31.95, "lon": 35.91, "when": "2026-12-24 12:00", "shadow_ratio": 1.4})
    assert sun.status_code == 200
    st.post(f"/api/classroom/assignments/{a['id']}/answers", json={
        "exercise_id": ex["id"], "label": "مضلل", "grade": "قاطع", "reasoning": "",
        "steps": {"reverse": {"finding": "وجدت الصورة منشورة قبل أربع سنوات في موقع إخباري"},
                  "metadata": {"finding": "تاريخ الالتقاط في 2022 أي قبل الحدث"}, "sun": {"finding": "قصير"}}})
    ans = t.get(f"/api/classroom/assignments/{a['id']}/answers").json()["answers"][0]
    assert ans["scores"]["verdict"] == 50 and round(ans["scores"]["steps"], 1) == 33.3  # خطوتان من ثلاث بأربع كلمات على الأقل
