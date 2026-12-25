"""أدوات المكتب (24 ديسمبر، المساء — J5): فاحص الروابط، طقس ذلك اليوم، مكتب الانتخابات، الالتقاط من الميدان،
نموذج البلاغات العام، المخاطر القانونية والحفظ القانوني، الحدث الجاري، مقتطف المقال، سرعة الاستجابة، حق الرد،
وصفحة «كيف تحققنا» العامة."""

import hashlib
import io
import json
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from tests.conftest import invite_user
from tests.test_tools import approve


class _Site(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):  # noqa: N802
        p = self.path.split("?")[0]
        if p == "/short":
            self.send_response(301)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/hop")
            self.end_headers()
        elif p == "/hop":
            self.send_response(302)
            self.send_header("Location", "/final")
            self.end_headers()
        elif p == "/final":
            body = b'<html><head><meta http-equiv="refresh" content="0; url=/landing"></head></html>'
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)
        elif p == "/landing":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write("<html><body>منحة الدعم</body></html>".encode())
        elif p.startswith("/v1/archive") or p.startswith("/v1/forecast"):
            q = self.path
            rainy = "latitude=31.9500" in q
            d = {"daily": {"precipitation_sum": [14.2 if rainy else 0.0], "rain_sum": [14.2 if rainy else 0.0],
                           "snowfall_sum": [0.0], "temperature_2m_max": [9.1], "temperature_2m_min": [3.2], "weather_code": [63 if rainy else 0]},
                 "hourly": {"time": [f"2026-12-20T{h:02d}:00" for h in range(24)],
                            "precipitation": [(2.0 if rainy and 8 <= h <= 12 else 0.0) for h in range(24)]}}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(d).encode())
        else:
            self.send_response(404)
            self.end_headers()


@pytest.fixture
def site():
    srv = HTTPServer(("127.0.0.1", 0), _Site)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def _claim(c, text="صورة لفيضان في وسط عمّان اليوم", speaker=""):
    r = c.post("/api/claims", json={"text": text, **({"speaker": speaker} if speaker else {})})
    assert r.status_code == 200, r.text
    return r.json()["id"]


# ---------- 1. فاحص الروابط ----------

