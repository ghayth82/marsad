"""قدرات 24 ديسمبر (الفريق H6): المطابقة بالمعنى، مطابقة البلاغات، حماية البيانات الشخصية، الجلسة المباشرة،
«الأجدر بالتحقق»، أرشيف المراصد الشريكة، دقة المحركات، «ماذا فعلتُ اليوم»، الردود الجاهزة، العربية الميسّرة."""

import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from tests.conftest import invite_user
from tests.test_analysis import feed  # noqa: F401
from tests.test_tools import SENT, approve, fake, msg  # noqa: F401


# نموذج معنى وهمي للاختبار: كلمات «المعنى» نفسها بأي لهجة تقع على المحور نفسه
CONCEPTS = [("خبز", "الخبز", "العيش", "ربطه"), ("غلا", "رفع", "ارتفاع", "اغلي", "زياده", "صار اغلي", "سعر"),
            ("مدارس", "المدارس", "دوام"), ("اغلاق", "تعطيل", "تسكير", "مسكره")]


def _fake_vec(text):
    from marsad.text import normalize_ar

    n = normalize_ar(text)
    v = np.zeros(len(CONCEPTS) + 1, dtype=np.float32)
    for i, words in enumerate(CONCEPTS):
        v[i] = sum(n.count(w) for w in words)
    v[-1] = 0.05
    return v.tolist()


@pytest.fixture
def meaning(monkeypatch):
    """يشغّل المطابقة بالمعنى بنموذج وهمي (بدل llama-server)."""
    from marsad import semantic

    monkeypatch.setenv("MARSAD_EMBED_URL", "http://embed.invalid")
    monkeypatch.setattr(semantic, "_embed_raw", lambda texts, model: [_fake_vec(t) for t in texts])
    return semantic


def _db():
    from marsad.db import get_db

    return next(get_db())


# ---------- 1. المطابقة بالمعنى ----------

def test_semantic_off_by_default_and_lexical_fallback(admin):
    s = admin.get("/api/semantic").json()
    assert s["enabled"] is False and s["ready"] is False and "بالكلمات" in s["reason"] and "على هذا الجهاز" in s["explain"]
    assert {m["id"] for m in s["models"]} >= {"embeddinggemma-300m", "bge-m3"}
    # مطفأة: المطابقة الحرفية تعمل كما كانت
    admin.post("/api/claims", json={"text": "رفع سعر ربطة الخبز إلى دينار اعتبارًا من الغد"})
    r = admin.get("/api/claims/similar", params={"text": "رفع سعر ربطة الخبز إلى دينار من الغد"}).json()
    assert r["similar"] and not r["similar"][0].get("semantic")


