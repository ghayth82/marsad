"""اختبارات انحدار لملاحظات المراجعة الأمنية (الفريق ف4)."""

from tests.conftest import invite_user


def _db():
    from marsad.db import get_db

    return next(get_db())


def _case_evidence(owner_client, owner_id, title="The informant John Doe met the minister on Friday"):
    from marsad.models.claims import Evidence

    case_id = owner_client.post("/api/cases", json={"title": "قضية سرية"}).json()["id"]
    db = _db()
    e = Evidence(case_id=case_id, kind="note", title=title, note="confidential", added_by=owner_id)
    db.add(e)
    db.commit()
    eid = e.id
    db.close()
    return case_id, eid


# ---------- 1) طلبات المحركات لا تكشف أدلة القضايا ----------

def test_engine_batches_do_not_leak_case_evidence(admin, make_client):
    from tests.test_engines import add_engine

    e1 = add_engine(admin, "fake", output={"translation": "ترجمة", "source_lang": "en"})
    admin.put("/api/engines/settings/current", json={"default_engine_id": e1, "mode": "single"})
    j1, u1 = invite_user(admin, make_client, "j1@example.com", ["journalist"])
    j2, _ = invite_user(admin, make_client, "j2@example.com", ["journalist"])
    case_id, eid = _case_evidence(j1, u1)
    assert j2.get(f"/api/translate/evidence/{eid}").status_code == 404
    r = j1.post(f"/api/translate/evidence/{eid}", json={"target": "ar"})
    assert r.status_code == 200, r.text

    # الزميل خارج القضية لا يرى الطلب في القائمة ولا بالرقم
    assert j2.get("/api/engines/batches").json() == []
    mine = j1.get("/api/engines/batches").json()
    assert len(mine) == 1 and "informant" in mine[0]["preview"]
    bid = mine[0]["id"]
    assert j2.get(f"/api/engines/batches/{bid}").status_code == 404
    assert j2.post(f"/api/engines/batches/{bid}/decision", json={"output": {"translation": "x"}}).status_code == 404
    assert "informant" in j1.get(f"/api/engines/batches/{bid}").json()["input"]["text"]

    from marsad.models.engines import EngineBatch

    db = _db()
    b = db.get(EngineBatch, bid)
    assert b.case_id == case_id and b.private and b.created_by == u1
    db.close()

    # مدير المحركات (ليس عضوًا في القضية) يرى الحالة دون المحتوى
    lst = admin.get("/api/engines/batches").json()
    assert lst[0]["hidden"] and "informant" not in lst[0]["preview"]
    d = admin.get(f"/api/engines/batches/{bid}").json()
    assert d["input"] == {} and d["hidden"] and all(r["output"] is None for r in d["runs"])
    assert "informant" not in str(d)
    assert admin.post(f"/api/engines/batches/{bid}/decision", json={"output": {"translation": "x"}}).status_code == 404

    # عضو أُضيف إلى القضية يراه
    j3, u3 = invite_user(admin, make_client, "j3@example.com", ["journalist"])
    assert j3.get(f"/api/engines/batches/{bid}").status_code == 404
    r = j1.post(f"/api/cases/{case_id}/members", json={"user_id": u3, "access": "view"})
    assert r.status_code == 200, r.text
    assert j3.get(f"/api/engines/batches/{bid}").status_code == 200
    assert any(b["id"] == bid for b in j3.get("/api/engines/batches").json())


def test_engine_lab_runs_are_private_but_claim_batches_shared(admin, make_client):
    from tests.test_engines import add_engine

    e1 = add_engine(admin, "fake", output={"translation": "ترجمة", "source_lang": "en"})
    admin.put("/api/engines/settings/current", json={"default_engine_id": e1, "mode": "single"})
    j1, _ = invite_user(admin, make_client, "j1@example.com", ["journalist"])
    j2, _ = invite_user(admin, make_client, "j2@example.com", ["journalist"])
    r = j1.post("/api/engines/runs", json={"task": "translate", "input": {"text": "secret lab text", "target": "العربية"}})
    assert r.status_code == 200, r.text
    bid = r.json()["batch_id"]
    assert j2.get(f"/api/engines/batches/{bid}").status_code == 404
    assert all(b["id"] != bid for b in j2.get("/api/engines/batches").json())
    assert j1.get(f"/api/engines/batches/{bid}").status_code == 200


