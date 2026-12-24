"""الفريق ز3: دفتر المصادر البشرية، طلبات المعلومات، قائمة «قبل النشر»، الترجمة."""

from __future__ import annotations

import io
from datetime import timedelta

from tests.conftest import invite_user
from tests.test_engines import add_engine


def _db():
    from marsad.db import get_db

    return next(get_db())


def _item(title="Fuel queues in Amman", text="The minister said 45 stations were closed on Monday. The government denied it."):
    from marsad.models.monitoring import Item, Outlet, Source

    db = _db()
    import uuid

    o = Outlet(name="Foreign Wire")
    db.add(o)
    db.flush()
    s = Source(outlet_id=o.id, url=f"https://fw.example/{uuid.uuid4().hex}/rss", kind="rss")
    db.add(s)
    db.flush()
    it = Item(source_id=s.id, outlet_id=o.id, url="https://fw.example/a", title=title, text=text)
    db.add(it)
    db.commit()
    iid = it.id
    db.close()
    return iid


# ---------- دفتر المصادر ----------

def test_contacts_private_encrypted_shared_by_name_and_not_in_global_search(admin, make_client):
    j1, u1 = invite_user(admin, make_client, "j1@example.com", ["journalist"])
    j2, u2 = invite_user(admin, make_client, "j2@example.com", ["journalist"])
    r = j1.post("/api/contacts", json={"name": "سامر الخطيب", "title": "مهندس", "org": "وزارة المياه", "field": "مياه",
                                       "methods": [{"kind": "mobile", "value": "0790000000"}], "reliability": 4,
                                       "reliability_reason": "دقيق في ثلاث قصص سابقة", "notes": "يفضّل واتساب"})
    assert r.status_code == 200, r.text
    cid = r.json()["id"]
    assert r.json()["reliability_ar"] == "جيدة"
    # مشفّر في القاعدة: لا يظهر الاسم ولا الرقم نصًا
    db = _db()
    from marsad.models.desk import Contact

    raw = db.get(Contact, cid).data_enc
    db.close()
    assert "سامر" not in raw and "0790000000" not in raw
    # خاص: الزميل والمدير لا يريانه
    assert j2.get("/api/contacts").json()["contacts"] == []
    assert j2.get(f"/api/contacts/{cid}").status_code == 404
    assert admin.get("/api/contacts").json()["contacts"] == []
    # لا يظهر في البحث العام لأحد، ولا لصاحبه
    for c in (j1, j2, admin):
        body = c.get("/api/search/all", params={"q": "سامر الخطيب"}).json()
        assert body["total"] == 0 and "0790000000" not in str(body["groups"])
    # البحث داخل الدفتر
    assert len(j1.get("/api/contacts", params={"q": "المياه"}).json()["contacts"]) == 1
    assert j1.get("/api/contacts", params={"q": "صحة"}).json()["contacts"] == []
    assert j1.get("/api/contacts", params={"min_reliability": 5}).json()["contacts"] == []
    # مشاركة باسم الزميل: يراه ولا يعدّله
    assert u2 in [x["id"] for x in j1.get("/api/contacts/colleagues").json()]
    assert j1.put(f"/api/contacts/{cid}/share", json={"user_ids": [u2]}).status_code == 200
    seen = j2.get("/api/contacts").json()["contacts"]
    assert len(seen) == 1 and seen[0]["mine"] is False and seen[0]["shared_with"] == []
    assert j2.put(f"/api/contacts/{cid}", json={"name": "x"}).status_code == 403
    assert j2.delete(f"/api/contacts/{cid}").status_code == 403
    # الزميل يسجّل تواصلًا
    r = j2.post(f"/api/contacts/{cid}/log", json={"method": "call", "note": "أكد الرقم"})
    assert r.status_code == 200 and r.json()["log"][0]["note"] == "أكد الرقم"
    assert r.json()["last_contacted_at"]
    # إلغاء المشاركة
    j1.put(f"/api/contacts/{cid}/share", json={"user_ids": []})
    assert j2.get(f"/api/contacts/{cid}").status_code == 404
    # التدقيق لا يحمل الاسم
    log = admin.get("/api/admin/audit").text
    assert "سامر" not in log
    _ = u1


