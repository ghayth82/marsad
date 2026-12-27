"""بطاقة الشائعة ومكتب الاعتماد وخطة التحقق (Q3، الجولة الرابعة، 27 ديسمبر).

- «ما سيُنشر» قبل الاعتماد (E4، r5 #5): البطاقة والردود و«كيف تحققنا» من الاقتراح المنتظر، قراءة فقط.
- «راجعتُها كلها» في «قبل النشر»: ضغطة واحدة تعلّم ما ينطبق وتُكمل القائمة باسم المحرّر وفي السجل.
- المكتب يعدّ البنود التي تنطبق وحدها (لا «0 من 11» بجانب «0 من 5»).
- خطة التحقق: «افحص الرابط» يفحص رابط الشائعة لا رابط دليلنا (r1 #9)، ومعاملات «عدّلها» بأنواع عربية (r6 #6)،
  وحالة المساعد لتتقدّم «الخطة الأساسية» حين لا يكون جاهزًا (r2 P2-13).
"""

from __future__ import annotations

import pytest

from tests.conftest import invite_user


def _db():
    from marsad.db import get_db

    return next(get_db())


def _claim(client, text="وزارة الصحة تعلن إغلاق المدارس 30 يومًا بسبب فيروس جديد"):
    r = client.post("/api/claims", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _propose(client, cid, **kw):
    body = {"label": "مضلل", "evidence_grade": "مؤشر قوي", "explanation": "نفت الوزارة القرار في بيانها الرسمي، والإغلاق لم يحدث.", **kw}
    r = client.post(f"/api/claims/{cid}/verdict", json=body)
    assert r.status_code == 200, r.text
    return r.json()


# ---------- «ما سيُنشر» ----------

def test_approve_preview_shows_card_reply_and_howwe_before_approval(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    cid = _claim(j)
    _propose(j, cid, headline="لا قرار بإغلاق المدارس: الوزارة تنفي")
    vid = admin.get(f"/api/claims/{cid}").json()["proposals"][-1]["id"]
    r = admin.get(f"/api/claims/{cid}/approve-preview", params={"verdict_id": vid})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["verdict_id"] == vid and d["label"] == "مضلل" and d["headline"] == "لا قرار بإغلاق المدارس: الوزارة تنفي"
    assert "مضلل" in d["whatsapp"] and "يُتداول" in d["whatsapp"] and d["x_len"] <= 280
    assert d["card"]["truth"] and d["card"]["claim_short"]
    assert d["how"]["status"] == "template" and d["how"]["status_ar"].startswith("قالب") and d["how"]["text"]
    # قراءة فقط: لا شرح محفوظ ولا حكم معتمد بعد المعاينة
    from marsad.models.observatory import VerificationNote

    db = _db()
    try:
        assert db.query(VerificationNote).count() == 0
    finally:
        db.close()
    assert admin.get(f"/api/claims/{cid}").json()["has_approved"] is False
    # الاقتراح يحمل العنوان المقترح
    assert admin.get(f"/api/claims/{cid}").json()["proposals"][-1]["headline"] == "لا قرار بإغلاق المدارس: الوزارة تنفي"


def test_approve_preview_needs_pending_and_permission(admin, make_client):
    cid = _claim(admin)
    r = admin.get(f"/api/claims/{cid}/approve-preview")
    assert r.status_code == 422 and "لا اقتراح" in r.json()["detail"]
    t, _ = invite_user(admin, make_client, "t@example.com", ["trainee"]) if _has_role("trainee") else (None, None)
    if t is not None:
        assert t.get(f"/api/claims/{cid}/approve-preview").status_code in (403, 404)
    assert admin.get("/api/claims/999999/approve-preview").status_code == 404


def _has_role(key: str) -> bool:
    from marsad.models.accounts import Role

    db = _db()
    try:
        return db.query(Role).filter(Role.key == key).first() is not None
    finally:
        db.close()


# ---------- «راجعتُها كلها» وعدّ البنود ----------

@pytest.mark.prepublish_gate
def test_review_all_ticks_applicable_and_completes_then_approve(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    cid = _claim(j)
    _propose(j, cid)
    before = admin.get(f"/api/prepublish/claim/{cid}").json()
    app = [i for i in before["items"] if not i["na"]]
    na = [i for i in before["items"] if i["na"]]
    assert app and na  # بعض البنود «لا ينطبق» آليًا
    desk = admin.get("/api/claims/approval-desk").json()["rows"]
    row = next(r for r in desk if r["id"] == cid)
    assert row["prepublish"]["total"] == len(app) and row["prepublish"]["done"] == 0  # ما ينطبق فقط
    # الاعتماد قبل القائمة مرفوض
    vid = row["proposals"][0]["id"]
    assert admin.post(f"/api/claims/{cid}/approve", json={"approve": True, "verdict_id": vid}).status_code == 409
    r = admin.post(f"/api/prepublish/claim/{cid}/review-all")
    assert r.status_code == 200, r.text
    after = r.json()
    assert after["outcome"] == "completed" and after["ready"]
    assert all(i["done"] for i in after["items"] if not i["na"])
    assert not any(i["done"] for i in after["items"] if i["na"])  # «لا ينطبق» لا يُعلَّم
    assert any("راجع البنود كلها" in h["what"] for h in after["history"])
    acts = {x["action_ar"] for x in admin.get("/api/admin/audit", params={"action": "prepublish"}).json()}
    assert "«راجعتُها كلها» في قائمة «قبل النشر»" in acts
    ok = admin.post(f"/api/claims/{cid}/approve", json={"approve": True, "verdict_id": vid})
    assert ok.status_code == 200, ok.text


def test_review_all_keeps_colleague_ticks(admin, make_client):
    j, jid = invite_user(admin, make_client, "j@example.com", ["journalist"])
    cid = _claim(j)
    _propose(j, cid)
    first = next(i for i in admin.get(f"/api/prepublish/claim/{cid}").json()["items"] if not i["na"])
    j.post(f"/api/prepublish/claim/{cid}/tick", json={"key": first["key"], "done": True})
    after = admin.post(f"/api/prepublish/claim/{cid}/review-all").json()
    kept = next(i for i in after["items"] if i["key"] == first["key"])
    assert kept["done"] and kept["by"] == "j"  # ما علّمه الزميل يبقى باسمه


# ---------- خطة التحقق ----------

def test_link_step_uses_rumour_link_not_our_evidence(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    cid = _claim(j, "وزارة التربية تعلن تعطيل المدارس غدًا بسبب المنخفض")
    r = j.post(f"/api/claims/{cid}/evidence", json={"kind": "official", "title": "بيان الوزارة ينفي التعطيل",
                                                    "url": "https://moe.gov.jo/ar/node/1", "grade": "مؤشر قوي"})
    assert r.status_code == 200, r.text
    p = j.post(f"/api/claims/{cid}/plans", json={"basic": True}).json()
    assert "link_check" not in [s["tool"] for s in p["steps"]]  # لا رابط في الشائعة نفسها
    # رابط «أصل الشائعة» (حيث نُشرت) يُفحص
    j.post(f"/api/claims/{cid}/evidence", json={"kind": "link", "title": "المنشور كما وصل", "url": "https://bit.ly/x1",
                                               "data": {"role": "origin"}})
    j.post(f"/api/claims/{cid}/plans/{p['id']}/close")
    p2 = j.post(f"/api/claims/{cid}/plans", json={"basic": True}).json()
    step = next(s for s in p2["steps"] if s["tool"] == "link_check")
    assert step["params"]["url"] == "https://bit.ly/x1"


def test_tool_fields_are_typed_arabic_choices(admin):
    from marsad.agents import tools as T

    cat = {t["key"]: t for t in admin.get("/api/agents").json()["tools"]}
    mode = cat["link_check"]["fields"]["mode"]
    assert mode["type"] == "choice" and [c[0] for c in mode["choices"]] == ["direct", "archive", "offline"]
    assert mode["choices"][2][1] == "دون فتح"
    assert all("direct" not in v and "yyyy" not in v for t in cat.values() for v in t["params"].values())  # لا رموز إنجليزية
    w = cat["weather"]["fields"]
    assert w["date"]["type"] == "date" and w["place"]["type"] == "place" and w["lat"].get("advanced")
    assert cat["seen_before"]["fields"]["media_id"]["type"] == "media"
    assert any(c["name"] == "عمّان" for c in T.cities())


def test_weather_step_fills_coordinates_from_city(app_env, monkeypatch):
    from marsad.agents import tools as T
    from marsad.deskx import weather as w

    got = {}

    def fake(db, lat, lon, day, place=""):
        got.update(lat=lat, lon=lon, day=day, place=place)
        return {"status": "ok", "verdict": "ممطر", "lines": [], "source_name": "Open-Meteo", "terms": ""}

    monkeypatch.setattr(w, "check", fake)
    monkeypatch.setattr(T, "check_tool", lambda *a, **k: None)
    db = _db()
    try:
        out = T._run_weather(db, None, {"place": "إربد", "date": "2026-12-20"}, None, None, {})
    finally:
        db.close()
    assert got["lat"] == 32.55 and got["lon"] == 35.85 and got["place"] == "إربد" and "ممطر" in out["summary"]
    with pytest.raises(T.ToolError, match="اختر المكان"):
        T._run_weather(None, None, {"place": "مكان غير معروف", "date": "2026-12-20"}, None, None, {})


def test_plans_payload_has_assistant_state_media_and_cities(admin, make_client):
    cid = _claim(admin)
    d = admin.get(f"/api/claims/{cid}/plans").json()
    assert d["assistant"]["ready"] is False and "غير جاهز" in d["assistant"]["reason"]
    assert d["media"] == [] and any(c["name"] == "عمّان" for c in d["cities"])
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    dj = j.get(f"/api/claims/{cid}/plans").json()
    assert "assistant" in dj and isinstance(dj["media"], list)
    # محرك وهمي مفعّل افتراضيًا: صار جاهزًا
    r = admin.post("/api/engines", json={"name": "وهمي", "provider": "fake", "model": "fake-model", "options": {}})
    eid = r.json()["id"]
    admin.put("/api/engines/settings/current", json={"default_engine_id": eid, "mode": "single", "enabled": True})
    assert admin.get(f"/api/claims/{cid}/plans").json()["assistant"]["ready"] is True
    admin.put("/api/engines/settings/current", json={"default_engine_id": eid, "mode": "single", "enabled": False})
    st = admin.get(f"/api/claims/{cid}/plans").json()["assistant"]
    assert st["ready"] is False and "متوقف" in st["reason"]


# ---------- صفحة الدعوة ----------

def test_invite_info_prefills_name_typed_by_admin(admin, make_client):
    r = admin.post("/api/admin/users", json={"email": "sara@example.com", "full_name": "سارة", "roles": [{"key": "journalist"}]})
    tok = r.json()["invite_token"]
    c = make_client()
    d = c.post("/api/invite/info", json={"token": tok}).json()
    assert d["full_name"] == "سارة" and d["learner"] is False
    assert c.post("/api/invite/info", json={"token": "x" * 40}).json() == {"learner": False}  # رابط غير صالح: لا شيء


def test_prepublish_record_survives_howwe_template_after_approval(admin, make_client):
    """بعد الاعتماد يُكتب «كيف تحققنا» بالقالب فتتغيّر البصمة؛ سجل «قبل النشر» يبقى «تجاوزها» لا «لم تُستعمل»."""
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    cid = _claim(j)
    _propose(j, cid)
    assert admin.post(f"/api/prepublish/claim/{cid}/override", json={"reason": "خبر عاجل راجعه المناوب"}).status_code == 200
    vid = admin.get(f"/api/claims/{cid}").json()["proposals"][-1]["id"]
    assert admin.post(f"/api/claims/{cid}/approve", json={"approve": True, "verdict_id": vid}).status_code == 200
    assert admin.get(f"/api/claims/{cid}/howwe").json()["available"]
    rec = admin.get(f"/api/prepublish/claim/{cid}").json()
    assert rec["outcome"] == "override" and not rec["stale"]
    # تصحيح جديد ينتظر: القائمة تُطلب من جديد
    _propose(j, cid, label="مفبرك", correction_reason="ظهر دليل على أن الصورة مصنوعة")
    assert admin.get(f"/api/prepublish/claim/{cid}").json()["stale"] is True
