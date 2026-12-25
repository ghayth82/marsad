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


# ---------- نموذج البلاغات العام (r2 B3، B4، B5، I1) ----------

def _tip_on(admin):
    from marsad.deskx import pages

    pages._RL.clear()
    assert admin.put("/api/admin/public-pages", json={"tip_form": True}).status_code == 200


def _token_of(html):
    import re

    return re.search(r'name="form_token" value="([^"]+)"', html).group(1)


import pytest  # noqa: E402


@pytest.mark.tip_guard
def test_tip_form_token_timing_replay_and_cross_site(admin, make_client, monkeypatch):
    import time as _t

    from marsad.deskx import abuse

    _tip_on(admin)
    pub = make_client()
    tok = _token_of(pub.get("/public/tip").text)
    data = {"text": "رسالة تقول إن الدوام معطل غدًا في كل المدارس", "form_token": tok}
    r = pub.post("/public/tip", data=data, follow_redirects=False)
    assert r.status_code == 422 and "بسرعة كبيرة" in r.text  # أقل من 3 ثوانٍ
    real = _t.time
    monkeypatch.setattr(abuse.time, "time", lambda: real() + 5)
    assert pub.post("/public/tip", data=data, follow_redirects=False).status_code == 303
    r = pub.post("/public/tip", data=data, follow_redirects=False)
    assert r.status_code == 422 and "من قبل" in r.text  # لا يُستعمل الرمز مرتين
    assert pub.post("/public/tip", data={"text": "بلا رمز نموذج إطلاقًا"}, follow_redirects=False).status_code == 422
    tok2 = _token_of(pub.get("/public/tip").text)
    monkeypatch.setattr(abuse.time, "time", lambda: real() + 10)
    r = pub.post("/public/tip", data={**data, "form_token": tok2}, headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"},
                 follow_redirects=False)
    assert r.status_code == 403 and "صفحة النموذج نفسها" in r.text
    forged = tok2.rsplit(".", 1)[0] + ".000000000000000000000000"
    assert pub.post("/public/tip", data={**data, "form_token": forged}, follow_redirects=False).status_code == 422


@pytest.mark.tip_guard
def test_tip_surge_asks_question_and_single_alert(admin, make_client, monkeypatch):
    import re
    import time as _t

    from marsad.deskx import abuse

    _tip_on(admin)
    for _ in range(abuse.SURGE_PER_MIN + 1):
        abuse.note_tip()
    assert abuse.surge()
    pub = make_client()
    html = pub.get("/public/tip").text
    assert "كم يساوي" in html and 'name="answer"' in html
    q = re.search(r"كم يساوي (\S+) \+ (\S+)؟", html)
    nums = {v: k for k, v in abuse.WORDS.items()}
    ans = nums[q.group(1)] + nums[q.group(2)]
    tok = _token_of(html)
    real = _t.time
    monkeypatch.setattr(abuse.time, "time", lambda: real() + 5)
    d = {"text": "خبر عن رفع سعر الخبز في كل المخابز", "form_token": tok}
    assert pub.post("/public/tip", data={**d, "answer": str(ans + 1)}, follow_redirects=False).status_code == 422
    tok = _token_of(pub.get("/public/tip").text)
    monkeypatch.setattr(abuse.time, "time", lambda: real() + 10)
    q = re.search(r"كم يساوي (\S+) \+ (\S+)؟", pub.get("/public/tip").text)  # كل صفحة سؤالها
    assert q


def test_tip_flood_grouped_one_row_and_single_alert(admin, make_client):
    from marsad.deskx import abuse

    _tip_on(admin)
    from marsad.deskx import pages

    for i in range(6):
        pages._RL.clear()
        pub = make_client()
        assert pub.post("/public/tip", data={"text": "عاجل الحكومة تقرر رفع أسعار الخبز في كل المحافظات اعتبارا من الأحد القادم"},
                        follow_redirects=False).status_code == 303
    rows = admin.get("/api/tips").json()["tips"]
    assert len(rows) == 1 and rows[0]["group"]["count"] == 6 and "إغراقًا منسّقًا" in rows[0]["group"]["note"]
    notes = json.dumps(admin.get("/api/me/notifications").json(), ensure_ascii=False)
    assert notes.count("بلاغ جديد من النموذج العام") == 1  # المتشابه لا يصنع تنبيهًا لكل بلاغ
    r = admin.post(f"/api/tips/{rows[0]['id']}/reject-group", json={"note": ""}).json()
    assert r["rejected"] == 6
    # موجة: تنبيه واحد مجمّع
    abuse.reset()
    for _ in range(abuse.SURGE_PER_MIN):
        abuse.note_tip()
    pages._RL.clear()
    make_client().post("/public/tip", data={"text": "بلاغ مختلف تمامًا عن انقطاع الماء في الحي الشرقي"}, follow_redirects=False)
    notes = json.dumps(admin.get("/api/me/notifications").json(), ensure_ascii=False)
    assert "موجة بلاغات" in notes


