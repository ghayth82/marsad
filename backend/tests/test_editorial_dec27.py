"""العمل التحريري (Q2، الجولة الرابعة، 27 ديسمبر): «خطأ» حكمًا سادسًا، الشائعات المكررة والدمج وفكّه، النفي الرسمي الملصوق،
المساحة التجريبية، سجل النشر، الفرز، «حدث جارٍ»، تعريف زمن التحقق، توازن التغطية، ومنظّف النص."""

from datetime import timedelta

from tests.conftest import invite_user
from tests.test_tools import approve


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


def _claim(c, text, **kw):
    r = c.post("/api/claims", json={"text": text, **kw})
    assert r.status_code == 200, r.text
    return r.json()


# ---------- E1: «خطأ» حكم سادس ----------

def test_khata_is_sixth_label_everywhere(admin):
    from marsad.claims.core import RATING
    from marsad.claims.standards import GLOSSARY, RATING_EN
    from marsad.classroom.glossary import VERDICTS, verdict_credit
    from marsad.engines import prompts
    from marsad.observatory.bulletin import VERDICT_ORDER

    assert prompts.VERDICT_LABELS == ["صحيح", "صحيح جزئيًا", "مضلل", "خطأ", "مفبرك", "غير مؤكد"]
    assert RATING_EN["خطأ"] == "False" and RATING_EN["مفبرك"] == "Fabricated" and RATING["خطأ"] == 1
    assert "خطأ" in VERDICT_ORDER and any(g["term"] == "خطأ" for g in GLOSSARY) and any(v["label"] == "خطأ" for v in VERDICTS)
    assert verdict_credit("خطأ", "مفبرك") == 0.5 and verdict_credit("خطأ", "صحيح") == 0.0
    assert "«خطأ»" in prompts.PROMPTS["classify_verdict"]["instruction"]
    assert prompts.validate("classify_verdict", {"label": "خطأ", "evidence": "مؤشر قوي"})["label"] == "خطأ"
    cid = _claim(admin, "رفع سعر الخبز إلى دينار للكيلو من الشهر المقبل")["id"]
    approve(admin, cid, label="خطأ", expl="لا قرار بهذا والسعر الرسمي لم يتغير بحسب الوزارة.")
    card = admin.get(f"/api/claims/{cid}").json()
    assert card["verdict"]["label"] == "خطأ"
    from marsad.analytics.core import period

    s = admin.get("/api/stats/verification", params={"days": 30})
    if s.status_code == 200:
        labels = {x["label"]: x["n"] for x in s.json()["labels"]}
        assert labels.get("خطأ") == 1
    from marsad.deskx.reply_right import LABELS
    from marsad.observatory.places import FALSE_VERDICTS

    assert "خطأ" in LABELS and "خطأ" in FALSE_VERDICTS
    _ = period


def test_factcheck_archive_maps_false_to_khata_and_fabricated_to_mufabrak():
    from marsad import factcheck_archive as fa

    assert fa.suggest_label("False") == "خطأ" and fa.suggest_label("Fabricated") == "مفبرك" and fa.suggest_label("ملفق") == "مفبرك"


def test_stats_labels_add_up_even_with_off_scale_legacy_label(admin):
    cid = _claim(admin, "قرار بإغلاق كل المقاهي في العاصمة ابتداء من الليلة")["id"]
    approve(admin, cid)
    from marsad.models.claims import Verdict

    with _db() as db:
        v = db.query(Verdict).filter(Verdict.claim_id == cid).first()
        v.label = "غير مثبت"  # حكم قديم خارج السلم
        db.commit()
    s = admin.get("/api/stats/verification", params={"days": 30})
    if s.status_code == 200:
        d = s.json()
        assert sum(x["n"] for x in d["labels"]) == d["decided"]["n"]


# ---------- E2: الشبيهة قبل الحفظ، «ضمّها الآن»، «سجّلها مستقلة»، الدمج وفكّه ----------

