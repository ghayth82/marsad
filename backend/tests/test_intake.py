"""الإدخال الذكي: قراءة الروابط كما يكتبها الناس، الاستيراد المتسامح، تحليل نص الادّعاء، الادّعاءات المشابهة،
التعرّف على ما يُلصق أو يُسحب في الرئيسية، وتنبيهات الرئيسية لكل مستخدم بحسب صلاحياته."""

from __future__ import annotations

import io

import pytest

from tests.conftest import invite_user
from tests.test_monitoring import site  # noqa: F401  (موقع محلي)

WA = """[12/11/2026, 9:41:05 PM] أبو أحمد: *تمت إعادة التوجيه عدة مرات*
🚨🚨 عاجل!!!! وزارة التربية تعلن تعطيل المدارس يوم ١٥/١١/٢٠٢٦ بسبب المنخفض 😱😱
للاستفسار اتصلوا على ٠٧٩٥١٢٣٤٥٦ أو +962 6 555 1234
https://example.com/news?utm_source=wa
<الصورة مستبعدة>"""


# ---------- الروابط ----------

def test_clean_and_canonical_urls():
    from marsad.monitor.discover import canonical_url, clean_url, guess_kind, looks_like_url

    assert clean_url("  alghad.com ") == "https://alghad.com"
    assert clean_url("«https://WWW.Alghad.com/»") == "https://www.alghad.com/"
    assert clean_url("@jonews") == "https://t.me/jonews"
    assert clean_url("تيليغرام @jonews") == "https://t.me/jonews"
    assert clean_url("x: @Ghayth") == "https://x.com/Ghayth"
    assert clean_url("يوتيوب @aljazeera") == "https://www.youtube.com/@aljazeera"
    idn = clean_url("موقع.الاردن/أخبار اليوم")
    assert idn.startswith("https://xn--") and "%20" in idn and " " not in idn
    with pytest.raises(ValueError):
        clean_url("ليس رابطًا")
    # الصيغة الموحّدة: الشكل لا يصنع مصدرًا جديدًا
    same = {canonical_url(u) for u in ["https://www.alghad.com/", "http://alghad.com", "ALGHAD.com/", "https://m.alghad.com",
                                        "https://alghad.com/?utm_source=fb&utm_medium=x", "alghad.com#top"]}
    assert same == {"alghad.com"}
    assert canonical_url("https://alghad.com/?id=3&utm_campaign=z") == "alghad.com?id=3"
    assert canonical_url("https://t.me/s/JoNews") == canonical_url("https://telegram.me/jonews") == "t.me/jonews"
    assert canonical_url("https://twitter.com/Ghayth") == "x.com/ghayth"
    # تخمين النوع دون اتصال
    assert guess_kind("https://site.com/feed")["kind"] == "rss"
    assert guess_kind("https://site.com/sitemap_news.xml")["kind"] == "sitemap"
    assert guess_kind("t.me/jonews")["label"] == "قناة تيليغرام"
    assert guess_kind("https://t.me/jonews/123")["label"] == "منشور في قناة تيليغرام"
    assert guess_kind("https://www.youtube.com/watch?v=abc")["label"] == "فيديو على يوتيوب"
    assert guess_kind("https://www.facebook.com/somepage")["label"] == "صفحة على فيسبوك"
    assert guess_kind("https://www.tiktok.com/@name")["platform"] == "tiktok"
    assert guess_kind("https://www.instagram.com/p/abc/")["what"] == "post"
    assert guess_kind("https://x.com/a/status/1")["what"] == "post"
    assert guess_kind("alghad.com")["label"] == "رابط موقع إخباري"
    assert guess_kind("https://alghad.com/news/2026/11/123-x.html")["what"] == "article"
    assert guess_kind("https://img.example.com/a.jpg")["what"] == "image"
    assert looks_like_url("alghad.com") and looks_like_url("@abc") and not looks_like_url("3.5") and not looks_like_url("مرحبا")