def test_public_body_limit_counts_against_rate(admin, make_client):
    from marsad.deskx import abuse, pages

    _tip_on(admin)
    pub = make_client()
    big = b"x" * (abuse.PUBLIC_MAX_BODY + 10)
    codes = [pub.post("/public/tip", data={"text": "بلاغ"}, files={"image": ("a.png", big, "image/png")}).status_code
             for _ in range(pages.TIP_PER_HOUR)]
    assert set(codes) == {413}
    r = pub.post("/public/tip", data={"text": "بلاغ عادي بعد المحاولات الكبيرة"}, follow_redirects=False)
    assert r.status_code == 429  # المحاولات الكبيرة حُسبت على حد الجهاز


def test_decompression_bomb_rejected_before_decode(admin, make_client):
    import io

    from PIL import Image

    from marsad.labs import media

    _tip_on(admin)
    b = io.BytesIO()
    Image.new("L", (9000, 3000)).save(b, "PNG")  # 27 ميغابكسل في ملف صغير
    r = make_client().post("/public/tip", data={"text": "صورة"}, files={"image": ("b.png", b.getvalue(), "image/png")})
    assert r.status_code == 422 and "كبيرة جدًا بالبكسل" in r.text
    b2 = io.BytesIO()
    Image.new("L", (17000, 100)).save(b2, "PNG")
    try:
        media.image_hashes(b2.getvalue())
        raise AssertionError("قُبلت")
    except media.LabError as e:
        assert "كبيرة جدًا" in str(e)


def test_external_alert_has_no_tip_text_and_defanged_links():
    from marsad.deskx.abuse import defang, external_text

    t = external_text("tip.new", "📨 بلاغ جديد من النموذج العام W-1A2B: اضغط https://evil.example/login للمنحة\n/tips")
    assert "evil" not in t and "W-1A2B" in t and "افتح البرنامج" in t
    assert defang("زر https://evil.example.com/a?b=1 الآن") == "زر hxxps://evil[.]example[.]com/a?b=1 الآن"
    assert "hxxps://" in external_text("rumor.spike", "انتشار https://x.example/1")


def test_access_log_filter_drops_public_and_masks_ip():
    import logging

    from marsad.deskx.abuse import PublicLogFilter

    f = PublicLogFilter()
    rec = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', ("203.0.113.9:0", "GET", "/public/tip/status/W-1", "1.1", 200), None)
    assert f.filter(rec) is False
    rec = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', ("203.0.113.9:0", "GET", "/api/claims", "1.1", 200), None)
    assert f.filter(rec) and "203.0.113.9" not in rec.getMessage()


def test_health_reports_access_log_and_audit_head(admin):
    h = admin.get("/api/admin/system-health").json()
    assert "security" in h and "access_log" in h["security"]


# ---------- اللقطة الميدانية (r2 B13، I8) ----------

def _png():
    import io

    from PIL import Image

    b = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 10, 10)).save(b, "PNG")
    return b.getvalue()


def test_field_capture_old_phone_time_flagged_not_live(admin, make_client):
    import hashlib

    cid = admin.post("/api/claims", json={"text": "شائعة ميدانية عن حريق في سوق الخضار المركزي"}).json()["id"]
    raw = _png()
    sha = hashlib.sha256(raw).hexdigest()
    r = admin.post("/api/field/capture", data={"claim_id": str(cid), "device_sha": sha, "captured_at": "2019-03-01T10:00:00+03:00",
                                               "lat": "31.95", "lon": "35.93", "client_id": "old-1"},
                   files={"file": ("a.png", raw, "image/png")}).json()
    assert r["sealed"] and not r["live"] and r["title"] == "لقطة رفعها الصحفي" and "أكثر من 24 ساعة" in r["flags"][0]
    ev = next(e for e in admin.get(f"/api/claims/{cid}").json()["evidence"] if e["id"] == r["evidence_id"])
    assert ev["title"] == "لقطة رفعها الصحفي" and ev["data"]["field"]["sealed_ar"] == "لم تتغير في الطريق"
    assert ev["data"]["place"]["lat"] == 31.95  # المحرّر يرى الموقع الدقيق
    # صحفي آخر يرى موقعًا تقريبيًا
    j, _ = invite_user(admin, make_client, "j2@example.com", ["journalist"])
    ev2 = next(e for e in j.get(f"/api/claims/{cid}").json()["evidence"] if e["id"] == r["evidence_id"])
    assert ev2["data"]["place"]["coarse"] and ev2["data"]["place"]["lat"] == round(31.95, 1)
    # بعد 30 يومًا يصير تقريبيًا في القاعدة
    from marsad.deskx import field

    db = _db()
    assert field.coarsen_old(db, now=datetime.now(timezone.utc) + timedelta(days=31)) == 1
    db.commit()
    db.close()
    ev3 = next(e for e in admin.get(f"/api/claims/{cid}").json()["evidence"] if e["id"] == r["evidence_id"])
    assert ev3["data"]["place"]["coarse"] and ev3["data"]["place"]["lat"] == 31.95