# ---------- 5) الترجمة: الصلاحية وعدم التكرار ----------

def test_translate_choose_needs_permission_and_no_duplicate_batch(admin, make_client, monkeypatch):
    from tests.test_engines import add_engine
    from tests.test_journalist_desk import _item

    e1 = add_engine(admin, "fake", output={"translation": "ترجمة", "source_lang": "en"})
    admin.put("/api/engines/settings/current", json={"default_engine_id": e1, "mode": "single"})
    iid = _item()

    # طلب جارٍ: الضغط مرة ثانية لا يبدأ طلبًا جديدًا
    from marsad.engines import service as engines

    monkeypatch.setattr(engines, "execute_batch", lambda bid: None)
    a = admin.post(f"/api/translate/item/{iid}", json={})
    b = admin.post(f"/api/translate/item/{iid}", json={})
    assert a.status_code == b.status_code == 200
    assert a.json()["id"] == b.json()["id"] and b.json()["status"] == "pending"
    from marsad.models.engines import EngineBatch
    from sqlalchemy import func, select

    db = _db()
    assert db.scalar(select(func.count()).select_from(EngineBatch)) == 1
    db.close()


def test_translate_choose_forbidden_without_engine_or_claim_permission(admin, make_client):
    from tests.test_engines import add_engine
    from tests.test_journalist_desk import _item

    e1 = add_engine(admin, "fake", output={"translation": "ترجمة", "source_lang": "en"})
    admin.put("/api/engines/settings/current", json={"default_engine_id": e1, "mode": "single"})
    iid = _item()
    assert admin.post(f"/api/translate/item/{iid}", json={}).status_code == 200
    assert admin.get(f"/api/translate/item/{iid}").json()["translation"]["status"] == "ready"
    # دور يرى المرصد دون محركات ولا ادعاءات
    from marsad.rbac.service import effective_permissions  # noqa: F401

    r = admin.post("/api/admin/roles", json={"key": "reader_only", "name_ar": "قارئ فقط", "permissions": ["monitor.view"]})
    assert r.status_code == 200, r.text
    reader, _ = invite_user(admin, make_client, "reader@example.com", ["reader_only"])
    assert reader.get(f"/api/translate/item/{iid}").status_code == 200
    assert reader.post(f"/api/translate/item/{iid}/choose", json={"text": "تعديل"}).status_code == 403


# ---------- 6) محرك تعذّر بين عدة محركات ----------

def test_translate_view_lists_failed_engines(admin):
    from tests.test_engines import add_engine
    from tests.test_journalist_desk import _item

    e1 = add_engine(admin, "جيد", output={"translation": "ترجمة", "source_lang": "en"})
    e2 = add_engine(admin, "معطل", fail="انقطع الاتصال")
    admin.put("/api/engines/settings/current", json={"default_engine_id": e1, "mode": "multi", "multi_engine_ids": [e1, e2]})
    iid = _item()
    r = admin.post(f"/api/translate/item/{iid}", json={})
    assert r.status_code == 200, r.text
    t = admin.get(f"/api/translate/item/{iid}").json()["translation"]
    assert t["status"] == "ready", t
    assert [f["engine"] for f in t["failed_engines"]] == ["معطل"]


# ---------- 2) ملف النقل يعيد تشفير دفتر المصادر وأسرار الروابط ----------

