"""العمل الميداني والأجهزة المتواضعة (K4): حالة الاتصال والإصدار للشريط، والإدارة: «اتصال محدود»، الصيانة الفائتة،
التحديث من ملف وقناة الإصدارات، الرجوع إلى الإصدار السابق، ورقة الاسترداد، والنسخة خارج الخادم."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from marsad.api.deps import current_user, require
from marsad.auth import service as auth
from marsad.core import jobs
from marsad.db import get_db
from marsad.models import User

router = APIRouter(tags=["ops"])
manage_system = require("system.manage")
UPDATE_LIMIT = 640 * 1024 * 1024


def _err(e: Exception, code: int = 422):
    raise HTTPException(code, str(e)) from None


def _password(actor: User, password: str) -> None:
    try:
        auth._ph.verify(actor.password_hash or "", password)
    except Exception:  # noqa: BLE001
        raise HTTPException(403, "كلمة المرور غير صحيحة") from None


# ---------- للجميع: الشريط ----------

@router.get("/api/ops/status")
def ops_status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """ما يظهر في الشريط: الجهاز دون إنترنت، «اتصال محدود»، ساعة الجهاز، ومنطقة غرفة الأخبار الزمنية."""
    from marsad.core import exports
    from marsad.core.arabic import tz_ar
    from marsad.ops import netstate
    from marsad.version import info

    st = netstate.state(db)
    tz = exports.context(db).tz
    out = {"offline": bool(st.get("offline_since")), "offline_since": st.get("offline_since"), "metered": netstate.metered(db),
           "clock": netstate.clock(db), "version": info()["version"], "newsroom_tz": tz.key, "newsroom_tz_ar": tz_ar(tz.key)}
    from marsad.rbac.service import effective_permissions

    if "system.manage" in effective_permissions(user):
        from marsad import backups
        from marsad.ops import updates

        u = updates.status(db)
        out["update_available"] = u["channel"]["latest"] if u["channel"]["available"] else None
        out["update_state"] = u["active"].get("state")
        out["backup_reminder"] = next((w for w in backups.warnings(db) if w["kind"] == "no_external"), None)
    return out


# ---------- الإدارة ----------

@router.get("/api/admin/ops")
def ops_admin(_: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad.core.paths import ensure_storage
    from marsad.ops import device, maintenance, netstate, offsite, updates

    from marsad.transfer import snapshots

    dev = {**device.summary(ensure_storage()), "snapshots": snapshots(db.get_bind())}  # نسخ القاعدة قبل التحديثات (Q5)
    return {"net": netstate.summary(db), "maintenance": maintenance.summary(db), "updates": updates.status(db),
            "device": dev, "offsite": offsite.summary(db), "recovery": _recovery_state(db)}


@router.post("/api/admin/ops/snapshots/prune")
def ops_snapshots_prune(actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    """«أفرغ المساحة»: تُحذف نسخ القاعدة من التحديثات السابقة، وتبقى نقطة الرجوع الحالية."""
    from marsad.audit import record
    from marsad.transfer import drop_snapshots

    r = drop_snapshots(db.get_bind())
    record(db, actor, "storage.snapshots_pruned", "system", "", None, {"dropped": r["dropped"], "freed": r["freed"]})
    db.commit()
    return r



class MeteredIn(BaseModel):
    mode: str = Field(max_length=10)


@router.put("/api/admin/ops/metered")
def ops_metered(body: MeteredIn, actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad.ops import netstate

    try:
        netstate.set_metered(db, body.mode, actor)
    except ValueError as e:
        _err(e)
    db.commit()
    return netstate.summary(db)


@router.post("/api/admin/ops/maintenance/run")
def ops_maintenance(actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    """«شغّل الصيانة الآن»: ما فات موعده (في الخلفية)."""
    from marsad.audit import record
    from marsad.ops import maintenance

    record(db, actor, "maintenance.run", "system", "", None, None)
    db.commit()

    def run(s, progress):
        progress(0, 1)
        return maintenance.run_due(s, warm=True)

    return jobs.start("maintenance.run", actor.id, run, title="الصيانة")


# ---------- التحديث ----------

def _incoming() -> Path:
    from marsad.ops import updates

    d = updates.updates_dir() / "incoming"
    d.mkdir(parents=True, exist_ok=True)
    return d


@router.post("/api/admin/updates/inspect")
def update_inspect(file: UploadFile = File(...), fingerprint: str = Form(""), _: User = Depends(manage_system),
                   db: Session = Depends(get_db)):
    """يفحص ملف التحديث دون تطبيقه: الإصدار، البصمة، التوقيع، وما الناقص."""
    import shutil

    from marsad.ops import updates

    name = os.path.basename(file.filename or "")
    if not name.lower().endswith(updates.EXT):
        raise HTTPException(422, "اختر ملف تحديث لمرصد التحقق (ينتهي بـ ‎.marsad-update).")
    path, _size = jobs.spool(file, UPDATE_LIMIT, "ملف التحديث أكبر من المتوقع.")
    dest = _incoming() / name
    shutil.move(path, dest)
    try:
        return updates.inspect(db, dest, fingerprint)
    except updates.UpdateError as e:
        _err(e)


class ApplyIn(BaseModel):
    file: str = Field(max_length=300)
    fingerprint: str = Field("", max_length=200)
    password: str = Field(max_length=1024)


@router.post("/api/admin/updates/apply")
def update_apply(body: ApplyIn, actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    """نسخة أمان ثم فكّ التحديث (في الخلفية). يُطبَّق عند إعادة تشغيل البرنامج."""
    from marsad.ops import updates

    _password(actor, body.password)
    f = _incoming() / os.path.basename(body.file)
    if not f.is_file():
        raise HTTPException(404, "افتح ملف التحديث أولًا.")
    info = updates.inspect(db, f, body.fingerprint)
    if not info["ok"]:
        raise HTTPException(422, " ".join(info["problems"]))
    aid = actor.id

    def run(s, progress):
        progress(1, 3)
        try:
            actor_ = s.get(User, aid)
            return updates.stage(s, f, body.fingerprint, actor_)
        except updates.UpdateError as e:
            raise ValueError(str(e)) from None

    return jobs.start("update.apply", actor.id, run, title="تطبيق التحديث")


class PasswordIn(BaseModel):
    password: str = Field(max_length=1024)


@router.post("/api/admin/updates/rollback")
def update_rollback(body: PasswordIn, actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad.ops import updates

    _password(actor, body.password)
    try:
        return updates.rollback(db, actor)
    except updates.UpdateError as e:
        _err(e, 409)


class ChannelIn(BaseModel):
    url: str = Field("", max_length=500)
    password: str = Field("", max_length=500)


def _trust_change(db: Session, actor: User, password: str, summary: str, payload: dict) -> None:
    """مفتاح التوقيع وقناة الإصدارات هما ما يقرر أي ملف يُقبل تحديثًا (r3 #9): كلمة المرور، وموافقة ثانية إن فعّلها المدير،
    وتنبيه لمن يراقب العمليات الحساسة."""
    from marsad.org import sensitive

    _password(actor, password)
    sensitive.gate(db, actor, "updates.trust", summary, payload)
    sensitive.alert(db, actor, "updates.trust", summary)


@router.put("/api/admin/updates/channel")
def update_channel(body: ChannelIn, actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad.ops import updates
    from marsad.org import sensitive

    url = (body.url or "").strip()
    if url and not url.startswith("https://"):
        _err(updates.UpdateError("رابط قناة الإصدارات يبدأ بـ https://، أو اتركه فارغًا لإيقاف التحقق."))
    if url != (updates.channel_url(db) or ""):
        try:
            _trust_change(db, actor, body.password, f"قناة الإصدارات: {url or 'إيقاف التحقق'}"[:300], {"url": url})
        except sensitive.NeedsApproval as e:
            db.commit()
            return sensitive.accepted(e)
    try:
        updates.set_channel(db, url, actor)
    except updates.UpdateError as e:
        _err(e)
    db.commit()
    return updates.status(db)


@router.post("/api/admin/updates/check")
def update_check(_: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad.ops import updates

    if not updates.channel_url(db):
        raise HTTPException(409, "ضع رابط قناة الإصدارات أولًا (التحقق متوقف ما دام فارغًا).")
    return updates.check_channel(db)


class KeysIn(BaseModel):
    keys: list[str] = Field(default_factory=list, max_length=5)
    password: str = Field("", max_length=500)


@router.put("/api/admin/updates/keys")
def update_keys(body: KeysIn, actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad.ops import updates
    from marsad.org import sensitive

    try:
        keys = updates.check_keys(body.keys)  # الصيغة أولًا (422)، ثم كلمة المرور
    except updates.UpdateError as e:
        _err(e)
    if keys != [k for k in updates.public_keys(db) if k not in updates.builtin_keys()]:
        what = f"مفاتيح توقيع التحديث: {len(keys)}" + (" (إزالة كل المفاتيح: يُقبل الملف بمطابقة البصمة وحدها)" if not keys else "")
        try:
            _trust_change(db, actor, body.password, what, {"keys": keys})
        except sensitive.NeedsApproval as e:
            db.commit()
            return sensitive.accepted(e)
    try:
        updates.set_public_keys(db, keys, actor)
    except updates.UpdateError as e:
        _err(e)
    db.commit()
    return updates.status(db)


# ---------- ورقة الاسترداد (نسخة الجهاز) ----------

RECOVERY_KEY = "recovery.sheet"


def _recovery_state(db: Session) -> dict:
    from marsad.config import get_settings
    from marsad.rbac.service import get_setting

    v = get_setting(db, RECOVERY_KEY, {}) or {}
    return {"applies": get_settings().mode != "server", "printed_at": v.get("printed_at") if isinstance(v, dict) else None}


@router.post("/api/admin/ops/recovery-sheet")
def recovery_sheet(body: PasswordIn, request: Request, actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    """مفاتيح هذا الجهاز (سر التشفير وكلمة مرور القاعدة) لطباعتها مرة واحدة وحفظها خارج الحاسوب. إن أُعيد تثبيت
    ويندوز وضاع مجلد الإعدادات، تُفتح بها البيانات الموجودة على القرص. لا تُحفظ في الحاسوب نفسه."""
    from datetime import datetime, timezone
    from urllib.parse import urlparse

    from marsad.api.deps import client_ip
    from marsad.audit import record
    from marsad.config import get_settings
    from marsad.rbac.service import set_setting

    if get_settings().mode == "server":
        raise HTTPException(409, "على الخادم: المفاتيح في الملف ‎/srv/marsad/.env؛ احفظ نسخة منه خارج الخادم.")
    _password(actor, body.password)
    secret = os.environ.get("MARSAD_SECRET_KEY", "")
    pg = urlparse(os.environ.get("MARSAD_DATABASE_URL", "")).password or ""
    meili = os.environ.get("MARSAD_MEILI_KEY", "")
    if not secret:
        raise HTTPException(409, "هذا التشغيل بلا سر تشفير من غلاف ويندوز (تشغيل تجريبي)، فلا ورقة له.")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    set_setting(db, RECOVERY_KEY, {"printed_at": now, "by": actor.id}, actor)
    record(db, actor, "recovery.sheet", "system", "", None, None, ip=client_ip(request))
    db.commit()
    lines = ["مرصد التحقق — ورقة الاسترداد", "احفظها خارج الحاسوب (خزانة، مدير كلمات مرور). لا ترسلها لأحد.",
             f"secret_key={secret}", f"pg_password={pg}", f"meili_key={meili}"]
    return {"text": "\n".join(lines), "file_name": "استرداد-المرصد.txt",
            "how": ("بعد إعادة تثبيت ويندوز: ثبّت البرنامج، ثم ضع هذا النص في ملف باسم «استرداد-المرصد.txt» داخل مجلد البيانات "
                    "(مثل D:\\Marsad) وشغّل البرنامج: يفتح بياناتك كما كانت، ثم احذف الملف أو انقله.")}


# ---------- النسخة خارج الخادم ----------

@router.post("/api/admin/offsite/serve/token")
def offsite_token(actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad.config import get_settings
    from marsad.ops import offsite

    if get_settings().mode != "server":
        raise HTTPException(409, "رمز السحب يُنشأ على الخادم. على هذا الحاسوب اكتب عنوان الخادم ورمزه في «اسحب نسخة الخادم».")
    return {"token": offsite.create_token(db, actor),
            "note": "اكتب هذا الرمز في حاسوب غرفة الأخبار («صحة النظام ← اسحب نسخة الخادم»). يظهر الآن مرة واحدة؛ رمز جديد يُبطله."}


@router.delete("/api/admin/offsite/serve/token")
def offsite_revoke(actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad.ops import offsite

    offsite.revoke(db, actor)
    return offsite.summary(db)


@router.get("/api/offsite/manifest")
def offsite_manifest(request: Request, db: Session = Depends(get_db)):
    from marsad.ops import offsite

    if not offsite.token_ok(db, request.headers.get("authorization")):
        raise HTTPException(401, "رمز السحب غير صحيح")
    try:
        return offsite.manifest(db)
    except offsite.OffsiteError as e:
        _err(e, 404)


@router.get("/api/offsite/file")
def offsite_file(path: str, request: Request, db: Session = Depends(get_db)):
    from marsad.ops import offsite

    if not offsite.token_ok(db, request.headers.get("authorization")):
        raise HTTPException(401, "رمز السحب غير صحيح")
    try:
        f = offsite.file_path(db, path)
    except offsite.OffsiteError as e:
        _err(e, 404)
    return FileResponse(f, media_type="application/octet-stream")  # يدعم Range: التنزيل يُستأنف


class PullIn(BaseModel):
    url: str = Field("", max_length=300)
    token: str | None = Field(None, max_length=200)
    ca_pem: str | None = Field(None, max_length=20000)


@router.put("/api/admin/offsite/pull")
def offsite_pull_set(body: PullIn, actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad.ops import offsite

    try:
        return offsite.set_pull(db, body.url, body.token, body.ca_pem, actor)
    except offsite.OffsiteError as e:
        _err(e)


@router.post("/api/admin/offsite/pull/run")
def offsite_pull_run(actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad.ops import offsite

    if not offsite.public(db)["has_token"]:
        raise HTTPException(409, "اكتب عنوان الخادم ورمز السحب أولًا.")

    def run(s, progress):
        try:
            return offsite.pull(s, progress)
        except offsite.OffsiteError as e:
            raise ValueError(str(e)) from None

    return jobs.start("offsite.pull", actor.id, run, title="سحب نسخة الخادم")


# ---------- «التقط من الميدان»: رفع يُستأنف على 3G ----------
# فيديو 150 ميغابايت ينقطع رفعه عند 95% فيبدأ من الصفر. الآن: قطع من 1–2 ميغابايت، والهاتف يسأل «كم وصل؟» ثم يكمل.
# البصمة يحسبها الخادم من جديد على الملف كاملًا (field.capture) ويقارنها ببصمة الهاتف.

CHUNK_MAX = 4 * 1024 * 1024


def _up_dir() -> Path:
    from marsad.core.paths import ensure_storage

    d = ensure_storage().tmp / "field-uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _up(uid: str, user: User) -> tuple[Path, dict]:
    import json
    import re

    if not re.fullmatch(r"[0-9a-f]{32}", uid or ""):
        raise HTTPException(404, "رفع غير موجود")
    meta = _up_dir() / f"{uid}.json"
    try:
        m = json.loads(meta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise HTTPException(404, "انتهى هذا الرفع أو لم يبدأ؛ سيبدأ من جديد.") from None
    if m.get("owner") != user.id:
        raise HTTPException(404, "رفع غير موجود")
    return _up_dir() / f"{uid}.part", m


class UploadStartIn(BaseModel):
    size: int = Field(ge=1)
    name: str = Field("", max_length=200)


def _field_user():
    from marsad.api.deskx import FIELD

    return FIELD


@router.post("/api/field/upload")
def field_upload_start(body: UploadStartIn, user: User = Depends(_field_user()), db: Session = Depends(get_db)):
    import json
    import uuid

    from marsad.deskx import field

    if body.size > field.MAX:
        raise HTTPException(413, "الملف أكبر من 200 ميغابايت. قصّ الفيديو إلى الجزء المهم.")
    uid = uuid.uuid4().hex
    (_up_dir() / f"{uid}.json").write_text(json.dumps({"owner": user.id, "size": body.size, "name": body.name}), encoding="utf-8")
    (_up_dir() / f"{uid}.part").write_bytes(b"")
    return {"id": uid, "received": 0, "chunk": 1024 * 1024}


@router.get("/api/field/upload/{uid}")
def field_upload_state(uid: str, user: User = Depends(_field_user())):
    part, m = _up(uid, user)
    return {"id": uid, "received": part.stat().st_size if part.exists() else 0, "size": m["size"]}


@router.put("/api/field/upload/{uid}")
async def field_upload_chunk(uid: str, request: Request, user: User = Depends(_field_user())):
    """قطعة تبدأ عند الموضع X-Offset. قطعة وصلت مرتين (انقطع الرد) لا تُكتب مرتين."""
    part, m = _up(uid, user)
    try:
        off = int(request.headers.get("x-offset", "-1"))
    except ValueError:
        off = -1
    have = part.stat().st_size if part.exists() else 0
    body = await request.body()
    if len(body) > CHUNK_MAX:
        raise HTTPException(413, "القطعة أكبر من المسموح")
    if off < 0 or off > have:
        raise HTTPException(409, f"الموضع غير صحيح؛ وصل حتى {have}")
    if off + len(body) > m["size"]:
        raise HTTPException(422, "القطعة تتجاوز حجم الملف")
    if off < have:  # تكرار: نقص ما وصل منه سابقًا
        body = body[have - off:]
    with open(part, "ab") as f:
        f.write(body)
    return {"received": part.stat().st_size, "size": m["size"]}


@router.post("/api/field/upload/{uid}/finish")
def field_upload_finish(uid: str, claim_id: int | None = Form(None), case_id: int | None = Form(None),
                        device_sha: str = Form(""), captured_at: str = Form(""), lat: float | None = Form(None),
                        lon: float | None = Form(None), accuracy: float | None = Form(None), client_id: str = Form(""),
                        note: str = Form(""), user: User = Depends(_field_user()), db: Session = Depends(get_db)):
    from marsad.deskx import field
    from marsad.rbac.service import effective_permissions

    part, m = _up(uid, user)
    if claim_id and "claims.create" not in effective_permissions(user):
        raise HTTPException(403, "الإرفاق بالشائعة لمن يملك إنشاء الشائعات")
    if part.stat().st_size != m["size"]:
        raise HTTPException(409, f"لم يكتمل الرفع: وصل {part.stat().st_size} من {m['size']}")
    raw = part.read_bytes()
    try:
        r = field.capture(db, user, raw, m.get("name") or "field.jpg", claim_id=claim_id, case_id=case_id, device_sha=device_sha,
                          captured_at=captured_at, lat=lat, lon=lon, accuracy=accuracy, client_id=client_id, note=note)
    except field.FieldError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    part.unlink(missing_ok=True)
    (_up_dir() / f"{uid}.json").unlink(missing_ok=True)
    return r
