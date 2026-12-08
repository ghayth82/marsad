"""مراجعة الأحكام: تعديل نص ادّعاء محكوم، الاقتراحات المختلفة، الرفض بسبب، التنبيهات، والعينان الأربع بمستخدم واحد."""

from tests.conftest import invite_user


def _propose(c, cid, label="مضلل", grade="مؤشر قوي", reason=""):
    return c.post(f"/api/claims/{cid}/verdict", json={"label": label, "evidence_grade": grade,
                                                       "explanation": "شرح كافٍ للحكم المقترح هنا.", "correction_reason": reason})


def test_sole_admin_self_approves_with_warning(admin):
    cid = admin.post("/api/claims", json={"text": "صورة لطوابير أمام محطات الوقود اليوم"}).json()["id"]
    assert _propose(admin, cid).status_code == 200
    r = admin.post(f"/api/claims/{cid}/approve", json={})
    assert r.status_code == 200 and "المراجعة الثنائية" in r.json()["warning"]


def test_edit_text_reopens_approved_verdict(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    cid = j.post("/api/claims", json={"text": "ارتفاع سعر الخبز إلى 10 قروش اليوم"}).json()["id"]
    _propose(j, cid)
    assert ed.post(f"/api/claims/{cid}/approve", json={}).status_code == 200
    # تصويب مسافة أو تشكيل لا يعيد الفتح
    r = j.put(f"/api/claims/{cid}", json={"text": "ارتفاع  سعر الخبز إلى 10 قروش اليوم"}).json()
    assert not r.get("verdict_reopened") and r["status"] == "verdict"
    # رقم مختلف يعيد الحكم إلى المراجعة ويبقي السجل
    r = j.put(f"/api/claims/{cid}", json={"text": "ارتفاع سعر الخبز إلى 100 قرش اليوم"}).json()
    assert r["verdict_reopened"] and "بانتظار المراجعة" in r["message"] and r["status"] == "proposed"
    c = admin.get(f"/api/claims/{cid}").json()
    assert [h["status"] for h in c["history"]] == ["reopened", "proposed"] and not c["has_approved"]
    assert any(n["kind"] == "verdict.reopened" for n in ed.get("/api/me/notifications").json()["items"])
    assert ed.post(f"/api/claims/{cid}/approve", json={}).status_code == 200


def test_disagreeing_proposals_need_explicit_choice(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    k, _ = invite_user(admin, make_client, "k@example.com", ["journalist"])
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    cid = j.post("/api/claims", json={"text": "قرار بإغلاق طريق المطار ثلاثة أيام"}).json()["id"]
    _propose(j, cid, "مضلل")
    _propose(k, cid, "مفبرك")
    c = ed.get(f"/api/claims/{cid}").json()
    assert c["disagreement"] is True and len(c["proposals"]) == 2
    # المحرّر نُبّه بأن حكمًا ينتظره
    assert any(n["kind"] == "verdict.pending" for n in ed.get("/api/me/notifications").json()["items"])
    first = c["proposals"][0]["id"]
    r = ed.post(f"/api/claims/{cid}/approve", json={"verdict_id": first})
    assert r.status_code == 409 and r.json()["disagreement"] and len(r.json()["proposals"]) == 2
    r = ed.post(f"/api/claims/{cid}/approve", json={"verdict_id": first, "resolve_others": True})
    assert r.status_code == 200 and r.json()["verdict"]["label"] == "مضلل"
    hist = ed.get(f"/api/claims/{cid}").json()["history"]
    assert [h["status"] for h in hist] == ["approved", "superseded"] and hist[1]["note"]
    assert any(n["kind"] == "verdict.approved" for n in j.get("/api/me/notifications").json()["items"])
    assert any(n["kind"] == "verdict.rejected" for n in k.get("/api/me/notifications").json()["items"])


def test_reject_needs_reason_and_notifies_proposer(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    cid = j.post("/api/claims", json={"text": "صورة لفيضان في وسط العاصمة صباح اليوم"}).json()["id"]
    _propose(j, cid)
    r = ed.post(f"/api/claims/{cid}/approve", json={"approve": False})
    assert r.status_code == 422 and "سبب" in r.json()["detail"]
    r = ed.post(f"/api/claims/{cid}/approve", json={"approve": False, "note": "الدليل غير كافٍ"})
    assert r.status_code == 200 and r.json()["status"] == "investigating"
    n = [x for x in j.get("/api/me/notifications").json()["items"] if x["kind"] == "verdict.rejected"]
    assert n and "الدليل غير كافٍ" in n[0]["text"]


def test_priority_change_notifies_assignee(admin, make_client):
    j, jid = invite_user(admin, make_client, "j@example.com", ["journalist"])
    cid = admin.post("/api/claims", json={"text": "إغلاق المدارس في كل المحافظات غدًا"}).json()["id"]
    admin.put(f"/api/claims/{cid}/workflow", json={"assignee_id": jid, "priority": "normal"})
    admin.put(f"/api/claims/{cid}/workflow", json={"priority": "urgent"})
    texts = [n["text"] for n in j.get("/api/me/notifications").json()["items"]]
    assert any("«عاجل»" in t for t in texts)


def test_needs_decision_card(admin, make_client):
    j, jid = invite_user(admin, make_client, "j@example.com", ["journalist"])
    k, _ = invite_user(admin, make_client, "k@example.com", ["journalist"])
    a = j.post("/api/claims", json={"text": "صورة لطوابير أمام محطات الوقود اليوم"}).json()["id"]
    b = j.post("/api/claims", json={"text": "قرار بإغلاق طريق المطار ثلاثة أيام"}).json()["id"]
    _propose(j, a)
    _propose(j, b, "مضلل")
    _propose(k, b, "مفبرك")
    c = admin.post("/api/claims", json={"text": "إغلاق المدارس في كل المحافظات غدًا"}).json()["id"]
    admin.put(f"/api/claims/{c}/workflow", json={"assignee_id": jid, "due_at": "2026-01-01T00:00:00+00:00"})
    d = admin.get("/api/workflow/decisions").json()
    assert [x["id"] for x in d["pending"]] == [a] and [x["id"] for x in d["disagreements"]] == [b]
    assert [x["id"] for x in d["overdue"]] == [c] and d["total"] == 3
    assert j.get("/api/workflow/decisions").status_code == 403