def test_transfer_rekeys_contacts_and_webhooks(admin, make_client, tmp_path, monkeypatch):
    import os

    from sqlalchemy import create_engine, text

    from marsad import crypto, transfer
    from marsad.db import get_engine
    from tests.conftest import ADMIN, Client

    pw = "user-password-1"
    j, jid = invite_user(admin, make_client, "src@example.com", ["journalist"], password=pw)
    cid = j.post("/api/contacts", json={"name": "مصدر سري للنقل", "notes": "ملاحظة خاصة"}).json()["id"]
    claim = admin.post("/api/claims", json={"text": "ادّعاء مرتبط بمصدر للنقل بين الأجهزة"}).json()["id"]
    assert j.post(f"/api/contacts/{cid}/log", json={"method": "call", "note": "مكالمة سرية"}).status_code == 200
    r = j.post(f"/api/contacts/{cid}/links", json={"kind": "claim", "target_id": claim, "note": "ربط سري"})
    assert r.status_code == 200, r.text
    from marsad.db import get_db
    from marsad.models.org import Webhook

    db = next(get_db())
    db.add(Webhook(url="https://hooks.example/x", secret_enc=crypto.encrypt("hook-secret"), events=[], created_by=None))
    db.commit()
    db.close()

    bundle = tmp_path / "نقل.marsad"
    transfer.export_bundle(get_engine(), bundle, "عبارة-مرور-طويلة-2026")
    get_engine().dispose()
    url = os.environ.get("MARSAD_TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'server.db'}"
    if url.startswith("postgresql"):
        eng = create_engine(url)
        with eng.begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        eng.dispose()
    monkeypatch.setenv("MARSAD_HOME", str(tmp_path / "server"))
    monkeypatch.setenv("MARSAD_DATABASE_URL", url)
    monkeypatch.setenv("MARSAD_SECRET_KEY", "another-master-key-for-the-server")
    from marsad.config import get_settings

    get_settings.cache_clear()
    from marsad.db import init_engine, migrate

    eng = init_engine(url)
    migrate()
    transfer.import_bundle(eng, bundle, "عبارة-مرور-طويلة-2026")

    from marsad.main import create_app

    c = Client(create_app())
    c.__enter__()
    try:
        assert c.post("/api/auth/login", json={"email": "src@example.com", "password": pw}).status_code == 200
        d = c.get(f"/api/contacts/{cid}").json()
        assert d["name"] == "مصدر سري للنقل"
        assert "مكالمة سرية" in str(d) and "ربط سري" in str(d)
        assert c.get("/api/contacts").json()["contacts"][0]["name"] == "مصدر سري للنقل"
        db = next(get_db())
        assert crypto.decrypt(db.query(Webhook).one().secret_enc) == "hook-secret"
        db.close()
    finally:
        c.__exit__(None, None, None)


def test_contact_entity_link_needs_monitor_view(admin, make_client):
    from marsad.models.analysis import Entity

    r = admin.post("/api/admin/roles", json={"key": "contacts_only", "name_ar": "دفتر فقط", "permissions": ["contacts.use"]})
    assert r.status_code == 200, r.text
    u, _ = invite_user(admin, make_client, "co@example.com", ["contacts_only"])
    db = _db()
    e = Entity(name="وزير", norm="وزير", kind="person")
    db.add(e)
    db.commit()
    eid = e.id
    db.close()
    cid = u.post("/api/contacts", json={"name": "مصدر"}).json()["id"]
    assert u.post(f"/api/contacts/{cid}/links", json={"kind": "entity", "target_id": eid}).status_code == 403


# ---------- 3) طلب معلومات مشترك: الزميل يحدّث الحالة فقط ----------

def test_foi_shared_request_cannot_be_taken_over(admin, make_client):
    j1, u1 = invite_user(admin, make_client, "j1@example.com", ["journalist"])
    j2, _ = invite_user(admin, make_client, "j2@example.com", ["journalist"])
    r = j1.post("/api/foi", json={"authority": "وزارة", "subject": "موضوع سري", "shared": True})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert r.json()["mine"] is True
    assert j2.get(f"/api/foi/{rid}").json()["mine"] is False
    r = j2.put(f"/api/foi/{rid}", json={"authority": "x", "subject": "hijacked", "shared": False, "deadline_days": 365})
    assert r.status_code == 403 and "صاحبه" in r.json()["detail"]
    assert j2.delete(f"/api/foi/{rid}").status_code == 403
    got = j1.get(f"/api/foi/{rid}").json()
    assert got["subject"] == "موضوع سري" and got["shared"] is True and got["deadline_days"] == 30
    # الزميل يحدّث الحالة والرد والمرفقات
    assert j2.post(f"/api/foi/{rid}/status", json={"status": "answered", "reply_text": "رد الجهة"}).status_code == 200
    a = j2.post(f"/api/foi/{rid}/attachments", files={"file": ("رد.html", b"<script>alert(1)</script>", "text/html")})
    assert a.status_code == 200, a.text
    d = j1.get(f"/api/foi/{rid}/attachments/0")
    assert d.status_code == 200 and d.headers["x-content-type-options"] == "nosniff"
    assert "attachment" in d.headers["content-disposition"]


def test_foi_case_link_requires_case_membership(admin, make_client):
    j1, u1 = invite_user(admin, make_client, "j1@example.com", ["journalist"])
    j2, _ = invite_user(admin, make_client, "j2@example.com", ["journalist"])
    case_id = j1.post("/api/cases", json={"title": "قضية j1"}).json()["id"]
    assert j2.post("/api/foi", json={"authority": "وزارة", "subject": "س", "case_id": case_id}).status_code == 404
    assert j2.post("/api/foi", json={"authority": "وزارة", "subject": "س", "case_id": 9999}).status_code == 404
    r = j1.post("/api/foi", json={"authority": "وزارة", "subject": "س", "case_id": case_id})
    assert r.status_code == 200 and r.json()["case_id"] == case_id
    rid = r.json()["id"]
    # التعديل دون حقل القضية لا يفك الربط
    r = j1.put(f"/api/foi/{rid}", json={"authority": "وزارة المالية", "subject": "س"})
    assert r.status_code == 200 and r.json()["case_id"] == case_id
    other = j2.post("/api/cases", json={"title": "قضية j2"}).json()["id"]
    assert j1.put(f"/api/foi/{rid}", json={"authority": "و", "subject": "س", "case_id": other}).status_code == 404


def test_foi_and_contacts_lists_are_paged(admin, make_client):
    j1, _ = invite_user(admin, make_client, "j1@example.com", ["journalist"])
    for i in range(3):
        j1.post("/api/foi", json={"authority": f"جهة {i}", "subject": f"موضوع {i}"})
        j1.post("/api/contacts", json={"name": f"مصدر {i}"})
    r = j1.get("/api/foi", params={"limit": 2})
    assert r.headers["x-total-count"] == "3" and len(r.json()["requests"]) == 2 and r.json()["total"] == 3
    assert len(j1.get("/api/foi", params={"limit": 2, "offset": 2}).json()["requests"]) == 1
    r = j1.get("/api/contacts", params={"limit": 2})
    assert r.headers["x-total-count"] == "3" and len(r.json()["contacts"]) == 2
    assert len(j1.get("/api/contacts", params={"limit": 2, "offset": 2}).json()["contacts"]) == 1


# ---------- 4) اسم الجهة على الصفحات العامة ----------

def test_org_display_name_blocks_academic_names_everywhere(admin):
    from marsad.core import exports
    from marsad.core.branding import org_display_name
    from marsad.models import User
    from marsad.observatory import bulletin
    from marsad.org import corrections
    from marsad.rbac.service import set_setting

    db = _db()
    actor = db.query(User).first()
    assert org_display_name(db) == "مرصد التحقق"
    for bad in ("جامعة مؤتة", "معهد الاعلام الأردني", "Mutah University", "Jordan  Media Institute"):
        set_setting(db, "org.name", bad, actor)
        db.commit()
        assert org_display_name(db) == "مرصد التحقق", bad
        assert exports.context(db).org == ""
        for html in (bulletin.public_html(db, []), corrections.public_html(db)):
            assert "مؤت" not in html and "Mutah" not in html and "الاعلام الأردني" not in html
    set_setting(db, "org.name", "شبكة تحقق محلية", actor)
    db.commit()
    assert org_display_name(db) == "شبكة تحقق محلية"
    assert exports.context(db).org == "شبكة تحقق محلية"
    assert "شبكة تحقق محلية" in corrections.public_html(db)
    db.close()


# ---------- 5) فرض «قبل النشر» في الخادم، والتزامن ----------

import pytest  # noqa: E402


@pytest.mark.prepublish_gate
def test_prepublish_confirm_mode_enforced_on_approve_and_export(admin):
    cid = admin.post("/api/claims", json={"text": "ادّعاء يحتاج مراجعة قبل النشر عن أسعار الوقود"}).json()["id"]
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "check", "title": "البصمة تطابق صورة من 2024", "grade": "قاطع",
                                                   "is_conclusive": True})
    r = admin.post(f"/api/claims/{cid}/verdict", json={"label": "مضلل", "evidence_grade": "قاطع",
                                                      "explanation": "الصورة قديمة من 2024 ونُشرت على أنها حديثة."})
    assert r.status_code == 200, r.text
    r = admin.post(f"/api/claims/{cid}/approve", json={"approve": True})
    assert r.status_code == 409
    body = r.json()
    assert body["prepublish_required"] is True and body["kind"] == "claim" and "قبل النشر" in body["detail"]
    assert admin.post(f"/api/prepublish/claim/{cid}/override", json={"reason": "راجعه المحرر شفهيًا"}).status_code == 200
    assert admin.post(f"/api/claims/{cid}/approve", json={"approve": True}).status_code == 200

    case = admin.post("/api/cases", json={"title": "قضية"}).json()["id"]
    d = admin.post(f"/api/cases/{case}/drafts", json={"title": "عقود", "body": "نص المسودة"}).json()
    r = admin.get(f"/api/drafts/{d['id']}/export.docx")
    assert r.status_code == 409 and r.json()["prepublish_required"] is True
    admin.post(f"/api/prepublish/draft/{d['id']}/override", json={"reason": "مسودة داخلية"})
    assert admin.get(f"/api/drafts/{d['id']}/export.docx").status_code == 200

    # وضع «تنبيه فقط»: لا منع
    s = admin.get("/api/prepublish/settings").json()
    admin.put("/api/prepublish/settings", json={"items": s["items"], "mode": "warn"})
    d2 = admin.post(f"/api/cases/{case}/drafts", json={"title": "ثانية", "body": "نص"}).json()
    assert admin.get(f"/api/drafts/{d2['id']}/export.docx").status_code == 200


