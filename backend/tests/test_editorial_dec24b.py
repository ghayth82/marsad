"""الفريق J2 (24 ديسمبر، الدفعة الثانية): دقة التحقق والعمل التحريري.

درجة «قاطع» تُكتسب، النفي والتحقق المنشور اقتراح لا شائعة، «عاجل:» خارج النص، الظهور السابق يُربط، الرصد لا يضيع
موادًا، التصحيح يحتاج دليلًا جديدًا أو سببًا، قائمة موضوعات واحدة، مكتب الاعتماد، الملاحظات الداخلية، الاعتراضات،
اللهجات والبحث، التواريخ النسبية، سرية الأدلة."""

from __future__ import annotations

import random

from marsad.db import utcnow
from tests.conftest import invite_user


def _db():
    from marsad.db import get_db

    return next(get_db())


def _items(texts, kind="news", name="موقع"):
    from marsad.models.monitoring import Item, Outlet, Source
    from marsad.text import normalize_ar

    db = _db()
    o = Outlet(name=f"{name}{random.random()}", kind=kind)
    db.add(o)
    db.flush()
    src = Source(outlet_id=o.id, url=f"https://n.example/{random.random()}", kind="rss")
    db.add(src)
    db.flush()
    ids = []
    for t in texts:
        it = Item(source_id=src.id, outlet_id=o.id, url=f"https://n.example/{random.random()}", title=t[:120], text=t, norm=normalize_ar(t),
                  captured_at=utcnow(), published_at=utcnow())
        db.add(it)
        db.flush()
        ids.append(it.id)
    db.commit()
    db.close()
    return ids


