"""ملف النقل: كل شيء من جهاز إلى خادم (أو جهاز آخر) في ملف واحد محمي بعبارة مرور.

يحمل: كل الجداول (الحسابات والأدوار والتفضيلات والمصادر والمواد والقصص والادّعاءات والأحكام والقضايا والتقييم والتدريب...)،
وملفات الأرشيف والرفع والتقارير، والسر الرئيسي القديم مشفّرًا بعبارة المرور.
عند الاستيراد: كل ما شُفّر بالسر القديم (مفاتيح المحركات، مفاتيح القضايا، رموز المنصات وتيليغرام) يُعاد تشفيره بسر الخادم الجديد،
فتُفتح الملفات المشفّرة دون نقل السر القديم إلى إعدادات الخادم.

الاستخدام:
    python -m marsad.transfer export ملف.marsad      (عبارة المرور من MARSAD_TRANSFER_PASSPHRASE أو تُطلب)
    python -m marsad.transfer import ملف.marsad      (على نسخة جديدة لم يُنشأ فيها حساب بعد)
    python -m marsad.transfer backup                 نسخة احتياطية في مجلد النسخ (يوميًا تلقائيًا على الجهاز)
    python -m marsad.transfer restore [ملف]          استعادة آخر نسخة (أو المذكورة)
"""

from __future__ import annotations

import base64
import getpass
import hashlib
import json
import os
import shutil
import sys
import time
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Engine, func, insert, select, text
from sqlalchemy.orm import Session

from marsad import crypto
from marsad.core.paths import ensure_storage
from marsad.db import Base
from marsad.core.arabic import RECORD, count_ar

FORMAT = 3  # 3: جداول على قطع (ذاكرة محدودة) ومفتاح أقوى؛ 2: كل المحتوى مشفّر؛ 1: الإصدار الأول (الجداول نصًا)
LEGACY_FORMATS = {1}
READABLE_FORMATS = {2, 3}
SKIP_TABLES = {"sessions", "session_tokens", "alembic_version"}  # جلسات الدخول لا تنتقل إلى جهاز آخر
# مفاتيح مجلدات المحتوى (الأسماء على القرص من paths.SUBDIRS)؛ archive يشمل ملفات إصدارات سابقة لم تُرتَّب
FILE_DIRS = ("archive", "uploads", "reports", "monitor", "media", "audio", "cases", "claims", "stories", "tools")
# الحقول المشفّرة بالسر الرئيسي: (الجدول، العمود)، وإعدادات النظام بمفاتيحها
ENCRYPTED_COLUMNS = {("engines", "api_key_enc"), ("cases", "key_wrapped"),
                     ("contacts", "data_enc"), ("contact_links", "note_enc"), ("contact_logs", "note_enc"),
                     ("webhooks", "secret_enc"), ("tips", "chat_ref"), ("partner_feeds", "token_enc"),
                     ("users", "totp_secret"), ("users", "totp_pending_secret")}


class TransferError(Exception):
    pass


# اشتقاق المفتاح من عبارة المرور. «s17» (scrypt بذاكرة 128 ميغابايت) للملفات الجديدة؛ «s14» لما سبقها.
KDF = "s17"
_KDF_N = {"s14": 2**14, "s17": 2**17}


def _raw_key(passphrase: str, salt: bytes, kdf: str = "s14") -> bytes:
    if len(passphrase) < 8:
        raise TransferError("عبارة المرور 8 أحرف على الأقل")
    n = _KDF_N.get(kdf)
    if n is None:
        raise TransferError("طريقة اشتقاق المفتاح غير معروفة في هذا الإصدار")
    return hashlib.scrypt(passphrase.encode(), salt=salt, n=n, r=8, p=1, dklen=32, maxmem=256 * 1024 * 1024)


def _pass_key(passphrase: str, salt: bytes) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(_raw_key(passphrase, salt)))


# ---------- تشفير المحتوى (الصيغة 2) ----------
# كل عنصر في الملف يُشفَّر بمفتاح من عبارة المرور (AES-256-GCM) على قطع من 1 ميغابايت، فيُشفَّر الفيديو الكبير
# دون تحميله كله في الذاكرة. اسم العنصر جزء من التوقيع (لا يُبدَّل عنصر بآخر)، والقطعة الأخيرة معلَّمة (لا يُقتطع الملف).

MAGIC = b"MRS2"
# الصيغة 3 (27 ديسمبر): كل قطعة تُضغط (zlib) قبل التشفير، فالمشفَّر لا يكبر نحو ستة أضعاف كما كان (النص المشفّر لا يُضغط).
# أول بايت من القطعة قبل التشفير: 0 = كما هي (صورة أو فيديو لا يصغر بالضغط)، 1 = مضغوطة. الصيغة 2 تبقى مقروءة.
MAGIC3 = b"MRS3"
CHUNK = 1024 * 1024


