"""محرّر الدروس والمحذوفات (31 ديسمبر): المدير للجميع، والمدرّس لصفوفه؛ الحذف إلى «المحذوفات» 30 يومًا."""

from datetime import timedelta

from tests.conftest import invite_user


def _q(i, v=0):
    return {"q": f"سؤال {i} صيغة {v}؟", "choices": ["أ", "ب", "ج", "د"], "answer": (i + v) % 4, "why": "لأن"}


def _lesson(title="درس الأرقام المحلية", n=3):
    return {"title": title, "minutes": 7, "summary": "ملخص", "explain": "فقرة أولى\n\nفقرة ثانية",
            "steps": [{"title": "اقرأ", "text": "اقرأ الخبر"}],
            "example": {"title": "مثال", "material": "نص المثال", "steps": ["خطوة"], "result": "الحكم: مضلل"},
            "practice": [{"concept": f"فكرة {i}", "variants": [_q(i, v) for v in range(3)]} for i in range(n)]}


def _setup(admin, make_client):
    t, _ = invite_user(admin, make_client, "teacher@example.com", ["teacher"])
    c = t.post("/api/classroom/classes", json={"name": "صف أ"}).json()
    s_in, _ = invite_user(admin, make_client, "in@example.com", ["trainee"])
    s_out, _ = invite_user(admin, make_client, "out@example.com", ["trainee"])
    assert s_in.post("/api/classroom/join", json={"code": c["join_code"]}).status_code == 200
    return t, c, s_in, s_out


def test_teacher_lesson_visible_only_to_own_class(admin, make_client):
    t, c, s_in, s_out = _setup(admin, make_client)
    # أقل من ثلاثة أسئلة يُرفض برسالة
    r = t.post("/api/classroom/lesson-editor", json={"data": _lesson(n=2), "class_ids": [c["id"]]})
    assert r.status_code == 422 and "3 أسئلة" in r.json()["detail"]
    # المدرّس لا يجعل درسه للجميع: يجب صف من صفوفه
    assert t.post("/api/classroom/lesson-editor", json={"data": _lesson(), "scope": "all"}).status_code == 422
    r = t.post("/api/classroom/lesson-editor", json={"data": _lesson(), "class_ids": [c["id"]]})
    assert r.status_code == 200, r.text
    key = r.json()["key"]
    assert key in {x["key"] for x in s_in.get("/api/classroom/lessons").json()}
    assert key not in {x["key"] for x in s_out.get("/api/classroom/lessons").json()}
    assert s_out.get(f"/api/classroom/lessons/{key}").status_code == 404
    # الطالب يحلّ الدرس المكتوب كالأصلي، ولا يصله الجواب قبل الإجابة
    d = s_in.get(f"/api/classroom/lessons/{key}").json()
    assert len(d["practice"]) == 3 and "answer" not in d["practice"][0]
    assert s_in.post(f"/api/classroom/lessons/{key}/check", json={"question": 0, "choice": 0}).status_code == 200
    # الطالب لا يفتح المحرّر؛ مدرّس آخر لا يعدّل درس غيره
    assert s_in.get("/api/classroom/lesson-editor").status_code == 403
    t2, _ = invite_user(admin, make_client, "t2@example.com", ["teacher"])
    assert t2.get(f"/api/classroom/lesson-editor/{key}").status_code == 403
    assert key not in {x["key"] for x in t2.get("/api/classroom/lesson-editor").json()["lessons"]}


def test_admin_edits_hides_and_resets_builtin_and_progress_survives(admin, make_client):
    t, c, s_in, _ = _setup(admin, make_client)
    lst = admin.get("/api/classroom/lesson-editor").json()
    assert lst["is_admin"] and {x["key"] for x in lst["lessons"] if x["kind"] == "builtin"} >= {"sift", "images"}
    s_in.post("/api/classroom/lessons/sift/check", json={"question": 0, "choice": 0})
    before = s_in.get("/api/classroom/lessons/sift").json()
    orig = admin.get("/api/classroom/lesson-editor/sift").json()
    assert orig["kind"] == "builtin" and not orig["edited"] and "answer" in orig["data"]["practice"][0]["variants"][0]
    new = {**orig["data"], "title": "SIFT بعد التعديل"}
    assert admin.put("/api/classroom/lesson-editor/sift", json={"data": new}).status_code == 200
    after = s_in.get("/api/classroom/lessons/sift").json()
    assert after["title"] == "SIFT بعد التعديل" and after["answered"] == before["answered"]  # الدرجة باقية
    # المدرّس لا يعدّل الأصلي، ولا يُحذف الأصلي
    assert t.put("/api/classroom/lesson-editor/sift", json={"data": new}).status_code == 403
    assert admin.delete("/api/classroom/lesson-editor/sift").status_code == 422
    # الإخفاء
    assert admin.post("/api/classroom/lesson-editor/sift/hide", json={"hidden": True}).json()["hidden"]
    assert "sift" not in {x["key"] for x in s_in.get("/api/classroom/lessons").json()}
    # «أرجع إلى النسخة الأصلية»: يظهر بعنوانه الأول، ودرجة الطالب كما هي
    assert admin.post("/api/classroom/lesson-editor/sift/reset").status_code == 200
    back = s_in.get("/api/classroom/lessons/sift").json()
    assert back["title"] == before["title"] and back["answered"] == before["answered"]