def test_contacts_validation_links_and_claim_panel(admin, make_client):
    j1, _ = invite_user(admin, make_client, "j1@example.com", ["journalist"])
    assert j1.post("/api/contacts", json={"name": " "}).status_code == 422
    assert j1.post("/api/contacts", json={"name": "س", "reliability": 9}).status_code == 422
    cid = j1.post("/api/contacts", json={"name": "ليلى حداد", "reliability": 5}).json()["id"]
    claim = j1.post("/api/claims", json={"text": "انقطاع المياه عن عمان ثلاثة أيام"}).json()["id"]
    r = j1.post(f"/api/contacts/{cid}/links", json={"kind": "claim", "target_id": claim, "note": "نفت الخبر"})
    assert r.status_code == 200 and r.json()["links"][0]["path"] == f"/claims/{claim}"
    assert j1.post(f"/api/contacts/{cid}/links", json={"kind": "claim", "target_id": 99999}).status_code == 404
    assert j1.post(f"/api/contacts/{cid}/links", json={"kind": "x", "target_id": 1}).status_code == 422
    panel = j1.get(f"/api/claims/{claim}/contacts").json()
    assert panel[0]["name"] == "ليلى حداد" and panel[0]["note"] == "نفت الخبر"
    # زميل لا يرى أن مصدرًا خاصًا استُشير
    j2, _ = invite_user(admin, make_client, "j2@example.com", ["journalist"])
    assert j2.get(f"/api/claims/{claim}/contacts").json() == []
    lid = r.json()["links"][0]["id"]
    assert j1.delete(f"/api/contacts/{cid}/links/{lid}").json()["links"] == []
    # الباحث لا يملك دفترًا
    rs, _ = invite_user(admin, make_client, "r@example.com", ["researcher"])
    assert rs.get("/api/contacts").status_code == 403


def test_contacts_import_csv_xlsx_vcard_and_export(admin, make_client):
    j1, _ = invite_user(admin, make_client, "j1@example.com", ["journalist"])
    j1.post("/api/contacts", json={"name": "أحمد سالم"})
    csv = "الاسم;الصفة;الجهة;الجوال;الموثوقية\nأحمد سالم;محامٍ;نقابة;079;3\nهند علي;طبيبة;مستشفى;078;7\n;;;;\nرامي;;;;\n".encode("cp1256")
    pv = j1.post("/api/contacts/import", files={"file": ("c.csv", csv, "text/csv")}).json()
    assert pv["ok"] == 2 and pv["errors"] == 1
    assert pv["rows"][0]["duplicate"] and "1 إلى 5" in pv["rows"][1]["error"]
    done = j1.post("/api/contacts/import", files={"file": ("c.csv", csv, "text/csv")}, data={"commit": "true"}).json()
    assert done["added"] == 1  # المكرر يُتخطى، والخاطئ لا يُضاف
    from openpyxl import Workbook

    wb = Workbook()
    wb.active.append(["Name", "Organization", "Email"])
    wb.active.append(["Sara Odeh", "UNICEF", "sara@example.org"])
    buf = io.BytesIO()
    wb.save(buf)
    assert j1.post("/api/contacts/import", files={"file": ("c.xlsx", buf.getvalue(), "application/octet-stream")},
                   data={"commit": "true"}).json()["added"] == 1
    vcf = "BEGIN:VCARD\r\nVERSION:3.0\r\nFN:منى يوسف\r\nORG:جامعة;قسم الإعلام\r\nTEL;TYPE=CELL:0777\r\nEND:VCARD\r\n".encode()
    assert j1.post("/api/contacts/import", files={"file": ("a.vcf", vcf, "text/vcard")}, data={"commit": "true"}).json()["added"] == 1
    bad = j1.post("/api/contacts/import", files={"file": ("x.csv", "a,b\n1,2\n".encode(), "text/csv")})
    assert bad.status_code == 422 and "الاسم" in bad.json()["detail"]
    names = {c["name"] for c in j1.get("/api/contacts").json()["contacts"]}
    assert names == {"أحمد سالم", "رامي", "Sara Odeh", "منى يوسف"}
    sara = next(c for c in j1.get("/api/contacts").json()["contacts"] if c["name"] == "Sara Odeh")
    assert sara["methods"][0] == {"kind": "email", "value": "sara@example.org", "label": ""}
    x = j1.get("/api/contacts/export", params={"fmt": "xlsx"})
    assert x.status_code == 200 and x.content[:2] == b"PK"
    v = j1.get("/api/contacts/export", params={"fmt": "vcf"})
    assert "BEGIN:VCARD" in v.text and "منى يوسف" in v.text
    # لا نسخة من الدفتر في مجلدات البرنامج
    from marsad.core.paths import ensure_storage

    root = ensure_storage().root
    assert not [p for p in root.rglob("*") if "دفتر المصادر" in p.name or "جهات الاتصال" in p.name]


# ---------- طلبات المعلومات ----------

