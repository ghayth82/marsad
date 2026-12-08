"""أدوات التحقق البصري (إضافات 8 ديسمبر، الفريق ز1): البحث العكسي، لقطات الفيديو، «المكان والوقت»."""

import shutil
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from tests.conftest import invite_user
from marsad.labs import place_time as pt
from marsad.labs import reverse

need_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg غير مثبت")

AMMAN = (31.9539, 35.9106)

# قيم مرجعية من خوارزمية NREL SPA (pvlib 0.16، الطريقة nrel_numpy) — وهي مرجع NOAA نفسه بفرق أقل من 0.01°.
# (الوقت بتوقيت غرينتش، خط العرض، خط الطول، الارتفاع الظاهر مع الانكسار، الاتجاه من الشمال)
REFERENCE = [
    ("2026-03-20T06:00", *AMMAN, 28.293, 109.799),
    ("2026-06-21T09:30", *AMMAN, 81.298, 167.549),
    ("2026-12-21T12:00", *AMMAN, 24.625, 216.776),
    ("2026-09-15T15:15", *AMMAN, 5.173, 270.240),
    ("2026-01-15T07:30", *AMMAN, 27.824, 143.948),
    ("2026-07-04T14:00", 29.53, 35.0, 32.999, 279.453),  # العقبة
    ("2025-10-01T04:45", *AMMAN, 14.880, 103.581),
]


@pytest.mark.parametrize("when,lat,lon,elev,az", REFERENCE)
def test_suncalc_matches_reference(when, lat, lon, elev, az):
    s = pt.sun_position(lat, lon, datetime.fromisoformat(when).replace(tzinfo=timezone.utc))
    assert abs(s["elevation"] - elev) < 0.5
    assert abs((s["azimuth"] - az + 180) % 360 - 180) < 0.5
    assert s["shadow_azimuth"] == pytest.approx((s["azimuth"] + 180) % 360, abs=0.01)


def test_refraction_and_night():
    assert pt.refraction(45) < 0.02 and 0.4 < pt.refraction(0) < 0.6 and pt.refraction(-5) == 0
    night = pt.sun_position(*AMMAN, datetime(2026, 6, 21, 22, 0, tzinfo=timezone.utc))
    assert night["daylight"] is False and night["shadow_per_meter"] is None


def test_shadow_length_gives_morning_and_afternoon():
    # ظل بطول الجسم ⇐ الشمس على ارتفاع 45°: مرة صباحًا ومرة بعد الظهر
    r = pt.possible_times(*AMMAN, date(2026, 6, 21), "Asia/Amman", shadow_ratio=1.0)
    assert r["want_elevation"] == 45.0 and len(r["windows"]) == 2
    am, pm = (datetime.fromisoformat(w["best"]) for w in r["windows"])
    assert am.hour == 9 and pm.hour == 16  # الزوال في عمّان نحو 12:39 (غرينتش+3)
    for w in r["windows"]:
        assert abs(w["sun"]["elevation"] - 45) < 1.5


def test_shadow_direction_and_length_pick_one_window():
    # ظل نحو الغرب وطوله ضعف الجسم: صباحًا فقط
    r = pt.possible_times(*AMMAN, date(2026, 3, 20), "Asia/Amman", shadow_azimuth=280, shadow_ratio=2.0)
    assert len(r["windows"]) == 1
    best = datetime.fromisoformat(r["windows"][0]["best"])
    assert best.hour < 12 and best.utcoffset().total_seconds() == 3 * 3600
    # الاتجاه وحده: ظل نحو الشمال تقريبًا = قرب الزوال
    noon = pt.possible_times(*AMMAN, date(2026, 3, 20), "Asia/Amman", shadow_azimuth=0, precision="دقيق")
    assert len(noon["windows"]) == 1 and 11 <= datetime.fromisoformat(noon["windows"][0]["best"]).hour <= 12
    # ظل نحو الجنوب في عمّان مستحيل (الشمس لا تكون شمالًا ظهرًا)؛ في الصيف قد تكون شمال الشرق صباحًا فقط بعيدًا عن الجنوب
    assert pt.possible_times(*AMMAN, date(2026, 12, 21), "Asia/Amman", shadow_azimuth=180, precision="دقيق")["windows"] == []


def test_compare_claimed_time_and_full_analysis():
    r = pt.analyze(*AMMAN, "2026-06-21", "Asia/Amman", shadow_ratio=1.0, claimed="2026-06-21T13:00", exif_time="2026-06-21 09:15:00")
    assert r["grade"] == "مؤشر" and r["grade_text"] == "مؤشر (لا يكفي وحده للحكم)"
    claimed, exif = r["comparisons"]
    assert claimed["inside"] is False and claimed["minutes"] > 30 and "خارج" in claimed["text"]
    assert exif["inside"] is True and "ضمن" in exif["text"]
    assert any("SunCalc" in s for s in r["steps"]) and r["map"].startswith("https://www.openstreetmap.org/")
    assert r["day"]["sunrise"].endswith("ص") and r["day"]["sunset"].endswith("م")
    with pytest.raises(pt.PlaceTimeError):
        pt.analyze(*AMMAN, "2026-06-21", "Asia/Amman")  # لا ظل
    with pytest.raises(pt.PlaceTimeError):
        pt.analyze(*AMMAN, "2026-06-21", "Mars/Olympus", shadow_ratio=1)
    with pytest.raises(pt.PlaceTimeError):
        pt.analyze(95, 35, "2026-06-21", shadow_ratio=1)


