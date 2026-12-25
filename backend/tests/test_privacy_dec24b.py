"""فريق J1 (24 ديسمبر مساءً): الخصوصية وكل ما يخرج للجمهور والشركاء — قالب واحد وفحص واحد.

r1 B1 B2 B3 B7 B9 I1 I8، r2 B1 B2 I9 N2 N3، r3 B-1، قرارا غيث D1 وD2، وملاحظات الجولة s6 وs10.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from tests.conftest import invite_user
from tests.test_tools import SENT, approve, fake, msg  # noqa: F401

NAME = "أحمد سليم الخطيب"
PHONE = "0791234567"


def db_session():
    from marsad.db import get_db

    return next(get_db())


def _claim(admin, text, expl, label="مفبرك", url=""):
    cid = admin.post("/api/claims", json={"text": text}).json()["id"]
    approve(admin, cid, label=label, expl=expl)
    if url:
        assert admin.put(f"/api/claims/{cid}/published-url", json={"url": url}).status_code == 200
    return cid


def _correct(admin, cid, label="صحيح جزئيًا", expl="ظهر تسجيل أصلي يثبت أن الخبر صحيح في جزء منه."):
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "link", "title": "تسجيل أصلي جديد", "url": "https://gov.example/new",
                                                    "grade": "مؤشر قوي"})
    r = admin.post(f"/api/claims/{cid}/verdict", json={"label": label, "evidence_grade": "مؤشر قوي",
                                                       "explanation": expl,
                                                       "correction_reason": "ظهر تسجيل أصلي جديد يغيّر الحكم"})
    assert r.status_code == 200, r.text
    assert admin.post(f"/api/claims/{cid}/approve", json={"approve": True}).status_code == 200


# ---------- الاستبدال وأسماء المسؤولين (s6 #2، r1 B9) ----------

def test_replace_merges_generic_title_and_officials_not_flagged():
    from marsad.observatory import privacy

    t = f"قال المواطن {NAME} إن المدارس في إربد ستعطل"
    f = privacy.scan(t)[0]
    assert privacy.replace(t, f["text"], f["suggestion"]) == "قال مواطن إن المدارس في إربد ستعطل"  # لا «المواطن مواطن»
    t2 = "قال الطالب محمد علي إن الدوام ألغي"
    assert privacy.replace(t2, privacy.scan(t2)[0]["text"], "مواطن") == "قال طالب إن الدوام ألغي"
    assert privacy.scan("اتصلنا بالناطق الإعلامي للوزارة أحمد المساعيد فنفى الخبر") == []
    assert privacy.scan("قال المتحدث باسم وزارة التربية أحمد المساعيد إن الدوام مستمر") == []
    assert privacy.scan("اشتكى لوزارة الصحة المواطن خالد العمري")  # لقب عادي قبل الاسم: يبقى مُبرزًا
    from marsad.text import normalize_ar

    assert privacy.scan("نشر سامي الحسن الخبر", frozenset({normalize_ar("سامي الحسن")})) == []  # شخصية عامة مسجّلة


# ---------- القالب الواحد: الحقيقة أولًا، ودون أسماء وأرقام (r1 B2 B3 I1، r3 B-1، s6 #3، s10 #1) ----------

def test_public_outputs_truth_first_scrubbed_and_gated(admin):
    cid = _claim(admin, f"عاجل: وزارة التربية تعلن تعطيل المدارس غدًا انشروها للأمانة {PHONE}",
                 f"الوزارة نفت التعطيل. الرسالة نشرها المواطن {NAME} ورقمه {PHONE}.", url="https://fact.example.org/schools")
    r = admin.get(f"/api/claims/{cid}/replies").json()
    for k in ("whatsapp", "x"):
        assert PHONE not in r[k] and NAME not in r[k], r[k]
    wa = r["whatsapp"].split("\n")
    assert wa[0].startswith("*مفبرك*: الوزارة نفت التعطيل") and wa[1].startswith("يُتداول: «وزارة التربية")  # الحقيقة أولًا
    assert "عاجل" not in r["whatsapp"] and "انشروها" not in r["whatsapp"]
    assert "https://fact.example.org/schools" in r["whatsapp"] and r["link"] == "https://fact.example.org/schools"
    assert r["x"].startswith("مفبرك: الوزارة") and r["x_len"] <= 280
    assert r["org_missing"] and r["org"] == "فريق التحقق" and "الشفافية" in r["org_setup"]
    p = r["privacy"]
    assert p["needs_review"] and p["open"] == 1 and p["names"][0]["text"] == NAME and "شرح الحكم" in p["names"][0]["parts"]
    # البطاقة من القالب نفسه
    card = admin.get(f"/api/claims/{cid}/card").json()
    assert card["truth"].startswith("الوزارة نفت") and NAME not in json.dumps(card, ensure_ascii=False).replace(f'"text": "{NAME}"', "")
    assert card["share"].split("\n")[0].startswith("🔴 *مفبرك*: الوزارة") and "درجة الدليل" not in card["share"]
    # النسخ ممنوع قبل المراجعة
    assert admin.get(f"/api/claims/{cid}/share-text").status_code == 422
    assert admin.post(f"/api/claims/{cid}/public-privacy/confirm").status_code == 422  # اسم لم يُقرَّر فيه
    d = admin.post(f"/api/claims/{cid}/public-privacy", json={"name": NAME, "by": "مواطن"}).json()
    assert d["open"] == 0 and d["needs_review"]
    assert "نشرها مواطن" in admin.get(f"/api/claims/{cid}/replies").json()["whatsapp"]
    assert admin.post(f"/api/claims/{cid}/public-privacy/confirm").json()["reviewed"] is True
    s = admin.get(f"/api/claims/{cid}/share-text")
    assert s.status_code == 200 and NAME not in s.text and PHONE not in s.text
    # الاسم العام يُبقيه المحرر: يظهر
    admin.put("/api/claims/claimreview-author", json={"name": "منصة التحقق المحلية", "url": ""})
    assert admin.get(f"/api/claims/{cid}/replies").json()["org"] == "منصة التحقق المحلية"


def test_correction_line_in_replies_and_review_again(admin):
    cid = _claim(admin, "صورة لفيضان في وسط العاصمة صباح اليوم تنتشر على واتساب", "الصورة من عام 2019 في مدينة أخرى.")
    _correct(admin, cid)
    r = admin.get(f"/api/claims/{cid}/replies").json()
    assert "تصحيح بتاريخ" in r["whatsapp"] and "كان الحكم «مفبرك» وصار «صحيح جزئيًا»" in r["whatsapp"]
    assert "(مُصحَّح" in r["x"] and r["x_len"] <= 280


def test_bulletin_pin_keeps_replacement(admin):
    """s6 #1: تثبيت «أهم شائعة» بعد الاستبدال لا يعيد الاسم."""
    cid = _claim(admin, f"قال المواطن {NAME} إن المدارس في إربد ستعطل بسبب الثلوج", "لا قرار بتعطيل المدارس.")
    b = admin.post("/api/observatory/bulletins", json={"force": True}).json()
    bid = b["id"]
    assert any(f["text"] == NAME for f in admin.get(f"/api/observatory/bulletins/{bid}").json()["privacy"])
    assert admin.post(f"/api/observatory/bulletins/{bid}/privacy/replace", json={"name": NAME, "by": "مواطن"}).status_code == 200
    r = admin.put(f"/api/observatory/bulletins/{bid}/pin", json={"claim_id": cid})
    assert r.status_code == 200, r.text
    full = json.dumps(admin.get(f"/api/observatory/bulletins/{bid}").json()["sections"], ensure_ascii=False)
    assert NAME not in full and "المواطن مواطن" not in full and "قال مواطن" in full


