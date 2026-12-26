"""O3 (26 ديسمبر): خادم MCP للقراءة فقط على ‎/api/mcp — المصافحة والأدوات والحماية والظهور والحد والسجل والقفل السريع."""

import json

import pytest
from fastapi.testclient import TestClient

from tests.conftest import invite_user
from tests.test_tools import approve

NAME = "أحمد سليم الخطيب"
PHONE = "0791234567"
URL = "/api/mcp"


@pytest.fixture(autouse=True)
def _fresh_rate(monkeypatch):
    from marsad.org import public_api

    monkeypatch.setattr(public_api, "_reads", {})


def db_session():
    from marsad.db import get_db

    return next(get_db())


def raw(client):
    """طلب دون ترويسة الواجهة: كما يأتي من أداة الذكاء الاصطناعي."""
    return lambda method, url, **kw: TestClient.request(client, method, url, **kw)


def rpc(req, tok, method, params=None, mid=1, **kw):
    body = {"jsonrpc": "2.0", "id": mid, "method": method}
    if params is not None:
        body["params"] = params
    h = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    h.update(kw.pop("headers", {}))
    return req("POST", URL, headers=h, content=json.dumps(body), **kw)


def call(req, tok, name, args):
    r = rpc(req, tok, "tools/call", {"name": name, "arguments": args})
    assert r.status_code == 200, r.text
    return r.json()["result"]


def _claim(admin, text, expl, label="مفبرك", url=""):
    cid = admin.post("/api/claims", json={"text": text}).json()["id"]
    approve(admin, cid, label=label, expl=expl)
    if url:
        assert admin.put(f"/api/claims/{cid}/published-url", json={"url": url}).status_code == 200
    return cid


def _enable(admin, on=True):
    r = admin.put("/api/admin/mcp", json={"enabled": on})
    assert r.status_code == 200, r.text
    return r.json()


def _mcp_token(admin, owner_id=None, name="Claude عند غيث"):
    r = admin.post("/api/admin/mcp/tokens", json={"name": name, "owner_id": owner_id})
    assert r.status_code == 200, r.text
    return r.json()


def test_handshake_initialize_list_call_and_notifications(admin, make_client):
    _enable(admin)
    tok = _mcp_token(admin)["token"]
    req = raw(make_client())
    r = rpc(req, tok, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
    assert r.status_code == 200, r.text
    res = r.json()["result"]
    assert res["protocolVersion"] == "2025-06-18" and res["serverInfo"]["name"] == "marsad" and "tools" in res["capabilities"]
    # نسخة لا نعرفها: نعيد أحدث ما ندعمه
    assert rpc(req, tok, "initialize", {"protocolVersion": "1999-01-01"}).json()["result"]["protocolVersion"] == "2025-11-25"
    # إشعار: 202 دون جسم
    n = req("POST", URL, headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
            content=json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}))
    assert n.status_code == 202 and not n.content
    tools = rpc(req, tok, "tools/list").json()["result"]["tools"]
    names = {t["name"] for t in tools}
    assert names == {"search_verdicts", "check_claim", "get_verdict", "recent_verdicts", "list_prebunks"}
    assert all(t["annotations"]["readOnlyHint"] and t["inputSchema"]["type"] == "object" for t in tools)
    assert rpc(req, tok, "ping").json()["result"] == {}
    assert rpc(req, tok, "nope/x").json()["error"]["code"] == -32601
    assert rpc(req, tok, "tools/call", {"name": "delete_everything"}).json()["error"]["code"] == -32602
    # دفعة رسائل (نسخة 2025-03-26)
    b = req("POST", URL, headers={"Authorization": f"Bearer {tok}"},
            content=json.dumps([{"jsonrpc": "2.0", "id": 7, "method": "ping"}, {"jsonrpc": "2.0", "method": "notifications/x"}]))
    assert b.status_code == 200 and b.json() == [{"jsonrpc": "2.0", "id": 7, "result": {}}]
    # JSON مكسور، ونسخة بروتوكول في الترويسة لا ندعمها، وGET (لا بث)
    assert req("POST", URL, headers={"Authorization": f"Bearer {tok}"}, content=b"{oops").json()["error"]["code"] == -32700
    assert rpc(req, tok, "ping", headers={"MCP-Protocol-Version": "1990-01-01"}).status_code == 400
    assert req("GET", URL, headers={"Authorization": f"Bearer {tok}"}).status_code == 405
    # من صفحة متصفح على موقع آخر: مرفوض
    assert rpc(req, tok, "ping", headers={"Origin": "https://evil.example"}).status_code == 403


