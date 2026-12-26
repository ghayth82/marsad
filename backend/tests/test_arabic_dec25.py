"""جودة التحليل العربي (K3، 25 ديسمبر): الموحِّد، التواريخ النسبية، الأجدر بالتحقق و«خطر محتمل»، النفي، «شبيهة لكن تختلف»،
المحافظات، التصريحات، الكيانات، العامية والعربيزي، منصات التحقق وأرشيفها، المعنى ببادئة النموذج وحده، وصفحة الجودة."""

import random
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from tests.conftest import invite_user


def _db():
    from marsad.db import get_db

    return next(get_db())


def _items(texts, kind="news", name="موقع", media=None):
    from marsad.db import utcnow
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
        it = Item(source_id=src.id, outlet_id=o.id, url=f"https://n.example/{random.random()}", title=t[:90], text=t,
                  norm=normalize_ar(t), captured_at=utcnow(), published_at=utcnow(), media=media or [])
        db.add(it)
        db.flush()
        ids.append(it.id)
    db.commit()
    db.close()
    return ids


# ---------- الموحِّد المشترك ----------

def test_normalizer_invisible_and_farsi_letters():
    from marsad.text import normalize_ar

    assert normalize_ar("علی") == normalize_ar("علي")
    assert normalize_ar("ک") == normalize_ar("ك")
    assert normalize_ar("ا\u200bلحكومة") == "الحكومه"  # يُحذف لا يصير مسافة
    assert normalize_ar("اسعا\u200cر") == "اسعار"
    assert normalize_ar("۵۰ قرشًا") == "50 قرشا"


def test_campaign_found_despite_zero_width_and_farsi():
    from marsad import campaigns

    base = "الحكومة قررت رفع أسعار الخبز والكهرباء بداية الشهر القادم ولن يتم تعويض المواطنين، انشروا قبل الحذف"
    t0 = datetime(2026, 12, 24, 10, tzinfo=timezone.utc)
    texts = [base, base.replace("ي", "ی").replace("ك", "ک"), base.replace("ا", "ا\u200b")]
    posts = [campaigns.Post(id=i + 1, account=f"a{i}", outlet=f"a{i}", kind="social", title="", url=f"https://x/{i}",
                            when=t0 + timedelta(minutes=i), text=t) for i, t in enumerate(texts)]
    groups = campaigns.detect(posts)
    assert groups and {1, 2, 3} <= set(groups[0]["item_ids"])


# ---------- التواريخ النسبية ----------

BASE = datetime.fromisoformat("2026-12-24T21:00:00+02:00")  # الخميس


@pytest.mark.parametrize("text,expected", [
    ("بُكرا ما في دوام", ["2026-12-25"]), ("بكـــرا ما في دوام", ["2026-12-25"]), ("باچر عطلة رسمية", ["2026-12-25"]),
    ("بعد يومين بتنزل المنحة", ["2026-12-26"]), ("بعد ٣ أيام رح يرفعوا الأسعار", ["2026-12-27"]),
    ("خلال 48 ساعة رح تنقطع المي", ["2026-12-26"]), ("الليلة الساعة 12 رح يقطعوا النت", ["2026-12-24"]),
    ("الشهر الجاي رفع الخبز", ["2027-01-01"]), ("يوم الأحد ما في دوام", ["2026-12-27"]),
    ("tomorrow ما في دوام", ["2026-12-25"]), ("bokra ma fi dawam", ["2026-12-25"]),
    ("نقلت صحيفة الغد عن مصدر حكومي أن القرار نهائي", []), ("ذكر موقع اليوم السابع المصري الخبر", []),
    ("احتفالات اليوم الوطني في السعودية", []), ("قناة رؤيا: نحو غدٍ أفضل للشباب", []),
])
def test_relative_dates(text, expected):
    from marsad.claims.parse import relative_dates

    assert sorted({d["date"] for d in relative_dates(text, BASE)}) == expected


