"""التنبيهات لكل مستخدم: الموجّه لصاحبه وحده، والعام لمن تخصه صلاحياته، والقراءة لكل واحد على حدة."""

from __future__ import annotations

from tests.conftest import invite_user


def _add(**kw):
    from marsad.db import get_db
    from marsad.models.engines import Notification

    db = next(get_db())
    n = Notification(**kw)
    db.add(n)
    db.commit()
    nid = n.id
    db.close()
    return nid


def test_assignment_alert_reaches_only_the_assignee(admin, make_client):
    sara, sara_id = invite_user(admin, make_client, "sara@example.com", ["journalist"])
    omar, _ = invite_user(admin, make_client, "omar@example.com", ["journalist"])
    cid = admin.post("/api/claims", json={"text": "ادّعاء للتجربة يحتاج تحققًا سريعًا"}).json()["id"]
    assert admin.put(f"/api/claims/{cid}/workflow", json={"assignee_id": sara_id}).status_code == 200

    mine = sara.get("/api/me/notifications").json()
    assert mine["unread"] == 1
    n = mine["items"][0]
    assert n["link"] == f"/claims/{cid}" and f"/claims/{cid}" not in n["text"] and "أُسندت إليك" in n["text"]
    # زميلها والمدير لا يريان تنبيه الإسناد
    assert omar.get("/api/me/notifications").json()["items"] == []
    assert all(x["kind"] != "workflow.assigned" for x in admin.get("/api/me/notifications").json()["items"])
    assert all(x["kind"] != "workflow.assigned" for x in admin.get("/api/engines/notifications").json())
    # لا يقرأ أحد تنبيه غيره
    assert omar.post(f"/api/me/notifications/{n['id']}/read").status_code == 404
    assert sara.post(f"/api/me/notifications/{n['id']}/read").status_code == 200
    after = sara.get("/api/me/notifications").json()
    assert after["unread"] == 0 and after["items"][0]["read"] is True


def test_broadcast_alerts_follow_permissions_and_read_per_user(admin, make_client):
    editor, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    journalist, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    src = _add(kind="source.error", text="توقف رصد المصدر «س»: خطأ 500")
    bak = _add(kind="backup.failed", text="فشلت النسخة الاحتياطية «يومية»: لا مساحة")
    tip = _add(kind="tip.new", text="📨 بلاغ جديد T1: صورة\n/tips")

    ids = lambda c: {x["id"] for x in c.get("/api/me/notifications").json()["items"]}
    assert ids(admin) >= {src, bak, tip}
    assert src in ids(editor) and tip in ids(editor) and bak not in ids(editor)
    assert ids(journalist) == {tip}  # الصحفي لا يدير المصادر ولا النسخ
    t = next(x for x in journalist.get("/api/me/notifications").json()["items"] if x["id"] == tip)
    assert t["link"] == "/tools/tips" and "/tips" not in t["text"]
    s = next(x for x in admin.get("/api/me/notifications").json()["items"] if x["id"] == src)
    assert s["link"] == "/sources"
    # قراءة العام عند واحد لا تخفيه عن غيره
    assert journalist.post(f"/api/me/notifications/{tip}/read").status_code == 200
    assert journalist.get("/api/me/notifications").json()["unread"] == 0
    assert tip in {x["id"] for x in editor.get("/api/me/notifications?all=false").json()["items"]}
    assert journalist.post(f"/api/me/notifications/{bak}/read").status_code == 404
    # «قرأتها كلها»
    assert admin.post("/api/me/notifications/read-all").json()["count"] >= 3
    assert admin.get("/api/me/notifications").json()["unread"] == 0


def test_getting_started_counts_this_user_only(admin, make_client):
    sara, _ = invite_user(admin, make_client, "sara@example.com", ["journalist"])
    admin.post("/api/claims", json={"text": "ادّعاء سجّله المدير وحده للتجربة"})
    _add(kind="x", text="y")
    assert sara.get("/api/me/getting-started").json() == {"sources": 0, "items": 0, "claims": 0, "media": 0}
    assert admin.get("/api/me/getting-started").json()["claims"] == 1
    # «اقرأ أول خبر»: علامة في تفضيلات المستخدم تُضبط حين يفتح القارئ أول مرة
    assert sara.patch("/api/me/preferences", json={"first_item_read": True}).status_code == 200
    assert sara.get("/api/me/getting-started").json()["items"] == 1
    assert admin.get("/api/me/getting-started").json()["items"] == 0