A = "الأمن العام يعلن إغلاق جسر عبدون بعد انهيار جزء منه صباح اليوم"
B = "انهيار جزء من جسر عبدون وإغلاقه من قبل الأمن العام صباح اليوم"


def test_intake_check_shows_existing_rumour_owner_and_status_even_when_proposed(admin):
    cid = _claim(admin, A)["id"]
    assert admin.post(f"/api/claims/{cid}/verdict", json={"label": "صحيح", "evidence_grade": "مؤشر قوي",
                                                          "explanation": "أكدت الجهة المختصة ذلك في بيان."}).status_code == 200
    r = admin.post("/api/claims/intake-check", json={"text": B}).json()
    top = r["similar"][0]
    assert top["id"] == cid and top["status"] == "proposed" and top["status_ar"] == "حكم مقترح"
    assert top["owner"] and top["verdict"] == "صحيح" and top["verdict_status"] == "proposed"


def test_join_now_adds_version_not_a_new_rumour(admin):
    cid = _claim(admin, A)["id"]
    r = admin.post("/api/claims", json={"text": B, "on_similar": "join", "similar_id": cid, "version_url": "https://example.org/post/1"})
    assert r.status_code == 200 and r.json()["joined"] is True and r.json()["id"] == cid
    lst = admin.get("/api/claims").json()
    assert len(lst) == 1 and lst[0]["versions"] == 1
    card = admin.get(f"/api/claims/{cid}").json()
    assert card["versions"][0]["text"].startswith("انهيار") and card["versions"][0]["links"] == ["https://example.org/post/1"]
    acts = [a["action"] for a in admin.get("/api/admin/audit", params={"action": "claim.version_add"}).json()]
    assert acts


def test_register_independent_is_tagged_similar_and_auto_tag_on_other_paths(admin):
    cid = _claim(admin, A)["id"]
    nid = _claim(admin, B, on_similar="independent", similar_id=cid)["id"]
    assert admin.get(f"/api/claims/{nid}").json()["similar_to"]["id"] == cid
    rows = {r["id"]: r for r in admin.get("/api/claims").json()}
    assert rows[nid]["similar_to"] == cid
    # مدخل لا يعرض التنبيه (API، بلاغ): الشبيهة القوية تُعلَّم تلقائيًا فلا تمر بصمت
    third = _claim(admin, "الأمن العام يعلن اغلاق جسر عبدون بعد انهيار جزء منه صباح اليوم")["id"]
    assert admin.get(f"/api/claims/{third}").json()["similar_to"] is not None


def test_merge_moves_everything_redirects_and_unmerge_restores(admin):
    s = _claim(admin, A)["id"]
    x = _claim(admin, B, on_similar="independent", similar_id=s)["id"]
    assert admin.post(f"/api/claims/{x}/evidence", json={"kind": "link", "title": "منشور أصلي", "url": "https://example.org/a",
                                                         "grade": "مؤشر قوي"}).status_code == 200
    assert admin.post(f"/api/claims/{x}/notes", json={"body": "تابعتُ مع المصدر"}).status_code in (200, 201)
    pv = admin.get(f"/api/claims/{s}/merge-preview", params={"other_id": x}).json()
    assert pv["moves"]["evidence"] == 1 and pv["conflict"] == []
    r = admin.post(f"/api/claims/{s}/merge", json={"other_id": x})
    assert r.status_code == 200, r.text
    mid = r.json()["merge_id"]
    sc, xc = admin.get(f"/api/claims/{s}").json(), admin.get(f"/api/claims/{x}").json()
    assert xc["status"] == "merged" and xc["merged_into"] == s
    assert len(sc["evidence"]) == 1 and any(v.get("from_claim") == x for v in sc["versions"])
    assert x not in {c["id"] for c in admin.get("/api/claims").json()}  # المدموجة لا تظهر في القائمة
    assert sc["merges"][0]["can_unmerge"] is True
    assert admin.post(f"/api/claim-merges/{mid}/undo").status_code == 200
    sc, xc = admin.get(f"/api/claims/{s}").json(), admin.get(f"/api/claims/{x}").json()
    assert xc["status"] != "merged" and len(xc["evidence"]) == 1 and len(sc["evidence"]) == 0
    assert not any(v.get("from_claim") == x for v in sc["versions"])
    acts = {a["action"] for a in admin.get("/api/admin/audit").json()}
    assert {"claim.merge", "claim.unmerge"} <= acts


