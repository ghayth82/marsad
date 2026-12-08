"""إصلاحات المرصد العام والإرسال (الفريق ف6): عودة الشائعة، النشرة، المراجعة الثنائية، المكان والموضوع، المواسم،
الحملات الضخمة، «كيف تحققنا»، الإرسال إلى المرصد ودفتر المصادر."""

from __future__ import annotations

import random
from datetime import timedelta

from marsad.db import utcnow
from tests.conftest import invite_user


def _db():
    from marsad.db import get_db

    return next(get_db())


def _verdict(c, cid, label="مفبرك", grade="مؤشر قوي"):
    r = c.post(f"/api/claims/{cid}/verdict", json={"label": label, "evidence_grade": grade, "explanation": "شرح كافٍ للحكم المقترح هنا."})
    assert r.status_code == 200, r.text


def _age(cid, days):
    from marsad.models.claims import Verdict

    db = _db()
    for v in db.query(Verdict).filter(Verdict.claim_id == cid, Verdict.status == "approved"):
        v.approved_at = utcnow() - timedelta(days=days)
    db.commit()
    db.close()


def _outlet_items(texts, kind="news", name="موقع"):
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
        it = Item(source_id=src.id, outlet_id=o.id, url=f"https://n.example/{random.random()}", title=t[:90], text=t, norm=normalize_ar(t),
                  captured_at=utcnow(), published_at=utcnow())
        db.add(it)
        db.flush()
        ids.append(it.id)
    db.commit()
    db.close()
    return ids


def _match(ids):
    from marsad.claims.core import match_item
    from marsad.models.monitoring import Item

    db = _db()
    for i in ids:
        match_item(db, db.get(Item, i))
    db.commit()
    db.close()


RUMOR = "صورة لانهيار جسر عبدون في عمّان صباح اليوم وإغلاق الطريق بالكامل أمام السيارات"


def _approved(admin, ed, text=RUMOR):
    cid = admin.post("/api/claims", json={"text": text}).json()["id"]
    _verdict(admin, cid)
    assert ed.post(f"/api/claims/{cid}/approve", json={}).status_code == 200
    return cid


# ---------- T3#1: النفي ليس عودة، والعودة بعد 30 يومًا، وتنبيه واحد ----------

def test_official_denial_is_not_a_rumor_return(admin, make_client):
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    cid = _approved(admin, ed)
    _age(cid, 40)
    ids = _outlet_items([f"وزارة الأشغال تنفي: {RUMOR} غير صحيح"] * 2, name="صحيفة")
    ids += _outlet_items([f"بيان: {RUMOR}"], kind="official", name="جهة رسمية")
    _match(ids)
    c = admin.get(f"/api/claims/{cid}").json()
    assert c["returns"] == 0 and c["appearances"] == 3
    assert admin.get("/api/rumors/alerts").json() == []


def test_fresh_verdict_is_not_a_return_and_one_alert_per_claim(admin, make_client):
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    cid = _approved(admin, ed)
    _match(_outlet_items([f"شاهد {RUMOR}"]))  # حكم اليوم: ظهور لا عودة
    assert admin.get(f"/api/claims/{cid}").json()["returns"] == 0
    _age(cid, 35)
    _match(_outlet_items([f"شاهد {RUMOR} الآن"] * 4, name="قناة"))
    c = admin.get(f"/api/claims/{cid}").json()
    assert c["returns"] == 4
    assert len(admin.get("/api/rumors/alerts").json()) == 1  # تنبيه واحد للادّعاء مهما تكرر


# ---------- النشرة ----------

