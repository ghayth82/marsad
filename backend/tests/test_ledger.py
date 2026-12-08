"""جداول الحركات كما يكتبها الناس: التواريخ والمبالغ والعملات، تقرير الصفوف، التكرار، الأعضاء، وسلسلة الحفظ بلغة بسيطة."""

import pytest

from marsad.cases import ledger
from tests.conftest import invite_user
from tests.test_cases import new_case, upload


@pytest.mark.parametrize("raw,iso,prec", [
    ("2026/03/15", "2026-03-15", "day"),
    ("15-04-2026", "2026-04-15", "day"),
    ("15/4/2026", "2026-04-15", "day"),
    ("4/15/2026", "2026-04-15", "day"),
    ("2026-03-15", "2026-03-15", "day"),
    ("2026-03-15T10:30:00", "2026-03-15", "day"),
    (46096, "2026-03-15", "day"),
    ("46096", "2026-03-15", "day"),
    ("١٥/٤/٢٠٢٦", "2026-04-15", "day"),
    ("15 كانون الثاني 2026", "2026-01-15", "day"),
    ("3 تشرين الأول 2026", "2026-10-03", "day"),
    ("1 آب 2026", "2026-08-01", "day"),
    ("3 يناير 2026", "2026-01-03", "day"),
    ("15 أيار، 2026", "2026-05-15", "day"),
    ("حزيران 2026", "2026-06-01", "month"),
    ("يونيو ٢٠٢٦", "2026-06-01", "month"),
    ("كانون الأول 2025", "2025-12-01", "month"),
    ("2026-07", "2026-07-01", "month"),
    ("غير معروف", None, None),
    ("", None, None),
    ("31/2/2026", None, None),
])
def test_parse_date(raw, iso, prec):
    assert ledger.parse_date(raw) == (iso, prec)


@pytest.mark.parametrize("raw,amount,code", [
    ("1,234.50", 1234.5, ""),
    ("1.234,50", 1234.5, ""),
    ("1.234.567", 1234567, ""),
    ("12,5", 12.5, ""),
    ("١٬٢٣٤٫٥", 1234.5, ""),
    ("١٢٠٠٠ دينار أردني", 12000, "JOD"),
    ("5,000 دينار", 5000, "JOD"),
    ("300 د.أ", 300, "JOD"),
    ("JOD 300", 300, "JOD"),
    ("$1,200", 1200, "USD"),
    ("2.4 مليون دينار", 2_400_000, "JOD"),
    ("5.000", 5, ""),  # الدينار بالفلوس: نقطة واحدة كسر عشري
    ("(500)", -500, ""),
    (2500, 2500, ""),
    ("abc", None, ""),
])
def test_parse_amount(raw, amount, code):
    assert ledger.parse_amount(raw) == (amount if amount is None else float(amount), code)


@pytest.mark.parametrize("raw,code,label", [
    ("دينار", "JOD", "د.أ"), ("JOD", "JOD", "د.أ"), ("د.أ", "JOD", "د.أ"), ("دينار أردني", "JOD", "د.أ"),
    ("USD", "USD", "دولار"), ("$", "USD", "دولار"), ("دولار أمريكي", "USD", "دولار"), ("€", "EUR", "يورو"),
    ("ريال سعودي", "SAR", "ر.س"), ("عملة غريبة", "", "عملة غريبة"),
])
def test_currency(raw, code, label):
    assert ledger.currency(raw) == (code, label)


def test_date_label():
    assert ledger.date_label("2026-06-01", "month") == "حزيران 2026"
    assert ledger.date_label("2026-03-15") == "15/3/2026"


LEDGER = ("التاريخ,الجهة,المستفيد,المبلغ,العملة,البيان\n"
          "2026/03/15,وزارة الأشغال العامة,شركة الأفق للمقاولات,\"١٬٢٠٠٬٠٠٠\",دينار أردني,دفعة أولى\n"
          "15-04-2026,شركة الأفق للمقاولات,شركة النخيل للتجارة,150000,JOD,عمولة\n"
          "حزيران 2026,شركة النخيل للتجارة,سامي الحسن,$20000,,استشارة\n"
          "46096,شركة الأفق للمقاولات,سامي الحسن,٢٥٠٠٫٥,د.أ,هدية\n"
          ",,,,,\n"
          "قريبًا,شركة الأفق,شركة النخيل,كثير,دينار,غير واضح\n"
          "15/4/2026,شركة الأفق للمقاولات,بلدية الكرك,غير معروف,دينار,مبلغ لم يُكتب\n")