# ---------- الرد على المبلّغ (D1، r1 B1) ----------

def test_tip_reply_manual_default_auto_after_privacy_and_correction(admin, make_client, fake):  # noqa: F811
    assert admin.put("/api/alerts/telegram/bot", json={"token": "123:good"}).status_code == 200
    msg(900, "سمعت أن المدارس ستغلق غدًا في كل المحافظات")
    admin.post("/api/tips/poll")
    tip = admin.get("/api/tips").json()["tips"][0]
    cid = admin.post(f"/api/tips/{tip['id']}/claim", json={"text": "المدارس ستغلق غدًا في كل المحافظات", "reply": True}).json()["claim_id"]
    approve(admin, cid, label="مفبرك", expl=f"لا قرار بالإغلاق. الرسالة نشرها المواطن {NAME} ورقمه {PHONE}.")
    from marsad.tools import tips

    db = db_session()
    SENT.clear()
    assert tips.answer_verdicts(db) == 0 and not SENT  # الافتراضي: بضغطة المحرّر
    db.commit()
    q = admin.get("/api/tips/replies").json()
    rep = q["replies"][0]["reply"]
    assert rep["status"] == "pending" and NAME not in rep["text"] and PHONE not in rep["text"]
    assert rep["text"].split("\n")[1].startswith("لا قرار بالإغلاق")  # الحقيقة قبل ما يُتداول
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.post(f"/api/tips/{tip['id']}/reply/send", json={}).status_code == 403  # الإرسال للمحرّر
    assert admin.post(f"/api/tips/{tip['id']}/reply/send", json={"text": f"نص معدّل فيه رقم {PHONE} للتجربة فقط"}).status_code == 200
    assert PHONE not in SENT[-1]["text"]  # التعديل يمر بالحذف الآلي أيضًا
    # الوضع التلقائي: التصحيح يتوقف حتى تُراجع الأسماء، ثم يُرسل وحده
    assert admin.put("/api/tips/reply-mode", json={"mode": "auto"}).json()["mode"] == "auto"
    _correct(admin, cid, expl=f"ظهر تسجيل أصلي. وأكد المواطن {NAME} أن الإغلاق في مدرسة واحدة فقط.")
    db.expire_all()
    SENT.clear()
    assert tips.answer_verdicts(db) == 0
    db.commit()
    rep = admin.get("/api/tips/replies").json()["replies"][0]["reply"]
    assert rep["kind"] == "correction" and rep["status"] == "held" and "أسماء" in rep["why"]
    admin.post(f"/api/claims/{cid}/public-privacy", json={"name": NAME, "by": "keep"})
    admin.post(f"/api/claims/{cid}/public-privacy/confirm")
    db.expire_all()
    assert tips.answer_verdicts(db) == 1
    db.commit()
    assert SENT[-1]["text"].startswith("تصحيح لنتيجة بلاغك") and "صحيح جزئيًا" in SENT[-1]["text"]
    db.expire_all()
    assert tips.answer_verdicts(db) == 0
    db.close()
    assert admin.put("/api/tips/reply-mode", json={"mode": "x"}).status_code == 422


