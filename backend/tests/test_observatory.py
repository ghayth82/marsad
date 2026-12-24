"""المرصد العام: النشرة الأسبوعية، خريطة الإشاعات (المحافظة والموضوع)، التحذير الموسمي، «كيف تحققنا»."""

from __future__ import annotations

import random
from datetime import date, datetime, timedelta, timezone

from marsad.db import utcnow
from tests.conftest import invite_user


def _db():
    from marsad.db import get_db

    return next(get_db())


def whole_text(b):
    return "\n".join(s["body"] for s in b["sections"])


def _verdict(c, cid, label="مضلل", grade="مؤشر قوي", expl="شرح كافٍ للحكم المقترح هنا."):
    r = c.post(f"/api/claims/{cid}/verdict", json={"label": label, "evidence_grade": grade, "explanation": expl})
    assert r.status_code == 200, r.text


def _items(texts, when=None, claim_id=None, kind="appearance"):
    """مواد مرصودة (ونصها الموحّد للبحث)، وتُربط بادّعاء إن طُلب."""
    from marsad.models.claims import ClaimItem
    from marsad.models.monitoring import Item, Outlet, Source
    from marsad.text import normalize_ar

    db = _db()
    o = Outlet(name="موقع إخباري")
    db.add(o)
    db.flush()
    src = Source(outlet_id=o.id, url=f"https://news.example/{random.random()}", kind="rss")
    db.add(src)
    db.flush()
    ids = []
    for k, t in enumerate(texts):
        at = when or utcnow()
        it = Item(source_id=src.id, outlet_id=o.id, url=f"https://news.example/{k}{random.random()}", title=t[:90], text=t,
                  norm=normalize_ar(t), captured_at=at, published_at=at)
        db.add(it)
        db.flush()
        ids.append(it.id)
        if claim_id:
            db.add(ClaimItem(claim_id=claim_id, item_id=it.id, kind=kind, added_at=at))
    db.commit()
    db.close()
    return ids


# ---------- المكان والموضوع ----------

def test_suggest_governorate_and_topic_with_variants():
    from marsad.observatory.places import suggest

    s = suggest("انقطاع الكهرباء في الرمثا واربد غدًا")
    assert s["governorate"] == "إربد" and s["topic"] == "الخدمات" and "الرمثا" in s["matched"]["governorate"]
    assert suggest("للزرقاء نصيب من الأمطار والثلوج")["governorate"] == "الزرقاء"
    assert suggest("بالعقبة: إطلاق نار قرب الميناء")["governorate"] == "العقبة"
    assert suggest("تأجيل امتحانات التوجيهي في الكرك")["topic"] == "التعليم"
    assert suggest("سلطنة عمان تعلن زيادة الرواتب")["governorate"] == ""  # ليست عمّان
    assert suggest("خبر عام بلا مكان")["governorate"] == "" and suggest("خبر عام بلا مكان")["topic"] == "أخرى"
    assert suggest("صورة سحاب كثيف فوق البحر")["governorate"] == ""  # كلمة عامة لا اسم مدينة
    assert suggest("وفاة في مخيم البقعة")["governorate"] == "البلقاء"