@pytest.mark.parametrize("text,expected", [
    ("https://www.google.com/maps/place/Amman/@31.9539494,35.910635,13z/data=!3m1!4b1!4m6!3m5!1s0x15!8m2!3d31.9539494!4d35.910635", (31.9539494, 35.910635)),
    ("https://www.google.com/maps/@31.95,35.93,15z", (31.95, 35.93)),
    ("https://maps.google.com/?q=31.9454,35.9284", (31.9454, 35.9284)),
    ("https://www.google.com/maps/search/?api=1&query=29.53%2C35.0", (29.53, 35.0)),
    ("https://www.openstreetmap.org/?mlat=31.95&mlon=35.93#map=16/31.95/35.93", (31.95, 35.93)),
    ("https://www.openstreetmap.org/#map=17/32.55603/35.85117", (32.55603, 35.85117)),
    ("https://maps.apple.com/?ll=31.95,35.91&q=Amman", (31.95, 35.91)),
    ("https://maps.apple.com/?address=Amman&coordinate=31.9,35.9", (31.9, 35.9)),
    ("31.95, 35.93", (31.95, 35.93)),
    ("31.95،35.93", (31.95, 35.93)),
    ("-33.86 151.21", (-33.86, 151.21)),
])
def test_parse_map_links(text, expected):
    assert pt.parse_location(text) == pytest.approx(expected)


@pytest.mark.parametrize("text", ["", "عمّان", "https://maps.app.goo.gl/abc123", "https://www.google.com/maps/place/Amman", "95, 200"])
def test_parse_map_links_rejects(text):
    assert pt.parse_location(text) is None


def test_reverse_links_only_for_public_urls():
    assert len(reverse.links("https://example.com/a b.jpg")) == 4
    g = reverse.links("https://example.com/x.jpg?a=1&b=2")[0]
    assert g["name"] == "Google Lens" and "url=https%3A%2F%2Fexample.com%2Fx.jpg%3Fa%3D1%26b%3D2" in g["url"]
    for bad in ("http://127.0.0.1:8000/x.jpg", "http://localhost/x.jpg", "http://192.168.1.4/x.jpg", "file:///c:/x.jpg",
                "http://intranet/x.jpg", "http://server.local/x.jpg", "javascript:alert(1)", ""):
        assert reverse.links(bad) == [], bad
    assert {e["key"] for e in reverse.ENGINES} == {"google", "yandex", "tineye", "bing"}
    assert all(e["upload"].startswith("https://") and e["howto"] for e in reverse.ENGINES)


# ---------- الواجهة البرمجية ----------

def test_place_time_api_and_attach(admin, make_client):
    body = {"lat": AMMAN[0], "lon": AMMAN[1], "date": "2026-06-21", "tz": "Asia/Amman", "shadow_ratio": 1.0, "claimed": "2026-06-21T13:00"}
    r = admin.post("/api/labs/place-time", json=body)
    assert r.status_code == 200, r.text
    assert len(r.json()["windows"]) == 2 and r.json()["comparisons"][0]["inside"] is False
    assert admin.post("/api/labs/place-time", json={**body, "shadow_ratio": None}).status_code == 422
    assert admin.post("/api/labs/place-time", json={**body, "lat": 120}).status_code == 422
    assert admin.post("/api/labs/place-time", json={**body, "date": "غدًا"}).status_code == 422
    assert admin.post("/api/labs/place-time", json={**body, "tz": "../../etc/passwd"}).status_code == 422
    cid = admin.post("/api/claims", json={"text": "صورة لطابور طويل أمام مخبز في عمّان ظهر اليوم"}).json()["id"]
    a = admin.post("/api/labs/place-time/attach", json={**body, "claim_id": cid})
    assert a.status_code == 200, a.text
    assert a.json()["grade_text"] == "مؤشر (لا يكفي وحده للحكم)"
    ev = next(e for e in admin.get(f"/api/claims/{cid}").json()["evidence"] if e["id"] == a.json()["evidence_id"])
    assert ev["grade"] == "مؤشر" and ev["is_conclusive"] is False and ev["data"]["place_time"]["steps"]
    assert ev["data"]["place"] == {"lat": AMMAN[0], "lon": AMMAN[1]} and "gps" not in ev["data"] and "خارج" in ev["note"]
    assert admin.post("/api/labs/place-time/attach", json={**body, "claim_id": 999999}).status_code == 404
    log = admin.get("/api/admin/audit", params={"action": "labs.place_time"})
    if log.status_code == 200:
        assert "labs.place_time" in log.text or "المكان والوقت" in log.text
    tr, _ = invite_user(admin, make_client, "tr@example.com", ["trainee"])
    assert tr.post("/api/labs/place-time", json=body).status_code == 403
    assert tr.post("/api/labs/place-time/attach", json={**body, "claim_id": cid}).status_code == 403