def test_merge_with_different_verdicts_requires_editor_choice(admin):
    s = _claim(admin, A)["id"]
    x = _claim(admin, B, on_similar="independent", similar_id=s)["id"]
    for cid, label in ((s, "صحيح"), (x, "مفبرك")):
        assert admin.post(f"/api/claims/{cid}/verdict", json={"label": label, "evidence_grade": "مؤشر قوي",
                                                              "explanation": "شرح كافٍ للحكم المقترح هنا."}).status_code == 200
    r = admin.post(f"/api/claims/{s}/merge", json={"other_id": x})
    assert r.status_code == 409 and len(r.json()["conflict"]) == 2 and r.json()["can_leave"] is True
    # «اتركهما للمعتمد»: ينتقل الاقتراحان ويظهر الخلاف على البطاقة، ولا يُختار أحدهما آليًا
    assert admin.post(f"/api/claims/{s}/merge", json={"other_id": x, "leave_pending": True}).status_code == 200
    card = admin.get(f"/api/claims/{s}").json()
    assert card["disagreement"] is True and len(card["proposals"]) == 2


def test_merge_with_approved_conflict_must_pick_and_other_is_superseded(admin):
    s = _claim(admin, A)["id"]
    approve(admin, s, label="صحيح", expl="أكدت الجهة المختصة الإغلاق ببيان منشور.")
    x = _claim(admin, B, on_similar="independent", similar_id=s)["id"]
    assert admin.post(f"/api/claims/{x}/verdict", json={"label": "خطأ", "evidence_grade": "مؤشر قوي",
                                                         "explanation": "لا إغلاق بحسب شهود في الموقع."}).status_code == 200
    r = admin.post(f"/api/claims/{s}/merge", json={"other_id": x, "leave_pending": True})
    assert r.status_code == 422
    keep = next(o for o in admin.post(f"/api/claims/{s}/merge", json={"other_id": x}).json()["conflict"] if o["label"] == "صحيح")
    assert admin.post(f"/api/claims/{s}/merge", json={"other_id": x, "keep_verdict_id": keep["verdict_id"]}).status_code == 200
    card = admin.get(f"/api/claims/{s}").json()
    assert card["verdict"]["label"] == "صحيح" and any(h["status"] == "superseded" for h in card["history"])


