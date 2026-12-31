"""Every estimate carries a percentage under its honest name and its reasons; nothing is an absolute verdict."""

from types import SimpleNamespace as NS

from marsad import estimates as E


def run(name, label, ev="مؤشر قوي", status="ok", task="classify_verdict"):
    return NS(engine_name=name, status=status, task=task, output={"label": label, "evidence": ev})


def batch(*runs):
    return NS(task="classify_verdict", runs=list(runs))


def test_make_band_and_names():
    e = E.make("model", 0.834, ["x"])
    assert e["pct"] == 83 and e["label"] == "احتمال حسب النموذج" and e["band"] == "مرجّح جدًا"
    assert E.make("similarity", 0.5, [])["label"] == "درجة التشابه"
    assert E.make("confidence", 0.2, [])["band"] == "ضعيف"
    assert E.make("confidence", None, []) is None
    assert E.make("confidence", 1.7, [])["pct"] == 100


def test_verdict_confidence_agreement_evidence_and_history():
    unanimous = E.verdict_confidence(None, batch(run("أ", "مضلل"), run("ب", "مضلل"), run("ج", "مضلل")), history={})
    majority = E.verdict_confidence(None, batch(run("أ", "مضلل"), run("ب", "مضلل"), run("ج", "خطأ")), history={})
    single = E.verdict_confidence(None, batch(run("أ", "مضلل")), history={})
    assert unanimous["value"] > majority["value"] > 0 and unanimous["value"] > single["value"]
    assert unanimous["early"] and "تقدير أولي" in unanimous["note"]
    assert any("خالفه" in w and "خطأ" in w for w in majority["why"])
    assert any("محرك واحد" in w for w in single["why"])
    weak = E.verdict_confidence(None, batch(run("أ", "مضلل", "لا يكفي"), run("ب", "مضلل", "لا يكفي")), history={})
    strong = E.verdict_confidence(None, batch(run("أ", "مضلل", "قاطع"), run("ب", "مضلل", "قاطع")), history={})
    assert strong["value"] > weak["value"]
    # the team's own record pulls the number toward what journalists actually approved
    good = E.verdict_confidence(None, batch(run("أ", "مضلل"), run("ب", "مضلل")), history={"unanimous": [40, 40]})
    bad = E.verdict_confidence(None, batch(run("أ", "مضلل"), run("ب", "مضلل")), history={"unanimous": [5, 40]})
    assert good["value"] > 0.9 and bad["value"] < 0.3 and not good["early"]
    assert any("40" in w for w in good["why"])


def test_verdict_confidence_tie_is_low():
    tie = E.verdict_confidence(None, batch(run("أ", "مضلل"), run("ب", "صحيح")), history={})
    assert tie["value"] <= 0.3 and any("بالتساوي" in w for w in tie["why"])
    assert E.verdict_confidence(None, batch(run("أ", "مضلل", status="error")), history={}) is None


def test_similarity_reasons():
    e = E.text_similarity(0.82, "words", "وزارة الصحة ترفع أسعار الأدوية خمسة وثلاثين بالمئة", "الصحة ترفع أسعار الأدوية بنسبة كبيرة اليوم")
    assert e["label"] == "درجة التشابه" and e["pct"] == 82
    assert any("كلمات" in w for w in e["why"]) and any("ليس" in w or "لا يعني" in w for w in e["why"])
    m = E.text_similarity(0.7, "meaning")
    assert any("بالمعنى" in w for w in m["why"])
    assert any("تختلف" in w or "يختلفان" in w for w in E.text_similarity(0.8, "words", differs_ar="الرقم")["why"])
    assert E.image_similarity(True, 0)["pct"] == 100
    near = E.image_similarity(False, 6)
    assert near["pct"] == 91 and any("6 من 64" in w for w in near["why"])


def test_campaign_privacy_and_lab_checks():
    tight = E.campaign_confidence(0.9, 8, 12, hidden=2)
    loose = E.campaign_confidence(0.6, 3, 600)
    assert tight["value"] > loose["value"] and tight["label"] == "درجة الثقة أنها حملة منسّقة"
    assert any("حروف مخفية" in w for w in tight["why"]) and any("خبر عاجل" in w for w in loose["why"])
    p = E.privacy_name("اسم شخص دون منصب عام")
    assert p["pct"] == 70 and p["kind"] == "confidence"
    ai = E.for_check("ai_local", {"score": 0.91, "model": "det"})
    assert ai["kind"] == "model" and ai["pct"] == 91 and any("ضغط" in w for w in ai["why"])
    multi = E.for_check("ai_detect", {"results": [{"name": "أ", "score": 0.9}, {"name": "ب", "score": 0.3}], "disagree": True})
    assert multi["pct"] == 60 and any("مختلفة" in w for w in multi["why"])
    assert E.for_check("ela", {"ratio": 3}) is None and "عمدًا" in E.no_estimate_why("ela")
    assert E.for_check("exif", {}) is None and E.no_estimate_why("exif") == ""


def test_worthiness_and_harm():
    w = E.worthiness(0.6, ["فيه رقم", "تصريح منسوب"])
    assert w["pct"] == 60 and any("فيه رقم" in x for x in w["why"]) and any("لا تحكم على صحة" in x for x in w["why"])
    lw = E.worthiness(0.5, ["فيه رقم"], {"p": 0.8, "words": ["الأدوية"]}, 0.4)
    assert any("80%" in x for x in lw["why"]) and any("40%" in x for x in lw["why"])
    assert E.harm(0, []) is None and E.harm(0.6, ["صحة"])["label"] == "درجة الخطر المحتمل"


def test_api_batch_carries_confidence_and_learns_from_decisions(admin):
    out = {"label": "مضلل", "evidence": "مؤشر قوي", "reasoning": "س", "items": []}
    ids = [admin.post("/api/engines", json={"name": n, "provider": "fake", "model": "m", "options": {"fake_output": out}}).json()["id"]
           for n in ("أ", "ب")]
    bid = admin.post("/api/engines/runs", json={"task": "classify_verdict", "engine_ids": ids, "mode": "multi",
                                                "input": {"claim": "ادعاء", "text": "نص"}}).json()["batch_id"]
    b = admin.get(f"/api/engines/batches/{bid}").json()
    c = b["confidence"]
    assert c and c["kind"] == "confidence" and c["early"] and 0 < c["pct"] < 100
    assert any("اتفق 2 من 2" in w for w in c["why"])
    r = admin.post(f"/api/engines/batches/{bid}/decision", json={"output": out, "source": "engine"})
    assert r.status_code == 200, r.text
    b2 = admin.get(f"/api/engines/batches/{bid}").json()["confidence"]
    assert any("1 من 1" in w for w in b2["why"]) and b2["value"] >= c["value"]