def test_bare_weekday_is_marked_likely_and_word_is_original():
    from marsad.claims.parse import relative_dates

    r = relative_dates("بُكرا ويوم الأحد", BASE)
    words = {x["word"]: x for x in r}
    assert "بُكرا" in words  # الكلمة كما كتبها المرسل
    sun = next(x for x in r if x["date"] == "2026-12-27")
    assert sun.get("likely") and sun["text"].startswith("يُرجَّح")


def test_intake_detect_does_not_read_newspaper_name_as_date(admin):
    r = admin.get("/api/claims/similar", params={"text": "نقلت صحيفة الغد عن مصدر حكومي أن القرار نهائي ولا رجعة عنه"}).json()
    assert r["relative"] == []


# ---------- الأجدر بالتحقق و«خطر محتمل» ----------

def test_worthiness_opinion_rule_is_word_bounded():
    from marsad import worthiness

    s = worthiness.score("العقبة سجلت أعلى درجة حرارة بتاريخ المملكة")
    assert "رأي لا واقعة" not in s["reasons"] and s["score"] >= 0.3


@pytest.mark.parametrize("text", ["رح يقطعوا الكهربا عن عمان كلها يوم الجمعة", "المطار رح يسكر أسبوع كامل عشان الصيانة",
                                  "هل صحيح أن المدارس معطلة غدًا؟", "صرفوا منحة لكل المتقاعدين بالضمان",
                                  "البرلمان أقر قانون جديد بيمنع استخدام التيك توك"])
def test_dialect_rumours_are_worth_checking(text):
    from marsad import worthiness
    from marsad.livesession import MIN_SCORE

    assert worthiness.score(text)["score"] >= MIN_SCORE


def test_dead_patterns_now_match_after_normalisation():
    from marsad import worthiness

    assert "يذكر جهة رسمية" in worthiness.score("قالت هيئة الاتصالات إن الخدمة عادت للعمل")["reasons"]
    assert "أعداد بالكلمات" in worthiness.score("وصل مئات المواطنين إلى الساحة صباح اليوم")["reasons"]


def test_harm_axis_puts_health_rumour_above_benign_statistic():
    from marsad import worthiness

    a = worthiness.score("لا تعطوا أطفالكم لقاح الحصبة لأنه يسبب العقم، انشروها قبل أن تُحذف")
    b = worthiness.score("ارتفع عدد زوار مهرجان جرش إلى 300 ألف زائر هذا العام")
    assert {"صحة وعلاج", "أطفال", "ضغط للنشر"} <= set(a["harm_reasons"])
    assert worthiness.priority(a["score"], a["harm"]) > worthiness.priority(b["score"], b["harm"])
    assert worthiness.priority(0.5, 0, reach=6) > worthiness.priority(0.5, 0, reach=0)


def test_worthy_items_returns_harm_reach_and_reasons(admin):
    _items(["لا تعطوا أطفالكم لقاح الحصبة لأنه يسبب العقم انشروها قبل أن تحذف",
            "ارتفع عدد زوار مهرجان جرش إلى 300 ألف زائر هذا العام بحسب الإدارة"])
    r = admin.get("/api/worthy-items").json()
    top = r["items"][0]
    assert "لقاح" in top["title"] and top["harm"] > 0 and any(x.startswith("خطر محتمل") for x in top["why_top"])
    assert "خطر محتمل" in r["note"]


def test_live_session_shows_harm(admin):
    s = admin.post("/api/live-sessions", json={"title": "مؤتمر", "source": "text"})
    if s.status_code == 404:
        pytest.skip("الجلسة المباشرة غير موجودة")
    sid = s.json()["id"]
    v = admin.post(f"/api/live-sessions/{sid}/text", json={"text": "اشرب الماء الساخن مع الليمون يقتل فيروس كورونا فورا يا جماعة"}).json()
    seg = v["segments"][-1]
    assert seg["harm"] > 0 and "صحة وعلاج" in seg["harm_reasons"] and seg["worthy"]


# ---------- النفي و«شبيهة لكن تختلف» ----------

@pytest.mark.parametrize("text", ["شاهد حقيقة ما حدث في جسر عبدون انهار بالكامل", "الحقيقة اللي ما بدهم تعرفوها: الخبز رح يغلى",
                                  "توضيح مهم: رح يعطلوا المدارس بكرا"])