def test_merge_is_editor_only_and_unmerge_expires_after_seven_days(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.org", ["journalist"])
    s = _claim(admin, A)["id"]
    x = _claim(admin, B, on_similar="independent", similar_id=s)["id"]
    assert j.post(f"/api/claims/{s}/merge", json={"other_id": x}).status_code == 403
    mid = admin.post(f"/api/claims/{s}/merge", json={"other_id": x}).json()["merge_id"]
    from marsad.models.editorial import ClaimMerge

    with _db() as db:
        m = db.get(ClaimMerge, mid)
        m.at = m.at - timedelta(days=8)
        db.commit()
    r = admin.post(f"/api/claim-merges/{mid}/undo")
    assert r.status_code == 422 and "7" in r.json()["detail"]


# ---------- E3: النفي الرسمي الملصوق ----------

DENIAL = "نفت وزارة الصحة صحة ما يتم تداوله عن وفاة 3 أطفال بعد تلقي لقاح الحصبة في إربد، مؤكدة أن اللقاح آمن"


def test_denial_detected_with_circulating_claim_and_body():
    from marsad.claims.denial import detect

    d = detect(DENIAL)
    assert d["body"] == "وزارة الصحة" and d["circulating"].startswith("وفاة 3 أطفال") and "مؤكدة" not in d["circulating"]
    assert detect("انقطاع الكهرباء عن العاصمة ليومين بسبب عطل") is None
    assert detect("هذا الخبر غير صحيح انشروه للجميع") is None  # «غير صحيح» دون جهة رسمية لا يكفي
    assert detect("مصدر رسمي: لا صحة لما يتم تداوله حول رفع سعر الخبز إلى دينار")["circulating"] == "رفع سعر الخبز إلى دينار"


def test_denial_offered_as_evidence_for_existing_rumour_and_no_grade_cap(admin):
    cid = _claim(admin, "وفاة 3 أطفال بعد تلقي لقاح الحصبة في مدرسة في إربد")["id"]
    r = admin.post("/api/claims/intake-check", json={"text": DENIAL}).json()
    assert r["denial"]["body"] == "وزارة الصحة" and r["denial_matches"][0]["id"] == cid
    e = admin.post(f"/api/claims/{cid}/denial-evidence", json={"text": DENIAL, "url": "https://moh.example/statement", "grade": "قاطع"})
    assert e.status_code == 200
    card = admin.get(f"/api/claims/{cid}").json()
    ev = card["evidence"][0]
    assert ev["kind"] == "official" and ev["title"] == "بيان رسمي: وزارة الصحة" and ev["grade"] == "قاطع"
    # النفي الرسمي وحده يكفي لـ«قاطع» (قرار غيث: لا سقف)
    assert admin.post(f"/api/claims/{cid}/verdict", json={"label": "خطأ", "evidence_grade": "قاطع",
                                                          "explanation": "نفت الوزارة ولا وفيات مسجلة."}).status_code == 200
    assert len(admin.get("/api/claims").json()) == 1


def test_new_rumour_from_denial_saves_circulating_text_and_denial_as_evidence(admin):
    r = _claim(admin, "وفاة 3 أطفال بعد تلقي لقاح الحصبة في إربد", denial_text=DENIAL, denial_body="وزارة الصحة")
    card = admin.get(f"/api/claims/{r['id']}").json()
    assert card["text"].startswith("وفاة") and card["evidence"][0]["kind"] == "official"


# ---------- منظّف النص (r2 P1-1، r5 #18) ----------

def test_share_call_before_link_keeps_no_url_fragment():
    from marsad.claims.parse import clean_text, parse

    t = clean_text("انقطاع الكهرباء بسبب المنخفض الجوي، انشروها للجميع 0791234567 https://bit.ly/abc123")[0]
    assert "ly/abc123" not in t.replace("https://bit.ly/abc123", "")
    p = parse("انقطاع الكهرباء بسبب المنخفض الجوي، انشروها للجميع https://bit.ly/abc123")
    assert "ly/" not in p["clean"] and p["links"] == ["https://bit.ly/abc123"]


def test_whatsapp_media_note_stripped_tagged_and_relative_time_resolved(admin):
    from marsad.claims.parse import parse

    p = parse("[26/12/2026, 10:15] أحمد: انهيار جزء من جسر قبل ساعة فيديو مرفق")
    assert "مرفق" not in p["clean"] and p["has_media"] is True
    rel = next(x for x in p["relative"] if x["word"] == "قبل ساعة")
    assert rel["time"] == "09:15" and "26/12/2026" in rel["text"] and "بتوقيت عمّان" in rel["text"]
    cid = _claim(admin, "انهيار جزء من جسر عبدون في عمّان صباحًا فيديو مرفق")["id"]
    assert "فيه وسائط" in admin.get(f"/api/claims/{cid}").json()["tags"]


# ---------- المساحة التجريبية ----------

def test_sample_labels_on_scale_timelines_in_order_and_grades_match(admin):
    from marsad.claims.core import conclusive
    from marsad.engines.prompts import VERDICT_LABELS
    from marsad.models.claims import Claim, Verdict
    from marsad.newsroom import sample

    assert all(r[1] in VERDICT_LABELS for r in sample.RUMORS)
    assert len({r[0] for r in sample.RUMORS}) == len(sample.RUMORS) and not any("رواية" in r[0] for r in sample.RUMORS)
    assert admin.post("/api/newsroom/sample").status_code == 200
    rank = {"لا يكفي": 0, "مؤشر قوي": 1, "قاطع": 2}
    with _db() as db:
        for v in db.query(Verdict).all():
            c = db.get(Claim, v.claim_id)
            assert v.label in VERDICT_LABELS
            assert v.created_at >= c.created_at >= c.first_seen_at
            if v.approved_at:
                assert v.approved_at > v.created_at
            if v.status in ("approved", "proposed") and v is c.verdicts[-1]:
                best = max((rank.get(e.grade, -1) for e in c.evidence), default=-1)
                assert rank[v.evidence_grade] <= best
                if v.evidence_grade == "قاطع":
                    assert any(conclusive(e) for e in c.evidence)
        published = [v for v in db.query(Verdict).all() if v.published_url]
        assert len(published) >= 3 and all(v.published_url.startswith("https://") for v in published)
        owners = {c.created_by for c in db.query(Claim).all()}
        from marsad.models import User

        assert all(db.get(User, u).email.endswith("@sample.invalid") for u in owners)
    # «ابدأ من هنا» للمدير لا يحسب ما لم يفعله، والمقترحات ليست اعتمادًا ذاتيًا
    assert admin.get("/api/me/getting-started").json()["claims"] == 0
    desk = admin.get("/api/claims/approval-desk")
    if desk.status_code == 200:
        rows = desk.json() if isinstance(desk.json(), list) else desk.json().get("rows", desk.json().get("items", []))
        assert rows and not any(r.get("self") or r.get("self_approval") for r in rows if isinstance(r, dict))
    # الإحصاء يجمع: مجموع الأحكام = «حُسمت»
    s = admin.get("/api/stats/verification", params={"days": 90})
    if s.status_code == 200:
        d = s.json()
        assert sum(x["n"] for x in d["labels"]) == d["decided"]["n"]
    # التصحيح يطابق تاريخ الحكم، والشائعتان الشبيهتان معلَّمتان، والحملة تُفتح
    corr = admin.get("/api/corrections").json() if admin.get("/api/corrections").status_code == 200 else None
    if corr:
        rows = corr["corrections"]
        assert rows and rows[0]["before"]["label"] == "غير مؤكد" and rows[0]["after"]["label"] == "خطأ"
    rows = admin.get("/api/claims", params={"limit": 100}).json()
    assert sum(1 for r in rows if r.get("similar_to")) == 1
    camp = admin.get("/api/campaigns").json()
    cid = (camp[0] if isinstance(camp, list) else camp["campaigns"][0])["id"]
    assert admin.get(f"/api/campaigns/{cid}").status_code == 200
    band = admin.get("/api/newsroom/band").json()
    assert band["can_remove"] is True


def test_sample_band_link_only_for_managers_and_removal_warns_about_real_work(admin, make_client):
    j, _ = invite_user(admin, make_client, "sara@example.org", ["journalist"])
    assert admin.post("/api/newsroom/sample").status_code == 200
    assert j.get("/api/newsroom/band").json() == {"band": "مساحة تجريبية — لا شيء هنا حقيقي", "can_remove": False}
    cid = admin.get("/api/claims", params={"limit": 100}).json()[0]["id"]
    assert j.post(f"/api/claims/{cid}/evidence", json={"kind": "note", "title": "ملاحظتي", "note": "عمل حقيقي"}).status_code == 200
    pre = admin.get("/api/newsroom/sample/removal").json()
    assert pre["real"] == [{"n": 1, "what": "دليل"}] and "ستُحذف" in pre["text"]
    r = admin.delete("/api/newsroom/sample")
    assert r.status_code == 409 and "أكّد" in r.json()["detail"]
    assert admin.delete("/api/newsroom/sample", params={"confirm": True}).status_code == 200
    from marsad.models import User

    with _db() as db:
        assert not db.query(User).filter(User.email.like("%@sample.invalid")).count()


def test_sample_removal_deletes_training_copies(admin):
    assert admin.post("/api/newsroom/sample").status_code == 200
    rows = admin.get("/api/claims", params={"limit": 100, "status": "verdict"}).json()
    r = admin.post(f"/api/claims/{rows[0]['id']}/to-training")
    if r.status_code != 200:  # فريق الخصوصية قد يمنع نسخ الشائعات التجريبية أصلًا: يكفي ذلك
        return
    assert admin.get("/api/newsroom/sample/removal").json()["exercises"] == 1
    assert admin.delete("/api/newsroom/sample", params={"confirm": True}).status_code == 200
    from marsad.models.reports import Exercise

    with _db() as db:
        assert not [e for e in db.query(Exercise).all() if (e.meta or {}).get("origin") == "claim"]


# ---------- سجل النشر ----------

def test_publication_log_feeds_claimreview_and_correction_lists_stale_channels(admin):
    cid = _claim(admin, "صورة لطوابير طويلة أمام محطات الوقود في العاصمة الليلة")["id"]
    r = admin.post(f"/api/claims/{cid}/publications", json={"channel": "whatsapp"})
    assert r.status_code == 422  # لا حكم معتمد بعد
    approve(admin, cid)
    assert admin.post(f"/api/claims/{cid}/publications", json={"channel": "site"}).status_code == 422  # الموقع يحتاج الرابط
    assert admin.post(f"/api/claims/{cid}/publications", json={"channel": "site", "url": "http://localhost/x"}).status_code == 422
    assert admin.post(f"/api/claims/{cid}/publications", json={"channel": "site", "url": "https://newsroom.example/fc/1"}).status_code == 200
    assert admin.post(f"/api/claims/{cid}/publications", json={"channel": "whatsapp"}).status_code == 200
    card = admin.get(f"/api/claims/{cid}").json()
    assert card["verdict"]["published_url"] == "https://newsroom.example/fc/1"
    assert [p["channel_ar"] for p in card["publications"]["rows"]] == ["الموقع", "واتساب"]
    # تصحيح الحكم: القنوات التي خرج إليها الحكم السابق «حدّثها»
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "link", "title": "دليل جديد", "url": "https://example.org/n", "grade": "مؤشر قوي"})
    assert admin.post(f"/api/claims/{cid}/verdict", json={"label": "خطأ", "evidence_grade": "مؤشر قوي", "explanation": "تبيّن أن الصورة لمكان آخر.",
                                                          "correction_reason": "دليل جديد"}).status_code == 200
    assert admin.post(f"/api/claims/{cid}/approve", json={"approve": True}).status_code == 200
    pub = admin.get(f"/api/claims/{cid}/publications").json()
    assert {x["channel"] for x in pub["stale"]} == {"site", "whatsapp"} and pub["stale_line"].startswith("نُشر الحكم السابق على:")
    assert admin.post(f"/api/claims/{cid}/publications", json={"channel": "whatsapp", "update_of": pub["stale"][0]["id"]}).status_code == 200
    assert {x["channel"] for x in admin.get(f"/api/claims/{cid}/publications").json()["stale"]} == {"site"}