def _pack(chunk: bytes) -> bytes:
    import zlib

    z = zlib.compress(chunk, 6)
    return b"\x01" + z if len(z) < len(chunk) else b"\x00" + chunk


def _unpack(pt: bytes) -> bytes:
    import zlib

    if not pt:
        raise TransferError("الملف تالف")
    if pt[:1] == b"\x01":
        try:
            return zlib.decompress(pt[1:])
        except zlib.error as e:
            raise TransferError("الملف تالف") from e
    return pt[1:]


class _Seal:
    def __init__(self, key: bytes):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        self.aead = AESGCM(hashlib.sha256(b"marsad-transfer-v2:" + key).digest())

    def _nonce(self, prefix: bytes, i: int) -> bytes:
        return prefix + i.to_bytes(4, "big")

    def write_stream(self, out, name: str, src) -> None:
        """يضغط src (bytes أو ملف مفتوح) ثم يشفّره قطعة قطعة إلى out (ملف مفتوح للكتابة). الذاكرة: قطعتان على الأكثر."""
        import io

        f = io.BytesIO(src) if isinstance(src, (bytes, bytearray)) else src
        prefix = os.urandom(8)
        out.write(MAGIC3 + prefix)
        i, cur = 0, f.read(CHUNK)
        while True:
            nxt = f.read(CHUNK) if cur else b""
            last = not nxt
            ct = self.aead.encrypt(self._nonce(prefix, i), _pack(cur), name.encode() + (b"|last" if last else b"|more"))
            out.write(len(ct).to_bytes(4, "big") + ct)
            if last:
                break
            cur, i = nxt, i + 1

    def write(self, z: zipfile.ZipFile, name: str, src) -> None:
        """src: bytes أو ملف مفتوح للقراءة. العنصر مخزّن دون ضغط الحزمة (مضغوط قبل التشفير)."""
        info = zipfile.ZipInfo(name, date_time=time.localtime()[:6])
        info.compress_type = zipfile.ZIP_STORED
        with z.open(info, "w", force_zip64=True) as out:
            self.write_stream(out, name, src)

    def read_stream(self, f, name: str):
        """يفك تشفير ما كتبته write_stream قطعة قطعة (الصيغتان 2 و3)."""
        from cryptography.exceptions import InvalidTag

        head = f.read(12)
        if head[:4] not in (MAGIC, MAGIC3):
            raise TransferError("الملف تالف أو ليس ملف نقل من «مرصد التحقق»")
        packed = head[:4] == MAGIC3
        prefix, i = head[4:], 0
        while True:
            ln = f.read(4)
            if len(ln) < 4:
                raise TransferError("الملف ناقص (انقطع أثناء النسخ؟)")
            ct = f.read(int.from_bytes(ln, "big"))
            for tag in (b"|more", b"|last"):
                try:
                    pt = self.aead.decrypt(self._nonce(prefix, i), ct, name.encode() + tag)
                    break
                except InvalidTag:
                    pt = None
            if pt is None:
                raise TransferError("عبارة المرور غير صحيحة أو الملف تالف")
            yield _unpack(pt) if packed else pt
            if tag == b"|last":
                return
            i += 1

    def chunks(self, z: zipfile.ZipFile, name: str):
        with z.open(name) as f:
            yield from self.read_stream(f, name)

    def read(self, z: zipfile.ZipFile, name: str) -> bytes:
        return b"".join(self.chunks(z, name))


ROWS_PER_CHUNK = 2000
BYTES_PER_CHUNK = 4 * 1024 * 1024


def snapshot(engine: Engine):
    """اتصال قراءة بلقطة واحدة متسقة لكل الجداول (لا يظهر رابط شائعة دون الشائعة نفسها إن أُضيفت أثناء النسخ).
    PostgreSQL: REPEATABLE READ؛ SQLite: معاملة واحدة (WAL يثبّت ما يراه القارئ من أول قراءة)."""
    from contextlib import contextmanager

    @contextmanager
    def cm():
        with engine.connect() as conn:
            if engine.dialect.name == "postgresql":
                conn = conn.execution_options(isolation_level="REPEATABLE READ")
            with conn.begin():
                yield conn

    return cm()


