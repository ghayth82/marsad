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
    j, _ = invite_user(admin, make_client, "j@example.com", ["researcher"])
    # الباحث (دون تدريب) لا ينضم؛ الرمز الخطأ برسالة؛ الرمز بأحرف صغيرة ومسافات يُقبل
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
    """الدعوة بالبريد (مراجعة 24 ديسمبر): رد واحد لكل بريد، ولا حساب لبريد خارج النطاقات المسموح بها قبل موافقة المدير."""
    t, _ = _teacher(admin, make_client)
    c = _class(t)
    r = t.post(f"/api/classroom/classes/{c['id']}/invite", json={"email": "new@example.com", "full_name": "سلمى"})
    assert r.status_code == 200 and r.json()["status"] == "requested" and r.json()["invite"]["link"].startswith("/join?invite=")
    assert "new@example.com" not in {u["email"] for u in admin.get("/api/admin/users").json()}  # لا حساب قبل موافقة المدير
    pend = admin.get("/api/classroom/invites").json()["admin"]
    assert [x["email"] for x in pend] == ["new@example.com"]
    assert admin.post(f"/api/classroom/admin/invites/{pend[0]['id']}", json={"accept": True}).json()["status"] == "pending"
    users = {u["email"]: u for u in admin.get("/api/admin/users").json()}
    assert [x["key"] for x in users["new@example.com"]["roles"]] == ["trainee"]
    s = make_client()
    j = s.get("/api/classroom/join/" + r.json()["invite"]["link"].split("=", 1)[1]).json()
    assert j["activate"]
    assert s.post("/api/invite/accept", json={"token": j["activate"], "password": "student-pass-1"}).status_code == 200
    assert s.get("/api/classroom/classes").json()["enrolled"] == []  # لا يُضاف إلى الصف دون موافقته
    mine = s.get("/api/classroom/invites").json()["invites"]
    assert len(mine) == 1 and s.post(f"/api/classroom/invites/{mine[0]['id']}/answer", json={"accept": True}).status_code == 200
    assert [x["id"] for x in s.get("/api/classroom/classes").json()["enrolled"]] == [c["id"]]
    invite_user(admin, make_client, "j@example.com", ["researcher"])
    rj = t.post(f"/api/classroom/classes/{c['id']}/invite", json={"email": "j@example.com"})
    assert rj.status_code == 200 and rj.json()["status"] == "requested" and "name" not in rj.json()  # رد واحد، دون اسم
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
    cm = mine[0]["assignments"][0]["comments"]
    assert mine[0]["assignments"][0]["percent"] == 52.5 and [x["text"] for x in cm] == ["تعليل جيد", "راجع المصادر"]
    assert cm[0]["n"] == 1 and cm[0]["exercise"]  # كل ملاحظة مع تمرينها
    # جدول الدرجات للمدرّس وحده، وتصدير Excel
    assert st.get(f"/api/classroom/classes/{c['id']}/gradebook").status_code == 403
    gb = t.get(f"/api/classroom/classes/{c['id']}/gradebook").json()
    by = {r["user_id"]: r for r in gb["rows"]}
    assert by[sid]["average"] == 52.5 and by[sid2]["cells"][str(a["id"])]["status"] == "missing"
    x = t.get(f"/api/classroom/classes/{c['id']}/gradebook/export", params={"fmt": "xlsx"})
    assert x.status_code == 200 and "spreadsheetml" in x.headers["content-type"]
    ws = load_workbook(io.BytesIO(x.content)).active
    values = [[c.value for c in row] for row in ws.iter_rows()]
    assert any("الواجب الأول: الدرجة من 100" in [str(v) for v in r] for r in values)
    assert any("الواجب الأول: الحالة" in [str(v) for v in r] for r in values)  # الحالة في عمود منفصل، والدرجة رقم
    assert any(52.5 in r for r in values) and any("لم يسلّم" in r for r in values)
    assert any("رقم الطالب" in [str(v) for v in r] for r in values) and any("الواجب الأول: صحة الحكم (من 100)" in [str(v) for v in r] for r in values)
    # طباعة الجدول: «عدد الطلاب» لا «عدد الصفوف»، والملاحظة تظهر
    pr = t.get(f"/api/classroom/classes/{c['id']}/gradebook/export", params={"fmt": "print"}).text
    assert "عدد الطلاب: 2" in pr and "عدد الصفوف" not in pr and "يُحسب في المعدل صفرًا" in pr
    assert any("يُحسب في المعدل صفرًا" in str(v) for r in values for v in r)
    # تعديل المعايير بعد التصحيح: المدرّس يعرف كم إجابة صُحّحت، والإجابة تبقى مصحّحة ومقفلة بدرجتها السابقة مع «يُعاد التصحيح»
    assert t.get(f"/api/classroom/assignments/{a['id']}").json()["graded_count"] == 2
    r = t.put(f"/api/classroom/assignments/{a['id']}", json={"title": "الواجب الأول", "exercise_ids": ids, "due_at": due,
                                                            "rubric": rubric + [{"name": "اللغة", "max": 10}]})
    assert r.status_code == 200 and r.json()["regrade"] == 2
    row = st.get("/api/classroom/my-grades").json()[0]["assignments"][0]
    assert row["status"] == "regrade" and row["percent"] == 52.5 and len(row["comments"]) == 2
    assert st.post(f"/api/classroom/assignments/{a['id']}/answers", json={"exercise_id": ids[0], "label": correct["label"],
                                                                          "grade": correct["grade"]}).status_code == 422  # رأى الحل: مقفلة
    view = st.get(f"/api/classroom/assignments/{a['id']}").json()
    assert view["exercises"][0]["mine"]["needs_regrade"] and view["exercises"][0]["answer"]  # الحل والدرجة يبقيان ظاهرين
    ans = t.get(f"/api/classroom/assignments/{a['id']}/answers").json()["answers"]
    assert all(x["needs_regrade"] for x in ans if x["user_id"] == sid)
    g = t.post(f"/api/classroom/answers/{first['id']}/grade", json={"scores": {"c2": 25, "c3": 15, "c4": 10}, "comment": "تعليل جيد"}).json()
    assert g["needs_regrade"] is False and g["total"] == 100
    t.post(f"/api/classroom/answers/{second['id']}/grade", json={"scores": {"c2": 10, "c3": 5, "c4": 5}, "comment": "راجع المصادر"})
    row = st.get("/api/classroom/my-grades").json()[0]["assignments"][0]
    assert row["status"] == "graded" and row["percent"] == 54.5  # (100 + 20) من 220