def test_spreader_words_are_not_denial(text):
    from marsad.claims.guards import denial_word

    assert denial_word(text) == ""


@pytest.mark.parametrize("text", ["خبر زائف عن تعطيل المدارس", "وزارة التربية تنفي تعطيل الدوام", "ما حقيقة تعطيل المدارس؟",
                                  "هذا الادعاء عارٍ عن الصحة"])
def test_real_denials(text):
    from marsad.claims.guards import denial_word

    assert denial_word(text)


def test_contradiction_guards():
    from marsad.claims.guards import differences

    assert differences("الحكومة تخفض سعر البنزين", "الحكومة ترفع سعر ربطة الخبز") == ["direction"]
    assert differences("ورقة جديدة فئة 50 دينار", "سحب ورقة فئة 20 دينار") == ["number"]
    assert differences("انقطاع الكهرباء في إربد", "انقطاع الكهرباء عن جميع مناطق عمّان") == ["governorate"]
    assert differences("تعطيل الدوام في المدارس غدا", "الدوام اعتيادي في المدارس غدا") == ["direction"]
    assert differences("الكهربا رح تنقطع عن كل عمان ١٢ ساعة", "انقطاع الكهرباء عن عمّان لمدة 12 ساعة") == []


def test_similar_claims_marks_different_and_keeps_it(admin):
    admin.post("/api/claims", json={"text": "الحكومة ترفع سعر ربطة الخبز إلى 50 قرشًا اعتبارًا من الشهر المقبل"})
    r = admin.get("/api/claims/similar", params={"text": "الحكومة تخفض سعر ربطة الخبز إلى 50 قرشًا اعتبارًا من الشهر المقبل"}).json()
    assert r["similar"] and r["similar"][0]["differs"] == ["direction"]
    assert r["similar"][0]["differs_ar"] == "شبيهة لكن تختلف في: الاتجاه"


def test_official_repeat_of_debunked_claim_raises_speaker_alert(admin):
    from marsad.claims.core import match_item
    from marsad.models import Claim, Notification
    from marsad.models.monitoring import Item

    rumor = "مات طفل في إربد بعد تناول لقاح الحصبة في مركز صحي حكومي"
    cid = admin.post("/api/claims", json={"text": rumor}).json()["id"]
    assert admin.post(f"/api/claims/{cid}/verdict", json={"label": "مفبرك", "evidence_grade": "مؤشر قوي",
                                                          "explanation": "لا وفاة مسجلة بحسب سجلات المستشفى."}).status_code == 200
    assert admin.post(f"/api/claims/{cid}/approve", json={"approve": True}).status_code == 200
    iid = _items([rumor + " بحسب تصريح المسؤول"], kind="official", name="جهة رسمية")[0]
    db = _db()
    try:
        out = match_item(db, db.get(Item, iid))
        db.commit()
        hit = next(x for x in out if x["claim_id"] == cid)
        assert hit["level"] == "repeat" and not hit["returned"]
        assert db.scalar(Notification.__table__.select().where(Notification.kind == "rumor.speaker_repeat")) is not None
        assert "speaker_repeats" in (db.get(Claim, cid).meta or {})
    finally:
        db.close()
    assert any("كرّر قائلها" in a["text"] for a in admin.get("/api/rumors/alerts").json())


# ---------- المحافظات والمواضيع ----------

def test_oman_sultanate_is_not_amman_in_stats():
    from marsad.analytics.topics import governorates_in
    from marsad.text import normalize_ar

    assert governorates_in(normalize_ar("السلطات العمانية تعلن عطلة رسمية في سلطنة عمان")) == []
    assert governorates_in(normalize_ar("في معانٍ كثيرة للكلمة")) == []
    assert sorted(governorates_in(normalize_ar("انهيار في اربد والزرقا"))) == ["إربد", "الزرقاء"]


@pytest.mark.parametrize("text,topic", [("الكهربا رح تنقطع عن عمان يوم الجمعة", "الخدمات"), ("رح يقطعوا النت وقت التوجيهي", "الخدمات"),
                                        ("اختراق موقع وزارة التربية وتسريب العلامات", "التقنية"),
                                        ("تعطيل الدوام في المدارس غدًا بسبب المنخفض", "التعليم")])