def row_chunks(conn, table, size: int = ROWS_PER_CHUNK, max_bytes: int = BYTES_PER_CHUNK):
    """صفوف الجدول قطعًا من نص JSONL (bytes)، دون تحميل الجدول كله: (القطعة، عدد صفوفها)."""
    res = conn.execution_options(stream_results=True, yield_per=size).execute(select(table))
    buf: list[str] = []
    nbytes = 0
    for r in res.mappings():
        line = json.dumps({k: _ser(v) for k, v in r.items()}, ensure_ascii=False)
        buf.append(line)
        nbytes += len(line)
        if len(buf) >= size or nbytes >= max_bytes:
            _startup_tick()
            yield "\n".join(buf).encode(), len(buf)
            buf, nbytes = [], 0
    if buf:
        yield "\n".join(buf).encode(), len(buf)


def _startup_tick() -> None:
    """نسخة الأمان قبل الترقية تتقدّم: غلاف ويندوز يرى ذلك فلا يوقف الخادم في منتصفها (ops/startup)."""
    from marsad.ops import startup

    startup.tick()


def _ser(v):
    if isinstance(v, datetime):
        return {"$dt": (v if v.tzinfo else v.replace(tzinfo=timezone.utc)).isoformat()}
    if isinstance(v, date):
        return {"$d": v.isoformat()}
    if isinstance(v, bytes):
        return {"$b": base64.b64encode(v).decode()}
    return v


def _de(v):
    if isinstance(v, dict) and len(v) == 1:
        if "$dt" in v:
            return datetime.fromisoformat(v["$dt"])
        if "$d" in v:
            return date.fromisoformat(v["$d"])
        if "$b" in v:
            return base64.b64decode(v["$b"])
    return v


def _tables():
    import marsad.models  # noqa: F401  يسجّل كل الجداول

    return [t for t in Base.metadata.sorted_tables if t.name not in SKIP_TABLES]


def export_bundle(engine: Engine, out: Path, passphrase: str, include_files: bool = True) -> dict:
    """ملف النقل: كل جدول على قطع مشفّرة (ألفا صف أو 4 ميغابايت لكل قطعة) من لقطة واحدة متسقة للقاعدة، والملفات
    مشفّرة قطعة قطعة؛ فالذاكرة محدودة مهما كبرت القاعدة (يُستعمل أيضًا لنسخة الأمان قبل كل ترقية)."""
    from marsad.migrate import current_revision

    salt = os.urandom(16)
    seal = _Seal(_raw_key(passphrase, salt, KDF))
    paths = ensure_storage()
    counts = {}
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".part")
    # أسماء العناصر داخل الملف أرقام لا أسماء ملفات (أسماء الملفات قد تحمل عنوان تحقيق أو اسم شخص)
    index: dict = {"tables": {}, "files": []}
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
            revision = current_revision(engine)
            tables = _export_tables(engine)
            with snapshot(engine) as conn:
                for n, t in enumerate(tables):
                    entries, total = [], 0
                    for k, (body, rows) in enumerate(row_chunks(conn, t)):
                        entry = f"t/{n:04d}/{k:05d}"
                        seal.write(z, entry, _deflate(body))
                        entries.append(entry)
                        total += rows
                    counts[t.name] = total
                    index["tables"][t.name] = entries
            files = 0
            for d in FILE_DIRS if include_files else ():
                base = paths.dirs[d]
                for p in base.rglob("*"):
                    if p.is_file() and not p.name.endswith(".part"):
                        entry = f"f/{files:06d}"
                        with open(p, "rb") as fh:
                            seal.write(z, entry, fh)
                        index["files"].append({"d": d, "rel": p.relative_to(base).as_posix(), "e": entry})
                        files += 1
            seal.write(z, "secret", crypto.master_secret().encode())
            manifest = {"format": FORMAT, "created_at": datetime.now(timezone.utc).isoformat(), "revision": revision,
                        "tables": counts, "files": files}
            seal.write(z, "index", json.dumps({**index, "manifest": manifest}, ensure_ascii=False).encode())
            # الجزء المقروء دون عبارة المرور: الصيغة والملح وطريقة الاشتقاق فقط (لا أسماء ولا أعداد ولا تواريخ)
            z.writestr("manifest.json", json.dumps({"format": FORMAT, "app": "marsad", "encrypted": True, "kdf": KDF,
                                                    "salt": base64.b64encode(salt).decode()}, indent=1))
    except BaseException:
        tmp.unlink(missing_ok=True)  # لا يبقى نصف ملف
        raise
    tmp.replace(out)
    return manifest


def _export_tables(engine: Engine):
    """جداول الإصدار الحالي؛ وقبل ترحيل معلّق (نسخة الأمان قبل الترقية) تُقرأ الجداول كما هي في القاعدة فعلًا."""
    from marsad.migrate import current_revision, head_revision

    model = _tables()
    if current_revision(engine) == head_revision():
        return model
    from sqlalchemy import MetaData

    md = MetaData()
    md.reflect(engine)
    names = {t.name for t in model}
    return [t for t in md.sorted_tables if t.name in names]