def test_auth_off_by_default_no_token_wrong_scope_revoked(admin, make_client):
    req = raw(make_client())
    tok = _mcp_token(admin)["token"]
    off = rpc(req, tok, "tools/list")
    assert off.status_code == 403 and "مطفأة" in off.json()["error"]["message"]
    _enable(admin)
    r = rpc(req, None, "tools/list")
    assert r.status_code == 401 and "Bearer" in r.headers.get("www-authenticate", "")
    assert rpc(req, "mrs_wrong", "tools/list").status_code == 401
    other = admin.post("/api/api-access/tokens", json={"name": "شريك", "scopes": ["verdicts.read"]}).json()["token"]
    w = rpc(req, other, "tools/list")
    assert w.status_code == 403 and "MCP" in w.json()["error"]["message"]
    # رمز MCP لا يفتح الواجهة البرمجية v1
    assert req("GET", "/api/v1/verdicts", headers={"Authorization": f"Bearer {tok}"}).status_code == 403
    tid = admin.get("/api/admin/mcp").json()["tokens"][0]["id"]
    assert admin.delete(f"/api/api-access/tokens/{tid}").status_code == 200
    rv = rpc(req, tok, "tools/list")
    assert rv.status_code == 401 and "ملغى" in rv.json()["error"]["message"]
    _enable(admin, False)
    # صحفي دون «api.manage» لا يرى الإعداد ولا يغيّره
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.get("/api/admin/mcp").status_code == 403 and j.put("/api/admin/mcp", json={"enabled": True}).status_code == 403


def test_visibility_only_approved_public_scrubbed(admin, make_client):
    _enable(admin)
    open_ = _claim(admin, f"منشور يقول إن الكهرباء ستنقطع غدًا عن مدينة الزرقاء كلها {PHONE}",
                   f"شركة الكهرباء نفت انقطاع الكهرباء. نشره المواطن {NAME}.", url="https://news.example.org/a/1")
    secret = _claim(admin, "سرّي: الكهرباء في الزرقاء ستُقطع بسبب ديون وزير سابق", "التحقيق مستمر في وثائق الكهرباء.")
    private = _claim(admin, "جارنا في الزرقاء يقول إن الكهرباء لن تعود قبل أسبوع", "الكهرباء عادت بعد ساعة.")
    linked = _claim(admin, "وثيقة تقول إن الكهرباء في الزرقاء ستُخصخص الشهر المقبل", "الوثيقة مزوّرة ولا أصل لها.")
    pending = admin.post("/api/claims", json={"text": "الكهرباء في الزرقاء ستُقطع ثلاثة أيام متتالية الأسبوع المقبل"}).json()["id"]
    case = admin.post("/api/cases", json={"title": "تحقيق الكهرباء"}).json()["id"]
    from marsad.models.claims import Claim, Evidence

    db = db_session()
    db.get(Claim, secret).meta = {**(db.get(Claim, secret).meta or {}), "confidential": True}
    db.get(Claim, private).meta = {**(db.get(Claim, private).meta or {}), "private_people": True}
    db.add(Evidence(claim_id=linked, case_id=case, kind="note", title="ملاحظة داخلية سرية", note="مصدرنا في الشركة"))
    db.commit()
    db.close()
    tok = _mcp_token(admin)["token"]
    req = raw(make_client())
    res = call(req, tok, "search_verdicts", {"query": "الكهرباء الزرقاء"})
    ids = [v["id"] for v in res["structuredContent"]["verdicts"]]
    assert ids == [open_], ids
    blob = json.dumps(res, ensure_ascii=False)
    assert PHONE not in blob and NAME not in blob and "غيث" not in blob and "مصدرنا" not in blob
    v = res["structuredContent"]["verdicts"][0]
    assert v["article_url"] == "https://news.example.org/a/1" and v["ref"] and "بتوقيت" in v["approved_ar"]
    import re

    assert re.search(r"\d{1,2}/\d{1,2}/\d{4}", v["approved_ar"])
    assert "اعتُمد في" in res["content"][0]["text"]
    # بحث باسم الشخص العادي المُجهَّل: لا نتيجة
    assert call(req, tok, "search_verdicts", {"query": NAME})["structuredContent"]["verdicts"] == []
    # recent، get، check_claim: القاعدة نفسها
    rec = [x["id"] for x in call(req, tok, "recent_verdicts", {"days": 7})["structuredContent"]["verdicts"]]
    assert open_ in rec and not {secret, private, linked, pending} & set(rec)
    for hidden in (secret, private, linked, pending, 999999):
        g = call(req, tok, "get_verdict", {"id": hidden})
        assert g["isError"] and "لا حكم" in g["content"][0]["text"]
    g = call(req, tok, "get_verdict", {"id": open_})
    assert not g["isError"] and g["structuredContent"]["verdict"]["label"] == "مفبرك"
    chk = call(req, tok, "check_claim", {"text": "منشور يقول إن الكهرباء ستنقطع غدًا عن مدينة الزرقاء كلها"})
    assert [x["id"] for x in chk["structuredContent"]["matches"]] == [open_]
    assert "نعم" in chk["content"][0]["text"]
    none = call(req, tok, "check_claim", {"text": "صورة لقرش ضخم يسبح في شوارع العقبة بعد الأمطار"})
    assert none["structuredContent"]["matches"] == [] and "لا يعني أن الخبر صحيح" in none["content"][0]["text"]
    bad = call(req, tok, "check_claim", {"text": "قصير"})
    assert bad["isError"]