def test_human_errors():
    from marsad.monitor.discover import explain_error
    from marsad.monitor.fetch import FetchError

    assert explain_error(FetchError("تعذّر الاتصال: ProxyError"))["code"] == "proxy"
    e = explain_error(FetchError("تعذّر الاتصال: ConnectError"))
    assert e["code"] == "dns" and e["message"].startswith("لم نستطع الوصول إلى الموقع") and e["can_force"]
    assert explain_error(FetchError("انتهت مهلة الاتصال بالموقع"))["code"] == "timeout"
    assert explain_error(FetchError("ردّ الموقع بخطأ 404", 404))["code"] == "not_found"
    assert explain_error(FetchError("ردّ الموقع بخطأ 403", 403))["code"] == "forbidden"
    assert explain_error(FetchError("ملف robots.txt في الموقع يمنع جلب هذه الصفحة", 403))["code"] == "robots"
    assert not explain_error(ValueError("الرابط غير صحيح"))["can_force"]


def test_discover_error_is_human_and_force_adds(admin, site):  # noqa: F811
    r = admin.post("/api/sources/discover", json={"url": site.url + "/missing-page"})
    assert r.status_code == 422
    j = r.json()
    assert j["code"] == "not_found" and "غير موجودة" in j["detail"] and "404" in j["details"] and j["can_force"]
    r = admin.post("/api/sources", json={"url": "http://127.0.0.1:1/x"})
    assert r.status_code == 422 and r.json()["detail"].startswith("لم نستطع الوصول إلى الموقع")
    f = admin.post("/api/sources/force", json={"url": "127.0.0.1:1/x"}).json()["source"]
    assert f["kind"] == "page"
    assert admin.post("/api/sources/force", json={"url": "http://127.0.0.1:1/x/"}).status_code == 409


def test_duplicate_by_canonical_and_outlet_reuse(admin, site):  # noqa: F811
    assert admin.post("/api/sources", json={"url": site.url}).status_code == 200
    r = admin.post("/api/sources", json={"url": site.url + "/?utm_source=x"})
    assert r.status_code == 409
    # قسم آخر من الموقع نفسه يُضاف إلى الجهة نفسها
    r = admin.post("/api/sources/import", json={"rows": [{"url": site.url + "/feed.xml"}]}).json()
    assert r["added"] == 1
    outlets = admin.get("/api/outlets").json()
    assert len(outlets) == 1 and len(outlets[0]["sources"]) == 2


# ---------- الاستيراد ----------

def _preview(admin, data: bytes, name: str):
    return admin.post("/api/sources/import/preview", files={"file": (name, data, "application/octet-stream")})


def test_import_utf16_excel_unicode_text(admin):
    text = "الجهة\tالرابط\tالوسوم\nالغد\talghad.com\tمحلي|يومي\nرؤيا\thttps://www.royanews.tv/\tمحلي\n"
    r = _preview(admin, b"\xff\xfe" + text.encode("utf-16-le"), "list.txt").json()
    assert r["info"]["encoding"].startswith("UTF-16") and r["info"]["delimiter"] == "Tab"
    assert [x["outlet"] for x in r["rows"]] == ["الغد", "رؤيا"] and r["rows"][0]["tags"] == ["محلي", "يومي"]
    assert r["rows"][0]["url"] == "https://alghad.com" and r["new"] == 2
    # UTF-16 دون BOM
    r = _preview(admin, text.encode("utf-16-le"), "list.txt").json()
    assert r["new"] == 2


def test_import_cp1256_semicolon_arabic_headers(admin):
    text = "الاسم;الموقع الإلكتروني;النوع\nالرأي;alrai.com;موقع\nبترا;https://petra.gov.jo/feed;خلاصة\n"
    r = _preview(admin, text.encode("cp1256"), "s.csv").json()
    assert "1256" in r["info"]["encoding"] and r["info"]["delimiter"] == "فاصلة منقوطة"
    assert r["rows"][0]["outlet"] == "الرأي" and r["rows"][1]["kind"] == "rss"
    assert r["info"]["columns"]["الرابط"] == "الموقع الإلكتروني"


