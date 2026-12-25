"""«حزمة الخروج» (N5): كل بيانات المرصد بصيغ مفتوحة موثقة، لغرفة أخبار تغادر البرنامج أو تندمج أو لباحث.

- ملف JSON Lines لكل جدول (سطر لكل صف) ونسخة CSV منه، و`schema.md` بالعربية والإنجليزية يشرح كل ملف وأعمدته،
  وكل الأحكام المنشورة DataFeed بصيغة ClaimReview (schema.org).
- خارجها افتراضيًا: خزنة جهات الاتصال، أرقام المرسلين، بيانات التحقيقات المشفّرة، كلمات المرور والرموز والمفاتيح، الجلسات.
  إدخال الثلاثة الأولى يحتاج كتابة عبارة تأكيد حماية البيانات الشخصية حرفيًا.
- عبارة مرور اختيارية: يُشفَّر الملف كله بـ Fernet بمفتاح من scrypt (الطريقة مكتوبة في `README-decrypt.txt`).
لا شيء فيها يحتاج البرنامج لقراءته.
"""

from __future__ import annotations

import base64
import csv
import io
import json
import zipfile
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.db import Base
from marsad.newsroom.common import NewsroomError

CONFIRM = "أؤكد أن الحزمة تحوي بيانات شخصية وسأحميها وفق قانون حماية البيانات الشخصية"
SENSITIVE_TABLES = {
    "contacts": "خزنة جهات الاتصال", "contact_keys": "خزنة جهات الاتصال", "contact_shares": "خزنة جهات الاتصال",
    "contact_links": "خزنة جهات الاتصال", "contact_logs": "خزنة جهات الاتصال",
    "claim_senders": "أرقام المرسلين", "sender_view_grants": "أرقام المرسلين",
    "cases": "بيانات التحقيقات", "case_members": "بيانات التحقيقات", "case_documents": "بيانات التحقيقات",
    "case_records": "بيانات التحقيقات", "custody_log": "بيانات التحقيقات", "drafts": "بيانات التحقيقات",
    "dsr_requests": "طلبات أصحاب البيانات", "breach_incidents": "حوادث خرق البيانات",
}
NEVER_TABLES = {"sessions", "invites", "api_tokens", "webhooks", "webhook_deliveries", "alembic_version", "text_vectors",
                "share_tokens", "totp_secrets", "jobs", "procrastinate_jobs", "procrastinate_events", "procrastinate_periodic_defers",
                "class_invites"}
SECRET_COLUMNS = ("password", "token_hash", "totp", "secret", "key_wrapped", "_enc", "chat_ref", "api_key")
SECRET_SETTINGS = ("token", "key", "secret", "password", "telegram", "smtp")


def _skip_col(name: str) -> bool:
    return any(x in name for x in SECRET_COLUMNS)


def _val(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, bytes):
        return base64.b64encode(v).decode()
    return v


def _csv_cell(v):
    v = _val(v)
    return json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else ("" if v is None else v)


def tables(include_sensitive: bool = False) -> list:
    out = []
    for t in Base.metadata.sorted_tables:
        if t.name in NEVER_TABLES or t.name.startswith("procrastinate"):
            continue
        if t.name in SENSITIVE_TABLES and not include_sensitive:
            continue
        out.append(t)
    return out


def plan(db: Session) -> dict:
    from sqlalchemy import func

    rows = []
    for t in tables(True):
        try:
            n = db.scalar(select(func.count()).select_from(t)) or 0
        except Exception:  # noqa: BLE001 — جدول غير موجود في قاعدة قديمة
            continue
        rows.append({"table": t.name, "rows": n, "sensitive": SENSITIVE_TABLES.get(t.name, "")})
    return {"tables": rows, "confirm": CONFIRM, "excluded_always": sorted(NEVER_TABLES - {"alembic_version"}),
            "note": "لا تحوي الحزمة كلمات مرور ولا رموز وصول ولا مفاتيح."}


SCHEMA_HEAD = """# حزمة الخروج — مرصد التحقق / Exit package — Marsad

## بالعربية
هذه الحزمة نسخة مفتوحة من بيانات غرفة الأخبار، لا تحتاج البرنامج لقراءتها.
- `data/<الجدول>.jsonl`: سطر JSON لكل صف. التواريخ بصيغة ISO 8601 بتوقيت UTC.
- `csv/<الجدول>.csv`: الجدول نفسه بصيغة CSV (UTF-8 مع BOM ليفتحه Excel). الحقول المركّبة نص JSON.
- `claimreview.json`: كل الأحكام المنشورة برابط مقال عام، DataFeed بصيغة ClaimReview من schema.org.
- العلاقات: الأعمدة المنتهية بـ `_id` تشير إلى `id` في جدولها (مثل `claim_id` ← `claims.id`، `author_id` ← `users.id`).
- حذفنا كلمات المرور والرموز والمفاتيح وما شُفّر بمفتاح البرنامج.

## In English
An open copy of the newsroom's data; no Marsad software is needed to read it.
- `data/<table>.jsonl`: one JSON object per row. Dates are ISO 8601 in UTC.
- `csv/<table>.csv`: the same table as CSV (UTF-8 with BOM for Excel). Nested fields are JSON text.
- `claimreview.json`: all published verdicts with a public article URL, as a schema.org ClaimReview DataFeed.
- Relations: columns ending in `_id` point to `id` in their table (`claim_id` → `claims.id`, `author_id` → `users.id`).
- Passwords, tokens, keys and anything encrypted with the program key were removed.

## الجداول / Tables
"""