def test_late_submission_flag(admin, make_client):
    t, _ = _teacher(admin, make_client)
    c = _class(t)
    st, _ = invite_user(admin, make_client, "s1@example.com", ["trainee"])
    st.post("/api/classroom/join", json={"code": c["join_code"]})
    ids = _exercise_ids(t)
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    a = t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "متأخر", "exercise_ids": ids[:1], "due_at": past}).json()
    warn = t.post(f"/api/classroom/assignments/{a['id']}/publish")
    assert warn.status_code == 409 and warn.json()["past_due"] and "مضى" in warn.json()["detail"]  # تنبيه قبل النشر
    t.post(f"/api/classroom/assignments/{a['id']}/publish", json={"confirm_past": True})
    r = st.post(f"/api/classroom/assignments/{a['id']}/answers", json={"exercise_id": ids[0], "label": "مضلل", "grade": "قاطع"})
    assert r.status_code == 200 and r.json()["late"] is True
    # بعد الموعد لا تُعدَّل الإجابة (الحل النموذجي يظهر بعد الموعد)
    assert st.post(f"/api/classroom/assignments/{a['id']}/answers", json={"exercise_id": ids[0], "label": "صحيح", "grade": "قاطع"}).status_code == 422
    gb = t.get(f"/api/classroom/classes/{c['id']}/gradebook").json()
    assert gb["rows"][0]["cells"][str(a["id"])]["late"] is True


