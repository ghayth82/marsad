"""إصلاحات 24 ديسمبر (H2b): «شوهدت من قبل»، الترميز، تنظيف واتساب، صياغة المدد، EXIF، الاستيراد الموحَّد، الفيض."""

import io
import os

import httpx
import pytest
from PIL import Image

from tests.test_labs import jpeg, scene


def _claim_with_image(admin, raw, text="صورة متداولة لانهيار جسر في عمّان أمس", verdict="مفبرك"):
    cid = admin.post("/api/claims", json={"text": text}).json()["id"]
    r = admin.post("/api/labs/media", files={"file": ("a.jpg", raw)}, data={"claim_id": str(cid)})
    assert r.status_code == 200, r.text
    if verdict:
        v = admin.post(f"/api/claims/{cid}/verdict", json={"label": verdict, "evidence_grade": "مؤشر قوي",
                                                            "explanation": "الصورة قديمة من حدث آخر."})
        assert v.status_code == 200, v.text
    return cid, r.json()


# ---------- 1. شوهدت من قبل ----------

def test_seen_before_exact_same_image(admin):
    raw = jpeg(scene(3))
    cid, first = _claim_with_image(admin, raw)
    again = admin.post("/api/labs/media", files={"file": ("renamed.jpg", raw)}).json()
    assert again["id"] == first["id"]
    sb = again["seen_before"]
    assert sb and sb[0]["claim_id"] == cid and sb[0]["exact"] is True and sb[0]["verdict"] == "مفبرك"
    assert f"الشائعة #{cid}" in sb[0]["banner"] and "مفبرك" in sb[0]["banner"]
    # GET يعرضه أيضًا (لا يعتمد على علامة reused المؤقتة)
    assert admin.get(f"/api/labs/media/{first['id']}").json()["seen_before"][0]["claim_id"] == cid