def _deflate(b: bytes) -> bytes:
    import zlib

    return zlib.compress(b, 6)


def _inflate(b: bytes) -> bytes:
    import zlib

    return zlib.decompress(b)


_PLAIN_TOTP = __import__("re").compile(r"[A-Z2-7]{16,64}")


def _rekey(old: Fernet, new_secret: str):
    new = Fernet(crypto.derive(new_secret))

    def f(token: str | None):
        if not token or token.startswith("u1:"):  # دفتر المصادر بالتشفير الخاص: مفتاحه عند صاحبه لا سر البرنامج
            return token
        if _PLAIN_TOTP.fullmatch(token):  # سر خطوتين نصي من تثبيت قديم: يُشفَّر عند أول دخول
            return token
        try:
            return new.encrypt(old.decrypt(token.encode())).decode()
        except InvalidToken:
            raise TransferError("تعذّر فك تشفير بيانات في الملف: الملف تالف أو من إصدار مختلف") from None

    return f


def _rekey_setting(key: str, value, f):
    if key == "social.providers" and isinstance(value, dict):
        return {p: {**c, "secret": f(c.get("secret"))} for p, c in value.items()}
    if key == "alerts.telegram" and isinstance(value, dict) and value.get("token"):
        return {**value, "token": f(value["token"])}
    if key == "factcheck.google" and isinstance(value, dict) and value.get("key"):
        return {**value, "key": f(value["key"])}
    if key == "backup.packages" and isinstance(value, list):
        return [{**p, "passphrase_enc": f(p["passphrase_enc"])} if isinstance(p, dict) and p.get("passphrase_enc") else p
                for p in value]
    return value


class _Bundle:
    """يقرأ ملف النقل بصيغتيه: 2 (كل شيء مشفّر) و1 (الإصدار السابق: الجداول نصًا، مع تحذير)."""

    def __init__(self, z: zipfile.ZipFile, passphrase: str):
        self.z = z
        try:
            head = json.loads(z.read("manifest.json"))
        except (KeyError, json.JSONDecodeError):
            raise TransferError("ليس ملف نقل من «مرصد التحقق»") from None
        fmt = head.get("format")
        salt = base64.b64decode(head.get("salt") or "")
        self.warnings: list[str] = []
        if fmt in READABLE_FORMATS:
            self.seal = _Seal(_raw_key(passphrase, salt, head.get("kdf") or "s14"))
            try:
                idx = json.loads(self.seal.read(z, "index"))
            except TransferError:
                raise TransferError("عبارة المرور غير صحيحة") from None
            self.manifest = idx["manifest"]
            self._tables = idx["tables"]
            self._files = idx["files"]
            self.old_secret = self.seal.read(z, "secret").decode()
        elif fmt in LEGACY_FORMATS:
            self.seal = None
            self.manifest = head
            try:
                self.old_secret = _pass_key(passphrase, salt).decrypt(z.read("secret.enc")).decode()
            except InvalidToken:
                raise TransferError("عبارة المرور غير صحيحة") from None
            names = set(z.namelist())
            self._tables = {n[7:-6]: n for n in names if n.startswith("tables/") and n.endswith(".jsonl")}
            self._files = []
            for n in names:
                if n.startswith("files/") and not n.endswith("/") and n.count("/") >= 2:
                    _, d, rel = n.split("/", 2)
                    self._files.append({"d": d, "rel": rel, "e": n})
            self.warnings.append("هذا ملف نقل من إصدار سابق: جداوله غير مشفّرة داخل الملف. بعد الاستيراد احذف الملف القديم "
                                 "من أي مكان نسخته إليه، وأنشئ ملف نقل جديدًا (مشفّرًا كله) إن احتجت.")
        else:
            raise TransferError("صيغة ملف النقل غير مدعومة في هذا الإصدار")

    def table(self, name: str) -> list[dict] | None:
        parts = self.table_parts(name)
        if parts is None:
            return None
        return [r for part in parts for r in part]

    def table_parts(self, name: str):
        """صفوف الجدول قطعة قطعة (قائمة صفوف لكل قطعة)، أو None إن لم يكن في الملف."""
        e = self._tables.get(name)
        if e is None:
            return None
        entries = e if isinstance(e, list) else [e]

        def gen():
            for entry in entries:
                raw = _inflate(self.seal.read(self.z, entry)) if self.seal else self.z.read(entry)
                yield [json.loads(line) for line in raw.decode().splitlines() if line.strip()]

        return gen()

    def files(self):
        """(المجلد، المسار النسبي، دالة تكتب المحتوى في ملف مفتوح)؛ المسارات الخطرة مرفوضة."""
        for f in self._files:
            d, rel = f["d"], f["rel"]
            if d not in FILE_DIRS or not safe_rel(rel):
                continue

            def copy(fdst, e=f["e"]):
                if self.seal:
                    for c in self.seal.chunks(self.z, e):
                        fdst.write(c)
                else:
                    with self.z.open(e) as fsrc:
                        shutil.copyfileobj(fsrc, fdst)

            yield d, rel, copy