def test_gradebook_counts_missing_past_due_as_zero_and_sorts_by_name(admin, make_client):
    t, _ = _teacher(admin, make_client)
    c = _class(t)
    st, sid = invite_user(admin, make_client, "zz@example.com", ["trainee"])
    st2, sid2 = invite_user(admin, make_client, "aa@example.com", ["trainee"])
    st.put("/api/me/name", json={"full_name": "أحمد علي"})
    st2.put("/api/me/name", json={"full_name": "يوسف سالم"})
    for s in (st, st2):
        s.post("/api/classroom/join", json={"code": c["join_code"]})
    ids = _exercise_ids(t)
    rubric = [{"name": "صحة الحكم", "max": 100, "auto": "verdict"}]
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    a1 = t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "مفتوح", "exercise_ids": ids[:1], "rubric": rubric}).json()
    a2 = t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "انتهى", "exercise_ids": ids[:1], "rubric": rubric,
                                                                        "due_at": past}).json()
    for a in (a1, a2):
        t.post(f"/api/classroom/assignments/{a['id']}/publish", json={"confirm_past": True})
    correct = t.get(f"/api/classroom/exercises/{ids[0]}").json()["answer"]
    st.post(f"/api/classroom/assignments/{a1['id']}/answers", json={"exercise_id": ids[0], "label": correct["label"], "grade": correct["grade"]})
    gb = t.get(f"/api/classroom/classes/{c['id']}/gradebook").json()
    assert [r["name"] for r in gb["rows"]] == ["أحمد علي", "يوسف سالم"]
    me = gb["rows"][0]
    assert me["cells"][str(a2["id"])]["status"] == "zero" and me["average"] == 50.0  # 100 و0
    other = gb["rows"][1]
    assert other["cells"][str(a1["id"])]["status"] == "missing" and other["average"] == 0.0  # المفتوح لا يُحسب، والمنتهي صفر
    x = t.get(f"/api/classroom/classes/{c['id']}/gradebook/export", params={"fmt": "csv"}).text
    assert "لم يُسلَّم" in x


def test_reinvite_link_and_activation_badge(admin, make_client):
    t, _ = _teacher(admin, make_client)
    c = _class(t)
    admin.put("/api/classroom/settings/domains", json={"domains": ["example.com"]})
    r = t.post(f"/api/classroom/classes/{c['id']}/invite", json={"email": "new@example.com"}).json()
    again = t.post(f"/api/classroom/classes/{c['id']}/invite", json={"email": "new@example.com"}).json()
    assert again["invite"]["id"] == r["invite"]["id"]  # الدعوة المفتوحة نفسها
    s = make_client()
    j = s.get("/api/classroom/join/" + r["invite"]["link"].split("=", 1)[1]).json()
    ok = s.post("/api/invite/accept", json={"token": j["activate"], "password": "student-pass-1", "full_name": "  سلمى   خالد "})
    assert ok.status_code == 200 and ok.json()["full_name"] == "سلمى خالد"
    inv = s.get("/api/classroom/invites").json()["invites"][0]
    s.post(f"/api/classroom/invites/{inv['id']}/answer", json={"accept": True})
    m = t.get(f"/api/classroom/classes/{c['id']}").json()["members"][0]
    uid = m["user_id"]
    assert m["activated"] is True and m["name"] == "سلمى خالد"
    assert t.post(f"/api/classroom/classes/{c['id']}/members/{uid}/invite-link").status_code == 422  # فعّل حسابه
    # مدرّس آخر لا يطلب رابطًا لطالب غير صفه
    t2, _ = invite_user(admin, make_client, "t2@example.com", ["teacher"])
    assert t2.post(f"/api/classroom/classes/{c['id']}/members/{uid}/invite-link").status_code == 403
    # الاسم من التفضيلات
    assert s.put("/api/me/name", json={"full_name": " "}).status_code == 422
    assert s.put("/api/me/name", json={"full_name": "سلمى خالد العلي"}).json()["full_name"] == "سلمى خالد العلي"


def test_outsider_gets_not_your_class(admin, make_client):
    t, _ = _teacher(admin, make_client)
    c = _class(t)
    st, _ = invite_user(admin, make_client, "s1@example.com", ["trainee"])
    r = st.get(f"/api/classroom/classes/{c['id']}")
    assert r.status_code == 403 and "ليس من صفوفك" in r.json()["detail"]