def test_topics_dialect_and_action_words(text, topic):
    from marsad.observatory.places import suggest

    assert suggest(text)["topic"] == topic


# ---------- التصريحات والكيانات ----------

@pytest.mark.parametrize("text,speaker", [
    ("وأشار وزير العمل خالد البكار إلى أن نسبة البطالة انخفضت إلى 21 بالمئة هذا العام", "خالد البكار"),
    ("وشدد وزير الداخلية مازن الفراية على أن الحدود مغلقة أمام التهريب بشكل كامل", "مازن الفرايه"),
    ("وحذّر وزير المياه رائد أبو السعود من أن الموسم المطري هو الأسوأ منذ عقود", "رائد ابو السعود"),
    ("وزير التربية عزمي محافظة: «لا نية لإلغاء امتحان التوجيهي في العام المقبل»", "عزمي محافظه"),
    ("\"سنخفض أسعار الكهرباء على القطاع الصناعي\" قال وزير الطاقة صالح الخرابشة", "صالح الخرابشه"),
])
def test_statement_verbs_and_forms(text, speaker):
    from marsad.analysis.core import entity_norm, extract_statements

    st = extract_statements(text)
    assert any(entity_norm(speaker) in x["norm"] for x in st), st


def test_entities_precision():
    from marsad.analysis.core import extract_entities

    def got(t):
        return {(e["kind"], e["norm"]) for e in extract_entities(t)}

    assert not any(k == "person" and "يحكي" in n for k, n in got("وزير التربية رح يحكي بكرا عن التوجيهي"))
    assert ("org", "امانه عمان الكبري") in got("نفت أمانة عمان الكبرى إغلاق شارع المدينة المنورة")
    g = got("وصل الوفد إلى مطار الملكة علياء الدولي")
    assert ("place", "مطار الملكه علياء الدولي") in g and not any(k == "person" for k, _ in g)
    g = got("قال الناطق الإعلامي باسم مديرية الأمن العام العقيد عامر السرطاوي إن التحقيق مستمر")
    assert ("org", "مديريه الامن العام") in g and ("person", "عامر السرطاوي") in g
    assert ("org", "هييه تنظيم قطاع الاتصالات") in got("هيئة تنظيم قطاع الاتصالات تنفي قطع الإنترنت")
    assert ("place", "الكرك") in got("رئيس الوزراء جعفر حسان يزور الكرك اليوم")
    assert ("org", "الاونروا") in got("قال المتحدث باسم الأونروا عدنان أبو حسنة")
    assert ("org", "وزاره الصحه") in got("وزارة الصحة تعلن تسجيل الإصابات") and \
        not any("تعلن" in n for _, n in got("وزارة الصحة تعلن تسجيل الإصابات"))


# ---------- العامية والعربيزي وتطبيع الادّعاء ----------

def test_dialect_lexicon_and_morphology():
    from marsad.text import canon_word, dialect_norm, dialect_tag, normalize_ar

    for w, msa in (("ليش", "لماذا"), ("وين", "اين"), ("النهارده", "اليوم"), ("وايد", "كثير"), ("الكهربا", "الكهرباء")):
        assert canon_word(normalize_ar(w)) == normalize_ar(msa)
    assert canon_word("يقطعوا") == canon_word("هتقطع") == "قطع"
    assert "انترنت" in dialect_norm("رح يقطعوا النت")
    assert dialect_tag("شو بدهم هسا") == "شامية"
    assert dialect_tag("أعلنت الوزارة القرار رسميًا") == "فصحى"
    assert dialect_tag("bokra 3otle lal madares 3ashan el monkhafad") == "عربيزي"


def test_campaigns_and_text_share_one_lexicon():
    from marsad import campaigns

    assert "انترنت" in campaigns.near_words("رح يقطعوا النت وقت امتحانات التوجيهي في كل المملكة")


