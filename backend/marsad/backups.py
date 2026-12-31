"""باقات النسخ الاحتياطي: يختار المدير ما يُنسخ (أقسام قاعدة البيانات ومجلدات الملفات) ومكانه وموعده،
ويسترد من أي نسخة ما يختاره منها.

مكان الباقة على القرص:
    <المكان المختار>/مرصد التحقق - نسخ احتياطية/<اسم الباقة>/
        نسخة - <الباقة> - 2026-11-27 0330.marsad-backup   ملف لكل نسخة: جداول القاعدة وقائمة الملفات
        ملفات/                                              مخزن الملفات المشترك بين نسخ الباقة
        .marsad-backup-store                                 علامة المخزن (وملح التشفير إن وُجد)

ملفات المحتوى لا تتغيّر بعد حفظها، فالمخزن يُنسخ إليه الجديد فقط (نسخ تراكمي)، وكل نسخة تحمل قائمة ما كان
موجودًا وقتها. المخزن لا يُقلَّم حين تُحذف نسخة قديمة.

الاسترداد: «أضف الناقص» (الافتراضي) يعيد ما ليس موجودًا ولا يمس ما تغيّر؛ «استبدل» يعيد الأقسام المختارة كما
كانت في النسخة، ويحذف ما أُضيف بعدها (ومعه ما يرتبط به). قبل كل استرداد تُؤخذ نسخة أمان من الوضع الحالي.
الملفات لا تُحذف عند الاسترداد في أي من الوضعين: يُعاد الناقص فقط.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import shutil
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Engine, Table, and_, delete, func, insert, select, text, tuple_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from marsad import crypto
from marsad.core import naming
from marsad.core.paths import SUBDIRS, disk_available, ensure_storage, expand_path
from marsad.transfer import ENCRYPTED_COLUMNS, KDF, _de, _raw_key, _rekey, _rekey_setting, _Seal, row_chunks, snapshot
from marsad.core.arabic import RECORD, count_ar

log = logging.getLogger(__name__)

FORMAT = 2  # 2: الجداول قطعًا، والملفات المشفّرة بأسماء لا تكشف شيئًا؛ 1: الإصدار الأول
BLOBS = "_"  # مجلد الملفات المشفّرة داخل المخزن (أسماؤها بصمات لا عناوين)
ROOT_NAME = "مرصد التحقق - نسخ احتياطية"
STORE_NAME = "ملفات"
MARKER = ".marsad-backup-store"
EXT = ".marsad-backup"
SETTING = "backup.packages"
SAFETY_KEEP = 5

# ---------- ما يمكن نسخه ----------

DB_GROUPS: dict[str, dict] = {
    "accounts": {"label": "الحسابات والإعدادات", "hint": "المستخدمون وأدوارهم وتفضيلاتهم، المحركات ومفاتيحها، إعدادات البرنامج",
                 "tables": ["users", "roles", "role_permissions", "role_templates", "user_roles", "user_permissions", "user_preferences",
                            "invites", "system_settings", "engines", "api_tokens", "webhooks", "audit_log",
                            "dsr_requests", "breach_incidents", "approval_requests",  # سجل حماية البيانات الشخصية
                            "assistant_grants", "verification_agents"]},  # ما يُسمح للمساعد ووكلاء التحقق (O2)
    "monitor": {"label": "المصادر والأخبار", "hint": "المواقع والقنوات، والأخبار المرصودة ونسخها",
                "tables": ["outlets", "sources", "items", "item_versions", "item_facets"]},  # item_facets: حساب مسبق يُعاد بناؤه
    "stories": {"label": "القصص والكيانات", "hint": "تجميع القصص، والأشخاص والجهات وتصريحاتهم ووعودهم",
                "tables": ["stories", "entities", "entity_mentions", "statements", "promises"]},
    "claims": {"label": "الشائعات والادعاءات", "hint": "الشائعات وأدلتها وأحكامها والتصحيحات",
               "tables": ["claims", "claim_items", "evidence", "verdicts", "corrections", "campaigns", "claim_notes", "claim_appeals",
                          "claim_places", "verification_notes",
                          "claim_senders", "sender_view_grants",  # مرسلو واتساب (مشفّرون) ومن يراهم (J1)
                          "text_vectors", "partner_feeds", "partner_verdicts",  # متجهات المعنى وأحكام المراصد الشريكة
                          # أدوات المكتب: المتحدثون، المخاطر القانونية، الحدث الجاري، صفحات «كيف تحققنا»
                          "speaker_profiles", "speaker_links", "legal_risks", "crisis_events", "crisis_links", "crisis_entries",
                          "verdict_pages",
                          "factcheck_reviews", "prebunks", "card_codes", "reach_counts",  # أرشيف أحكام منصات التحقق (K3)
                          "verification_plans",  # خطط التحقق المقترحة (O2)
                          "claim_merges", "publications"]},  # دمج الشائعات وسجل النشر (0043)
    "labs": {"label": "فحوص الصور والفيديو والصوت", "hint": "سجل ما فُحص ونتائج كل فحص",
             "tables": ["media_files", "media_checks", "trusted_stamps"]},
    "tools": {"label": "أدوات التحقق", "hint": "الصفحات المحفوظة، البلاغات، الأرقام الرسمية",
              "tables": ["snapshots", "tips", "official_figures", "live_sessions", "live_segments", "audio_sources", "osm_features"]},
    "cases": {"label": "التحقيقات", "hint": "التحقيقات وأعضاؤها ووثائقها وسجلاتها ومسوداتها، وقوائم العقوبات",
              "tables": ["cases", "case_members", "case_documents", "case_records", "custody_log", "drafts", "sanction_entries"]},
    "ratings": {"label": "تقييم المواقع", "hint": "المنهجية والدرجات والوسوم وحق الرد",
                "tables": ["rating_methodologies", "rating_scores", "rating_labels", "rating_replies", "site_signals"]},
    "engines_log": {"label": "سجل تشغيل المحركات", "hint": "ما شُغّل من مهام الذكاء الاصطناعي ونتائجه وقرارات الدمج",
                    "tables": ["engine_batches", "engine_runs", "engine_decisions", "merge_runs"]},
    "desk": {"label": "عمل الصحفي اليومي", "hint": "جهات الاتصال (مشفّرة)، طلبات المعلومات، قوائم «قبل النشر»، الترجمات",
             "tables": ["contacts", "contact_keys", "contact_shares", "contact_links", "contact_logs", "info_requests", "prepublish_checks",
                        "translations", "glossary_terms", "projects", "project_links", "desks", "desk_members", "shift_slots", "handoffs", "staff_training", "coalition_items"]},
    "reports": {"label": "التقارير والتنبيهات والتدريب", "hint": "الموجز والتقارير، التنبيهات وإرسالها، التمارين وإجاباتها، والصفوف والواجبات والدروس",
                "tables": ["reports", "notifications", "alert_deliveries", "exercises", "submissions", "webhook_deliveries",
                           "bulletins", "season_rules",
                           "training_classes", "class_members", "assignments", "assignment_answers", "lesson_progress", "custom_lessons",
                           "weekly_challenges", "challenge_entries", "certificates", "class_invites", "peer_reviews", "hint_uses",
                           "eval_examples", "eval_runs"]},  # أمثلة فحص جودة التحليل العربي وسجله (K3)
}
# جداول لا تُنسخ: جلسات الدخول (تنتهي وحدها)
SKIP_TABLES = {"sessions", "session_tokens", "alembic_version"}

FILE_GROUPS: dict[str, dict] = {
    "monitor": {"label": SUBDIRS["monitor"], "hint": "صفحات الأخبار المؤرشفة", "dirs": [SUBDIRS["monitor"], "archive/pages"]},
    "media": {"label": SUBDIRS["media"], "hint": "الصور والفيديو التي فُحصت", "dirs": [SUBDIRS["media"], "archive/media"]},
    "audio": {"label": SUBDIRS["audio"], "hint": "التسجيلات", "dirs": [SUBDIRS["audio"]]},
    "cases": {"label": SUBDIRS["cases"], "hint": "وثائق التحقيقات", "dirs": [SUBDIRS["cases"], "archive/cases"]},
    "claims": {"label": SUBDIRS["claims"], "hint": "ما صُدّر من الشائعات", "dirs": [SUBDIRS["claims"]]},
    "stories": {"label": SUBDIRS["stories"], "hint": "مسودات Word", "dirs": [SUBDIRS["stories"]]},
    "reports": {"label": SUBDIRS["reports"], "hint": "الموجز والتقارير المحفوظة", "dirs": [SUBDIRS["reports"]]},
    "tools": {"label": SUBDIRS["tools"], "hint": "الصفحات المحفوظة ولقطاتها", "dirs": [SUBDIRS["tools"], "archive/snapshots"]},
    "foi": {"label": SUBDIRS["foi"], "hint": "ردود الجهات على طلبات المعلومات ومرفقاتها", "dirs": [SUBDIRS["foi"]]},
    "training": {"label": SUBDIRS["training"], "hint": "جداول درجات الصفوف المصدّرة", "dirs": [SUBDIRS["training"]]},
    "legal": {"label": SUBDIRS["legal"], "hint": "نسخ الإنذارات والشكاوى (مشفّرة)", "dirs": [SUBDIRS["legal"]]},
}


class BackupError(Exception):
    pass


def _tables() -> dict[str, Table]:
    import marsad.models  # noqa: F401
    from marsad.db import Base

    return {t.name: t for t in Base.metadata.sorted_tables if t.name not in SKIP_TABLES}


def _order() -> list[str]:
    import marsad.models  # noqa: F401
    from marsad.db import Base

    return [t.name for t in Base.metadata.sorted_tables if t.name not in SKIP_TABLES]


def table_group() -> dict[str, str]:
    return {t: g for g, d in DB_GROUPS.items() for t in d["tables"]}


def db_closure(groups: set[str]) -> set[str]:
    """الأقسام المختارة ومعها ما تعتمد عليه (الشائعة يحتاج الخبر الذي يشير إليه، وكل شيء يحتاج الحسابات)."""
    tg, tables = table_group(), _tables()
    out, todo = set(), list(groups)
    while todo:
        g = todo.pop()
        if g in out or g not in DB_GROUPS:
            continue
        out.add(g)
        for tn in DB_GROUPS[g]["tables"]:
            t = tables.get(tn)
            for fk in (t.foreign_keys if t is not None else ()):
                pg = tg.get(fk.column.table.name)
                if pg and pg not in out:
                    todo.append(pg)
    return out


def _file_iter(root: Path, group: str):
    for d in FILE_GROUPS[group]["dirs"]:
        base = root / d
        if not base.is_dir():
            continue
        for dirpath, _dirs, names in os.walk(base):
            for n in names:
                p = Path(dirpath) / n
                yield p.relative_to(root).as_posix(), p


def catalog(db: Session) -> dict:
    """ما يمكن اختياره، بحجمه الحالي، وما يُضاف تلقائيًا مع كل قسم."""
    tables = _tables()
    db_rows = []
    for g, d in DB_GROUPS.items():
        n = sum(db.scalar(select(func.count()).select_from(tables[t])) or 0 for t in d["tables"] if t in tables)
        db_rows.append({"id": f"db:{g}", "label": d["label"], "hint": d["hint"], "rows": n,
                        "needs": [f"db:{x}" for x in sorted(db_closure({g}) - {g})]})
    root = ensure_storage().root
    file_rows = []
    for g, d in FILE_GROUPS.items():
        files = size = 0
        for _rel, p in _file_iter(root, g):
            try:
                size += p.stat().st_size
                files += 1
            except OSError:
                pass
        file_rows.append({"id": f"files:{g}", "label": d["label"], "hint": d["hint"], "files": files, "bytes": size})
    return {"db": db_rows, "files": file_rows,
            "not_included": "فهرس البحث (يُعاد بناؤه)، النماذج المحلية (تُنزَّل من جديد)، السجلات والملفات المؤقتة، وجلسات الدخول."}


def _split(items: list[str]) -> tuple[set[str], set[str]]:
    dbs = {x[3:] for x in items if x.startswith("db:") and x[3:] in DB_GROUPS}
    files = {x[6:] for x in items if x.startswith("files:") and x[6:] in FILE_GROUPS}
    return dbs, files


# ---------- التشفير ----------

def _key(passphrase: str, salt: bytes) -> Fernet:
    """مفتاح الصيغة الأولى (Fernet) لقراءة النسخ القديمة."""
    if len(passphrase) < 8:
        raise BackupError("عبارة المرور 8 أحرف على الأقل")
    k = hashlib.scrypt(passphrase.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return Fernet(base64.urlsafe_b64encode(k))


class _Box:
    """تشفير الصيغة الثانية: AES-GCM على قطع (transfer._Seal) بمفتاح من عبارة المرور بذاكرة scrypt 128 ميغابايت،
    ومفتاح منفصل لأسماء الملفات في المخزن (بصمة HMAC للمسار: الاسم ثابت فيُنسخ الملف مرة واحدة، ولا يكشف عنوانه)."""

    def __init__(self, passphrase: str, salt: bytes, kdf: str = KDF):
        try:
            raw = _raw_key(passphrase, salt, kdf)
        except Exception as e:  # noqa: BLE001 — TransferError برسالة عربية
            raise BackupError(str(e)) from None
        self.seal = _Seal(raw)
        self._names = hashlib.sha256(b"marsad-backup-names:" + raw).digest()

    def blob(self, rel: str) -> str:
        import hmac

        return hmac.new(self._names, rel.encode(), hashlib.sha256).hexdigest()


def _blob_path(store: Path, blob: str) -> Path:
    return store / BLOBS / blob[:2] / f"{blob}.enc"


def _secret_id() -> str:
    return hashlib.sha256(("id:" + crypto.master_secret()).encode()).hexdigest()[:16]


def _store_marker(store_dir: Path, encrypted: bool) -> dict:
    """علامة مخزن الباقة. الملح يُنشأ مرة واحدة، فكل نسخ الباقة تُفتح بعبارة المرور نفسها."""
    m = store_dir / MARKER
    if m.exists():
        info = json.loads(m.read_text(encoding="utf-8"))
        if bool(info.get("salt")) != encrypted:
            raise BackupError("مكان هذه الباقة فيه نسخ " + ("مشفّرة" if info.get("salt") else "غير مشفّرة")
                              + ". غيّر اسم الباقة أو مكانها قبل تغيير التشفير.")
        return info
    info = {"format": FORMAT, "salt": base64.b64encode(os.urandom(16)).decode() if encrypted else ""}
    m.write_text(json.dumps(info), encoding="utf-8")
    return info


# ---------- إنشاء نسخة ----------

def package_dir(dest: str, name: str, store: str | None = None) -> Path:
    """مكان نسخ الباقة. دون مكان (النسخة اليومية افتراضيًا): داخل مجلد «النسخ الاحتياطي» الذي يحدده «التخزين».
    store: اسم مجلد آخر للباقة نفسها حين يتغيّر تشفيرها أو عبارتها (النسخ السابقة تبقى في مجلدها القديم)."""
    folder = naming.clean(store or name, 80) or "باقة"
    if not dest:
        return ensure_storage().backups / folder
    return expand_path(dest) / ROOT_NAME / folder


def pkg_dir(pkg: dict) -> Path:
    return package_dir(pkg.get("dest", ""), pkg["name"], pkg.get("store"))


def _store_state(d: Path) -> str:
    """none | plain | enc: حالة مجلد الباقة على القرص."""
    m = d / MARKER
    if not m.exists():
        return "none"
    try:
        return "enc" if json.loads(m.read_text(encoding="utf-8")).get("salt") else "plain"
    except (OSError, json.JSONDecodeError):
        return "plain"


def create_backup(engine: Engine, items: list[str], store_dir: Path, name: str, passphrase: str | None = None,
                  keep: int = 0, now: datetime | None = None, beat=None) -> dict:
    """ينشئ نسخة في مجلد الباقة. يُرجع ملخصها. القرص غير الموصول يرفع BackupError دون كتابة شيء."""
    from marsad.migrate import current_revision

    if not items:
        raise BackupError("اختر شيئًا واحدًا على الأقل لنسخه")
    if not disk_available(store_dir.parent.parent):
        raise BackupError(f"المكان {store_dir.parent.parent} غير متاح (القرص غير موصول؟)")
    dbs, file_groups = _split(items)
    dbs_all = db_closure(dbs)
    store_dir.mkdir(parents=True, exist_ok=True)
    info = _store_marker(store_dir, bool(passphrase))
    box = _Box(passphrase, base64.b64decode(info["salt"])) if passphrase else None
    now = now or datetime.now()
    stem = f"نسخة - {naming.clean(name, 60) or 'باقة'} - {now:%Y-%m-%d %H%M%S}"
    out, n = store_dir / f"{stem}{EXT}", 1
    while out.exists() or out.with_name(out.name + ".part").exists():  # نسختان في الثانية نفسها: لا تُستبدل الأولى
        n += 1
        out = store_dir / f"{stem} ({n}){EXT}"
    tmp = out.with_name(out.name + ".part")
    counts: dict[str, int] = {}
    tables = _tables()
    files_meta: dict[str, int] = {}
    skipped: list[str] = []  # ملفات تعذّر نسخها (مسار طويل، ملف يقفله برنامج الحماية): تُعدّ وتُذكر، لا تُتجاوز بصمت

    def put(z: zipfile.ZipFile, member: str, body) -> None:
        """body: bytes أو ملف مفتوح. المشفّر قطعة قطعة؛ غير المشفّر مضغوط في الملف."""
        import shutil as _sh

        if box:
            box.seal.write(z, member, body)
        elif isinstance(body, (bytes, bytearray)):
            z.writestr(member, body)
        else:
            with z.open(member, "w", force_zip64=True) as w:
                _sh.copyfileobj(body, w, 1024 * 1024)

    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            revision = current_revision(engine)
            with snapshot(engine) as conn:  # لقطة واحدة متسقة لكل الجداول
                for g in sorted(dbs_all):
                    for tn in DB_GROUPS[g]["tables"]:
                        if tn not in tables:
                            continue
                        total = 0
                        for k, (body, rows) in enumerate(row_chunks(conn, tables[tn])):
                            put(z, f"tables/{tn}/{k:05d}.jsonl", body)
                            total += rows
                            if beat:
                                beat()
                        counts[tn] = total
            root = ensure_storage().root
            store = store_dir / STORE_NAME
            import tempfile

            with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as listing:
                for g in sorted(file_groups):
                    n = 0
                    for rel, p in _file_iter(root, g):
                        if ".." in Path(rel).parts or rel.endswith(".part"):
                            continue
                        blob = box.blob(rel) if box else None
                        target = _blob_path(store, blob) if box else store / rel
                        try:
                            size = p.stat().st_size
                            if not target.exists() or (not box and target.stat().st_size != size):
                                target.parent.mkdir(parents=True, exist_ok=True)
                                part = target.with_name(target.name + ".part")
                                if box:
                                    with open(p, "rb") as src, open(part, "wb") as dst:
                                        box.seal.write_stream(dst, blob, src)
                                else:
                                    shutil.copy2(p, part)
                                part.replace(target)
                        except OSError as e:
                            log.warning("تعذّر نسخ %s: %s", rel, e)
                            skipped.append(rel)
                            continue
                        if beat:
                            beat()
                        line = {"g": g, "rel": rel, "size": size, **({"b": blob} if blob else {})}
                        listing.write((json.dumps(line, ensure_ascii=False) + "\n").encode())
                        n += 1
                    files_meta[g] = n
                listing.seek(0)
                put(z, "files.jsonl", listing)
            if box:
                box.seal.write(z, "secret", crypto.master_secret().encode())
            header = {"format": FORMAT, "app": "marsad", "created_at": datetime.now(timezone.utc).isoformat(), "package": name,
                      "revision": revision, "encrypted": bool(box), "kdf": KDF if box else None, "secret_id": _secret_id(),
                      "items": sorted([f"db:{g}" for g in dbs] + [f"files:{g}" for g in file_groups]),
                      "auto_added": sorted(f"db:{g}" for g in dbs_all - dbs), "tables": counts, "files": files_meta,
                      "audit_head": _audit_head(engine), "skipped_files": len(skipped)}  # رأس سجل العمليات المتسلسل: يكشف لاحقًا حذف سطور من آخره
            z.writestr("header.json", json.dumps(header, ensure_ascii=False, indent=1))
    except BaseException:
        tmp.unlink(missing_ok=True)  # لا يبقى نصف نسخة بجانب النسخ السليمة
        raise
    tmp.replace(out)
    if keep:
        olds = sorted((p for p in store_dir.glob(f"*{EXT}")), key=lambda p: p.stat().st_mtime, reverse=True)
        for p in olds[keep:]:
            p.unlink(missing_ok=True)
        if box:
            _drop_legacy_names(store_dir)
    return {"file": str(out), "size": out.stat().st_size, "tables": sum(counts.values()), "files": sum(files_meta.values()),
            "skipped": len(skipped), "skipped_sample": skipped[:5]}


def _audit_head(engine: Engine) -> dict:
    from marsad.audit import engine_head

    return engine_head(engine)


def _drop_legacy_names(store_dir: Path) -> int:
    """المخزن المشفّر من الصيغة الأولى حفظ الملفات بأسمائها (تكشف عناوين التحقيقات وطلبات المعلومات). حين لا تبقى
    في الباقة نسخة من الصيغة الأولى تحتاجها، تُحذف تلك النسخ المسمّاة (لكل منها نسخة بلا اسم في المخزن الجديد)."""
    for p in store_dir.glob(f"*{EXT}"):
        try:
            with zipfile.ZipFile(p) as z:
                if json.loads(z.read("header.json")).get("format", 1) < 2:
                    return 0
        except (zipfile.BadZipFile, KeyError, OSError, json.JSONDecodeError):
            return 0  # نسخة لا تُقرأ: لا نحذف شيئًا قد تحتاجه
    store = store_dir / STORE_NAME
    n = 0
    if not store.is_dir():
        return 0
    for top in store.iterdir():
        if top.name == BLOBS or not top.is_dir():
            continue
        for dirpath, _d, names in os.walk(top, topdown=False):
            for nm in names:
                if nm.endswith(".enc"):
                    Path(dirpath, nm).unlink(missing_ok=True)
                    n += 1
            try:
                Path(dirpath).rmdir()
            except OSError:
                pass
    return n


# ---------- قراءة النسخ ----------

def list_backups(folder: str) -> list[dict]:
    """النسخ في المجلد المختار: المجلد نفسه، أو «مرصد التحقق - نسخ احتياطية» فيه، أو مجلد باقة."""
    base = expand_path(folder)
    if not base.is_dir():
        raise BackupError("المجلد غير موجود")
    hits: list[Path] = []
    for pattern in (f"*{EXT}", f"*/*{EXT}", f"*/*/*{EXT}"):
        hits += list(base.glob(pattern))
    out = []
    for p in sorted(set(hits), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            out.append({"path": str(p), "name": p.name, "size": p.stat().st_size, **_header(p)})
        except BackupError:
            continue
    return out


def _header(p: Path) -> dict:
    try:
        with zipfile.ZipFile(p) as z:
            h = json.loads(z.read("header.json"))
    except (zipfile.BadZipFile, KeyError, OSError, json.JSONDecodeError):
        raise BackupError("ليس ملف نسخة احتياطية من «مرصد التحقق»") from None
    if h.get("app") != "marsad":
        raise BackupError("ليس ملف نسخة احتياطية من «مرصد التحقق»")
    return {k: h.get(k) for k in ("created_at", "package", "encrypted", "items", "auto_added", "tables", "files", "revision")}


class _Reader:
    """يقرأ النسخة بصيغتيها، جدولًا جدولًا وقطعة قطعة (لا يُحمَّل جدول كامل في الذاكرة)."""

    def __init__(self, p: Path, z: zipfile.ZipFile, h: dict, fernet: Fernet | None, box: _Box | None):
        self.p, self.z, self.h, self.fernet, self.box = p, z, h, fernet, box
        self.format = int(h.get("format") or 1)
        self.encrypted = bool(fernet or box)
        names = z.namelist()
        self._members: dict[str, list[str]] = {}
        for n in names:
            if not n.startswith("tables/"):
                continue
            if self.format >= 2 and n.count("/") == 2:
                self._members.setdefault(n.split("/")[1], []).append(n)
            elif self.format < 2 and n.endswith(".jsonl") and n.count("/") == 1:
                self._members.setdefault(n[7:-6], []).append(n)
        for v in self._members.values():
            v.sort()

    def close(self) -> None:
        self.z.close()

    def _raw(self, member: str) -> bytes:
        if self.box:
            return self.box.seal.read(self.z, member)
        b = self.z.read(member)
        return self.fernet.decrypt(b) if self.fernet else b

    def has_table(self, tn: str) -> bool:
        return tn in self._members

    def table_names(self) -> list[str]:
        return list(self._members)

    def table_parts(self, tn: str):
        """قوائم صفوف (كما في النسخة، قبل التحويل) لكل قطعة."""
        for m in self._members.get(tn, []):
            try:
                raw = self._raw(m)
            except InvalidToken:
                raise BackupError(f"جدول تالف في النسخة: {tn}") from None
            except Exception as e:  # noqa: BLE001 — TransferError من فك القطع
                raise BackupError(f"جدول تالف في النسخة: {tn} ({e})") from None
            yield [json.loads(line) for line in raw.decode().splitlines() if line.strip()]

    def file_lines(self):
        if self.box:
            buf = b""
            for c in self.box.seal.chunks(self.z, "files.jsonl"):
                buf += c
                *lines, buf = buf.split(b"\n")
                for line in lines:
                    if line.strip():
                        yield json.loads(line)
            if buf.strip():
                yield json.loads(buf)
            return
        for line in self._raw("files.jsonl").decode().splitlines():
            if line.strip():
                yield json.loads(line)

    def stored(self, f: dict) -> Path:
        store = self.p.parent / STORE_NAME
        if self.box:
            return _blob_path(store, f["b"])
        return store / (f["rel"] + (".enc" if self.fernet else ""))

    def copy_out(self, f: dict, part: Path) -> None:
        src = self.stored(f)
        if self.box:
            with open(src, "rb") as fin, open(part, "wb") as fout:
                for c in self.box.seal.read_stream(fin, f["b"]):
                    fout.write(c)
        elif self.fernet:
            part.write_bytes(self.fernet.decrypt(src.read_bytes()))
        else:
            shutil.copy2(src, part)

    def old_secret(self) -> str:
        if self.box:
            return self.box.seal.read(self.z, "secret").decode()
        return self.fernet.decrypt(self.z.read("secret.enc")).decode()


def _open(p: Path, passphrase: str | None) -> _Reader:
    if p.suffix != EXT or not p.is_file():
        raise BackupError("اختر ملف نسخة احتياطية (" + EXT + ")")
    z = zipfile.ZipFile(p)
    h = json.loads(z.read("header.json"))
    fernet = box = None
    if h.get("encrypted"):
        if not passphrase:
            z.close()
            raise BackupError("هذه النسخة مشفّرة: اكتب عبارة المرور")
        info = json.loads((p.parent / MARKER).read_text(encoding="utf-8")) if (p.parent / MARKER).exists() else {}
        if not info.get("salt"):
            z.close()
            raise BackupError("ملف علامة المخزن مفقود بجانب النسخة؛ لا يمكن فتحها")
        salt = base64.b64decode(info["salt"])
        try:
            if int(h.get("format") or 1) >= 2:
                box = _Box(passphrase, salt, h.get("kdf") or KDF)
                box.seal.read(z, "secret")
            else:
                fernet = _key(passphrase, salt)
                fernet.decrypt(z.read("secret.enc"))
        except (InvalidToken, BackupError, KeyError, ValueError):
            z.close()
            raise BackupError("عبارة المرور غير صحيحة") from None
        except Exception:  # noqa: BLE001 — TransferError من فك القطع: العبارة خاطئة أو الملف تالف
            z.close()
            raise BackupError("عبارة المرور غير صحيحة") from None
    return _Reader(p, z, h, fernet, box)


def inspect(path: str, passphrase: str | None = None) -> dict:
    p = expand_path(path)
    rd = _open(p, passphrase)
    h = rd.h
    rd.close()
    tg = table_group()
    groups: dict[str, int] = {}
    for tn, n in (h.get("tables") or {}).items():
        g = tg.get(tn)
        if g:
            groups[g] = groups.get(g, 0) + n
    rows = [{"id": f"db:{g}", "label": DB_GROUPS[g]["label"], "rows": n, "auto": f"db:{g}" in (h.get("auto_added") or [])}
            for g, n in groups.items()]
    rows += [{"id": f"files:{g}", "label": FILE_GROUPS[g]["label"], "files": n} for g, n in (h.get("files") or {}).items() if g in FILE_GROUPS]
    return {"path": str(p), "created_at": h["created_at"], "package": h.get("package"), "encrypted": h.get("encrypted"),
            "same_device": h.get("secret_id") == _secret_id(), "contents": rows}


# ---------- الاسترداد ----------

def _pk(t: Table) -> list:
    return list(t.primary_key.columns)


def _key_of(t: Table, r: dict) -> tuple:
    return tuple(r[c.name] for c in _pk(t))


def _restore_table(conn, t: Table, rows: list[dict], replace: bool, existing: set | None = None) -> dict:
    """existing: مفاتيح الصفوف الموجودة (تُقرأ مرة لكل جدول وتُحدَّث بما يُضاف، فالقطع التالية لا تكرره)."""
    pk = _pk(t)
    if existing is None:
        existing = {tuple(x) for x in conn.execute(select(*pk))}
    added = updated = skipped = 0
    if replace and pk:  # الحذف جرى قبل الإضافة (من الأبناء إلى الآباء)؛ هنا تحديث الموجود فقط
        for r in rows:
            k = _key_of(t, r)
            if k in existing:
                cond = and_(*[c == v for c, v in zip(pk, k)])
                vals = {c: v for c, v in r.items() if c not in {x.name for x in pk}}
                if vals:
                    conn.execute(update(t).where(cond).values(**vals))
                updated += 1
    new = [r for r in rows if _key_of(t, r) not in existing]
    existing.update(_key_of(t, r) for r in new)
    for chunk in _chunks(new, 400):
        try:
            with conn.begin_nested():
                conn.execute(insert(t), chunk)
            added += len(chunk)
        except IntegrityError:  # صف يتعارض مع صف أحدث (رابط مكرر مثلًا): يُتجاوز وحده
            for r in chunk:
                try:
                    with conn.begin_nested():
                        conn.execute(insert(t), [r])
                    added += 1
                except IntegrityError:
                    skipped += 1
    return {"added": added, "updated": updated, "removed": 0, "skipped": skipped}


def _chunks(seq, n):
    seq = list(seq)
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def restore(engine: Engine, path: str, items: list[str], mode: str = "merge", passphrase: str | None = None,
            safety: bool = True, reindex: bool = True, with_files: bool = True, sample_rows: int | None = None) -> dict:
    """يسترد من النسخة ما اختير منها. mode: merge (أضف الناقص) أو replace (استبدل الأقسام المختارة).
    الجداول تُقرأ قطعة قطعة (ذاكرة محدودة)، إلا نسخة من إصدار أقدم: تُرقّى كاملة في قاعدة مؤقتة أولًا."""
    from marsad.migrate import current_revision

    if mode not in ("merge", "replace"):
        raise BackupError("طريقة الاسترداد غير معروفة")
    p = expand_path(path)
    rd = _open(p, passphrase)
    h = rd.h
    try:
        dbs, file_groups = _split(items)
        if not with_files:
            file_groups = set()
        if not dbs and not file_groups:
            raise BackupError("اختر شيئًا واحدًا على الأقل لاسترداده")
        available = set(h.get("items") or []) | set(h.get("auto_added") or [])
        missing = [x for x in items if x not in available]
        if missing:
            raise BackupError("هذه النسخة لا تحوي: " + "، ".join(missing))
        from marsad.transfer import revision_relation, upgrade_rows

        rel = revision_relation(h.get("revision"), current_revision(engine)) if dbs else "same"
        if rel == "newer":
            raise BackupError("النسخة من إصدار أحدث من هذا البرنامج. حدّث البرنامج أولًا ثم استردّ منها.")
        rekey = None
        if dbs and h.get("secret_id") != _secret_id():
            if not rd.encrypted:
                raise BackupError("هذه النسخة من جهاز آخر وغير مشفّرة بعبارة مرور، فلا يمكن فتح بياناتها المشفّرة هنا. "
                                  "استعمل «ملف النقل» للانتقال بين الأجهزة، أو استرد الملفات وحدها.")
            rekey = _rekey(Fernet(crypto.derive(rd.old_secret())), crypto.master_secret())

        safety_file = None
        if safety and dbs:  # الملفات لا تُحذف ولا تُستبدل عند الاسترداد، فنسخة الأمان لقاعدة البيانات وحدها
            safety_file = create_backup(engine, [f"db:{g}" for g in dbs], ensure_storage().backups / "قبل الاسترداد",
                                        "أمان قبل الاسترداد", keep=SAFETY_KEEP)["file"]

        result: dict = {"tables": {}, "files": 0, "safety_backup": safety_file}
        if dbs:
            parents = db_closure(dbs) - dbs
            chosen_tables = {t for g in dbs for t in DB_GROUPS[g]["tables"]}
            parent_tables = {t for g in parents for t in DB_GROUPS[g]["tables"]}
            tables = _tables()
            order = [tn for tn in _order() if tn in chosen_tables | parent_tables and rd.has_table(tn)]

            def convert(tn: str, part: list[dict]) -> list[dict]:
                cols = {c.name for c in tables[tn].columns}
                out = []
                for raw in part:
                    r = {k: _de(v) for k, v in raw.items() if k in cols}
                    if rekey:
                        for (tname, col) in ENCRYPTED_COLUMNS:
                            if tname == tn and r.get(col):
                                r[col] = rekey(r[col])
                        if tn == "system_settings" and "key" in r:
                            r["value"] = _rekey_setting(r["key"], r.get("value"), rekey)
                    out.append(r)
                return out

            upgraded: dict[str, list[dict]] | None = None
            if rel == "older":  # نسخة من إصدار أقدم: تُرقّى بالترحيلات نفسها في قاعدة مؤقتة قبل الاسترداد
                data = {tn: [r for part in rd.table_parts(tn) for r in convert(tn, part)] for tn in order}
                up = upgrade_rows(h["revision"], data)
                upgraded = {tn: up.get(tn, []) for tn in data}
                result["upgraded_from"] = h["revision"]

            sampled: dict[str, int] = {}

            def parts(tn: str):
                if upgraded is not None:
                    yield upgraded.get(tn, [])
                    return
                if sample_rows and (h.get("tables") or {}).get(tn, 0) > sample_rows:
                    # اختبار الاسترداد الشهري: كل القطع تُفك وتُقرأ (سلامة النسخة)، وتُسترد آخرها فقط حتى sample_rows صفًا
                    from collections import deque

                    tail: deque = deque()
                    held = 0
                    for part in rd.table_parts(tn):
                        tail.append(part)
                        held += len(part)
                        while tail and held - len(tail[0]) >= sample_rows:
                            held -= len(tail.popleft())
                    sampled[tn] = held
                    for part in tail:
                        yield convert(tn, part)
                    return
                for part in rd.table_parts(tn):
                    yield convert(tn, part)

            removed: dict[str, int] = {}
            with engine.begin() as conn:
                if engine.dialect.name == "sqlite":
                    conn.exec_driver_sql("PRAGMA defer_foreign_keys = ON")
                if mode == "replace":  # الحذف من الأبناء إلى الآباء، ثم الإضافة من الآباء إلى الأبناء
                    for tn in reversed(order):
                        if tn in chosen_tables:
                            t = tables[tn]
                            pk = _pk(t)
                            keep_keys = {_key_of(t, r) for part in parts(tn) for r in part}
                            gone = {tuple(x) for x in conn.execute(select(*pk))} - keep_keys
                            for chunk in _chunks(sorted(gone, key=repr), 400):
                                if len(pk) == 1:
                                    conn.execute(delete(t).where(pk[0].in_([k[0] for k in chunk])))
                                else:
                                    conn.execute(delete(t).where(tuple_(*pk).in_(chunk)))
                                removed[tn] = removed.get(tn, 0) + len(chunk)
                for tn in order:
                    t = tables[tn]
                    pk = _pk(t)
                    existing = {tuple(x) for x in conn.execute(select(*pk))}
                    tot = {"added": 0, "updated": 0, "removed": removed.get(tn, 0), "skipped": 0}
                    for part in parts(tn):
                        r = _restore_table(conn, t, part, mode == "replace" and tn in chosen_tables, existing)
                        for k in ("added", "updated", "skipped"):
                            tot[k] += r[k]
                    result["tables"][tn] = tot
                result["sampled"] = sampled
                if engine.dialect.name == "postgresql":
                    for tn in order:
                        t = tables[tn]
                        if "id" in t.columns and t.columns["id"].primary_key and t.columns["id"].autoincrement is not False:
                            conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{tn}', 'id'), "
                                              f"COALESCE((SELECT MAX(id) FROM {tn}), 0) + 1, false)"))
            kinds = [k for g, k in (("monitor", "items"), ("claims", "claims"), ("stories", "entities"), ("stories", "stories")) if g in dbs]
            if kinds and reindex:
                _reindex(engine, kinds)

        if file_groups:
            from marsad.transfer import safe_rel

            root = ensure_storage().root
            for f in rd.file_lines():
                rel = f["rel"]
                if f["g"] not in file_groups or not safe_rel(rel):
                    continue
                dest = root / rel
                if dest.exists() or not rd.stored(f).exists():
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                part = dest.with_name(dest.name + ".part")
                rd.copy_out(f, part)
                part.replace(dest)
                result["files"] += 1
        return result
    finally:
        rd.close()


def _reindex(engine: Engine, kinds: list[str] | None = None) -> None:
    try:
        from marsad.search import rebuild

        with Session(engine) as s:
            rebuild(s, kinds)
    except Exception:  # noqa: BLE001 — البحث يعود من القاعدة إن لم يكن Meilisearch متاحًا
        pass


# ---------- الباقات وجدولتها ----------

SCHEDULES = ("manual", "daily", "weekly", "monthly")


DAILY_ID = "daily"


def daily_default() -> dict:
    """النسخة اليومية: موجودة من البداية، قاعدة البيانات كاملة كل يوم في مجلد «النسخ الاحتياطي».
    يعدّلها المدير كأي باقة (ما يُنسخ، المكان، الموعد، العدد، التشفير)، ولا تُحذف.

    التثبيت الجديد: مشفّرة من أول نسخة بعبارة مرور يولّدها البرنامج (محفوظة مشفّرة بسرّه)، فمن يصل إلى مجلد النسخ
    وحده لا يقرأ شيئًا. الاسترداد على الجهاز نفسه لا يسأل عنها؛ وللفتح على جهاز آخر يعرضها المدير بكلمة مروره
    من صفحة النسخ ويحفظها، أو يضع عبارة يختارها."""
    import secrets

    from marsad.config import get_settings

    server = get_settings().mode == "server"  # على الخادم: pg_dump كل ليلة هو الأساس، وهذه أسبوعية (انظر ensure_daily)
    return {"id": DAILY_ID, "builtin": True, "name": "النسخة اليومية", "items": _daily_items(),
            "dest": "", "schedule": {"kind": "weekly" if server else "daily", "time": "03:23", "weekday": 4, "day": 1},
            "keep": 4 if server else 14, "encrypt": True, "server_weekly": server,
            "passphrase_enc": crypto.encrypt(secrets.token_urlsafe(24)), "auto_passphrase": True}


def warnings(db: Session) -> list[dict]:
    """تنبيهات صفحة النسخ: نسخة يومية غير مشفّرة (تثبيت قديم)، أو مشفّرة بعبارة لم يطّلع عليها المدير بعد."""
    out = []
    for p in packages(db):
        if p.get("schedule", {}).get("kind", "manual") == "manual":
            continue
        if not p.get("encrypt"):
            out.append({"id": p["id"], "kind": "unencrypted",
                        "text": f"«{p['name']}» غير مشفّرة؛ من يصل إلى المجلد يقرأ كل البيانات.", "action": "ضع عبارة مرور"})
        elif p.get("auto_passphrase") and not p.get("passphrase_seen"):
            out.append({"id": p["id"], "kind": "auto_passphrase",
                        "text": f"«{p['name']}» مشفّرة بعبارة مرور وضعها البرنامج. لتفتحها على جهاز آخر (بعد عطل الجهاز مثلًا) "
                                "اعرض العبارة واحفظها في مكان آمن خارج هذا الجهاز، أو ضع عبارة تختارها.",
                        "action": "اعرض عبارة المرور"})
        if p.get("last_skipped"):
            sample = "، ".join((p.get("last_skipped_sample") or [])[:2])
            out.append({"id": p["id"], "kind": "skipped_files",
                        "text": f"آخر نسخة من «{p['name']}» لم تنسخ {count_ar(p['last_skipped'], 'file')}"
                                + (f" (منها: {sample})" if sample else "") + ".",
                        "detail": "السبب عادة مسار أطول مما يقبله ويندوز أو ملف يقفله برنامج الحماية. "
                                  "انقل مجلد البيانات إلى مسار أقصر (مثل D:\\Marsad) أو أغلق البرنامج الذي يقفل الملف، ثم «انسخ الآن».",
                        "action": "انسخ الآن"})
    out += _drive_warnings(db)
    return out


EXTERNAL_DAYS = 7


def _drive_warnings(db: Session) -> list[dict]:
    """لا نسخة خارج هذا القرص منذ أسبوع، وقرص FAT32 لا يقبل نسخة أكبر من 4 غيغابايت."""
    from marsad.ops import drives

    out = []
    root = ensure_storage().root
    now = datetime.now(timezone.utc)
    ext = [p for p in packages(db) if p.get("dest") and (p.get("target_mount") or "") and not drives.same_disk(Path(p["target_mount"]), root)]
    if (ensure_storage().root.exists()) and packages(db):
        latest = max((datetime.fromisoformat(p["last_run_at"]) for p in ext if p.get("last_run_at")), default=None)
        if latest is None or now - latest > timedelta(days=EXTERNAL_DAYS):
            out.append({"id": "", "kind": "no_external",
                        "text": "لا نسخة احتياطية على قرص خارجي منذ أكثر من أسبوع" if latest else "لا نسخة احتياطية على قرص خارجي بعد",
                        "detail": "إن تعطّل هذا القرص أو سُرق الحاسوب ضاعت النسخ معه. أنشئ باقة إلى قرص USB وصِله مرة في الأسبوع.",
                        "action": "باقة إلى قرص خارجي"})
    for p in packages(db):
        if p.get("dest") and drives.fat_risk(expand_path(p["dest"]), p.get("last_size")):
            out.append({"id": p["id"], "kind": "fat32",
                        "text": f"قرص «{p['name']}» بنظام FAT32 لا يقبل ملفًا أكبر من 4 غيغابايت، والنسخة تقترب من هذا الحجم.",
                        "action": "استعمل قرصًا بنظام NTFS أو exFAT"})
    return out


def _daily_items() -> list[str]:
    """القاعدة كلها؛ وعلى الخادم الملفات أيضًا (الصفحات المؤرشفة وصور المختبر ووثائق التحقيقات): نسخة pg_dump وحدها
    كانت تترك ./data دون نسخة. المخزن تراكمي، فلا يُنسخ كل ليلة إلا الجديد."""
    from marsad.config import get_settings

    items = [f"db:{g}" for g in DB_GROUPS]
    if get_settings().mode == "server":
        items += [f"files:{g}" for g in FILE_GROUPS]
    return sorted(items)


def ensure_daily(db: Session) -> bool:
    """يضيف النسخة اليومية إن لم تكن موجودة (أول تشغيل، أو ترقية من إصدار سابق). يُرجع True إن أضافها.
    على الخادم: النسخة اليومية القديمة (القاعدة وحدها) تُضاف إليها الملفات مرة واحدة."""
    rows = packages(db)
    if any(r["id"] == DAILY_ID for r in rows):
        from marsad.config import get_settings

        d = next(r for r in rows if r["id"] == DAILY_ID)
        if get_settings().mode == "server" and not d.get("server_files_added"):
            items = sorted(set(d.get("items") or []) | {f"files:{g}" for g in FILE_GROUPS})
            d = dict(d, items=items, server_files_added=True)
            rows = [d if r["id"] == DAILY_ID else r for r in rows]
            _save(db, rows)
        if get_settings().mode == "server" and not d.get("server_weekly"):
            # الخادم ينسخ القاعدة كل ليلة بـ pg_dump (الأمر marsad backup، وبه يستعيد): نسخة البرنامج الكاملة المشفّرة
            # تصير أسبوعية (آخر 4) بدل نسختين كاملتين كل يوم في المجلد نفسه. ما غيّره المدير بيده يبقى كما هو.
            s = d.get("schedule") or {}
            if s.get("kind") == "daily" and s.get("time") == "03:23" and int(d.get("keep") or 14) == 14:
                d = dict(d, schedule={**s, "kind": "weekly", "weekday": 4}, keep=4)
            d = dict(d, server_weekly=True)
            _save(db, [d if r["id"] == DAILY_ID else r for r in rows])
        return False
    _save(db, [daily_default()] + rows)
    return True


def packages(db: Session) -> list[dict]:
    from marsad.rbac.service import get_setting

    return list(get_setting(db, SETTING, []) or [])


def _save(db: Session, rows: list[dict], actor=None) -> None:
    from marsad.rbac.service import set_setting

    set_setting(db, SETTING, rows, actor)


def public(pkg: dict) -> dict:
    """الباقة كما تُعرض: دون عبارة المرور."""
    where = str(expand_path(pkg["dest"])) if pkg.get("dest") else str(ensure_storage().backups)
    return {k: v for k, v in pkg.items() if k != "passphrase_enc"} | {"has_passphrase": bool(pkg.get("passphrase_enc")), "dest_path": where,
                                                                      "store_path": str(pkg_dir(pkg))}


def reveal_passphrase(db: Session, pid: str) -> str:
    """عبارة مرور الباقة لمديرها (بعد كلمة مروره)، فيحفظها لفتح النسخ على جهاز آخر. يُعلَّم أنه اطّلع عليها."""
    rows = packages(db)
    pkg = next((r for r in rows if r["id"] == pid), None)
    if pkg is None or not pkg.get("passphrase_enc"):
        raise BackupError("لا عبارة مرور لهذه الباقة")
    pp = crypto.decrypt(pkg["passphrase_enc"])
    _set_status(db, pid, passphrase_seen=True)
    return pp


def known_passphrase(db: Session, path: str) -> str | None:
    """نسخة من باقة على هذا الجهاز (في مجلدها الحالي أو السابق): البرنامج يعرف عبارتها، فلا يُطلب من المدير كتابتها
    ليسترد منها هنا. على جهاز آخر تبقى العبارة مطلوبة."""
    try:
        where = expand_path(path).resolve().parent
    except (OSError, ValueError):
        return None
    for p in packages(db):
        if not p.get("passphrase_enc"):
            continue
        dirs = {pkg_dir(p).resolve()}
        if p.get("previous_store"):
            dirs.add(Path(p["previous_store"]).resolve())
        if where in dirs:
            try:
                return crypto.decrypt(p["passphrase_enc"])
            except ValueError:
                return None
    return None


def validate(body: dict, old: dict | None = None) -> dict:
    builtin = bool(old and old.get("builtin"))
    name = old["name"] if builtin else naming.clean(body.get("name") or "", 60)
    if not name:
        raise BackupError("اكتب اسمًا للباقة")
    items = [x for x in body.get("items") or [] if isinstance(x, str)]
    dbs, files = _split(items)
    if not dbs and not files:
        raise BackupError("اختر شيئًا واحدًا على الأقل لنسخه")
    dest = (body.get("dest") or "").strip()
    if not dest and not builtin:
        raise BackupError("اختر مكان الحفظ")
    target = expand_path(dest) if dest else ensure_storage().backups
    root = ensure_storage().root
    if dest and (target == root or root in target.parents):
        if target != root / SUBDIRS["backups"] and (root / SUBDIRS["backups"]) not in target.parents:
            raise BackupError("لا تحفظ النسخ داخل مجلد البيانات (إلا مجلد «النسخ الاحتياطي»): ستُنسخ النسخ نفسها")
    sched = body.get("schedule") or {}
    kind = sched.get("kind", "manual")
    if kind not in SCHEDULES:
        raise BackupError("موعد غير معروف")
    time_s = sched.get("time") or "03:00"
    try:
        hh, mm = (int(x) for x in time_s.split(":"))
        assert 0 <= hh < 24 and 0 <= mm < 60
    except (ValueError, AssertionError):
        raise BackupError("الوقت بصيغة ساعة:دقيقة") from None
    weekday = int(sched.get("weekday", 4)) % 7  # 0 = الاثنين
    day = min(max(int(sched.get("day", 1)), 1), 28)
    keep = min(max(int(body.get("keep") or 7), 1), 365)
    encrypt = bool(body.get("encrypt"))
    pkg = {**(old or {}), "id": (old or {}).get("id") or uuid.uuid4().hex[:12], "name": name,
           "items": sorted({f"db:{g}" for g in dbs} | {f"files:{g}" for g in files}), "dest": dest,
           "schedule": {"kind": kind, "time": f"{hh:02d}:{mm:02d}", "weekday": weekday, "day": day},
           "keep": keep, "encrypt": encrypt}
    pp = body.get("passphrase")
    if pp is not None and len(pp) > 1024:
        raise BackupError("عبارة المرور طويلة جدًا")
    changed_pass = False
    if encrypt:
        if pp:
            if len(pp) < 8:
                raise BackupError("عبارة المرور 8 أحرف على الأقل")
            changed_pass = bool(old and old.get("passphrase_enc") and old.get("encrypt") and crypto.decrypt(old["passphrase_enc"]) != pp)
            pkg["passphrase_enc"] = crypto.encrypt(pp)
            pkg.pop("auto_passphrase", None)
            pkg.pop("passphrase_seen", None)
        elif not pkg.get("passphrase_enc"):
            raise BackupError("اكتب عبارة مرور للتشفير (8 أحرف على الأقل). احفظها: بدونها لا تُفتح النسخ على جهاز آخر.")
    else:
        pkg.pop("passphrase_enc", None)
        pkg.pop("auto_passphrase", None)
    # نسخ الباقة في مجلدها لا تختلط: إن تغيّر التشفير أو العبارة ومجلدها فيه نسخ سابقة، تبدأ في مجلد جديد بجانبه
    # (السابقة تبقى في مكانها ولا تُحذف، وتُفتح بعبارتها القديمة).
    if old:
        state = _store_state(package_dir(dest, name, pkg.get("store")))
        if (state == "plain" and encrypt) or (state == "enc" and (not encrypt or changed_pass)):
            label = "مشفّرة" if encrypt else "غير مشفّرة"
            pkg["store"] = f"{name} - {label} من {datetime.now():%Y-%m-%d %H%M}"
            pkg["previous_store"] = str(package_dir(dest, name, (old or {}).get("store")))
    return pkg


def upsert(db: Session, body: dict, pid: str | None, actor=None) -> dict:
    rows = packages(db)
    old = next((r for r in rows if r["id"] == pid), None) if pid else None
    if pid and old is None:
        raise BackupError("الباقة غير موجودة")
    pkg = validate(body, old)
    if any(r["name"] == pkg["name"] and r["id"] != pkg["id"] for r in rows):
        raise BackupError("يوجد باقة بالاسم نفسه")
    rows = [pkg if r["id"] == pkg["id"] else r for r in rows] if old else rows + [pkg]
    _save(db, rows, actor)
    return pkg


def remove(db: Session, pid: str, actor=None) -> None:
    """يحذف الباقة من القائمة فقط. نسخها على القرص تبقى."""
    if pid == DAILY_ID:
        raise BackupError("النسخة اليومية لا تُحذف. لإيقافها اجعل موعدها «يدوي فقط».")
    _save(db, [r for r in packages(db) if r["id"] != pid], actor)


KEY_CHANGED = ("هذه النسخة أُعدّت بمفتاح جهاز آخر أو قبل إعادة التثبيت، فلا يعرف البرنامج عبارة مرورها: "
               "ضع ورقة الاسترداد أو اكتب عبارة المرور التي عرضتها وحفظتها.")


def _pkg_pass(pkg: dict) -> str | None:
    """عبارة مرور الباقة المحفوظة (مشفّرة بسرّ الجهاز). تغيّر السر الرئيسي ⇐ رسالة تخص النسخ، لا «أدخل مفتاح المحرك»."""
    if not pkg.get("passphrase_enc"):
        return None
    try:
        return crypto.decrypt(pkg["passphrase_enc"])
    except ValueError:
        raise BackupError(KEY_CHANGED) from None


def _set_status(db: Session, pid: str, **kw) -> None:
    """حالة التشغيل (تعمل، نجحت، فشلت) تُكتب مباشرة دون سجل العمليات: ليست تغيير إعداد من أحد.
    التشغيل نفسه يُسجَّل مرة واحدة: باسم المدير إن شغّله بيده (backup.run)، وباسم البرنامج إن كان مجدولًا."""
    import copy

    from sqlalchemy.orm.attributes import flag_modified

    from marsad.models import SystemSetting

    rows = copy.deepcopy(packages(db))
    for r in rows:
        if r["id"] == pid:
            r.update(kw)
    row = db.get(SystemSetting, SETTING)
    if row is None:
        db.add(SystemSetting(key=SETTING, value=rows))
    else:
        row.value = rows
        flag_modified(row, "value")
    db.commit()


STALE_SECONDS = 180  # نبضة النسخة كل 30 ثانية؛ ثلاث دقائق دونها = انقطع التشغيل
STOPPED = "انقطع التشغيل: أُعيد تشغيل البرنامج أو توقف قبل أن تكتمل النسخة. شغّلها من جديد."


def _beater(pid: str, every: float = 30.0):
    """نبضة أثناء النسخ (بجلسة مستقلة): «تعمل الآن» تبقى صادقة، وما توقف يُعرف من انقطاع النبضة لا بعد ست ساعات."""
    import time

    last = [time.monotonic()]

    def beat() -> None:
        if time.monotonic() - last[0] < every:
            return
        last[0] = time.monotonic()
        from marsad.db import get_db

        s = next(get_db())
        try:
            _set_status(s, pid, last_beat_at=datetime.now(timezone.utc).isoformat())
        except Exception:  # noqa: BLE001 — النبضة لا توقف النسخ
            s.rollback()
        finally:
            s.close()

    return beat


def is_stale(pkg: dict, now: datetime | None = None) -> bool:
    """باقة «تعمل» توقفت نبضتها (أو بدأت قبل الترقية دون نبضة) منذ أكثر من ثلاث دقائق."""
    if pkg.get("last_status") != "running":
        return False
    at = pkg.get("last_beat_at") or pkg.get("last_started_at")
    try:
        t = datetime.fromisoformat(at)
    except (TypeError, ValueError):
        return True
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return (now or datetime.now(timezone.utc)) - t > timedelta(seconds=STALE_SECONDS)


def recover_stale(db: Session, now: datetime | None = None) -> list[str]:
    """عند بدء البرنامج (وقبل كل تشغيل): ما بقي «تعمل الآن» من تشغيل انقطع يصير «فشلت» بسبب واضح،
    وتُحذف بقايا ‎.part التي تركها (أقدم من ساعة)."""
    out = []
    for p in packages(db):
        if is_stale(p, now):
            _set_status(db, p["id"], last_status="error", last_message=STOPPED)
            out.append(p["id"])
    clean_parts(db)
    return out


def clean_parts(db: Session | None = None, max_age_s: int = 3600) -> int:
    """بقايا نسخ انقطعت (‎*.part) في مجلدات الباقات ومجلد نسخ الأمان وملفات النقل."""
    import time

    dirs = [ensure_storage().backups, ensure_storage().exports]
    if db is not None:
        dirs += [pkg_dir(p) for p in packages(db)]
    n = 0
    cutoff = time.time() - max_age_s
    for d in dirs:
        if not d.is_dir():
            continue
        for f in list(d.glob("*.part")) + list(d.glob("*/*.part")) + list(d.glob(f"{STORE_NAME}/{BLOBS}/*/*.part")):
            try:
                if f.is_file() and f.stat().st_mtime < cutoff:
                    f.unlink()
                    n += 1
            except OSError:
                pass
    return n


def run_package(db: Session, pid: str) -> dict:
    """ينفّذ الباقة الآن، ويسجّل نتيجتها فيها. الفشل يُسجَّل وينبّه المدير ولا يرفع خطأ إلى المجدول."""
    from marsad.db import get_engine
    from marsad.models.engines import Notification

    pkg = next((r for r in packages(db) if r["id"] == pid), None)
    if pkg is None:
        raise BackupError("الباقة غير موجودة")
    started = datetime.now(timezone.utc).isoformat()
    _set_status(db, pid, last_status="running", last_started_at=started, last_beat_at=started)
    try:
        pp = _pkg_pass(pkg) if pkg.get("encrypt") else None
        r = create_backup(get_engine(), pkg["items"], pkg_dir(pkg), pkg["name"], pp, keep=pkg.get("keep", 7),
                          beat=_beater(pid))
        extra = {}
        if pkg.get("dest"):
            from marsad.ops import drives

            folder = expand_path(pkg["dest"]) / ROOT_NAME
            drives.write_marker(folder, pkg)  # القرص يُعرف بعلامته إن عاد بحرف آخر
            extra = drives.target_info(folder)
        msg = f"{count_ar(r['tables'], RECORD)} و{count_ar(r['files'], 'file', zero='لا ملفات')}"
        if r.get("skipped"):
            msg = f"نُسخ {count_ar(r['files'], 'file', zero='لا ملفات')} وتعذّر {count_ar(r['skipped'], 'file')}؛ {count_ar(r['tables'], RECORD)}"
        _set_status(db, pid, last_status="ok", last_run_at=started, last_file=r["file"], last_size=r["size"],
                    last_message=msg, waiting_drive=False, fail_count=0, last_skipped=r.get("skipped", 0),
                    last_skipped_sample=r.get("skipped_sample", []), **extra)
        if r.get("skipped") and not pkg.get("last_skipped"):
            db.add(Notification(kind="backup.failed",
                                text=f"النسخة «{pkg['name']}» اكتملت وتعذّر نسخ {count_ar(r['skipped'], 'file')} "
                                     f"(مسار طويل جدًا أو ملف يقفله برنامج آخر). أولها: {r['skipped_sample'][0]}"))
            db.commit()
        if extra.get("target_removable") or pkg.get("waiting_drive"):
            db.add(Notification(kind="backup.drive_done", text=f"انتهت النسخة «{pkg['name']}» إلى القرص الخارجي؛ يمكنك نزعه بأمان."))
            db.commit()
        return {"ok": True, **r}
    except Exception as e:  # noqa: BLE001
        db.rollback()
        msg = str(e) if isinstance(e, BackupError) else f"تعذّر النسخ: {e}"
        log.warning("فشلت باقة النسخ %s: %s", pkg["name"], msg)
        # موعد النسخة لا يُحسب «تم»: تُعاد المحاولة بعد 5 ثم 15 ثم 60 دقيقة حتى تنجح (القرص يُوصل، المساحة تتوفر)،
        # والتنبيه مرة واحدة لا في كل محاولة.
        _set_status(db, pid, last_status="error", last_attempt_at=started, last_message=msg,
                    fail_count=int(pkg.get("fail_count") or 0) + 1)
        if pkg.get("last_status") != "error":
            db.add(Notification(kind="backup.failed", text=f"فشلت النسخة الاحتياطية «{pkg['name']}»: {msg} ستُعاد المحاولة وحدها."))
        db.commit()
        return {"ok": False, "error": msg}


def verify(path: str, passphrase: str | None) -> dict:
    """اختبار الاسترداد دون كتابة شيء: تُفتح النسخة، ويُفك تشفير كل جدول ويُقرأ سطرًا سطرًا، وتُقرأ قائمة الملفات
    ويُتأكد من وجود كل ملف في المخزن. يُرجع الأعداد أو يرفع BackupError بالسبب."""
    p = expand_path(path)
    rd = _open(p, passphrase)
    try:
        rows = 0
        for tn in rd.table_names():
            for part in rd.table_parts(tn):
                rows += len(part)
        missing = files = 0
        try:
            for f in rd.file_lines():
                files += 1
                if not rd.stored(f).exists():
                    missing += 1
        except (InvalidToken, ValueError, KeyError):
            raise BackupError("قائمة الملفات في النسخة تالفة") from None
        return {"rows": rows, "files": files, "missing_files": missing, "revision": rd.h.get("revision"),
                "tables": rd.h.get("tables") or {}}
    finally:
        rd.close()


def restore_test(db: Session, pid: str) -> dict:
    """«اختبر الاسترداد» لآخر نسخة من الباقة، ويُحفظ وقته ونتيجته (تظهر في بطاقة صحة النسخ)."""
    pkg = next((r for r in packages(db) if r["id"] == pid), None)
    if pkg is None:
        raise BackupError("الباقة غير موجودة")
    if not pkg.get("last_file") or not Path(pkg["last_file"]).exists():
        raise BackupError("لا نسخة بعد لهذه الباقة. انسخ أولًا ثم اختبر.")
    at = datetime.now(timezone.utc).isoformat()
    try:
        pp = _pkg_pass(pkg)
        r = verify(pkg["last_file"], pp)
    except BackupError as e:
        _set_status(db, pid, last_test_at=at, last_test_ok=False, last_test_message=str(e))
        raise
    msg = f"قُرئ {count_ar(r['rows'], RECORD)}" + (f"؛ ينقص {count_ar(r['missing_files'], 'file')} من المخزن" if r["missing_files"] else "")
    _set_status(db, pid, last_test_at=at, last_test_ok=not r["missing_files"], last_test_message=msg)
    return {**r, "ok": not r["missing_files"], "message": msg}


DRILL_SAMPLE_ROWS = 20_000  # الاختبار الشهري: آخر 20 ألف صف من كل جدول كبير، وكل الجداول الصغيرة
DRILL_FILES = 40            # وعيّنة عشوائية من الملفات: موجودة في المخزن وبحجمها


def _check_files(rd: _Reader, n: int = DRILL_FILES, max_bytes: int = 20 * 1024 * 1024) -> list[str]:
    """عيّنة من الملفات: موجودة في المخزن، وحجمها كما في النسخة (المشفّر يُفك إن كان أصغر من 20 ميغابايت)."""
    import random

    lines = list(rd.file_lines())
    problems = []
    for f in random.sample(lines, min(n, len(lines))):
        src = rd.stored(f)
        if not src.exists():
            problems.append(f"ملف ناقص من المخزن: {f['rel']}")
            continue
        want = f.get("size")
        if want is None:
            continue
        if rd.box:
            if want > max_bytes:
                continue
            with open(src, "rb") as fin:
                got = sum(len(c) for c in rd.box.seal.read_stream(fin, f["b"]))
        elif rd.fernet:
            continue
        else:
            got = src.stat().st_size
        if got != want:
            problems.append(f"حجم الملف {f['rel']} في المخزن غير ما نُسخ")
    return problems


def restore_drill(db: Session, pid: str, progress=None, full: bool = True) -> dict:
    """«جرّب الاسترداد في نسخة مؤقتة»: آخر نسخة من الباقة تُسترد فعلًا في قاعدة SQLite مؤقتة بإصدار البرنامج الحالي،
    ثم يُتحقق أن بنيتها مطابقة للنماذج وأن عدد صفوف كل جدول كما في النسخة. لا يمس البيانات الحقيقية، ويُحذف بعده.
    يُشغَّل بالزر، وتلقائيًا مرة في الشهر للباقات المجدولة. النتيجة تظهر في «صحة النسخ»: «آخر اختبار استرداد ناجح»."""
    import tempfile

    from sqlalchemy import create_engine

    from marsad.migrate import pending_diff, upgrade

    pkg = next((r for r in packages(db) if r["id"] == pid), None)
    if pkg is None:
        raise BackupError("الباقة غير موجودة")
    if not pkg.get("last_file") or not Path(pkg["last_file"]).exists():
        raise BackupError("لا نسخة بعد لهذه الباقة. انسخ أولًا ثم جرّب الاسترداد.")
    at = datetime.now(timezone.utc).isoformat()
    pp = _pkg_pass(pkg)
    tmpdir = Path(tempfile.mkdtemp(prefix="marsad-drill-", dir=ensure_storage().tmp))
    eng = create_engine(f"sqlite:///{(tmpdir / 'drill.db').as_posix()}")
    ok, problems, restored = False, [], 0
    try:
        @__import__("sqlalchemy").event.listens_for(eng, "connect")
        def _fk(dbapi_conn, _):
            dbapi_conn.isolation_level = None
            # العيّنة (آخر الصفوف) قد تشير إلى آباء خارجها: لا تُفحص المفاتيح الأجنبية فيها، وتُطابق الأعداد بدلها
            dbapi_conn.execute("PRAGMA foreign_keys=ON" if full else "PRAGMA foreign_keys=OFF")

        @__import__("sqlalchemy").event.listens_for(eng, "begin")
        def _begin(conn):
            conn.exec_driver_sql("BEGIN")

        if progress:
            progress(1, 4)
        upgrade(eng)
        h = _header(Path(pkg["last_file"]))
        dbs = [x for x in (h.get("items") or []) if x.startswith("db:")]
        if progress:
            progress(2, 4)
        sampled: dict[str, int] = {}
        if dbs:
            r = restore(eng, pkg["last_file"], dbs, "merge", pp, safety=False, reindex=False, with_files=False,
                        sample_rows=None if full else DRILL_SAMPLE_ROWS)
            restored = sum(t["added"] + t["updated"] for t in r["tables"].values())
            sampled = r.get("sampled") or {}
        rd = _open(Path(pkg["last_file"]), pp)
        try:
            problems += _check_files(rd)
        finally:
            rd.close()
        if progress:
            progress(3, 4)
        diff = pending_diff(eng)
        if diff:
            problems.append(f"بنية القاعدة بعد الاسترداد تختلف عن البرنامج في {count_ar(len(diff), ('موضع', 'موضعين', 'مواضع', 'موضعًا', False))}")
        tables = _tables()
        with eng.connect() as conn:
            for tn, n in (h.get("tables") or {}).items():
                if tn in tables:
                    got = conn.execute(select(func.count()).select_from(tables[tn])).scalar() or 0
                    want = sampled.get(tn, n)
                    if got < want:
                        problems.append(f"الجدول {tn}: {got} من {want}")
        ok = not problems
    except BackupError as e:
        problems.append(str(e))
    except Exception as e:  # noqa: BLE001 — نتيجة الاختبار تُعرض للمدير بسببها، لا خطأ داخلي
        log.warning("فشل اختبار الاسترداد في نسخة مؤقتة", exc_info=True)
        problems.append(f"تعذّر الاسترداد: {e}")
    finally:
        eng.dispose()
        shutil.rmtree(tmpdir, ignore_errors=True)
    msg = (f"استُرد {count_ar(restored, RECORD)} في نسخة مؤقتة وطابقت النسخة" if ok
           else "لم ينجح الاسترداد التجريبي: " + "؛ ".join(problems[:5]))
    if ok and not full:
        msg = f"اختبار شهري بعيّنة: استُرد {count_ar(restored, RECORD)} (آخر الصفوف من الجداول الكبيرة) وطابقت النسخة"
    _set_status(db, pid, last_drill_at=at, last_drill_ok=ok, last_drill_message=msg, last_drill_full=full,
                **({"last_drill_ok_at": at} if ok else {}))
    if not ok:
        from marsad.models.engines import Notification

        db.add(Notification(kind="backup.failed", text=f"اختبار الاسترداد للنسخة «{pkg['name']}» لم ينجح: {msg}"))
        db.commit()
    if progress:
        progress(4, 4)
    return {"ok": ok, "message": msg, "restored": restored, "problems": problems}


def drill_due(db: Session) -> list[str]:
    """باقات مجدولة لها نسخة ولم يُجرَّب استردادها منذ 28 يومًا."""
    out = []
    now = datetime.now(timezone.utc)
    for p in packages(db):
        if (p.get("schedule") or {}).get("kind", "manual") == "manual" or not p.get("last_file"):
            continue
        last = p.get("last_drill_at")
        try:
            if last and now - datetime.fromisoformat(last) < timedelta(days=28):
                continue
        except ValueError:
            pass
        out.append(p["id"])
    return out


def health(db: Session) -> dict:
    """بطاقة صحة النسخ: آخر نسخة، هل هي مشفّرة، آخر اختبار استرداد، والتنبيهات."""
    rows = []
    for p in packages(db):
        rows.append({k: p.get(k) for k in ("id", "name", "last_status", "last_run_at", "last_message", "last_test_at",
                                           "last_test_ok", "last_test_message", "encrypt", "builtin", "last_drill_at",
                                           "last_drill_ok", "last_drill_message", "last_drill_ok_at", "last_size",
                                           "last_attempt_at", "waiting_drive", "target_removable", "last_skipped",
                                           "fail_count", "last_drill_full")}
                    | {"stale": is_stale(p)}
                    | {"scheduled": (p.get("schedule") or {}).get("kind", "manual") != "manual"})
    return {"packages": rows, "warnings": warnings(db)}


def _slot(pkg: dict, now_local: datetime) -> datetime | None:
    """آخر موعد كان يجب أن تعمل فيه الباقة حتى الآن (بالتوقيت المحلي)."""
    s = pkg.get("schedule") or {}
    kind = s.get("kind", "manual")
    if kind == "manual":
        return None
    hh, mm = (int(x) for x in (s.get("time") or "03:00").split(":"))
    today = now_local.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if kind == "daily":
        return today if today <= now_local else today - timedelta(days=1)
    if kind == "weekly":
        back = (now_local.weekday() - int(s.get("weekday", 4))) % 7
        slot = today - timedelta(days=back)
        return slot if slot <= now_local else slot - timedelta(days=7)
    day = int(s.get("day", 1))
    slot = today.replace(day=day)
    if slot > now_local:
        prev = (slot.replace(day=1) - timedelta(days=1)).replace(day=day)
        slot = prev
    return slot


def due(db: Session, now: datetime | None = None) -> list[str]:
    from marsad.reports.core import schedule

    tz = ZoneInfo(schedule(db)["tz"])
    now_local = (now or datetime.now(timezone.utc)).astimezone(tz)
    out = []
    for p in packages(db):
        slot = _slot(p, now_local)
        if slot is None:
            continue
        if p.get("last_status") == "running" and not is_stale(p, now or datetime.now(timezone.utc)):
            continue  # تعمل الآن (وما انقطعت نبضته يُعدّ منقطعًا ويُعاد)
        last = p.get("last_run_at")
        if last and datetime.fromisoformat(last).astimezone(tz) >= slot:
            continue
        att = p.get("last_attempt_at")
        if p.get("last_status") == "error" and att and \
                (now or datetime.now(timezone.utc)) - datetime.fromisoformat(att) < timedelta(minutes=retry_minutes(p)):
            continue  # فشلت قبل قليل: المحاولة التالية بعد 5 ثم 15 ثم 60 دقيقة (لا تُعاد نسخة كاملة كل خمس دقائق)
        if p.get("dest") and not _target_ready(db, p):
            continue  # القرص الخارجي غير موصول: تنتظره دون محاولات فاشلة
        out.append(p["id"])
    return out


RETRY_MINUTES = 5
BACKOFF_MINUTES = (5, 15, 60)


def retry_minutes(p: dict) -> int:
    """انتظار ما بعد الفشل رقم n: 5 ثم 15 ثم 60 دقيقة (وتبقى 60)."""
    n = max(1, int(p.get("fail_count") or 1))
    return BACKOFF_MINUTES[min(n, len(BACKOFF_MINUTES)) - 1]


# النسخ المجدولة لا تبدأ مع فتح الجهاز: تنتظر عشر دقائق بعد بدء البرنامج (كالصيانة الثقيلة)، ثم دقيقتين دون طلبات
# من الواجهة؛ وإن بقي الصحفي يعمل تبدأ بعد نصف ساعة من الانتظار على كل حال. «انسخ الآن» لا ينتظر.
QUIET_S = 120
MAX_DEFER_S = 30 * 60
_DEFER = {"since": None}


def quiet_enough(now_mono: float | None = None) -> tuple[bool, str]:
    import time as _t

    from marsad.ops import activity, maintenance

    now_mono = _t.monotonic() if now_mono is None else now_mono
    if now_mono - maintenance.STARTED < maintenance.WARMUP_S:
        return False, "warmup"
    if activity.idle_seconds(now_mono) >= QUIET_S:
        _DEFER["since"] = None
        return True, "idle"
    if _DEFER["since"] is None:
        _DEFER["since"] = now_mono
    if now_mono - _DEFER["since"] >= MAX_DEFER_S:
        _DEFER["since"] = None
        return True, "deferred_max"
    return False, "busy"


def _target_ready(db: Session, p: dict) -> bool:
    """مكان الباقة موصول؟ وإلا: نبحث عن قرصها بعلامته (عاد بحرف آخر)، وإلا تنتظر، بتنبيه واحد."""
    from marsad.audit import record
    from marsad.models.engines import Notification
    from marsad.ops import drives

    if disk_available(expand_path(p["dest"])):
        return True
    found = drives.locate(p, ROOT_NAME)
    if found and disk_available(Path(found)):
        rows = [dict(r, dest=found) if r["id"] == p["id"] else r for r in packages(db)]
        record(db, None, "backup.relocated", "backup", p["id"], {"dest": p["dest"]}, {"dest": found})
        _save(db, rows)
        db.commit()
        p["dest"] = found
        return True
    if not p.get("waiting_drive"):
        _set_status(db, p["id"], waiting_drive=True)
        db.add(Notification(kind="backup.failed",
                            text=f"لم تُنسخ «{p['name']}»: القرص {p['dest']} غير موصول. صِله بالجهاز وستبدأ النسخة وحدها."))
        db.commit()
    return False


def run_due(db: Session, now: datetime | None = None, quiet: bool | None = None) -> list[dict]:
    from marsad.audit import record

    out = []
    ids = due(db, now)
    if ids and not (quiet if quiet is not None else quiet_enough()[0]):
        return out  # بدأ البرنامج للتو أو الصحفي يعمل: تنتظر النسخة (انظر quiet_enough)
    for pid in ids:
        r = run_package(db, pid)
        name = next((p["name"] for p in packages(db) if p["id"] == pid), pid)
        record(db, None, "backup.scheduled", "backup", pid, None,
               {"name": name, "status": "ok" if r.get("ok") else "error", **({"reason": r["error"]} if r.get("error") else {})})
        db.commit()
        out.append(r)
    return out