def test_prepublish_get_or_create_survives_duplicate_insert(admin, monkeypatch):
    """طلب متزامن أنشأ الصف أولًا: لا خطأ داخلي، ويُستعمل صفه."""
    from marsad.desk import prepublish
    from marsad.models.desk import PrepublishCheck

    cid = admin.post("/api/claims", json={"text": "ادّعاء للتزامن في قائمة قبل النشر"}).json()["id"]
    real_get = prepublish.get
    calls = {"n": 0}

    def racing_get(db, kind, tid, lock=False):
        calls["n"] += 1
        if calls["n"] == 1:  # أول بحث لا يجد شيئًا، ثم «زميل» يُنشئ الصف قبل أن نُدرج
            from marsad.db import get_db

            other = next(get_db())
            other.add(PrepublishCheck(kind=kind, target_id=tid, state={}, history=[]))
            other.commit()
            other.close()
            return None
        return real_get(db, kind, tid, lock)

    monkeypatch.setattr(prepublish, "get", racing_get)
    items = admin.get("/api/prepublish/settings").json()["items"]
    r = admin.post(f"/api/prepublish/claim/{cid}/tick", json={"key": items[0]["key"], "done": True})
    assert r.status_code == 200, r.text
    assert r.json()["items"][0]["done"] is True