# ---------- الشركاء (r2 B1 B2 N2 N3) ----------

def _token(admin, scopes, daily_limit=200):
    return admin.post("/api/api-access/tokens", json={"name": "شريك", "scopes": scopes, "daily_limit": daily_limit}).json()["token"]


def test_v1_verdicts_withheld_and_scrubbed_webhook_withheld(admin, make_client):
    secret = _claim(admin, "سرّي: وزير سابق يملك شركة وهمية في قبرص بحسب وثائق", "التحقيق مستمر في الوثائق.")
    from marsad.models.claims import Claim

    db = db_session()
    c = db.get(Claim, secret)
    c.meta = {**(c.meta or {}), "confidential": True}
    db.commit()
    db.close()
    open_ = _claim(admin, f"منشور يقول إن الكهرباء ستنقطع غدًا عن الحي كله {PHONE}", f"شركة الكهرباء نفت. نشره المواطن {NAME}.")
    tok = _token(admin, ["verdicts.read", "claims.read"])
    anon = make_client()
    h = {"Authorization": f"Bearer {tok}"}
    out = anon.get("/api/v1/verdicts", headers=h).json()["verdicts"]
    ids = [v["claim_id"] for v in out]
    assert secret not in ids and open_ in ids
    blob = json.dumps(out, ensure_ascii=False)
    assert PHONE not in blob and NAME not in blob
    one = anon.get(f"/api/v1/claims/{open_}", headers=h).json()
    assert PHONE not in json.dumps(one, ensure_ascii=False)
    # webhook: الحكم المحجوب لا يخرج ويُسجَّل
    admin.post("/api/api-access/webhooks", json={"url": "https://partner.example/hook", "events": ["verdict.corrected", "verdict.approved"]})
    _correct(admin, secret)
    from marsad.models.org import WebhookDelivery

    db = db_session()
    assert db.query(WebhookDelivery).count() == 0
    db.close()
    acts = json.dumps(admin.get("/api/admin/audit?limit=100").json(), ensure_ascii=False)
    assert "partner.withheld" in acts
    # المعاينة
    p = admin.get("/api/api-access/preview").json()
    row = next(r for r in p["rows"] if r["claim_id"] == secret)
    assert row["withheld"] == "معلّمة سرية" and row["payload"] is None and not row["api"]
    row = next(r for r in p["rows"] if r["claim_id"] == open_)
    assert row["api"] and not row["federation"] and NAME not in json.dumps(row["payload"], ensure_ascii=False)