def test_teacher_cannot_copy_claims():
    from marsad.rbac.permissions import BUILTIN_ROLES

    teacher = next(r for r in BUILTIN_ROLES if r["key"] == "teacher")
    assert "training.copy" not in teacher["permissions"] and "training.manage" in teacher["permissions"]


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
    assert r.json()["can_review"] is False and r.json()["anonymized"]  # الهاتف يُحذف الآن عند لصق الرسالة نفسها، فيبقى هنا الاسم والبريد والحساب
    assert ed.post(f"/api/claims/{cid}/to-training").status_code == 422  # مرة واحدة
    e = t.get(f"/api/classroom/exercises/{eid}").json()
    blob = e["material"]["text"] + e["answer"]["explanation"] + e["title"]
    for secret in ("الخرابشة", "صالح", "0791234567", "ahmad@example.com", "@energy_news", "example.com"):
        assert secret not in blob, secret
    assert "«الشخص (أ)»" in blob and "0791234567" not in blob  # الهاتف حُذف قبل النسخ أصلًا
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
    # نقاط التعليل مفاهيم تحقق لا كلمات من عناوين الأدلة
    assert e["answer"]["key_points"] and all("الخرابشة" not in k for k in e["answer"]["key_points"])
    assert any(k.startswith("الرجوع إلى المصدر الرسمي") for k in e["answer"]["key_points"])
    # المدرّس يرى الأصل للمقارنة ما دام مسودة، ويفحص ما يُشتبه أنه بقي
    orig = t.get(f"/api/classroom/exercises/{eid}/original").json()
    assert "الخرابشة" in orig["text"]
    assert st.get(f"/api/classroom/exercises/{eid}/original").status_code == 403
    sus = t.post("/api/classroom/anonymize/check", json={"texts": ["قال John إن أبو سليم نشر 0791234567"]}).json()["suspects"][0]
    assert {"John", "أبو سليم", "0791234567"} <= {x["text"] for x in sus}
    # حالة الزر بعد النسخ
    assert ed.get(f"/api/claims/{cid}/to-training").json() == {"copied": True, "id": eid, "published": False, "can_review": False}
    # المراجعة والنشر للصفوف فقط، بعد «راجعتُ التجهيل»
    body = {"title": "حالة انقطاع الكهرباء", "level": "متوسط", "instructions": e["instructions"], "text": e["material"]["text"],
            "answer": e["answer"], "scope": "class", "published": True}
    r = t.put(f"/api/classroom/exercises/{eid}", json=body)
    assert r.status_code == 422 and "راجعتُ التجهيل" in r.json()["detail"]
    assert t.put(f"/api/classroom/exercises/{eid}", json={**body, "anonymization_checked": True}).json()["reviewed"] is True
    assert t.get(f"/api/classroom/exercises/{eid}/original").status_code == 410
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
                                                    "scope": "open", "published": True, "anonymization_checked": True})
    claims_before = len(admin.get("/api/claims").json())
    res = admin.get("/api/search/all", params={"q": "برتقالي"}).json()
    assert all(g.get("items") == [] or not any("برتقالي" in str(i) for i in g.get("items", [])) for g in res["groups"])
    assert not any("برتقالي" in c["text"] for c in admin.get("/api/claims", params={"q": "برتقالي"}).json())
    assert len(admin.get("/api/claims").json()) == claims_before
    stats = admin.get("/api/rumors/stats")
    assert "برتقالي" not in stats.text


def _qs(st, key):
    """أسئلة الدرس كما يراها الطالب، مع أجوبتها (من الخادم نفسه)."""
    from marsad.classroom import lessons
    from marsad.db import get_db
    from marsad.models import LessonProgress

    me = st.get("/api/me").json()
    db = next(get_db())
    try:
        p = db.query(LessonProgress).filter_by(user_id=me["id"], lesson_key=key).first()
        return lessons.practice_for(lessons.get(key), me["id"], p)
    finally:
        db.close()