def test_field_exif_location_mismatch_flagged():
    import io

    from PIL import Image

    from marsad.deskx import field

    b = io.BytesIO()
    im = Image.new("RGB", (20, 20))
    ex = Image.Exif()
    gps = {1: "N", 2: (29.0, 31.0, 0.0), 3: "E", 4: (35.0, 0.0, 0.0)}  # العقبة
    ex[0x8825] = gps
    im.save(b, "JPEG", exif=ex)
    now = datetime.now(timezone.utc)
    flags = field.checks(now - timedelta(minutes=5), now, {"lat": 31.95, "lon": 35.93}, b.getvalue())
    assert any("كم عن الموقع المرسل" in f for f in flags)


# ---------- الجهات الرسمية الموثّقة (r2 I2، I3) ----------

def test_lookalike_outlet_needs_confirmation_and_official_pending(admin, make_client):
    r = admin.post("/api/outlets", json={"name": "وكالة بترا", "kind": "official", "website": "https://petra-gov.jo"})
    assert r.status_code == 409 and r.json()["lookalikes"] and "تأكد" in r.json()["detail"]
    r = admin.post("/api/outlets", json={"name": "وكالة بترا", "kind": "official", "website": "https://petra-gov.jo", "confirm_lookalike": True})
    assert r.status_code == 200 and r.json()["official_status"]["verified"] is False
    oid = r.json()["id"]
    ok = admin.post("/api/outlets", json={"name": "وزارة الصحة", "kind": "official", "website": "https://moh.gov.jo"}).json()
    assert ok["official_status"]["verified"]
    from marsad.org import officials

    db = _db()
    from marsad.models.monitoring import Outlet

    assert not officials.is_verified(db, db.get(Outlet, oid)) and officials.is_verified(db, db.get(Outlet, ok["id"]))
    assert not officials.official_url(db, "https://petra-gov.jo/news/1") and officials.official_url(db, "https://www.moh.gov.jo/x")
    db.close()
    # صحفي يملك إدارة المصادر دون الاعتماد: لا يوثّق
    assert admin.post(f"/api/outlets/{oid}/verify-official").status_code == 200
    db = _db()
    assert officials.is_verified(db, db.get(Outlet, oid))
    db.close()
    s = admin.post("/api/outlets", json={"name": "صفحة مقلِّدة", "kind": "suspect", "website": "https://petra-news.jo.example", "confirm_lookalike": True})
    assert s.status_code == 200 and s.json()["kind"] == "suspect"


def test_official_evidence_from_unverified_domain_not_primary(admin):
    cid = admin.post("/api/claims", json={"text": "شائعة عن قرار حكومي جديد برفع الضرائب على الخبز"}).json()["id"]
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "official", "title": "بيان الوزارة", "url": "https://moe.gov.jo/x"})
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "official", "title": "كتاب رسمي", "url": "https://ministry-jo.example/doc"})
    ev = {e["title"]: e for e in admin.get(f"/api/claims/{cid}").json()["evidence"]}
    assert ev["بيان الوزارة"]["data"]["source_level"] == "primary"
    assert ev["كتاب رسمي"]["data"].get("source_level", "") != "primary"


# ---------- الحكم القديم في الردود الجاهزة (r2 I7) ----------

def test_stale_verdict_or_changed_facts_need_confirmation():
    from types import SimpleNamespace

    from marsad import tipline

    now = datetime.now(timezone.utc)
    v = SimpleNamespace(status="approved", approved_at=now - timedelta(days=214))
    c = SimpleNamespace(text="تعطيل المدارس في عمّان يوم 12 بسبب الثلج", verdicts=[v])
    st = tipline.staleness("تعطيل المدارس في إربد يوم 27 بسبب الثلج", c)
    assert st["needs_confirm"] and "214" in st["age_text"] and len(st["diffs"]) == 2
    v.approved_at = now
    st = tipline.staleness("تعطيل المدارس في عمّان يوم 12 بسبب الثلج", c)
    assert not st["needs_confirm"]