def test_admin_lesson_for_everyone(admin, make_client):
    _, _, s_in, s_out = _setup(admin, make_client)
    key = admin.post("/api/classroom/lesson-editor", json={"data": _lesson("درس للجميع"), "scope": "all"}).json()["key"]
    for s in (s_in, s_out):
        assert key in {x["key"] for x in s.get("/api/classroom/lessons").json()}


def test_delete_lesson_goes_to_trash_and_restores(admin, make_client):
    t, c, s_in, _ = _setup(admin, make_client)
    key = t.post("/api/classroom/lesson-editor", json={"data": _lesson(), "class_ids": [c["id"]]}).json()["key"]
    r = t.delete(f"/api/classroom/lesson-editor/{key}")
    assert r.status_code == 200 and r.json()["purge_at"]
    assert key not in {x["key"] for x in s_in.get("/api/classroom/lessons").json()}
    items = t.get("/api/classroom/trash").json()["items"]
    row = next(x for x in items if x["kind"] == "lesson")
    assert t.post(f"/api/classroom/trash/lesson/{row['id']}/restore").status_code == 200
    assert key in {x["key"] for x in s_in.get("/api/classroom/lessons").json()}


def test_delete_class_with_assignments_and_restore_together(admin, make_client):
    t, c, s_in, _ = _setup(admin, make_client)
    ex = [r["id"] for r in t.get("/api/classroom/exercises").json() if r["published"]][:1]
    a = t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "واجب 1", "exercise_ids": ex}).json()
    # الطالب لا يحذف؛ مدرّس آخر لا يحذف صف غيره
    assert s_in.delete(f"/api/classroom/classes/{c['id']}").status_code == 403
    t2, _ = invite_user(admin, make_client, "t2@example.com", ["teacher"])
    assert t2.delete(f"/api/classroom/classes/{c['id']}").status_code == 403
    # التمرين المستعمل في واجب لا يُحذف
    r = admin.delete(f"/api/classroom/exercises/{ex[0]}")
    assert r.status_code == 422 and "واجب 1" in r.json()["detail"]
    r = t.delete(f"/api/classroom/classes/{c['id']}")
    assert r.status_code == 200 and r.json()["with_assignments"] == 1
    assert t.get(f"/api/classroom/classes/{c['id']}").status_code == 404
    assert c["id"] not in [x["id"] for x in s_in.get("/api/classroom/classes").json()["enrolled"]]
    assert t.get(f"/api/classroom/assignments/{a['id']}").status_code == 404
    items = t.get("/api/classroom/trash").json()["items"]
    assert [x["kind"] for x in items] == ["class"]  # الواجب يعود مع صفه، فلا يظهر وحده
    # بعد حذف الصف (والواجب معه) يُحذف التمرين
    assert admin.delete(f"/api/classroom/exercises/{ex[0]}").status_code == 200
    r = t.post(f"/api/classroom/trash/class/{c['id']}/restore")
    assert r.status_code == 200 and r.json()["with_assignments"] == 1
    assert t.get(f"/api/classroom/assignments/{a['id']}").status_code == 200
    assert c["id"] in [x["id"] for x in s_in.get("/api/classroom/classes").json()["enrolled"]]


def test_assignment_delete_and_purge_after_30_days(admin, make_client, app_env):
    t, c, _, _ = _setup(admin, make_client)
    ex = [r["id"] for r in t.get("/api/classroom/exercises").json() if r["published"]][:1]
    a = t.post(f"/api/classroom/classes/{c['id']}/assignments", json={"title": "واجب قصير", "exercise_ids": ex}).json()
    assert t.delete(f"/api/classroom/assignments/{a['id']}").status_code == 200
    assert [x["title"] for x in t.get("/api/classroom/trash").json()["items"]] == ["واجب قصير"]
    from marsad.db import get_db, utcnow
    from marsad.classroom import trash
    from marsad.models.classroom import Assignment
    from sqlalchemy import select, update

    db = next(get_db())
    try:
        db.execute(update(Assignment).values(deleted_at=utcnow() - timedelta(days=31)))
        db.commit()
    finally:
        db.close()
    assert t.get("/api/classroom/trash").json()["items"] == []
    db = next(get_db())
    try:
        assert db.execute(select(Assignment).execution_options(include_deleted=True)).first() is None
        assert trash.purge_due(db) == 0
    finally:
        db.close()


def test_deleting_all_seed_exercises_does_not_reseed(admin, make_client):
    rows = admin.get("/api/classroom/exercises").json()
    for r in rows:
        assert admin.delete(f"/api/classroom/exercises/{r['id']}").status_code == 200
    assert admin.get("/api/classroom/exercises").json() == []