def test_public_page_link_from_public_base(admin, make_client):
    _enable(admin)
    cid = _claim(admin, "صورة متداولة لفيضان في وسط عمّان التقطت هذا الأسبوع", "الصورة من عام 2015 في مدينة أخرى.")
    from marsad.claims.core import current_verdict
    from marsad.core.public_page import BASE_KEY
    from marsad.deskx import pages
    from marsad.models.claims import Claim
    from marsad.models.deskx import VerdictPage
    from marsad.rbac.service import set_setting

    db = db_session()
    set_setting(db, BASE_KEY, "https://fact.example.org")
    set_setting(db, pages.PAGES_KEY, {"verdict_pages": True})
    c = db.get(Claim, cid)
    db.add(VerdictPage(claim_id=cid, token="tok123abc", status="active", verdict_id=current_verdict(c, approved_only=True).id))
    db.commit()
    db.close()
    tok = _mcp_token(admin)["token"]
    v = call(raw(make_client()), tok, "get_verdict", {"id": cid})["structuredContent"]["verdict"]
    assert v["page_url"] == "https://fact.example.org/public/v/tok123abc"


def test_prebunks_only_approved(admin, make_client):
    _enable(admin)
    from marsad.models.reach import Prebunk

    db = db_session()
    db.add(Prebunk(title="صور قديمة للثلوج", technique="", text=f"كل شتاء تعود صور ثلوج قديمة. اتصل على {PHONE} للاستفسار.",
                   status="approved", token="pbtok1"))
    db.add(Prebunk(title="مسودة لم تُعتمد", text="نص المسودة الذي لم يُعتمد بعد.", status="draft"))
    db.commit()
    db.close()
    tok = _mcp_token(admin)["token"]
    res = call(raw(make_client()), tok, "list_prebunks", {})
    titles = [p["title"] for p in res["structuredContent"]["prebunks"]]
    assert titles == ["صور قديمة للثلوج"] and PHONE not in json.dumps(res, ensure_ascii=False)


