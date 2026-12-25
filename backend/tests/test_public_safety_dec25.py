"""الصفحات العامة وخصوصية ما يُنشر (25 ديسمبر، الجولة الثالثة — K1): r5 B1–B13، وr2 B1/B7/B9/B10/B11، وr3 B1/B2."""

from __future__ import annotations

import pytest

from tests.conftest import invite_user
from tests.test_tools import approve


def _claim(c, text="صورة لفيضان في وسط عمّان اليوم", **kw):
    r = c.post("/api/claims", json={"text": text, **kw})
    assert r.status_code == 200, r.text
    return r.json()["id"]


# ---------- r3 B2: الملك والشوارع والمستشفيات والجامعات لا تصير «مواطن» ----------

@pytest.mark.parametrize("text", [
    "قال الملك عبدالله الثاني إن الأردن بخير",
    "نقل المصاب إلى مستشفى الأمير حمزة",
    "أغلق شارع وصفي التل بسبب الأمطار",
    "طلاب جامعة الحسين بن طلال في معان",
    "نور الشمس قوي اليوم",
    "عادل الجو اليوم",
    "مدرسة خالد بن الوليد مغلقة",
    "قال ولي العهد الأمير الحسين إن المشروع يبدأ",
])
def test_public_names_and_places_are_not_private_people(text):
    from marsad.observatory import privacy, public_out

    assert privacy.scan(text) == []
    assert "مواطن" not in public_out.clean(None, None, text)


def test_private_people_still_flagged():
    from marsad.observatory import privacy

    assert [f["text"] for f in privacy.scan("قال المواطن أحمد سليم الخطيب إن الجسر انهار")] == ["أحمد سليم الخطيب"]
    assert [f["text"] for f in privacy.scan("وصل سامي العمري إلى دوار الداخلية")] == ["سامي العمري"]
    assert privacy.scan("اتصل بنا الشاب محمد العمري من مستشفى البشير")


# ---------- r3 B1: فحص الخصوصية لشائعة دون حكم ----------

def test_privacy_panel_without_verdict(admin):
    cid = _claim(admin, "قال المواطن سامي العمري إن المدارس مغلقة غدًا")
    r = admin.get(f"/api/claims/{cid}/privacy")
    assert r.status_code == 200, r.text
    assert r.json()["suspects"]


# ---------- r5: صفحة الحكم ----------

def _published(admin, text="فيديو لانهيار جسر عبدون اليوم انشروها", label="مضلل", expl="الفيديو من بلد آخر عام 2019."):
    cid = _claim(admin, text)
    approve(admin, cid, label, expl)
    admin.put("/api/admin/public-pages", json={"verdict_pages": True, "tip_form": True})
    p = admin.post(f"/api/claims/{cid}/public-page")
    assert p.status_code == 200, p.text
    return cid, p.json()


def _correct(admin, cid, label="مفبرك", reason="ظهرت أدلة جديدة."):
    r = admin.post(f"/api/claims/{cid}/verdict", json={"label": label, "evidence_grade": "مؤشر قوي",
                                                       "explanation": "تبيّن أن الفيديو مصنوع بالكامل.", "correction_reason": reason})
    assert r.status_code == 200, r.text
    r = admin.post(f"/api/claims/{cid}/approve", json={"approve": True, "note": "تصحيح لاختبار الصفحات العامة"})
    assert r.status_code == 200, r.text


def test_tip_form_honeypot_never_widens_page(admin, make_client):
    admin.put("/api/admin/public-pages", json={"tip_form": True})
    html = make_client().get("/public/tip").text
    assert "left:-9999px" not in html and "clip-path:inset(50%)" in html


def test_verdict_page_h1_bot_views_and_stable_url_after_correction(admin, make_client):
    cid, p = _published(admin)
    pub = make_client()
    html = pub.get(p["path"]).text
    assert '<h1 class="v red">مضلل</h1>' in html and "انشروها" not in html
    pub.get(p["path"], headers={"User-Agent": "WhatsApp/2.23.20.0"})
    pub.get(p["path"], headers={"User-Agent": "TelegramBot (like TwitterBot)"})
    admin.get(p["path"])  # المحرر الداخل لا يُعدّ
    assert admin.get(f"/api/claims/{cid}/desk").json()["page"]["views"] == 1
    _correct(admin, cid)
    html = pub.get(p["path"]).text  # الرابط نفسه يعرض الحكم المصحّح وإشعار التصحيح أعلاه
    assert "مفبرك" in html and "كان الحكم «مضلل» وصار «مفبرك»" in html
    assert html.index("كان الحكم") < html.index("<h1")
    p2 = admin.post(f"/api/claims/{cid}/public-page").json()
    assert p2["path"] == p["path"]  # الرابط نفسه بعد التصحيح
    admin.delete(f"/api/claims/{cid}/public-page")
    assert "سُحب هذا الحكم" in pub.get(p["path"]).text
    assert admin.post(f"/api/claims/{cid}/public-page").json()["path"] == p["path"]


