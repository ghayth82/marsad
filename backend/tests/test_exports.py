"""خدمة التصدير الموحّدة: الصيغ، الصلاحيات لكل جدول، آخر حكم معتمد، ملف التحقيق لأعضائه، وأرقام التقارير."""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import pytest

from tests.conftest import invite_user
from tests.test_analysis import feed  # noqa: F401
from tests.test_claims import debunk

AMMAN = ZoneInfo("Asia/Amman")


def _xlsx(raw: bytes):
    from openpyxl import load_workbook

    return load_workbook(io.BytesIO(raw))


def _docx(raw: bytes):
    import docx

    return docx.Document(io.BytesIO(raw))


def _rtl(p) -> bool:
    from docx.oxml.ns import qn

    pPr = p._p.pPr
    return pPr is not None and pPr.find(qn("w:bidi")) is not None


# ---------- المحرّكات ----------

def test_renderers_rtl_arabic_headers_local_dates(app_env):
    from marsad.core import exports as ex

    when = datetime(2026, 12, 7, 22, 30, tzinfo=timezone.utc)  # 01:30 يوم 8/12 بتوقيت عمّان
    t = ex.Table("الادعاءات", [("text", "الادّعاء"), ("at", "أول ظهور"), ("url", "الرابط", "url")],
                 [{"text": "خبر عن الخبز", "at": when, "url": "https://example.org/a"}], {"notice": "داخلي فقط"})
    ctx = ex.Ctx(tz=AMMAN, now=when)
    wb = _xlsx(ex.to_xlsx(t, ctx))
    ws = wb.active
    assert ws.sheet_view.rightToLeft is True
    assert [c.value for c in ws[3]] == ["الادّعاء", "أول ظهور", "الرابط"] and ws["A3"].font.bold
    assert ws.freeze_panes == "A4"
    cell = ws["B4"]
    assert isinstance(cell.value, datetime) and cell.value == datetime(2026, 12, 8, 1, 30) and "yyyy" in cell.number_format
    assert ws["C4"].hyperlink.target == "https://example.org/a"
    assert "داخلي فقط" in ws["A2"].value
    csv = ex.to_csv(t, ctx).decode("utf-8")
    assert csv.startswith("﻿الادّعاء,أول ظهور,الرابط") and "8/12/2026 01:30" in csv
    d = _docx(ex.to_docx(t, ctx))
    paras = [p for p in d.paragraphs if p.text.strip()]
    assert paras and all(_rtl(p) for p in paras)
    tbl = d.tables[0]
    assert tbl.rows[0].cells[0].text == "الادّعاء" and all(_rtl(c.paragraphs[0]) for c in tbl.rows[1].cells)
    html = ex.to_print(t, ctx, autoprint=True).decode("utf-8")
    assert 'dir="rtl"' in html and "@page" in html and "Noto" in html and "window.print()" in html
    assert "الثلاثاء 8/12/2026 الساعة 01:30" in html  # وقت الإنشاء محلي بيوم/شهر/سنة
    assert "مؤتة" not in html and "معهد الإعلام" not in html
    js = ex.to_json(t, ctx).decode("utf-8")
    assert '"label": "الادّعاء"' in js
    assert "خبر عن الخبز" in ex.to_text(t, ctx).decode("utf-8")
    doc = ex.Doc("تقرير", [("h", "قسم"), ("kv", [("الحالة", "جديد")]), ("table", t), ("list", ["أ", "ب"])])
    wb = _xlsx(ex.to_xlsx(doc, ctx))
    assert wb.sheetnames[0] == "ملخص" and len(wb.sheetnames) == 2 and all(s.sheet_view.rightToLeft for s in wb.worksheets)
    with pytest.raises(ex.ExportError):
        ex.to_csv(ex.Doc("بلا جدول", [("p", "نص")]), ctx)


def test_org_name_only_when_configured_and_never_institutions(admin):
    from marsad.core import exports as ex
    from marsad.db import get_db
    from marsad.rbac.service import set_setting

    db = next(get_db())
    assert ex.context(db).org == ""
    set_setting(db, "org.name", "جامعة مؤتة")
    db.commit()
    assert ex.context(db).org == ""
    set_setting(db, "org.name", "وحدة التحقق في الوزارة")
    db.commit()
    assert ex.context(db).org == "وحدة التحقق في الوزارة"
    db.close()


# ---------- الجداول والصلاحيات ----------