def test_foi_lifecycle_deadline_reminders_attachments_and_report(admin, make_client):
    from marsad.db import utcnow

    j1, u1 = invite_user(admin, make_client, "j1@example.com", ["journalist"])
    j2, _ = invite_user(admin, make_client, "j2@example.com", ["journalist"])
    today = utcnow().date()
    r = j1.post("/api/foi", json={"authority": "وزارة الصحة", "subject": "عقود شراء اللقاحات 2025",
                                  "submitted_at": (today - timedelta(days=27)).isoformat()})
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["deadline_days"] == 30 and v["status"] == "submitted" and v["days_left"] in (2, 3)
    rid = v["id"]
    assert j1.post("/api/foi", json={"authority": "", "subject": "x"}).status_code == 422
    assert j1.post("/api/foi", json={"authority": "x", "subject": "y", "deadline_days": 0}).status_code == 422
    assert j1.post("/api/foi", json={"authority": "x", "subject": "y",
                                     "submitted_at": (today + timedelta(days=3)).isoformat()}).status_code == 422
    late = j1.post("/api/foi", json={"authority": "أمانة عمّان", "subject": "رخص الأبنية", "deadline_days": 10,
                                     "submitted_at": (today - timedelta(days=12)).isoformat()}).json()
    assert late["status"] == "late" and late["overdue"]
    # خاص بصاحبه ما لم يُشارك
    assert j2.get("/api/foi").json()["requests"] == []
    # التذكير اليومي: قبل الموعد، وعند التأخر، مرة واحدة
    from marsad.desk.foi import reminders

    db = _db()
    assert reminders(db) == {"soon": 1, "late": 1}
    db.commit()
    assert reminders(db) == {"soon": 0, "late": 0}
    db.commit()
    db.close()
    notes = j1.get("/api/me/notifications").json()["items"]
    texts = " ".join(n["text"] for n in notes)
    assert "تقترب مهلة" in texts and "تأخرت «أمانة عمّان»" in texts
    assert all("/foi" in (n["link"] or "") for n in notes if "طلب المعلومات" in n["text"])
    assert "تقترب مهلة" not in " ".join(n["text"] for n in j2.get("/api/me/notifications").json()["items"])
    # تمديد المهلة يعيد الطلب المتأخر إلى الانتظار
    up = j1.put(f"/api/foi/{late['id']}", json={"authority": "أمانة عمّان", "subject": "رخص الأبنية", "deadline_days": 45,
                                                "submitted_at": (today - timedelta(days=12)).isoformat()}).json()
    assert up["status"] == "waiting" and not up["overdue"]
    # الرد والمرفق
    assert j1.post(f"/api/foi/{rid}/status", json={"status": "late"}).status_code == 422
    r = j1.post(f"/api/foi/{rid}/status", json={"status": "partial", "reply_text": "أُرسل جزء من العقود"}).json()
    assert r["status_ar"] == "رُدّ جزئيًا" and r["replied_at"] and r["days_left"] is None
    a = j1.post(f"/api/foi/{rid}/attachments", files={"file": ("رد الوزارة.pdf", b"%PDF-1.4 test", "application/pdf")}).json()
    assert a["attachments"][0]["name"] == "رد الوزارة.pdf"
    from marsad.core.paths import ensure_storage

    saved = list((ensure_storage().root / "طلبات المعلومات").rglob("*.pdf"))
    assert saved and saved[0].name.startswith("رد - ")
    dl = j1.get(f"/api/foi/{rid}/attachments/0")
    assert dl.status_code == 200 and dl.content == b"%PDF-1.4 test"
    assert j2.get(f"/api/foi/{rid}/attachments/0").status_code == 404
    # التقرير
    x = j1.get("/api/foi/export", params={"fmt": "xlsx"})
    assert x.status_code == 200 and x.content[:2] == b"PK"
    assert "وزارة الصحة" in j1.get("/api/foi/export", params={"fmt": "text"}).text
    # المشاركة مع الفريق
    j1.put(f"/api/foi/{rid}", json={"authority": "وزارة الصحة", "subject": "عقود شراء اللقاحات 2025", "shared": True})
    assert [x["id"] for x in j2.get("/api/foi").json()["requests"]] == [rid]
    assert j2.delete(f"/api/foi/{rid}").status_code == 403
    _ = u1


# ---------- قبل النشر ----------