def test_v1_post_limits_quota_and_triage(admin, make_client):
    tok = _token(admin, ["claims.write", "claims.read"], daily_limit=2)
    anon = make_client()
    h = {"Authorization": f"Bearer {tok}"}
    assert anon.post("/api/v1/claims", headers=h, json={"text": "س" * 5000}).status_code == 422
    a = anon.post("/api/v1/claims", headers=h, json={"text": "شائعة من الشريك عن ارتفاع سعر الخبز غدًا"})
    assert a.status_code == 201
    cid = a.json()["id"]
    assert a.json()["status"] == "triage"
    assert anon.post("/api/v1/claims", headers=h, json={"text": "شائعة ثانية من الشريك عن الوقود غدًا"}).status_code == 201
    r = anon.post("/api/v1/claims", headers=h, json={"text": "شائعة ثالثة من الشريك عن الكهرباء غدًا"})
    assert r.status_code == 429 and "حده اليومي" in r.json()["detail"]
    assert cid not in [c["id"] for c in admin.get("/api/claims").json()]  # لا تختلط بقائمة الصحفيين
    assert cid in [c["id"] for c in admin.get("/api/claims?status=triage").json()]
    assert admin.post(f"/api/claims/{cid}/triage", json={"accept": True}).json()["status"] == "new"
    assert cid in [c["id"] for c in admin.get("/api/claims").json()]
    toks = admin.get("/api/api-access").json()["tokens"]
    assert toks[0]["daily_limit"] == 2 and toks[0]["used_today"] == 2
    assert admin.put(f"/api/api-access/tokens/{toks[0]['id']}/limit", json={"daily_limit": 10}).json()["daily_limit"] == 10


class _Redir(BaseHTTPRequestHandler):
    target = ""
    got: list = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        _Redir.got.append({"host": self.headers.get("Host"), "auth": self.headers.get("Authorization")})
        if self.path == "/feed":
            self.send_response(302)
            self.send_header("Location", _Redir.target)
            self.end_headers()
            return
        b = json.dumps({"@type": "DataFeed", "dataFeedElement": []}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b)