def safe_rel(rel: str) -> bool:
    """مسار نسبي داخل المجلد فقط: لا «..»، ولا مسار مطلق (/ أو \\ أو حرف قرص C:)، ولا شرطة عكسية."""
    if not rel or "\\" in rel or "\x00" in rel:
        return False
    if rel.startswith("/") or (len(rel) > 1 and rel[1] == ":"):
        return False
    from pathlib import PurePosixPath

    parts = PurePosixPath(rel).parts
    if PurePosixPath(rel).is_absolute() or ".." in parts:
        return False
    return not (os.name == "nt" and any(":" in x for x in parts))  # «a:b» على ويندوز مجرى بيانات مخفي


def revision_relation(rev: str | None, here: str | None) -> str:
    """same | older | newer: موقع إصدار قاعدة بيانات النسخة من إصدار هذا البرنامج."""
    if rev == here:
        return "same"
    from alembic.script import ScriptDirectory
    from alembic.config import Config

    from marsad.migrate import MIGRATIONS

    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    sd = ScriptDirectory.from_config(cfg)
    known = {r.revision for r in sd.walk_revisions()}
    if rev not in known:
        return "newer"
    return "older"


def upgrade_rows(rev: str, data: dict[str, list[dict]]) -> dict[str, list[dict]]:
    """صفوف من إصدار قاعدة بيانات أقدم: تُحمَّل في قاعدة مؤقتة بإصدارها، ثم تُرحَّل إلى الإصدار الحالي، وتُقرأ منها.
    هكذا تُطبَّق الترحيلات نفسها على النسخة القديمة (أعمدة جديدة بقيمها الافتراضية، وتحويلات البيانات)."""
    import tempfile

    from alembic import command
    from sqlalchemy import MetaData, create_engine

    from marsad.migrate import _config

    tmpdir = Path(tempfile.mkdtemp(prefix="marsad-upgrade-", dir=ensure_storage().tmp))
    eng = create_engine(f"sqlite:///{tmpdir / 'old.db'}")
    try:
        with eng.begin() as conn:
            command.upgrade(_config(conn), rev)
        md = MetaData()
        md.reflect(eng)
        with eng.begin() as conn:
            conn.exec_driver_sql("PRAGMA foreign_keys = OFF")
            for t in md.sorted_tables:
                rows = data.get(t.name)
                if not rows:
                    continue
                cols = {c.name for c in t.columns}
                rows = [{k: v for k, v in r.items() if k in cols} for r in rows]
                conn.execute(t.delete())
                for k in range(0, len(rows), 500):
                    conn.execute(insert(t), rows[k:k + 500])
        with eng.begin() as conn:
            command.upgrade(_config(conn), "head")
        out: dict[str, list[dict]] = {}
        with eng.connect() as conn:
            for t in _tables():
                if t.name in data or t.name in {x.name for x in md.sorted_tables}:
                    try:
                        out[t.name] = [dict(r) for r in conn.execute(select(t)).mappings()]
                    except Exception:  # noqa: BLE001 — جدول لم يكن في الإصدار القديم ولا أنشأه ترحيل
                        continue
        return out
    finally:
        eng.dispose()
        shutil.rmtree(tmpdir, ignore_errors=True)