def _claim(c, text="تعطيل الدوام في مدارس عمان والزرقاء غدا بسبب المنخفض الجوي"):
    r = c.post("/api/claims", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _propose(c, cid, label="مفبرك", grade="مؤشر قوي", expl="الوزارة نفت صدور أي قرار بالتعطيل في بيان رسمي.", **kw):
    return c.post(f"/api/claims/{cid}/verdict", json={"label": label, "evidence_grade": grade, "explanation": expl, **kw})


# ---------- اللهجات والبحث ----------

def test_dialect_rumor_matches_and_search_finds_word_forms(admin):
    cid = _claim(admin, "تعطيل الدوام في المدارس غدا")
    for t in ("تعطل الدوام بالمدارس بكرا", "الدوام معطل بكرة بالمدارس الحكومية"):
        sim = admin.get("/api/claims/similar", params={"text": t}).json()["similar"]
        assert sim and sim[0]["id"] == cid, (t, sim)
    for q in ("تعطل", "مدرسة"):
        found = admin.get("/api/search/all", params={"q": q}).json()
        ids = [x["id"] for g in found["groups"] if g["key"] == "claims" for x in g["items"]]
        assert cid in ids, (q, found)
    assert admin.get("/api/claims", params={"q": "مدرسة"}).json()[0]["id"] == cid


def test_dialect_helpers():
    from marsad.text import dialect_norm, term_variants

    assert dialect_norm("تعطل الدوام بالمدارس بكرا") == "تعطيل دوام مدرسه غدا"
    assert "مدارس" in term_variants("مدرسه") and "تعطيل" in term_variants("تعطل")


# ---------- التواريخ النسبية وعلامة إعادة التوجيه ----------

def test_relative_dates_from_message_time_and_forwarded_signal(admin):
    from marsad.claims.parse import parse

    r = parse("[24/12/2026, 9:41 PM] أبو أحمد: Forwarded many times\nرح تقطع النت بكرا من الساعة 8 الصبح والخميس الجاي كمان")
    rel = {x["word"]: x["text"] for x in r["relative"]}
    assert rel["بكرا"] == "الجمعة 25/12/2026" and rel["الخميس الجاي"] == "الخميس 31/12/2026"
    assert r["forwarded_many"] is True
    cid = admin.post("/api/claims", json={"text": "[24/12/2026, 9:41 PM] أبو أحمد: Forwarded many times\nرح تقطع النت بكرا من الساعة 8 الصبح"}).json()["id"]
    c = admin.get(f"/api/claims/{cid}").json()
    assert c["intake"]["relative"][0]["text"] == "الجمعة 25/12/2026"
    assert "معاد توجيهها كثيرًا" in c["why_prefill"] and "قبل أن ينتشر" not in c["why_prefill"]


# ---------- الرصد الآلي: «عاجل:» والنفي والتحقق المنشور والظهور السابق ----------

def test_auto_claim_strips_alarm_prefix_and_debunk_is_not_a_rumor(admin):
    from marsad.claims.core import auto_extract
    from marsad.models.claims import Claim
    from marsad.models.monitoring import Item

    ids = _items(["عاجل: تعطيل الدوام في مدارس عمان والزرقاء يوم الأحد بسبب المنخفض المتداول",
                  "فيديو السيول المتداول في وسط البلد قديم ويعود لعام 2022"])
    db = _db()
    made = auto_extract(db, db.get(Item, ids[0]))
    assert made and not made[0].text.startswith("عاجل")
    assert auto_extract(db, db.get(Item, ids[1])) == []
    db.commit()
    assert all(not c.text.startswith("عاجل") for c in db.query(Claim))
    db.close()


def test_denial_reported_by_news_site_is_suggested_and_earlier_items_backfilled(admin):
    rumor = "تعطيل الدوام في مدارس عمان والزرقاء غدا بسبب المنخفض الجوي"
    earlier = _items([f"مصادر: {rumor}"], name="موقع باء")
    denial = _items([f"وزارة التربية والتعليم تنفي {rumor}"], name="موقع إخباري")
    cid = _claim(admin, rumor)
    c = admin.get(f"/api/claims/{cid}").json()
    assert c["appearances"] == 1 and c["spread"]["nodes"][0]["item_id"] == earlier[0]  # ظهرت قبل ذلك في موقع باء
    sug = {s["item_id"]: s for s in c["official_suggestions"]}
    assert denial[0] in sug and sug[denial[0]]["tier_ar"] == "نفي منقول عن جهة رسمية (مصدر ثانوي)"


# ---------- درجة «قاطع» تُكتسب ----------

def test_conclusive_grade_is_earned_not_declared(admin):
    cid = _claim(admin)
    r = admin.post(f"/api/claims/{cid}/evidence", json={"kind": "note", "title": "بيان رسمي", "grade": "قاطع"})
    assert r.status_code == 422 and "«قاطع»" in r.json()["detail"]
    r = _propose(admin, cid, grade="قاطع")
    assert r.status_code == 422 and "«قاطع»" in r.json()["detail"] and '"' not in r.json()["detail"]
    ok = admin.post(f"/api/claims/{cid}/evidence", json={"kind": "official", "title": "بيان الوزارة", "url": "https://moe.gov.jo/x", "grade": "قاطع"})
    assert ok.status_code == 200, ok.text
    assert _propose(admin, cid, grade="قاطع").status_code == 200
    ev = admin.get(f"/api/claims/{cid}").json()["evidence"][0]
    assert ev["is_conclusive"] and ev["data"]["source_level"] == "primary"
    # نسخة مشتقة لا تكون «قاطع»
    r = admin.post(f"/api/claims/{cid}/evidence", json={"kind": "link", "title": "نسخة", "url": "https://x.example/a", "grade": "قاطع",
                                                        "data": {"derived": True}})
    assert r.status_code == 422


def test_correction_without_new_evidence_needs_typed_reason(admin, make_client):
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    cid = _claim(admin)
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "link", "title": "خبر", "url": "https://a.example/1"})
    assert _propose(admin, cid).status_code == 200
    assert ed.post(f"/api/claims/{cid}/approve", json={}).status_code == 200
    assert _propose(admin, cid, label="صحيح جزئيًا", correction_reason="صدر تعميم جديد").status_code == 200
    desk = ed.get("/api/claims/approval-desk").json()["rows"][0]
    assert desk["proposals"][0]["no_new_evidence"] and desk["previous"]["label"] == "مفبرك"
    r = ed.post(f"/api/claims/{cid}/approve", json={})
    assert r.status_code == 422 and "لم يُضف دليل" in r.json()["detail"]
    assert ed.post(f"/api/claims/{cid}/approve", json={"note": "اتصال هاتفي موثّق بالوزارة"}).status_code == 200
    how = ed.get(f"/api/claims/{cid}/howwe")
    if how.status_code == 200:
        assert "كان حكمنا السابق «مفبرك»" in (how.json().get("template") or how.json().get("text") or "")