def test_old_token_redirects_to_current_page(admin, make_client):
    """رابط من قبل أن يصير الرابط ثابتًا (سُحب عند إعادة النشر) يُحوَّل إلى الصفحة الحالية للشائعة نفسها."""
    from marsad.db import get_engine
    from marsad.models.deskx import VerdictPage
    from sqlalchemy.orm import Session

    cid = _claim(admin)
    approve(admin, cid)
    admin.put("/api/admin/public-pages", json={"verdict_pages": True})
    with Session(get_engine()) as db:
        db.add(VerdictPage(claim_id=cid, verdict_id=None, token="old-token-before-stable-links-xyz", status="revoked"))
        db.add(VerdictPage(claim_id=cid, verdict_id=None, token="current-token-stable-links-abcdef", status="active"))
        db.commit()
    r = make_client().get("/public/v/old-token-before-stable-links-xyz", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/public/v/current-token-stable-links-abcdef"


def test_public_sources_only_before_approval_and_no_rumour_origin(admin, make_client):
    cid = _claim(admin, "منحة من وزارة الصحة لكل مواطن، سجّل هنا")
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "link", "title": "بيان الوزارة", "url": "https://moh.gov.jo/news/1"})
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "link", "title": "المصدر كما أرسله شريك أ", "url": "https://evil-petra.gov-jo.xyz/news/1"})
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "link", "title": "المنشور المزيف", "url": "https://facebook.com/fake.moh",
                                                    "data": {"role": "origin"}})
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "link", "title": "يشبه بترا", "url": "https://petra-gov.jo.example.com/a"})
    approve(admin, cid, "مفبرك", "لا منحة، ونفت الوزارة ذلك في بيان رسمي.")
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "link", "title": "صور جديدة", "url": "https://example.org/new"})
    admin.put("/api/admin/public-pages", json={"verdict_pages": True})
    p = admin.post(f"/api/claims/{cid}/public-page").json()
    html = make_client().get(p["path"]).text
    assert "moh.gov.jo/news/1" in html
    for bad in ("evil-petra", "شريك أ", "facebook.com/fake", "example.org/new", "petra-gov.jo.example"):
        assert bad not in html, bad


def test_published_url_carries_over_after_correction(admin):
    cid = _claim(admin)
    approve(admin, cid)
    assert admin.put(f"/api/claims/{cid}/published-url", json={"url": "https://news.example.org/fact/1"}).status_code == 200
    _correct(admin, cid)
    d = admin.get(f"/api/claims/{cid}").json()
    v = d["verdict"]
    assert v["published_url"] == "https://news.example.org/fact/1" and v["published_url_inherited"]
    r = admin.get(f"/api/claims/{cid}/replies").json()
    assert "https://news.example.org/fact/1" in r["whatsapp"]


def test_public_base_setting_and_warning(admin):
    s = admin.get("/api/admin/public-pages").json()
    assert s["public_base"] == "" and s["public_base_warning"]
    s = admin.put("/api/admin/public-pages", json={"public_base": "http://127.0.0.1:8000"}).json()
    assert "داخلي" in s["public_base_warning"]
    s = admin.put("/api/admin/public-pages", json={"public_base": "fact.example.org/"}).json()
    assert s["public_base"] == "https://fact.example.org" and s["public_base_warning"] == ""
    cid, p = _published(admin)
    assert p["url"] == "https://fact.example.org" + p["path"]
    assert admin.put("/api/admin/public-pages", json={"public_base": "https://x.org/?a=1"}).status_code == 422
    assert any(a["action"] == "public_pages.base_url" for a in admin.get("/api/admin/audit").json())


# ---------- r5 B2/B8/B10: سجل التصحيحات والنشرة ----------

def test_corrections_page_uses_editor_name_decisions_and_newsroom_name(admin, make_client):
    name = "أحمد سليم الخطيب"
    cid = _claim(admin, f"قال المواطن {name} إن الجسر انهار انشروها")
    approve(admin, cid, "مضلل", "الجسر سليم، وفحصته الأمانة صباح اليوم.")
    admin.post(f"/api/claims/{cid}/public-privacy", json={"name": name, "by": "مواطن"})
    _correct(admin, cid, reason=f"راجعنا رواية {name} من جديد.")
    admin.put("/api/corrections/public", json={"public": True})
    from marsad.db import get_engine
    from marsad.models.org import Correction
    from sqlalchemy.orm import Session

    with Session(get_engine()) as db:
        for k in db.query(Correction).all():
            k.public = True
        db.commit()
    pub = make_client()
    html = pub.get("/public/corrections").text
    js = pub.get("/public/corrections.json").text
    assert "الخطيب" not in html and "الخطيب" not in js
    assert "انشروها" not in html and "يُتداول" in html
    assert html.index("الحكم: مفبرك") < html.index("يُتداول")