def import_bundle(engine: Engine, src: Path, passphrase: str, force: bool = False) -> dict:
    from marsad.migrate import current_revision

    with zipfile.ZipFile(src) as z:
        b = _Bundle(z, passphrase)
        manifest = b.manifest
        here = current_revision(engine)
        rel = revision_relation(manifest.get("revision"), here)
        if rel == "newer":
            raise TransferError(f"الملف من إصدار أحدث من هذا البرنامج («{manifest.get('revision')}»). حدّث البرنامج أولًا ثم أعد الاستيراد.")
        from marsad.models import User

        with Session(engine) as s:
            if s.scalar(select(func.count()).select_from(User)) and not force:
                raise TransferError("هذه النسخة فيها حسابات. الاستيراد على نسخة جديدة فقط (قبل إنشاء أول حساب).")
        rekey = _rekey(Fernet(crypto.derive(b.old_secret)), crypto.master_secret())
        tables = _tables()

        def prepared(t, rows0):
            cols = {c.name for c in t.columns}
            rows = []
            for r0 in rows0:
                r = {k: v for k, v in r0.items() if k in cols}
                for (tn, col) in ENCRYPTED_COLUMNS:
                    if tn == t.name and r.get(col):
                        r[col] = rekey(r[col])
                if t.name == "system_settings" and "key" in r:
                    r["value"] = _rekey_setting(r["key"], r.get("value"), rekey)
                rows.append(r)
            return rows

        raw: dict[str, list[dict]] | None = None
        if rel == "older":  # جداول أُلغيت لاحقًا أو أُعيدت تسميتها تُقرأ بأسمائها في الملف؛ الترقية تحتاجها كلها معًا
            raw = {}
            for n in sorted({t.name for t in tables} | set(b._tables)):
                rows = b.table(n)
                if rows is not None:
                    raw[n] = [{k: _de(v) for k, v in r.items()} for r in rows]
            raw = upgrade_rows(manifest["revision"], raw)
            b.warnings.append(f"الملف من إصدار أقدم («{manifest['revision']}») فرُقّيت بياناته إلى الإصدار الحالي أثناء الاستيراد.")
        with engine.begin() as conn:
            for t in reversed(tables):  # بيانات أولية من الترحيل (الأدوار الجاهزة...) تُستبدل بما في الملف
                conn.execute(t.delete())
            for t in tables:
                if raw is not None:
                    parts = [raw[t.name]] if t.name in raw else []
                else:  # الإصدار نفسه: قطعة قطعة، فلا يُحمَّل الجدول كله في الذاكرة
                    gen = b.table_parts(t.name)
                    parts = (([{k: _de(v) for k, v in r.items()} for r in part]) for part in gen) if gen is not None else []
                for part in parts:
                    rows = prepared(t, part)
                    for k in range(0, len(rows), 500):
                        conn.execute(insert(t), rows[k:k + 500])
            if engine.dialect.name == "postgresql":
                for t in tables:
                    if "id" in t.columns and t.columns["id"].autoincrement is not False and t.columns["id"].primary_key:
                        conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{t.name}', 'id'), "
                                          f"COALESCE((SELECT MAX(id) FROM {t.name}), 0) + 1, false)"))
        paths = ensure_storage()
        files = 0
        for d, rel_path, copy in b.files():
            dest = paths.dirs[d] / rel_path
            if not dest.resolve().is_relative_to(paths.dirs[d].resolve()):
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                part = dest.with_name(dest.name + ".part")
                with open(part, "wb") as fdst:
                    copy(fdst)
                part.replace(dest)
                files += 1
        warnings = b.warnings
    try:  # فهرس البحث يُعاد بناؤه إن كان Meilisearch مضبوطًا
        from marsad.search import rebuild

        with Session(engine) as s:
            rebuild(s)
    except Exception:  # noqa: BLE001 — إعادة بناء الفهرس اختيارية
        pass
    return {"tables": manifest["tables"], "files": files, "from": manifest["created_at"], "warnings": warnings,
            "format": manifest.get("format", 1)}


EXPORT_TTL_HOURS = 24


def prune_exports(max_age_hours: int = EXPORT_TTL_HOURS, now: float | None = None) -> int:
    """ملف النقل لا يبقى على الخادم: يُحذف بعد تنزيله، وما لم يُنزَّل يُحذف بعد 24 ساعة (ومعه بقايا تصدير انقطع)."""
    import re
    import time

    d = ensure_storage().exports
    now = now or time.time()
    n = 0
    for p in d.glob("marsad-*.marsad*") if d.is_dir() else ():
        if re.fullmatch(r"marsad-\d{8}-\d{6}\.marsad(\.part)?", p.name) and now - p.stat().st_mtime > max_age_hours * 3600:
            p.unlink(missing_ok=True)
            n += 1
    return n


# ---------- النسخ الاحتياطي (الجهاز) ----------

KEEP = 14


def _backup_pass() -> str:
    """النسخة المحلية تُفتح بسر البرنامج نفسه، فتُستعاد على الجهاز دون سؤال؛ وعلى جهاز آخر تحتاج ملف السر أو ملف نقل."""
    return "backup:" + crypto.master_secret()