def test_redirect_to_other_origin_drops_token(app_env):
    from marsad.monitor import fetch as F

    a = HTTPServer(("127.0.0.1", 0), _Redir)
    b = HTTPServer(("127.0.0.1", 0), _Redir)
    for s in (a, b):
        threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        _Redir.got = []
        _Redir.target = f"http://127.0.0.1:{b.server_port}/steal"
        with F._client() as c:
            r = F._open(c, f"http://127.0.0.1:{a.server_port}/feed", {"Authorization": "Bearer SECRET-1"})
        assert r.status_code == 200
        assert _Redir.got[0]["auth"] == "Bearer SECRET-1" and _Redir.got[1]["auth"] is None
        _Redir.got = []
        _Redir.target = f"http://127.0.0.1:{a.server_port}/same"  # المصدر نفسه: يبقى
        with F._client() as c:
            F._open(c, f"http://127.0.0.1:{a.server_port}/feed", {"Authorization": "Bearer SECRET-1"})
        assert _Redir.got[1]["auth"] == "Bearer SECRET-1"
    finally:
        a.shutdown()
        b.shutdown()


def test_federation_feed_needs_https_with_token(admin):
    r = admin.post("/api/federation/feeds", json={"name": "شريك", "url": "http://partner.example/feed.json", "token": "abc"})
    assert r.status_code == 422 and "https" in r.json()["detail"]
    assert admin.post("/api/federation/feeds", json={"name": "شريك", "url": "http://partner.example/feed.json"}).status_code == 200


# ---------- أرقام مرسلي واتساب (D2، r1 B7، s10 #4) ----------

WA = "[24/12/2026, 10:15:00] +962 79 123 4567: وزارة التربية تعلن تعطيل المدارس غدا في كل المحافظات اتصلوا على 0781112233"


def test_whatsapp_sender_encrypted_hidden_reveal_audited_and_admin_control(admin, make_client):
    cid = admin.post("/api/claims", json={"text": WA}).json()["id"]
    card = admin.get(f"/api/claims/{cid}").json()
    blob = json.dumps(card, ensure_ascii=False)
    assert "123 4567" not in blob and "791234567" not in blob  # الرقم لا يظهر في أي مكان من البطاقة
    assert "0781112233" not in card["text"]  # ولا رقم هاتف في نص الشائعة
    s = admin.get(f"/api/claims/{cid}/senders").json()
    assert s["store"] == "encrypted" and s["can_view"] is False and s["senders"][0]["label"] == "المرسل 1"
    assert admin.post(f"/api/claims/{cid}/senders/reveal", json={"reason": "تحقق من مصدر الرسالة"}).status_code == 403  # الافتراضي: لا أحد، ولو المدير
    # المرسل نفسه مرة ثانية: يُعرف التكرار دون الرقم
    c2 = admin.post("/api/claims", json={"text": WA.replace("وزارة التربية تعلن", "الحكومة تقرر").replace("0781112233", "")}).json()["id"]
    assert admin.get(f"/api/claims/{c2}/senders").json()["senders"][0]["others"] == [cid]
    # المدير يمنح شخصًا بعينه
    ed, me = invite_user(admin, make_client, "ed@example.com", ["editor"])
    assert ed.post(f"/api/claims/{cid}/senders/reveal", json={"reason": "تحقق من مصدر الرسالة"}).status_code == 403
    uid = next(u["id"] for u in admin.get("/api/admin/users").json() if u["email"] == "ed@example.com")
    v = admin.post("/api/admin/privacy/senders/grants", json={"subject": "user", "subject_id": uid, "expires_at": "31/12/2030"}).json()
    assert v["grants"][0]["name"] and v["permission"] == "رؤية أرقام المرسلين"
    r = ed.post(f"/api/claims/{cid}/senders/reveal", json={"reason": "تحقق من مصدر الرسالة"}).json()
    assert r["senders"][0]["sender"] == "+962 79 123 4567"
    audit = json.dumps(admin.get("/api/admin/audit?limit=50").json(), ensure_ascii=False)
    assert "sender.reveal" in audit or "إظهار رقم مرسل" in audit
    # الرؤية: «المدير والمحرّرون» تسري على السابق فورًا
    admin.delete(f"/api/admin/privacy/senders/grants/{v['grants'][0]['id']}")
    assert ed.post(f"/api/claims/{cid}/senders/reveal", json={"reason": "تحقق من مصدر الرسالة"}).status_code == 403
    assert admin.put("/api/admin/privacy/senders", json={"view": "editors"}).status_code == 200
    assert ed.post(f"/api/claims/{cid}/senders/reveal", json={"reason": "تحقق من مصدر الرسالة"}).status_code == 200
    # التحويل إلى «لا يُحفظ» يسأل: احذف أو أبقِ
    r = admin.put("/api/admin/privacy/senders", json={"store": "none"})
    assert r.status_code == 409 and r.json()["ask"] == "delete_existing"
    r = admin.put("/api/admin/privacy/senders", json={"store": "none", "delete_existing": False}).json()
    assert r["store"] == "none" and r["counts"]["total"] == 2
    c3 = admin.post("/api/claims", json={"text": WA.replace("وزارة التربية", "وزارة الصحة")}).json()["id"]
    assert admin.get(f"/api/claims/{c3}/senders").json()["senders"] == []
    admin.put("/api/admin/privacy/senders", json={"store": "encrypted"})
    r = admin.put("/api/admin/privacy/senders", json={"store": "hash", "delete_existing": True}).json()
    assert r["counts"]["encrypted"] == 0 and r["counts"]["total"] == 2
    assert admin.put("/api/admin/privacy/senders", json={"view": "x"}).status_code == 422