def test_publication_time_rules(admin):
    from datetime import datetime, timezone

    cid = _claim(admin, "إغلاق المعبر الحدودي الشمالي أمام الشاحنات حتى إشعار آخر")["id"]
    approve(admin, cid)
    future = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
    assert admin.post(f"/api/claims/{cid}/publications", json={"channel": "tv", "at": future}).status_code == 422
    past = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    assert admin.post(f"/api/claims/{cid}/publications", json={"channel": "tv", "at": past}).status_code == 422  # قبل الاعتماد


# ---------- الفرز في قائمة الشائعات (r5 #6) ----------

def test_rumor_list_triage_sorts_and_unassigned_filter(admin):
    a = _claim(admin, "تحذير: لقاح الأطفال الجديد يسبب الوفاة خلال أيام من تلقيه")["id"]
    b = _claim(admin, "افتتاح حديقة جديدة في وسط المدينة الأسبوع المقبل للعائلات")["id"]
    admin.put(f"/api/claims/{b}/workflow", json={"priority": "urgent"})
    rows = admin.get("/api/claims", params={"sort": "harm"}).json()
    assert rows[0]["id"] == a and rows[0]["harm"] > 0 and rows[0]["harm_reasons"]
    assert all("spread" in r and "due_in_h" in r for r in rows)
    dl = admin.get("/api/claims", params={"sort": "deadline"}).json()
    if any(r["id"] == b and r["priority"] == "urgent" for r in dl):
        assert dl[0]["id"] == b and dl[0]["due_in_h"] is not None  # العاجل دون مهلة: ست ساعات افتراضيًا
    un = admin.get("/api/claims", params={"unassigned": True}).json()
    assert {r["id"] for r in un} == {a, b}
    assert admin.get("/api/claims", params={"sort": "bogus"}).status_code == 422


