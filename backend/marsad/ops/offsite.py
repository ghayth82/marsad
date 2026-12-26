"""نسخة خارج الخادم دون خدمة مدفوعة: حاسوب غرفة الأخبار يسحب نسخة الخادم المشفّرة إليه.

على الخادم: المدير ينشئ «رمز السحب» (يظهر مرة واحدة، ويُحفظ ببصمته فقط). الخادم يعرض لصاحب الرمز وحده قائمة ملفات
باقة النسخ (النسخة اليومية افتراضيًا: مشفّرة بعبارة مرورها، ومعها مخزن الملفات التراكمي) وكل ملف بطلب يُستأنف.
على الحاسوب: المدير يكتب عنوان الخادم والرمز. كل يوم (حين يكون متصلًا) ينزّل الجديد فقط، ويستأنف ما انقطع،
ويُبقي آخر 7 نسخ. «صحة النظام» في الجهتين تقول «آخر نسخة خارج الخادم».
النسخ تبقى مشفّرة كما هي على الخادم: لفتحها تلزم عبارة مرور الباقة (يحفظها المدير من صفحة النسخ على الخادم).
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

from sqlalchemy.orm import Session

log = logging.getLogger("marsad.offsite")

SERVE_KEY = "offsite.serve"
PULL_KEY = "offsite.pull"
KEEP = 7
EVERY_HOURS = 24
RETRY_HOURS = 1
FOLDER = "نسخة الخادم"


class OffsiteError(Exception):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _get(db: Session, key: str) -> dict:
    from marsad.models import SystemSetting

    row = db.get(SystemSetting, key)
    return dict(row.value) if row is not None and isinstance(row.value, dict) else {}


def _put(db: Session, key: str, value: dict) -> None:
    from sqlalchemy.orm.attributes import flag_modified

    from marsad.models import SystemSetting

    row = db.get(SystemSetting, key)
    if row is None:
        db.add(SystemSetting(key=key, value=value))
        db.flush()  # دون autoflush لا يراه db.get التالي
    else:
        row.value = value
        flag_modified(row, "value")


def _hash(token: str) -> str:
    return hashlib.sha256(("marsad-offsite:" + token).encode()).hexdigest()


# ---------- الخادم ----------

def create_token(db: Session, actor=None, package_id: str = "daily") -> str:
    from marsad.audit import record

    token = secrets.token_urlsafe(32)
    cur = _get(db, SERVE_KEY)
    _put(db, SERVE_KEY, {**cur, "token_hash": _hash(token), "created_at": _now().isoformat(timespec="seconds"),
                         "package_id": package_id})
    record(db, actor, "offsite.token", "system", package_id, None, {"package": package_id})
    db.commit()
    return token


def revoke(db: Session, actor=None) -> None:
    from marsad.audit import record

    cur = _get(db, SERVE_KEY)
    cur.pop("token_hash", None)
    _put(db, SERVE_KEY, cur)
    record(db, actor, "offsite.revoke", "system", "", None, None)
    db.commit()


def token_ok(db: Session, authorization: str | None) -> bool:
    want = _get(db, SERVE_KEY).get("token_hash")
    raw = (authorization or "")
    if not want or not raw.lower().startswith("bearer "):
        return False
    return hmac.compare_digest(want, _hash(raw[7:].strip()))


def _pkg_folder(db: Session) -> tuple[dict, Path]:
    from marsad import backups

    pid = _get(db, SERVE_KEY).get("package_id") or backups.DAILY_ID
    pkg = next((p for p in backups.packages(db) if p["id"] == pid), None)
    if pkg is None:
        raise OffsiteError("باقة النسخ المحددة للسحب غير موجودة على الخادم.")
    return pkg, backups.pkg_dir(pkg)


def manifest(db: Session) -> dict:
    """قائمة ملفات الباقة (دون ‎.part)، ويُسجَّل وقت السحب: «آخر نسخة خارج الخادم» على الخادم."""
    pkg, folder = _pkg_folder(db)
    files = []
    if folder.is_dir():
        for f in sorted(folder.rglob("*")):
            if f.is_file() and not f.name.endswith(".part"):
                st = f.stat()
                files.append({"path": f.relative_to(folder).as_posix(), "size": st.st_size, "mtime": int(st.st_mtime)})
    cur = _get(db, SERVE_KEY)
    _put(db, SERVE_KEY, {**cur, "last_pull_at": _now().isoformat(timespec="seconds")})
    db.commit()
    return {"package": pkg["name"], "encrypted": bool(pkg.get("encrypt")), "files": files}


def file_path(db: Session, rel: str) -> Path:
    _pkg, folder = _pkg_folder(db)
    p = PurePosixPath(rel or "")
    if not rel or p.is_absolute() or ".." in p.parts:
        raise OffsiteError("مسار غير مقبول")
    f = (folder / Path(*p.parts)).resolve()
    if not f.is_file() or not f.is_relative_to(folder.resolve()):
        raise OffsiteError("الملف غير موجود")
    return f


# ---------- الحاسوب ----------

def pull_settings(db: Session) -> dict:
    return _get(db, PULL_KEY)


def set_pull(db: Session, url: str, token: str | None, ca_pem: str | None = None, actor=None) -> dict:
    from marsad import crypto
    from marsad.audit import record

    url = (url or "").strip().rstrip("/")
    if url and not url.startswith(("https://", "http://127.0.0.1", "http://localhost")):
        raise OffsiteError("عنوان الخادم يبدأ بـ https://")
    cur = pull_settings(db)
    new = {**cur, "url": url}
    if token:
        new["token_enc"] = crypto.encrypt(token.strip())
    if ca_pem is not None:
        new["ca_pem"] = ca_pem.strip()
    if not url:
        new = {k: v for k, v in new.items() if k not in ("token_enc",)}
    _put(db, PULL_KEY, new)
    record(db, actor, "offsite.pull_set", "system", "", {"url": cur.get("url", "")}, {"url": url})
    db.commit()
    return public(db)


def public(db: Session) -> dict:
    s = pull_settings(db)
    return {"url": s.get("url", ""), "has_token": bool(s.get("token_enc")), "has_ca": bool(s.get("ca_pem")),
            "last_ok_at": s.get("last_ok_at"), "last_error": s.get("last_error", ""), "last_bytes": s.get("last_bytes"),
            "last_attempt_at": s.get("last_attempt_at"), "folder": str(dest_root()), "postponed": s.get("postponed", "")}


def dest_root() -> Path:
    from marsad.core.paths import ensure_storage

    return ensure_storage().backups / FOLDER


def due(db: Session, now: datetime | None = None) -> bool:
    s = pull_settings(db)
    if not s.get("url") or not s.get("token_enc"):
        return False
    now = now or _now()

    def ago(k):
        try:
            return now - datetime.fromisoformat(s[k])
        except (KeyError, TypeError, ValueError):
            return None

    att = ago("last_attempt_at")
    if att is not None and att < timedelta(hours=RETRY_HOURS):
        return False
    ok = ago("last_ok_at")
    return ok is None or ok >= timedelta(hours=EVERY_HOURS)


def _client(s: dict):
    import httpx

    verify: bool | str = True
    if s.get("ca_pem"):
        from marsad.core.paths import ensure_storage

        ca = ensure_storage().tmp / "offsite-ca.pem"
        ca.write_text(s["ca_pem"], encoding="utf-8")
        verify = str(ca)
    return httpx.Client(timeout=httpx.Timeout(60, connect=20), verify=verify, follow_redirects=False)


def pull(db: Session, progress=None) -> dict:
    """ينزّل الجديد فقط (الملفات بحجمها نفسه لا تُعاد)، ويستأنف ما انقطع (Range)، ويبقي آخر 7 نسخ."""
    import httpx

    from marsad import crypto
    from marsad.backups import EXT

    s = pull_settings(db)
    if not s.get("url") or not s.get("token_enc"):
        raise OffsiteError("اكتب عنوان الخادم ورمز السحب أولًا.")
    s["last_attempt_at"] = _now().isoformat(timespec="seconds")
    _put(db, PULL_KEY, s)
    db.commit()
    hdr = {"Authorization": f"Bearer {crypto.decrypt(s['token_enc'])}"}
    root = dest_root()
    root.mkdir(parents=True, exist_ok=True)
    got = 0
    try:
        with _client(s) as c:
            r = c.get(f"{s['url']}/api/offsite/manifest", headers=hdr)
            if r.status_code in (401, 403):
                raise OffsiteError("الخادم رفض رمز السحب: أنشئ رمزًا جديدًا على الخادم واكتبه هنا.")
            r.raise_for_status()
            m = r.json()
            files = m.get("files") or []
            total = sum(int(f.get("size") or 0) for f in files)
            done = 0
            for f in files:
                rel = PurePosixPath(f["path"])
                if rel.is_absolute() or ".." in rel.parts:
                    continue
                local = root / Path(*rel.parts)
                size = int(f.get("size") or 0)
                if local.exists() and local.stat().st_size == size:
                    done += size
                    continue
                local.parent.mkdir(parents=True, exist_ok=True)
                part = local.with_name(local.name + ".part")
                have = part.stat().st_size if part.exists() else 0
                h = dict(hdr, **({"Range": f"bytes={have}-"} if have else {}))
                with c.stream("GET", f"{s['url']}/api/offsite/file", params={"path": f["path"]}, headers=h) as resp:
                    if resp.status_code not in (200, 206):
                        raise OffsiteError(f"تعذّر تنزيل {f['path']} ({resp.status_code})")
                    mode = "ab" if resp.status_code == 206 else "wb"
                    with open(part, mode) as out:
                        for chunk in resp.iter_bytes(1 << 20):
                            out.write(chunk)
                            got += len(chunk)
                if part.stat().st_size != size:
                    raise OffsiteError(f"انقطع تنزيل {f['path']}؛ يُستأنف في المحاولة القادمة.")
                part.replace(local)
                done += size
                if progress:
                    progress(done, total or 1)
        # آخر 7 نسخ (ملفات ‎.marsad-backup) في مجلد السحب؛ مخزن الملفات يبقى (تراكمي)
        olds = sorted(root.glob(f"*{EXT}"), key=lambda p: p.stat().st_mtime, reverse=True)
        for p in olds[KEEP:]:
            p.unlink(missing_ok=True)
    except (httpx.HTTPError, OSError, ValueError) as e:
        s = pull_settings(db)
        s["last_error"] = f"تعذّر السحب من الخادم: {e.__class__.__name__}: {str(e)[:200]}"
        _put(db, PULL_KEY, s)
        db.commit()
        raise OffsiteError(s["last_error"]) from None
    except OffsiteError as e:
        s = pull_settings(db)
        s["last_error"] = str(e)
        _put(db, PULL_KEY, s)
        db.commit()
        raise
    s = pull_settings(db)
    s.update(last_ok_at=_now().isoformat(timespec="seconds"), last_error="", last_bytes=got, package=m.get("package"),
             postponed="")
    _put(db, PULL_KEY, s)
    db.commit()
    return {"ok": True, "bytes": got, "files": len(files), "package": m.get("package")}


METERED_NOTE = "مؤجلة: اتصال محدود. يُسحب حين يعود اتصال غير محدود، أو اضغط «اسحب الآن»."


def run_due(db: Session) -> dict | None:
    if not due(db):
        return None
    from marsad.ops import netstate

    if netstate.metered(db):  # إنترنت الهاتف أو باقة: لا تُنزَّل نسخة الخادم كاملة وحدها (مئات الميغابايت)
        s = pull_settings(db)
        if s.get("postponed") != METERED_NOTE:
            s["postponed"] = METERED_NOTE
            _put(db, PULL_KEY, s)
            db.commit()
        return {"ok": False, "postponed": "metered"}
    try:
        return pull(db)
    except OffsiteError as e:
        log.info("السحب من الخادم: %s", e)
        return {"ok": False, "error": str(e)}


def summary(db: Session) -> dict:
    srv = _get(db, SERVE_KEY)
    return {"serve": {"enabled": bool(srv.get("token_hash")), "created_at": srv.get("created_at"),
                      "last_pull_at": srv.get("last_pull_at"), "package_id": srv.get("package_id", "daily")},
            "pull": public(db)}