# ---------- «قبل النشر» ----------

def test_prepublish_hints_names_truth_first_single_source_and_na(admin):
    cid = _claim(admin, "عاجل: الحكومة تقرر تعطيل الدوام في كل المدارس غدا")
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "link", "title": "خبر", "url": "https://a.example/1"})
    assert _propose(admin, cid, expl="الحكومة تقرر تعطيل الدوام في كل المدارس غدا كما نشر المواطن أحمد خالد العلي، والوزارة نفت.").status_code == 200
    v = admin.get(f"/api/prepublish/claim/{cid}").json()
    hint_items = {h["item"] for i in v["items"] for h in i["hints"]} | {h["item"] for h in v["other_hints"]}
    assert {"no_private_names", "truth_first", "sources"} <= hint_items
    na = {i["key"]: i["na"] for i in v["items"] if i["na"]}
    assert "minors" in na and "images" in na
    for i in v["items"]:
        if not i["na"]:
            assert admin.post(f"/api/prepublish/claim/{cid}/tick", json={"key": i["key"], "done": True}).status_code == 200
    r = admin.post(f"/api/prepublish/claim/{cid}/complete")
    assert r.status_code == 200, r.text


# ---------- قائمة موضوعات واحدة ----------

def test_one_topic_list_for_card_and_stats(admin):
    from marsad.analytics.core import options
    from marsad.observatory.places import TOPICS

    opts = admin.get("/api/stats/options").json() if admin.get("/api/stats/options").status_code == 200 else {"topics": options()["topics"]}
    assert set(opts["topics"]) == set(TOPICS)
    assert "السياسة" in TOPICS and "الرواتب" in TOPICS


# ---------- الرصد لا يضيع موادًا ----------

def test_failed_entry_does_not_commit_conditional_get_marker(admin, monkeypatch):
    from marsad.models.monitoring import Outlet, Source
    from marsad.monitor import readers, service

    db = _db()
    o = Outlet(name="موقع الاختبار", kind="news")
    db.add(o)
    db.flush()
    src = Source(outlet_id=o.id, url="https://feed.example/rss", kind="rss")
    db.add(src)
    db.commit()
    entries = [{"url": f"https://feed.example/{i}", "title": f"خبر {i}", "text": "نص"} for i in range(3)]
    monkeypatch.setitem(readers.READERS, "rss", lambda url, meta: (entries, {"etag": "W/1", "last_modified": "Thu, 24 Dec 2026"}))
    calls = {"n": 0}
    real = service.store_entry

    def flaky(db_, s, e, fetch_full=True):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("database is locked")
        return real(db_, s, e, fetch_full=False)

    monkeypatch.setattr(service, "store_entry", flaky)
    r = service.check_source(db, src, fetch_full=False, commit_every=5)
    db.commit()
    db.refresh(src)
    assert r.get("partial") and "etag" not in (src.meta or {}) and "last_modified" not in (src.meta or {})
    assert "ستُعاد المحاولة" in src.last_error
    db.close()


# ---------- مكتب الاعتماد والملاحظات والاعتراضات ----------

