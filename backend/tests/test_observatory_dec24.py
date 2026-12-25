"""المرصد العام (مراجعة 24 ديسمبر): خصوصية كل ما يُنشر، شطيرة الحقيقة، «كيف تحققنا»، الخريطة، المواسم، التصنيف الشهري."""

from __future__ import annotations

from datetime import date, timedelta

from marsad.db import utcnow
from tests.conftest import invite_user
from tests.test_observatory import _db, _verdict, whole_text

PRIVATE = "المعلم أحمد الربابعة في الكرك نشر أن المدرسة ستغلق شهرًا، ورقمه 0795551234 وبريده ahmad@example.com"


def _team(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    return j, ed


def _approved(j, ed, text, label="مفبرك", how=None):
    cid = j.post("/api/claims", json={"text": text}).json()["id"]
    _verdict(j, cid, label, "مؤشر قوي")
    assert ed.post(f"/api/claims/{cid}/approve", json={}).status_code == 200
    if how:
        j.put(f"/api/claims/{cid}/howwe", json={"text": how})
        r = ed.post(f"/api/claims/{cid}/howwe/approve", json={"privacy_checked": True})
        assert r.status_code == 200, r.text
    return cid


# ---------- أداة الخصوصية ----------

def test_scrub_removes_contacts_and_ids_but_keeps_tip_channel():
    from marsad.observatory import privacy

    t = ("اتصلوا على 0795551234 أو +962 79 555 1234، والبريد a.b@example.com، والحساب @someone، والجواز N1234567، "
         "والحساب الدولي JO94CBJO0010000000000131000302، ولوحة السيارة 12-34567. أرسلوا لنا على 0790000000")
    out = privacy.scrub(t, allow=["0790000000"])
    for s in ("0795551234", "555 1234", "a.b@example.com", "@someone", "N1234567", "JO94CBJO", "34567"):
        assert s not in out, (s, out)
    assert "0790000000" in out and "20٪" in privacy.scrub("ارتفع 20٪ في 2024")


def test_scan_flags_private_people_not_officials():
    from marsad.observatory import privacy

    t = "قال الوزير مهند شحادة إن المعلم أحمد الربابعة كذب، وأكدت سلمى العبادي ذلك."
    names = [f["text"] for f in privacy.scan(t)]
    assert "أحمد الربابعة" in names and "سلمى العبادي" in names and not any("شحادة" in n for n in names)
    assert next(f for f in privacy.scan(t) if f["text"] == "سلمى العبادي")["suggestion"] == "مواطنة"
    assert privacy.replace(t, "سلمى العبادي", "مواطنة").count("مواطنة") == 1
    assert privacy.scan("خلال الأسبوع اعتمدنا حكمًا واحدًا بعد التحقق.") == []


# ---------- النشرة ----------

def test_bulletin_privacy_gate_replace_and_public_outputs(admin, make_client):
    j, ed = _team(admin, make_client)
    cid = _approved(j, ed, PRIVATE, how="تواصلنا مع مديرية التربية فنفت إغلاق المدرسة، ولا قرار بذلك.")
    b = j.post("/api/observatory/bulletins", json={}).json()
    text = whole_text(b)
    assert "0795551234" not in text and "ahmad@example.com" not in text  # تُحذف تلقائيًا
    assert any(f["text"] == "أحمد الربابعة" for f in b["privacy"])
    r = ed.post(f"/api/observatory/bulletins/{b['id']}/approve", json={})
    assert r.status_code == 422 and "راجعتُ الخصوصية" in r.json()["detail"]
    rep = j.post(f"/api/observatory/bulletins/{b['id']}/privacy/replace", json={"name": "أحمد الربابعة", "by": "مواطن"}).json()
    assert rep["replaced"] >= 1 and "الربابعة" not in whole_text(rep) and "المعلم مواطن" in whole_text(rep) or "مواطن" in whole_text(rep)
    assert ed.post(f"/api/observatory/bulletins/{b['id']}/approve", json={"privacy_checked": True}).json()["status"] == "approved"
    admin.put("/api/observatory/bulletins-public", json={"public": True})
    pub = make_client().get(f"/public/bulletins/{b['id']}").text
    share = ed.get(f"/api/observatory/bulletins/{b['id']}/export", params={"fmt": "text"}).text
    for out in (pub, share):
        assert "0795551234" not in out and "الربابعة" not in out and "ahmad@" not in out
    assert db_views(b["id"]) == 1
    r = make_client().get(f"/public/bulletins/{b['id']}/share/whatsapp", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("https://wa.me/")
    assert ed.get(f"/api/observatory/bulletins/{b['id']}").json()["shares"] == 1
    assert cid


def db_views(bid):
    from marsad.models.observatory import Bulletin

    db = _db()
    try:
        return db.get(Bulletin, bid).views
    finally:
        db.close()


def test_claim_flag_private_people_depersonalizes_public_text(admin, make_client):
    j, ed = _team(admin, make_client)
    cid = _approved(j, ed, "قالت سلمى العبادي إن الجسر سينهار غدًا في إربد")
    assert j.put(f"/api/claims/{cid}/privacy", json={"private_people": True}).json()["private_people"] is True
    b = j.post("/api/observatory/bulletins", json={}).json()
    assert "العبادي" not in whole_text(b) and "مواطنة" in whole_text(b)
    assert any(a["action"] == "claim.privacy" for a in admin.get("/api/admin/audit").json())


def test_truth_sandwich_grouped_no_evidence_grade_and_tip_pin(admin, make_client):
    j, ed = _team(admin, make_client)
    a = _approved(j, ed, "فيديو لانهيار جسر عبدون اليوم", "مضلل", how="وجدنا الفيديو نفسه منشورًا قبل سنتين في بلد آخر.")
    _approved(j, ed, "الحكومة تلغي امتحانات التوجيهي هذا العام", "مفبرك")
    assert ed.put("/api/observatory/bulletins-tip", json={"text": "واتساب 0790000000"}).json()["tip_channel"] == "واتساب 0790000000"
    b = j.post("/api/observatory/bulletins", json={}).json()
    v = next(s for s in b["sections"] if s["key"] == "verdicts")["body"]
    assert "درجة الدليل" not in v
    assert v.index("**مفبرك**") < v.index("**مضلل**")  # مجمّعة بالحكم، الأخطر أولًا
    # الحكم وسطر الحقيقة أولًا، ثم ما يُتداول (r5 B10، 25 ديسمبر)
    i = v.index("الحكم: **مضلل**: وجدنا الفيديو")
    assert i < v.index("يُتداول: «فيديو لانهيار جسر عبدون اليوم»", i)
    closing = next(s for s in b["sections"] if s["key"] == "closing")["body"]
    assert "0790000000" in closing  # قناة البلاغات المعلنة لا تُحذف
    p = j.put(f"/api/observatory/bulletins/{b['id']}/pin", json={"claim_id": a}).json()
    assert p["sections"][0]["key"] == "pinned" and "الحقيقة:" in p["sections"][0]["body"] and p["pinned"] == a
    assert j.put(f"/api/observatory/bulletins/{b['id']}/pin", json={"claim_id": 99999}).status_code == 422
    assert ed.post(f"/api/observatory/bulletins/{b['id']}/approve", json={}).json()["status"] == "approved"
    txt = ed.get(f"/api/observatory/bulletins/{b['id']}/export", params={"fmt": "text"}).text
    assert "0790000000" in txt and "بدليل قاطع" not in txt.split("أهم شائعة")[0]


# ---------- «كيف تحققنا» ----------

def test_howwe_uses_title_and_note_and_lab_findings():
    from types import SimpleNamespace as N

    from marsad.observatory.howwe import _evidence_line

    line = _evidence_line(N(kind="link", title="نسخة مؤرشفة: الوزارة تنفي إغلاق المدارس", note="المنشور الأصلي حُذف بعد ساعة", data={}))
    assert "::" not in line and ": نسخة" not in line and "الوزارة تنفي إغلاق المدارس" in line and "حُذف بعد ساعة" in line
    line = _evidence_line(N(kind="check", title="فحص صورة.jpg: لا نتيجة حاسمة", note="",
                            data={"media_kind": "image", "date_check": {"text": "تاريخ التقاط الصورة يسبق ظهور الادّعاء بسنتين (حسب EXIF؛ مؤشر لا يكفي وحده)"}}))
    assert "بيانات الصورة" in line and "بسنتين" in line and ".jpg" not in line
    line = _evidence_line(N(kind="check", title="وُجدت منشورة من قبل (Google): ...", note="احفظ نسخة من الصفحة",
                            data={"found_date": "2024-03-10", "older": True, "media_kind": "image"}))
    assert "10/3/2024" in line and "قبل ظهور الادّعاء" in line and "احفظ" not in line
    line = _evidence_line(N(kind="official", title="بيان وزارة التربية", note="لا قرار بالإغلاق", data={}))
    assert "بيان وزارة التربية" in line and "لا قرار بالإغلاق" in line


def test_howwe_approve_needs_privacy_check_when_names(admin, make_client):
    j, ed = _team(admin, make_client)
    cid = _approved(j, ed, "خبر عن انقطاع المياه في الزرقاء أسبوعًا")
    j.put(f"/api/claims/{cid}/howwe", json={"text": "تواصلنا مع المواطن خالد الزعبي فقال إن المياه عادت، ورقمه 0791112223."})
    h = j.get(f"/api/claims/{cid}/howwe").json()
    assert any("الزعبي" in f["text"] for f in h["privacy"])
    assert ed.post(f"/api/claims/{cid}/howwe/approve", json={}).status_code == 422
    assert ed.post(f"/api/claims/{cid}/howwe/approve", json={"privacy_checked": True}).status_code == 200


def test_corrections_public_page_scrubs_contacts(admin, make_client):
    from marsad.models.claims import Claim
    from marsad.models.org import Correction
    from marsad.org import corrections

    db = _db()
    c = Claim(text="قال المواطن سامي الخطيب ورقمه 0795551234 إن الجسر انهار", status="new")
    db.add(c)
    db.flush()
    db.add(Correction(claim_id=c.id, before={"label": "صحيح"}, after={"label": "مفبرك", "explanation": "اتصلنا بالرقم 0795551234"},
                      reason="ظهر دليل جديد", public=True, at=utcnow()))
    db.commit()
    html = corrections.public_html(db)
    assert "0795551234" not in html
    c.meta = {"private_people": True}
    db.commit()
    assert "الخطيب" not in corrections.public_html(db)
    db.close()


# ---------- الخريطة ----------

def test_map_counts_false_by_default_multi_gov_and_100_percent(admin, make_client):
    j, ed = _team(admin, make_client)
    _approved(j, ed, "إغلاق الطريق الصحراوي بين معان والعقبة لمدة شهر", "مفبرك")
    t = j.post("/api/claims", json={"text": "افتتاح مستشفى جديد في إربد"}).json()["id"]
    _verdict(j, t, "صحيح", "مؤشر قوي")
    ed.post(f"/api/claims/{t}/approve", json={})
    j.post("/api/claims", json={"text": "تسمم في مطعم في الكرك"})  # دون حكم
    m = admin.get("/api/observatory/map").json()
    by = {g["name"]: g for g in m["governorates"]}
    assert m["verdicts"] == "false" and by["معان"]["n"] == 1 and by["العقبة"]["n"] == 1 and by["إربد"]["n"] == 0
    allm = admin.get("/api/observatory/map", params={"verdicts": "all"}).json()
    by = {g["name"]: g for g in allm["governorates"]}
    assert by["إربد"]["n"] == 1 and by["الكرك"]["n"] == 1
    assert sum(g["percent"] for g in allm["governorates"]) + allm["unknown"]["percent"] == 100
    assert admin.get("/api/observatory/map", params={"verdicts": "x"}).status_code == 422
    today = date.today()
    per = admin.get("/api/observatory/map", params={"verdicts": "all", "from": (today - timedelta(days=6)).isoformat(),
                                                    "to": today.isoformat()}).json()
    assert per["has_prev"] and all("change" in g for g in per["governorates"])


def test_topic_ties_heat_and_dead_sea():
    from marsad.observatory.places import largest_remainder, suggest

    assert suggest("مرض معدٍ في مدارس الكرك")["topic"] == "الصحة"
    assert suggest("موجة الحر تضرب المملكة غدًا")["topic"] == "الطقس"
    assert suggest("ارتفاع الحرارة إلى 45 درجة")["topic"] == "الطقس"
    assert suggest("غرق سائح في البحر الميت")["governorate"] == "البلقاء"
    assert suggest("إغلاق الطريق بين معان والعقبة")["governorates"] == ["معان", "العقبة"]
    assert sum(largest_remainder([1, 1, 1])) == 100 and sum(largest_remainder([5, 3, 9, 2, 0, 1])) == 100


def test_place_accepts_several_governorates_and_dims(admin, make_client):
    j, _ed = _team(admin, make_client)
    cid = j.post("/api/claims", json={"text": "إغلاق الطريق الصحراوي"}).json()["id"]
    r = j.put(f"/api/claims/{cid}/place", json={"places": ["معان", "العقبة"], "dims": {"topic": "أمنية", "origin": "داخلي"}}).json()
    assert r["places"] == ["معان", "العقبة"] and r["governorate"] == "معان" and r["dims"]["topic"] == "أمنية"
    assert j.put(f"/api/claims/{cid}/place", json={"dims": {"topic": "رياضة"}}).status_code == 422
    month = utcnow().strftime("%Y-%m")
    mo = admin.get("/api/observatory/monthly", params={"month": month}).json()
    assert mo["total"] >= 1 and {t["name"] for t in mo["topics"]} == {"شؤون عامة", "سياسية", "اجتماعية", "اقتصادية", "صحية", "أمنية"}
    assert any(t["name"] == "أمنية" and t["n"] >= 1 for t in mo["topics"])
    x = admin.get("/api/observatory/monthly/export", params={"month": month, "fmt": "xlsx"})
    assert x.status_code == 200 and x.content[:2] == b"PK"


# ---------- المواسم ----------

def test_new_seasons_reach_existing_installs_and_order(admin):
    from marsad.models.observatory import SeasonRule
    from marsad.observatory import seasons
    from marsad.rbac.service import set_setting

    db = _db()
    set_setting(db, seasons.SEEDED_KEY, True)  # نظام قائم قبل القواعد الجديدة
    db.commit()
    seasons.ensure_seeded(db)
    db.commit()
    keys = set(db.scalars(__import__("sqlalchemy").select(SeasonRule.seeded)))
    assert {"tawjihi_results", "back_to_school", "summer_heat", "new_year"} <= keys
    assert seasons.describe({"type": "months", "months": [1, 2, 12]}).startswith("كانون الأول، كانون الثاني، شباط")
    db.close()


def test_past_rumors_prefer_last_year_same_season(admin, make_client):
    from marsad.models.claims import Claim, Verdict
    from marsad.models.observatory import SeasonRule
    from marsad.observatory import seasons

    db = _db()
    seasons.ensure_seeded(db)
    rule = db.query(SeasonRule).filter_by(seeded="winter").first()
    today = date(2026, 12, 24)
    for k, when in enumerate([today - timedelta(days=10), today - timedelta(days=12), today - timedelta(days=14),
                              today - timedelta(days=365), today - timedelta(days=370)]):
        from datetime import datetime, timezone

        at = datetime(when.year, when.month, when.day, 10, tzinfo=timezone.utc)
        c = Claim(text=f"منخفض قطبي وثلوج كثيفة وتعطيل الدوام رقم {k}", status="new", first_seen_at=at, created_at=at)
        db.add(c)
        db.flush()
        db.add(Verdict(claim_id=c.id, label="مفبرك", evidence_grade="قاطع", explanation="شرح", status="approved", approved_at=at))
    db.commit()
    past = seasons.past_rumors(db, rule, today, limit=3)
    assert any(p["last_year"] for p in past) and len(past) == 3
    db.close()
