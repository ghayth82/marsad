"""سجل العمليات بلغة مفهومة: الاسم والفاعل والهدف والتفاصيل والتصفية والتصدير."""

from marsad.audit_view import ACTIONS, action_ar
from tests.conftest import invite_user


def test_every_recorded_action_has_arabic_name():
    import re
    from pathlib import Path

    root = Path(__file__).parents[1] / "marsad"
    keys = set()
    for p in root.rglob("*.py"):
        t = p.read_text(encoding="utf-8")
        keys |= set(re.findall(r'record\([^,]+, [^,]+, "([a-z_]+(?:\.[a-z_]+)+)"', t))
        keys |= set(re.findall(r'"([a-z_]+\.[a-z_]+)" if [^"]+ else "([a-z_]+\.[a-z_]+)"', t) and
                    [k for pair in re.findall(r'"([a-z_]+\.[a-z_]+)" if [^"]+ else "([a-z_]+\.[a-z_]+)"', t) for k in pair])
    missing = sorted(k for k in keys if k not in ACTIONS)
    assert not missing, missing
    assert action_ar("verdict.approve") == "اعتماد حكم"


def test_audit_readable_and_filtered(admin, make_client):
    j, jid = invite_user(admin, make_client, "j@example.com", ["journalist"])
    cid = j.post("/api/claims", json={"text": "صورة لطوابير أمام محطات الوقود اليوم"}).json()["id"]
    j.post(f"/api/claims/{cid}/verdict", json={"label": "مضلل", "evidence_grade": "مؤشر قوي", "explanation": "شرح كافٍ للحكم هنا."})
    admin.put("/api/admin/settings/four-eyes", json={"enabled": False})
    rows = admin.get("/api/admin/audit").json()
    v = next(r for r in rows if r["action"] == "verdict.propose")
    assert v["action_ar"] == "اقتراح حكم" and v["actor"] == "j" and v["target"].startswith("شائعة «صورة لطوابير")
    assert any(d["label"] == "الحكم" and d["after"] == "مضلل" for d in v["details"])
    s = next(r for r in rows if r["action"] == "setting.change")
    assert s["target"] == "قاعدة «المراجعة الثنائية»" and any(d["after"] == "لا" for d in s["details"])
    mine = admin.get("/api/admin/audit", params={"actor_id": jid}).json()
    assert mine and all(r["actor_id"] == jid for r in mine)
    only = admin.get("/api/admin/audit", params={"action": "verdict"}).json()
    assert only and all(r["action"].startswith("verdict.") for r in only)
    from datetime import datetime
    from zoneinfo import ZoneInfo

    # الفلتر بتاريخ عمّان، و«at» بالتوقيت العالمي: نحوّل كي لا يفشل الفحص قرب منتصف الليل
    today = datetime.fromisoformat(rows[0]["at"]).astimezone(ZoneInfo("Asia/Amman")).date().isoformat()
    assert admin.get("/api/admin/audit", params={"start": today, "end": today}).json()  # «إلى» تشمل اليوم كله
    r = admin.get("/api/admin/audit", params={"start": "2026-12-09", "end": "2026-12-01"})
    assert r.status_code == 422 and "بدّل" in r.json()["detail"]
    meta = admin.get("/api/admin/audit/meta").json()
    assert any(g["label"] == "الأحكام" for g in meta["groups"]) and any(p["id"] == jid for p in meta["people"])
    x = admin.get("/api/admin/audit/export", params={"fmt": "csv"})
    assert x.status_code == 200 and "اقتراح حكم" in x.content.decode("utf-8-sig")
    assert j.get("/api/admin/audit").status_code == 403


def test_new_role_without_english_key(admin):
    r = admin.post("/api/admin/roles", json={"name_ar": "مدقق صور", "permissions": ["monitor.view"]})
    assert r.status_code == 200 and r.json()["key"] == "mdqq_swr"
    r2 = admin.post("/api/admin/roles", json={"name_ar": "مدقق صور", "permissions": ["monitor.view"]})
    assert r2.json()["key"] == "mdqq_swr_2"
    assert admin.post("/api/admin/roles", json={"name_ar": "", "permissions": ["monitor.view"]}).status_code == 422
