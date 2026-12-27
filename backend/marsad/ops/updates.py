"""التحديث بطريقتين (قرار غيث D5):

أ) «تحديث من ملف» (نسخة الجهاز): المدير ينزّل ملف ‎.marsad-update مرة واحدة وينقله بذاكرة USB إلى كل حاسوب، ويفتحه
   من «الإدارة ← صحة النظام ← التحديث». قبل أي شيء: بصمة الملف (SHA-256) تُطابَق مع البصمة المنشورة، أو يُفحص توقيعه
   بالمفتاح العام الذي يضعه المدير؛ ثم بصمة كل ملف داخله. ثم نسخة أمان كاملة من القاعدة بالإصدار الحالي، ثم يُفك الملف
   في مجلد «updates/versions/<الإصدار>» ويُكتب updates/active.json. غلاف ويندوز يطبّقه عند إعادة التشغيل، ويبقي الإصدار
   السابق ونسخة الأمان لـ«ارجع إلى الإصدار السابق» (وتلقائيًا إن لم يبدأ الإصدار الجديد).
ب) «تحقّق من وجود إصدار جديد» (اختياري، متوقف حتى يضع المدير رابطًا): قناة إصدارات عامة فيها ملف latest.json
   وملفات التثبيت فقط، لا كود. الطلب GET عادي بلا ملفات تعريف ولا رقم جهاز ولا اسم غرفة الأخبار.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from sqlalchemy.orm import Session

from marsad.core.paths import ensure_storage
from marsad.version import info as version_info, newer

log = logging.getLogger("marsad.updates")

EXT = ".marsad-update"
CHANNEL_KEY = "updates.channel"
KEYS_KEY = "updates.public_keys"
ACTIVE = "active.json"
PARTS = ("marsad-server", "web")
MAX_FILE = 2 * 1024 ** 3


class UpdateError(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _get(db: Session, key: str, default):
    from marsad.rbac.service import get_setting

    v = get_setting(db, key, default)
    return default if v is None else v


def updates_dir() -> Path:
    return ensure_storage().updates


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fingerprint_ar(sha: str) -> str:
    """البصمة مجموعات من أربعة لتُقارن بالعين: «3f2a 9c41 …»."""
    s = (sha or "").lower()
    return " ".join(s[i:i + 4] for i in range(0, len(s), 4))


def _norm_fp(s: str) -> str:
    return "".join(ch for ch in (s or "").lower() if ch in "0123456789abcdef")


# ---------- المفاتيح العامة للتوقيع ----------

BUILTIN_KEYS_FILE = Path(__file__).with_name("release_keys.txt")  # مفاتيح عامة مضمّنة مع البرنامج (سطر لكل مفتاح)


def builtin_keys() -> list[str]:
    """المفتاح العام لموقّع الإصدارات، مضمَّن مع البرنامج نفسه (r3 #9): لا يزيله أحد من الإدارة. فارغ حتى يولّده غيث."""
    try:
        lines = BUILTIN_KEYS_FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [x.strip() for x in lines if x.strip() and not x.lstrip().startswith("#")]


def public_keys(db: Session) -> list[str]:
    return list(dict.fromkeys(builtin_keys() + [k for k in _get(db, KEYS_KEY, []) if isinstance(k, str)]))


def check_keys(keys: list[str]) -> list[str]:
    """يتحقق من صيغة المفاتيح قبل أي شيء آخر (قبل طلب كلمة المرور): مفتاح بصيغة خاطئة يُرفض برسالة واضحة."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    clean = []
    for k in keys:
        k = (k or "").strip()
        if not k:
            continue
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(k, validate=True))
        except Exception:  # noqa: BLE001 — مفتاح بصيغة خاطئة
            raise UpdateError("المفتاح العام غير صالح: الصقه كما هو (نص base64 من 44 حرفًا).") from None
        clean.append(k)
    return clean


def set_public_keys(db: Session, keys: list[str], actor=None) -> list[str]:
    """مفاتيح Ed25519 العامة (base64) التي يقبلها البرنامج توقيعًا للتحديث. المفتاح الخاص لا يدخل البرنامج أبدًا."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    from marsad.rbac.service import set_setting

    clean = []
    for k in keys:
        k = (k or "").strip()
        if not k:
            continue
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(k, validate=True))
        except Exception:  # noqa: BLE001 — مفتاح بصيغة خاطئة
            raise UpdateError("المفتاح العام غير صالح: الصقه كما هو (نص base64 من 44 حرفًا).") from None
        clean.append(k)
    set_setting(db, KEYS_KEY, clean, actor)
    return clean


def _verify_sig(manifest_raw: bytes, sig: dict, keys: list[str]) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        raw = base64.b64decode(sig.get("sig", ""), validate=True)
    except (ValueError, TypeError):
        return False
    for k in keys:
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(k)).verify(raw, manifest_raw)
            return True
        except (InvalidSignature, ValueError):
            continue
    return False


# ---------- فحص الملف ----------

def _safe_member(name: str) -> bool:
    p = PurePosixPath(name)
    return not p.is_absolute() and ".." not in p.parts and bool(p.parts) and p.parts[0] in PARTS