def test_prepublish_claim_hints_complete_override_and_stale(admin, make_client):
    from marsad.models.analysis import Entity

    db = _db()
    db.add(Entity(name="خالد المومني", norm="خالد المومني", kind="person"))
    db.commit()
    db.close()
    cid = admin.post("/api/claims", json={"text": "خالد المومني قال إن 45 محطة أُغلقت وإن طفلًا أصيب"}).json()["id"]
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "note", "title": "بيان الوزارة", "note": "أغلقت 12 محطة فقط"})
    v = admin.get(f"/api/prepublish/claim/{cid}").json()
    assert v["disclaimer"] == "قائمة تذكير وليست رأيًا قانونيًا."
    assert v["mode"] == "confirm" and not v["ready"]
    by = {i["key"]: i for i in v["items"]}
    assert len(v["items"]) == 11  # ومعها «لا تسمِّ ناشرًا فردًا» و«الحقيقة أولًا في العنوان»
    assert "45" in by["numbers"]["hints"][0]["text"] and "12" not in by["numbers"]["hints"][0]["values"]
    assert by["names"]["hints"][0]["values"] == ["خالد المومني"]
    assert by["minors"]["hints"]
    # الإكمال يحتاج كل البنود
    r = admin.post(f"/api/prepublish/claim/{cid}/complete")
    assert r.status_code == 422 and "تجاوز مع سبب" in r.json()["detail"]
    for i in v["items"]:
        admin.post(f"/api/prepublish/claim/{cid}/tick", json={"key": i["key"], "done": True})
    v = admin.post(f"/api/prepublish/claim/{cid}/complete").json()
    assert v["ready"] and v["outcome"] == "completed" and v["items"][0]["by"] == "غيث"
    # تعديل النص يعيدها للمراجعة
    c = admin.get(f"/api/claims/{cid}").json()
    admin.put(f"/api/claims/{cid}", json={"text": c["text"] + " اليوم", "speaker": "", "base": {"text": c["text"], "speaker": c.get("speaker", "")}})
    v = admin.get(f"/api/prepublish/claim/{cid}").json()
    assert v["stale"] and not v["ready"]
    assert admin.post(f"/api/prepublish/claim/{cid}/override", json={"reason": "عا"}).status_code == 422
    v = admin.post(f"/api/prepublish/claim/{cid}/override", json={"reason": "خبر عاجل، راجعه المحرر شفهيًا"}).json()
    assert v["ready"] and v["outcome"] == "override" and v["reason"].startswith("خبر عاجل")
    assert any("تجاوز" in h["what"] for h in v["history"])
    # الباحث لا يصل
    rs, _ = invite_user(admin, make_client, "r@example.com", ["researcher"])
    assert rs.get(f"/api/prepublish/claim/{cid}").status_code == 403
    # المدير يعدّل البنود والوضع
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.put("/api/prepublish/settings", json={"items": [{"label": "x"}], "mode": "warn"}).status_code == 403
    assert admin.put("/api/prepublish/settings", json={"items": [], "mode": "warn"}).status_code == 422
    s = admin.put("/api/prepublish/settings", json={"items": [{"key": "privacy", "label": "الخصوصية", "hint": ""},
                                                             {"label": "موافقة رئيس التحرير"}], "mode": "warn"}).json()
    assert [i["key"] for i in s["items"]] == ["privacy", "item2"] and s["mode"] == "warn"
    cid2 = admin.post("/api/claims", json={"text": "ادّعاء آخر للفحص بلا أرقام"}).json()["id"]
    assert admin.get(f"/api/prepublish/claim/{cid2}").json()["ready"] is True  # وضع التنبيه فقط
    assert len(admin.post("/api/prepublish/settings/reset").json()["items"]) == 11


def test_prepublish_on_draft_respects_case_membership(admin, make_client):
    cid = admin.post("/api/cases", json={"title": "عقود الصيانة", "summary": "تتبّع"}).json()["id"]
    d = admin.post(f"/api/cases/{cid}/drafts", json={"title": "عقود", "body": "أحيلت 7 عقود بقيمة 250000 دينار دون مناقصة."}).json()
    v = admin.get(f"/api/prepublish/draft/{d['id']}").json()
    nums = next(i for i in v["items"] if i["key"] == "numbers")["hints"][0]["values"]
    assert "250000" in nums and "7" not in nums
    outsider, _ = invite_user(admin, make_client, "o@example.com", ["journalist"])
    assert outsider.get(f"/api/prepublish/draft/{d['id']}").status_code in (403, 404)
    assert admin.post(f"/api/prepublish/draft/{d['id']}/override", json={"reason": "مسودة داخلية للمراجعة"}).json()["ready"]


# ---------- الترجمة ----------