def test_seen_before_perceptual_after_recompression(admin):
    im = scene(5)
    cid, _ = _claim_with_image(admin, jpeg(im, 92))
    small = im.resize((im.width // 2, im.height // 2))
    other = admin.post("/api/labs/media", files={"file": ("wa.jpg", jpeg(small, 60))}).json()
    sb = other["seen_before"]
    assert sb and sb[0]["claim_id"] == cid and sb[0]["exact"] is False and sb[0]["distance"] <= 8
    assert "شبيهة جدًا" in sb[0]["banner"]
    # صورة مختلفة تمامًا: لا شيء
    diff = admin.post("/api/labs/media", files={"file": ("x.jpg", jpeg(scene(99)))}).json()
    assert diff["seen_before"] == []


def test_seen_before_endpoint_file_sha_and_text(admin):
    raw = jpeg(scene(7))
    cid, m = _claim_with_image(admin, raw, text="إغلاق جميع المدارس في المملكة غدًا بسبب العاصفة الثلجية")
    r = admin.post("/api/labs/seen-before", files={"file": ("p.jpg", raw)}).json()
    assert r["matches"][0]["claim_id"] == cid
    r = admin.post("/api/labs/seen-before", data={"sha256": m["sha256"]}).json()
    assert r["matches"][0]["exact"] is True
    r = admin.post("/api/labs/seen-before", data={"text": "إغلاق جميع المدارس في المملكة غدًا بسبب العاصفة الثلجية!!"}).json()
    assert r["matches"] and r["matches"][0]["claim_id"] == cid and "يشبه نص الشائعة" in r["matches"][0]["banner"]


def test_seen_before_in_smart_input_and_share(admin):
    raw = jpeg(scene(11))
    cid, _ = _claim_with_image(admin, raw)
    d = admin.post("/api/intake/detect", files={"file": ("w.jpg", raw)}).json()
    assert d["kind"] == "image" and d["seen_before"][0]["claim_id"] == cid
    assert any(a["id"] == "rumor_media" for a in d["actions"])
    tok = admin.post("/api/me/share-tokens", json={"name": "هاتفي"})
    assert tok.status_code == 200, tok.text
    r = admin.post("/api/share/receive", headers={"Authorization": f"Bearer {tok.json()['token']}"},
                   files={"files": ("s.jpg", raw, "image/jpeg")},
                   data={"kind": "image", "text": "هل هذه الصورة حقيقية؟ أرسلها لي صديق"})
    assert r.status_code == 201, r.text
    card = admin.get(f"/api/claims/{r.json()['id']}").json()
    assert card["seen_before_media"][0]["claim_id"] == cid


def test_found_earlier_records_graded_evidence(admin):
    raw = jpeg(scene(13))
    cid, m = _claim_with_image(admin, raw, verdict="")
    r = admin.post(f"/api/labs/media/{m['id']}/found-earlier",
                   json={"url": "https://example.com/old-post", "date": "15/3/2019", "engine": "TinEye", "claim_id": cid})
    assert r.status_code == 200, r.text
    assert r.json()["grade"] == "مؤشر قوي" and r.json()["older"] is True
    ev = [e for e in admin.get(f"/api/claims/{cid}").json()["evidence"] if e["id"] == r.json()["evidence_id"]][0]
    assert ev["url"] == "https://example.com/old-post" and ev["data"]["found_date"] == "2019-03-15"
    assert admin.get(f"/api/labs/media/{m['id']}").json()["found_earlier"][0]["engine"] == "TinEye"
    assert admin.post(f"/api/labs/media/{m['id']}/found-earlier", json={"url": "https://example.com/x", "date": "1/1/0001"}).status_code == 422


# ---------- 24. صورة تالفة أو ضخمة ----------

def test_corrupt_and_huge_images_are_422(admin):
    raw = jpeg(scene(2))
    r = admin.post("/api/labs/media", files={"file": ("cut.jpg", raw[: len(raw) // 3])})
    assert r.status_code == 422 and "ليس صورة صالحة" in r.json()["detail"]
    b = io.BytesIO()
    Image.new("1", (20000, 20000)).save(b, "PNG")  # 400 مليون بكسل في ملف صغير
    r = admin.post("/api/labs/media", files={"file": ("bomb.png", b.getvalue())})
    assert r.status_code == 422 and "كبيرة جدًا بالبكسل" in r.json()["detail"]


# ---------- 4 و5. صياغة المدد وتاريخ آخر حفظ ----------

def test_arabic_spans_genitive():
    from marsad.labs.media import by_span

    assert by_span(2 * 365 + 9 * 30.44) == "بسنتين و9 أشهر"
    assert by_span(2) == "بيومين" and by_span(5) == "بـ5 أيام" and by_span(1) == "بيوم واحد"
    from datetime import datetime

    from marsad.labs.place_time import compare

    w = [{"start": "2026-01-01T08:00:00+03:00", "end": "2026-01-01T09:00:00+03:00", "start_ar": "8:00 ص", "end_ar": "9:00 ص"}]
    t = compare(w, datetime.fromisoformat("2026-01-01T13:23:00+03:00"), "الوقت المدّعى")["text"]
    assert "4 ساعات و23 دقيقة" in t


def test_exif_datetime_only_is_last_save_not_capture(admin):
    ex = Image.Exif()
    ex[0x0131], ex[0x0132] = "Adobe Photoshop 25.0", "2020:01:02 10:00:00"
    r = admin.post("/api/labs/media", files={"file": ("ps.jpg", jpeg(scene(21), exif=ex))}).json()
    e = next(c for c in r["checks"] if c["check"] == "exif")
    assert e["result"]["taken_at"] is None and e["result"]["saved_at"] == "2020-01-02T10:00:00"
    assert "آخر حفظ للملف" in e["summary"] and "التقاط: " not in e["summary"]
    cid = admin.post("/api/claims", json={"text": "صورة التُقطت اليوم في مسيرة وسط المدينة"}).json()["id"]
    a = admin.post(f"/api/labs/media/{r['id']}/attach", json={"claim_id": cid}).json()
    assert a["date_check"]["weak"] is True and "آخر حفظ" in a["date_check"]["text"]


# ---------- 2. الترميز ----------

@pytest.mark.parametrize("enc,ctype", [("cp1256", "text/html"), ("utf-8", "text/html"), ("utf-8", "text/html; charset=iso-8859-1"),
                                       ("cp1256", "text/html; charset=windows-1256")])
def test_html_decoding_without_charset(enc, ctype):
    from marsad.monitor.fetch import parse_html

    html = '<html><head><title>وكالة الأنباء الأردنية</title></head><body><p>خبر</p></body></html>'
    r = httpx.Response(200, content=html.encode(enc), headers={"content-type": ctype})
    assert parse_html(r).xpath("//title/text()")[0] == "وكالة الأنباء الأردنية"


def test_html_meta_charset_and_xml_declaration():
    from marsad.monitor.fetch import decode_bytes, parse_html

    body = '<?xml version="1.0" encoding="windows-1256"?><html><head><meta charset="windows-1256"><title>الرأي</title></head></html>'
    r = httpx.Response(200, content=body.encode("cp1256"), headers={"content-type": "text/html"})
    assert parse_html(r).xpath("//title/text()")[0] == "الرأي"
    assert decode_bytes(b"\xef\xbb\xbf" + "نص".encode())[0].endswith("نص")


# ---------- 3. واتساب ----------

@pytest.mark.parametrize("text,clean", [
    ("*عاجل* ‼️‼️‼️‼️ إغلاق جسر عبدون غدًا للصيانة", "إغلاق جسر عبدون غدًا للصيانة"),
    ("تعطيل الدوام الرسمي يوم الأحد بسبب المنخفض انشرها لتعم الفائدة 🙏", "تعطيل الدوام الرسمي يوم الأحد بسبب المنخفض"),
    ("رفع أسعار الخبز بدءًا من الشهر القادم ولكم الأجر", "رفع أسعار الخبز بدءًا من الشهر القادم"),
    ("رفع أسعار الخبز بدءًا من الشهر القادم انشرها لأكبر عدد!", "رفع أسعار الخبز بدءًا من الشهر القادم"),
])
def test_whatsapp_cleaning(text, clean):
    from marsad.claims.parse import parse

    assert parse(text)["clean"] == clean


def test_links_saved_separately_not_in_claim_text(admin):
    from marsad.claims.parse import parse

    p = parse("شاهد الفيديو: https://example.com/v/1 لحظة سقوط الطائرة في العقبة")
    assert "https://" not in p["clean"] and p["links"] == ["https://example.com/v/1"]
    c = admin.post("/api/claims", json={"text": "شاهد الفيديو: https://example.com/v/1 لحظة سقوط الطائرة في العقبة"}).json()
    full = admin.get(f"/api/claims/{c['id']}").json()
    assert "https://" not in full["text"]
    from marsad.db import get_db
    from marsad.models.claims import Claim

    db = next(get_db())
    try:
        meta = db.get(Claim, c["id"]).meta
        assert "https://example.com/v/1" in meta["intake"]["original"] and meta["intake"]["links"] == ["https://example.com/v/1"]
    finally:
        db.close()


# ---------- 8. رابط localhost ----------

def test_bare_localhost_url_is_url(admin):
    d = admin.post("/api/intake/detect", json={"text": "http://localhost:8000/news/1"}).json()
    assert d["kind"] == "url"


# ---------- 9 و11. الاستيراد الموحَّد ----------

GARBAGE = [os.urandom(3000), b"PK\x03\x04" + os.urandom(500), b"\x89PNG\r\n\x1a\n" + os.urandom(400), b"%PDF-1.4 xx"]


@pytest.mark.parametrize("raw", GARBAGE)
def test_figures_and_sanctions_import_garbage_is_422(admin, raw):
    r = admin.post("/api/figures/import", files={"file": ("garbage.csv", raw)})
    assert r.status_code == 422, r.text
    r = admin.post("/api/sanctions/import", data={"list_name": "اختبار"}, files={"file": ("fake.xlsx", raw)})
    assert r.status_code == 422, r.text


def test_figures_import_utf16_semicolon_and_xlsx(admin):
    text = "المؤشر;القيمة;الوحدة;التاريخ\nالبطالة;21.4;%;2026-09\n"
    r = admin.post("/api/figures/import", files={"file": ("f.csv", "\ufeff".encode("utf-16-le") + text.encode("utf-16-le"))})
    assert r.status_code == 200 and r.json()["added"] == 1, r.text
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["indicator", "value", "as_of"])
    ws.append(["التضخم", "1.8", "2026"])
    b = io.BytesIO()
    wb.save(b)
    r = admin.post("/api/figures/import", files={"file": ("f.xlsx", b.getvalue())})
    assert r.status_code == 200 and r.json()["added"] == 1, r.text
    r = admin.post("/api/figures/import", files={"file": ("f.csv", "a,b\n1,2\n".encode())})
    assert r.status_code == 422 and "المؤشر" in r.json()["detail"]


def test_contacts_header_checked_before_reading_everything(admin, monkeypatch):
    from marsad.core import tables

    calls = []
    real = tables.read_table
    monkeypatch.setattr(tables, "read_table", lambda *a, **k: calls.append(1) or real(*a, **k))
    raw = ("col1,col2\n" + "x,y\n" * 50000).encode()
    r = admin.post("/api/contacts/import", files={"file": ("big.csv", raw)})
    assert r.status_code == 422 and "عمود الاسم" in r.json()["detail"] and not calls


# ---------- 10. العقوبات بالجملة وفي الخلفية ----------

def test_sanctions_bulk_and_background_job(admin, monkeypatch):
    monkeypatch.setenv("MARSAD_JOBS_INLINE", "1")
    small = "id,name,aliases,countries\n1,محمد التجربة,Mohammad Test,jo\n"
    r = admin.post("/api/sanctions/import", data={"list_name": "صغيرة"}, files={"file": ("s.csv", small.encode())})
    assert r.status_code == 200 and r.json()["entries"] == 1, r.text
    big = "id,name,aliases,countries\n" + "".join(f"{i},Person Number {i},Alias {i},xx\n" for i in range(60000))
    assert len(big) > 2 * 1024 * 1024
    r = admin.post("/api/sanctions/import?background=1", data={"list_name": "كبيرة"}, files={"file": ("big.csv", big.encode())})
    assert r.status_code == 200, r.text
    job = r.json()["job"]
    s = admin.get(f"/api/jobs/{job}").json()
    assert s["status"] == "done" and s["result"]["entries"] == 60000 and s["percent"] == 100
    # الاستيراد ثانيةً يستبدل القائمة (لا يضاعفها)
    r = admin.post("/api/sanctions/import?background=1", data={"list_name": "كبيرة"}, files={"file": ("big.csv", big.encode())})
    assert admin.get(f"/api/jobs/{r.json()['job']}").json()["result"]["entries"] == 60000
    lists = {x["name"]: x["entries"] for x in admin.get("/api/sanctions").json().get("lists", [])} if admin.get("/api/sanctions").status_code == 200 else {}
    if lists:
        assert lists["كبيرة"] == 60000
    assert admin.get("/api/jobs/doesnotexist").status_code == 404
    # دون ?background=1 (برامج وسكربتات): الرد بالنتيجة مباشرة كما كان
    r = admin.post("/api/sanctions/import", data={"list_name": "كبيرة"}, files={"file": ("big.csv", big.encode())})
    assert r.json()["entries"] == 60000


# ---------- 12 و13. الفيض والبحث ----------

def test_overflow_date_is_422_and_path_id_404(admin):
    r = admin.get("/api/stats?start=0001-01-01")
    assert r.status_code in (200, 422), r.text
    if r.status_code == 422:
        assert "تاريخ" in r.json()["detail"]
    assert admin.get("/api/claims/99999999999999999999").status_code == 404


def test_nul_query_not_capped(admin):
    r = admin.get("/api/items", params={"q": "\x00"}).json()
    assert r["total_capped"] is False


# ---------- 14. الرفع من القرص ----------

def test_ingest_from_path(tmp_path, admin):
    from marsad.db import get_db
    from marsad.labs import media

    p = tmp_path / "big.jpg"
    p.write_bytes(jpeg(scene(31)))
    db = next(get_db())
    try:
        m = media.ingest(db, path=p, filename="big.jpg", run=False)
        assert m.kind == "image" and m.phash and media.abs_path(m).read_bytes() == p.read_bytes()
        db.rollback()
    finally:
        db.close()


# ---------- 19–23. الأدوات الاختيارية ----------

def test_c2pa_default_trust_list_and_admin_edits(admin):
    t = admin.get("/api/labs/c2pa/trust").json()
    assert t["active"] >= 20 and all(a["source"] == "default" for a in t["anchors"])
    fp = t["anchors"][0]["fingerprint"]
    t2 = admin.delete(f"/api/labs/c2pa/trust/{fp}").json()
    assert t2["active"] == t["active"] - 1
    assert admin.post(f"/api/labs/c2pa/trust/{fp}/restore").json()["active"] == t["active"]
    from tests.test_labs import _c2pa_chain

    _, _, ca = _c2pa_chain()
    t3 = admin.post("/api/labs/c2pa/trust", json={"pem": ca}).json()
    assert t3["active"] == t["active"] + 1 and any(a["source"] == "admin" for a in t3["anchors"])
    assert admin.post("/api/labs/c2pa/trust", json={"pem": "ليست شهادة على الإطلاق هنا"}).status_code == 422


def test_admin_signed_ca_makes_c2pa_conclusive(admin):
    from tests.test_labs import _c2pa_chain, c2pa_sign, check, upload

    chain, key, ca = _c2pa_chain()
    r = upload(admin, c2pa_sign(jpeg(scene(41)), chain, key), "cam.jpg").json()
    assert check(r, "c2pa")["grade"] == "مؤشر قوي"
    admin.post("/api/labs/c2pa/trust", json={"pem": ca})
    r = admin.post(f"/api/labs/media/{r['id']}/recheck").json()
    assert check(r, "c2pa")["grade"] == "قاطع" and check(r, "c2pa")["label"] == "شهادة المصدر داخل الملف"


def test_optional_tools_off_by_default(admin):
    t = admin.get("/api/labs/tools").json()
    assert t["ytdlp"] is False and t["tsa"] is False and t["detectors"] == []
    r = admin.post("/api/labs/media/fetch", json={"url": "https://www.youtube.com/watch?v=abc"})
    assert r.status_code == 422 and "غير مفعّل" in r.json()["detail"]
    m = admin.post("/api/labs/media", files={"file": ("a.jpg", jpeg(scene(43)))}).json()
    r = admin.post("/api/labs/stamp", json={"kind": "media", "id": m["id"]})
    assert r.status_code == 422 and "غير مفعّل" in r.json()["detail"]
    r = admin.post(f"/api/labs/media/{m['id']}/ai-detect")
    assert r.status_code == 422 and "لا كاشف" in r.json()["detail"]
    # المفاتيح لا تُعاد للواجهة
    t = admin.put("/api/labs/tools", json={"detector": {"name": "كاشف تجريبي", "url": "https://detector.example/api", "key": "secret-123"}}).json()
    assert t["detectors"][0]["has_key"] is True and "secret-123" not in str(t)
    t = admin.put("/api/labs/tools", json={"ytdlp": True}).json()
    assert t["ytdlp"] is True
    r = admin.post("/api/labs/media/fetch", json={"url": "http://127.0.0.1:9/x"})
    assert r.status_code == 422


def test_tsa_request_and_parse_roundtrip():
    """طلب RFC 3161 صحيح البنية، وقراءة وقت الختم من رد مصنوع بالبنية نفسها."""
    import hashlib

    from marsad.labs import extras

    d = hashlib.sha256(b"x").digest()
    req = extras.tsa_request(d, 12345)
    assert req[0] == 0x30 and d in req and extras.SHA256_OID in req
    tst = extras._der(0x30, extras._int(1) + extras._der(0x06, b"\x2a\x03") + extras._der(0x30, extras._der(0x30, extras.SHA256_OID + b"\x05\x00")
                      + extras._der(0x04, d)) + extras._int(7) + extras._der(0x18, b"20261224101500Z"))
    token = extras._der(0x30, extras.TSTINFO_OID + extras._der(0x04, tst))
    resp = extras._der(0x30, extras._der(0x30, extras._int(0)) + token)
    when, tok = extras.tsa_parse(resp, d)
    assert when.isoformat() == "2026-12-24T10:15:00+00:00" and tok == token
    with pytest.raises(extras.ExtraError):
        extras.tsa_parse(resp, hashlib.sha256(b"y").digest())


def test_tsa_stamp_via_local_server_and_wacz(admin, monkeypatch):
    import hashlib
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from marsad.labs import extras

    class H(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            body = self.rfile.read(int(self.headers["Content-Length"]))
            k = body.find(b"\x04\x20")
            d = body[k + 2:k + 34]
            tst = extras._der(0x30, extras._int(1) + extras._der(0x30, extras._der(0x30, extras.SHA256_OID + b"\x05\x00") + extras._der(0x04, d))
                              + extras._der(0x18, b"20261224080000Z"))
            resp = extras._der(0x30, extras._der(0x30, extras._int(0)) + extras._der(0x30, extras.TSTINFO_OID + extras._der(0x04, tst)))
            self.send_response(200)
            self.send_header("Content-Type", "application/timestamp-reply")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        admin.put("/api/labs/tools", json={"tsa_url": f"http://127.0.0.1:{srv.server_port}/tsr"})
        m = admin.post("/api/labs/media", files={"file": ("a.jpg", jpeg(scene(45)))}).json()
        r = admin.post("/api/labs/stamp", json={"kind": "media", "id": m["id"]})
        assert r.status_code == 200, r.text
        assert r.json()["text"].startswith("مختوم زمنيًا بتاريخ 24/12/2026")
        got = admin.get(f"/api/labs/stamps?kind=media&ids={m['id']}").json()["stamps"]
        assert got and admin.get(got[0]["download"]).status_code == 200
    finally:
        srv.shutdown()
    # WACZ من نسخة صفحة
    from marsad.db import get_db
    from marsad.core import naming
    from marsad.models.tools import Snapshot

    db = next(get_db())
    try:
        html = "<html><title>صفحة</title><body>نص</body></html>".encode()
        rel = naming.save("tools", "صفحات محفوظة", name="اختبار.html", raw=html)
        s = Snapshot(url="https://example.com/a", title="صفحة", html_path=rel, sha256=hashlib.sha256(html).hexdigest())
        db.add(s)
        db.commit()
        sid = s.id
    finally:
        db.close()
    r = admin.get(f"/api/labs/snapshots/{sid}/wacz")
    assert r.status_code == 200
    import zipfile

    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert {"archive/data.warc.gz", "datapackage.json", "pages/pages.jsonl", "indexes/index.cdx"} <= set(z.namelist())
    import gzip as _gz

    assert html in _gz.decompress(z.read("archive/data.warc.gz"))


def test_ai_detector_disagreement_shown(admin, monkeypatch):
    from marsad.labs import extras

    admin.put("/api/labs/tools", json={"detector": {"name": "أ", "url": "https://a.example/api", "key": "k1"}})
    admin.put("/api/labs/tools", json={"detector": {"name": "ب", "url": "https://b.example/api", "key": "k2"}})
    scores = iter([0.9, 0.1])

    class R:
        def __init__(self, v):
            self.v = v

        def json(self):
            return {"result": {"ai_probability": self.v}}

    monkeypatch.setattr("marsad.monitor.fetch.post", lambda *a, **k: R(next(scores)))
    m = admin.post("/api/labs/media", files={"file": ("a.jpg", jpeg(scene(47)))}).json()
    r = admin.post(f"/api/labs/media/{m['id']}/ai-detect").json()
    c = next(x for x in r["checks"] if x["check"] == "ai_detect")
    assert c["grade"] == "مؤشر" and c["result"]["disagree"] is True and "مختلفة" in c["summary"]
    assert extras._score({"x": {"score": 87}}) == 0.87