def test_desk_facts_sort_and_internal_notes_with_mentions(admin, make_client):
    ed, _ = invite_user(admin, make_client, "sara@example.com", ["editor"])
    cid = _claim(admin)
    assert _propose(admin, cid).status_code == 200
    d = ed.get("/api/claims/approval-desk", params={"sort": "reach"}).json()
    assert d["sort"] == "reach" and d["rows"][0]["reach"] == {"appearances": 0, "outlets": 0, "tips": 0} and d["rows"][0]["age_from"]
    r = admin.post(f"/api/claims/{cid}/notes", json={"body": "@sara راجعي الرقم في البيان من فضلك"})
    assert r.status_code == 200 and r.json()["notes"][0]["mentions"] == ["sara"]
    items = ed.get("/api/me/notifications").json()["items"]
    assert any("ذكرك" in n["text"] for n in items)
    r = ed.post(f"/api/claims/{cid}/notes", json={"body": "نحتاج تسجيل المكالمة", "request_evidence": True})
    assert r.json()["notes"][-1]["kind"] == "evidence_request"


def test_appeals_register_and_transparency_count(admin, make_client):
    cid = _claim(admin)
    r = admin.post(f"/api/claims/{cid}/appeals", json={"complainant": "مكتب المحامي", "contact": "0790000000", "channel": "البريد",
                                                     "text": "نعترض على الحكم لأن البيان صدر لاحقًا"})
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["status"] == "open" and a["due_at"]
    assert admin.put(f"/api/appeals/{a['id']}", json={"outcome": "rejected", "note": ""}).status_code == 422
    r = admin.put(f"/api/appeals/{a['id']}", json={"outcome": "upheld", "note": "البيان الجديد يغيّر الحكم"})
    assert r.status_code == 200 and "صحّح الحكم" in r.json()["message"]
    s = admin.get("/api/appeals").json()["summary"]
    assert s["total"] == 1 and s["upheld"] == 1


# ---------- سرية الأدلة ----------

def test_confidential_evidence_in_how_we_verified(admin):
    from marsad.models.claims import Claim, Evidence, Verdict
    from marsad.observatory.howwe import template

    cid = _claim(admin)
    for body in ({"kind": "note", "title": "اتصلنا بالدكتور سامر في المستشفى", "data": {"confidential": "described", "public_desc": "مصدر طبي في المستشفى"}},
                 {"kind": "note", "title": "قال لنا فلان من الديوان", "data": {"confidential": "internal"}}):
        assert admin.post(f"/api/claims/{cid}/evidence", json=body).status_code == 200
    r = admin.post(f"/api/claims/{cid}/evidence", json={"kind": "note", "title": "x", "data": {"confidential": "described"}})
    assert r.status_code == 422
    db = _db()
    c = db.get(Claim, cid)
    t = template(db, c, Verdict(claim_id=cid, label="مفبرك", evidence_grade="مؤشر قوي", explanation=""))
    assert "مصدر طبي في المستشفى" in t and "سامر" not in t and "الديوان" not in t
    assert db.query(Evidence).count() == 2
    db.close()


# ---------- المختبر والأرقام ----------

def test_ocr_noise_and_percentage_points():
    from marsad.labs.media import readable

    assert not readable("Zz") and not readable("wm)") and readable("وزارة الصحة تحذر")

    class F:
        id, indicator, value, unit, as_of, agency, url, keywords = 1, "البطالة", 4.2, "٪", "2026", "دائرة الإحصاءات", "", ["البطالة"]

    from marsad.tools import figures

    orig = figures.latest
    figures.latest = lambda db: [F()]
    try:
        m = figures.match(None, "نسبة البطالة 35 بالمئة")
    finally:
        figures.latest = orig
    assert m and m[0]["diff_text"] == "فرق 30.8 نقطة أعلى" and m[0]["text"].startswith("في الشائعة 35٪ مقابل 4.2٪")