def test_link_chain_follows_redirects_and_meta_refresh(admin, site, monkeypatch):
    from marsad.deskx import links

    monkeypatch.setattr(links, "rdap", lambda d: {"ok": True, "registered": "2026-12-01", "registered_ar": "1/12/2026", "age_days": 23})
    r = admin.post("/api/desk/link-check", json={"url": f"{site}/short"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert [h["url"].rsplit("/", 1)[-1] for h in j["hops"]] == ["short", "hop", "final", "landing"]
    assert j["hops"][2]["how"] == "إعادة توجيه داخل الصفحة"
    assert j["grade"] == "مؤشر" and "دون متصفحك" in j["note"]
    assert any("عنوان رقمي" in s["text"] for s in j["signals"])
    assert "23 يومًا" in links.age_signals({"ok": True, "age_days": 23})[0]["text"]  # نطاق حديث التسجيل
    assert "web.archive.org" in j["archive"]


def test_link_lookalikes_and_shorteners():
    from marsad.deskx import links

    known = links.KNOWN
    assert any("gov.jo" in x["domain"] for x in links.lookalikes("petra-news.co", known))
    assert links.lookalikes("gov-jo.info", known)
    assert links.lookalikes("faceb00k.com", known)  # 0 بدل o
    assert links.lookalikes("petra.gov.jo", known) == []
    assert links.lookalikes("news.petra.gov.jo", known) == []
    assert links.registrable("127.0.0.1") == "127.0.0.1"
    assert links.registrable("www.bbc.co.uk") == "bbc.co.uk" and links.registrable("a.b.petra.gov.jo") == "petra.gov.jo"
    r = links.inspect(None, "bit.ly/3xYzAbc", network=False)
    assert r["short"] and any("مختصر" in s["text"] for s in r["signals"])
    with pytest.raises(links.LinkError):
        links.normalize_url("ftp://example.com/x")


def test_link_blocks_internal_address(admin, monkeypatch):
    monkeypatch.delenv("MARSAD_ALLOW_PRIVATE_FETCH", raising=False)
    from marsad.deskx import links

    monkeypatch.setattr(links, "rdap", lambda d: {"ok": False, "message": "x"})
    j = admin.post("/api/desk/link-check", json={"url": "http://127.0.0.1:9/x"}).json()
    assert j["hops"][0].get("error") and "عنوان داخلي" in j["hops"][0]["error"]


def test_link_attach_as_evidence(admin, site, monkeypatch):
    from marsad.deskx import links

    monkeypatch.setattr(links, "rdap", lambda d: {"ok": False, "message": "تعذّر"})
    cid = _claim(admin)
    r = admin.post("/api/desk/link-check/attach", json={"url": f"{site}/landing", "claim_id": cid})
    assert r.status_code == 200, r.text
    ev = admin.get(f"/api/claims/{cid}").json()["evidence"]
    assert any(e["grade"] == "مؤشر" and e["title"].startswith("فحص الرابط") for e in ev)


# ---------- 2. طقس ذلك اليوم ----------

def test_weather_open_meteo_default_and_attach(admin, site, monkeypatch):
    from marsad.deskx import weather

    monkeypatch.setattr(weather, "OM_ARCHIVE", f"{site}/v1/archive")
    monkeypatch.setattr(weather, "OM_RECENT", f"{site}/v1/forecast")
    cfg = admin.get("/api/admin/weather").json()
    assert cfg["source"] == "open-meteo" and "غير التجاري" in cfg["sources"]["open-meteo"]["terms"]
    dry = admin.post("/api/labs/weather", json={"lat": 32.0, "lon": 35.9, "date": "2025-12-20", "place": "وسط عمّان"}).json()
    assert dry["status"] == "ok" and dry["grade"] == "مؤشر قوي" and dry["verdict"].startswith("لم يُسجَّل هطول يُذكر في وسط عمّان يوم 20/12/2025")
    assert dry["source_name"].startswith("Open-Meteo") and dry["terms"] and any("Copernicus" in x["label"] for x in dry["links"])
    wet = admin.post("/api/labs/weather", json={"lat": 31.95, "lon": 35.93, "date": "2025-12-20", "claimed": "2025-12-20T10:00"}).json()
    assert "مطر غزير" in wet["verdict"] and wet["at_hour"] == 6.0 and 10 in wet["wet_hours"]
    cid = _claim(admin)
    r = admin.post("/api/labs/weather/attach", json={"lat": 32.0, "lon": 35.9, "date": "2025-12-20", "claim_id": cid})
    assert r.status_code == 200 and r.json()["grade"] == "مؤشر قوي"
    e = admin.get(f"/api/claims/{cid}").json()["evidence"][-1]
    assert e["title"].startswith("طقس ذلك اليوم")


def test_weather_offline_is_clear(admin, monkeypatch):
    from marsad.deskx import weather
    from marsad.monitor import fetch

    def boom(*a, **k):
        raise fetch.FetchError.of("dns", "x")

    monkeypatch.setattr(weather.fetch, "get", boom)
    j = admin.post("/api/labs/weather", json={"lat": 32.0, "lon": 35.9, "date": "2025-12-20"}).json()
    assert j["status"] == "offline" and "لا اتصال" in j["message"] and j["links"]
    assert admin.post("/api/labs/weather", json={"lat": 32.0, "lon": 35.9, "date": "2999-01-01"}).status_code == 422


def test_weather_era5_needs_key_and_key_is_encrypted(admin, make_client):
    r = admin.put("/api/admin/weather", json={"source": "era5"})
    assert r.status_code == 422 and "مفتاح" in r.json()["detail"]
    r = admin.put("/api/admin/weather", json={"source": "era5", "era5_key": "abcd1234-ffff-0000-1111-222233334444"})
    assert r.status_code == 200 and r.json()["source"] == "era5" and r.json()["era5_key"] is True
    assert "abcd1234-ffff" not in json.dumps(r.json())
    from marsad.db import get_engine
    from sqlalchemy import text

    with get_engine().connect() as conn:
        raw = json.dumps([row[0] for row in conn.execute(text("select value from system_settings"))], default=str)
    assert "abcd1234-ffff-0000" not in raw
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.put("/api/admin/weather", json={"source": "open-meteo"}).status_code == 403


def test_era5_csv_parse():
    from marsad.deskx import weather

    csv_ = "valid_time,tp,sf,t2m\n2025-12-20T08:00:00,0.002,0,280.15\n2025-12-20T09:00:00,0.003,0.001,279.15\n"
    daily, hourly = weather.parse_era5(csv_.encode(), "Asia/Amman")
    assert daily["precipitation"] == 5.0 and daily["snowfall"] == 1.0 and daily["tmax"] == 7.0
    assert hourly[0] == (11, 2.0)  # 08:00 UTC = 11:00 بتوقيت عمّان (+3 طوال السنة)


# ---------- 3. مكتب الانتخابات ----------

def test_election_speaker_link_page_internal_and_weekly(admin):
    cid = _claim(admin, "النائب فلان: البطالة انخفضت إلى النصف هذا العام", speaker="خالد العمري")
    d = admin.get(f"/api/claims/{cid}/desk").json()
    assert d["speaker"] is None
    s = admin.put(f"/api/claims/{cid}/speaker", json={"name": "خالد العمري"}).json()
    eid = s["entity_id"]
    assert admin.put(f"/api/speakers/{eid}", json={"role": "مرشح", "district": "عمّان الثالثة", "list_name": "قائمة النهضة"}).status_code == 200
    approve(admin, cid, "مضلل", "نسبة البطالة الرسمية 21٪ ولم تنخفض إلى النصف.")
    page = admin.get(f"/api/speakers/{eid}").json()
    assert page["district"] == "عمّان الثالثة" and page["claims"][0]["verdict"] == "مضلل" and "داخلي" in page["internal"]
    assert "score" not in json.dumps(page) and "pct" not in json.dumps(page)  # لا لوحة نتائج
    w = admin.get("/api/election/weekly").json()
    assert w["items"] and w["text"].splitlines()[2].startswith("• نسبة البطالة")  # الحقيقة أولًا
    assert admin.put("/api/speakers/%d" % eid, json={"role": "ملك"}).status_code == 422


def test_election_season_rule_iec_and_debate(admin):
    r = admin.put("/api/election/season", json={"name": "الانتخابات النيابية", "election_day": "2027-09-10", "silence_from": "2027-09-09"})
    assert r.status_code == 200 and r.json()["election_day_ar"] == "10/9/2027"
    assert admin.put("/api/election/season", json={"election_day": "2027-09-10", "silence_from": "2027-09-12"}).status_code == 422
    i1 = admin.post("/api/election/iec").json()
    i2 = admin.post("/api/election/iec").json()
    assert i1["created"] and not i2["created"] and i1["outlet_id"] == i2["outlet_id"]
    deb = admin.post("/api/election/debate", json={"title": "مناظرة الدائرة الثالثة", "speaker": "سارة الخطيب"}).json()
    sid = deb["id"]
    seg = admin.post(f"/api/live-sessions/{sid}/text", json={"text": "سنخفض ضريبة المبيعات إلى خمسة بالمئة خلال عام واحد"}).json()["segments"][0]
    c = admin.post(f"/api/live-sessions/{sid}/segments/{seg['id']}/claim", json={}).json()
    card = admin.get(f"/api/claims/{c['claim_id']}").json()
    assert card["speaker"] == "سارة الخطيب"
    assert admin.get(f"/api/claims/{c['claim_id']}/desk").json()["speaker"]["name"] == "سارة الخطيب"


# ---------- 4. من الميدان ----------

def _png():
    from PIL import Image

    b = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 10, 10)).save(b, "PNG")
    return b.getvalue()