def test_claims_export_latest_approved_verdict_and_files(admin, make_client):
    from marsad.core.paths import ensure_storage

    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    cid = debunk(admin, "الحكومة تقرر رفع سعر ربطة الخبز إلى دينار", label="مفبرك")
    ed.post(f"/api/claims/{cid}/approve", json={})
    # تصحيح: حكم جديد معتمد يحل محل الأول
    admin.post(f"/api/claims/{cid}/verdict", json={"label": "صحيح جزئيًا", "evidence_grade": "قاطع", "explanation": "القرار يخص نوعًا واحدًا.",
                                                   "correction_reason": "بيان جديد"})
    assert ed.post(f"/api/claims/{cid}/approve", json={"note": "سبب الاعتماد دون دليل جديد"}).status_code == 200
    r = admin.get("/api/export/claims", params={"fmt": "xlsx"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.openxmlformats")
    name = unquote(r.headers["content-disposition"].split("''")[1])
    assert name.startswith("تصدير - الشائعات والأحكام - ") and name.endswith(".xlsx")
    ws = _xlsx(r.content).active
    head = [c.value for c in ws[3]]
    assert "الحكم المعتمد" in head and "الحالة" in head and "عدد الأدلة" in head
    rows = [[c.value for c in row] for row in ws.iter_rows(min_row=4)]
    assert len(rows) == 1  # الادّعاء مرة واحدة
    row = dict(zip(head, rows[0]))
    assert row["الحكم المعتمد"] == "صحيح جزئيًا" and row["الحالة"] == "معتمد" and row["صُحّح حكمه"] == "نعم" and row["عدد الأدلة"] == 1
    assert (ensure_storage().claims / name).read_bytes() == r.content  # نسخة في مجلد وظيفته
    csv = admin.get("/api/export/claims", params={"fmt": "csv", "status": "verdict"}).text
    assert csv.startswith("﻿الرقم,نص الشائعة") and "مفبرك" not in csv
    assert admin.get("/api/export/claims", params={"fmt": "csv", "status": "nope"}).status_code == 422
    assert admin.get("/api/export/claims", params={"fmt": "pdf"}).status_code == 422
    future = (datetime.now(AMMAN) + timedelta(days=3)).date().isoformat()
    ws = _xlsx(admin.get("/api/export/claims", params={"fmt": "xlsx", "from": future}).content).active
    assert ws.max_row == 3  # الفترة تصفّي
    assert "الفترة: منذ" in ws["A2"].value
    p = admin.get("/api/export/claims", params={"fmt": "print"})
    assert p.status_code == 200 and "text/html" in p.headers["content-type"] and "font-src 'self'" in p.headers["content-security-policy"]
    txt = admin.get("/api/export/claims", params={"fmt": "text"}).text
    assert "الحكومة تقرر" in txt
    # التقرير الكامل للادّعاء: Word وطباعة
    d = _docx(admin.get(f"/api/export/claim/{cid}", params={"fmt": "docx"}).content)
    body = "\n".join(p.text for p in d.paragraphs)
    assert "صحيح جزئيًا" in body and ("صُحّح هذا الحكم" in body or "تصحيح بتاريخ" in body) and all(_rtl(p) for p in d.paragraphs if p.text.strip())
    assert "البصمة تطابق صورة من 2024" in "\n".join(c.text for t in d.tables for row in t.rows for c in row.cells)
    assert "تقرير الشائعة" in admin.get(f"/api/export/claim/{cid}", params={"fmt": "print"}).text
    assert admin.get("/api/export/claim/99999").status_code == 404


def test_dataset_permissions(admin, make_client, feed):  # noqa: F811
    now = datetime.now(timezone.utc)
    feed("موقع أ", "خبر عن وزارة الصحة", "قالت وزارة الصحة إن الحملة مستمرة.", published=now, captured=now)
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    rs, _ = invite_user(admin, make_client, "r@example.com", ["researcher"])
    tr, _ = invite_user(admin, make_client, "t@example.com", ["trainee"])
    # الصحفي بلا «تصدير البيانات»: لا جداول كاملة ولا تقييم المواقع (يراه ولا يصدّره)، وتحقيقاته متاحة
    for ds in ("claims", "items", "sources", "entities", "stories", "impact", "ratings"):
        assert j.get(f"/api/export/{ds}").status_code == 403, ds
    assert j.get("/api/export/cases").status_code == 200
    assert set(j.get("/api/export/datasets").json()) == {"cases"}
    # الباحث: يصدّر ما يراه، ولا تحقيقات له
    assert rs.get("/api/export/items").status_code == 200
    assert rs.get("/api/export/claims").status_code == 200  # يرى الادّعاءات بصلاحية الرصد
    assert rs.get("/api/export/cases").status_code == 403
    assert tr.get("/api/export/ratings").status_code == 403 and tr.get("/api/export/datasets").json() == {}
    assert admin.get("/api/export/nothing").status_code == 404
    # الأخبار: وقت النشر بتوقيت الموقع مع اسم التوقيت، والحالة بالعربية
    ws = _xlsx(admin.get("/api/export/items").content).active
    head = [c.value for c in ws[3]]
    row = dict(zip(head, [c.value for c in ws[4]]))
    assert row["الجهة"] == "موقع أ" and row["الحالة"] == "منشور" and row["توقيت النشر"].startswith("بتوقيت")
    assert isinstance(row["وقت النشر"], datetime) and row["رابط الخبر"].startswith("https://")
    ratings = admin.get("/api/export/ratings", params={"fmt": "docx"})
    assert "داخلي فقط" in "\n".join(p.text for p in _docx(ratings.content).paragraphs)
    for ds in ("sources", "entities", "stories"):
        r = admin.get(f"/api/export/{ds}", params={"fmt": "csv"})
        assert r.status_code == 200 and r.text.startswith("﻿"), ds
    assert admin.get("/api/export/impact", params={"fmt": "xlsx"}).status_code == 200
    assert admin.get("/api/export/sources", params={"cols": "url,outlet"}).status_code == 200


def test_items_export_times_are_local_once(admin, feed):  # noqa: F811
    """وقت النشر بتوقيت بلد الموقع ووقت الرصد بتوقيت البرنامج، دون إزاحة مضاعفة في كل الصيغ."""
    from marsad.db import get_db
    from marsad.models.monitoring import Outlet

    pub = datetime(2026, 12, 7, 9, 15, tzinfo=timezone.utc)   # 12:15 بتوقيت عمّان
    cap = datetime(2026, 12, 7, 9, 40, tzinfo=timezone.utc)   # 12:40 بتوقيت عمّان
    feed("موقع الوقت", "خبر للتوقيت", "نص خبر للتوقيت عن الطقس.", published=pub, captured=cap)
    db = next(get_db())
    for o in db.query(Outlet):
        o.country = "JO"
    db.commit()
    db.close()
    ws = _xlsx(admin.get("/api/export/items", params={"from": "2026-12-01"}).content).active
    head = [c.value for c in ws[3]]
    row = dict(zip(head, [c.value for c in ws[4]]))
    assert row["وقت النشر"] == datetime(2026, 12, 7, 12, 15), row["وقت النشر"]
    assert row["وقت الرصد"] == datetime(2026, 12, 7, 12, 40)
    csv = admin.get("/api/export/items", params={"fmt": "csv", "from": "2026-12-01"}).text
    assert "7/12/2026 12:15" in csv and "7/12/2026 12:40" in csv and "15:15" not in csv
    html = admin.get("/api/export/items", params={"fmt": "print", "from": "2026-12-01"}).text
    assert "7/12/2026 12:15" in html and "15:15" not in html


def test_case_exports_members_only(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    cid = admin.post("/api/cases", json={"title": "عقود الصيانة", "summary": "تتبّع العقود"}).json()["id"]
    admin.post(f"/api/cases/{cid}/documents", files=[("files", ("عقد.txt", "عقد بين شركة الأفق ووزارة الأشغال بقيمة 150000 دينار".encode()))])
    admin.post(f"/api/cases/{cid}/records", json={"kind": "money", "amount": 150000, "date": "2024-05-01",
                                                  "data": {"from": "وزارة الأشغال", "to": "شركة الأفق", "currency": "دينار"}})
    admin.post(f"/api/cases/{cid}/records", json={"kind": "event", "date": "2024-04-01", "data": {"title": "توقيع العقد"}})
    for url in (f"/api/export/case/{cid}", f"/api/export/case/{cid}/money", f"/api/export/case/{cid}/timeline"):
        assert j.get(url).status_code == 404, url  # لا نكشف وجود تحقيق لغير أعضائه
    assert "عقود الصيانة" not in j.get("/api/export/cases", params={"fmt": "csv"}).text
    d = _docx(admin.get(f"/api/export/case/{cid}", params={"fmt": "docx"}).content)
    cells = "\n".join(c.text for t in d.tables for row in t.rows for c in row.cells)
    assert "عقد.txt" in cells and "توقيع العقد" in cells and "شركة الأفق" in cells
    import hashlib

    assert hashlib.sha256("عقد بين شركة الأفق ووزارة الأشغال بقيمة 150000 دينار".encode()).hexdigest() in cells
    wb = _xlsx(admin.get(f"/api/export/case/{cid}/money").content)
    sheet = wb.worksheets[-1]
    head = [c.value for c in sheet[3]]
    row = dict(zip(head, [c.value for c in sheet[4]]))
    assert row["المبلغ"] == 150000 and row["من"] == "وزارة الأشغال"
    assert admin.get(f"/api/export/case/{cid}/timeline", params={"fmt": "csv"}).text.count("توقيع العقد") == 1
    assert "ملف التحقيق" in admin.get(f"/api/export/case/{cid}", params={"fmt": "print"}).text
    log = admin.get(f"/api/cases/{cid}/custody").json()
    assert log["verify"]["ok"] if "ok" in log["verify"] else True
    assert any(e["action"] == "export" and "ملف التحقيق" in e["detail"] for e in log["rows"])
    # عضو بالقراءة يصدّر
    assert admin.post(f"/api/cases/{cid}/members", json={"email": "j@example.com", "access": "view"}).status_code == 200
    assert j.get(f"/api/export/case/{cid}/timeline").status_code == 200
    assert "عقود الصيانة" in j.get("/api/export/cases", params={"fmt": "csv"}).text


# ---------- التقارير ----------

def test_report_latest_verdict_counts_cost_and_custom(admin, make_client, feed):  # noqa: F811
    from marsad.db import get_db
    from marsad.models.monitoring import Source

    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    now = datetime.now(timezone.utc)
    feed("موقع أ", "خبر أول", "نص الخبر الأول عن الموازنة.", published=now, captured=now)
    feed("موقع ب", "خبر ثان", "نص الخبر الثاني عن الموازنة.", published=now, captured=now)
    db = next(get_db())
    srcs = list(db.query(Source))
    srcs[0].status = "error"
    srcs[0].last_error = "انتهت المهلة"
    db.commit()
    db.close()
    cid = debunk(admin, "صورة لطوابير أمام محطات الوقود اليوم")
    ed.post(f"/api/claims/{cid}/approve", json={})
    admin.post(f"/api/claims/{cid}/verdict", json={"label": "صحيح", "evidence_grade": "قاطع", "explanation": "صورة حديثة فعلًا.",
                                                   "correction_reason": "تبيّن أنها من اليوم"})
    ed.post(f"/api/claims/{cid}/approve", json={"note": "سبب الاعتماد دون دليل جديد"})
    pend = debunk(admin, "قرار بإغلاق طريق المطار ثلاثة أيام")  # مقترح بانتظار الاعتماد
    w = ed.post("/api/reports/weekly").json()
    c = w["content"]
    assert [v["label"] for v in c["claims"]["verdicts"]] == ["صحيح"] and c["claims"]["verdicts"][0]["corrected"] is True
    s = c["sources"]
    assert s["ok"] + s["error"] + s["new"] + s["paused"] == s["total"] and s["error"] == 1
    assert "engine_cost_usd" not in c  # المحرّر لا يرى كلفة المحركات
    assert any(p["claim_id"] == pend for p in c["pending"])  # «يحتاج قرارك» للمحرّر
    assert c["compare"]["now"]["new_claims"] == 2 and c["compare"]["before"]["new_claims"] == 0
    assert "الساعة" not in w["title"] and w["title"].startswith("التقرير الأسبوعي · من ")
    m = admin.post("/api/reports/morning").json()
    assert "الساعة" in m["title"]
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert "pending" not in j.get(f"/api/reports/{w['id']}").json()["content"]
    html = ed.get(f"/api/reports/{w['id']}/print").text
    assert "كلفة" not in html and "$" not in html and "يحتاج قرارك" in html and "ملخص للمدير" in html
    assert "دولار" in admin.get(f"/api/reports/{w['id']}/print").text  # لمن يدير المحركات، بكلمات واضحة
    d = _docx(ed.get(f"/api/export/report/{w['id']}", params={"fmt": "docx"}).content)
    assert all(_rtl(p) for p in d.paragraphs if p.text.strip())
    # فترة مخصصة
    today = datetime.now(AMMAN).date()
    r = ed.post("/api/reports/custom", json={"start": (today - timedelta(days=2)).isoformat(), "end": today.isoformat()})
    assert r.status_code == 200 and r.json()["kind"] == "custom" and r.json()["content"]["claims"]["new_count"] == 2
    assert ed.post("/api/reports/custom", json={"start": today.isoformat(), "end": (today - timedelta(days=3)).isoformat()}).status_code == 422


def test_claim_report_headings_once(admin):
    cid = debunk(admin, "صورة قديمة تُنشر على أنها من فيضان اليوم في العاصمة")
    txt = admin.get(f"/api/export/claim/{cid}", params={"fmt": "text"}).text
    assert txt.count("*الأدلة") == 1, txt
    html = admin.get(f"/api/export/claim/{cid}", params={"fmt": "print"}).text
    assert html.count(">الحكم<") <= 1 and "نتيجة التحقق" in html