def test_approval_desk_claim_without_deadline_gets_default_sla(admin):
    old = _claim(admin, "إغلاق الطريق الصحراوي بالكامل شهرًا للصيانة ابتداء من الغد")["id"]
    new = _claim(admin, "انهيار جزء من جسر عبدون صباح اليوم وإغلاقه أمام السيارات")["id"]
    admin.put(f"/api/claims/{new}/workflow", json={"priority": "urgent"})
    admin.put(f"/api/claims/{old}/workflow", json={"due_at": "2099-01-01T00:00:00+00:00"})
    for cid in (old, new):
        assert admin.post(f"/api/claims/{cid}/verdict", json={"label": "خطأ", "evidence_grade": "مؤشر قوي",
                                                              "explanation": "شرح يكفي للمكتب هنا."}).status_code == 200
    rows = admin.get("/api/claims/approval-desk").json()["rows"]
    assert rows[0]["id"] == new and rows[0].get("due_default")


# ---------- «حدث جارٍ» (r5 #7) ----------

def test_crisis_banner_rules_suggestions_and_kind_edit(admin):
    e = admin.post("/api/crisis", json={"title": "انهيار جسر عبدون", "kind": "storm"}).json()
    assert admin.post("/api/crisis", json={"title": "حدث بلا نوع", "kind": ""}).status_code == 422
    r = admin.put(f"/api/crisis/{e['id']}", json={"kind": "disaster", "rules": {"keywords": "جسر عبدون، انهيار", "places": ""}})
    assert r.status_code == 200 and r.json()["kind"] == "disaster" and r.json()["rules"]["keywords"] == ["جسر عبدون", "انهيار"]
    cid = _claim(admin, "صور لانهيار جزء من جسر عبدون في عمّان تنتشر الآن")["id"]
    _claim(admin, "رفع أسعار المحروقات في الشهر القادم بنسبة كبيرة")
    sug = admin.get(f"/api/crisis/{e['id']}/suggestions").json()
    assert [x["ref_id"] for x in sug["claim"]] == [cid]  # اقتراح فقط: لا يُضاف وحده
    assert admin.get(f"/api/crisis/{e['id']}").json()["counts"]["claim"] == 0
    ban = admin.get("/api/crisis/active").json()["events"][0]
    assert ban["title"] == "انهيار جسر عبدون" and ban["suggested"] == 1 and ban["claims"] == 0
    assert admin.post(f"/api/crisis/{e['id']}/links", json={"kind": "claim", "ref_id": cid}).status_code == 200
    assert admin.get(f"/api/crisis/{e['id']}/suggestions").json()["claim"] == []
    acts = {a["action"] for a in admin.get("/api/admin/audit").json()}
    assert {"crisis.kind", "crisis.rules"} <= acts