def test_semantic_enable_requires_admin_and_model(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.put("/api/semantic", json={"enabled": True}).status_code == 403
    s = admin.put("/api/semantic", json={"enabled": True}).json()
    assert s["enabled"] is True and s["ready"] is False and "غير منزَّل" in s["reason"]
    assert admin.put("/api/semantic", json={"model": "nope"}).status_code == 422


def test_semantic_matches_other_dialect(admin, meaning):
    cid = admin.post("/api/claims", json={"text": "الحكومة ترفع سعر ربطة الخبز إلى دينار"}).json()["id"]
    admin.post("/api/claims", json={"text": "تعطيل دوام المدارس يوم الأحد بسبب الثلج"})
    admin.put("/api/semantic", json={"enabled": True})
    r = admin.post("/api/semantic/index").json()
    assert r["indexed"] == 2 and r["vectors"]["claim"] == 2 and r["ready"] is True
    # عامية، كلمات مختلفة تمامًا: لا تطابق حرفي، لكن قريب بالمعنى
    text = "العيش صار اغلى كتير هالفترة"
    sim = admin.get("/api/claims/similar", params={"text": text}).json()["similar"]
    assert sim and sim[0]["id"] == cid and sim[0]["by"] == "meaning" and sim[0]["semantic"] >= 0.8
    # فهرسة ثانية: لا شيء جديد
    assert admin.post("/api/semantic/index").json()["indexed"] == 0


def test_semantic_unavailable_backend_degrades(admin, monkeypatch):
    from marsad import semantic

    monkeypatch.setenv("MARSAD_EMBED_URL", "http://embed.invalid")

    def boom(texts, model):
        raise semantic.SemanticUnavailable("down")

    monkeypatch.setattr(semantic, "_embed_raw", boom)
    admin.put("/api/semantic", json={"enabled": True})
    admin.post("/api/claims", json={"text": "الحكومة ترفع سعر ربطة الخبز إلى دينار"})
    assert admin.get("/api/claims/similar", params={"text": "العيش صار اغلى كتير"}).status_code == 200
    assert admin.post("/api/semantic/index").json()["indexed"] == 0


def test_near_duplicate_pairs_hook(admin, meaning):
    admin.put("/api/semantic", json={"enabled": True})
    db = _db()
    pairs = meaning.near_duplicate_pairs(db, ["رفعوا سعر الخبز", "العيش صار أغلى", "تعطيل المدارس غدًا"])
    db.close()
    assert [(a, b) for a, b, _ in pairs] == [(0, 1)]


# ---------- 2. مطابقة البلاغات ----------

def test_tip_auto_matches_approved_verdict_and_reply_needs_click(admin, fake):  # noqa: F811
    cid = admin.post("/api/claims", json={"text": "قرار بإغلاق جميع المدارس في المملكة غدًا بسبب العاصفة"}).json()["id"]
    approve(admin, cid, label="مفبرك", expl="لم يصدر أي قرار بالإغلاق عن وزارة التربية.")
    admin.put(f"/api/claims/{cid}/published-url", json={"url": "https://fact.example.org/schools"})
    assert admin.put("/api/alerts/telegram/bot", json={"token": "123:good"}).status_code == 200
    msg(700, "هل صحيح قرار بإغلاق جميع المدارس في المملكة غدًا؟")
    assert admin.post("/api/tips/poll").json()["tips"] == 1
    tip = admin.get("/api/tips").json()["tips"][0]
    assert tip["matches"] == 1
    sent_before = len(SENT)
    m = admin.get(f"/api/tips/{tip['id']}/matches").json()
    first = m["matches"][0]
    assert first["kind"] == "ours" and first["claim_id"] == cid and "يطابق حكمًا سابقًا" in first["banner"]
    assert "الحكم: مفبرك" in first["reply"] and "https://fact.example.org/schools" in first["reply"] and tip["code"] in first["reply"]
    assert len(SENT) == sent_before  # لا إرسال دون ضغطة
    r = admin.post(f"/api/tips/{tip['id']}/reply-match", json={"claim_id": cid, "text": first["reply"] + "\nمع التحية"})
    assert r.status_code == 200 and r.json()["status"] == "answered"
    assert SENT[-1]["chat_id"] == 700 and "مع التحية" in SENT[-1]["text"]
    assert admin.post(f"/api/tips/{tip['id']}/reply-match", json={"claim_id": cid}).status_code == 422  # مرة واحدة


def test_tip_match_ignores_unapproved(admin, fake):  # noqa: F811
    admin.post("/api/claims", json={"text": "قرار بإغلاق جميع المدارس في المملكة غدًا بسبب العاصفة"})
    admin.put("/api/alerts/telegram/bot", json={"token": "123:good"})
    msg(701, "قرار بإغلاق جميع المدارس في المملكة غدا")
    admin.post("/api/tips/poll")
    tip = admin.get("/api/tips").json()["tips"][0]
    assert tip["matches"] == 0
    assert admin.get(f"/api/tips/{tip['id']}/matches").json()["matches"] == []


# ---------- 3. حماية البيانات الشخصية ----------

def test_pdpl_request_register_find_export(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.get("/api/pdpl").status_code == 403
    admin.post("/api/claims", json={"text": "قال سامي العبدالله إن الأسعار سترتفع غدًا بنسبة 20%", "speaker": "سامي العبدالله"})
    r = admin.post("/api/pdpl/requests", json={"kind": "access", "subject_name": "سامي العبدالله", "subject_contact": "s@example.com",
                                               "identifiers": ["0790000000"]})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["code"].startswith("R-") and d["kind_ar"] == "الاطلاع على بياناته" and 29 <= d["days_left"] <= 30 and not d["late"]
    assert admin.post("/api/pdpl/requests", json={"kind": "x", "subject_name": "أحد"}).status_code == 422
    found = admin.get(f"/api/pdpl/requests/{d['id']}/find").json()["found"]
    by = {s["key"]: s for s in found}
    assert by["claims"]["count"] == 1 and "contacts" in by
    ex = admin.get(f"/api/pdpl/requests/{d['id']}/export?fmt=docx")
    assert ex.status_code == 200 and ex.content[:2] == b"PK"
    assert admin.patch(f"/api/pdpl/requests/{d['id']}", json={"status": "rejected"}).status_code == 422  # الرفض بسبب
    u = admin.patch(f"/api/pdpl/requests/{d['id']}", json={"status": "done", "note": "أُرسلت النسخة"}).json()
    assert u["status"] == "done" and u["closed_at"] and "أُرسلت النسخة" in u["log"][-1]["text"]
    o = admin.get("/api/pdpl").json()
    assert "محامٍ" in o["disclaimer"] and o["requests"][0]["code"] == d["code"]


def test_pdpl_due_notification_once(admin):
    from marsad import pdpl
    from marsad.models.capabilities import DataSubjectRequest

    r = admin.post("/api/pdpl/requests", json={"kind": "erasure", "subject_name": "منى"}).json()
    db = _db()
    row = db.get(DataSubjectRequest, r["id"])
    row.due_at = datetime.now(timezone.utc) - timedelta(days=1)
    db.commit()
    assert pdpl.due_notifications(db) == 1 and pdpl.due_notifications(db) == 0
    db.commit()
    db.close()
    assert admin.get("/api/pdpl").json()["requests"][0]["late"] is True


def test_pdpl_retention_preview_then_click(admin, fake):  # noqa: F811
    from marsad.models.tools import Tip

    admin.put("/api/alerts/telegram/bot", json={"token": "123:good"})
    msg(702, "بلاغ قديم عن شيء ما حدث في المدينة")
    admin.post("/api/tips/poll")
    tid = admin.get("/api/tips").json()["tips"][0]["id"]
    admin.post(f"/api/tips/{tid}/reject", json={"note": "مكرر"})
    db = _db()
    db.get(Tip, tid).received_at = datetime.now(timezone.utc) - timedelta(days=400)
    db.commit()
    db.close()
    prev = {x["key"]: x for x in admin.get("/api/pdpl").json()["retention"]}
    assert prev["tips"]["days"] is None and prev["tips"]["due"] == 0  # لا مدة = لا شيء
    assert admin.put("/api/pdpl/retention", json={"values": {"tips": 5}}).status_code == 422
    prev = {x["key"]: x for x in admin.put("/api/pdpl/retention", json={"values": {"tips": 365}}).json()["retention"]}
    assert prev["tips"]["due"] == 1
    assert admin.get("/api/tips?status=all").json()["tips"]  # المعاينة لا تحذف
    assert admin.post("/api/pdpl/retention/tips/run", json={"confirm": ""}).status_code == 422
    r = admin.post("/api/pdpl/retention/tips/run", json={"confirm": "نفّذ"}).json()
    assert r["rows"] == 1 and admin.get("/api/tips?status=all").json()["tips"] == []


def test_pdpl_breach_clocks_and_records(admin):
    b = admin.post("/api/pdpl/breaches", json={"title": "تسرّب قائمة البريد",
                                               "discovered_at": (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat()}).json()
    c24, c72 = b["clocks"]
    assert c24["hours"] == 24 and c24["late"] is True and c72["late"] is False and c72["left_hours"] > 40
    for step in ("assess", "dpo"):
        b = admin.post(f"/api/pdpl/breaches/{b['id']}/step", json={"step": step}).json()
    assert b["clocks"][0]["met"] is True and b["status"] == "open"
    b = admin.post(f"/api/pdpl/breaches/{b['id']}/step", json={"step": "contain"}).json()
    assert b["status"] == "contained"
    assert admin.put("/api/pdpl/config", json={"dpo_name": "ليلى", "dpo_contact": "dpo@example.org"}).json()["dpo_name"] == "ليلى"
    doc = admin.get("/api/pdpl/records?fmt=text")
    assert doc.status_code == 200 and "ليلى" in doc.text and "دفتر المصادر" in doc.text and "محامٍ" in doc.text


# ---------- 4. الجلسة المباشرة ----------

def test_live_session_text_fallback_scores_and_claim(admin, make_client, monkeypatch):
    monkeypatch.delenv("MARSAD_SAWTI_URL", raising=False)
    monkeypatch.setenv("MARSAD_WHISPER_CLI", "")
    s = admin.post("/api/live-sessions", json={"title": "المؤتمر الصحفي", "source": "mic"}).json()
    assert s["transcription"]["available"] is False and "اكتب ما يُقال" in s["transcription"]["reason"]
    r = admin.post(f"/api/live-sessions/{s['id']}/chunk", files={"file": ("c.webm", b"\x1aE\xdf\xa3")}, data={"offset": "5"}).json()
    assert r["available"] is False and r["segments"] == []  # لا تفريغ: يقال ذلك ولا يُخترع
    t = admin.post(f"/api/live-sessions/{s['id']}/text", json={
        "text": "نرحب بكم جميعًا في هذا المؤتمر. ارتفعت نسبة البطالة إلى 22% هذا العام حسب وزارة العمل.", "at": 61}).json()
    segs = t["segments"]
    assert len(segs) == 2
    worthy = max(segs, key=lambda x: x["score"])
    assert worthy["worthy"] and "فيه رقم" in worthy["reasons"] and "يذكر جهة رسمية" in worthy["reasons"] and worthy["at"] == "00:01:01"
    assert not min(segs, key=lambda x: x["score"])["worthy"]
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.get(f"/api/live-sessions/{s['id']}").status_code == 403  # جلسة زميل
    c = admin.post(f"/api/live-sessions/{s['id']}/segments/{worthy['id']}/claim", json={"speaker": "الوزير"}).json()
    card = admin.get(f"/api/claims/{c['claim_id']}").json()
    assert any("الجلسة المباشرة" in e["title"] and "00:01:01" in e["title"] for e in card["evidence"])
    assert admin.post(f"/api/live-sessions/{s['id']}/segments/{worthy['id']}/claim", json={}).status_code == 422
    e = admin.post(f"/api/live-sessions/{s['id']}/end").json()
    assert e["status"] == "ended" and e["segments"][1]["claim_id"] == c["claim_id"]
    assert admin.post(f"/api/live-sessions/{s['id']}/text", json={"text": "جملة بعد الانتهاء"}).status_code == 422


def test_live_chunk_uses_transcriber(admin, monkeypatch):
    from marsad import livesession

    monkeypatch.setattr(livesession, "availability", lambda: {"available": True, "engine": "test", "reason": ""})
    monkeypatch.setattr(livesession, "transcribe_file", lambda p: {"available": True, "segments": [
        {"start": 1.0, "end": 3.0, "text": "أنفقنا 40 مليون دينار على الطرق العام الماضي"}]})
    s = admin.post("/api/live-sessions", json={"source": "mic"}).json()
    r = admin.post(f"/api/live-sessions/{s['id']}/chunk", files={"file": ("c.webm", b"abc")}, data={"offset": "30"}).json()
    assert r["available"] and r["segments"][0]["start"] == 31.0 and r["segments"][0]["worthy"]


def test_worthiness_rules():
    from marsad import worthiness

    assert worthiness.score("شكرًا لكم وأهلًا وسهلًا بالجميع")["score"] < 0.3
    s = worthiness.score("أعلنت الحكومة أن جميع الطلاب حصلوا على اللقاح بنسبة 100%")
    assert s["score"] >= 0.5 and {"فيه نسبة", "حكم مطلق", "يذكر جهة رسمية"} <= set(s["reasons"])


# ---------- 5. «الأجدر بالتحقق» ----------

def test_worthy_items_sort(admin, feed):  # noqa: F811
    feed("موقع", "افتتاح معرض للكتاب", "زار الجمهور المعرض")
    feed("موقع", "ارتفاع البطالة إلى 22%", "قالت وزارة العمل إن نسبة البطالة بلغت 22% أكثر من العام الماضي")
    r = admin.get("/api/worthy-items").json()
    assert r["by"] == "worthy" and r["items"][0]["title"].startswith("ارتفاع البطالة")
    assert "فيه رقم" in r["items"][0]["reasons"] and "«فيه رقم»" in r["items"][0]["why"]
    assert r["items"][0]["worthiness"] > r["items"][1]["worthiness"]


# ---------- 6. أرشيف المراصد الشريكة ----------

def _published(admin, text, url):
    cid = admin.post("/api/claims", json={"text": text, "speaker": "شخص ما"}).json()["id"]
    approve(admin, cid, label="مفبرك", expl="لا أصل للخبر.")
    assert admin.put(f"/api/claims/{cid}/published-url", json={"url": url}).status_code == 200
    return cid


def test_federation_outgoing_off_by_default_token_and_withheld(admin):
    _published(admin, "صورة لفيضان في وسط عمّان اليوم صباحًا", "https://fact.example.org/flood")
    hidden = _published(admin, "منشور يتهم جارًا باسمه بسرقة سيارة في الحي", "https://fact.example.org/hidden")
    admin.put(f"/api/claims/{hidden}/privacy", json={"private_people": True})
    unpub = admin.post("/api/claims", json={"text": "حكم معتمد لم يُنشر رابطه بعد للعامة"}).json()["id"]
    approve(admin, unpub)
    assert admin.get("/api/federation/feed").status_code == 404  # مطفأ
    r = admin.put("/api/federation/outgoing", json={"enabled": True}).json()
    tok = r["token"]
    assert tok and r["enabled"] and r["has_token"]
    assert admin.get("/api/federation/feed", headers={"Authorization": "Bearer wrong"}).status_code == 404
    assert admin.get("/api/federation/feed", params={"token": tok}).status_code == 400  # الرمز في الرابط مرفوض
    f = admin.get("/api/federation/feed", headers={"Authorization": f"Bearer {tok}"}).json()
    texts = [x["claimReviewed"] for x in f["dataFeedElement"]]
    assert texts == ["صورة لفيضان في وسط عمّان اليوم صباحًا"]
    el = f["dataFeedElement"][0]
    assert "ratingValue" not in el["reviewRating"] and el["reviewRating"]["alternateName"] == "مفبرك"
    assert "author" not in el["itemReviewed"] and el["identifier"]
    assert "/claims/" not in json.dumps(f)  # لا عنوان داخلي
    assert admin.get("/api/federation").json()["outgoing"]["count"] == 1
    admin.put("/api/federation/outgoing", json={"enabled": False})
    assert admin.get("/api/federation/feed", headers={"Authorization": f"Bearer {tok}"}).status_code == 404


def test_federation_import_partner_shown_as_partner(admin):
    f = admin.post("/api/federation/feeds", json={"name": "مرصد الجيران"}).json()
    payload = {"@type": "DataFeed", "dataFeedElement": [
        {"@type": "ClaimReview", "identifier": "p1", "url": "https://partner.example/1", "datePublished": "2026-12-01",
         "claimReviewed": "قرار بإغلاق جميع المدارس في المملكة غدًا بسبب العاصفة", "reviewRating": {"alternateName": "مفبرك"},
         "author": {"name": "مرصد الجيران"}, "itemReviewed": {"author": {"name": "فلان"}}}]}
    r = admin.post(f"/api/federation/feeds/{f['id']}/import",
                   files={"file": ("payload.json", json.dumps(payload, ensure_ascii=False).encode())}).json()
    assert r["count"] == 1 and r["result"]["new"] == 1
    # مرة ثانية: لا تكرار
    assert admin.post(f"/api/federation/feeds/{f['id']}/import", files={"file": ("payload.json", json.dumps(payload).encode())}).json()["count"] == 1
    m = admin.post("/api/labs/seen-before", data={"text": "قرار بإغلاق جميع المدارس في المملكة غدا"}).json()["matches"]
    p = [x for x in m if x.get("kind") == "partner"]
    assert p and "حكم من مرصد شريك" in p[0]["banner"] and "ليس حكمًا لنا" in p[0]["banner"] and p[0]["url"] == "https://partner.example/1"
    db = _db()
    from marsad.models.capabilities import PartnerVerdict

    pv = db.query(PartnerVerdict).one()
    assert "فلان" not in json.dumps(pv.data, ensure_ascii=False)  # لا اسم قائل من الشريك
    db.close()
    assert admin.post(f"/api/federation/feeds/{f['id']}/import", files={"file": ("x.json", b"not json")}).status_code == 422
    assert admin.post("/api/federation/feeds", json={"name": "س", "url": "ftp://x"}).status_code == 422


# ---------- 7. دقة المحركات ----------

def test_engine_accuracy_by_dialect_and_export(admin):
    from marsad.insights import dialect_of

    assert dialect_of("شو القصة هسا؟ بدي أفهم") == "أردنية وشامية"
    assert dialect_of("أعلنت الوزارة اليوم القرار") == "فصحى"
    r = admin.get("/api/insights/engine-accuracy?by=dialect").json()
    assert r["by"] == "dialect" and r["rows"] == [] and "تقدير" in r["note"]
    x = admin.get("/api/insights/engine-accuracy?by=topic&fmt=xlsx")
    assert x.status_code == 200 and x.content[:2] == b"PK"


# ---------- 9. الردود الجاهزة ----------

def test_reply_templates(admin):
    cid = _published(admin, "صورة لفيضان في وسط عمّان اليوم صباحًا تنتشر على واتساب ويقال إنها حديثة جدا", "https://fact.example.org/flood")
    r = admin.get(f"/api/claims/{cid}/replies").json()
    assert r["x_len"] <= 280 and r["x"].startswith("مفبرك:") and "https://fact.example.org/flood" in r["x"]
    assert "*مفبرك*" in r["whatsapp"] and "https://fact.example.org/flood" in r["whatsapp"]
    assert "درجة" not in r["x"]
    other = admin.post("/api/claims", json={"text": "ادّعاء دون حكم بعد يحتاج تحققًا"}).json()["id"]
    assert admin.get(f"/api/claims/{other}/replies").status_code == 422
    admin.put(f"/api/claims/{cid}/privacy", json={"private_people": True})
    r = admin.get(f"/api/claims/{cid}/replies").json()  # أسماء الأشخاص العاديين تُجهَّل آليًا (القالب الواحد، 24 ديسمبر مساءً)
    assert r["private_people"] and "يُتداول:" in r["x"]


# ---------- 10. ماذا فعلتُ اليوم ----------

def test_my_day_log_and_export(admin):
    cid = admin.post("/api/claims", json={"text": "ادّعاء جديد عن ارتفاع الأسعار هذا الأسبوع"}).json()["id"]
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "link", "title": "بيان الوزارة", "url": "https://gov.example/a"})
    d = admin.get("/api/me/day").json()
    assert d["total"] >= 2 and d["claims"] >= 1
    keys = {g["key"] for g in d["groups"]}
    assert "claims" in keys
    doc = admin.get("/api/me/day?fmt=text")
    assert doc.status_code == 200 and "للمناوبة التالية" in doc.text
    assert admin.get("/api/me/day?date=bad").status_code == 422


# ---------- 11. العربية الميسّرة ----------

def test_easy_arabic_preference_saved(admin):
    r = admin.patch("/api/me/preferences", json={"appearance": {"easy": True}})
    assert r.status_code == 200, r.text
    assert admin.get("/api/me").json()["preferences"]["appearance"]["easy"] is True


# ---------- الحماية العامة ----------

def test_catalog_lists_optional_models_separately(admin, monkeypatch):
    from marsad.engines import local

    chat = {m["id"] for m in local.catalog()}
    assert "embeddinggemma-300m" not in chat and "whisper-small" not in chat
    assert local.get("whisper-small")["kind"] == "speech" and local.get("bge-m3")["kind"] == "embedding"
    real = local.lock_data()
    monkeypatch.setattr(local, "lock_data", lambda: {k: v for k, v in real.items() if k != "embeddinggemma-300m"})
    r = admin.post("/api/engines/local/embeddinggemma-300m/download")
    assert r.status_code == 400 and "لم يُنسخ" in r.json()["detail"]  # لا تنزيل إلا من نسخة غيث ببصمتها