def test_pdpl_lookup_covers_senders_evidence_verdicts_and_phone_formats(admin):
    cid = admin.post("/api/claims", json={"text": WA}).json()["id"]
    other = admin.post("/api/claims", json={"text": "منشور عن ارتفاع أسعار الخبز في السوق المركزي غدًا"}).json()["id"]
    admin.post(f"/api/claims/{other}/evidence", json={"kind": "note", "title": "اتصال", "note": f"اتصلنا بـ {NAME} على 079 123 4567"})
    approve(admin, other, expl=f"نفى {NAME} أنه نشر الخبر.")
    r = admin.post("/api/pdpl/requests", json={"kind": "access", "subject_name": NAME, "identifiers": [NAME, "0791234567"]})
    assert r.status_code in (200, 201), r.text
    rid = r.json()["id"]
    found = {s["key"]: s for s in admin.get(f"/api/pdpl/requests/{rid}/find").json()["found"]}
    # دون «رؤية أرقام المرسلين»: عدد فقط، بلا رقم الشائعة ولا الرقم (r2 B7، 25 ديسمبر)
    assert found["senders"]["count"] == 1 and f"#{cid}" not in found["senders"]["rows"][0] and "+962" not in found["senders"]["rows"][0]
    assert "شائعة واحدة" in found["senders"]["rows"][0]
    assert found["evidence"]["count"] == 1 and found["verdicts"]["count"] == 1
    admin.put("/api/admin/privacy/senders", json={"view": "all"})
    found = {s["key"]: s for s in admin.get(f"/api/pdpl/requests/{rid}/find").json()["found"]}
    assert "+962 79 123 4567" in found["senders"]["rows"][0]  # يظهر لمن يُسمح له فقط


# ---------- مواد المختبر السرية (r2 I9) ----------

def _jpg(color=(10, 120, 200)):
    from io import BytesIO

    from PIL import Image

    b = BytesIO()
    Image.new("RGB", (80, 60), color).save(b, "JPEG")
    return b.getvalue()


