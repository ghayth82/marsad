"""فحص 24 ديسمبر (الفريق H2a): الادّعاءات والأحكام وقبل النشر والتصدير ومعايير النشر."""

import io
import json
import zipfile
from datetime import datetime, timezone

from tests.conftest import invite_user
from tests.test_analysis import feed  # noqa: F401
from tests.test_claims import debunk


def _approve(admin, make_client, cid):
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    assert ed.post(f"/api/claims/{cid}/approve", json={}).status_code == 200
    return ed


# ---------- 1: النفي الرسمي لا يصير ادّعاءً، والخبر المرتبط يفتح ادّعاءه ----------

def test_official_denial_is_not_auto_claim(admin, feed):  # noqa: F811
    from marsad.db import get_db
    from marsad.models.claims import Claim

    feed("قناة", "الحكومة تنفي رفع أسعار الخبز إلى دينار للربطة", "ما يتم تداوله غير صحيح")
    feed("قناة", "عاجل: رفع سعر ربطة الخبز إلى دينار اعتبارًا من الغد", "ما يتم تداوله")
    db = next(get_db())
    texts = [c.text for c in db.query(Claim).filter(Claim.origin == "auto")]
    db.close()
    assert not any("تنفي" in t for t in texts)
    assert any("رفع سعر" in t for t in texts)


def test_verify_item_already_linked_opens_existing_claim(admin, feed):  # noqa: F811
    iid = feed("موقع", "انقطاع المياه عن عمان ثلاثة أيام", "خبر")
    a = admin.post("/api/claims", json={"text": "انقطاع المياه عن عمان ثلاثة أيام", "item_id": iid}).json()
    b = admin.post("/api/claims", json={"text": "انقطاع المياه عن عمان ثلاثة أيام", "item_id": iid}).json()
    assert b["id"] == a["id"] and b["existing"] is True and "مسجّلة من قبل" in b["message"]


# ---------- 10: لا تكرار من ضغطة مزدوجة ----------

def test_double_submit_one_claim_and_one_case(admin):
    ids = {admin.post("/api/claims", json={"text": "توزيع مكافأة مالية على كل الموظفين الشهر القادم"}).json()["id"] for _ in range(4)}
    assert len(ids) == 1
    cases = {admin.post("/api/cases", json={"title": "تحقيق العطاءات"}).json()["id"] for _ in range(3)}
    assert len(cases) == 1


def test_idempotency_key_replays_same_response(admin):
    h = {"Idempotency-Key": "k-123"}
    r1 = admin.post("/api/claims", json={"text": "إغلاق جسر الملك حسين يوم الجمعة"}, headers=h)
    r2 = admin.post("/api/claims", json={"text": "إغلاق جسر الملك حسين يوم الجمعة"}, headers=h)
    assert r1.json()["id"] == r2.json()["id"] and r2.headers.get("x-marsad-replayed") == "1"


# ---------- 11: المهلة ----------

def test_due_at_bounded(admin):
    cid = admin.post("/api/claims", json={"text": "ارتفاع أسعار الوقود الشهر القادم بنسبة كبيرة"}).json()["id"]
    r = admin.put(f"/api/claims/{cid}/workflow", json={"due_at": "0001-01-01T00:00:00"})
    assert r.status_code == 422 and "2000" in r.json()["detail"]
    r = admin.put(f"/api/claims/{cid}/workflow", json={"due_at": "غدًا"})
    assert r.status_code == 422 and "المهلة" in r.json()["detail"]


# ---------- 5: تنبيهات الأسماء ----------

def test_prepublish_names_no_false_positives():
    from marsad.desk.prepublish import name_candidates

    assert name_candidates("نفى الناطق باسم الحكومة، رفع السعر") == []
    assert name_candidates("ولم يصدر أي قرار بهذا الشأن") == []
    assert name_candidates("نفت الوزارة تعطيل الدوام") == []
    assert name_candidates("قال أحمد خالد إن القرار لم يصدر") == ["أحمد خالد"]
    assert name_candidates("الناطق الرسمي باسم الوزارة أحمد خالد") == ["أحمد خالد"]


