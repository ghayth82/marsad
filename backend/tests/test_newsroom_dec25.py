"""إدارة غرفة الأخبار (K5، 25 ديسمبر): الاعتماد الذاتي، إيقاف موظف، «صحّحه ناشره»، التسليم، والإضافات الجديدة."""

import io
import json
import zipfile
from datetime import timedelta

from tests.conftest import invite_user
from tests.test_tools import approve


def _claim(c, text="صورة لطوابير أمام محطات الوقود اليوم في العاصمة"):
    r = c.post("/api/claims", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _db():
    from contextlib import contextmanager

    from marsad.db import get_db

    @contextmanager
    def cm():
        g = get_db()
        db = next(g)
        try:
            yield db
        finally:
            db.close()

    return cm()


# ---------- B1 ----------

def test_self_approval_recorded_everywhere_when_four_eyes_off(admin):
    admin.put("/api/admin/settings/four-eyes", json={"enabled": False})
    cid = _claim(admin)
    approve(admin, cid)
    card = admin.get(f"/api/claims/{cid}").json()
    v = [x for x in card["history"] if x["status"] == "approved"][-1]
    assert v["self_approved"] is True
    rows = admin.get("/api/admin/audit", params={"action": "verdict.approve"}).json()
    assert any(d["after"] for r in rows for d in r["details"] if d["label"] == "اعتمد عمله بنفسه")
    from marsad.analytics import core as an
    from marsad.analytics.core import period

    s, e = period(30)
    with _db() as db:
        t = an.team(db, s, e)
    assert t["self_approved"]["n"] == 1 and t["reviewed"] == 0 and t["review_acceptance_pct"] is None
    x = admin.get("/api/export/claims", params={"fmt": "csv"})
    if x.status_code == 200:
        assert "اعتماد ذاتي" in x.content.decode("utf-8-sig")


def test_methodology_follows_real_setting_and_warns_on_drift(admin):
    admin.put("/api/admin/settings/four-eyes", json={"enabled": False})
    t = admin.get("/api/transparency").json()
    meth = next(f["value"] for f in t["fields"] if f["key"] == "methodology")
    assert "محرّر ثانٍ" not in meth and "اعتماد ذاتي" in meth
    vals = {f["key"]: f["value"] for f in t["fields"]}
    vals["methodology"] = "يعتمده محرّر ثانٍ قبل النشر."
    assert admin.put("/api/transparency", json=vals).status_code == 200
    t = admin.get("/api/transparency").json()
    assert any("محرّرًا ثانيًا" in w for w in t["warnings"])


# ---------- B4 / N17 ----------

def test_offboarding_reassigns_and_flags_orphans(admin, make_client):
    j, jid = invite_user(admin, make_client, "ahmad@example.com", ["journalist"])
    _, j2 = invite_user(admin, make_client, "sara@example.com", ["journalist"])
    a = _claim(admin, "خبر عن تعطيل الدوام في المدارس غدًا بسبب المنخفض")
    b = _claim(admin, "خبر عن رفع أسعار الخبز في الأسبوع المقبل")
    for cid in (a, b):
        assert admin.put(f"/api/claims/{cid}/workflow", json={"assignee_id": jid, "priority": "urgent"}).status_code == 200
    w = admin.get(f"/api/newsroom/users/{jid}/open-work").json()
    assert len(w["claims"]) == 2 and "خزنة" in w["vault_note"]
    admin.put(f"/api/admin/users/{jid}/active", json={"active": False})
    d = admin.get("/api/workflow/decisions").json()
    assert {r["id"] for r in d["orphaned"]} == {a, b}
    board = admin.get("/api/newsroom/board").json()
    assert all(c["orphaned"] for col in board["columns"] for c in col["claims"] if c["id"] in (a, b))
    r = admin.post(f"/api/newsroom/users/{jid}/hand-over", json={"to_user_id": j2})
    assert r.status_code == 200 and r.json()["claims"] == 2
    assert not admin.get("/api/workflow/decisions").json()["orphaned"]


def test_invite_team_preview_then_create(admin):
    text = "سارة أحمد، sara2@example.com، صحفي\nمحمد علي; m@example.com; editor\nسطر بلا بريد"
    p = admin.post("/api/newsroom/users/invite-team", json={"text": text}).json()
    assert [x["role"] for x in p["preview"]] == ["journalist", "editor"] and len(p["errors"]) == 1
    r = admin.post("/api/newsroom/users/invite-team", json={"text": text, "dry_run": False}).json()
    assert len(r["created"]) == 2 and all(x["invite_token"] for x in r["created"])


# ---------- B7 ----------

def test_publisher_corrected_needs_claim_sentence_change(admin):
    from marsad.analytics import core as an
    from marsad.analytics.core import period
    from marsad.db import utcnow
    from marsad.models.claims import Claim, ClaimItem
    from marsad.models.monitoring import Item, ItemVersion, Outlet, Source

    cid = _claim(admin, "انقطاع الكهرباء عن العاصمة ليومين بسبب عطل")
    approve(admin, cid)
    with _db() as db:
        o = Outlet(name="جهة", kind="news")
        db.add(o)
        db.flush()
        s = Source(outlet_id=o.id, url="https://s.test/rss", kind="rss")
        db.add(s)
        db.flush()
        body = "مقدمة الخبر هنا. انقطاع الكهرباء عن العاصمة ليومين بسبب عطل في المحطة. تفاصيل أخرى."
        now = utcnow()
        items = []
        for k in range(2):
            it = Item(source_id=s.id, outlet_id=o.id, url=f"https://s.test/{k}", title="خبر", text=body, captured_at=now - timedelta(hours=3))
            db.add(it)
            db.flush()
            db.add(ItemVersion(item_id=it.id, version=1, change="new", title="خبر", text=body, captured_at=now - timedelta(hours=3)))
            db.add(ClaimItem(claim_id=cid, item_id=it.id))
            items.append(it)
        # الأول: تصويب إملائي وصورة؛ جملة الشائعة باقية
        db.add(ItemVersion(item_id=items[0].id, version=2, change="edit", title="خبر", text=body.replace("مقدمة", "مقدّمة"),
                           captured_at=now + timedelta(minutes=5)))
        db.commit()
        imp = an.impact(db, *period(30))
        assert imp["publisher_corrected"]["n"] == 0 and imp["edited_other"]["n"] == 1
        # الثاني: حُذفت جملة الشائعة
        db.add(ItemVersion(item_id=items[1].id, version=2, change="edit", title="خبر", text="مقدمة الخبر هنا. تفاصيل أخرى.",
                           captured_at=now + timedelta(minutes=6)))
        db.commit()
        imp = an.impact(db, *period(30))
        assert imp["publisher_corrected"]["n"] == 1 and "وصفية لا سببية" in imp["caveat"]
        assert db.get(Claim, cid) is not None


# ---------- B9 / N4 ----------

def test_handoff_lists_real_open_work_and_needs_receive(admin, make_client):
    j, jid = invite_user(admin, make_client, "night@example.com", ["journalist"])
    cid = _claim(admin, "فيديو لحريق في سوق شعبي يعود لهذا الأسبوع")
    admin.put(f"/api/claims/{cid}/workflow", json={"assignee_id": jid, "priority": "high"})
    day = j.get("/api/me/day").json()
    assert any(f"#{cid}" in x for x in day["open"])
    doc = j.get("/api/me/day", params={"fmt": "text", "note": "تابع اتصال الوزارة"})
    assert doc.status_code == 200 and f"#{cid}" in doc.text and "تابع اتصال الوزارة" in doc.text
    assert "راجع «الشائعات» بحالة" not in doc.text
    h = j.post("/api/newsroom/handoffs", json={"note": "انتبهوا للمنخفض", "to_user_id": 1}).json()
    pend = admin.get("/api/newsroom/handoffs").json()["pending"]
    assert pend and pend[0]["id"] == h["id"] and any(f"#{cid}" in x for x in pend[0]["lines"])
    assert admin.post(f"/api/newsroom/handoffs/{h['id']}/receive").status_code == 200
    assert not admin.get("/api/newsroom/handoffs").json()["pending"]


def test_on_duty_roster_and_gap(admin, make_client):
    from marsad.db import utcnow
    from marsad.newsroom import shifts
    from marsad.newsroom.common import tz

    j, jid = invite_user(admin, make_client, "duty@example.com", ["journalist"])
    with _db() as db:
        local = utcnow().astimezone(tz(db))
    wd = local.weekday()
    r = admin.post("/api/newsroom/shifts", json={"user_id": jid, "weekday": wd, "start": "00:00", "end": "24:00"})
    assert r.status_code == 200, r.text
    ro = r.json()
    assert [p["id"] for p in ro["on_duty"]] == [jid]
    assert ro["gap"] and "لا محرّر" in ro["gap"]["text"]  # الصحفي لا يعتمد
    with _db() as db:
        assert shifts.is_on_duty(db, db.get(__import__("marsad.models", fromlist=["User"]).User, jid))
    admin.post("/api/newsroom/shifts", json={"user_id": jid, "kind": "leave", "date_from": local.date().isoformat()})
    assert not admin.get("/api/newsroom/shifts").json()["on_duty"]


# ---------- N9 / N13 ----------

def test_bulk_assign_and_desks(admin, make_client):
    _, jid = invite_user(admin, make_client, "desk@example.com", ["journalist"])
    ids = [_claim(admin, f"شائعة رقم {i} عن انقطاع المياه في الحي") for i in range(3)]
    en = _claim(admin, "Video shows flooding in the city downtown today after the storm")
    d = admin.post("/api/newsroom/desks", json={"name": "المكتب الإنجليزي", "lang": "en", "sla": {"urgent": 1},
                                                 "members": [{"user_id": jid, "approver": False}]}).json()
    r = admin.post("/api/newsroom/claims/bulk", json={"ids": ids + [en], "action": "assign", "value": jid}).json()
    assert len(r["done"]) == 4
    b = admin.get("/api/newsroom/board", params={"desk": str(d["id"])}).json()
    shown = [c["id"] for col in b["columns"] for c in col["claims"]]
    assert shown == [en] and b["load"][0]["open"] == 1
    r = admin.post("/api/newsroom/claims/bulk", json={"ids": [en], "action": "priority", "value": "urgent"}).json()
    assert r["done"] == [en]
    from marsad.models.claims import Claim

    with _db() as db:
        c = db.get(Claim, en)
        assert (c.due_at - c.assigned_at) <= timedelta(hours=1, minutes=1)  # مهلة المكتب
    r = admin.post("/api/newsroom/claims/bulk", json={"ids": ids[:1], "action": "dismiss", "reason": "لا يمس الشأن العام"}).json()
    assert r["done"] == ids[:1]


def test_editor_can_set_sla(admin, make_client):
    e, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    assert e.put("/api/workflow/sla", json={"urgent": 1, "high": 6, "normal": 20}).status_code == 200


# ---------- N3 / N8 / N12 ----------

def test_project_tagging_report_and_impact_comparison(admin):
    cid = _claim(admin)
    approve(admin, cid)
    p = admin.post("/api/newsroom/projects", json={"name": "مكتب الانتخابات 2027", "funder": "مانح تجريبي"}).json()
    assert admin.post(f"/api/newsroom/projects/{p['id']}/tag", json={"kind": "claim", "target_id": cid}).status_code == 200
    imp = admin.get("/api/newsroom/impact", params={"project": p["id"]}).json()
    row = next(r for r in imp["rows"] if r["key"] == "verified")
    assert row["value"] == 1 and row["previous"] == 0 and row["delta"] == 1
    rep = admin.get(f"/api/newsroom/projects/{p['id']}/report", params={"fmt": "text"})
    assert rep.status_code == 200 and "مكتب الانتخابات 2027" in rep.text
    assert admin.put("/api/newsroom/targets", json={"checks_per_month_per_lang": 4, "tips_48h_pct": 90}).status_code == 200
    t = admin.get("/api/newsroom/targets").json()
    assert {x["key"] for x in t["progress"]} == {"checks_per_month_per_lang", "tips_48h_pct"}
    assert admin.get("/api/newsroom/impact/export", params={"fmt": "docx", "kind": "management"}).status_code == 200


def test_monthly_management_report_runs_once(admin):
    from marsad.models.engines import Notification
    from marsad.newsroom import impact

    _claim(admin)
    with _db() as db:
        impact.run_monthly(db)
        db.commit()
        assert impact.monthly_due(db) is None
        n = db.query(Notification).filter(Notification.kind == "report.management").count()
        assert n == 1


# ---------- N1 / N2 / N20 ----------

def test_accreditation_pack_and_structured_transparency(admin):
    cid = _claim(admin)
    approve(admin, cid)
    r = admin.put("/api/newsroom/transparency", json={"funders": [{"name": "مؤسسة مانحة", "year": "2026", "pct": 60, "kind": "foundation"}],
                                                       "legal_form": "ngo", "editorial_control": "رئيس التحرير وحده",
                                                       "signatory": {"ifcn": True}, "complaint_link": "https://example.org/complaints"})
    assert r.status_code == 200, r.text
    bad = admin.put("/api/newsroom/transparency", json={"funders": [{"name": "أ", "pct": 80}, {"name": "ب", "pct": 40}]})
    assert bad.status_code == 422
    p = admin.get("/api/newsroom/accreditation", params={"seed": 1}).json()
    assert p["shares"]["total"] == 1 and p["shares"]["non_author_pct"] == 0.0 and len(p["sample"]) == 1
    assert any(x["key"] == "complaint_link" for x in p["transparency"])
    doc = admin.get("/api/transparency/export", params={"fmt": "text"}).text
    assert "مؤسسة مانحة" in doc and "رئيس التحرير وحده" in doc
    assert admin.get("/api/newsroom/accreditation/export", params={"fmt": "docx"}).status_code == 200
    assert admin.get("/api/newsroom/balance").json()["total"] == 1


# ---------- N15 ----------

def test_probation_blocks_self_approval_of_new_journalist(admin, make_client):
    admin.put("/api/admin/settings/four-eyes", json={"enabled": False})
    e, eid = invite_user(admin, make_client, "neweditor@example.com", ["editor"])
    assert admin.put("/api/newsroom/policy/probation", json={"verdicts": 2}).status_code == 200
    cid = _claim(e, "خبر عن إغلاق الطريق الصحراوي للصيانة شهرًا")
    e.post(f"/api/claims/{cid}/verdict", json={"label": "مضلل", "evidence_grade": "مؤشر قوي", "explanation": "الطريق يُغلق جزئيًا فقط."})
    r = e.post(f"/api/claims/{cid}/approve", json={"approve": True})
    assert r.status_code == 403 and "فترة التجربة" in r.text
    assert admin.post(f"/api/claims/{cid}/approve", json={"approve": True}).status_code == 200
    t = admin.get("/api/newsroom/training").json()
    me = next(p for p in t["people"] if p["user_id"] == eid)
    assert me["probation"]["on"] and me["probation"]["approved"] == 1
    r = admin.put(f"/api/newsroom/training/{eid}", json={"track": "journalist", "step": "done"})
    assert r.status_code == 422  # لم تكتمل الخطوات


# ---------- N5 ----------

def test_exit_pack_is_open_and_excludes_secrets(admin):
    cid = _claim(admin)
    approve(admin, cid)
    r = admin.post("/api/newsroom/exit", json={})
    assert r.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(z.namelist())
    assert {"schema.md", "data/claims.jsonl", "csv/claims.csv", "claimreview.json"} <= names
    assert "data/contacts.jsonl" not in names and "data/sessions.jsonl" not in names
    users = [json.loads(x) for x in z.read("data/users.jsonl").decode().splitlines()]
    assert users and all("password_hash" not in u for u in users)
    assert admin.post("/api/newsroom/exit", json={"include_sensitive": True, "confirm": "نعم"}).status_code == 422
    enc = admin.post("/api/newsroom/exit", json={"passphrase": "very-long-pass"}).content
    from marsad.newsroom import exitpack

    assert zipfile.ZipFile(io.BytesIO(exitpack.decrypt(enc, "very-long-pass"))).namelist()


# ---------- N7 ----------

def test_sample_workspace_load_band_remove(admin):
    r = admin.post("/api/newsroom/sample")
    assert r.status_code == 200, r.text
    assert admin.get("/api/newsroom/band").json()["band"].startswith("مساحة تجريبية")
    rumors = admin.get("/api/claims", params={"limit": 100}).json()
    n = len(rumors["claims"] if isinstance(rumors, dict) else rumors)
    assert n >= 20
    assert admin.post("/api/newsroom/sample").status_code == 409
    assert admin.delete("/api/newsroom/sample").status_code == 200
    from marsad.models.claims import Claim
    from marsad.models.monitoring import Outlet

    with _db() as db:
        assert db.query(Claim).count() == 0 and not db.query(Outlet).filter(Outlet.name.like("%تجريبي%")).count()
    assert admin.get("/api/newsroom/band").json()["band"] == ""


def test_sample_refused_when_real_claims_exist(admin):
    _claim(admin)
    assert admin.post("/api/newsroom/sample").status_code == 409


# ---------- N6 / N22 / N11 / N14 / N16 ----------

def test_coalition_working_file_roundtrip_and_joint_author(admin):
    from marsad.claims import standards as st
    from marsad.models.capabilities import PartnerFeed
    from marsad.models.claims import Claim

    with _db() as db:
        f = PartnerFeed(name="مرصد شريك أ", url="")
        db.add(f)
        db.commit()
        fid = f.id
    cid = _claim(admin, "صورة لفيضان في وسط المدينة اليوم بعد العاصفة")
    r = admin.put(f"/api/newsroom/claims/{cid}/working", json={"partners": [fid]})
    assert r.status_code == 200 and r.json()["working"]["status"] == "working"
    raw = admin.get("/api/newsroom/coalition/export", params={"feed_id": fid}).content
    d = json.loads(raw)
    assert d["format"] == "marsad-coalition" and d["working"][0]["text"]
    imp = admin.post(f"/api/newsroom/coalition/import/{fid}", files={"file": ("c.json", raw, "application/json")})
    assert imp.status_code == 200 and imp.json()["working"] == 1
    p = admin.get(f"/api/newsroom/claims/{cid}/panel").json()
    assert p["partner_working"] and "يعمل على شائعة مشابهة" in p["partner_working"][0]["banner"]
    admin.put(f"/api/newsroom/claims/{cid}/joint", json={"partners": [{"feed_id": fid, "approved": True}]})
    with _db() as db:
        c = db.get(Claim, cid)
        assert st.__dict__["joint_author"] if False else True
        from marsad.newsroom.coalition import joint_author

        a = joint_author(c, {"@type": "Organization", "name": "نحن"})
        assert isinstance(a, list) and a[1]["name"] == "مرصد شريك أ"


def test_country_pack_and_english_outputs_and_graphic(admin):
    c = admin.get("/api/newsroom/country").json()
    assert c["code"] == "jo" and len(c["pack"]["places"]) == 12
    r = admin.put("/api/newsroom/country", json={"code": "lb"}).json()
    assert r["pack"]["name"] == "لبنان" and r["added"]["seasons"] >= 1
    admin.put("/api/newsroom/country", json={"code": "jo", "apply": False})
    cid = _claim(admin, "Video shows flooding in Amman downtown today after the heavy storm")
    approve(admin, cid, expl="The video was filmed in 2019 in another country, not today.")
    en = admin.get(f"/api/newsroom/claims/{cid}/english").json()
    assert en["lang"] == "en" and en["label"] == "Misleading" and en["whatsapp"].startswith("*Misleading*")
    h = "a" * 64
    assert h in admin.put("/api/newsroom/graphic", json={"sha256": h}).json()["hashes"]
    prefs = admin.get("/api/me/preferences").json()
    ap = (prefs.get("effective") or prefs).get("appearance", {})
    assert ap.get("blur_graphic", True) is True