def test_lessons_instant_feedback_progress_and_certificate(admin, make_client):
    r = admin.post("/api/admin/users", json={"email": "s1@example.com", "full_name": "", "roles": [{"key": "trainee"}]})
    st = make_client()
    assert st.post("/api/invite/accept", json={"token": r.json()["invite_token"], "password": "student-pass-1"}).status_code == 200
    ls = st.get("/api/classroom/lessons").json()
    assert [x["key"] for x in ls] == ["sift", "lateral", "images", "numbers", "quotes", "deepfakes"]
    assert st.get("/api/classroom/certificate").status_code == 422  # لا شهادة قبل أي درس
    d = st.get("/api/classroom/lessons/sift").json()
    assert d["explain"] and d["example"]["steps"] and all("answer" not in q and "why" not in q for q in d["practice"])
    qs = _qs(st, "sift")
    for i, q in enumerate(qs):
        wrong = (q["answer"] + 1) % len(q["choices"])
        r = st.post("/api/classroom/lessons/sift/check", json={"question": i, "choice": wrong}).json()
        assert r["correct"] is False and "answer" not in r and "why" not in r and r["hint"]  # لا يُكشف الجواب من أول خطأ
        if i == 0:
            r = st.post("/api/classroom/lessons/sift/check", json={"question": i, "choice": wrong}).json()
            assert r["correct"] is False and r["answer"] == q["answer"] and r["why"] and r["revealed"]  # بعد خطأين
        else:
            r = st.post("/api/classroom/lessons/sift/check", json={"question": i, "choice": q["answer"]}).json()
            assert r["correct"] is True and r["why"]
    assert r["completed"] is True and r["passed"] is False  # 0 من 3 من أول محاولة: لم ينجح
    assert st.post("/api/classroom/lessons/sift/check", json={"question": 99, "choice": 0}).status_code == 404
    assert st.get("/api/classroom/lessons/nope").status_code == 404
    row = next(x for x in st.get("/api/classroom/lessons").json() if x["key"] == "sift")
    assert row["completed_at"] and row["first_try"] == 0 and row["solved"] == row["total"] - 1 and row["retake_at"]
    # بالتخمين لا شهادة: تظهر الدروس التي يعيدها
    html = st.get("/api/classroom/certificate").text
    assert "لم تبلغ درجة النجاح" in html and "شهادة إتمام" not in html and "أعد الدرس" in html
    for d2 in ("lateral", "images"):
        for i, q in enumerate(_qs(st, d2)):
            st.post(f"/api/classroom/lessons/{d2}/check", json={"question": i, "choice": q["answer"]})
    # الشهادة تطلب الاسم الكامل أولًا (لا بادئة البريد)
    html = st.get("/api/classroom/certificate").text
    assert "اكتب اسمك الكامل" in html and "s1" not in html
    st.put("/api/me/name", json={"full_name": "سلمى خالد"})
    html = st.get("/api/classroom/certificate").text
    assert "شهادة مشاركة" in html and "سلمى خالد" in html and "القراءة الجانبية" in html and "مرصد التحقق" in html
    assert "منهج SIFT" not in html  # لم ينجح فيه
    assert "بإتمام درسين بنجاح من أصل 6 دروس" in html and "3 من 3 من أول محاولة" in html and "MRS-" in html
    for banned in ("مؤتة", "مؤته", "معهد الإعلام", "Mutah", "Jordan Media", "أتمّ", "أكمل", "أكملت"):
        assert banned not in html
    from marsad.classroom import lessons

    for d2 in lessons.all_lessons():
        if d2["key"] == "sift":
            continue
        for i, q in enumerate(_qs(st, d2["key"])):
            st.post(f"/api/classroom/lessons/{d2['key']}/check", json={"question": i, "choice": q["answer"]})
    assert "شهادة إتمام" not in st.get("/api/classroom/certificate").text  # درس واحد لم ينجح فيه بعد
    j, _ = invite_user(admin, make_client, "j@example.com", ["researcher"])
    assert j.get("/api/classroom/lessons").status_code == 403


def test_lesson_files_are_valid():
    """أسئلة الدروس بقواعد غيث: ثلاث صيغ على الأقل لكل سؤال، أربعة خيارات متقاربة الطول، بلا كلمات مطلقة تكشف الخطأ،
    ولا تحفظات تكشف الصحيح، والصحيح ليس الأطول عادةً."""
    from marsad.classroom import lessons

    lessons._load.cache_clear()
    allq = []
    for d in lessons.all_lessons():
        assert d["title"] and d["explain"] and d["steps"] and d["example"]["result"]
        for slot in d["practice"]:
            assert len(slot["variants"]) >= 3, (d["key"], slot["concept"])
            for q in slot["variants"]:
                allq.append(q)
                lens = [len(c) for c in q["choices"]]
                assert len(q["choices"]) == 4 and max(lens) - min(lens) <= 5, (d["key"], q["q"])  # خيارات متقاربة الطول
                assert len(set(q["choices"])) == 4
                for c in q["choices"]:  # لا كلمات مطلقة تكشف الخيار الخاطئ
                    assert not any(w in c for w in ("بالتأكيد", "دائمًا", "دائما", "أبدًا", "بلا أي شك", "تمامًا", "كليًا", "فقط", "إطلاقًا")), c
                right = q["choices"][q["answer"]]
                for w in ("قد لا", "قد يكون", "ربما", "وحده لا", "يستحق البحث", "الغياب وحده"):  # لا تحفظ يكشف الصحيح
                    assert w not in right, right
    assert len({q["q"] for q in allq}) == len(allq)  # لا سؤال مكرر
    longest = sum(1 for q in allq if len(q["choices"][q["answer"]]) == max(map(len, q["choices"]))
                  and [len(c) for c in q["choices"]].count(max(map(len, q["choices"]))) == 1)
    assert longest <= len(allq) // 6
    # «الغياب وحده لا يدل» فكرة واحدة لا تتكرر في كل درس
    assert sum("غياب" in q["why"] for q in allq) <= 4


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