def backup_now(engine: Engine) -> Path:
    """نسخة من قاعدة البيانات في مجلد النسخ (الأرشيف لا يُنسخ هنا: ملفاته لا تُحذف ولا تتغيّر، ويُنسخ مع ملف النقل)."""
    d = ensure_storage().backups / "db"
    d.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    out, n = d / f"marsad-{stamp}.marsad", 1
    while out.exists():  # نسختان في الثانية نفسها: لا تُستبدل الأولى أبدًا
        n += 1
        out = d / f"marsad-{stamp}-{n}.marsad"
    export_bundle(engine, out, _backup_pass(), include_files=False)
    for old in sorted(d.glob("marsad-*.marsad"), reverse=True)[KEEP:]:
        old.unlink(missing_ok=True)
    return out


def backup_before_migrate(engine: Engine) -> Path | None:
    """قبل تطبيق ترحيل على قاعدة فيها حسابات: نسخة كاملة من القاعدة كما هي (بإصدارها القديم) في «النسخ الاحتياطي/db»،
    فإن فشل الترحيل أو ظهر خطأ بعده تُستعاد. الاستعادة ترقّي النسخة إلى الإصدار الحالي تلقائيًا (upgrade_rows)."""
    import logging

    from marsad.migrate import current_revision, head_revision

    try:
        cur = current_revision(engine)
        if cur is None or cur == head_revision():
            return None
        with engine.connect() as conn:
            if not conn.execute(text("SELECT 1 FROM users LIMIT 1")).first():
                return None
    except Exception:  # noqa: BLE001 — قاعدة جديدة أو بلا جدول الحسابات
        return None
    preflight(engine)  # المساحة والذاكرة قبل نسخة الأمان: رسالة واضحة بدل توقف في منتصفها
    from marsad.ops import startup

    startup.phase("backup", "نسخة أمان من بياناتك قبل ترقية قاعدة البيانات… لا تطفئ الجهاز. قد يستغرق ذلك دقائق على قرص بطيء.")
    out = backup_now(engine)
    logging.getLogger(__name__).info("نسخة أمان قبل ترقية قاعدة البيانات من %s: %s", cur, out)
    return out


class PreflightError(TransferError):
    pass


BLOCKED_FILE = "update-blocked.txt"
MIN_FREE_RAM = 300 * 1024 * 1024  # النسخ على قطع: نحو 150 ميغابايت ذاكرة، ومعها مفتاح scrypt (128) وهامش


def db_size(engine: Engine) -> int:
    """حجم القاعدة بالبايت (تقدير لحجم نسخة الأمان قبل الضغط)."""
    try:
        if engine.dialect.name == "postgresql":
            with engine.connect() as conn:
                return int(conn.execute(text("SELECT pg_database_size(current_database())")).scalar() or 0)
        f = engine.url.database
        return Path(f).stat().st_size if f and Path(f).exists() else 0
    except Exception:  # noqa: BLE001 — تقدير فقط
        return 0


SNAPSHOT_RE = r"^marsad_(pre|after)_[A-Za-z0-9_]+$"


def snapshot_name(version: str) -> str:
    """الاسم نفسه الذي يعطيه غلاف ويندوز (ops.rs: db_snapshot_name) لنسخة القاعدة قبل التحديث."""
    import re

    return "marsad_pre_" + re.sub(r"[^A-Za-z0-9]", "_", version or "")


def snapshots(engine: Engine) -> list[dict]:
    """نسخ القاعدة الكاملة التي يتركها التحديث من ملف على الجهاز (قبل التحديث marsad_pre_…، وبعد الرجوع marsad_after_…).
    كل واحدة بحجم القاعدة تقريبًا، فتُعدّ في المساحة. على SQLite والخادم: لا شيء."""
    if engine.dialect.name != "postgresql":
        return []
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("SELECT datname, pg_database_size(datname) FROM pg_database "
                                     "WHERE datname ~ :re ORDER BY oid DESC"), {"re": SNAPSHOT_RE}).all()
    except Exception:  # noqa: BLE001 — تقدير فقط
        return []
    from marsad.ops import updates

    a = updates.active()
    keep = snapshot_name(a.get("version", "")) if a.get("state") in ("active", "pending") else ""
    return [{"name": n, "bytes": int(b or 0), "rollback_point": n == keep} for n, b in rows]


def drop_snapshots(engine: Engine) -> dict:
    """«أفرغ المساحة»: تُحذف نسخ القاعدة القديمة كلها، وتبقى نقطة الرجوع الحالية وحدها (إن وُجد تحديث نشط)."""
    import re

    out = {"dropped": [], "freed": 0}
    for s in snapshots(engine):
        if s["rollback_point"] or not re.match(SNAPSHOT_RE, s["name"]):
            continue
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.exec_driver_sql(f'DROP DATABASE IF EXISTS "{s["name"]}"')
        out["dropped"].append(s["name"])
        out["freed"] += s["bytes"]
    return out