@need_ffmpeg
def test_keyframes_named_regrid_and_attach(admin, tmp_path):
    from PIL import Image

    for n, color in enumerate([(200, 30, 30), (30, 160, 60), (40, 60, 210)]):
        im = Image.new("RGB", (320, 240), color)
        im.paste((255, 255, 255), (40 + n * 60, 60, 120 + n * 60, 160))
        im.save(tmp_path / f"f{n}.png")
    vid = tmp_path / "مشهد الطوفان.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", "1/3", "-i", str(tmp_path / "f%d.png"), "-vf", "fps=10,format=yuv420p",
                    "-c:v", "libx264", "-preset", "veryfast", str(vid)], check=True)
    r = admin.post("/api/labs/media", files={"file": (vid.name, vid.read_bytes())})
    assert r.status_code == 200, r.text
    m = r.json()
    kf = next(c for c in m["checks"] if c["check"] == "keyframes")["result"]
    frames = kf["frames"]
    assert 3 <= len(frames) <= 12 and frames[0]["t"] == 0 and frames[0]["reason"] == "بداية الفيديو"
    assert any(f["reason"] == "تغيّر مشهد" for f in frames)
    # اللقطات محفوظة بأسماء مفهومة تحت «الصور والفيديو/…/لقطات من الفيديو»
    from marsad.core.paths import ensure_storage

    saved = list((ensure_storage().root / "الصور والفيديو").rglob("لقطات من الفيديو/لقطة - مشهد الطوفان عند *.jpg"))
    assert len(saved) >= 3
    img = admin.get(f"/api/labs/files/{frames[1]['sha256']}")
    assert img.status_code == 200 and img.content[:2] == b"\xff\xd8"
    # فيديو متحرك 30 ثانية: تلقائيًا لقطة كل 3 ثوانٍ؛ بفاصل ثانية واحدة يُقصّ إلى 12 لقطة موزعة، ولا تتكرر السجلات
    mov = tmp_path / "moving.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=30:size=320x240:rate=10", "-pix_fmt", "yuv420p",
                    "-c:v", "libx264", "-preset", "veryfast", str(mov)], check=True)
    mv = admin.post("/api/labs/media", files={"file": (mov.name, mov.read_bytes())}).json()
    auto = next(c for c in mv["checks"] if c["check"] == "keyframes")["result"]
    assert auto["every"] == 3 and 8 <= len(auto["frames"]) <= 12
    r2 = admin.post(f"/api/labs/media/{mv['id']}/keyframes", json={"every": 1})
    assert r2.status_code == 200, r2.text
    kf2 = next(c for c in r2.json()["checks"] if c["check"] == "keyframes")["result"]
    assert len(kf2["frames"]) == 12 and kf2["frames"][0]["t"] == 0 and kf2["frames"][-1]["t"] > 25 and kf2["every"] == 1
    assert len([c for c in r2.json()["checks"] if c["check"] == "keyframes"]) == 1
    assert admin.post(f"/api/labs/media/{m['id']}/keyframes", json={"every": 0.1}).status_code == 422
    # أرفق لقطة دليلًا
    cid = admin.post("/api/claims", json={"text": "فيديو للفيضان في وسط البلد أمس"}).json()["id"]
    k = frames[1]
    a = admin.post(f"/api/labs/keyframes/{k['id']}/attach", json={"claim_id": cid})
    assert a.status_code == 200 and a.json()["already"] is False
    assert admin.post(f"/api/labs/keyframes/{k['id']}/attach", json={"claim_id": cid}).json()["already"] is True
    ev = next(e for e in admin.get(f"/api/claims/{cid}").json()["evidence"] if e["id"] == a.json()["evidence_id"])
    assert ev["kind"] == "file" and ev["sha256"] == k["sha256"] and ev["data"]["image_sha"] == k["sha256"]
    assert ev["data"]["media_id"] == m["id"] and "مشهد الطوفان" in ev["title"]
    assert admin.post(f"/api/labs/keyframes/{m['id']}/attach", json={"claim_id": cid}).status_code == 404  # الفيديو نفسه ليس لقطة
    assert admin.post(f"/api/labs/media/{k['id']}/keyframes", json={}).status_code == 404


def test_keyframe_spread_keeps_first():
    from marsad.labs.keyframes import _spread, auto_every

    assert _spread(list(range(30)), 12)[0] == 0 and len(_spread(list(range(30)), 12)) == 12
    assert auto_every(0) == 5.0 and auto_every(10) == 2.0 and auto_every(120) == 10.0


def test_media_view_reverse_links_public_only(admin):
    m = admin.post("/api/labs/media/sample").json()
    assert m["reverse_links"] == []  # رفع محلي: لا رابط عام، فالواجهة تعرض صفحات الرفع
    assert Path  # noqa: B018