def test_prepublish_clitic_in_evidence_matches(admin):
    cid = admin.post("/api/claims", json={"text": "قال الناطق أحمد خالد إن الدوام معطل غدا"}).json()["id"]
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "note", "title": "اتصلنا بالناطق أحمد خالد فأكد الخبر"})
    admin.post(f"/api/claims/{cid}/verdict", json={"label": "صحيح", "evidence_grade": "مؤشر قوي", "explanation": "أكد الناطق القرار هاتفيًا."})
    v = admin.get(f"/api/prepublish/claim/{cid}").json()
    names = [h for i in v["items"] for h in i["hints"] if i["key"] == "names"]
    assert not names


def test_prepublish_two_new_default_items(admin):
    s = admin.get("/api/prepublish/settings").json()
    keys = [i["key"] for i in s["items"]]
    assert "no_private_names" in keys and "truth_first" in keys and "قانون الجرائم الإلكترونية 2023" in json.dumps(s, ensure_ascii=False)
    assert s["disclaimer"] == "قائمة تذكير وليست رأيًا قانونيًا."


# ---------- 9: البحث يصل إلى الأدلة والأحكام ----------

def test_search_reaches_evidence_and_verdicts(admin):
    cid = admin.post("/api/claims", json={"text": "سعر الخبز سيرتفع الأسبوع القادم"}).json()["id"]
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "note", "title": "السعر الرسمي 35 قرشا للكيلو", "note": "صورة الكاميرا Canon"})
    admin.post(f"/api/claims/{cid}/verdict", json={"label": "مفبرك", "evidence_grade": "مؤشر قوي", "explanation": "لا قرار برفع السعر."})
    for q in ("35 قرشا", "Canon", "مفبرك"):
        assert [c["id"] for c in admin.get(f"/api/claims?q={q}").json()] == [cid], q
        g = admin.get(f"/api/search/all?q={q}").json()["groups"]
        hit = next(x for grp in g if grp["key"] == "claims" for x in grp["items"])
        assert hit["id"] == cid and hit["verdict"]["label"] == "مفبرك" and hit["verdict"]["proposed"] is True


# ---------- 19، 20: ClaimReview والتصنيف الفرعي ----------

def test_sublabel_validated_and_exported(admin, make_client):
    cid = admin.post("/api/claims", json={"text": "مقطع لوزير يقول إن الضرائب ستلغى"}).json()["id"]
    r = admin.post(f"/api/claims/{cid}/verdict", json={"label": "صحيح", "sublabel": "ساخر", "evidence_grade": "مؤشر قوي",
                                                       "explanation": "مقطع من برنامج ساخر."})
    assert r.status_code == 422 and "ساخر" in r.json()["detail"]
    assert admin.post(f"/api/claims/{cid}/verdict", json={"label": "مضلل", "sublabel": "مجتزأ / خارج السياق", "evidence_grade": "مؤشر قوي",
                                                          "explanation": "المقطع مقطوع من سياقه."}).status_code == 200
    _approve(admin, make_client, cid)
    c = admin.get(f"/api/claims/{cid}").json()
    assert c["verdict"]["sublabel"] == "مجتزأ / خارج السياق" and c["claimreview"] is None
    assert "رابط المقال" in c["claimreview_status"]["missing"]
    assert admin.put(f"/api/claims/{cid}/published-url", json={"url": "http://127.0.0.1:8000/claims/1"}).status_code == 422
    admin.put("/api/claims/claimreview-author", json={"name": "منصة التحقق", "url": "https://fact.example.org"})
    r = admin.put(f"/api/claims/{cid}/published-url", json={"url": "https://fact.example.org/a/1"}).json()
    cr = r["claimreview"]
    assert cr["url"] == "https://fact.example.org/a/1" and cr["author"] == {"@type": "Organization", "name": "منصة التحقق",
                                                                           "url": "https://fact.example.org"}
    assert cr["reviewRating"]["alternateName"] == "مجتزأ / خارج السياق" and cr["reviewRating"]["ratingValue"] == 2
    assert cr["datePublished"]
    missing = admin.get("/api/claims/export/claimreview/missing").json()
    assert missing["count"] == 0
    assert admin.put("/api/claims/claimreview-author", json={"name": "جامعة مؤتة"}).status_code == 422
    g = admin.get("/api/claims/glossary").json()
    assert {x["term"] for x in g["glossary"]} >= {"صحيح", "مفبرك", "ساخر", "خرافة"} and all(x["example"] for x in g["glossary"])