def inspect(db: Session, path: Path, fingerprint: str = "") -> dict:
    """ما في الملف، وهل يُقبل: الإصدار أحدث، البصمة أو التوقيع صحيح، وكل ملف داخله ببصمته المكتوبة."""
    path = Path(path)
    if not path.is_file():
        raise UpdateError("الملف غير موجود.")
    if path.stat().st_size > MAX_FILE:
        raise UpdateError("الملف أكبر من المتوقع لملف تحديث.")
    sha = sha256_file(path)
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise UpdateError("هذا ليس ملف تحديث لمرصد التحقق (‎.marsad-update)، أو أنه تلف أثناء النقل.") from None
    with z:
        try:
            raw = z.read("manifest.json")
            m = json.loads(raw)
        except (KeyError, ValueError):
            raise UpdateError("ملف التحديث بلا قائمة محتويات (manifest.json): قد يكون تلف أثناء النقل.") from None
        if m.get("app") != "marsad" or not m.get("version") or not isinstance(m.get("files"), dict):
            raise UpdateError("هذا ليس ملف تحديث لمرصد التحقق.")
        try:
            sig = json.loads(z.read("signature.json"))
        except (KeyError, ValueError):
            sig = None
        names = set(z.namelist())
        bad = [n for n in m["files"] if not _safe_member(n) or n not in names]
    here = version_info()["version"]
    keys = public_keys(db)
    signed = bool(sig and keys and _verify_sig(raw, sig, keys))
    channel = (_get(db, CHANNEL_KEY, {}) or {}).get("latest") or {}
    # بصمة القناة تُعرض للمقارنة ولا تُعدّ تحققًا (r3 #9): من يتحكم في القناة يتحكم في الملف وبصمته معًا
    from_channel = next((_norm_fp(f.get("sha256", "")) for f in channel.get("files") or []
                         if f.get("kind") == "update" and f.get("version", channel.get("version")) == m["version"]), "")
    published = _norm_fp(fingerprint)
    fp_ok = bool(published) and published == sha
    problems = []
    if bad:
        problems.append(f"الملف ناقص أو فيه مسارات غير مقبولة ({len(bad)}).")
    if not newer(m["version"], here):
        problems.append(f"إصدار الملف {m['version']} ليس أحدث من الإصدار الحالي {here}.")
    if keys and not signed:
        problems.append("التوقيع غير صحيح أو غير موجود، والبرنامج مضبوط على قبول الملفات الموقّعة فقط.")
    if not keys and not fp_ok:
        problems.append("قارن بصمة الملف بالبصمة المنشورة مع الإصدار (من مصدر غير قناة الإصدارات نفسها) والصقها في الخانة: "
                        "لا يُطبَّق تحديث لم تُطابَق بصمته."
                        if not published else "البصمة المنشورة لا تطابق بصمة هذا الملف: لا تطبّقه، فقد يكون تلف أو بُدّل.")
    return {"file": path.name, "sha256": sha, "fingerprint": fingerprint_ar(sha), "version": m["version"], "current": here,
            "notes": str(m.get("notes", ""))[:4000], "created_at": m.get("created_at", ""), "signed": signed,
            "fingerprint_ok": fp_ok, "files": len(m["files"]), "ok": not problems, "problems": problems,
            "channel_fingerprint": fingerprint_ar(from_channel) if from_channel else "",
            "channel_match": bool(from_channel) and from_channel == sha}


# ---------- التطبيق والرجوع ----------

def active(path: Path | None = None) -> dict:
    p = path or updates_dir() / ACTIVE
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_active(d: dict) -> None:
    p = updates_dir() / ACTIVE
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def stage(db: Session, path: Path, fingerprint: str = "", actor=None, safety=None) -> dict:
    """يفحص الملف، يأخذ نسخة أمان، يفك الملف في مجلد الإصدار، ويطلب من غلاف ويندوز تطبيقه عند إعادة التشغيل."""
    from marsad.audit import record
    from marsad.config import get_settings

    if get_settings().mode == "server":
        raise UpdateError("على الخادم يُحدَّث البرنامج بالأمر: sudo marsad update (يرجع وحده إن فشل).")
    info = inspect(db, path, fingerprint)
    if not info["ok"]:
        raise UpdateError(" ".join(info["problems"]))
    if safety is None:
        from marsad.db import get_engine
        from marsad.transfer import backup_now, preflight

        preflight(get_engine())
        safety = backup_now(get_engine())  # بالإصدار الحالي: هي ما يُسترد إن رجعنا
    root = updates_dir() / "versions"
    root.mkdir(parents=True, exist_ok=True)
    dest = root / info["version"]
    part = root / (info["version"] + ".part")
    shutil.rmtree(part, ignore_errors=True)  # بقايا فكّ انقطع (مجلد البرنامج الداخلي، لا بيانات)
    with zipfile.ZipFile(path) as z:
        m = json.loads(z.read("manifest.json"))
        for name, want in m["files"].items():
            target = part / name
            target.parent.mkdir(parents=True, exist_ok=True)
            h = hashlib.sha256()
            with z.open(name) as src, open(target, "wb") as out:
                for chunk in iter(lambda: src.read(1 << 20), b""):
                    h.update(chunk)
                    out.write(chunk)
            if h.hexdigest() != want:
                shutil.rmtree(part, ignore_errors=True)
                raise UpdateError(f"ملف داخل التحديث لا يطابق بصمته ({name}): لم يُطبَّق شيء.")
    if dest.exists():
        dest.rename(root / f"{info['version']} - سابق {datetime.now():%Y%m%d%H%M%S}")
    part.rename(dest)
    prev = active()
    cur = version_info()["version"]
    state = {"state": "pending", "version": info["version"], "dir": f"versions/{info['version']}",
             "previous_version": cur, "previous_dir": prev.get("dir", "") if prev.get("state") in ("active", "pending") else "",
             "safety_backup": str(safety), "staged_at": _now(), "sha256": info["sha256"]}
    _write_active(state)
    record(db, actor, "update.staged", "system", info["version"], {"version": cur},
           {"version": info["version"], "sha256": info["sha256"], "signed": info["signed"]})
    db.commit()
    return {**info, "staged": True, "safety_backup": str(safety)}