def test_import_xlsx_and_add(admin):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["الجهة", "الرابط", "الوسوم"])
    ws.append(["الغد", "alghad.com", "محلي"])
    ws.append(["الغد مكرر", "https://www.alghad.com/", ""])
    ws.append(["رابط خاطئ", "ليس رابطًا", ""])
    buf = io.BytesIO()
    wb.save(buf)
    r = _preview(admin, buf.getvalue(), "sources.xlsx").json()
    assert r["info"]["format"] == "Excel" and r["new"] == 1 and r["duplicates"] == 1 and r["errors"] == 1
    assert r["rows"][1]["duplicate"].startswith("مكرر في الملف") and "غير صحيح" in r["rows"][2]["error"]
    # الإضافة الفعلية: لكل سطر نتيجته
    res = admin.post("/api/sources/import/file", files={"file": ("sources.xlsx", buf.getvalue(), "application/octet-stream")}).json()
    assert res["added"] == 1 and res["skipped"] == 1 and len(res["errors"]) == 1
    assert {x["status"] for x in res["results"]} == {"added", "duplicate", "error"}
    src = admin.get("/api/outlets").json()[0]["sources"][0]
    # في بيئة فيها إنترنت يكتشف الفحص الفوري بعد الاستيراد طريقة القراءة الفعلية (خلاصة أو خريطة موقع)
    assert src["url"] == "https://alghad.com" and src["kind"] in ("page", "rss", "sitemap")
    # المعاينة بعدها تعرف المضاف مسبقًا
    assert _preview(admin, buf.getvalue(), "sources.xlsx").json()["rows"][0]["duplicate"] == "مضاف مسبقًا"


def test_import_plain_list_and_no_url_column(admin):
    r = _preview(admin, "alghad.com\nhttps://t.me/jonews\n@roya\nhttps://www.youtube.com/@aljazeera\n".encode(), "l.txt").json()
    assert r["total"] == 4 and r["info"]["has_header"] is False
    assert r["rows"][2]["url"] == "https://t.me/roya" and r["rows"][1]["kind"] == "telegram"
    r = admin.post("/api/sources/import/preview", data={"text": "الجهة,البلد\nالغد,الأردن\n"})
    assert r.status_code == 422 and "لم نجد في الملف عمودًا للروابط" in r.json()["detail"] and "«الجهة»" in r.json()["detail"]
    # النص القديم (CSV بعناوين إنجليزية) ما زال يعمل، والملف بلا عمود روابط لا يقول «أُضيف 0»
    assert admin.post("/api/sources/import", json={"csv": "name,country\nx,y\n"}).status_code == 422
    assert _preview(admin, b"%PDF-1.4 ...", "x.pdf").status_code == 422


def test_export_round_trip_still_english(admin):
    admin.post("/api/sources/import", json={"csv": "outlet,url,kind,tags\nجهة,https://example.org,page,محلي|رسمي\n"})
    csv_text = admin.get("/api/sources/export").text
    assert csv_text.lstrip("﻿").startswith("outlet,")
    r = _preview(admin, csv_text.encode("utf-8"), "export.csv").json()
    assert r["rows"][0]["duplicate"] == "مضاف مسبقًا" and r["rows"][0]["tags"] == ["محلي", "رسمي"]


# ---------- نص الادّعاء ----------