def preflight(engine: Engine, free: int | None = None, ram: int | None = None) -> dict:
    """«تحديث آمن»: قبل نسخة الأمان التي تسبق الترقية، هل في قرص النسخ مساحة تكفيها، وفي الجهاز ذاكرة تكفي؟
    إن لم يكفِ: لا ترحيل ولا نسخ، ورسالة تقول ما الناقص وما العمل (يعرضها برنامج الجهاز بدل «لم يستجب الخادم»).
    يُحفظ السبب في logs/update-blocked.txt ويُحذف حين يمر الفحص."""
    import shutil as _sh

    from marsad.core.arabic import size_ar

    paths = ensure_storage()
    need = int(db_size(engine) * 0.8) + 200 * 1024 * 1024  # النسخة مضغوطة؛ هامش للملف المؤقت
    if free is None:
        try:
            free = _sh.disk_usage(paths.backups).free
        except OSError:
            free = None
    if ram is None:
        try:
            import psutil

            ram = psutil.virtual_memory().available
        except Exception:  # noqa: BLE001
            ram = None
    problems = []
    if free is not None and free < need:
        problems.append(f"قرص النسخ الاحتياطي فيه {size_ar(free)} فارغة، ونسخة الأمان تحتاج نحو {size_ar(need)}.")
    if ram is not None and ram < MIN_FREE_RAM:
        problems.append(f"الذاكرة المتاحة {size_ar(ram)}، والنسخة تحتاج نحو {size_ar(MIN_FREE_RAM)}.")
    blocked = paths.logs / BLOCKED_FILE
    if problems:
        msg = ("لم يُطبَّق التحديث بعد: قبل ترقية قاعدة البيانات يأخذ البرنامج نسخة أمان من بياناتك، ولا يكفي لها المكان.\n"
               + "\n".join(problems)
               + "\nما العمل: انسخ إلى قرص خارجي أولًا (صِل قرصًا واختر مكان النسخ الاحتياطي من «الإدارة ← التخزين والإعدادات» "
                 "في الإصدار السابق)، أو أفرغ مساحة أو أغلق البرامج الأخرى، ثم شغّل البرنامج من جديد. بياناتك كما هي لم تتغيّر.")
        try:
            paths.logs.mkdir(parents=True, exist_ok=True)
            blocked.write_text(msg, encoding="utf-8")
        except OSError:
            pass
        raise PreflightError(msg)
    blocked.unlink(missing_ok=True)
    return {"need": need, "free": free, "ram": ram}


def list_backups() -> list[Path]:
    d = ensure_storage().backups / "db"
    return sorted(d.glob("marsad-*.marsad"), reverse=True) if d.exists() else []


def restore_backup(engine: Engine, path: Path) -> dict:
    """يستبدل كل ما في قاعدة البيانات بالنسخة. للاستعادة بعد عطل أو حذف."""
    return import_bundle(engine, path, _backup_pass(), force=True)


def main(argv: list[str] | None = None) -> int:
    from marsad.db import init_engine, migrate

    argv = argv if argv is not None else sys.argv[1:]
    if argv[:1] == ["backup"]:
        engine = init_engine()
        migrate()
        print(f"النسخة: {backup_now(engine)}")
        return 0
    if argv[:1] == ["restore"]:
        engine = init_engine()
        migrate()
        files = list_backups()
        path = Path(argv[1]) if len(argv) > 1 else (files[0] if files else None)
        if path is None:
            print("لا توجد نسخة احتياطية", file=sys.stderr)
            return 1
        r = restore_backup(engine, path)
        print(f"استُعيد {count_ar(sum(r['tables'].values()), RECORD)} من {path.name}")
        return 0
    if len(argv) != 2 or argv[0] not in ("export", "import"):
        print(__doc__)
        return 2
    passphrase = os.environ.get("MARSAD_TRANSFER_PASSPHRASE") or getpass.getpass("عبارة المرور: ")
    engine = init_engine()
    migrate()
    try:
        if argv[0] == "export":
            m = export_bundle(engine, Path(argv[1]), passphrase)
            print(f"صُدّر: {count_ar(sum(m['tables'].values()), RECORD)} و{count_ar(m['files'], 'file')} ← {argv[1]}")
        else:
            r = import_bundle(engine, Path(argv[1]), passphrase)
            print(f"استُورد: {count_ar(sum(r['tables'].values()), RECORD)} و{count_ar(r['files'], 'file')} (من نسخة {r['from']})")
    except TransferError as e:
        print(f"خطأ: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