def test_field_capture_sealed_location_idempotent(admin):
    cid = _claim(admin)
    raw = _png()
    sha = hashlib.sha256(raw).hexdigest()
    from datetime import datetime, timedelta, timezone

    recent = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()  # «مشاهدة مباشرة» لما وصل خلال ثلاث ساعات (K2)
    form = {"claim_id": str(cid), "device_sha": sha, "captured_at": recent, "lat": "31.95", "lon": "35.93",
            "accuracy": "12", "client_id": "abc-123"}
    r = admin.post("/api/field/capture", data=form, files={"file": ("ميدان.png", raw, "image/png")})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["sealed"] and not j["duplicate"]
    again = admin.post("/api/field/capture", data=form, files={"file": ("ميدان.png", raw, "image/png")}).json()
    assert again["duplicate"] and again["evidence_id"] == j["evidence_id"]
    ev = [e for e in admin.get(f"/api/claims/{cid}").json()["evidence"] if e["title"] == "مشاهدة مباشرة من الصحفي"]
    assert len(ev) == 1
    bad = admin.post("/api/field/capture", data={**form, "client_id": "x2", "device_sha": "0" * 64}, files={"file": ("b.png", raw, "image/png")}).json()
    assert bad["sealed"] is False
    pc = admin.get(f"/api/field/media/{j['media_id']}/public-copy")
    assert pc.status_code == 200 and pc.content[:4] == b"\x89PNG"
    assert admin.post("/api/field/capture", data={"device_sha": sha}, files={"file": ("b.png", raw, "image/png")}).status_code == 422