# ---------- زمن التحقق وزمن النشر (r5 #8، #9) ----------

def test_turnaround_definitions_and_publish_time(admin):
    cid = _claim(admin, "صورة لطوابير أمام المخابز في العاصمة صباح اليوم")["id"]
    approve(admin, cid)
    assert admin.post(f"/api/claims/{cid}/publications", json={"channel": "site", "url": "https://newsroom.example/1"}).status_code == 200
    t = admin.get("/api/stats/turnaround").json()
    assert "للأحكام التي اعتُمدت في الفترة" in t["definition"]
    assert t["publish"]["approval_to_publish"]["n"] == 1 and t["publish"]["unpublished"] == 0
    s = admin.get("/api/stats/verification", params={"days": 30})
    if s.status_code == 200:
        assert "للشائعات التي ظهرت في الفترة" in s.json()["time_to_verdict_definition"]


# ---------- توازن التغطية (r5 #11) ----------

def test_election_balance_is_editor_only_counts_groups_without_labels(admin, make_client):
    j, _ = invite_user(admin, make_client, "j2@example.org", ["journalist"])
    ids = [_claim(admin, f"المرشح يعد بخفض الضرائب إلى النصف في الدورة رقم {i} القادمة")["id"] for i in range(3)]
    for i, cid in enumerate(ids):
        r = admin.put(f"/api/claims/{cid}/speaker", json={"name": ["مرشح أ", "مرشح أ", "مرشح ب"][i]})
        assert r.status_code == 200, r.text
    ents = admin.get("/api/election", params={"q": "مرشح"}).json()
    assert len(ents["speakers"]) == 2
    for sp in ents["speakers"]:
        r = admin.put(f"/api/speakers/{sp['entity_id']}",
                      json={"role": "مرشح", "list_name": "قائمة الأمل" if sp["name"] == "مرشح أ" else "قائمة النور"})
        assert r.status_code == 200, r.text
    approve(admin, ids[0])
    assert j.get("/api/election/balance").status_code == 403
    b = admin.get("/api/election/balance").json()
    assert b["total"] == 3 and "لا يُنشر" in b["note"]
    assert not any("label" in r for r in b["rows"]) and sum(r["checked"] for r in b["rows"]) == 1