# ---------- 7) خريطة الإشاعات لا تكتب داخل طلب القراءة ----------

def test_rumor_map_get_computes_places_in_memory(admin, monkeypatch):
    from sqlalchemy import func, select

    from marsad.models.observatory import ClaimPlace
    from marsad.observatory import places

    for t in ("انقطاع المياه في إربد منذ يومين", "ارتفاع أسعار الخبز في الزرقاء غدًا"):
        admin.post("/api/claims", json={"text": t})
    db = _db()
    db.query(ClaimPlace).delete()
    db.commit()
    db.close()
    queued = []
    monkeypatch.setattr(places, "backfill_task", lambda: queued.append(1))
    r = admin.get("/api/observatory/map", params={"verdicts": "all"})
    assert r.status_code == 200
    out = r.json()
    names = {g["name"]: g["n"] for g in out["governorates"]}
    assert names.get("إربد") == 1 and names.get("الزرقاء") == 1 and "missing" not in out
    db = _db()
    assert db.scalar(select(func.count()).select_from(ClaimPlace)) == 0  # لم يُكتب شيء أثناء الطلب
    db.close()
    assert queued == [1]
    monkeypatch.undo()
    places.backfill_task()
    db = _db()
    assert db.scalar(select(func.count()).select_from(ClaimPlace)) == 2
    db.close()