def rollback(db: Session, actor=None) -> dict:
    """«ارجع إلى الإصدار السابق»: عند إعادة التشغيل يعمل الإصدار السابق، وتُحفظ القاعدة الحالية باسم آخر (لا تُحذف)
    وتُسترد نسخة الأمان التي أُخذت قبل التحديث. ما أُضيف بعد التحديث يبقى في القاعدة المحفوظة جانبًا."""
    from marsad.audit import record

    a = active()
    if a.get("state") not in ("active", "pending") or not a.get("safety_backup"):
        raise UpdateError("لا إصدار سابق للرجوع إليه من هنا (لم يُطبَّق تحديث من ملف على هذا الجهاز).")
    # لم يعمل الإصدار الجديد بعد (لم يُعد تشغيل البرنامج): إلغاء التحديث فقط، فالقاعدة لم تتغيّر
    a.update(state="cancelled" if a.get("state") == "pending" else "rollback", requested_at=_now())
    _write_active(a)
    record(db, actor, "update.rollback", "system", a.get("version", ""), {"version": a.get("version")},
           {"version": a.get("previous_version"), "restore": Path(a["safety_backup"]).name})
    db.commit()
    return a


# ---------- قناة الإصدارات العامة ----------

def channel(db: Session) -> dict:
    v = _get(db, CHANNEL_KEY, {}) or {}
    return v if isinstance(v, dict) else {}


def channel_url(db: Session) -> str:
    return (channel(db).get("url") or "").strip()


def set_channel(db: Session, url: str, actor=None) -> dict:
    from marsad.rbac.service import set_setting

    url = (url or "").strip()
    if url and not url.startswith("https://"):
        raise UpdateError("رابط قناة الإصدارات يبدأ بـ https://، أو اتركه فارغًا لإيقاف التحقق.")
    cur = channel(db)
    set_setting(db, CHANNEL_KEY, {**cur, "url": url, **({} if url else {"latest": None, "error": ""})}, actor)
    return channel(db)


def check_channel(db: Session) -> dict:
    """يقرأ latest.json من القناة: GET عادي دون ملفات تعريف ولا رقم جهاز ولا اسم غرفة الأخبار."""
    from sqlalchemy.orm.attributes import flag_modified

    from marsad.models import SystemSetting
    from marsad.monitor import fetch

    url = channel_url(db)
    if not url:
        return {"checked": False}
    cur = channel(db)
    try:
        r = fetch.get(url, check_robots=False, max_bytes=256 * 1024)
        latest = json.loads(r.content)
        if not isinstance(latest, dict) or not latest.get("version"):
            raise ValueError("لا رقم إصدار في الملف")
        latest = {k: latest.get(k) for k in ("version", "date", "notes", "files", "page")}
        cur.update(latest=latest, error="", checked_at=_now())
    except Exception as e:  # noqa: BLE001 — قناة لا تجيب لا توقف شيئًا
        cur.update(error=str(e)[:300], checked_at=_now())
    row = db.get(SystemSetting, CHANNEL_KEY)
    if row is None:
        db.add(SystemSetting(key=CHANNEL_KEY, value=cur))
    else:
        row.value = cur
        flag_modified(row, "value")
    db.commit()
    return status(db)


def status(db: Session) -> dict:
    v = version_info()
    ch = channel(db)
    latest = ch.get("latest") or {}
    from marsad.config import get_settings

    return {"version": v, "mode": get_settings().mode, "active": active(), "public_keys": len(public_keys(db)),
            "builtin_keys": len(builtin_keys()),
            "channel": {"url": ch.get("url", ""), "checked_at": ch.get("checked_at"), "error": ch.get("error", ""),
                        "latest": latest or None,
                        "available": bool(latest.get("version") and newer(str(latest["version"]), v["version"]))}}