def test_intake_flags_arabizi_and_suggests_checkable_sentence(admin):
    r = admin.get("/api/claims/similar", params={"text": "bokra 3otle lal madares 3ashan el monkhafad ya jama3a"}).json()
    assert r["arabizi"] is True and r["dialect"] == "عربيزي"
    r = admin.get("/api/claims/similar", params={"text": "السلام عليكم 🚨 عاجل: الحكومة رح ترفع سعر الخبز الشهر الجاي، انشروها قبل ما تنحذف"}).json()
    assert r["checkable"] == "الحكومة رح ترفع سعر الخبز الشهر الجاي"


def test_arabizi_needs_engine_and_original_is_kept(admin):
    r = admin.post("/api/claims/arabizi", json={"text": "bokra 3otle lal madares"})
    assert r.status_code == 422 and "المساعد الذكي" in r.json()["detail"]
    c = admin.post("/api/claims", json={"text": "بكرا عطلة للمدارس عشان المنخفض", "original": "bokra 3otle lal madares 3ashan el monkhafad"})
    cid = c.json()["id"]
    card = admin.get(f"/api/claims/{cid}").json()
    assert card["arabizi_original"].startswith("bokra") and card["dialect"] == "شامية"


def test_scrub_keeps_year_ranges():
    from marsad.observatory import privacy

    assert "2019-2020-2021" in privacy.scrub("الفترة 2019-2020-2021 شهدت تراجعًا")
    assert "0791234567" not in privacy.scrub("اتصلوا على 0791234567 فورًا")


# ---------- منصات التحقق وأرشيفها ----------

CR_HTML = """<html><head><script type="application/ld+json">{"@context":"https://schema.org","@graph":[{"@type":"ClaimReview",
"claimReviewed":"تعطيل الدوام في جميع مدارس الأردن يوم غد بسبب المنخفض","reviewRating":{"@type":"Rating","alternateName":"زائف"},
"url":"https://misbar.example/1","author":{"@type":"Organization","name":"مسبار"},"datePublished":"2026-12-20"}]}</script></head></html>"""


def test_parse_claimreview_and_label_suggestion():
    from marsad import factcheck_archive as fa

    rv = fa.parse_claimreview(CR_HTML)
    assert rv[0]["claim"].startswith("تعطيل الدوام") and rv[0]["rating"] == "زائف" and rv[0]["author"] == "مسبار"
    assert fa.suggest_label("زائف") == "خطأ" and fa.suggest_label("ملفق") == "مفبرك" and fa.suggest_label("Misleading") == "مضلل"
    assert fa.suggest_label("غير صحيح") == "خطأ" and fa.suggest_label("صحيح") == "صحيح"


def test_factcheck_archive_harvest_search_and_image(admin):
    from marsad import factcheck_archive as fa
    from marsad.models.monitoring import Item

    iid = _items(["ادعاء تعطيل المدارس غدًا غير صحيح"], kind="factcheck", name="مسبار")[0]
    db = _db()
    try:
        it = db.get(Item, iid)
        rows = fa.harvest(db, it, CR_HTML, fetch_images=False)
        rows[0].image_phash = "f" * 16
        db.commit()
        assert len(fa.harvest(db, it, CR_HTML, fetch_images=False)) == 0  # مرة واحدة لكل رابط
        hits = fa.search(db, "بكرا تعطيل الدوام بالمدارس كلها عشان المنخفض")
        assert hits and hits[0]["suggested"] == "خطأ" and hits[0]["outlet"].startswith("مسبار")
        assert fa.image_matches(db, ["f" * 16])[0]["outlet"].startswith("مسبار")
    finally:
        db.close()
    cid = admin.post("/api/claims", json={"text": "تعطيل الدوام في جميع المدارس غدًا بسبب المنخفض الجوي"}).json()["id"]
    r = admin.post(f"/api/claims/{cid}/factcheck").json()
    assert r["archive"] and r["archive"][0]["rating"] == "زائف"


