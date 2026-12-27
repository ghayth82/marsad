"""دليل التدريب (27 ديسمبر): «حزمة التدريب» تكفي التمارين فعلًا دون إنترنت، وتاريخ جدول الأرقام بصيغة يوم/شهر/سنة."""
from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[2] / "frontend" / "public" / "downloads" / "marsad-training-kit.zip"


def _kit() -> dict[str, bytes]:
    with zipfile.ZipFile(KIT) as z:
        return {Path(i.filename).name: z.read(i) for i in z.infolist() if not i.is_dir()}


def test_kit_is_current_and_reproducible():
    """الحزمة المرفوعة هي ما يبنيه السكربت اليوم (لا ملف قديم بعد تعديل التمارين)."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("kit", KIT.parents[3] / "scripts" / "make_training_kit.py")
    kit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kit)
    import io
    import zipfile

    built = kit.build()
    assert built == kit.build()  # يُبنى بالبايت نفسه على الجهاز نفسه
    # بين جهازين قد تختلف بايتات الصور والضغط (إصدار zlib أو مرمّز JPEG)، فالمقارنة بالمحتوى:
    # الأسماء نفسها، والنصوص والجداول بالبايت نفسه
    new, old = zipfile.ZipFile(io.BytesIO(built)), zipfile.ZipFile(KIT)
    assert sorted(new.namelist()) == sorted(old.namelist()), "شغّل python scripts/make_training_kit.py وارفع الحزمة"
    for n in new.namelist():
        if n.endswith((".txt", ".csv")):
            assert new.read(n) == old.read(n), f"تغيّر {n}: شغّل python scripts/make_training_kit.py وارفع الحزمة"
    names = set(_kit())
    assert {"اقرأني.txt", "نفق-الأصل-2023.jpg", "نفق-متداولة.jpg", "ارقام-رسمية-تدريب.csv",
            "تسجيل-كامل.wav", "تسجيل-مقصوص.wav", "نصوص-التمارين.txt"} <= names
    assert KIT.stat().st_size < 300_000  # تُنزَّل على 3G


def test_exercise2_original_shows_capture_date_and_gps(admin):
    """التمرين 2: الأصل يظهر «تاريخ الالتقاط» 18/1/2023، 8:40 ص وموقعًا في عمّان؛ المتداولة بلا بيانات وصفية."""
    k = _kit()
    r = admin.post("/api/labs/media", files={"file": ("نفق-الأصل-2023.jpg", k["نفق-الأصل-2023.jpg"])})
    assert r.status_code in (200, 201), r.text
    e = next(c for c in r.json()["checks"] if c["check"] == "exif")
    assert e["result"]["taken_at"] == "2023-01-18T08:40:12"
    assert "18/1/2023، 8:40 ص" in e["summary"] and "GPS" in e["summary"]
    g = e["result"]["gps"]
    assert 31.9 < g["lat"] < 32.0 and 35.8 < g["lon"] < 35.9
    r = admin.post("/api/labs/media", files={"file": ("نفق-متداولة.jpg", k["نفق-متداولة.jpg"])}).json()
    e = next(c for c in r["checks"] if c["check"] == "exif")
    assert e["grade"] == "لا يكفي" and "لا بيانات وصفية" in e["summary"]


def test_exercise3_figures_csv_imports_and_compares(admin):
    """التمرين 3: جدول الحزمة يُستورد كما هو (تواريخ يوم/شهر/سنة)، والمقارنة «فرق 8.6 نقطة أعلى»."""
    r = admin.post("/api/figures/import", files={"file": ("ارقام-رسمية-تدريب.csv", _kit()["ارقام-رسمية-تدريب.csv"])})
    assert r.status_code == 200, r.text
    assert r.json()["added"] == 3 and not r.json()["errors"]
    rows = admin.get("/api/figures").json()
    rows = rows if isinstance(rows, list) else rows.get("items", rows.get("figures", []))
    assert any(f["as_of"] == "2026-09-30" for f in rows)
    m = admin.post("/api/figures/match", json={"text": "عاجل: البطالة تقفز إلى 30٪ هذا العام بحسب مصادر"})
    assert m.status_code == 200, m.text
    body = m.json()
    hits = body if isinstance(body, list) else body.get("matches", [])
    assert any(h["diff_text"] == "فرق 8.6 نقطة أعلى" for h in hits), body


@pytest.mark.parametrize("raw,iso", [("30/9/2026", "2026-09-30"), ("9/2026", "2026-09"), ("٣٠/٩/٢٠٢٦", "2026-09-30"),
                                     ("2026", "2026"), ("2026-09-30", "2026-09-30"), ("1.2.2025", "2025-02-01")])
def test_figure_date_accepts_day_month_year(raw, iso):
    from marsad.tools.figures import _date

    assert _date(raw) == iso


@pytest.mark.parametrize("raw", ["13/2026", "32/1/2026", "9/30/2026", "أمس"])
def test_figure_date_rejects_bad(raw):
    from marsad.tools.figures import FigureError, _date

    with pytest.raises(FigureError, match="30/9/2026"):
        _date(raw)


ADMIN = {"email": "admin@example.org", "password": "correct horse battery", "full_name": "المدير"}


def test_server_edition_requires_2fa_for_admin_and_editor(make_client, monkeypatch):
    """r6 #2: على الخادم التحقق بخطوتين إلزامي للمدير والمحرّر من أول إعداد (يغيّره المدير)، كما يقول docs/SERVER.md."""
    monkeypatch.setenv("MARSAD_MODE", "server")
    monkeypatch.setenv("MARSAD_SETUP_CODE", "ABCD-1234-EF56-7890")
    from marsad.config import get_settings

    get_settings.cache_clear()
    c = make_client()
    r = c.post("/api/setup", json={**ADMIN, "setup_code": "ABCD-1234-EF56-7890"})
    assert r.status_code == 200, r.text
    assert r.json()["totp_required"] is True
    from marsad.auth.service import REQUIRE_2FA_KEY
    from sqlalchemy.orm import Session

    from marsad.db import get_engine
    from marsad.rbac.service import get_setting

    with Session(get_engine()) as db:
        assert sorted(get_setting(db, REQUIRE_2FA_KEY)) == ["admin", "editor"]
    get_settings.cache_clear()


def test_desktop_edition_2fa_stays_optional(admin):
    assert admin.get("/api/me").json()["totp_required"] is False