def test_language_detection():
    from marsad.desk.translate import detect

    assert detect("The minister said the stations were closed") == "en"
    assert detect("Le ministre a dit que les stations sont fermées") == "fr"
    assert detect("قال الوزير إن المحطات أغلقت") == "ar"
    assert detect("وزیر گفت که پمپ بنزین‌ها بسته شدند و این یک خبر است") == "fa"
    assert detect("השר אמר שהתחנות נסגרו") == "he"
    assert detect("Министр сказал") == "ru"
    assert detect("Bakan istasyonların kapatıldığını söyledi") == "tr"


def test_translate_off_not_configured_single_and_multi_engine(admin, make_client):
    iid = _item()
    st = admin.get(f"/api/translate/item/{iid}").json()
    assert st["source_lang"] == "en" and st["needs"] and st["translation"] is None
    assert not st["assistant"]["ready"] and "غير جاهز: لم تُختر خدمة بعد" in st["assistant"]["message"]
    r = admin.post(f"/api/translate/item/{iid}", json={})
    assert r.status_code == 422 and "تعذّرت الترجمة" in r.json()["detail"]
    # محرك واحد: تُحفظ مباشرة
    e1 = add_engine(admin, "محرك أ", output={"translation": "قال الوزير إن 45 محطة أُغلقت.", "source_lang": "en"})
    admin.put("/api/engines/settings/current", json={"default_engine_id": e1, "mode": "single"})
    t = admin.post(f"/api/translate/item/{iid}", json={}).json()
    assert t["status"] == "pending"
    v = admin.get(f"/api/translate/item/{iid}").json()["translation"]
    assert v["status"] == "ready" and v["translated"].startswith("قال الوزير") and v["source_lang_ar"] == "الإنجليزية"
    assert "Fuel queues" in v["original"]
    # المساعد متوقف: رسالة واضحة
    admin.put("/api/engines/settings/current", json={"enabled": False})
    st = admin.get(f"/api/translate/item/{iid}").json()["assistant"]
    assert not st["ready"] and "متوقف" in st["message"]
    assert "متوقف" in admin.post(f"/api/translate/item/{iid}", json={}).json()["detail"]
    admin.put("/api/engines/settings/current", json={"enabled": True})
    # محركان بترجمتين مختلفتين: تُعرضان، والصحفي يختار
    e2 = add_engine(admin, "محرك ب", output={"translation": "صرّح الوزير بإغلاق 45 محطة.", "source_lang": "en"})
    admin.put("/api/engines/settings/current", json={"mode": "multi", "multi_engine_ids": [e1, e2]})
    admin.post(f"/api/translate/item/{iid}", json={})
    v = admin.get(f"/api/translate/item/{iid}").json()["translation"]
    assert v["status"] == "choose" and {c["engine"] for c in v["candidates"]} == {"محرك أ", "محرك ب"}
    pick = next(c for c in v["candidates"] if c["engine"] == "محرك ب")
    v = admin.post(f"/api/translate/item/{iid}/choose", json={"run_id": pick["run_id"]}).json()
    assert v["status"] == "ready" and v["translated"] == "صرّح الوزير بإغلاق 45 محطة." and v["engine"] == "محرك ب"
    v = admin.post(f"/api/translate/item/{iid}/choose", json={"text": "نص عدّلته بنفسي"}).json()
    assert v["translated"] == "نص عدّلته بنفسي" and "عدّلها" in v["engine"]
    # النص العربي لا يُترجم إلى العربية
    ar = _item(title="خبر عربي", text="قال الوزير إن المحطات أغلقت")
    assert admin.post(f"/api/translate/item/{ar}", json={}).status_code == 422
    # بلا صلاحية المساعد: يرى الترجمة المحفوظة ولا يطلب جديدة
    rs, _ = invite_user(admin, make_client, "r@example.com", ["researcher"])
    assert rs.get(f"/api/translate/item/{iid}").json()["translation"]["translated"] == "نص عدّلته بنفسي"
    assert rs.post(f"/api/translate/item/{iid}", json={}).status_code == 403


def test_translate_evidence(admin):
    e1 = add_engine(admin, "محرك أ", output={"translation": "بيان: المحطات مفتوحة.", "source_lang": "en"})
    admin.put("/api/engines/settings/current", json={"default_engine_id": e1})
    cid = admin.post("/api/claims", json={"text": "إغلاق محطات الوقود في عمان"}).json()["id"]
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "note", "title": "Ministry statement", "note": "The stations are open."})
    eid = admin.get(f"/api/claims/{cid}").json()["evidence"][0]["id"]
    admin.post(f"/api/translate/evidence/{eid}", json={})
    v = admin.get(f"/api/translate/evidence/{eid}").json()["translation"]
    assert v["status"] == "ready" and v["translated"] == "بيان: المحطات مفتوحة."
    assert admin.get("/api/translate/evidence/99999").status_code == 404