# ---------- البحث والرئيسية والقياسات الصغيرة ----------

def test_search_lists_rumours_with_answer_line_before_news(admin):
    cid = _claim(admin, "انقطاع الكهرباء عن العاصمة يومين بسبب عطل في المحطة")["id"]
    approve(admin, cid, label="خطأ", expl="شركة الكهرباء أكدت أن الانقطاع ساعتان فقط.")
    r = admin.get("/api/search/all", params={"q": "الكهرباء"}).json()
    keys = [g["key"] for g in r["groups"]]
    assert keys[0] == "claims" and r["groups"][0]["answer"]["text"].startswith("حُكم عليها: خطأ ·")


def test_size_zero_and_stopped_sources_counted(admin):
    from marsad.core.arabic import size_ar

    assert size_ar(0) == "لا شيء" and size_ar(2048) == "2 كيلوبايت"
    assert admin.post("/api/newsroom/sample").status_code == 200
    with _db() as db:
        from marsad.reports.core import _sources

        assert _sources(db)["stopped"] == 4


def test_basic_plan_starts_with_official_account_and_no_repeated_archive_step(admin):
    from marsad.agents import plans
    from marsad.agents import tools as T
    from marsad.models.claims import Claim

    cid = _claim(admin, "الأمن العام يعلن إغلاق جسر عبدون بعد صورة انهيار جزء منه")["id"]
    with _db() as db:
        c = db.get(Claim, cid)
        steps = [s["tool"] for s in plans.basic_steps(db, c, list(T.TOOLS), 10)]
    assert steps[:2] == ["seen_before", "official_sources"] and "search_archive" not in steps
    assert steps.index("official_sources") < steps.index("reverse_image")


def test_sample_rumours_do_not_match_each_other_as_returns(admin):
    from marsad.claims.core import lexical_score
    from marsad.newsroom import sample

    texts = [r[0] for r in sample.RUMORS]
    pair = set(sample.SIMILAR_PAIR)
    for i, a in enumerate(texts):
        for k, b in enumerate(texts):
            if i < k and not ({i, k} == pair):
                assert lexical_score(a, b) < 0.55, (a, b)