def test_claim_place_auto_then_journalist_choice(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    r_ = invite_user(admin, make_client, "r@example.com", ["researcher"])[0]
    cid = j.post("/api/claims", json={"text": "تعطيل المدارس في إربد غدًا بسبب المنخفض"}).json()["id"]
    p = j.get(f"/api/claims/{cid}/place").json()
    assert p["governorate"] == "إربد" and not p["manual"] and len(p["governorates"]) == 12
    r = j.put(f"/api/claims/{cid}/place", json={"governorate": "عجلون", "topic": "التعليم"})
    assert r.status_code == 200 and r.json()["manual"] and r.json()["auto_governorate"] == "إربد"
    assert j.put(f"/api/claims/{cid}/place", json={"governorate": "دمشق"}).status_code == 422
    assert r_.put(f"/api/claims/{cid}/place", json={"governorate": "إربد"}).status_code == 403  # الباحث يقرأ فقط
    back = j.put(f"/api/claims/{cid}/place", json={"reset": True}).json()
    assert back["governorate"] == "إربد" and not back["manual"]
    rows = admin.get("/api/admin/audit", params={"action": "claim.place"}).json()
    assert rows and rows[0]["action_ar"] == "تحديد محافظة الادّعاء وموضوعه"


def test_map_counts_by_governorate_topic_and_period(admin):
    a = admin.post("/api/claims", json={"text": "انقطاع المياه عن الزرقاء والرصيفة"}).json()["id"]
    admin.post("/api/claims", json={"text": "ارتفاع أسعار البنزين في الزرقاء"})
    admin.post("/api/claims", json={"text": "منخفض وثلوج على عجلون"})
    admin.post("/api/claims", json={"text": "قرار لا مكان له في النص"})
    m = admin.get("/api/observatory/map", params={"verdicts": "all"}).json()
    gov = {g["name"]: g["n"] for g in m["governorates"]}
    assert gov["الزرقاء"] == 2 and gov["عجلون"] == 1 and m["unknown"]["n"] == 1 and m["total"] == 4
    assert a in next(g for g in m["governorates"] if g["name"] == "الزرقاء")["ids"]
    only = admin.get("/api/observatory/map", params={"topic": "الخدمات", "verdicts": "all"}).json()
    assert {g["name"]: g["n"] for g in only["governorates"]}["الزرقاء"] == 1
    assert admin.get("/api/observatory/map", params={"topic": "رياضة"}).status_code == 422
    future = (date.today() + timedelta(days=30)).isoformat()
    assert admin.get("/api/observatory/map", params={"from": future}).json()["total"] == 0
    x = admin.get("/api/observatory/map/export", params={"fmt": "xlsx"})
    assert x.status_code == 200 and x.content[:2] == b"PK"
    t = admin.get("/api/observatory/map/export", params={"fmt": "text"}).text
    assert "الزرقاء" in t and "2" in t


# ---------- «كيف تحققنا» ----------

def test_howwe_template_review_and_use_everywhere(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    cid = j.post("/api/claims", json={"text": "صورة لفيضان في عمّان اليوم"}).json()["id"]
    assert j.get(f"/api/claims/{cid}/howwe").json()["available"] is False  # لا حكم معتمد بعد
    j.post(f"/api/claims/{cid}/evidence", json={"kind": "note", "title": "اتصلت بالدفاع المدني فنفى وقوع أي فيضان اليوم", "grade": "مؤشر قوي"})
    j.post(f"/api/claims/{cid}/evidence", json={"kind": "check", "title": "الصورة منشورة في 2019 من بلد آخر", "grade": "قاطع",
                                                "is_conclusive": True})
    _verdict(j, cid, "مضلل", "قاطع")
    assert ed.post(f"/api/claims/{cid}/approve", json={}).status_code == 200
    h = j.get(f"/api/claims/{cid}/howwe").json()
    assert h["available"] and h["status"] == "draft"
    assert "اتصلنا بالدفاع المدني" in h["text"] and "2019" in h["text"] and "دليل قاطع" in h["text"]
    assert "راجع محرّر ثانٍ" in h["text"] and "«مضلل»" in h["text"]
    # قبل الاعتماد: لا يدخل البطاقة ولا التقرير
    assert j.get(f"/api/claims/{cid}/card").json()["how"] == ""
    assert "كيف تحققنا" not in j.get(f"/api/export/claim/{cid}", params={"fmt": "text"}).text
    r = j.put(f"/api/claims/{cid}/howwe", json={"text": "تواصلنا مع الدفاع المدني فنفى، ووجدنا الصورة منشورة عام 2019."})
    assert r.status_code == 200 and r.json()["status"] == "draft" and r.json()["source"] == "manual"
    assert j.put(f"/api/claims/{cid}/howwe", json={"text": "قصير"}).status_code == 422
    assert j.post(f"/api/claims/{cid}/howwe/approve", json={}).status_code == 403  # المراجعة الثنائية: كاتبه لا يعتمده
    a = ed.post(f"/api/claims/{cid}/howwe/approve", json={}).json()
    assert a["status"] == "approved" and a["approved_by"] == "ed"
    assert "منشورة عام 2019" in j.get(f"/api/claims/{cid}/card").json()["how"]
    rep = j.get(f"/api/export/claim/{cid}", params={"fmt": "text"}).text
    assert "كيف تحققنا" in rep and "منشورة عام 2019" in rep
    # تعديل بعد الاعتماد يعيده مسودة
    j.put(f"/api/claims/{cid}/howwe", json={"text": "تواصلنا مع الدفاع المدني فنفى ذلك، ووجدنا الصورة قديمة."})
    assert j.get(f"/api/claims/{cid}/card").json()["how"] == ""
    acts = {r["action"] for r in admin.get("/api/admin/audit").json()}
    assert {"howwe.edit", "howwe.approve"} <= acts


def test_howwe_assistant_shows_every_engine_and_disagreement(admin, monkeypatch):
    """المساعد يصوغ؛ كل محرك يُعرض كما قال، والاختلاف يظهر، ولا يُعتمد شيء نيابة عن الصحفي."""
    from marsad.engines import providers

    cid = admin.post("/api/claims", json={"text": "قرار بزيادة الرواتب الشهر القادم"}).json()["id"]
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "official", "title": "بيان وزارة المالية ينفي", "grade": "قاطع"})
    _verdict(admin, cid, "مفبرك", "مؤشر قوي")
    admin.post(f"/api/claims/{cid}/approve", json={})
    assert admin.post(f"/api/claims/{cid}/howwe/assistant").status_code == 422  # لا محرك مُعدّ: رسالة واضحة
    ids = []
    for name in ("أ", "ب"):
        r = admin.post("/api/engines", json={"name": f"محرك {name}", "provider": "fake", "model": "m",
                                               "options": {"fake_output": {"text": f"صياغة المحرك {name} للشرح."}}})
        assert r.status_code == 200, r.text
        ids.append(r.json()["id"])
    r = admin.put("/api/engines/settings/current", json={"mode": "multi", "multi_engine_ids": ids, "default_engine_id": ids[0]})
    assert r.status_code == 200, r.text
    h = admin.post(f"/api/claims/{cid}/howwe/assistant").json()
    ai = admin.get(f"/api/claims/{cid}/howwe").json()["ai"]
    assert ai["done"] and len(ai["answers"]) == 2 and ai["differ"] is True
    assert {a["text"] for a in ai["answers"]} == {"صياغة المحرك أ للشرح.", "صياغة المحرك ب للشرح."}
    assert h["status"] == "draft" and "المحرك" not in h["text"]  # النص لم يتغير وحده