def test_ledger_upload_report_duplicates_and_currency(admin):
    cid = new_case(admin, "تحويلات")
    upload(admin, cid, [("حركات.csv", LEDGER.encode())])
    doc = admin.get(f"/api/cases/{cid}/documents/1").json()
    rep = doc["table_report"]
    assert rep["rows"] == 6 and rep["used"] == 5
    bad = [s for s in rep["skipped"] if not s.get("partial")]
    assert len(bad) == 1 and bad[0]["row"] == 7 and "غير مفهوم" in bad[0]["reason"]
    partial = [s for s in rep["skipped"] if s.get("partial")]
    assert partial and partial[0]["row"] == 8 and "المبلغ" in partial[0]["reason"]
    money = admin.get(f"/api/cases/{cid}/money").json()
    flows = {(f["from"], f["to"]): f for f in money["flows"]}
    assert flows[("وزارة الأشغال العامة", "شركة الأفق للمقاولات")]["total"] == 1_200_000
    assert flows[("وزارة الأشغال العامة", "شركة الأفق للمقاولات")]["currency"] == "د.أ"
    assert flows[("شركة النخيل للتجارة", "سامي الحسن")]["currency"] == "دولار"
    assert flows[("شركة الأفق للمقاولات", "سامي الحسن")]["total"] == 2500.5
    ev = {e["date"]: e for e in admin.get(f"/api/cases/{cid}/records?kind=event").json()}
    assert ev["2026-06-01"]["date_label"] == "حزيران 2026" and ev["2026-06-01"]["precision"] == "month"
    assert "2026-03-15" in ev and "2026-04-15" in ev
    # الجدول نفسه بعد تعديل بسيط (ملف مختلف): الصفوف المرفوعة من قبل لا تتكرر
    upload(admin, cid, [("حركات-2.csv", (LEDGER + "1/5/2026,بلدية الكرك,شركة النخيل للتجارة,900,دينار,جديد\n").encode())])
    rep2 = admin.get(f"/api/cases/{cid}/documents/2").json()["table_report"]
    assert rep2["duplicates"] >= 4
    money2 = admin.get(f"/api/cases/{cid}/money").json()
    assert len(money2["rows"]) == len(money["rows"]) + 1
    # الملف نفسه مرة ثانية: تحذير ولا وثيقة جديدة
    r = admin.post(f"/api/cases/{cid}/documents", files=[("files", ("حركات.csv", LEDGER.encode()))]).json()
    assert not r["added"] and "موجودة" in r["errors"][0]["error"]
    # القصة: «دينار» في الجملة لا «د.أ»، والشهر وحده باسمه
    d = admin.post(f"/api/cases/{cid}/drafts", json={}).json()
    assert "مبلغ 1,200,000 دينار إلى شركة الأفق للمقاولات" in d["body"] and "في حزيران 2026" in d["body"]


def test_manual_money_accepts_arabic_digits(admin):
    cid = new_case(admin)
    r = admin.post(f"/api/cases/{cid}/records", json={"kind": "money", "amount": "١٢٬٥٠٠٫٧٥",
                                                       "data": {"from": "أ", "to": "ب", "currency": "دينار"}})
    assert r.status_code == 200 and r.json()["amount"] == 12500.75 and r.json()["currency"] == "د.أ"
    r = admin.post(f"/api/cases/{cid}/records", json={"kind": "money", "amount": "كثير", "data": {"from": "أ", "to": "ب"}})
    assert r.status_code == 422 and "غير مفهوم" in r.json()["detail"]


def test_members_need_case_permission_and_custody_is_plain(admin, make_client):
    cid = new_case(admin)
    admin.post("/api/admin/roles", json={"key": "viewer", "name_ar": "يقرأ فقط", "permissions": ["monitor.view"]})
    _, vid = invite_user(admin, make_client, "v@example.com", ["viewer"])
    j, jid = invite_user(admin, make_client, "j@example.com", ["journalist"])
    ppl = admin.get(f"/api/cases/{cid}/people").json()
    assert [p["id"] for p in ppl["people"]] == [jid] and ppl["access"]["view"] == "اطلاع"
    r = admin.post(f"/api/cases/{cid}/members", json={"user_id": vid, "access": "view"})
    assert r.status_code == 422 and "صلاحية التحقيقات" in r.json()["detail"]
    assert admin.post(f"/api/cases/{cid}/members", json={"user_id": jid, "access": "view"}).status_code == 200
    m = {x["user_id"]: x for x in admin.get(f"/api/cases/{cid}").json()["members"]}
    assert m[jid]["access_ar"] == "اطلاع"
    upload(admin, cid, [("حركات.csv", LEDGER.encode())])
    j.get(f"/api/cases/{cid}/documents/1")
    texts = [r["text"] for r in admin.get(f"/api/cases/{cid}/custody").json()["rows"]]
    assert any("رفع غيث ملف نصي أو جدول CSV (وثيقة 1)" == t for t in texts)
    assert any(t.startswith("اطّلع j على وثيقة 1") for t in texts)
    assert any("صلاحية «اطلاع»" in t and "j" in t for t in texts)
    info = admin.get("/api/cases-info").json()
    assert info == {"encrypt_files": False, "can_change": True}


def test_case_titles_do_not_leak_in_global_search(admin, make_client):
    new_case(admin, "عقود سرية للصيانة")
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    r = j.get("/api/search/all", params={"q": "عقود سرية"}).json()
    assert "عقود سرية للصيانة" not in str(r)
    assert "عقود سرية للصيانة" in str(admin.get("/api/search/all", params={"q": "عقود سرية"}).json())


def test_table_transfers_are_confirmed_links(admin):
    cid = new_case(admin)
    upload(admin, cid, [("حركات.csv", LEDGER.encode())])
    g = admin.get(f"/api/cases/{cid}/graph").json()
    money_edges = [e for e in g["edges"] if e["relation"] == "تحويل مالي"]
    assert money_edges and all(e["status"] == "confirmed" for e in money_edges)