def test_parse_whatsapp_ios():
    from marsad.claims.parse import parse

    p = parse(WA)
    assert p["whatsapp"]["sender"] == "أبو أحمد" and p["whatsapp"]["time"] == "2026-11-12T18:41:05+00:00"  # 21:41 بتوقيت عمّان
    assert "تمت إعادة التوجيه" not in p["clean"] and "مستبعدة" not in p["clean"]
    # الرموز التعبيرية جزء مما كتبه المرسل: تبقى في النص (البحث يتجاهلها)
    # بادئة الإنذار («🚨🚨 عاجل!») ليست من الادّعاء؛ الرموز داخل الجملة تبقى (البحث يتجاهلها)
    assert p["clean"].startswith("وزارة التربية") and "😱" in p["clean"] and "١٥/١١/٢٠٢٦" in p["clean"]
    assert p["phones"] == ["٠٧٩٥١٢٣٤٥٦".translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")), "+96265551234"]
    assert p["dates"] == ["2026-11-15"] and p["links"] == ["https://example.com/news?utm_source=wa"]


def test_parse_whatsapp_android_and_arabic_header():
    from marsad.claims.parse import parse

    p = parse("12/11/2026, 21:41 - +962 79 512 3456: Forwarded many times\nخبر عن 3 تشرين الثاني 2026 <Media omitted>")
    assert p["whatsapp"]["sender"] == "+962 79 512 3456" and p["clean"] == "خبر عن 3 تشرين الثاني 2026"
    assert p["dates"] == ["2026-11-03"]
    p = parse("‏[٩:٤١ م، ١٢/١١/٢٠٢٦] سامي: نص الرسالة هنا طويل")
    assert p["whatsapp"]["time"] == "2026-11-12T18:41:00+00:00" and p["clean"] == "نص الرسالة هنا طويل"
    p = parse("رسالتان:\n12/11/2026, 09:00 - أ: الأولى عن الوقود\n12/11/2026, 09:05 - ب: الثانية عن الخبز")
    assert p["whatsapp"]["messages"] == 2 and p["whatsapp"]["senders"] == ["أ", "ب"]
    assert parse("نص عادي بلا ترويسة 0791234567")["phones"] == ["0791234567"]
    assert parse("نص عادي")["whatsapp"] is None


def test_create_claim_cleans_and_keeps_original(admin):
    c = admin.post("/api/claims", json={"text": WA}).json()
    assert c["text"].startswith("وزارة التربية")
    assert c["first_seen_at"].startswith("2026-11-12T18:41:05")
    from marsad.db import get_db
    from marsad.models.claims import Claim

    db = next(get_db())
    m = db.get(Claim, c["id"]).meta["intake"]
    db.close()
    # المرسل لا يبقى في الشائعة ولا في النص الأصلي المحفوظ: «المرسل 1»، ويُحفظ مشفّرًا وحده (قرار غيث D2)
    assert m["original"] == WA.replace("أبو أحمد", "المرسل 1") and m["whatsapp"]["sender"] == "المرسل 1" and m["phones"]
    # بعد التنظيف أقل من 10 أحرف: رسالة واضحة
    r = admin.post("/api/claims", json={"text": "😱😱😱😱😱 <Media omitted> نعم"})
    assert r.status_code == 422 and "10 أحرف" in r.json()["detail"]


def test_similar_claims(admin):
    admin.post("/api/claims", json={"text": "وزارة التربية تعلن تعطيل المدارس غدًا بسبب المنخفض الجوي"})
    s = admin.get("/api/claims/similar", params={"text": "عاجل: وزاره التربيه تعلن تعطيل المدارس غدا بسبب المنخفض"}).json()
    assert s["similar"] and s["similar"][0]["score"] >= 0.55 and s["similar"][0]["link"].startswith("/claims/")
    s = admin.get("/api/claims/similar", params={"text": "ارتفاع أسعار الذهب في السوق المحلي اليوم"}).json()
    assert s["similar"] == []
    s = admin.get("/api/claims/similar", params={"text": WA}).json()
    assert s["whatsapp"]["sender"] == "المرسل 1"  # «سيُحفظ هكذا» كما يُحفظ (r6 #4)
    assert s["length"] > 10 and s["first_seen"]


# ---------- الإدخال الذكي ----------

def _detect(c, text=None, file=None):
    if file:
        return c.post("/api/intake/detect", files={"file": file}).json()
    return c.post("/api/intake/detect", json={"text": text}).json()


def test_detect_urls_and_text(admin, make_client):
    d = _detect(admin, "alghad.com")
    assert d["kind"] == "url" and d["label"] == "رابط موقع إخباري" and d["url"] == "https://alghad.com"
    assert [a["id"] for a in d["actions"]] == ["follow", "claim", "snapshot"]
    d = _detect(admin, "https://t.me/jonews/55")
    assert d["label"] == "منشور في قناة تيليغرام" and d["actions"][0]["id"] == "claim"
    d = _detect(admin, "https://img.example.com/a.jpg")
    assert d["actions"][0]["id"] == "media_url"
    d = _detect(admin, "alghad.com\nhttps://t.me/jonews, @roya\nalghad.com")
    assert d["kind"] == "urls" and len(d["urls"]) == 3 and any("مكرر" in x for x in d["details"])
    assert [a["id"] for a in d["actions"]] == ["add_all"]
    d = _detect(admin, WA)
    assert d["kind"] == "text" and d["label"] == "رسالة منسوخة من واتساب" and d["actions"][0]["id"] == "rumor"
    assert any("أبو أحمد" in x for x in d["details"]) and d["parsed"]["clean"].startswith("وزارة التربية")
    d = _detect(admin, "قصير")
    assert d["actions"] == [] and any("10 أحرف" in x for x in d["details"])
    assert _detect(admin, "  ")["kind"] == "empty"
    # الباحث لا يرى «تابع» ولا «تحقق»، ويعرف أنها مخفية
    res, _ = invite_user(admin, make_client, "r@example.com", ["researcher"])
    d = _detect(res, "alghad.com")
    assert [a["id"] for a in d["actions"]] == ["snapshot"] and "تابع هذا الموقع" in d["hidden"]


def test_detect_files(admin):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (8, 8)).save(buf, "JPEG")
    d = _detect(admin, file=("IMG-20261112-WA0003.jpg", buf.getvalue(), "image/jpeg"))
    assert d["kind"] == "image" and d["label"] == "صورة (JPEG) من واتساب" and d["actions"][0]["id"] == "media_lab"
    opus = b"OggS" + b"\x00" * 24 + b"OpusHead" + b"\x00" * 100
    d = _detect(admin, file=("PTT-20261112-WA0001.opus", opus, "audio/ogg"))
    assert d["kind"] == "audio" and "واتساب" in d["label"] and d["actions"][0]["id"] == "audio_lab"
    m4a = b"\x00\x00\x00\x20ftypM4A " + b"\x00" * 40
    assert _detect(admin, file=("voice.m4a", m4a, "audio/mp4"))["label"] == "تسجيل صوتي (m4a)"
    mp4 = b"\x00\x00\x00\x20ftypisom" + b"\x00" * 40
    assert _detect(admin, file=("v.mp4", mp4, "video/mp4"))["kind"] == "video"
    d = _detect(admin, file=("report.pdf", b"%PDF-1.4\n...", "application/pdf"))
    assert d["kind"] == "pdf" and [a["id"] for a in d["actions"]] == ["case"]
    d = _detect(admin, file=("sources.csv", "الجهة,الرابط\nالغد,alghad.com\nرؤيا,royanews.tv\n".encode(), "text/csv"))
    assert d["kind"] == "sources_table" and [a["id"] for a in d["actions"]] == ["import_sources", "case"]
    assert d["table"]["links"] == 2
    d = _detect(admin, file=("chat.txt", WA.encode(), "text/plain"))
    assert d["label"] == "محادثة منسوخة من واتساب" and d["actions"][0]["id"] == "rumor"