def test_field_public_copy_strips_exif():
    from PIL import Image

    from marsad.deskx import field

    b = io.BytesIO()
    im = Image.new("RGB", (20, 20), (1, 2, 3))
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"
    im.save(b, "JPEG", exif=exif)
    out = field.public_copy(b.getvalue())
    assert b"PhoneMaker" in b.getvalue() and b"PhoneMaker" not in out


# ---------- 5. نموذج البلاغات العام ----------

def test_public_tip_form_off_by_default_then_flow(admin, make_client):
    pub = make_client()
    r = pub.get("/public/tip")
    assert r.status_code == 404 and "غير متاحة" in r.text  # صفحة عربية لا JSON
    assert admin.put("/api/admin/public-pages", json={"tip_form": True}).json()["tip_form"] is True
    page = pub.get("/public/tip")
    assert page.status_code == 200 and "cookies" in page.text and "default-src 'none'" in page.headers["content-security-policy"]
    assert "set-cookie" not in page.headers
    r = pub.post("/public/tip", data={"text": "رسالة تقول إن الدوام معطل غدًا في كل المدارس", "contact": "0791234567"},
                 headers={"X-Marsad": ""}, follow_redirects=False)
    assert r.status_code == 303
    code = r.headers["location"].split("/")[-1].split("?")[0]
    assert code.startswith("W-")
    tips = admin.get("/api/tips").json()
    t = next(x for x in (tips["tips"] if isinstance(tips, dict) else tips) if x["code"] == code)
    assert t["can_reply"] and "0791234567" not in json.dumps(tips)
    st = pub.get(f"/public/tip/status/{code}")
    assert "وصل بلاغك" in st.text
    # البرنامج الآلي يملأ الحقل الخفي: لا يُحفظ شيء
    n = len(tips["tips"] if isinstance(tips, dict) else tips)
    pub.post("/public/tip", data={"text": "إعلان", "website": "http://spam"})
    tips2 = admin.get("/api/tips").json()
    assert len(tips2["tips"] if isinstance(tips2, dict) else tips2) == n