# ---------- 9) اللقطات المفتاحية: تغطية الفيديو كله، والمهلة برسالة واضحة ----------

def test_keyframes_plan_covers_whole_video():
    from marsad.labs import keyframes

    every, limit = keyframes.plan(120, 0.5)
    assert every == 0.5 and limit >= 241  # الحد القديم (72 إطارًا) كان يقف عند الثانية 36
    every, limit = keyframes.plan(3600, 0.5)
    assert every * limit >= 3600 and limit <= keyframes.MAX_FRAMES


def test_keyframes_timeout_is_plain_arabic(admin, tmp_path, monkeypatch):
    import shutil
    import subprocess

    import pytest as _pytest

    if not shutil.which("ffmpeg"):
        _pytest.skip("ffmpeg غير مثبت")
    from marsad.labs import keyframes

    mov = tmp_path / "short.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=40:size=160x120:rate=5", "-pix_fmt", "yuv420p",
                    "-c:v", "libx264", "-preset", "veryfast", str(mov)], check=True)
    mv = admin.post("/api/labs/media", files={"file": (mov.name, mov.read_bytes())}).json()
    r = admin.post(f"/api/labs/media/{mv['id']}/keyframes", json={"every": 0.5})
    assert r.status_code == 200, r.text
    frames = next(c for c in r.json()["checks"] if c["check"] == "keyframes")["result"]["frames"]
    assert frames[-1]["t"] > 35  # اللقطات تصل إلى آخر الفيديو

    real = subprocess.run

    def slow(cmd, *a, **k):
        if cmd and cmd[0] == "ffmpeg":
            raise subprocess.TimeoutExpired(cmd, k.get("timeout", 1))
        return real(cmd, *a, **k)

    monkeypatch.setattr(keyframes.subprocess, "run", slow)
    r = admin.post(f"/api/labs/media/{mv['id']}/keyframes", json={"every": 2})
    assert r.status_code == 422 and "وقتًا أطول" in r.json()["detail"]


# ---------- 10) سجل التدقيق يسمّي المصدر بعنوانه ----------

def test_audit_names_source_by_title(admin):
    from marsad import audit_view
    from marsad.models import AuditLog
    from marsad.models.monitoring import Outlet, Source

    db = _db()
    o = Outlet(name="جريدة")
    db.add(o)
    db.flush()
    s = Source(outlet_id=o.id, url="https://x.example/rss", kind="rss", title="خلاصة الأخبار المحلية")
    db.add(s)
    db.flush()
    a = AuditLog(action="sources.update", target_type="source", target_id=str(s.id))
    db.add(a)
    db.flush()
    assert audit_view._targets(db, [a])[("source", str(s.id))] == "خلاصة الأخبار المحلية"
    db.rollback()
    db.close()


# ---------- 11) SSRF: إعادة ربط DNS، ولقطات المتصفح، والروابط الصادرة ----------