def build(db: Session, *, include_sensitive: bool = False, confirm: str = "", passphrase: str = "") -> tuple[bytes, dict]:
    if include_sensitive and confirm.strip() != CONFIRM:
        raise NewsroomError(f"لإدخال البيانات الشخصية اكتب العبارة كما هي: «{CONFIRM}»")
    from marsad import federation
    from marsad.rbac.service import get_setting  # noqa: F401 — الإعدادات تُقرأ من جدولها مباشرة

    buf = io.BytesIO()
    summary = {"tables": {}, "sensitive": include_sensitive}
    schema = [SCHEMA_HEAD]
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for t in tables(include_sensitive):
            cols = [c for c in t.columns if not _skip_col(c.name)]
            try:
                result = db.execute(select(*cols)).all()
            except Exception:  # noqa: BLE001 — جدول غير موجود في قاعدة قديمة
                continue
            lines, sio = [], io.StringIO()
            w = csv.writer(sio)
            w.writerow([c.name for c in cols])
            for r in result:
                d = {c.name: _val(v) for c, v in zip(cols, r)}
                if t.name == "system_settings" and any(x in str(d.get("key", "")).lower() for x in SECRET_SETTINGS):
                    continue
                lines.append(json.dumps(d, ensure_ascii=False))
                w.writerow([_csv_cell(v) for v in r])
            z.writestr(f"data/{t.name}.jsonl", "\n".join(lines) + ("\n" if lines else ""))
            z.writestr(f"csv/{t.name}.csv", "\ufeff" + sio.getvalue())
            summary["tables"][t.name] = len(lines)
            schema.append(f"### {t.name} ({len(lines)})\n" + "\n".join(
                f"- `{c.name}` ({c.type})" + (f" → `{next(iter(c.foreign_keys)).target_fullname}`" if c.foreign_keys else "")
                for c in cols) + "\n")
        try:
            z.writestr("claimreview.json", json.dumps(federation.feed(db), ensure_ascii=False, indent=1, default=str))
        except Exception:  # noqa: BLE001 — الأحكام موجودة في claims/verdicts على أي حال
            pass
        z.writestr("schema.md", "\n".join(schema))
    raw = buf.getvalue()
    if passphrase:
        if len(passphrase) < 8:
            raise NewsroomError("عبارة المرور ثمانية أحرف على الأقل.")
        raw = encrypt(raw, passphrase)
        summary["encrypted"] = True
    return raw, summary


DECRYPT_README = """Marsad exit package (encrypted)
Format: b"MARSADX1" + 16-byte salt + Fernet token.
Key = urlsafe_b64encode(scrypt(passphrase, salt, n=2**15, r=8, p=1, dklen=32)).
Python:
    import base64, hashlib
    from cryptography.fernet import Fernet
    raw = open(path, "rb").read(); salt, tok = raw[8:24], raw[24:]
    k = base64.urlsafe_b64encode(hashlib.scrypt(pw.encode(), salt=salt, n=2**15, r=8, p=1, dklen=32, maxmem=2**26))
    open("exit.zip", "wb").write(Fernet(k).decrypt(tok))
"""


def encrypt(raw: bytes, passphrase: str) -> bytes:
    import hashlib
    import os

    from cryptography.fernet import Fernet

    salt = os.urandom(16)
    k = base64.urlsafe_b64encode(hashlib.scrypt(passphrase.encode(), salt=salt, n=2 ** 15, r=8, p=1, dklen=32, maxmem=2 ** 26))
    return b"MARSADX1" + salt + Fernet(k).encrypt(raw)


def decrypt(raw: bytes, passphrase: str) -> bytes:
    import hashlib

    from cryptography.fernet import Fernet

    if raw[:8] != b"MARSADX1":
        raise NewsroomError("ليس ملف حزمة خروج مشفّرًا.")
    salt, tok = raw[8:24], raw[24:]
    k = base64.urlsafe_b64encode(hashlib.scrypt(passphrase.encode(), salt=salt, n=2 ** 15, r=8, p=1, dklen=32, maxmem=2 ** 26))
    return Fernet(k).decrypt(tok)