def test_public_tip_rate_limit_and_image_check(admin, make_client):
    from marsad.deskx import pages

    pages._RL.clear()
    admin.put("/api/admin/public-pages", json={"tip_form": True})
    pub = make_client()
    bad = pub.post("/public/tip", data={"text": "صورة"}, files={"image": ("x.png", b"not an image at all", "image/png")})
    assert bad.status_code == 422 and "الصور فقط" in bad.text
    codes = [pub.post("/public/tip", data={"text": f"بلاغ رقم {i} عن خبر متداول"}, follow_redirects=False).status_code for i in range(pages.TIP_PER_HOUR + 1)]
    assert codes[-1] == 429 and codes[0] == 303
    pages._RL.clear()


def test_web_tip_reply_shows_on_status_page(admin, make_client):
    from marsad.db import get_engine
    from marsad.models.tools import Tip
    from marsad.tools import tips as tp
    from sqlalchemy.orm import Session

    from marsad.deskx import pages

    pages._RL.clear()
    admin.put("/api/admin/public-pages", json={"tip_form": True})
    pub = make_client()
    code = pub.post("/public/tip", data={"text": "خبر عن رفع سعر الخبز"}, follow_redirects=False).headers["location"].split("/")[-1].split("?")[0]
    with Session(get_engine()) as db:
        t = db.query(Tip).filter(Tip.code == code).one()
        assert tp._send(db, t, "النتيجة: الخبر مضلل.")
        db.commit()
    assert "الخبر مضلل" in pub.get(f"/public/tip/status/{code}").text


# ---------- 6. المخاطر القانونية ----------

def test_legal_register_hold_blocks_retention(admin, make_client):
    from marsad.db import get_engine, utcnow
    from marsad.models.tools import Tip
    from sqlalchemy.orm import Session

    cid = _claim(admin, "شركة كذا تبيع لحومًا فاسدة")
    r = admin.post(f"/api/claims/{cid}/legal", data={"kind": "notice", "title": "إنذار من محامي الشركة", "hold": "true",
                                                     "received": "2026-12-20"},
                   files={"file": ("انذار.pdf", b"%PDF-1.4 legal notice", "application/pdf")})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert r.json()["hold"] and r.json()["has_file"] and r.json()["received"] == "20/12/2026"
    f = admin.get(f"/api/legal/{rid}/file")
    assert f.status_code == 200 and f.content == b"%PDF-1.4 legal notice"
    from marsad.core.paths import data_file
    from marsad.models.deskx import LegalRisk

    with Session(get_engine()) as db:
        row = db.get(LegalRisk, rid)
        assert b"legal notice" not in data_file(row.file_path).read_bytes()  # مشفّر على القرص
        old = utcnow() - timedelta(days=400)
        db.add_all([Tip(code="T-HELD01", text="x", status="claim", claim_id=cid, received_at=old),
                    Tip(code="T-FREE01", text="y", status="rejected", received_at=old)])
        db.commit()
    assert admin.put("/api/admin/pdpl/retention", json={"tips": 60}).status_code in (200, 404)
    from marsad import pdpl

    with Session(get_engine()) as db:
        pdpl.save_retention(db, None, {"tips": 60})
        pdpl.execute(db, None, "tips")
        db.commit()
        codes = {t.code for t in db.query(Tip).all()}
    assert "T-HELD01" in codes and "T-FREE01" not in codes
    assert admin.get(f"/api/claims/{cid}/desk").json()["held"] is True
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.put(f"/api/legal/{rid}", json={"hold": False}).status_code == 403
    assert admin.put(f"/api/legal/{rid}", json={"close": True}).json()["status"] == "closed"
    assert admin.get(f"/api/claims/{cid}/desk").json()["held"] is False
    assert admin.get("/api/legal").status_code == 200
    assert j.get("/api/legal").status_code == 403