# ---------- تنبيهات الرئيسية ----------

def test_dashboard_alerts_follow_permissions(admin, make_client):
    from tests.test_notifications import _add

    j, jid = invite_user(admin, make_client, "j@example.com", ["journalist"])
    _add(kind="source.error", text="توقف رصد المصدر «س»")
    _add(kind="backup.failed", text="فشلت النسخة الاحتياطية")
    _add(kind="rumor.return", text="عادت شائعة مكشوفة /claims/1")
    _add(kind="follow", text="مهمة لك", user_id=jid)
    a = {x["kind"] for x in admin.get("/api/dashboard").json()["alerts"]}
    assert {"source.error", "backup.failed", "rumor.return"} <= a and "follow" not in a
    jd = j.get("/api/dashboard").json()["alerts"]
    kinds = {x["kind"] for x in jd}
    assert kinds == {"rumor.return", "follow"}  # لا تعطّل مصادر ولا نسخ احتياطية لصحفي
    r = next(x for x in jd if x["kind"] == "rumor.return")
    assert r["link"] == "/claims/1" and "/claims/1" not in r["text"] and r["at"]


def test_platform_channels_are_separate_outlets_named_by_handle(admin, site):  # noqa: F811
    """قنوات تيليغرام وحسابات المنصات: كل قناة جهة مستقلة باسمها ونوع «قناة أو حساب»، لا جهة واحدة اسمها t.me."""
    from marsad.monitor.discover import outlet_kind_for, outlet_name_from_host, platform_account

    assert platform_account("https://t.me/s/JoNews") == ("telegram", "JoNews")
    assert outlet_name_from_host("https://t.me/jonews") == "jonews على تيليغرام"
    assert outlet_name_from_host("https://www.youtube.com/@aljazeera") == "aljazeera على يوتيوب"
    assert outlet_name_from_host("https://x.com/RoyaNews") == "RoyaNews على إكس"
    assert outlet_name_from_host("https://www.facebook.com/alghad.newspaper") == "alghad.newspaper على فيسبوك"
    assert outlet_name_from_host("https://www.instagram.com/petra_news/") == "petra_news على إنستغرام"
    assert outlet_name_from_host("https://www.tiktok.com/@roya") == "roya على تيك توك"
    assert outlet_name_from_host("https://alghad.com/feed") == "alghad.com"  # المواقع كما كانت
    assert outlet_kind_for("https://t.me/jonews") == "channel" and outlet_kind_for("https://alghad.com") == "news"
    assert outlet_kind_for("https://t.me/jonews", "official") == "official"
    prev = _preview(admin, b"https://t.me/chan_one\nhttps://t.me/chan_two\nhttps://x.com/someone\n", "l.txt").json()
    assert [r["outlet"] for r in prev["rows"]] == ["chan_one على تيليغرام", "chan_two على تيليغرام", "someone على إكس"]
    res = admin.post("/api/sources/import", json={"rows": [{"url": r["url"], "outlet": r["outlet"], "line": r["line"]}
                                                          for r in prev["rows"]]}).json()
    assert len([x for x in res["results"] if x["status"] == "added"]) == 3, res
    outlets = {o["name"]: o for o in admin.get("/api/outlets").json()}
    assert "t.me" not in outlets and {"chan_one على تيليغرام", "chan_two على تيليغرام", "someone على إكس"} <= set(outlets)
    assert all(outlets[n]["kind"] == "channel" for n in ("chan_one على تيليغرام", "someone على إكس"))
    # موقع عادي ما زال يُجمع بخلاصاته تحت جهة واحدة
    admin.post("/api/sources", json={"url": site.url})
    assert sum(1 for o in admin.get("/api/outlets").json() if o["name"] == "صحيفة الاختبار") == 1


