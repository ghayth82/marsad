"""مقاومة الإساءة وأمن الشركاء (25 ديسمبر، K2): الواجهة البرمجية للشركاء، موجزات المراصد الشريكة، كشف الحملات،
الموافقة الثانية، سجل العمليات المتسلسل، القفل السريع."""

import json
from datetime import datetime, timedelta, timezone

from tests.conftest import invite_user
from tests.test_tools import approve


def _db():
    from marsad.db import get_db

    return next(get_db())


def _token(admin, name, scopes, **kw):
    r = admin.post("/api/api-access/tokens", json={"name": name, "scopes": scopes, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def _h(tok):
    return {"Authorization": f"Bearer {tok}"}


# ---------- الواجهة البرمجية للشركاء (r2 B2، I6) ----------

def test_partner_sees_only_own_submissions_and_approved_claims(admin):
    a = _token(admin, "شريك أ", ["claims.write", "claims.read"])["token"]
    b = _token(admin, "شريك ب", ["claims.read"])["token"]
    for i in range(3):
        assert admin.post("/api/v1/claims", headers=_h(a), json={"text": f"شائعة أرسلها الشريك أ رقم {i} عن انقطاع الماء"}).status_code == 201
    open_id = admin.post("/api/claims", json={"text": "شائعة قيد التحقق لدى المكتب عن رفع أسعار الخبز"}).json()["id"]
    done = admin.post("/api/claims", json={"text": "شائعة حُكم عليها عن إغلاق المدارس غدًا بسبب الثلج"}).json()["id"]
    approve(admin, done)
    seen_b = admin.get("/api/v1/claims", headers=_h(b)).json()["claims"]
    assert [c["id"] for c in seen_b] == [done]  # لا ما أرسله أ، ولا ما قيد التحقق
    assert all(c["ref"] for c in seen_b)
    assert admin.get(f"/api/v1/claims/{open_id}", headers=_h(b)).status_code == 404
    seen_a = admin.get("/api/v1/claims", headers=_h(a)).json()["claims"]
    assert {c["status"] for c in seen_a if c["id"] != done} == {"triage"} and len(seen_a) == 4  # ما أرسله هو نفسه، وما حُكم
    # «claims.read.open» يفتح ما قيد التحقق (لا ما قيد الفرز)
    o = _token(admin, "شريك موثوق", ["claims.read", "claims.read.open"])["token"]
    ids = {c["id"] for c in admin.get("/api/v1/claims", headers=_h(o)).json()["claims"]}
    assert ids == {open_id, done}


def test_partner_canary_traces_leak_to_token(admin):
    t1 = _token(admin, "شريك أ", ["claims.read"])
    t2 = _token(admin, "شريك ب", ["claims.read"])
    cid = admin.post("/api/claims", json={"text": "شائعة حُكم عليها عن إغلاق المدارس غدًا بسبب الثلج"}).json()["id"]
    approve(admin, cid)
    r1 = admin.get(f"/api/v1/claims/{cid}", headers=_h(t1["token"])).json()["ref"]
    r2 = admin.get(f"/api/v1/claims/{cid}", headers=_h(t2["token"])).json()["ref"]
    assert r1 != r2
    found = admin.post("/api/api-access/trace", json={"ref": r2, "claim_id": cid}).json()
    assert found["found"] and found["token"]["name"] == "شريك ب"
    assert not admin.post("/api/api-access/trace", json={"ref": "0000000000", "claim_id": cid}).json()["found"]


def test_partner_ip_allowlist_and_read_rate(admin, monkeypatch):
    from marsad.org import public_api

    t = _token(admin, "شريك", ["verdicts.read"], allow_ips="203.0.113.0/24")
    assert t["allow_ips"] == ["203.0.113.0/24"]
    r = admin.get("/api/v1/verdicts", headers=_h(t["token"]))  # عميل الاختبار ليس من الشبكة المسموحة
    assert r.status_code == 403 and "العناوين المسموحة" in r.json()["detail"]
    assert admin.put(f"/api/api-access/tokens/{t['id']}/ips", json={"allow_ips": "999.1.1.1"}).status_code == 422
    admin.put(f"/api/api-access/tokens/{t['id']}/ips", json={"allow_ips": ""})
    monkeypatch.setattr(public_api, "READS_PER_MINUTE", 3)
    monkeypatch.setattr(public_api, "_reads", {})
    codes = [admin.get("/api/v1/verdicts", headers=_h(t["token"])).status_code for _ in range(5)]
    assert codes[:3] == [200, 200, 200] and codes[3] == 429


def test_partner_quota_is_atomic_update(admin):
    from marsad.models.org import ApiToken
    from marsad.org import public_api

    _token(admin, "شريك", ["claims.write"], daily_limit=2)
    db = _db()
    t = db.query(ApiToken).one()
    public_api.take_quota(db, t)
    public_api.take_quota(db, t)
    try:
        public_api.take_quota(db, t)
        raise AssertionError("تجاوز الحد")
    except PermissionError as e:
        assert str(e).startswith("429|")
    assert t.quota_n == 2 and t.quota_day == datetime.now(timezone.utc).date().isoformat()
    t.quota_day = "2000-01-01"  # يوم جديد: يبدأ العد من جديد
    db.commit()
    public_api.take_quota(db, t)
    assert t.quota_n == 1
    db.close()


# ---------- موجزات المراصد الشريكة (r2 B8، r4 B2، B3، B8) ----------

def _feed(items):
    return json.dumps({"@type": "DataFeed", "dataFeedElement": items}, ensure_ascii=False).encode()


TOPICS = ["إغلاق جميع المدارس في المحافظة غدًا بسبب العاصفة الثلجية", "رفع أسعار الخبز في المخابز ابتداء من الشهر القادم",
          "انقطاع الكهرباء عن العاصمة ثلاثة أيام متتالية للصيانة", "منع السفر عبر المطار حتى إشعار آخر بقرار حكومي",
          "توزيع منحة مالية على كل الطلاب الجامعيين عبر رابط إلكتروني"]


def _item(i, label, author="وكالة رسمية كبرى", **kw):
    return {"@type": "ClaimReview", "identifier": f"p{i}", "url": f"https://partner.example/{i}", "datePublished": "2026-12-01",
            "claimReviewed": f"قرار {TOPICS[i]}", "reviewRating": {"alternateName": label},
            "author": {"name": author}, **kw}


def test_partner_feed_cannot_impersonate_and_label_flips_are_held(admin):
    f = admin.post("/api/federation/feeds", json={"name": "شريك أ"}).json()
    imp = lambda items: admin.post(f"/api/federation/feeds/{f['id']}/import", files={"file": ("f.json", _feed(items))}).json()  # noqa: E731
    imp([_item(i, "مفبرك") for i in range(5)])
    m = admin.post("/api/labs/seen-before", data={"text": "قرار " + TOPICS[1]}).json()["matches"]
    p = [x for x in m if x.get("kind") == "partner"][0]
    assert p["partner"] == "شريك أ" and "(شريك أ)" in p["banner"] and "يقول الموجز إنه من: وكالة رسمية كبرى" in p["banner"]
    # الشريك يقلب أحكامه دون إشعار تصحيح: لا يتغيّر الظاهر، وتنتظر المدير، ويصله تنبيه
    r = imp([_item(i, "صحيح") for i in range(5)])
    assert r["result"]["held"] == 5 and r["pending"] == 5
    ov = admin.get("/api/federation").json()
    assert len(ov["pending"]) == 5 and ov["pending"][0]["label"] == "مفبرك" and ov["pending"][0]["new_label"] == "صحيح"
    assert "غيّر 5 من أحكامه" in json.dumps(admin.get("/api/me/notifications").json(), ensure_ascii=False)
    m = admin.post("/api/labs/seen-before", data={"text": "قرار " + TOPICS[1]}).json()["matches"]
    p = [x for x in m if x.get("kind") == "partner"][0]
    assert p["verdict"] == "مفبرك" and "دون إشعار تصحيح" in p["banner"]
    pid = ov["pending"][0]["id"]
    assert admin.post(f"/api/federation/changes/{pid}", json={"accept": True}).json()["label"] == "صحيح"
    from marsad.models.capabilities import PartnerVerdict

    db = _db()
    pv = db.get(PartnerVerdict, pid)
    assert [h["event"] for h in pv.data["history"]][-2:] == ["تغيّر دون إشعار تصحيح", "قبله المدير"]
    db.close()


def test_partner_correction_applied_and_withdrawn_hidden(admin, monkeypatch):
    from marsad import federation

    f = admin.post("/api/federation/feeds", json={"name": "شريك أ"}).json()
    db = _db()
    from marsad.models.capabilities import PartnerFeed

    feed = db.get(PartnerFeed, f["id"])
    federation.import_items(db, feed, federation.parse_feed(_feed([_item(1, "صحيح"), _item(2, "مفبرك")])), full=True)
    corr = _item(1, "مضلل", correction={"dateModified": "2026-12-20", "previousRating": "صحيح", "rating": "مضلل"})
    r = federation.import_items(db, feed, federation.parse_feed(_feed([corr])), full=True)
    db.commit()
    assert r["corrected"] == 1 and r["withdrawn"] == 1
    m = federation.partner_matches(db, "قرار " + TOPICS[1])
    assert m and m[0]["verdict"] == "مضلل" and "صحّح الشريك حكمه من «صحيح» إلى «مضلل»" in m[0]["banner"]
    assert not federation.partner_matches(db, "قرار " + TOPICS[2])  # سحبه الشريك
    assert feed.count == 1 and "سحبه الشريك" in feed.last_status
    db.close()


def test_outgoing_feed_per_partner_tokens_header_only(admin):
    from tests.test_capabilities_dec24 import _published

    _published(admin, "صورة لفيضان في وسط عمّان اليوم صباحًا", "https://fact.example.org/flood")
    r = admin.put("/api/federation/outgoing", json={"enabled": True, "partner": "مرصد الجيران"}).json()
    t1 = r["token"]
    t2 = admin.post("/api/federation/outgoing/tokens", json={"name": "مرصد ثانٍ"}).json()
    assert [x["name"] for x in t2["tokens"]] == ["مرصد الجيران", "مرصد ثانٍ"]
    assert admin.get("/api/federation/feed", params={"token": t1}).status_code == 400  # لا رمز في الرابط
    assert admin.get("/api/federation/feed", headers=_h(t1)).status_code == 200
    assert admin.get("/api/federation/feed", headers=_h(t2["token"])).status_code == 200
    tid = next(x["id"] for x in t2["tokens"] if x["name"] == "مرصد الجيران")
    v = admin.delete(f"/api/federation/outgoing/tokens/{tid}").json()
    assert admin.get("/api/federation/feed", headers=_h(t1)).status_code == 404  # أُلغي هذا الشريك وحده
    assert admin.get("/api/federation/feed", headers=_h(t2["token"])).status_code == 200
    second = next(x for x in admin.get("/api/federation").json()["outgoing"]["tokens"] if x["name"] == "مرصد ثانٍ")
    assert second["pulls"] == 2 and second["last_used_at"] and next(x for x in v["tokens"] if x["id"] == tid)["revoked"]


# ---------- الحملات (r2 B12) ----------

def _posts(texts, gap_minutes=10, images=None):
    from marsad.campaigns import Post

    t0 = datetime(2026, 12, 25, 8, tzinfo=timezone.utc)
    return [Post(i + 1, f"حساب{i}", "o", "social", "", f"https://x.example/{i}", t0 + timedelta(minutes=gap_minutes * i), t,
                 tuple((images or {}).get(i, ()))) for i, t in enumerate(texts)]


RUMOR = "عاجل: الحكومة تقرر رفع أسعار الخبز في كل المحافظات اعتبارا من يوم الأحد القادم وفق مصدر مطلع"


def test_campaign_hidden_and_persian_chars_do_not_split_and_are_flagged():
    from marsad.campaigns import detect

    zw = [RUMOR.replace("الحكومة", "الحكو\u200cمة").replace("أسعار", "أس\u200bعار") if i % 2 else RUMOR for i in range(6)]
    out = detect(_posts(zw), 6, 3, 0.6)
    assert len(out) == 1 and len(out[0]["accounts"]) == 6 and out[0]["hidden"] == 3
    fa = [RUMOR.replace("ك", "ک").replace("ي", "ی") if i % 2 else RUMOR for i in range(6)]
    out = detect(_posts(fa), 6, 3, 0.6)
    assert len(out) == 1 and len(out[0]["accounts"]) == 6 and out[0]["hidden"] == 3


def test_campaign_slow_drip_and_image_only():
    from marsad.campaigns import detect, detect_slow

    slow = _posts([RUMOR] * 5, gap_minutes=7 * 60)  # كل سبع ساعات: خارج النافذة القصيرة
    assert detect(slow, 6, 3, 0.6) == []
    s = detect_slow(slow, 6, 3, 0.6)
    assert len(s) == 1 and s[0]["tier"] == "slow" and len(s[0]["accounts"]) == 5
    imgs = _posts(["", "شاهد", "", "انشروا"], images={0: ("a1b2c3d4e5f60718",), 1: ("a1b2c3d4e5f60719",), 2: ("a1b2c3d4e5f6071a",),
                                                       3: ("ffffffffffffffff",)})
    out = detect(imgs, 6, 3, 0.6)
    assert len(out) == 1 and out[0]["tier"] == "image" and len(out[0]["accounts"]) == 3


# ---------- الموافقة الثانية والتنبيهات (r2 I4) ----------

def test_sensitive_actions_alert_others_and_second_approver(admin, make_client):
    ed, ed_id = invite_user(admin, make_client, "editor@example.com", ["editor"])
    _token(admin, "نظام النشر", ["verdicts.read"])
    notes = ed.get("/api/me/notifications").json()
    assert "رمز وصول للأنظمة الخارجية «نظام النشر»" in json.dumps(notes, ensure_ascii=False)
    assert admin.put("/api/admin/security/second-approver", json={"value": {"api.token.create": True}}).status_code == 200
    r = admin.post("/api/api-access/tokens", json={"name": "رمز ثانٍ", "scopes": ["claims.read"]})
    assert r.status_code == 202 and r.json()["pending_approval"]
    rid = r.json()["request_id"]
    assert admin.post(f"/api/admin/security/approvals/{rid}", json={"approve": True}).status_code == 422  # ليس لصاحب الطلب
    assert ed.post(f"/api/admin/security/approvals/{rid}", json={"approve": True}).status_code == 200
    r = admin.post("/api/api-access/tokens", json={"name": "رمز ثانٍ", "scopes": ["claims.read"]})
    assert r.status_code == 200 and r.json()["token"]  # الرمز يظهر لصاحب الطلب لا لمن وافق
    assert admin.post("/api/api-access/tokens", json={"name": "رمز ثانٍ", "scopes": ["claims.read"]}).status_code == 202  # الموافقة مرة واحدة
    # إطفاء القاعدة نفسه يحتاج موافقة ثانية
    r = admin.put("/api/admin/security/second-approver", json={"value": {"api.token.create": False}})
    assert r.status_code == 202
    ov = ed.get("/api/admin/security").json()
    assert ov["second_approver"]["api.token.create"] and ov["digest"]["total"] >= 2


# ---------- سجل العمليات المتسلسل (r2 I5) ----------

def test_audit_chain_detects_edit_and_tail_cut(admin):
    from marsad import audit
    from marsad.models import AuditLog

    admin.post("/api/claims", json={"text": "شائعة أولى لاختبار سلامة سجل العمليات"})
    db = _db()
    later = datetime.now(timezone.utc) + timedelta(minutes=5)
    assert audit.seal(db, now=later) > 0
    db.commit()
    v = audit.verify(db)
    assert v["ok"] and v["checked"] > 0 and v["head"]["hash"]
    rows = db.query(AuditLog).order_by(AuditLog.id).all()
    rows[1].after = {"تلاعب": True}
    db.commit()
    v = audit.verify(db)
    assert not v["ok"] and v["broken"]["id"] == rows[1].id and "مكسورة" in v["message"]
    rows[1].after = None
    db.commit()
    db.delete(db.query(AuditLog).filter(AuditLog.chain_hash != "").order_by(AuditLog.id.desc()).first())
    db.commit()
    v = audit.verify(db)
    assert not v["ok"]
    db.close()


# ---------- القفل السريع (r2 I10) ----------

def test_quick_lock_signs_out_hides_cases_and_releases_with_code(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    cid = j.post("/api/cases", json={"title": "تحقيق في صفقة الأدوية"}).json()["id"]
    conf = j.post("/api/claims", json={"text": "شائعة حساسة سرية عن مصدر داخل الوزارة"}).json()["id"]
    assert admin.put(f"/api/claims/{conf}/privacy", json={"private_people": True}).status_code == 200
    code = j.post("/api/me/quick-lock/prepare").json()["code"]
    r = j.post("/api/me/quick-lock", json={"hide": True}).json()
    assert r["locked"] and r["code"] is None
    assert j.get("/api/cases").status_code == 401  # خرج من كل الأجهزة
    j2 = make_client()
    assert j2.post("/api/auth/login", json={"email": "j@example.com", "password": "user-password-1"}).status_code == 200
    assert j2.get("/api/cases").json() == [] and j2.get(f"/api/cases/{cid}").status_code == 404
    assert j2.get(f"/api/claims/{conf}").status_code == 404
    assert j2.post("/api/me/vault/unlock", json={"password": "user-password-1"}).status_code == 403
    assert j2.post("/api/me/quick-lock/release", json={"code": "AAAA-BBBB-CCCC"}).status_code == 422
    assert j2.post("/api/me/quick-lock/release", json={"code": code}).status_code == 200
    assert [c["id"] for c in j2.get("/api/cases").json()] == [cid]
    assert j2.get(f"/api/claims/{conf}").status_code == 200