def test_legal_on_case_requires_membership(admin, make_client):
    case = admin.post("/api/cases", json={"title": "تحقيق في عقود"}).json()
    r = admin.post(f"/api/cases/{case['id']}/legal", data={"kind": "complaint", "title": "شكوى"})
    assert r.status_code == 200
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.get(f"/api/cases/{case['id']}/legal").status_code == 404


# ---------- 7. الحدث الجاري ----------

def test_crisis_room_links_entries_public_page(admin, make_client):
    cid = _claim(admin, "صور لانهيار جسر في الزرقاء بسبب المنخفض")
    e = admin.post("/api/crisis", json={"title": "منخفض 24 كانون الأول", "kind": "storm"}).json()
    eid = e["id"]
    v = admin.post(f"/api/crisis/{eid}/links", json={"kind": "claim", "ref_id": cid}).json()
    assert v["counts"]["claim"] == 1 and v["links"][0]["link"] == f"/claims/{cid}"
    assert admin.post(f"/api/crisis/{eid}/links", json={"kind": "claim", "ref_id": 99999}).status_code == 422
    admin.put(f"/api/crisis/{eid}", json={"known": "أغلقت الأمانة نفق الصويفية", "unknown": "انهيار الجسر"})
    v = admin.post(f"/api/crisis/{eid}/entries", json={"text": "لا صحة لانهيار جسر في الزرقاء، والصور من عام 2019. للتواصل 0791234567"}).json()
    xid = v["entries"][0]["id"]
    assert admin.put(f"/api/crisis/{eid}/public", json={"public": True}).status_code == 409  # الصفحات العامة متوقفة
    admin.put("/api/admin/public-pages", json={"verdict_pages": True})
    pv = admin.put(f"/api/crisis/{eid}/public", json={"public": True}).json()
    pub = make_client()
    html = pub.get(pv["public_path"]).text
    assert "لا تحديثات معتمدة بعد" in html  # غير المعتمد لا يظهر
    assert admin.post(f"/api/crisis/entries/{xid}/approve", json={}).status_code == 200
    html = pub.get(pv["public_path"]).text
    assert "لا صحة لانهيار جسر" in html and "0791234567" not in html
    pre = admin.get(f"/api/prepublish/claim/{cid}").json()
    assert any("حدث جارٍ" in h["text"] for i in pre["items"] for h in i["hints"])
    h = admin.get(f"/api/crisis/{eid}/handover").json()["text"]
    assert "ما لم يُتحقق منه بعد" in h and "انهيار الجسر" in h
    admin.put(f"/api/crisis/{eid}/public", json={"public": False})
    assert pub.get(pv["public_path"]).status_code == 404


# ---------- 8 و N-1. مقتطف المقال وصفحة «كيف تحققنا» ----------

def test_article_snippet_truth_first_with_claimreview(admin):
    cid = _claim(admin, "عاجل: رفع سعر الخبز إلى دينار غدًا")
    approve(admin, cid, "مفبرك", "لا قرار برفع سعر الخبز، ونفت الوزارة ذلك.")
    s = admin.get(f"/api/claims/{cid}/article-snippet").json()
    assert s["html"].startswith('<p class="marsad-verdict"><strong>مفبرك') and not s["has_claimreview"] and s["missing"]
    s = admin.get(f"/api/claims/{cid}/article-snippet", params={"url": "https://example.org/fact/1"}).json()
    assert s["has_claimreview"] and 'application/ld+json' in s["html"] and '"ClaimReview"' in s["html"]
    assert s["html"].index("مفبرك") < s["html"].index("يُتداول")
    assert admin.get(f"/api/claims/{cid}/article-snippet", params={"url": "http://127.0.0.1/x"}).status_code == 422
    from marsad.db import get_engine
    from marsad.models.claims import Verdict
    from sqlalchemy.orm import Session

    with Session(get_engine()) as db:
        assert all(v.published_url == "" for v in db.query(Verdict).all())  # الرابط الملصوق لا يُحفظ