# ---------- 23: إشعار التصحيح ----------

def test_correction_notice_in_report_and_card(admin, make_client):
    cid = debunk(admin, "صورة لازدحام على جسر عبدون اليوم صباحا")
    ed = _approve(admin, make_client, cid)
    admin.post(f"/api/claims/{cid}/verdict", json={"label": "مضلل", "evidence_grade": "قاطع", "explanation": "الصورة حقيقية لكنها قديمة.",
                                                   "correction_reason": "ظهر أصل الصورة"})
    assert ed.post(f"/api/claims/{cid}/approve", json={"note": "سبب الاعتماد دون دليل جديد"}).status_code == 200
    line = admin.get(f"/api/claims/{cid}").json()["correction"]["line"]
    assert line.startswith("تصحيح بتاريخ") and "كان الحكم «مفبرك» وصار «مضلل»" in line
    assert line in admin.get(f"/api/export/claim/{cid}?fmt=text").text
    assert admin.get(f"/api/claims/{cid}/card").json()["correction"] == line
    assert line in admin.get(f"/api/claims/{cid}/share-text").text
    from datetime import timedelta

    from marsad.db import get_db, utcnow
    from marsad.observatory import bulletin

    db = next(get_db())
    secs, _ = bulletin.build(db, utcnow() - timedelta(days=7), utcnow() + timedelta(hours=1))
    db.close()
    assert line in next(x["body"] for x in secs if x["key"] == "verdicts")


# ---------- 3، 4، 16: تقرير Word ----------

def test_claim_report_docx_alignment_widths_and_accountability(admin, make_client):
    import docx
    from docx.oxml.ns import qn

    cid = debunk(admin, "قرار بإغلاق المدارس الحكومية أسبوعا كاملا")
    _approve(admin, make_client, cid)
    admin.put(f"/api/claims/{cid}/standards", json={"why": "انتشر في عشرين صفحة", "contact_date": "2026-12-20",
                                                    "contact_channel": "phone", "contact_result": "no_reply"})
    r = admin.get(f"/api/export/claim/{cid}?fmt=docx")
    d = docx.Document(io.BytesIO(r.content))
    for p in d.paragraphs:
        jc = p._p.pPr.find(qn("w:jc")) if p._p.pPr is not None else None
        assert jc is None or jc.get(qn("w:val")) != "right"
    t = d.tables[0]
    heads = [c.text for c in t.rows[0].cells]
    assert "قاطع" not in heads and "الدرجة" in heads
    assert t.rows[1].cells[heads.index("الدرجة")].text == "قاطع"
    widths = [int(g.get(qn("w:w"))) for g in t._tbl.tblGrid.findall(qn("w:gridCol"))]
    assert widths[heads.index("الدليل")] > 3 * widths[heads.index("#")]
    text = "\n".join(p.text for p in d.paragraphs)
    for s in ("المساءلة", "اقترح الحكم", "اعتمد الحكم", "لماذا اخترنا هذه الشائعة", "انتشر في عشرين صفحة", "لم يردّ", "أزمنة الاستجابة"):
        assert s in text, s
    html = admin.get(f"/api/export/claim/{cid}?fmt=print").text
    assert 'class="fixed"' in html and "<colgroup>" in html