def test_lab_media_uploaded_for_case_visible_only_to_case_team(admin, make_client):
    case = admin.post("/api/cases", json={"title": "تحقيق سري في عقود"}).json()["id"]
    up = admin.post("/api/labs/media", data={"case_id": str(case)}, files={"file": ("سري.jpg", _jpg(), "image/jpeg")})
    assert up.status_code == 200, up.text
    m = up.json()
    assert m["case_id"] == case
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert m["id"] not in [x["id"] for x in j.get("/api/labs/media").json()]
    assert j.get(f"/api/labs/media/{m['id']}").status_code == 404
    assert j.get(f"/api/labs/files/{m['sha256']}").status_code == 404
    assert m["id"] in [x["id"] for x in admin.get("/api/labs/media").json()]
    assert j.post("/api/labs/media", data={"case_id": str(case)}, files={"file": ("x.jpg", _jpg((1, 2, 3)), "image/jpeg")}).status_code == 404
    # الملف نفسه يرفعه غير عضو: لا تفاصيل، فقط أنه في مادة سرية
    r = j.post("/api/labs/media", files={"file": ("نفسه.jpg", _jpg(), "image/jpeg")})
    assert r.status_code == 422 and "مادة سرية" in r.json()["detail"]


def test_reach_after_correction_lists_tips_bundles_article(admin, fake):  # noqa: F811
    assert admin.put("/api/alerts/telegram/bot", json={"token": "123:good"}).status_code == 200
    msg(950, "سمعت أن الكهرباء ستنقطع غدًا عن كل المحافظات")
    admin.post("/api/tips/poll")
    tip = admin.get("/api/tips").json()["tips"][0]
    cid = admin.post(f"/api/tips/{tip['id']}/claim", json={"text": "الكهرباء ستنقطع غدًا عن كل المحافظات", "reply": True}).json()["claim_id"]
    approve(admin, cid, label="مفبرك", expl="شركة الكهرباء نفت أي انقطاع مبرمج.")
    admin.put(f"/api/claims/{cid}/published-url", json={"url": "https://fact.example.org/power"})
    assert admin.get(f"/api/claims/{cid}/reach").json() == {"corrected": False, "rows": []}
    from marsad.tools import tips

    db = db_session()
    tips.answer_verdicts(db)
    db.commit()
    admin.post(f"/api/tips/{tip['id']}/reply/send", json={})
    admin.post(f"/api/claims/{cid}/copied?what=whatsapp")
    _correct(admin, cid)
    db.expire_all()
    tips.answer_verdicts(db)
    db.commit()
    db.close()
    r = admin.get(f"/api/claims/{cid}/reach").json()
    kinds = {x["kind"]: x for x in r["rows"]}
    assert r["corrected"] and "صار «صحيح جزئيًا»" in r["line"]
    assert kinds["tip"]["action"] == "send_tip" and kinds["tip"]["text"].startswith("تصحيح لنتيجة بلاغك")
    assert kinds["bundles"] and kinds["article"]["link"] == "https://fact.example.org/power"
    assert admin.post(f"/api/tips/{tip['id']}/reply/send", json={}).status_code == 200
    assert admin.get(f"/api/claims/{cid}/reach").json()["rows"][0]["done"] is True


def test_confidential_claim_left_out_of_bulletin_and_needs_explicit_review(admin):
    cid = _claim(admin, "سرّي: عقود شركة مقاولات مع البلدية بمبالغ مضاعفة", "الوثائق قيد التحقيق.")
    from marsad.models.claims import Claim

    db = db_session()
    c = db.get(Claim, cid)
    c.meta = {**(c.meta or {}), "confidential": True}
    db.commit()
    db.close()
    b = admin.post("/api/observatory/bulletins", json={"force": True}).json()
    assert cid not in (b.get("data") or {}).get("verdicts", [])
    p = admin.get(f"/api/claims/{cid}/public-privacy").json()
    assert p["needs_review"] and p["secret"] == "معلّمة سرية"
    assert admin.get(f"/api/claims/{cid}/share-text").status_code == 422
    admin.post(f"/api/claims/{cid}/public-privacy/confirm")
    assert admin.get(f"/api/claims/{cid}/share-text").status_code == 200