def test_verdict_page_off_by_default_publish_revoke(admin, make_client):
    cid = _claim(admin, "فيديو لسقوط طائرة في العقبة")
    approve(admin, cid, "مضلل", "الفيديو من حادث في بلد آخر عام 2022.")
    d = admin.get(f"/api/claims/{cid}/desk").json()
    assert d["pages"]["verdict_pages"] is False and d["page"] is None
    assert admin.post(f"/api/claims/{cid}/public-page").status_code == 409
    admin.put("/api/admin/public-pages", json={"verdict_pages": True})
    p = admin.post(f"/api/claims/{cid}/public-page").json()
    assert p["active"] and len(p["path"].rsplit("/", 1)[-1]) >= 30
    pub = make_client()
    html = pub.get(p["path"]).text
    assert html.index("مضلل") < html.index("يُتداول") and "سجل التصحيحات" in html
    r = pub.get("/public/v/guessed-token")
    assert r.status_code == 404 and "غير متاحة" in r.text
    assert admin.delete(f"/api/claims/{cid}/public-page").status_code == 200
    assert "سُحب هذا الحكم" in pub.get(p["path"]).text
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.post(f"/api/claims/{cid}/public-page").status_code == 403


# ---------- 9 و10. سرعة الاستجابة وحق الرد ----------

def test_turnaround_internal_only(admin, make_client):
    cid = _claim(admin, "خبر عن إغلاق المدارس")
    admin.put(f"/api/claims/{cid}/workflow", json={"priority": "urgent"})
    approve(admin, cid)
    t = admin.get("/api/stats/turnaround").json()
    assert t["overall"]["n"] == 1 and t["by_priority"][0]["label"] == "عاجل" and t["urgent_sla"]["n"] == 1
    assert "لا يرتّب" in t["note"]
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.get("/api/stats/turnaround").status_code == 403


def test_right_of_reply_reminder_and_prepublish_hint(admin):
    cid = _claim(admin, "الوزير قال إن الرواتب ستتأخر شهرًا", speaker="وزير المالية")
    admin.post(f"/api/claims/{cid}/verdict", json={"label": "مفبرك", "evidence_grade": "مؤشر قوي", "explanation": "لم يصرّح الوزير بذلك."})
    d = admin.get(f"/api/claims/{cid}/desk").json()
    assert d["reply_right"]["needed"] and "لم يُسجَّل تواصل" in d["reply_right"]["message"]
    pre = admin.get(f"/api/prepublish/claim/{cid}").json()
    reply = next(i for i in pre["items"] if i["key"] == "reply")
    assert any("وزير المالية" in h["text"] for h in reply["hints"])
    assert any(x["id"] == cid for x in admin.get("/api/desk/reply-pending").json()["claims"])
    admin.put(f"/api/claims/{cid}/standards", json={"contact_result": "no_reply", "contact_channel": "phone"})
    assert admin.get(f"/api/claims/{cid}/desk").json()["reply_right"]["needed"] is False


def test_defamation_hint_suggests_lawyer_review_until_requested(admin):
    cid = _claim(admin, "مدير الشركة متورط في اختلاس أموال الصندوق")
    admin.post(f"/api/claims/{cid}/verdict", json={"label": "مضلل", "evidence_grade": "مؤشر قوي", "explanation": "لا دليل على اختلاس."})
    pre = admin.get(f"/api/prepublish/claim/{cid}").json()
    dfm = next(i for i in pre["items"] if i["key"] == "defamation")
    assert any("مراجعة محامٍ" in h["text"] for h in dfm["hints"])
    admin.post(f"/api/claims/{cid}/legal", data={"kind": "review", "title": "مراجعة", "review": "requested"})
    pre = admin.get(f"/api/prepublish/claim/{cid}").json()
    dfm = next(i for i in pre["items"] if i["key"] == "defamation")
    assert not any("مراجعة محامٍ" in h["text"] for h in dfm["hints"])