def test_bulletin_returns_unverified_cap_and_clean_text(admin, make_client):
    from marsad.models.claims import Claim

    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    old = _approved(admin, ed, "وزارة التربية تقرر تعطيل المدارس الحكومية أسبوعين بسبب انتشار الإنفلونزا")
    _age(old, 45)
    new = admin.post("/api/claims", json={"text": "التربية تقرر تعطيل المدارس الحكومية أسبوعين بسبب الإنفلونزا المنتشرة"}).json()
    assert new["rumor_return"][0]["claim_id"] == old
    # 20 حكمًا هذا الأسبوع، أحدها بروابط ورموز تعبيرية
    for k in range(20):
        _approved(admin, ed, f"ادّعاء رقم {k} عن قرار حكومي جديد 🚨🚨 https://t.me/x/{k} يخص المواطنين")
    unv = admin.post("/api/claims", json={"text": "إغلاق جميع المدارس في الكرك الأسبوع القادم"}).json()["id"]
    db = _db()
    from marsad.models.claims import ClaimItem
    ids = _outlet_items(["إغلاق المدارس في الكرك"] * 3)
    for i in ids:
        db.add(ClaimItem(claim_id=unv, item_id=i, kind="appearance"))
    db.commit()
    db.close()
    b = admin.post("/api/observatory/bulletins", json={}).json()
    secs = {s["key"]: s["body"] for s in b["sections"]}
    assert "تعطيل المدارس" in secs["returns"] and "عادت مرة واحدة" in secs["returns"]
    assert "إغلاق جميع المدارس" not in str(b["sections"]) and b["data"]["unverified_spread"][0]["id"] == unv
    assert secs["verdicts"].count("\n- ") <= 16 and "غيرها في سجل المرصد" in secs["verdicts"]
    assert "http" not in secs["verdicts"] and "🚨" not in secs["verdicts"]
    db = _db()
    assert db.get(Claim, unv) is not None
    db.close()