def test_factcheck_outlet_is_secondary_and_capped(admin):
    iid = _items(["مسبار: ادعاء تعطيل المدارس في الأردن الأسبوع المقبل غير صحيح"], kind="factcheck", name="مسبار")[0]
    cid = admin.post("/api/claims", json={"text": "عاجل: تعطيل المدارس في الأردن الأسبوع المقبل بقرار حكومي"}).json()["id"]
    card = admin.get(f"/api/claims/{cid}").json()
    sug = [s for s in card["official_suggestions"] if s["item_id"] == iid]
    assert sug and sug[0]["tier"] == 2 and not sug[0]["primary"] and sug[0]["cap"] == "مؤشر قوي"
    bad = admin.post(f"/api/claims/{cid}/evidence", json={"kind": "item", "item_id": iid, "title": "مسبار", "grade": "قاطع"})
    assert bad.status_code == 422 and "جهة تحقق أخرى" in bad.json()["detail"]
    ok = admin.post(f"/api/claims/{cid}/evidence", json={"kind": "item", "item_id": iid, "title": "مسبار", "grade": "مؤشر قوي"})
    assert ok.status_code == 200
    ev = next(e for e in admin.get(f"/api/claims/{cid}").json()["evidence"] if e["id"] == ok.json()["id"])
    assert ev["data"]["source_level"] == "secondary" and ev["data"]["other_factcheck"]


def test_outlet_kind_factcheck_accepted_and_seed_list_rekinded(admin):
    import json
    from pathlib import Path

    import marsad

    seed = json.loads((Path(marsad.__file__).parent / "monitor" / "seed_sources.json").read_text(encoding="utf-8"))
    kinds = {s["name"]: s["kind"] for s in (seed if isinstance(seed, list) else seed.get("outlets", seed.get("sources", [])))}
    for n in ("مسبار", "متصدقش", "تحقق فرانس برس", "مرصد أكيد", "فتبيّنوا"):
        assert kinds.get(n) == "factcheck", n
    r = admin.post("/api/outlets", json={"name": "منصة تجربة", "kind": "factcheck"})
    assert r.status_code == 200, r.text


# ---------- المعنى: بادئة النموذج وحده المعايَر ----------

def test_semantic_prompt_threshold_and_calibration(admin, monkeypatch):
    from marsad import semantic

    sent = []

    def fake(texts, model):
        sent.extend(texts)
        out = []
        for t in texts:
            v = np.zeros(4, dtype=np.float32)
            v[0] = 1.0
            v[1] = 0.1 * (len(t) % 7)
            out.append(v.tolist())
        return out

    monkeypatch.setenv("MARSAD_EMBED_URL", "http://embed.invalid")
    monkeypatch.setattr(semantic, "_embed_raw", fake)
    assert admin.put("/api/semantic", json={"enabled": True}).status_code == 200
    st = admin.get("/api/semantic").json()
    assert st["threshold"] == 0.75 and st["model_threshold"] == 0.75 and not st["threshold_custom"]
    db = _db()
    try:
        assert semantic.embed(db, ["نص"]) is not None
        assert sent[-1].startswith("task: sentence similarity | query: ")
        assert semantic.vector_key(semantic.config(db)) == "embeddinggemma-300m|sts"
    finally:
        db.close()
    cal = admin.post("/api/admin/quality/calibrate").json()
    assert cal["ok"] and 0.5 <= cal["proposed"] <= 0.95 and cal["cases"] >= 30
    r = admin.post("/api/admin/quality/threshold", json={"threshold": 0.7}).json()
    assert r == {"threshold": 0.7, "custom": True}
    r = admin.post("/api/admin/quality/threshold", json={"reset": True}).json()
    assert r == {"threshold": 0.75, "custom": False}


# ---------- صفحة «جودة التحليل العربي» و CI ----------

def test_eval_gate_passes_on_bundled_gold():
    """بوابة CI: لا مهمة تنزل أكثر من 3 نقاط عن marsad/eval/baseline.json."""
    from marsad import eval as ev

    res = ev.run(skip_ocr=True)
    assert set(res) >= {"match", "dates", "worthiness", "entities", "statements", "campaigns", "topic", "governorate"}
    assert ev.gate(res) == [], ev.gate(res)
    assert res["match"]["by_dialect"]["شامية"]


def test_eval_cli_json(capsys):
    from marsad.evaluate import main

    assert main(["--task", "dates", "--json"]) == 0
    assert '"dates"' in capsys.readouterr().out


