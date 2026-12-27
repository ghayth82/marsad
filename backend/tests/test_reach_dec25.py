"""الوصول والتفاعل وقدرات التحقق الجديدة (25 ديسمبر، الجولة الثالثة — K6): معاينة المشاركة، «أرسلها لمن أرسلها لك»،
«هل ساعدك هذا؟» بأعداد مجمّعة فقط، «أثر هذا الحكم»، «من نحن ومنهجيتنا»، رمز التحقق على البطاقة، البحث العام واقتراحات
نموذج البلاغات، التنبيه المسبق، تصدير الصفحات العامة وحزمة الشركاء، وحجم الصفحات العامة؛ وأدوات المختبر الجديدة."""

import io
import zipfile
from datetime import datetime, timezone

import numpy as np
import pytest
from PIL import Image

from tests.conftest import invite_user
from tests.test_tools import approve

PHONE_UA = {"User-Agent": "Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"}


def _claim(c, text="فيديو لسقوط طائرة في العقبة اليوم، انشروها"):
    r = c.post("/api/claims", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _published(admin, text="فيديو لسقوط طائرة في العقبة اليوم، انشروها", why="الفيديو من حادث في بلد آخر عام 2022."):
    cid = _claim(admin, text)
    approve(admin, cid, "مضلل", why)
    admin.put("/api/admin/public-pages", json={"verdict_pages": True, "tip_form": True})
    r = admin.post(f"/api/claims/{cid}/public-page")
    assert r.status_code == 200, r.text
    return cid, r.json()["path"]


def test_verdict_page_og_definition_share_feedback_and_counts(admin, make_client):
    cid, path = _published(admin)
    pub = make_client()
    html = pub.get(path, headers=PHONE_UA).text
    assert 'property="og:title"' in html and 'og:locale" content="ar_AR"' in html and "twitter:card" in html
    assert "data-def" in html and "توحي بمعنى غير صحيح" in html  # تعريف «مضلل» تحت الحكم
    assert "أرسلها لمن أرسل لك الشائعة" in html and "/public/share/v/" in html
    assert "هل ساعدك هذا؟" in html and 'action="/public/feedback/v/' in html
    assert "<script" not in html.replace('type="application/ld+json"', "")  # لا JavaScript
    tok = path.rsplit("/", 1)[-1]
    r = pub.get(f"/public/share/v/{tok}/wa", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("https://wa.me/?text=")
    assert "c%3Dwa" in r.headers["location"]  # القناة في الرابط المشارك
    r = pub.post(f"/public/feedback/v/{tok}", data={"helpful": "yes", "where": "wa"}, follow_redirects=False)
    assert r.status_code == 303 and "thanks=1" in r.headers["location"]
    assert "شكرًا لك" in pub.get(r.headers["location"], headers=PHONE_UA).text
    pub.get(path + "?c=qr", headers=PHONE_UA)
    pub.get(path, headers={"User-Agent": "WhatsApp/2.23.20 A"})  # معاينة الرابط لا تُعدّ
    admin.get(path)  # ولا الزميل الداخل إلى البرنامج
    imp = admin.get(f"/api/reach/claims/{cid}").json()["impact"]
    assert imp["views"] == 3 and imp["helpful_yes"] == 1 and imp["shares"] == {"واتساب": 1}
    assert imp["via"] == {"رمز QR": 1} and imp["where"] == {"واتساب": 1}
    from marsad.db import get_engine
    from marsad.models.reach import ReachCount
    from sqlalchemy import inspect
    from sqlalchemy.orm import Session

    cols = {c["name"] for c in inspect(get_engine()).get_columns("reach_counts")}
    assert cols == {"id", "day", "scope", "ref", "metric", "n"}  # لا عنوان ولا جهاز ولا ملف تعريف
    with Session(get_engine()) as db:
        assert db.query(ReachCount).count() <= 8


def test_public_pages_stay_light(admin, make_client):
    """N15: الصفحات العامة دون 15 كيلوبايت، دون JavaScript ولا طلبات خارجية."""
    _cid, path = _published(admin)
    admin.put("/api/reach/settings", json={"about_page": True, "public_search": True})
    pub = make_client()
    for p in (path, "/public/tip", "/public/about", "/public/search?q=طائرة", "/public/check"):
        r = pub.get(p, headers=PHONE_UA)
        assert r.status_code == 200, p
        assert len(r.content) < 15 * 1024, (p, len(r.content))
        assert "<script src" not in r.text and "http://" not in r.text.split("</head>")[0].replace('content="http', "")
        for img in r.text.split("<img")[1:]:
            tag = img.split(">", 1)[0]
            assert 'loading="lazy"' in tag and "alt=" in tag and "width=" in tag


def test_about_page_off_by_default_then_methodology_and_glossary(admin, make_client):
    pub = make_client()
    assert pub.get("/public/about").status_code == 404
    assert admin.put("/api/transparency", json={"about": "فريق تحقق مستقل في عمّان."}).status_code == 200
    assert admin.put("/api/reach/settings", json={"about_page": True}).json()["about_page"] is True
    html = pub.get("/public/about").text
    assert "من نحن ومنهجيتنا" in html and "فريق تحقق مستقل" in html and "ماذا تعني أحكامنا" in html
    assert "مختلق عمدًا من أساسه" in html and "ولا دليل على أن أحدًا صنعه عمدًا" in html and "أدلة قوية" in html  # تعريف «مفبرك» ودرجات الأدلة
    j, _ = invite_user(admin, make_client, "j1@example.com", ["journalist"])
    assert j.put("/api/reach/settings", json={"about_page": False}).status_code == 403


def test_footer_links_on_public_pages(admin, make_client):
    _cid, path = _published(admin)
    admin.put("/api/reach/settings", json={"about_page": True})
    pub = make_client()
    html = pub.get("/public/tip").text
    assert "data-reach-foot" in html and 'href="/public/about">منهجيتنا' in html
    assert "صور الهاتف قد تحمل مكان التقاطها" in html and "نستعمله فقط لإخبارك بالنتيجة" in html  # N11


def test_card_code_and_public_check(admin, make_client):
    cid, _path = _published(admin)
    k = admin.post(f"/api/reach/claims/{cid}/card-code", json={"size": "square"}).json()
    assert len(k["code"]) == 7 and k["code"][3] == "-"
    assert admin.post(f"/api/reach/claims/{cid}/card-code", json={"size": "square"}).json()["code"] == k["code"]
    pub = make_client()
    html = pub.get("/public/check", params={"code": k["code"].lower()}).text
    assert "هذه البطاقة صادرة عنّا" in html and "الحكم الحالي: مضلل" in html
    assert "لا نعرف هذه البطاقة" in pub.get("/public/check", params={"code": "ZZZ-ZZZ"}).text


def test_alt_text_and_og_card(admin, make_client):
    cid, path = _published(admin)
    r = admin.get(f"/api/reach/claims/{cid}").json()
    assert r["alt"].startswith("بطاقة تحقق من ") and "«مضلل»" in r["alt"] and len(r["alt"]) <= 1000
    buf = io.BytesIO()
    Image.new("RGB", (1200, 630), "white").save(buf, "PNG")
    bad = io.BytesIO()
    Image.new("RGB", (100, 100), "white").save(bad, "PNG")
    assert admin.post(f"/api/reach/claims/{cid}/og-card", files={"file": ("c.png", bad.getvalue(), "image/png")}).status_code == 422
    assert admin.post(f"/api/reach/claims/{cid}/og-card", files={"file": ("c.png", buf.getvalue(), "image/png")}).status_code == 200
    pub = make_client()
    html = pub.get(path).text
    tok = path.rsplit("/", 1)[-1]
    assert f"/public/card/{tok}.png" in html and 'og:image:width" content="1200' in html
    r = pub.get(f"/public/card/{tok}.png")
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG"
    assert pub.get(f"/public/card/{tok}.png", headers={"If-None-Match": r.headers["etag"]}).status_code == 304


def test_public_search_off_by_default_and_tip_suggestions(admin, make_client):
    _cid, path = _published(admin, "انتشر فيديو لسقوط طائرة ركاب في مطار العقبة هذا الصباح")
    pub = make_client()
    assert pub.get("/public/search", params={"q": "طائرة"}).status_code == 404
    admin.put("/api/reach/settings", json={"public_search": True})
    html = pub.get("/public/search", params={"q": "فيديو سقوط طائرة ركاب في مطار العقبة"}).text
    assert "data-matches" in html and path in html and "مضلل" in html
    # نموذج البلاغ: «قد تكون هذه هي» قبل الإرسال، ثم «لا، أرسلها»
    r = pub.post("/public/tip", data={"text": "فيديو سقوط طائرة ركاب في مطار العقبة صباح اليوم"}, follow_redirects=False)
    assert r.status_code == 200 and "قد تكون هذه هي" in r.text and "لا، أرسلها" in r.text
    r = pub.post("/public/tip", data={"text": "فيديو سقوط طائرة ركاب في مطار العقبة صباح اليوم", "confirm": "1"}, follow_redirects=False)
    assert r.status_code == 303


def test_prebunk_library_draft_approve_public(admin, make_client):
    r = admin.get("/api/reach/prebunks").json()
    assert len(r["techniques"]) == 12 and all(t["check"] for t in r["techniques"])
    j, _ = invite_user(admin, make_client, "j2@example.com", ["journalist"])
    p = j.post("/api/reach/prebunks", json={"title": "قبل نتائج التوجيهي: روابط النتائج المزيفة", "technique": "short_link",
                                             "text": "كل عام تنتشر روابط تزعم عرض النتائج قبل موعدها، وتطلب رقم الهاتف 0791234567."}).json()
    assert p["status"] == "draft" and not p["path"]
    assert j.post(f"/api/reach/prebunks/{p['id']}/approve").status_code == 403
    admin.put("/api/admin/public-pages", json={"verdict_pages": True})
    p = admin.post(f"/api/reach/prebunks/{p['id']}/approve").json()
    assert p["status"] == "approved" and p["path"].startswith("/public/p/")
    o = admin.get(f"/api/reach/prebunks/{p['id']}/outputs").json()
    assert "تنبيه مسبق" in o["whatsapp"] and "0791234567" not in o["whatsapp"]
    html = make_client().get(p["path"]).text
    assert "رابط مختصر" in html and "كيف تتحقق بنفسك في دقيقة" in html and "0791234567" not in html
    assert admin.put(f"/api/reach/prebunks/{p['id']}", json={"title": "تعديل"}).status_code == 409


def test_prebunk_from_season(admin):
    r = admin.get("/api/reach/prebunks").json()
    from marsad.db import get_engine
    from marsad.models.observatory import SeasonRule
    from sqlalchemy.orm import Session

    with Session(get_engine()) as db:
        sid = db.query(SeasonRule).first().id
    p = admin.post(f"/api/reach/prebunks/from-season/{sid}").json()
    assert p["status"] == "draft" and p["title"].startswith("توقّعوا هذه الشائعات") and p["technique"]
    assert isinstance(r["upcoming"], list)


def test_static_export_relative_links_and_upload_state(admin):
    cid, path = _published(admin)
    admin.put("/api/reach/settings", json={"about_page": True})
    r = admin.post("/api/reach/static-export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(z.namelist())
    assert {f"verdicts/{cid}.html", "about.html", "index.html"} <= names
    page = z.read(f"verdicts/{cid}.html").decode()
    assert "مضلل" in page and "/public/feedback" not in page and 'href="/public/v/' not in page
    st = admin.get("/api/reach/static-export").json()
    assert st["exported"] and not st["uploaded"] and "لم تُرفع النسخة المصححة بعد" in st["message"]
    st = admin.post("/api/reach/static-export/uploaded").json()
    assert st["uploaded"] and st["message"] == ""


def test_republish_kit(admin):
    cid, _path = _published(admin)
    r = admin.post("/api/reach/republish-kit", params={"days": 7})
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert r.headers["x-marsad-count"] == "1" and f"{cid}/نص.txt" in z.namelist()
    assert "CC BY-SA 4.0" in z.read(f"{cid}/نص.txt").decode()


def test_x_counts_links_as_23(admin):
    from marsad.observatory import public_out

    assert public_out.x_len("نص https://news.example.org/" + "a" * 120) == len("نص ") + 23


def test_manipulation_cues():
    from marsad.reach import cues

    r = cues.find("عاجل: مصدر مطلع يؤكد كارثة، انشروها قبل الحذف! Forwarded many times")
    kinds = {s["kind"] for s in r["spans"]}
    assert {"urgency", "vague_source", "fear", "forward"} <= kinds and "ليست حكمًا" in r["note"]
    assert cues.find("افتتح الوزير المدرسة الجديدة صباح اليوم")["spans"] == []


# ---------- المختبر ----------

def _photo(seed=1, w=480, h=320):
    rng = np.random.default_rng(seed)
    base = np.zeros((h, w, 3), dtype=np.uint8)
    for _ in range(40):
        x, y = rng.integers(0, w - 40), rng.integers(0, h - 40)
        base[y:y + rng.integers(10, 60), x:x + rng.integers(10, 60)] = rng.integers(0, 255, 3)
    return Image.fromarray(base)


def _jpg(im, q=90):
    b = io.BytesIO()
    im.save(b, "JPEG", quality=q)
    return b.getvalue()


def test_compare_finds_crop_and_mirror():
    from marsad.labs import compare

    orig = _photo()
    sus = orig.crop((96, 0, 480, 320)).transpose(Image.FLIP_LEFT_RIGHT)
    r = compare.compare(_jpg(orig), _jpg(sus, 75))
    assert r["match"]["mirrored"] and any("اليسار" in f for f in r["findings"]) and any("عُكست" in f for f in r["findings"])
    assert r["grade"] == "مؤشر قوي" and set(r["images"]) == {"side", "diff", "flicker", "orig", "sus"}
    same = _jpg(orig)
    assert compare.compare(same, same)["grade"] == "قاطع"


def test_quant_tables_estimate_quality():
    from marsad.labs import compare

    q = compare.quant_tables(_jpg(_photo(), 75))
    assert q["available"] and abs(q["quality"] - 75) <= 2 and q["standard"]
    assert compare.ghost_map(_jpg(_photo()))["image"][:4] == b"\x89PNG"
    assert compare.noise_map(_jpg(_photo()))["grade"] == "لا يكفي"


def test_compare_and_forensics_api(admin):
    ids = []
    for raw in (_jpg(_photo(3)), _jpg(_photo(3).crop((0, 0, 400, 320)), 70)):
        r = admin.post("/api/labs/media", files={"file": ("p.jpg", raw, "image/jpeg")})
        assert r.status_code == 200, r.text
        ids.append(r.json()["id"])
    r = admin.post("/api/labs/compare", data={"a": ids[0], "b": ids[1]}).json()
    assert r["grade"] in ("مؤشر قوي", "مؤشر") and len(r["files"]["side"]) == 64
    assert admin.get(f"/api/labs/files/{r['files']['diff']}").status_code == 200
    f = admin.post(f"/api/labs/media/{ids[1]}/forensics").json()
    assert f["quant"]["available"] and f["ghost"]["sha"] and f["noise"]["sha"]


def test_shadow_ring_amman():
    from marsad.labs import place_time, shadow

    when = datetime(2026, 6, 21, 9, 0, tzinfo=timezone.utc)
    el = place_time.sun_position(31.95, 35.93, when)["elevation"]
    import math

    r = shadow.locate([{"when_utc": when, "height": 1.0, "shadow": 1 / math.tan(math.radians(el))}])
    assert any(c["name"] == "عمّان" for c in r["cities"]) and r["grade"] == "مؤشر"


def test_youtube_thumbnails():
    from marsad.reach import youtube

    r = youtube.thumbnails("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10")
    assert r["video_id"] == "dQw4w9WgXcQ" and r["thumbnails"][0]["url"].startswith("https://i.ytimg.com/vi/dQw4w9WgXcQ/")
    html = '<script type="application/ld+json">{"@type":"VideoObject","uploadDate":"2019-01-02","name":"x"}</script>'
    assert youtube.page_facts(html)["upload_date"] == "2019-01-02"
    with pytest.raises(ValueError):
        youtube.thumbnails("https://example.org/v")


def test_landmarks_import_and_search(admin):
    osm = b"""<?xml version="1.0"?><osm>
<node id="1" lat="31.95000" lon="35.93000"><tag k="amenity" v="place_of_worship"/><tag k="religion" v="muslim"/><tag k="name" v="x"/></node>
<node id="2" lat="31.95100" lon="35.93050"><tag k="man_made" v="mast"/></node>
<node id="3" lat="31.95050" lon="35.92950"><tag k="amenity" v="fuel"/></node>
<node id="4" lat="32.50000" lon="35.90000"><tag k="amenity" v="place_of_worship"/><tag k="religion" v="muslim"/></node>
</osm>"""
    assert admin.post("/api/labs/landmarks/search", json={"q": "مسجد وبرج اتصالات"}).status_code == 409
    admin.put("/api/reach/settings", json={"landmarks": True})
    r = admin.post("/api/admin/landmarks/import", files={"file": ("jo.osm", osm, "application/xml")}).json()
    assert r["imported"] == 4
    r = admin.post("/api/labs/landmarks/search", json={"q": "مسجد وبرج اتصالات ومحطة وقود", "radius": 200}).json()
    assert len(r["results"]) == 1 and abs(r["results"][0]["lat"] - 31.95) < 0.01


def test_site_networks_groups():
    from marsad.reach import networks

    html = '<script>gtag("config","G-ABCDEF1234");fbq("init","123456789012345")</script><ins data-ad-client="ca-pub-1234567890123456">'
    kinds = {k for k, _v in networks.extract(html)}
    assert {"ga", "pixel", "adsense"} <= kinds


def test_podcast_rss_parse_and_windows():
    from marsad.reach import audio

    rss = b"""<rss><channel><item><title>\xd8\xad\xd9\x84\xd9\x82\xd8\xa9</title><guid>g1</guid>
<enclosure url="https://example.org/e1.mp3" type="audio/mpeg"/></item><item><title>x</title></item></channel></rss>"""
    eps = audio.parse_rss(rss)
    assert len(eps) == 1 and eps[0]["guid"] == "g1"
    assert audio.parse_windows("07:00-10:00, 18:30-19:00") == [(420, 600), (1110, 1140)]
    with pytest.raises(audio.AudioError):
        audio.parse_windows("10-7")


def test_audio_sources_api(admin):
    r = admin.post("/api/reach/audio-sources", json={"title": "برنامج الصباح", "url": "https://radio.example.org/live", "kind": "stream"})
    assert r.status_code == 422  # البث يحتاج نافذة
    r = admin.post("/api/reach/audio-sources", json={"title": "برنامج الصباح", "url": "https://radio.example.org/live", "kind": "stream",
                                                     "windows": "07:00-10:00"})
    assert r.status_code == 200 and r.json()["kind_ar"] == "بث مباشر"
    assert admin.get("/api/reach/audio-sources").json()["sources"][0]["windows"] == "07:00-10:00"


def test_coordinated_links():
    from datetime import timedelta

    from marsad.campaigns import Post
    from marsad.reach import coord

    t0 = datetime(2026, 12, 25, 8, tzinfo=timezone.utc)
    posts = [Post(i, f"@acc{i}", "", "x", "", f"https://x.com/acc{i}/1", t0 + timedelta(minutes=i * 5),
                  f"شاهد قبل الحذف https://www.fake-news.example/story?utm_source=wa&id=7 {i}") for i in range(4)]
    out = coord.detect_links(posts, 6, 3, expand_short=False)
    assert len(out) == 1 and out[0]["tier"] == "link" and out[0]["link"] == "https://fake-news.example/story?id=7"


def test_tts_and_ai_detector_report_whats_missing(admin):
    s = admin.get("/api/reach/settings").json()
    assert s["tts_status"]["available"] is False and s["tts_status"]["reason"]
    assert s["ai_status"]["available"] is False and "متوقف" in s["ai_status"]["reason"]
    cid, _ = _published(admin)
    assert admin.post(f"/api/reach/claims/{cid}/voice").status_code == 409