def _strict(monkeypatch):
    monkeypatch.delenv("MARSAD_ALLOW_PRIVATE_FETCH", raising=False)
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(k, raising=False)
    from marsad.monitor import fetch

    monkeypatch.setattr(fetch, "HOST_DELAY", 0)
    monkeypatch.setattr(fetch, "TRANSPORT", None)
    return fetch


def test_dns_rebinding_is_blocked_at_connect_time(monkeypatch):
    import socket

    import pytest as _pytest

    fetch = _strict(monkeypatch)
    answers = iter([("93.184.216.34", 80)] + [("127.0.0.1", 80)] * 10)  # فحص أول بعنوان عام، ثم يتحوّل إلى هذا الجهاز
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", next(answers))])
    with _pytest.raises(fetch.FetchError) as ei:
        fetch.get("http://rebind.example.com/", check_robots=False)
    assert ei.value.code == "blocked_address"


def test_snapshot_browser_blocks_internal_subrequests(monkeypatch):
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    import pytest as _pytest

    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
    except ImportError:
        _pytest.skip("Playwright غير مثبت")
    hits = []

    class Secret(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass

    secret = ThreadingHTTPServer(("127.0.0.1", 0), Secret)
    sport = secret.server_address[1]

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            body = f'<html><body><h1>صفحة</h1><img src="http://127.0.0.1:{sport}/metadata"></body></html>'.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    page = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    for srv in (secret, page):
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        from marsad.monitor import fetch
        from marsad.tools import snapshots

        monkeypatch.setenv("MARSAD_SNAPSHOT_SCREENSHOT", "1")
        real = fetch.check_address

        def check(url):  # «عنوان داخلي» هنا = خادم السر وحده (الصفحة نفسها على 127.0.0.1 مسموحة للاختبار)
            if f":{sport}" in url:
                raise fetch.FetchError.of("blocked_address", url)
            return real(url)

        monkeypatch.setattr(fetch, "check_address", check)
        shot = snapshots._screenshot(f"http://127.0.0.1:{page.server_address[1]}/")
        assert shot and shot[:4] == b"\x89PNG"
        assert hits == []  # المتصفح لم يصل إلى العنوان المحظور
        monkeypatch.setattr(fetch, "check_address", real)
        snapshots._screenshot(f"http://127.0.0.1:{page.server_address[1]}/")
        assert hits == ["/metadata"]  # وبدون الحظر يصل (الاختبار يقيس شيئًا فعلًا)
    finally:
        secret.shutdown()
        page.shutdown()


def test_webhook_to_internal_address_refused(admin, monkeypatch):
    from marsad.models.org import Webhook, WebhookDelivery
    from marsad.org import public_api

    _strict(monkeypatch)
    r = admin.post("/api/api-access/webhooks", json={"url": "http://127.0.0.1:9/hook", "events": ["verdict.approved"]})
    assert r.status_code in (400, 409, 422) and "داخلي" in r.text
    # رابط أُضيف قبل الحظر (أو تغيّر حلّ اسمه): لا يُرسل، ويُسجَّل السبب بالعربية دون إعادة محاولات
    from marsad import crypto

    db = _db()
    w = Webhook(url="http://127.0.0.1:9/hook", secret_enc=crypto.encrypt("s"), events=["verdict.approved"], created_by=None)
    db.add(w)
    db.flush()
    db.add(WebhookDelivery(webhook_id=w.id, event="verdict.approved", payload={"event": "verdict.approved"}))
    db.flush()
    out = public_api.deliver(db)
    d = db.query(WebhookDelivery).one()
    assert out["sent"] == 0 and d.status == "failed" and "داخلي" in d.last_error
    db.rollback()
    db.close()


# ---------- 12) التنزيلات لا يخمّن المتصفح نوعها ----------

def test_attachment_downloads_are_nosniff(admin, make_client):
    from marsad.core import naming

    assert naming.attachment("ملف.html")["X-Content-Type-Options"] == "nosniff"
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    j.post("/api/contacts", json={"name": "مصدر"})
    r = j.get("/api/contacts/export", params={"fmt": "csv"})
    assert r.status_code == 200 and r.headers["x-content-type-options"] == "nosniff"