# ---------- النشرة الأسبوعية ----------

def test_bulletin_draft_edit_approve_export_and_no_ratings(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    a = j.post("/api/claims", json={"text": "فيديو لثلوج في الطفيلة اليوم"}).json()["id"]
    _verdict(j, a, "مضلل", "مؤشر قوي")
    ed.post(f"/api/claims/{a}/approve", json={})
    j.put(f"/api/claims/{a}/howwe", json={"text": "وجدنا الفيديو منشورًا قبل ثلاث سنوات في بلد آخر."})
    ed.post(f"/api/claims/{a}/howwe/approve", json={})
    b = j.post("/api/claims", json={"text": "إغلاق جميع المدارس في الكرك الأسبوع القادم"}).json()["id"]
    _items(["إغلاق المدارس في الكرك"] * 4, claim_id=b)
    _items(["عادت إشاعة الثلوج"], claim_id=a, kind="return")
    r = j.post("/api/observatory/bulletins", json={})
    assert r.status_code == 200, r.text
    bl = r.json()
    assert bl["status"] == "draft" and not bl["auto"]
    secs = {s["key"]: s for s in bl["sections"]}
    assert "فيديو لثلوج في الطفيلة" in secs["verdicts"]["body"] and "قبل ثلاث سنوات" in secs["verdicts"]["body"]
    # انتشر دون حكم: لا يدخل النشرة العامة، ويُذكر للمحرر في البيانات
    assert "إغلاق جميع المدارس" not in secs["spread"]["body"] and "لم يصدر حكم بعد" not in whole_text(bl)
    assert [x["id"] for x in bl["data"]["unverified_spread"]] == [b]
    assert "فيديو لثلوج" in secs["returns"]["body"] and "التعليم" in secs["topics"]["body"]
    whole = str(bl)
    assert "تقييم" not in whole and "موقع إخباري" not in whole  # لا تقييم مواقع ولا أسماء جهات النشر
    # الصحفي يحرر؛ الاعتماد للمحرر فقط
    sections = bl["sections"] + [{"key": "x", "title": "ملاحظة المحرر", "body": "- بند أول\n- بند **ثانٍ**"}]
    e = j.put(f"/api/observatory/bulletins/{bl['id']}", json={"title": "نشرة هذا الأسبوع", "sections": sections, "base_updated_at": ""})
    assert e.status_code == 200 and e.json()["title"] == "نشرة هذا الأسبوع"
    stale = j.put(f"/api/observatory/bulletins/{bl['id']}", json={"sections": sections, "base_updated_at": ""})
    assert stale.status_code == 409  # تعديل زميل لا يُمحى
    assert j.put(f"/api/observatory/bulletins/{bl['id']}", json={"sections": []}).status_code == 422
    assert j.post(f"/api/observatory/bulletins/{bl['id']}/approve", json={}).status_code == 403
    assert ed.post(f"/api/observatory/bulletins/{bl['id']}/approve", json={}).json()["status"] == "approved"
    w = ed.get(f"/api/observatory/bulletins/{bl['id']}/export", params={"fmt": "docx"})
    assert w.status_code == 200 and w.content[:2] == b"PK"
    p = ed.get(f"/api/observatory/bulletins/{bl['id']}/export", params={"fmt": "print"}).text
    assert "ملاحظة المحرر" in p and "بند ثانٍ" in p and "**" not in p and "مسودة لم يعتمدها" not in p
    t = ed.get(f"/api/observatory/bulletins/{bl['id']}/export", params={"fmt": "text"}).text
    assert t.startswith("*نشرة هذا الأسبوع*") and "• بند أول" in t
    # تعديل بعد الاعتماد يعيدها مسودة، وطباعة المسودة تقول ذلك
    j.put(f"/api/observatory/bulletins/{bl['id']}", json={"sections": sections})
    assert ed.get(f"/api/observatory/bulletins/{bl['id']}").json()["status"] == "draft"
    assert "مسودة لم يعتمدها" in ed.get(f"/api/observatory/bulletins/{bl['id']}/export", params={"fmt": "print"}).text
    names = {r["action_ar"] for r in admin.get("/api/admin/audit").json()}
    assert {"إنشاء مسودة نشرة الإشاعات", "اعتماد نشرة الإشاعات"} <= names or \
        {"إنشاء مسودة نشرة الشائعات", "اعتماد نشرة الشائعات"} <= names


def test_bulletin_schedule_auto_draft_once_and_notifies(admin):
    from marsad.observatory import bulletin

    assert admin.put("/api/observatory/bulletins-schedule", json={"enabled": True, "weekday": 9, "time": "09:00"}).status_code == 422
    sc = admin.put("/api/observatory/bulletins-schedule", json={"enabled": True, "weekday": 0, "time": "08:30"}).json()
    assert sc == {"enabled": True, "weekday": 0, "time": "08:30"}
    monday = datetime(2026, 12, 7, 7, 0, tzinfo=timezone.utc)  # الاثنين 10:00 بتوقيت عمّان
    db = _db()
    assert bulletin.due(db, monday - timedelta(hours=4)) is False  # قبل الموعد
    b = bulletin.run_due(db, monday)
    db.commit()
    assert b is not None and b.auto and b.status == "draft"
    assert bulletin.run_due(db, monday + timedelta(hours=2)) is None  # مرة واحدة في اليوم
    assert bulletin.due(db, monday + timedelta(days=1)) is False  # الثلاثاء ليس يومها
    db.close()
    ls = admin.get("/api/observatory/bulletins").json()
    assert ls["bulletins"][0]["auto"] and ls["schedule"]["weekday"] == 0 and ls["public"] is False
    notes = admin.get("/api/me/notifications").json()["items"]
    assert any("نشرة الشائعات" in n["text"] for n in notes)


def test_public_bulletins_off_by_default_and_only_approved(admin, make_client):
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    anon = make_client()
    d = admin.post("/api/observatory/bulletins", json={}).json()
    a = admin.post("/api/observatory/bulletins", json={"force": True}).json()
    assert anon.get("/public/bulletins").status_code == 404  # متوقفة افتراضيًا
    assert ed.put("/api/observatory/bulletins-public", json={"public": True}).status_code == 403  # للمدير
    admin.put("/api/observatory/bulletins-public", json={"public": True})
    admin.put(f"/api/observatory/bulletins/{a['id']}", json={"title": "نشرة معتمدة للجمهور", "sections": a["sections"]})
    ed.post(f"/api/observatory/bulletins/{a['id']}/approve", json={})
    page = anon.get("/public/bulletins")
    assert page.status_code == 200 and "نشرة معتمدة للجمهور" in page.text and "default-src 'none'" in page.headers["content-security-policy"]
    assert anon.get(f"/public/bulletins/{d['id']}").status_code == 404  # المسودة لا تظهر
    assert anon.get(f"/public/bulletins/{a['id']}").status_code == 200
    assert ed.delete(f"/api/observatory/bulletins/{a['id']}").status_code == 409  # المعتمدة لا تُحذف مباشرة
    assert ed.delete(f"/api/observatory/bulletins/{d['id']}").status_code == 200


# ---------- المواسم ----------

def test_hijri_arithmetic_calendar():
    from marsad.observatory.seasons import from_hijri, to_hijri

    assert to_hijri(date(2026, 2, 18)) == (1447, 9, 1)  # رمضان 1447
    assert to_hijri(date(2026, 3, 20)) == (1447, 10, 1)  # عيد الفطر
    for k in range(0, 4000, 37):
        g = date(2020, 1, 1) + timedelta(days=k)
        assert from_hijri(*to_hijri(g)) == g


def test_season_windows():
    from marsad.observatory.seasons import in_window

    assert in_window({"type": "months", "months": [6, 1]}, date(2027, 6, 10))
    assert not in_window({"type": "months", "months": [6, 1]}, date(2027, 3, 10))
    edges = {"type": "month_edges", "before": 3, "after": 2}
    assert in_window(edges, date(2027, 2, 27)) and in_window(edges, date(2027, 3, 2)) and not in_window(edges, date(2027, 3, 10))
    ram = {"type": "hijri", "months": [9], "days": [[10, 1, 4]]}
    assert in_window(ram, date(2026, 3, 1)) and in_window(ram, date(2026, 3, 22)) and not in_window(ram, date(2026, 7, 1))
    assert in_window({"type": "dates", "ranges": [{"from": "2027-02-07", "to": "2027-03-10"}]}, date(2027, 2, 20))


def test_seasons_seeded_edit_expected_and_alert(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    ls = j.get("/api/observatory/seasons").json()
    names = [r["name"] for r in ls["rules"]]
    assert names[:6] == ["التوجيهي", "الرواتب", "المنخفضات والثلوج", "رمضان والأعياد", "الامتحانات الجامعية", "أسعار المحروقات"]
    assert not ls["can_edit"] and j.post("/api/observatory/seasons", json={"name": "س", "window": {}}).status_code == 403
    bad = ed.post("/api/observatory/seasons", json={"name": "موسم", "window": {"type": "months", "months": []}, "keywords": ["x"]})
    assert bad.status_code == 422 and "شهرًا" in bad.json()["detail"]
    # قاعدة جارية الآن (كل الأشهر) بكلمة مميزة
    r = ed.post("/api/observatory/seasons", json={"name": "موسم الاختبار", "window": {"type": "months", "months": list(range(1, 13))},
                                                  "topics": ["الطقس"], "keywords": ["زلزال تجريبي"]})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert r.json()["now"] and len(r.json()["this_week"]) == 7
    # إشاعة سابقة من الموسم نفسه بحكم معتمد (قبل أكثر من أسبوع)
    cid = admin.post("/api/claims", json={"text": "زلزال تجريبي يضرب العقبة"}).json()["id"]
    _verdict(admin, cid, "مفبرك", "مؤشر قوي")
    assert ed.post(f"/api/claims/{cid}/approve", json={}).status_code == 200
    db = _db()
    from marsad.models.claims import Claim

    c = db.get(Claim, cid)
    c.created_at = c.first_seen_at = utcnow() - timedelta(days=40)
    db.commit()
    db.close()
    exp = j.get("/api/observatory/seasons/expected").json()
    mine = next(s for s in exp["seasons"] if s["id"] == rid)
    assert mine["past"] and mine["past"][0]["id"] == cid and mine["past"][0]["label"] == "مفبرك"
    # ارتفاع الذكر في الرصد ← تنبيه واحد في اليوم لمن يعمل على الادّعاءات
    _items(["زلزال تجريبي قرب العقبة"] * 4)
    assert ed.post("/api/observatory/seasons/scan").json()["alerts"] >= 1
    assert ed.post("/api/observatory/seasons/scan").json()["alerts"] == 0
    notes = j.get("/api/me/notifications").json()["items"]
    assert any("موسم «موسم الاختبار»" in n["text"] for n in notes)
    # التعديل والإيقاف والحذف
    up = ed.put(f"/api/observatory/seasons/{rid}", json={"name": "موسم معدّل", "window": {"type": "month_edges", "before": 2, "after": 1},
                                                          "keywords": ["زلزال تجريبي"], "active": False})
    assert up.status_code == 200 and up.json()["name"] == "موسم معدّل" and not up.json()["active"]
    assert all(s["id"] != rid for s in j.get("/api/observatory/seasons/expected").json()["seasons"])
    assert ed.delete(f"/api/observatory/seasons/{rid}").status_code == 200
    # القواعد الجاهزة المحذوفة لا تعود
    first = ls["rules"][0]["id"]
    ed.delete(f"/api/observatory/seasons/{first}")
    assert first not in [r["id"] for r in j.get("/api/observatory/seasons").json()["rules"]]
