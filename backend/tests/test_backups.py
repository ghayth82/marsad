"""باقات النسخ الاحتياطي: اختيار ما يُنسخ ومكانه وموعده، والاسترداد الانتقائي بطريقتيه، والتشفير."""
from datetime import datetime as dt, timezone



def _claim(admin, text):
    r = admin.post("/api/claims", json={"text": text, "speaker": ""})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _pkg(admin, dest, **kw):
    body = {"name": "أسبوعي", "items": ["db:claims", "files:claims"], "dest": str(dest),
            "schedule": {"kind": "manual"}, "keep": 3, "encrypt": False, **kw}
    r = admin.post("/api/admin/backup/packages", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_every_table_belongs_to_exactly_one_group():
    from marsad.backups import DB_GROUPS, SKIP_TABLES, _tables

    seen = [t for d in DB_GROUPS.values() for t in d["tables"]]
    assert len(seen) == len(set(seen)), "جدول في قسمين"
    missing = set(_tables()) - set(seen) - SKIP_TABLES
    assert not missing, f"جداول جديدة بلا قسم في backups.DB_GROUPS: {missing}"


def test_catalog_and_dependencies(admin):
    c = admin.get("/api/admin/backup/catalog").json()
    claims = next(r for r in c["db"] if r["id"] == "db:claims")
    assert claims["label"] == "الشائعات والادعاءات" and "db:monitor" in claims["needs"] and "db:accounts" in claims["needs"]
    assert {r["label"] for r in c["files"]} >= {"الرصد", "التحقيقات", "الصور والفيديو"}
    assert "فهرس البحث" in c["not_included"]


def test_package_validation(admin, tmp_path):
    from marsad.core.paths import ensure_storage

    bad = {"name": "س", "items": [], "dest": str(tmp_path), "schedule": {"kind": "manual"}}
    assert "اختر شيئًا" in admin.post("/api/admin/backup/packages", json=bad).json()["detail"]
    inside = {**bad, "items": ["db:claims"], "dest": str(ensure_storage().media)}
    assert "داخل مجلد البيانات" in admin.post("/api/admin/backup/packages", json=inside).json()["detail"]
    enc = {**bad, "items": ["db:claims"], "encrypt": True}
    assert "عبارة مرور" in admin.post("/api/admin/backup/packages", json=enc).json()["detail"]
    p = _pkg(admin, tmp_path)
    assert "passphrase_enc" not in p and p["has_passphrase"] is False
    assert admin.post("/api/admin/backup/packages", json={**bad, "name": "أسبوعي", "items": ["db:claims"]}).status_code == 422  # الاسم مكرر


def test_backup_then_selective_restore_merge_and_replace(admin, tmp_path):
    from marsad.core.paths import ensure_storage

    dest = tmp_path / "usb"
    dest.mkdir()
    # المحذوف ليس الأخير: SQLite يعيد استعمال أكبر رقم بعد حذفه (PostgreSQL لا يفعل)
    lost_id = _claim(admin, "ادعاء سيُحذف ثم يُسترد")
    keep_id = _claim(admin, "ادعاء يبقى")
    admin.get("/api/claims/export/csv")  # ملف في «الشائعات والادعاءات»
    p = _pkg(admin, dest)
    assert admin.post(f"/api/admin/backup/packages/{p['id']}/run").json() == {"started": True}
    p = next(x for x in admin.get("/api/admin/backup/packages").json() if x["id"] == p["id"])
    assert p["last_status"] == "ok", p
    store = dest / "مرصد التحقق - نسخ احتياطية" / "أسبوعي"
    assert list(store.glob("نسخة - أسبوعي - *.marsad-backup")) and any((store / "ملفات" / "الشائعات والادعاءات").iterdir())

    # بعد النسخ: حُذف ادعاء، وأُضيف آخر، وحُذف الملف المصدَّر
    from marsad.db import get_db
    from marsad.models.claims import Claim

    db = next(get_db())
    db.delete(db.get(Claim, lost_id))
    db.commit()
    db.close()
    new_id = _claim(admin, "ادعاء أُضيف بعد النسخة")
    for f in ensure_storage().claims.iterdir():
        f.unlink()

    found = admin.post("/api/admin/backup/list", json={"folder": str(dest)}).json()
    assert len(found) == 1 and found[0]["package"] == "أسبوعي" and found[0]["encrypted"] is False
    info = admin.post("/api/admin/backup/inspect", json={"path": found[0]["path"]}).json()
    ids = {c["id"]: c for c in info["contents"]}
    assert ids["db:monitor"]["auto"] is True and ids["db:claims"]["auto"] is False and info["same_device"] is True

    # أضف الناقص: يعود المحذوف ويبقى الجديد، ويعود الملف، وتُؤخذ نسخة أمان أولًا
    r = admin.post("/api/admin/backup/restore", json={"path": found[0]["path"], "items": ["db:claims", "files:claims"], "mode": "merge"}).json()
    assert r["summary"]["files"] == 1 and r["summary"]["removed"] == 0 and r["safety_backup"]
    db = next(get_db())
    texts = {c.text for c in db.query(Claim)}
    db.close()
    assert {"ادعاء يبقى", "ادعاء سيُحذف ثم يُسترد", "ادعاء أُضيف بعد النسخة"} <= texts
    assert any(ensure_storage().claims.iterdir())

    # استبدل: تعود الادّعاءات كما كانت تمامًا، فيختفي ما أُضيف بعد النسخة
    r = admin.post("/api/admin/backup/restore", json={"path": found[0]["path"], "items": ["db:claims"], "mode": "replace"}).json()
    assert r["summary"]["removed"] >= 1
    db = next(get_db())
    assert db.get(Claim, new_id) is None and db.get(Claim, keep_id) is not None and db.get(Claim, lost_id) is not None
    db.close()
    # ما ليس في النسخة يُرفض
    assert "لا تحوي" in admin.post("/api/admin/backup/restore", json={"path": found[0]["path"], "items": ["db:cases"]}).json()["detail"]


def test_encrypted_package_and_incremental_files(admin, tmp_path):
    from marsad.core.paths import ensure_storage

    dest = tmp_path / "usb"
    dest.mkdir()
    secret = b"%PDF-1.4 secret contract text"
    d = ensure_storage().cases / "عقود"
    d.mkdir(parents=True)
    (d / "وثيقة 01 - عقد - aaaaaaaa - 2026-11-27.pdf").write_bytes(secret)
    p = _pkg(admin, dest, name="مشفّرة", items=["files:cases"], encrypt=True, passphrase="correct horse 9")
    assert p["has_passphrase"] is True
    admin.post(f"/api/admin/backup/packages/{p['id']}/run")
    store = dest / "مرصد التحقق - نسخ احتياطية" / "مشفّرة"
    copies = list((store / "ملفات").rglob("*.enc"))
    assert len(copies) == 1 and secret not in copies[0].read_bytes()
    mtime = copies[0].stat().st_mtime_ns
    admin.post(f"/api/admin/backup/packages/{p['id']}/run")  # نسخة ثانية: الملف لا يُنسخ من جديد
    assert copies[0].stat().st_mtime_ns == mtime and len(list(store.glob("*.marsad-backup"))) == 2

    path = admin.post("/api/admin/backup/list", json={"folder": str(store)}).json()[0]["path"]
    # نسخة الباقة على الجهاز نفسه: البرنامج يعرف عبارتها (s9-6)؛ نسخة منقولة إلى مكان آخر تطلبها
    assert admin.post("/api/admin/backup/inspect", json={"path": path}).json()["passphrase_known"] is True
    import shutil

    moved = tmp_path / "elsewhere"
    moved.mkdir()
    shutil.copy2(path, moved)
    shutil.copy2(store / ".marsad-backup-store", moved)
    other = str(moved / __import__("pathlib").Path(path).name)
    assert "مشفّرة" in admin.post("/api/admin/backup/inspect", json={"path": other}).json()["detail"]
    assert "غير صحيحة" in admin.post("/api/admin/backup/inspect", json={"path": path, "passphrase": "wrong pass 1"}).json()["detail"]
    (d / "وثيقة 01 - عقد - aaaaaaaa - 2026-11-27.pdf").unlink()
    r = admin.post("/api/admin/backup/restore", json={"path": path, "items": ["files:cases"], "passphrase": "correct horse 9"})
    assert r.status_code == 200, r.text
    r = r.json()
    assert r["summary"]["files"] == 1 and r["safety_backup"] is None  # استرداد ملفات فقط: لا حاجة لنسخة أمان
    assert (d / "وثيقة 01 - عقد - aaaaaaaa - 2026-11-27.pdf").read_bytes() == secret


def test_keep_limit_and_unplugged_disk(admin, tmp_path):
    from marsad.db import get_db
    from marsad.models.engines import Notification

    dest = tmp_path / "usb"
    dest.mkdir()
    p = _pkg(admin, dest, name="قليلة", items=["db:ratings"], keep=2)
    for _ in range(3):
        admin.post(f"/api/admin/backup/packages/{p['id']}/run")
    assert len(list((dest / "مرصد التحقق - نسخ احتياطية" / "قليلة").glob("*.marsad-backup"))) == 2
    gone = _pkg(admin, tmp_path / "unplugged" / "E", name="قرص مفصول", items=["db:ratings"])
    admin.post(f"/api/admin/backup/packages/{gone['id']}/run")
    row = next(x for x in admin.get("/api/admin/backup/packages").json() if x["id"] == gone["id"])
    assert row["last_status"] == "error" and "غير متاح" in row["last_message"]
    assert not (tmp_path / "unplugged").exists()  # لم يُنشأ «قرص» وهمي
    db = next(get_db())
    assert db.query(Notification).filter_by(kind="backup.failed").count() == 1
    db.close()


def test_schedule_slots():
    from zoneinfo import ZoneInfo

    from marsad.backups import _slot

    tz = ZoneInfo("Asia/Amman")
    now = dt(2026, 11, 27, 10, 0, tzinfo=tz)  # جمعة
    assert _slot({"schedule": {"kind": "manual"}}, now) is None
    assert _slot({"schedule": {"kind": "daily", "time": "03:00"}}, now) == dt(2026, 11, 27, 3, 0, tzinfo=tz)
    assert _slot({"schedule": {"kind": "daily", "time": "23:00"}}, now) == dt(2026, 11, 26, 23, 0, tzinfo=tz)
    assert _slot({"schedule": {"kind": "weekly", "time": "03:00", "weekday": 0}}, now) == dt(2026, 11, 23, 3, 0, tzinfo=tz)
    assert _slot({"schedule": {"kind": "monthly", "time": "03:00", "day": 28}}, now) == dt(2026, 10, 28, 3, 0, tzinfo=tz)


def test_run_marks_running_before_responding(admin, tmp_path, monkeypatch):
    """الواجهة تتابع الباقة ما دامت «تعمل»؛ فالحالة تُكتب قبل الرد لا حين يبدأ العمل في الخلفية."""
    from marsad import backups

    dest = tmp_path / "usb"
    dest.mkdir()
    p = _pkg(admin, dest, name="سباق", items=["db:ratings"])
    seen = {}
    monkeypatch.setattr(backups, "run_package", lambda db, pid: seen.setdefault("status", next(
        x for x in backups.packages(db) if x["id"] == pid)["last_status"]))
    assert admin.post(f"/api/admin/backup/packages/{p['id']}/run").status_code == 200
    assert seen["status"] == "running"


def test_due_runs_scheduled_package_once(admin, tmp_path):
    from marsad import backups
    from marsad.db import get_db

    dest = tmp_path / "usb"
    dest.mkdir()
    p = _pkg(admin, dest, name="يومية", items=["db:ratings"], schedule={"kind": "daily", "time": "03:00"})
    db = next(get_db())
    at = dt(2026, 11, 27, 4, 0, tzinfo=timezone.utc)
    assert p["id"] in backups.due(db, at)
    backups.run_package(db, p["id"])
    pk = next(x for x in backups.packages(db) if x["id"] == p["id"])
    assert pk["last_status"] == "ok"
    assert p["id"] not in backups.due(db, at)  # نُفّذت بعد موعد اليوم: لا تُعاد حتى الموعد التالي
    db.close()


def test_download_original_page(admin):
    from marsad.db import get_db
    from marsad.models.monitoring import Item, ItemVersion, Outlet, Source
    from marsad.monitor.service import archive_html
    from urllib.parse import unquote

    db = next(get_db())
    o = Outlet(name="خبرني", country="الأردن")
    db.add(o)
    db.flush()
    s = Source(outlet_id=o.id, url="https://kh.example/", kind="rss", read_url="https://kh.example/rss")
    db.add(s)
    db.flush()
    raw = "<html><title>خبر</title><body>نص الخبر</body></html>".encode()
    cap = dt(2026, 11, 27, 9, 0, tzinfo=timezone.utc)
    rel, sha = archive_html(raw, cap, o.name, "تأجيل الامتحانات")
    it = Item(source_id=s.id, outlet_id=o.id, url="https://kh.example/1", title="تأجيل الامتحانات", text="", captured_at=cap, content_hash="x")
    it.versions.append(ItemVersion(version=1, change="new", title=it.title, text="", content_hash="x", captured_at=cap, archive_path=rel, archive_sha256=sha))
    db.add(it)
    db.commit()
    iid = it.id
    db.close()
    r = admin.get(f"/api/items/{iid}/archive/1/download")
    assert r.status_code == 200 and r.content == raw
    assert unquote(r.headers["content-disposition"]).endswith(f"خبرني - تأجيل الامتحانات - {sha[:8]} - 2026-11-27.html")
    import hashlib
    assert hashlib.sha256(r.content).hexdigest() == r.headers["x-archive-sha256"] == sha


def test_daily_backup_is_an_editable_builtin_package(admin, tmp_path):
    """النسخة اليومية موجودة من أول تشغيل: قاعدة البيانات وحدها افتراضيًا، تُعدَّل ولا تُحذف."""
    from marsad.core.paths import ensure_storage
    from marsad.tasks import daily_backup

    rows = admin.get("/api/admin/backup/packages").json()
    daily = next(r for r in rows if r["id"] == "daily")
    assert daily["builtin"] and daily["name"] == "النسخة اليومية" and daily["dest"] == ""
    from marsad.backups import DB_GROUPS

    assert all(x.startswith("db:") for x in daily["items"]) and len(daily["items"]) == len(DB_GROUPS)
    assert daily["schedule"]["kind"] == "daily" and daily["keep"] == 14
    assert daily["dest_path"] == str(ensure_storage().backups)
    # الملفات لا تُنسخ تلقائيًا بعد: «أين ملفاتي؟» ينبّه
    assert admin.get("/api/admin/storage/folders").json()["auto_backed_up"] == []
    # لا تُحذف
    assert "لا تُحذف" in admin.delete("/api/admin/backup/packages/daily").json()["detail"]
    # يختار المدير ما يدخل فيها: يضيف التحقيقات والصور، ويغيّر الساعة، والاسم لا يتغيّر
    body = {**daily, "items": daily["items"] + ["files:cases", "files:media"], "name": "اسم آخر",
            "schedule": {"kind": "daily", "time": "22:15"}, "passphrase": None}
    r = admin.put("/api/admin/backup/packages/daily", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "النسخة اليومية" and r.json()["schedule"]["time"] == "22:15"
    assert admin.get("/api/admin/storage/folders").json()["auto_backed_up"] == ["cases", "media"]
    # تُنسخ في مجلد «النسخ الاحتياطي» داخل التخزين
    d = ensure_storage().cases / "عقود"
    d.mkdir(parents=True)
    (d / "وثيقة 01 - عقد - aaaaaaaa - 2026-11-27.pdf").write_bytes(b"%PDF-1.4 x")
    admin.post("/api/admin/backup/packages/daily/run")
    store = ensure_storage().backups / "النسخة اليومية"
    assert list(store.glob("نسخة - النسخة اليومية - *.marsad-backup"))
    # التثبيت الجديد: النسخة اليومية مشفّرة من أول نسخة، والملف في المخزن باسم بصمة لا يكشف عنوانه
    blobs = [p for p in (store / "ملفات").rglob("*") if p.is_file()]
    assert len(blobs) == 1 and blobs[0].suffix == ".enc" and b"%PDF" not in blobs[0].read_bytes()
    assert not any("عقد" in str(p.relative_to(store)) or "التحقيقات" in str(p.relative_to(store)) for p in blobs)
    found = admin.post("/api/admin/backup/list", json={"folder": daily["dest_path"]}).json()
    assert any(f["package"] == "النسخة اليومية" for f in found)
    # المهمة القديمة لم تعد تنسخ (لا نسختان كل يوم)
    assert daily_backup(0) == "package"