def test_crisis_page_summary_hotline_tz_refresh_and_name_choice(admin, make_client):
    admin.put("/api/admin/public-pages", json={"verdict_pages": True, "allowed_numbers": ["06 5600600"]})
    e = admin.post("/api/crisis", json={"title": "منخفض كانون", "kind": "storm"}).json()
    eid = e["id"]
    admin.put(f"/api/crisis/{eid}", json={"known": "أغلقت الأمانة نفق الصويفية", "unknown": "انهيار جسر في الزرقاء"})
    v = admin.post(f"/api/crisis/{eid}/entries", json={"text": "اتصلوا على 065600600 أو 0791234567 للاستفسار"}).json()
    admin.post(f"/api/crisis/entries/{v['entries'][0]['id']}/approve", json={})
    v = admin.post(f"/api/crisis/{eid}/entries", json={"text": "قال المواطن سامي العمري إن الماء غمر بيته"}).json()
    x = v["entries"][0]
    assert x["suspects"] and x["suspects"][0]["text"] == "سامي العمري"
    assert admin.post(f"/api/crisis/entries/{x['id']}/approve", json={}).status_code == 409
    assert admin.post(f"/api/crisis/entries/{x['id']}/approve", json={"names": {"سامي العمري": "مواطن"}}).status_code == 200
    assert admin.post(f"/api/crisis/{eid}/summary/approve", json={}).status_code == 200
    pv = admin.put(f"/api/crisis/{eid}/public", json={"public": True}).json()
    html = make_client().get(pv["public_path"]).text
    assert "065600600" in html and "0791234567" not in html and "محذوف" not in html
    assert "ما نعرفه" in html and "نفق الصويفية" in html and "ما لم يُتحقق منه بعد" in html
    assert "العمري" not in html and "مواطن" in html
    assert 'http-equiv="refresh"' in html and "آخر تحديث" in html and "بتوقيت عمّان" in html


# ---------- r5 B12، r4 B6، r1 B3: ClaimReview ----------

def test_claimreview_short_first_appearance_speaker_and_language(admin):
    cid = _claim(admin, "عاجل: فيديو يظهر انهيار جسر عبدون في عمّان صباح اليوم بعد الأمطار الغزيرة التي هطلت طوال الليل انشروها",
                 speaker="حساب مجهول على تيك توك")
    approve(admin, cid)
    admin.put(f"/api/claims/{cid}/published-url", json={"url": "https://news.example.org/fact/2"})
    from marsad.claims import standards
    from marsad.db import get_engine
    from marsad.models.claims import Claim
    from sqlalchemy.orm import Session

    with Session(get_engine()) as db:
        c = db.get(Claim, cid)
        cr = standards.claimreview(db, c)
        assert len(cr["claimReviewed"]) <= 75 and "انشروها" not in cr["claimReviewed"] and "عاجل" not in cr["claimReviewed"]
        assert "appearance" not in cr["itemReviewed"] and "author" not in cr["itemReviewed"] and cr["inLanguage"] == "ar"
    eid = _claim(admin, "Video shows flooding in Amman downtown today", speaker="Ministry of Water")
    approve(admin, eid)
    admin.put(f"/api/claims/{eid}/published-url", json={"url": "https://news.example.org/fact/3"})
    with Session(get_engine()) as db:
        cr = standards.claimreview(db, db.get(Claim, eid))
        assert cr["inLanguage"] == "en" and cr["reviewRating"]["alternateName"] == "Misleading"
        assert cr["itemReviewed"]["author"]["@type"] == "Organization"
    assert admin.put(f"/api/claims/{eid}/standards", json={"lang": "ar", "speaker_type": "anon"}).status_code == 200
    with Session(get_engine()) as db:
        cr = standards.claimreview(db, db.get(Claim, eid))
        assert cr["inLanguage"] == "ar" and "author" not in cr["itemReviewed"]
    s = admin.get(f"/api/claims/{cid}/article-snippet").json()
    assert "Fact Check Explorer" in (s["missing"] or "Fact Check Explorer") and "يحتاجه Google" not in s["missing"]


# ---------- r2 B9/B10: فاحص الروابط ----------