def test_whatsapp_amounts_and_dates_in_plain_form(admin):
    """المبالغ تُستخرج (بالأرقام العربية والهندية والفواصل)، والتواريخ تُعرض يوم/شهر/سنة."""
    from marsad.claims.parse import date_display, extract_amounts

    assert extract_amounts("تبرعوا بـ 50 دينار و1,000 دولار و ٥٠٠ ريال و$20") == ["50 دينار", "1,000 دولار", "500 ريال", "$20"]
    assert extract_amounts("خصم ٢٫٥ مليون دولار عام 2026 للدينار") == ["2.5 مليون دولار"]
    assert date_display("2026-12-14") == "14/12/2026" and date_display("12-14") == "14/12"
    msg = "[14/12/2026, 9:41 PM] أبو أحمد: عاجل: صرف 50 دينار لكل أسرة يوم 15/12/2026 والدعم 1,000 دولار"
    d = admin.post("/api/intake/detect", json={"text": msg}).json()
    det = "\n".join(d["details"])
    assert "مبالغ مذكورة: 50 دينار، 1,000 دولار" in det and "15/12/2026" in det and "2026-12-15" not in det
    assert d["parsed"]["amounts"] == ["50 دينار", "1,000 دولار"]


def test_executables_blocked_and_unknown_not_promised_reading(admin):
    from marsad.core.arabic import is_executable

    assert is_executable(b"MZ\x90\x00", "x.bin") and is_executable(b"hello", "setup.EXE") and not is_executable(b"%PDF", "a.pdf")
    d = admin.post("/api/intake/detect", files={"file": ("bad.exe", b"MZ\x90\x00" + b"\x00" * 200, "application/octet-stream")},
                   data={"size": "204"}).json()
    assert d["kind"] == "blocked" and d["actions"] == [] and "لا يُقبل" in d["details"][0]
    u = admin.post("/api/intake/detect", files={"file": ("blob.dat", b"\x01\x02\x00\x03" * 300, "application/octet-stream")},
                   data={"size": "1200"}).json()
    assert u["kind"] == "unknown" and [a["id"] for a in u["actions"]] == ["case_keep"]
    assert "يُقرأ نصه" not in u["actions"][0]["hint"]
    case = admin.post("/api/cases", json={"title": "تحقيق للاختبار"}).json()["id"]
    r = admin.post(f"/api/cases/{case}/documents", files={"files": ("bad.exe", b"MZ\x90\x00" * 10, "application/octet-stream")}).json()
    assert r["added"] == [] and "برنامج تنفيذي" in r["errors"][0]["error"]


def test_claim_sentence_suggested_from_page_title(admin, site):  # noqa: F811
    site.set("/news/1", "<html><head><meta property='og:title' content='الحكومة ترفع أسعار الخبز غدًا'></head><body>x</body></html>")
    r = admin.get("/api/intake/title", params={"url": site.url + "/news/1"}).json()
    assert r["title"] == "الحكومة ترفع أسعار الخبز غدًا" and r["from"] == "page"
    assert admin.get("/api/intake/title", params={"url": site.url + "/missing"}).json()["title"] == ""
    assert admin.get("/api/intake/title", params={"url": "ليس رابطًا"}).status_code == 422