def test_claims_excel_has_how_governorate_topic_approver(admin, make_client):
    import openpyxl

    cid = debunk(admin, "انقطاع الكهرباء في إربد يومين")
    _approve(admin, make_client, cid)
    wb = openpyxl.load_workbook(io.BytesIO(admin.get("/api/export/claims?fmt=xlsx").content))
    heads = [c.value for row in wb.active.iter_rows(max_row=8) for c in row if c.value]
    for h in ("كيف تحققنا", "المحافظة", "الموضوع", "اعتمده"):
        assert h in heads, h
    assert admin.get("/api/export/response?fmt=xlsx").status_code == 200


# ---------- 21، 25، 26، 27، 22 ----------

def test_ifcn_statement_bundle_and_desk(admin, make_client):
    cid = debunk(admin, "توزيع قسائم وقود مجانية على كل الأسر")
    desk = admin.get("/api/claims/approval-desk").json()
    row = next(r for r in desk["rows"] if r["id"] == cid)
    assert row["evidence"]["count"] == 1 and row["proposals"][0]["label"] == "مفبرك" and row["prepublish"]["total"] < 11  # البنود التي تنطبق وحدها (r2 P2-5)
    _approve(admin, make_client, cid)
    c = admin.get(f"/api/claims/{cid}").json()
    assert c["why_prefill"] and c["response_times"]["verdict"]
    r = admin.put(f"/api/claims/{cid}/standards", json={"contact_date": "1900-01-01"})
    assert r.status_code == 422
    s = admin.post(f"/api/claims/{cid}/statement/draft", json={}).json()
    assert s["text"].startswith("بيان توضيحي") and not s["approved"]
    assert admin.put(f"/api/claims/{cid}/statement", json={"text": s["text"] + "\nنص إضافي.", "approve": True}).json()["approved"]
    assert admin.get(f"/api/claims/{cid}/statement/export?fmt=docx").status_code == 200
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    r = admin.post(f"/api/claims/{cid}/bundle", files={"square": ("s.png", png, "image/png"), "story": ("t.png", png, "image/png")},
                   data={"link": "https://fact.example.org/1"})
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    # البطاقتان ونص المشاركة والنص البديل و«كيف تحققنا للنشر» (لا التقرير الداخلي، r2 B11)
    assert len(names) == 5 and any(n.startswith("كيف تحققنا للنشر") and n.endswith(".docx") for n in names) and sum(n.endswith(".png") for n in names) == 2
    assert "ClaimReview" in __import__("urllib.parse").parse.unquote(r.headers["x-marsad-note"])


def test_transparency_page_exports_without_ratings(admin):
    r = admin.put("/api/transparency", json={"funding": "تمويل ذاتي من اشتراكات الأعضاء", "contact": "fact@example.org"})
    assert r.status_code == 200
    assert admin.put("/api/transparency", json={"ownership": "معهد الإعلام الأردني"}).status_code == 422
    html = admin.get("/api/transparency/export?fmt=html").text
    assert "تمويل ذاتي" in html and "تعريف الأحكام" in html and "مفبرك" in html and "window.print" not in html
    assert admin.get("/api/transparency/export?fmt=docx").status_code == 200


def test_approval_desk_needs_approver(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.get("/api/claims/approval-desk").status_code == 403


def test_naive_dt_helpers():
    from marsad.claims.standards import hours_text

    assert hours_text(None) == "—" and "ساعات" in hours_text(5) and "أيام" in hours_text(24 * 5)
    assert datetime.now(timezone.utc)


def test_link_evidence_grade_validated(admin):
    cid = admin.post("/api/claims", json={"text": "رفع رسوم المدارس الخاصة للعام القادم"}).json()["id"]
    r = admin.post("/api/snapshots", json={"url": "https://example.org/x", "claim_id": cid, "grade": "أكيد", "note": "بيان"})
    assert r.status_code == 422 and "درجة" in r.json()["detail"]