def test_link_inspector_platforms_monitored_and_tricks():
    from marsad.deskx import links

    for u in ("https://docs.google.com/forms/d/x", "https://sites.google.com/view/moh-jo-support", "https://facebook.com/MOH.Jordan"):
        r = links.inspect(None, u, network=False, mode="offline")
        assert not any(s["level"] == "ok" for s in r["signals"]) and any(links.PLATFORM_NOTE == s["text"] for s in r["signals"])
    r = links.inspect(None, "https://moh.gov.jo@evil.xyz/", network=False, mode="offline")
    assert any("«@»" in s["text"] for s in r["signals"])
    r = links.inspect(None, "https://moh.gov.jo.evil.xyz/a", network=False, mode="offline")
    assert any("في وسط النطاق" in s["text"] for s in r["signals"])
    assert "github" not in links.fetch.USER_AGENT.lower() and "ghayth" not in links.fetch.USER_AGENT.lower()
    assert "Marsad" not in links.BROWSER_UA


def test_monitored_outlet_is_not_known(admin):
    from marsad.db import get_engine
    from marsad.deskx import links
    from marsad.models.monitoring import Outlet
    from sqlalchemy.orm import Session

    with Session(get_engine()) as db:
        db.add(Outlet(name="بترا نيوز", kind="news", website="https://petra-news.jo"))
        db.commit()
        assert "petra-news.jo" not in links.known_domains(db)
        r = links.inspect(db, "https://petra-news.jo/a", network=False, mode="offline")
        assert not any(s["level"] == "ok" for s in r["signals"])
        assert any("تتابعونه" in s["text"] for s in r["signals"])


# ---------- r2 B7 + I4: أرقام المرسلين ----------

def test_self_grant_notifies_other_admins(admin, make_client):
    other, oid = invite_user(admin, make_client, "admin2@example.com", ["admin"])
    me = admin.get("/api/me").json()
    uid = me.get("id") or me.get("user", {}).get("id")
    r = admin.post("/api/admin/privacy/senders/grants", json={"subject": "user", "subject_id": uid})
    assert r.status_code in (200, 201), r.text
    notes = other.get("/api/me/notifications").json()
    rows = notes.get("items", notes) if isinstance(notes, dict) else notes
    assert any("منح" in (n.get("text") or "") and "نفسه" in (n.get("text") or "") for n in rows)


# ---------- r2 B11: الحزمة الجاهزة للنشر دون التقرير الداخلي ----------

def test_bundle_has_public_report_only_and_internal_report_is_watermarked(admin):
    import io
    import zipfile

    cid = _claim(admin, "رفع سعر الخبز إلى دينار غدًا")
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "link", "title": "اتصال بالناطق", "url": "https://moe.gov.jo/a",
                                                    "note": "اتصلنا بالناطق الرسمي على 0791234567، ومصدر داخل الوزارة اسمه خالد"})
    approve(admin, cid, "مفبرك", "لا قرار برفع سعر الخبز، ونفت الوزارة ذلك.")
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    r = admin.post(f"/api/claims/{cid}/bundle", files={"square": ("s.png", png, "image/png")})
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    docx = next(n for n in z.namelist() if n.endswith(".docx"))
    assert "كيف تحققنا" in docx and "تقرير ادعاء" not in docx
    xml = zipfile.ZipFile(io.BytesIO(z.read(docx))).read("word/document.xml").decode("utf-8")
    assert "0791234567" not in xml and "خالد" not in xml and "/claims/" not in xml and "مفبرك" in xml
    r = admin.get(f"/api/export/claim/{cid}", params={"fmt": "text"})
    assert r.status_code == 200 and "تقرير داخلي" in r.text


# ---------- r3 I8: دقة قواعد الخصوصية من قرارات المحررين ----------

def test_privacy_rule_precision_from_editor_decisions(admin):
    cid = _claim(admin, "قال المواطن سامي العمري إن الجسر انهار، وأكد خالد المومني ذلك")
    approve(admin, cid, "مضلل", "الجسر سليم، وفحصته الأمانة صباح اليوم.")
    assert admin.post(f"/api/claims/{cid}/public-privacy", json={"name": "سامي العمري", "by": "مواطن"}).status_code == 200
    assert admin.post(f"/api/claims/{cid}/public-privacy", json={"name": "خالد المومني", "by": "keep"}).status_code == 200
    r = admin.get("/api/admin/privacy/precision").json()
    assert sum(x["total"] for x in r["rules"]) == 2 and sum(x["kept"] for x in r["rules"]) == 1
    assert all("سامي" not in x["rule"] and "خالد" not in x["rule"] for x in r["rules"])