def test_quality_page_run_examples_and_permissions(admin, make_client):
    j, _ = invite_user(admin, make_client, "q@example.com", ["journalist"])
    assert j.get("/api/admin/quality").status_code == 403
    assert j.post("/api/quality/examples", json={"task": "dates", "text": "بكرا", "expected": {}}).status_code == 422  # تأكيد
    r = j.post("/api/quality/examples", json={"task": "topic", "text": "المي مقطوعة عن الزرقاء من ثلاث أيام اتصلوا 0791234567",
                                              "expected": {"topic": "الخدمات"}, "confirm": True})
    assert r.status_code == 200, r.text
    ex = admin.get("/api/admin/quality/examples").json()
    assert ex[0]["task"] == "topic" and "0791234567" not in ex[0]["text"]
    out = admin.post("/api/admin/quality/run", json={}).json()
    assert out["gate"] == [] and any(row["task"] == "topic" for row in out["rows"])
    ov = admin.get("/api/admin/quality").json()
    assert isinstance(ov["rules"], list)
    assert ov["history"][0]["examples"] == 1 and ov["examples"]["topic"] == 1 and ov["semantic"]["threshold"]
    assert admin.delete(f"/api/admin/quality/examples/{ex[0]['id']}").json()["ok"]
    log = admin.get("/api/admin/audit", params={"action": "quality.run"}).json()
    assert "فحص جودة التحليل العربي" in str(log)


def test_admin_dialect_word_and_suggestions(admin):
    from marsad.text import canon_word, normalize_ar

    r = admin.post("/api/admin/quality/dialect", json={"word": "زمطوا", "msa": "هربوا", "region": "شامية"})
    assert r.status_code == 200
    assert canon_word(normalize_ar("زمطوا")) == normalize_ar("هربوا")
    assert admin.post("/api/admin/quality/dialect", json={"word": "كلمتان هنا", "msa": "x"}).status_code == 422
    assert "words" in admin.get("/api/admin/quality/dialect-suggestions").json()


def test_desk_learning_needs_labels_and_admin_switch(admin):
    st = admin.post("/api/admin/quality/desk-learning", json={"on": True, "train": True}).json()
    assert st["on"] and st["min_labels"] == 300 and not st["ready"]  # أقل من 300 مثال: الترتيب بالقواعد وحدها
    assert admin.get("/api/worthy-items").json()["learned"] is False


def test_desk_learning_predict_words():
    from marsad import worthiness_model as wm

    model = {"words": {"تعطيل": 1.5, "مدارس": 0.8, "مهرجان": -1.2}, "bias": -0.5, "positives": 200, "negatives": 200}
    p = wm.predict(model, "تعطيل المدارس غدا")
    q = wm.predict(model, "افتتاح مهرجان جرش")
    assert p["p"] > q["p"] and "تعطيل" in p["words"]


def test_ocr_strips_bidi_and_flags_mixed_digits(admin):
    from marsad.labs import media

    assert media._BIDI.sub("", "\u200fنص\u200e") == "نص"
    rows = media._text_rows(__import__("PIL.Image", fromlist=["Image"]).new("L", (200, 100), 255))
    assert rows == []


def test_rule_precision_counts_topic_corrections(admin):
    from marsad import quality
    from marsad.models.observatory import ClaimPlace

    cid = admin.post("/api/claims", json={"text": "رح يقطعوا الكهربا عن الزرقاء يوم الجمعة الجاي"}).json()["id"]
    db = _db()
    try:
        db.merge(ClaimPlace(claim_id=cid, topic="الاقتصاد", auto_topic="الخدمات", governorate="الزرقاء", auto_governorate="الزرقاء",
                            manual=True))
        db.commit()
        rows = {r["rule"]: r for r in quality.rule_precision(db)}
    finally:
        db.close()
    assert rows["اقتراح الموضوع"]["overruled"] == 1 and rows["اقتراح المحافظة"]["kept"] == 1
    assert rows["اقتراح الموضوع"]["by_dialect"] == {"شامية": "0/1"}