def test_bulletin_four_eyes_stale_approve_existing_draft_and_title(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    ed2, _ = invite_user(admin, make_client, "ed2@example.com", ["editor"])
    b = ed.post("/api/observatory/bulletins", json={}).json()
    again = j.post("/api/observatory/bulletins", json={})
    assert again.status_code == 409 and again.json()["existing"]["id"] == b["id"]  # «توجد مسودة لهذا الأسبوع»
    b2 = j.post("/api/observatory/bulletins", json={"force": True}).json()
    assert b2["title"] != b["title"] and "النسخة 2" in b2["title"]
    # منشئها لا يعتمدها، ومحرر آخر يعتمد
    assert ed.post(f"/api/observatory/bulletins/{b['id']}/approve", json={}).status_code == 403
    # الاعتماد على نسخة لم يرها المعتمِد
    seen = b["updated_at"] or ""
    j.put(f"/api/observatory/bulletins/{b['id']}", json={"sections": b["sections"], "base_updated_at": seen})
    assert ed2.post(f"/api/observatory/bulletins/{b['id']}/approve", json={"base_updated_at": seen}).status_code == 409
    cur = ed2.get(f"/api/observatory/bulletins/{b['id']}").json()
    r = ed2.post(f"/api/observatory/bulletins/{b['id']}/approve", json={"base_updated_at": cur["updated_at"]})
    assert r.status_code == 200 and r.json()["status"] == "approved" and "warning" not in r.json()


def test_bulletin_single_approver_gets_warning(admin):
    b = admin.post("/api/observatory/bulletins", json={}).json()
    r = admin.post(f"/api/observatory/bulletins/{b['id']}/approve", json={})
    assert r.status_code == 200 and r.json()["status"] == "approved" and r.json()["warning"]


def test_bulletin_notification_only_for_approvers(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    r_, _ = invite_user(admin, make_client, "r@example.com", ["researcher"])
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    j.post("/api/observatory/bulletins", json={})

    def has(c):
        return any("جاهزة للمراجعة" in n["text"] for n in c.get("/api/me/notifications").json()["items"])

    assert has(ed) and not has(j) and not has(r_)


def test_bulletin_edit_strips_control_and_bidi(admin):
    b = admin.post("/api/observatory/bulletins", json={}).json()
    secs = [{"key": "a", "title": "عنوان\x00 القسم", "body": "نص‮ مقلوب\x07"}]
    r = admin.put(f"/api/observatory/bulletins/{b['id']}", json={"title": "نشرة⁦ الأسبوع", "sections": secs})
    assert r.status_code == 200
    out = r.json()
    assert out["title"] == "نشرة الأسبوع" and out["sections"][0]["title"] == "عنوان القسم" and out["sections"][0]["body"] == "نص مقلوب"


def test_howwe_four_eyes_and_plain_template(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    cid = j.post("/api/claims", json={"text": "فيديو لانهيار مبنى في الزرقاء اليوم"}).json()["id"]
    j.post(f"/api/claims/{cid}/evidence", json={"kind": "official", "title": "تواصلت مع الدفاع المدني فنفى", "grade": "مؤشر قوي"})
    j.post(f"/api/claims/{cid}/evidence", json={"kind": "file", "title": "لقطة من «clip2.mp4» عند 0:01", "grade": ""})
    j.post(f"/api/claims/{cid}/evidence", json={"kind": "link", "title": "The video was first posted in Turkey in 2021 by a news agency",
                                                "url": "https://example.com/a"})
    _verdict(j, cid, "مضلل")
    ed.post(f"/api/claims/{cid}/approve", json={})
    h = j.get(f"/api/claims/{cid}/howwe").json()
    t = h["text"]
    assert "درجة الدليل" not in t and "clip2" not in t and "Turkey" not in t
    assert "تواصلنا مع الدفاع المدني فنفى" in t and "رجعنا إلى مصدر رسمي: تواصل" not in t
    # المراجعة الثنائية: من عدّل الشرح لا يعتمده
    j.put(f"/api/claims/{cid}/howwe", json={"text": "تواصلنا مع الدفاع المدني فنفى ذلك، ووجدنا الفيديو قديمًا."})
    assert j.post(f"/api/claims/{cid}/howwe/approve", json={}).status_code == 403
    cur = ed.get(f"/api/claims/{cid}/howwe").json()
    assert ed.post(f"/api/claims/{cid}/howwe/approve", json={"base_updated_at": "2000-01-01T00:00:00"}).status_code == 409
    r = ed.post(f"/api/claims/{cid}/howwe/approve", json={"base_updated_at": cur["updated_at"]})
    assert r.status_code == 200 and r.json()["status"] == "approved"


# ---------- المكان والموضوع ----------

def test_topic_and_place_false_positives():
    from marsad.observatory.places import suggest

    for t in ("ما صحة الخبر المتداول اليوم", "طالب النائب الحكومة بالرد", "علاوة على ذلك قررت الحكومة",
              "غاز مسيل للدموع في التظاهرة", "زيارة غازي إلى القرية", "رسومات الأطفال في المعرض", "سعرات حرارية عالية"):
        assert suggest(t)["topic"] == "أخرى", t
    assert suggest("حريق كبير في مصنع")["topic"] == "الأمن"
    assert suggest("إضراب عمال النظافة")["topic"] != "أخرى"
    for t in ("المشارع الحكومية متوقفة", "الحصن المنيع للوطن", "أدر ظهرك", "العقبة أمام الحكومة كبيرة", "مسقط عمان تستضيف القمة",
              "زيارة إلى العاصمة السورية"):
        assert suggest(t)["governorate"] == "", t
    assert suggest("انقطاع الكهرباء في سحاب")["governorate"] == "عمّان"
    assert suggest("حادث سير في الأزرق")["governorate"] == "الزرقاء"
    assert suggest("حريق في البقعة")["governorate"] == "البلقاء"
    assert suggest("أمطار غزيرة في العاصمة")["governorate"] == "عمّان"
    assert suggest("القطاع الصحي يعاني")["topic"] == "الصحة"


def test_put_place_accepts_plain_spelling(admin):
    cid = admin.post("/api/claims", json={"text": "خبر عن قرار جديد في مكان ما"}).json()["id"]
    r = admin.put(f"/api/claims/{cid}/place", json={"governorate": "عمان", "topic": "صحة"})
    assert r.status_code == 200 and r.json()["governorate"] == "عمّان" and r.json()["topic"] == "الصحة"
    assert admin.put(f"/api/claims/{cid}/place", json={"governorate": "اربد"}).json()["governorate"] == "إربد"
    assert admin.put(f"/api/claims/{cid}/place", json={"governorate": "دمشق"}).status_code == 422


# ---------- المواسم ----------

def test_seasons_validate_rejects_bad_values(admin):
    ok = {"name": "موسم", "window": {"type": "months", "months": [1]}, "keywords": ["امتحان"]}
    assert admin.post("/api/observatory/seasons", json=ok).status_code == 200
    bad = [
        {**ok, "window": {"type": "months", "months": [13]}},
        {**ok, "window": {"type": "hijri", "months": [13]}},
        {**ok, "window": {"type": "hijri", "days": [[2, 1, 30]]}},  # صفر 29 يومًا
        {**ok, "window": {"type": "hijri", "days": [[9, 10, 5]]}},
        {**ok, "window": {"type": "dates", "ranges": [{"from": "1800-01-01", "to": "1800-01-05"}]}},
        {**ok, "keywords": ["؟؟", "..."]},
    ]
    for b in bad:
        r = admin.post("/api/observatory/seasons", json=b)
        assert r.status_code == 422, (b, r.text)
        assert any("؀" <= ch <= "ۿ" for ch in r.json()["detail"])
    assert admin.post("/api/observatory/seasons", json={**ok, "window": {"type": "hijri", "days": [[12, 8, 30]]}}).status_code == 200


# ---------- الحملات ----------

def test_mass_campaign_500_accounts_detected():
    from marsad.campaigns import Post, detect

    base = "عاجل: قرار رسمي بتعطيل الدوام في جميع الوزارات والمؤسسات العامة غدًا بسبب الأحوال الجوية، انشروا الخبر"
    t0 = utcnow() - timedelta(hours=5)
    posts = [Post(i, f"bot{i}", "x", "social", "", "u", t0 + timedelta(seconds=20 * i), base) for i in range(500)]
    out = detect(posts, window_hours=6, min_accounts=3, similarity=0.6)
    assert out and len(out[0]["accounts"]) >= 490


def test_span_genitive_and_campaign_scan_permission(admin, make_client):
    from marsad.campaigns import span_text
    from marsad.core.arabic import count_ar

    assert span_text(120, True) == "ساعتين" and span_text(120) == "ساعتان" and span_text(2, True) == "دقيقتين"
    assert count_ar(3, "hour", genitive=True) == "3 ساعات"
    r_, _ = invite_user(admin, make_client, "r@example.com", ["researcher"])
    assert r_.post("/api/campaigns/scan").status_code == 403
    assert admin.post("/api/campaigns/scan").status_code == 200


def test_campaign_claim_uses_shared_text_and_export_note(admin):
    from marsad.models.campaigns import Campaign
    from marsad.models.monitoring import Item

    ids = _outlet_items(["خبر عاجل بشأن الدوام"])
    db = _db()
    it = db.get(Item, ids[0])
    it.text = "قرار بتعطيل الدوام الرسمي في كل المدارس يوم الأحد بسبب الثلوج المتوقعة"
    c = Campaign(first_item_id=it.id, text=it.text, item_ids=ids, items=[], accounts=["أ", "ب", "ج"], first_account="أ",
                 first_at=utcnow(), last_at=utcnow(), size=1, similarity=0.9, params={}, detected_at=utcnow(), updated_at=utcnow(),
                 note="")
    db.add(c)
    db.commit()
    camp = c.id
    db.close()
    cl = admin.post(f"/api/campaigns/{camp}/claim", json={}).json()
    claim = admin.get(f"/api/claims/{cl['id']}").json()
    assert claim["text"].startswith("قرار بتعطيل الدوام")
    admin.put(f"/api/campaigns/{camp}/status", json={"status": "reviewed", "note": "حسابات حديثة كلها"})
    t = admin.get("/api/campaigns/export", params={"fmt": "csv"}).text
    assert "ملاحظة الصحفي" in t and "حسابات حديثة كلها" in t and f"رقم {cl['id']}" in t and f"/claims/{cl['id']}" in t