def test_rate_limit_per_token(admin, make_client, monkeypatch):
    from marsad.org import public_api

    monkeypatch.setattr(public_api, "READS_PER_MINUTE", 3)
    _enable(admin)
    tok = _mcp_token(admin)["token"]
    tok2 = _mcp_token(admin, name="رمز ثانٍ")["token"]
    req = raw(make_client())
    for _ in range(3):
        assert rpc(req, tok, "ping").status_code == 200
    r = rpc(req, tok, "ping")
    assert r.status_code == 429 and r.headers["retry-after"] == "60"
    assert rpc(req, tok2, "ping").status_code == 200  # الحد لكل رمز


def test_every_call_audited(admin, make_client):
    _enable(admin)
    tok = _mcp_token(admin)["token"]
    req = raw(make_client())
    call(req, tok, "search_verdicts", {"query": "المدارس"})
    call(req, tok, "get_verdict", {"id": 5})
    rows = admin.get("/api/admin/audit", params={"action": "mcp"}).json()
    calls = [r for r in rows if r["action"] == "mcp.call"]
    assert len(calls) == 2 and all(r["action_ar"] == "استعلام من أداة ذكاء اصطناعي (MCP)" for r in calls)
    blob = json.dumps(calls, ensure_ascii=False)
    assert "search_verdicts" in blob and "المدارس" in blob and "رمز وصول «Claude عند غيث»" in blob
    sett = [r for r in admin.get("/api/admin/audit").json() if r["action"] == "setting.change"]
    assert any("MCP" in r["target"] for r in sett)


def test_quick_lock_and_disabled_owner_block_token(admin, make_client):
    _enable(admin)
    j, jid = invite_user(admin, make_client, "rana@example.com", ["journalist"])
    tok = _mcp_token(admin, owner_id=jid, name="Claude عند رنا")["token"]
    req = raw(make_client())
    assert rpc(req, tok, "tools/list").status_code == 200
    assert j.post("/api/me/quick-lock", json={"hide": True}).status_code == 200
    r = rpc(req, tok, "tools/list")
    assert r.status_code == 403 and "القفل السريع" in r.json()["error"]["message"]
    acts = [x["action"] for x in admin.get("/api/admin/audit").json()]
    assert "mcp.blocked" in acts
    # بلا صاحب محدد: صاحبه من أنشأه (المدير) — قفله يوقفه
    tok2 = _mcp_token(admin, name="رمز المدير")["token"]
    assert rpc(req, tok2, "ping").status_code == 200
    view = admin.get("/api/admin/mcp").json()
    row = next(t for t in view["tokens"] if t["name"] == "Claude عند رنا")
    assert row["owner_id"] == jid and row["owner"] == "rana"
    # تغيير صاحب الرمز إلى المدير: لم يعد قفل رنا يوقفه
    assert admin.put(f"/api/admin/mcp/tokens/{row['id']}/owner", json={"owner_id": None}).status_code == 200
    assert rpc(req, tok, "ping").status_code == 200


def test_admin_view_configs_and_try(admin):
    v = admin.get("/api/admin/mcp").json()
    assert v["enabled"] is False and v["url"].endswith("/api/mcp")
    oc = json.loads(v["configs"]["opencode"])
    assert oc["mcp"]["marsad"]["type"] == "remote" and oc["mcp"]["marsad"]["oauth"] is False
    cd = json.loads(v["configs"]["claude_desktop"])
    assert "mcp-remote" in cd["mcpServers"]["marsad"]["args"]
    assert json.loads(v["configs"]["claude_code"])["mcpServers"]["marsad"]["type"] == "http"
    t = admin.post("/api/admin/mcp/try").json()
    assert {x["name"] for x in t["tools"]} >= {"check_claim"} and t["warnings"]
    created = admin.post("/api/admin/mcp/tokens", json={"name": "opencode"}).json()
    # الرمز في متغير بيئة لا في ملف الإعداد (27 ديسمبر، r3 #10)
    assert created["token"] not in created["configs"]["opencode"] and created["token"] in created["configs"]["env_windows"]
    assert created["scopes"] == ["mcp.read"]
    # الأداة لا تكتب شيئًا: لا أداة كتابة في القائمة
    assert not [x for x in t["tools"] if not x["annotations"]["readOnlyHint"]]
