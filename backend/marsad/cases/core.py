"""غرفة التحقيق: قضايا مشفّرة، وثائق بنصّها المستخرج، كيانات وصلات وخط زمني وتتبّع مال، وسلسلة حفظ.

التشفير: لكل قضية مفتاح Fernet عشوائي، مخزّن مشفّرًا بالمفتاح الرئيسي (crypto.py). الملفات ونصوصها
والملاحظات والمسودات مشفّرة على القرص وفي قاعدة البيانات؛ العنوان وحده ظاهر في قائمة القضايا.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad import crypto
from marsad.analysis.core import extract_entities
from marsad.core.paths import data_file
from marsad.db import utcnow
from marsad.models import User
from marsad.models.cases import Case, CaseDocument, CaseMember, CaseRecord, CustodyLog, Draft, SanctionEntry
from marsad.text import normalize_ar, similar
from marsad.core.arabic import ENTITY, EXEC_MESSAGE, PAGE, count_ar, is_executable

MAX_DOC = 200 * 1024 * 1024
LEVEL = {"view": 1, "edit": 2, "owner": 3}


class CaseError(Exception):
    def __init__(self, msg: str, status: int = 422):
        super().__init__(msg)
        self.status = status


# ---------- التشفير ----------

def _fernet(c: Case) -> Fernet:
    return Fernet(crypto.decrypt(c.key_wrapped).encode())


def enc(c: Case, obj) -> str:
    return _fernet(c).encrypt(json.dumps(obj, ensure_ascii=False).encode()).decode() if obj not in (None, "") else ""


def dec(c: Case, token: str, default=None):
    if not token:
        return default
    return json.loads(_fernet(c).decrypt(token.encode()))


# ---------- القضايا والعضوية ----------

def create_case(db: Session, user: User, title: str, summary: str = "") -> Case:
    if not title.strip():
        raise CaseError("اكتب عنوان التحقيق")
    c = Case(title=title.strip()[:300], key_wrapped=crypto.encrypt(Fernet.generate_key().decode()), owner_id=user.id)
    db.add(c)
    db.flush()
    c.summary_enc = enc(c, summary.strip())
    db.add(CaseMember(case_id=c.id, user_id=user.id, access="owner", added_by=user.id))
    custody(db, c, user, "create", detail="أُنشئ التحقيق")
    return c


def member(db: Session, c: Case, user: User) -> CaseMember | None:
    return db.scalars(select(CaseMember).where(CaseMember.case_id == c.id, CaseMember.user_id == user.id)).first()


def require_access(db: Session, c: Case | None, user: User, need: str = "view") -> Case:
    """القضية لأعضائها فقط، ولو كان المستخدم مديرًا للنظام: سرية التحقيقات."""
    if c is None:
        raise CaseError("التحقيق غير موجود أو ليس من تحقيقاتك (التحقيقات لأعضائها وحدهم)", 404)
    from marsad.auth.travel import hiding

    if hiding(db, user):  # «القفل السريع»: التحقيقات مخفية حتى يُرفع برمز الرجوع
        raise CaseError("التحقيق غير موجود أو ليس من تحقيقاتك (التحقيقات لأعضائها وحدهم)", 404)
    m = member(db, c, user)
    if m is None:
        raise CaseError("التحقيق غير موجود أو ليس من تحقيقاتك (التحقيقات لأعضائها وحدهم)", 404)  # لا نكشف وجودها
    if LEVEL[m.access] < LEVEL[need]:
        raise CaseError("صلاحيتك في هذا التحقيق للقراءة فقط" if need == "edit" else "هذا لمالك التحقيق", 403)
    return c


def user_cases(db: Session, user: User) -> list[tuple[Case, str]]:
    from marsad.auth.travel import hiding

    if hiding(db, user):
        return []
    rows = db.execute(select(Case, CaseMember.access).join(CaseMember, CaseMember.case_id == Case.id)
                      .where(CaseMember.user_id == user.id).order_by(Case.updated_at.desc())).all()
    return [(c, a) for c, a in rows]


def set_member(db: Session, c: Case, actor: User, target: User, access: str | None) -> None:
    if access not in (None, "view", "edit", "owner"):
        raise CaseError("مستوى وصول غير صحيح")
    m = db.scalars(select(CaseMember).where(CaseMember.case_id == c.id, CaseMember.user_id == target.id)).first()
    owners = db.scalars(select(CaseMember).where(CaseMember.case_id == c.id, CaseMember.access == "owner")).all()
    if m and m.access == "owner" and access != "owner" and len(owners) == 1:
        raise CaseError("لا يمكن إزالة المالك الوحيد للقضية؛ أضف مالكًا آخر أولًا")
    if access is None:
        if m:
            db.delete(m)
    elif m:
        m.access = access
    else:
        db.add(CaseMember(case_id=c.id, user_id=target.id, access=access, added_by=actor.id))
    custody(db, c, actor, "member", detail=f"{target.email}: {access or 'أُزيل'}")


def touch(c: Case) -> None:
    c.updated_at = utcnow()


# ---------- سلسلة الحفظ ----------

def _entry_hash(prev: str, e: CustodyLog) -> str:
    raw = "|".join([prev, str(e.case_id), str(e.doc_id or ""), str(e.user_id or ""), e.action, e.detail, e.sha256,
                    e.at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")])
    return hashlib.sha256(raw.encode()).hexdigest()


def custody(db: Session, c: Case, user: User | None, action: str, doc: CaseDocument | None = None, detail: str = "", sha: str = "") -> None:
    last = db.scalars(select(CustodyLog).where(CustodyLog.case_id == c.id).order_by(CustodyLog.id.desc())).first()
    e = CustodyLog(case_id=c.id, doc_id=doc.id if doc else None, user_id=user.id if user else None, action=action,
                   detail=detail[:300], sha256=sha or (doc.sha256 if doc else ""), prev_hash=last.entry_hash if last else "",
                   at=utcnow())
    e.entry_hash = _entry_hash(e.prev_hash, e)
    db.add(e)
    db.flush()


def verify_custody(db: Session, c: Case) -> dict:
    prev = ""
    rows = list(db.scalars(select(CustodyLog).where(CustodyLog.case_id == c.id).order_by(CustodyLog.id)))
    for n, e in enumerate(rows):
        if e.prev_hash != prev or _entry_hash(prev, e) != e.entry_hash:
            return {"ok": False, "entries": len(rows), "broken_at": n, "note": "سجل الحفظ عُدّل أو حُذف منه بعد كتابته"}
        prev = e.entry_hash
    return {"ok": True, "entries": len(rows), "note": "سلسلة الحفظ سليمة"}


# ---------- الوثائق ----------

KINDS = {".pdf": "pdf", ".docx": "docx", ".xlsx": "xlsx", ".xlsm": "xlsx", ".txt": "text", ".csv": "text", ".md": "text",
         ".jpg": "image", ".jpeg": "image", ".png": "image", ".tif": "image", ".tiff": "image", ".webp": "image", ".bmp": "image",
         ".mp3": "audio", ".wav": "audio", ".m4a": "audio", ".ogg": "audio", ".opus": "audio", ".mp4": "audio", ".aac": "audio"}


def _kind(raw: bytes, filename: str) -> str:
    k = KINDS.get(Path(filename).suffix.lower())
    head = raw[:8]
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"PK") and k in ("docx", "xlsx"):
        return k
    if k == "image":
        from PIL import Image

        try:
            with Image.open(io.BytesIO(raw)) as im:
                im.verify()
            return "image"
        except Exception:  # noqa: BLE001 — ملف تالف أو غير مدعوم
            raise CaseError("الملف ليس صورة صالحة") from None
    if k in ("text", "audio"):
        return k
    raise CaseError("نوع الملف غير مدعوم: PDF أو Word أو Excel أو صورة أو تسجيل أو نص")


ENC_SETTING = "cases.encrypt_files"  # إعداد المدير: تشفير ملفات وثائق التحقيقات على القرص (الافتراضي: لا)
ENC_SUFFIXES = (".enc", ".bin")  # ‎.bin صيغة الإصدارات السابقة


def encrypt_files(db: Session) -> bool:
    from marsad.rbac.service import get_setting

    return bool(get_setting(db, ENC_SETTING, False))


def case_folder(db: Session, c: Case) -> str:
    """مجلد التحقيق برقمه لا بعنوانه: «قضية 0007». عنوان التحقيق قد يكشف موضوعه أو اسم شخص لمن يرى أسماء المجلدات
    (نسخة على قرص خارجي، مشاركة الشاشة)، فيبقى داخل قاعدة البيانات وحدها. وثائق التحقيقات القديمة تبقى في مجلداتها
    السابقة (باسم التحقيق) وتُقرأ من مساراتها المحفوظة؛ الوثائق الجديدة تُحفظ في مجلد الرقم."""
    return f"قضية {c.id:04d}"


def doc_name(number: int, filename: str, sha: str, when: datetime | None, encrypted: bool) -> str:
    from marsad.core import naming

    ext = Path(filename).suffix.lower()[:10]
    return naming.file_name(f"وثيقة {number:02d}", Path(filename).stem or "بدون اسم", sha, when, ext) + (".enc" if encrypted else "")


def write_doc_file(db: Session, c: Case, number: int, filename: str, sha: str, when: datetime | None, raw: bytes) -> str:
    """يكتب ملف الوثيقة في «التحقيقات/اسم التحقيق» ويُرجع مساره النسبي. يُشفَّر إن فعّل المدير التشفير."""
    from marsad.core import naming

    on = encrypt_files(db)
    return naming.save("cases", case_folder(db, c), name=doc_name(number, filename, sha, when, on),
                       raw=_fernet(c).encrypt(raw) if on else raw)


def doc_file(d: CaseDocument) -> Path:
    return data_file(d.path)


def _now_ar(db: Session) -> str:
    """«8/12/2026 14:05 بتوقيت عمّان» للمستندات التي يقرؤها الناس."""
    from marsad.core import exports
    from marsad.core.arabic import tz_ar

    ctx = exports.context(db)
    return f"{exports.fmt_dt(utcnow(), ctx.tz)} بتوقيت {tz_ar(ctx.tz.key)}"


def add_document(db: Session, c: Case, user: User, raw: bytes, filename: str) -> CaseDocument:
    if not raw:
        raise CaseError("الملف فارغ")
    if len(raw) > MAX_DOC:
        raise CaseError("الملف أكبر من الحد (200 ميغابايت). قسّمه أو اضغطه ثم ارفعه.")
    if is_executable(raw, filename):
        raise CaseError(EXEC_MESSAGE)
    kind = _kind(raw, filename)
    sha = hashlib.sha256(raw).hexdigest()
    dup = db.scalars(select(CaseDocument).where(CaseDocument.case_id == c.id, CaseDocument.sha256 == sha)).first()
    if dup:
        raise CaseError(f"الوثيقة نفسها موجودة في التحقيق (وثيقة {dup.number})")
    n = (db.scalars(select(CaseDocument.number).where(CaseDocument.case_id == c.id).order_by(CaseDocument.number.desc())).first() or 0) + 1
    # السجل أولًا ثم الملف: إن فشل حفظ السجل لا يبقى على القرص ملف بلا سجل
    d = CaseDocument(case_id=c.id, number=n, filename_enc=enc(c, Path(filename).name[:300]), kind=kind, size=len(raw), sha256=sha,
                     path="", added_by=user.id)
    db.add(d)
    db.flush()
    try:
        d.path = write_doc_file(db, c, n, filename, sha, utcnow(), raw)
    except OSError as e:
        db.delete(d)
        db.flush()
        raise CaseError("تعذّر حفظ الملف في مجلد البيانات (القرص ممتلئ أو المجلد للقراءة فقط). "
                        "تأكد من مكان الحفظ في الإعدادات ثم أعد المحاولة.", 507) from e
    custody(db, c, user, "upload", d, detail=f"وثيقة {n} ({kind})")
    touch(c)
    return d


def read_document(c: Case, d: CaseDocument) -> bytes:
    raw = doc_file(d).read_bytes()
    if d.path.endswith(ENC_SUFFIXES):
        raw = _fernet(c).decrypt(raw)
    if hashlib.sha256(raw).hexdigest() != d.sha256:
        raise CaseError("بصمة الوثيقة لا تطابق المحفوظة: الملف تغيّر على القرص", 409)
    return raw


def _extract(kind: str, raw: bytes, filename: str) -> tuple[list[str], str]:
    """نص كل صفحة (أو ورقة) وطريقة الاستخراج."""
    if kind == "pdf":
        import pypdfium2 as pdfium

        from marsad.labs.media import ocr_text

        pdf = pdfium.PdfDocument(raw)
        pages, used_ocr, used_text = [], False, False
        for i in range(len(pdf)):
            page = pdf[i]
            t = page.get_textpage().get_text_range().strip()
            if len(t) < 25:  # صفحة ممسوحة: نرسمها ونقرأها
                img = page.render(scale=2.5).to_pil()
                t = ocr_text(img, thorough=False)
                used_ocr = True
            else:
                used_text = True
            pages.append(t)
        return pages, "mixed" if used_ocr and used_text else "ocr" if used_ocr else "text"
    if kind == "docx":
        import docx

        doc = docx.Document(io.BytesIO(raw))
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for tbl in doc.tables:
            for row in tbl.rows:
                parts.append(" | ".join(cell.text.strip() for cell in row.cells))
        return ["\n".join(parts)], "text"
    if kind == "xlsx":
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        sheets = []
        for ws in wb.worksheets:
            lines = [f"[{ws.title}]"]
            for row in ws.iter_rows(values_only=True):
                if any(v not in (None, "") for v in row):
                    lines.append(" | ".join("" if v is None else str(v) for v in row))
            sheets.append("\n".join(lines))
        return sheets, "text"
    if kind == "image":
        from PIL import Image

        from marsad.labs.media import ocr_text

        with Image.open(io.BytesIO(raw)) as im:
            return [ocr_text(im)], "ocr"
    if kind == "audio":
        import tempfile

        from marsad.labs import sawti

        with tempfile.NamedTemporaryFile(suffix=Path(filename).suffix) as t:
            t.write(raw)
            t.flush()
            r = sawti.transcribe(Path(t.name))
        if not r["available"]:
            raise CaseError(r["summary"])
        return ["\n".join(f"[{s['start']}] {s.get('speaker', '')}: {s['text']}" for s in r["segments"])], "sawti"
    for enc_ in ("utf-8-sig", "cp1256", "latin-1"):
        try:
            return [raw.decode(enc_)], "text"
        except UnicodeDecodeError:
            continue
    return [""], "text"


ORG_START = re.compile(r"^(?:" + "|".join(normalize_ar(w) for w in "شركة وزارة هيئة مؤسسة بنك البنك جامعة بلدية مجلس نقابة حزب دائرة سلطة مديرية جمعية".split()) + r")(?:\s|$)")


def _light(text: str) -> str:
    """توحيد الحروف والأرقام دون حذف الترقيم (تبقى الشرطة والخط المائل والفاصلة العشرية)."""
    import unicodedata

    from marsad.text import _DIACRITICS, _MAP

    return re.sub(r"\s+", " ", _DIACRITICS.sub("", unicodedata.normalize("NFKC", text or "")).translate(_MAP)).strip()
MONTHS = {**{normalize_ar(m): i for i, m in enumerate(["كانون الثاني", "شباط", "آذار", "نيسان", "أيار", "حزيران", "تموز", "آب",
                                                         "أيلول", "تشرين الأول", "تشرين الثاني", "كانون الأول"], 1)},
          **{normalize_ar(m): i for i, m in enumerate(["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس",
                                                         "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"], 1)}}
_MONTH_RE = "|".join(re.escape(m) for m in sorted(MONTHS, key=len, reverse=True))
DATE_RE = re.compile(rf"(\d{{1,2}})\s+({_MONTH_RE})\s+(\d{{4}})|(\d{{4}})-(\d{{1,2}})-(\d{{1,2}})|(\d{{1,2}})/(\d{{1,2}})/(\d{{4}})")
MONEY_RE = re.compile(r"(\d+(?:[.,]\d+)*)\s*(مليون|مليار|الف)?\s*(دينار|دولار|يورو|ريال|درهم|جنيه|ليره|شيكل)")
MULT = {"مليون": 1e6, "مليار": 1e9, "الف": 1e3}


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!؟?])\s+|\n+", text) if len(s.strip()) > 8]


# المسمّى الوظيفي ليس شخصًا: «مدير الشركة»، «المدير العام للشركة»، «رئيس مجلس الإدارة».
ROLE_WORDS = {normalize_ar(w) for w in (
    "مدير المدير رئيس الرئيس نائب وزير الوزير مستشار المستشار محافظ المحافظ أمين الأمين ناطق الناطق متحدث المتحدث "
    "مساعد المساعد عضو العضو مسؤول المسؤول موظف الموظف مندوب المندوب وكيل الوكيل سفير السفير قائد القائد عميد العميد "
    "عام العام العامة للشركة الشركة للوزارة الوزارة الهيئة للهيئة المؤسسة للمؤسسة البنك للبنك الدائرة للدائرة مجلس المجلس "
    "الإدارة الادارة إدارة التنفيذي التنفيذية المالي المالية الرسمي الرسمية باسم التحرير القسم للقسم الفرع للفرع المشروع للمشروع "
    "البلدية للبلدية الجامعة للجامعة الجمعية للجمعية النقابة للنقابة السابق الحالي").split()}


def _role_only(norm: str) -> tuple[bool, int]:
    """(كله مسمّى وظيفي؟، عدد كلمات المسمّى في أوله)."""
    toks = norm.split()
    n = 0
    while n < len(toks) and toks[n] in ROLE_WORDS:
        n += 1
    return n == len(toks), n


def _entities(text: str) -> list[dict]:
    out = {}
    for e in extract_entities(text):
        whole, lead = _role_only(e["norm"])
        if whole:  # «مدير الشركة» مسمّى لا اسم
            continue
        if lead and e["kind"] == "person":  # «عام شركة الأفق» ← «شركة الأفق»
            rest_norm = " ".join(e["norm"].split()[lead:])
            words = e["name"].split()
            e = {**e, "name": " ".join(words[lead:]) if len(words) == len(e["norm"].split()) else e["name"], "norm": rest_norm}
        kind = "org" if ORG_START.match(e["norm"]) else e["kind"]
        out[e["norm"]] = {"name": e["name"], "norm": e["norm"], "kind": kind}
    # الأقصر الذي هو بداية لأطول من النوع نفسه مكرر («شركة الأفق» داخل «شركة الأفق للمقاولات»)
    keys = list(out)
    for k in keys:
        if any(o != k and o.startswith(k + " ") and out[o]["kind"] == out[k]["kind"] for o in keys):
            out.pop(k, None)
    return list(out.values())


TO_MARK = re.compile(r"(?:^|\s)(?:الى|إلى|لصالح|لحساب|مع|ل)\s*$")
FROM_MARK = re.compile(r"(?:^|\s)(?:من|من قبل|من حساب)\s*$")
RECEIVE = re.compile(r"(?:^|\s)(?:حصل|حصلت|تلقى|تلقت|تسلم|تسلمت|استلم|استلمت|قبض|قبضت|منح|منحت|نال|نالت|ربح|ربحت)\s")


DEAL = re.compile(r"عقد|العقد|اتفاق|صفقه|مناقصه|عطاء")


def money_direction(sentence: str, parties: list[str]) -> tuple[str, str]:
    """(الدافع، المستفيد) من مواضع الأطراف في الجملة: «إلى/لصالح/مع X» مستفيد، «من X» دافع،
    وفاعل «حصلت/تلقّت» مستفيد. ما لا يُعرف يبقى فارغًا ولا يُخمَّن."""
    ns = _light(sentence)
    payer = payee = ""
    loose = []
    for p in parties:
        i = ns.find(_light(p))
        if i < 0:
            loose.append(p)
            continue
        before = ns[max(0, i - 12):i]
        if TO_MARK.search(before) and not payee:
            payee = p
        elif FROM_MARK.search(before) and not payer:
            payer = p
        else:
            loose.append(p)
    receiver_subject = bool(RECEIVE.search(" " + ns))
    for p in loose:
        if receiver_subject and not payee:
            payee = p
        elif not payer:
            payer = p
        elif not payee:
            payee = p
    return payer, payee


def analyze_text(pages: list[str]) -> dict:
    ents: dict[str, dict] = {}
    pairs: dict[tuple[str, str], dict] = {}
    dates, money = [], []
    for pno, page in enumerate(pages, 1):
        prev_pair: list[str] = []  # طرفا آخر عقد في الصفحة في الصفحة ذكرت طرفين («وقعت الوزارة عقدًا مع الشركة» ثم «بلغت قيمة العقد…»)
        for s in _sentences(page):
            se = _entities(s)
            for e in se:
                x = ents.setdefault(e["norm"], {**e, "count": 0, "pages": []})
                x["count"] += 1
                if pno not in x["pages"]:
                    x["pages"].append(pno)
            for a, b in combinations(sorted({e["norm"] for e in se}), 2):
                pairs.setdefault((a, b), {"a": a, "b": b, "snippet": s[:300], "page": pno})
            ns = _light(s)
            for m in DATE_RE.finditer(ns):
                try:
                    if m.group(1):
                        d = datetime(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)), tzinfo=timezone.utc)
                    elif m.group(4):
                        d = datetime(int(m.group(4)), int(m.group(5)), int(m.group(6)), tzinfo=timezone.utc)
                    else:
                        d = datetime(int(m.group(9)), int(m.group(8)), int(m.group(7)), tzinfo=timezone.utc)
                except (ValueError, KeyError):
                    continue
                dates.append({"date": d.date().isoformat(), "sentence": s[:300], "page": pno})
            for m in MONEY_RE.finditer(ns):
                v = m.group(1)
                v = v.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+", v) else v.replace(",", ".")
                try:
                    amount = float(v) * MULT.get(m.group(2) or "", 1)
                except ValueError:
                    continue
                parties = [e["name"] for e in se if e["kind"] != "place"]
                inferred = False
                if not parties and prev_pair and DEAL.search(ns):
                    parties, inferred = prev_pair, True
                payer, payee = money_direction(s, parties) if not inferred else (prev_pair[0], prev_pair[1])
                money.append({"amount": amount, "currency": m.group(3), "sentence": s[:300], "page": pno, "parties": parties,
                              "from": payer, "to": payee, "inferred": inferred})
            named = [e["name"] for e in se if e["kind"] != "place"]
            if len(named) >= 2 and DEAL.search(_light(s)):
                prev_pair = list(money_direction(s, named))
                if not all(prev_pair):
                    prev_pair = []
    return {"entities": sorted(ents.values(), key=lambda e: -e["count"]), "pairs": list(pairs.values()), "dates": dates, "money": money}


# ---------- جداول الحركات (CSV/Excel) ----------

COLUMNS = {
    "date": "التاريخ تاريخ تاريخ_الحركة تاريخ_التحويل اليوم date day transaction_date",
    "from": "الجهة الجهة_الدافعة الدافع من المرسل المحول المحوِّل الممول المصدر payer from sender source debtor",
    "to": "المستفيد الجهة_المستفيدة إلى الى المستلم المحول_اليه المحوَّل_إليه payee to recipient beneficiary receiver creditor",
    "amount": "المبلغ القيمة قيمة_المبلغ amount value sum total",
    "currency": "العملة currency",
    "purpose": "البيان الغرض الوصف التفاصيل ملاحظات ملاحظة السبب purpose description details memo note notes",
    "event": "الحدث العنوان event title",
}
_COL = {normalize_ar(w.replace("_", " ")).replace(" ", ""): k for k, ws in COLUMNS.items() for w in ws.split()}
CURRENCIES = {normalize_ar(x): x for x in ("دينار", "دولار", "يورو", "ريال", "درهم", "جنيه", "ليرة", "شيكل")}
CURRENCY_CODES = {"jod": "دينار", "usd": "دولار", "eur": "يورو", "sar": "ريال", "aed": "درهم", "egp": "جنيه", "ils": "شيكل"}


def _colkey(h) -> str | None:
    k = normalize_ar(str(h or "")).replace(" ", "").replace("_", "").lower()
    return _COL.get(k)


def read_tables(kind: str, raw: bytes, filename: str) -> list[list[list]]:
    """صفوف كل ورقة (Excel) أو ملف CSV كما هي."""
    if kind == "xlsx":
        import openpyxl

        try:
            wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        except Exception:  # noqa: BLE001 — ملف تالف أو غير مدعوم
            return []
        return [[list(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets]
    if Path(filename).suffix.lower() in (".csv", ".tsv"):
        import csv

        for enc_ in ("utf-8-sig", "cp1256"):
            try:
                text = raw.decode(enc_)
                break
            except UnicodeDecodeError:
                continue
        else:
            return []
        try:
            dialect = csv.Sniffer().sniff(text[:4000], delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        return [[list(r) for r in csv.reader(io.StringIO(text), dialect)]]
    return []


def _cell_date(v) -> str | None:
    if isinstance(v, datetime):
        return v.date().isoformat()
    from datetime import date as _date

    if isinstance(v, _date):
        return v.isoformat()
    t = _light(str(v or ""))
    m = DATE_RE.search(t)
    if not m:
        return None
    try:
        if m.group(1):
            return datetime(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1))).date().isoformat()
        if m.group(4):
            return datetime(int(m.group(4)), int(m.group(5)), int(m.group(6))).date().isoformat()
        return datetime(int(m.group(9)), int(m.group(8)), int(m.group(7))).date().isoformat()
    except (ValueError, KeyError):
        return None


def _cell_amount(v) -> tuple[float | None, str]:
    """(المبلغ، العملة إن كُتبت في الخلية نفسها)."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v), ""
    t = _light(str(v or ""))
    cur = next((CURRENCIES[w] for w in t.split() if w in CURRENCIES), "") or next(
        (name for code, name in CURRENCY_CODES.items() if code in t.lower()), "")
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", t)
    if not m:
        return None, cur
    num = m.group(0)
    num = num.replace(",", "") if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", num) or "." in num else num.replace(",", ".")
    try:
        x = float(num)
    except ValueError:
        return None, cur
    rest = t[m.end():]
    mult = next((MULT[w] for w in rest.split()[:1] if w in MULT), 1)
    return x * mult, cur


def table_rows(sheets: list[list[list]]) -> dict:
    """يتعرّف على جدول حركات بأعمدته (التاريخ/الجهة/المستفيد/المبلغ/العملة أو date/from/to/amount/currency)،
    ويحوّل كل صف إلى حركة مال (إن كان فيه مبلغ) وحدث في الخط الزمني (إن كان فيه تاريخ).

    التواريخ والمبالغ والعملات كما يكتبها الناس (cases.ledger). كل صف لم يُستعمل أو فُهم جزئيًا يُذكر في «report»
    بسببه، ليراه المستخدم بعد الرفع بدل أن يختفي بصمت."""
    from marsad.cases import ledger

    money, events, columns = [], [], {}
    report = {"rows": 0, "used": 0, "skipped": []}
    for pno, rows in enumerate(sheets, 1):
        head_i, cols = None, {}
        for i, r in enumerate(rows[:10]):
            found = {}
            for j, h in enumerate(r):
                k = _colkey(h)
                if k and k not in found:
                    found[k] = j
            if len(found) >= 2 and ("amount" in found or "date" in found):
                head_i, cols = i, found
                break
        if head_i is None:
            continue
        columns = {k: str(rows[head_i][j]) for k, j in cols.items()}
        for i, r in enumerate(rows[head_i + 1:], head_i + 2):
            def cell(k):
                j = cols.get(k)
                return r[j] if j is not None and j < len(r) else None

            if not any(v not in (None, "") and str(v).strip() for v in r):
                continue
            report["rows"] += 1
            problems = []
            raw_date, raw_amount = cell("date"), cell("amount")
            date, precision = ledger.parse_date(raw_date)
            if raw_date not in (None, "") and str(raw_date).strip() and not date:
                problems.append(f"التاريخ «{str(raw_date).strip()[:40]}» غير مفهوم")
            amount, code_in = ledger.parse_amount(raw_amount) if "amount" in cols else (None, "")
            if raw_amount not in (None, "") and str(raw_amount).strip() and amount is None:
                problems.append(f"المبلغ «{str(raw_amount).strip()[:40]}» غير مفهوم")
            payer, payee = str(cell("from") or "").strip()[:200], str(cell("to") or "").strip()[:200]
            code, label = ledger.currency(cell("currency")) if str(cell("currency") or "").strip() else (code_in, ledger.currency_label(code_in))
            purpose = str(cell("purpose") or cell("event") or "").strip()[:300]
            partial = bool(problems)  # صف فُهم جزئيًا: يبقى «مقترحًا» يؤكده الصحفي، لا «مؤكدًا» يدخل القصة حقيقةً
            if amount is not None:
                money.append({"amount": amount, "currency": label[:20], "currency_code": code, "from": payer, "to": payee,
                              "purpose": purpose, "date": date, "precision": precision, "page": pno, "row": i, "partial": partial})
            if date:
                if amount is not None:
                    title = f"{payer or 'جهة غير مذكورة'} ← {payee or 'جهة غير مذكورة'}: {ledger_amount(amount)} {label}".strip()
                    title += f" ({purpose})" if purpose else ""
                else:
                    title = purpose or " · ".join(str(v) for v in r if v not in (None, "") and str(v) != str(raw_date)
                                                  and str(v) != str(raw_amount))
                    if problems:
                        title = f"{title} (صف فُهم جزئيًا: {'؛ '.join(problems)})"
                events.append({"date": date, "precision": precision, "title": title[:300], "page": pno, "row": i, "partial": partial})
            if amount is None and not date:
                report["skipped"].append({"sheet": pno, "row": i, "reason": "؛ ".join(problems) or "لا تاريخ ولا مبلغ في هذا الصف"})
            else:
                report["used"] += 1
                if problems:
                    report["skipped"].append({"sheet": pno, "row": i, "partial": True,
                                              "reason": "؛ ".join(problems) + ("؛ أُخذ المبلغ دون تاريخ" if amount is not None else "؛ أُخذ التاريخ دون مبلغ")})
    return {"money": money, "events": events, "columns": columns, "report": report}


def ledger_amount(x: float) -> str:
    return f"{x:,.0f}" if float(x).is_integer() else f"{x:,.2f}"


def _money_key(date, amount, payer, payee, code_or_label) -> tuple:
    from marsad.cases import ledger

    code, label = ledger.currency(code_or_label)
    return ((date or "")[:10], round(float(amount or 0), 2), normalize_ar(payer or ""), normalize_ar(payee or ""), code or label)


def unreadable_message(kind: str, e: Exception) -> str:
    """سبب تعذّر القراءة بكلمات بسيطة، دون أسماء أصناف برمجية (PdfiumError، BadZipFile)."""
    name = e.__class__.__name__.lower()
    low = str(e).lower()
    if "password" in low or "encrypt" in low:
        return "الملف محمي بكلمة مرور، فلم نستطع قراءته. افتحه وأزل كلمة المرور ثم ارفعه ثانية."
    if kind == "pdf" or "pdfium" in name:
        return "ملف PDF تالف أو لا يُقرأ. افتحه على جهازك للتأكد منه، أو احفظه PDF من جديد ثم ارفعه."
    if kind == "docx" or kind == "xlsx" or "zip" in name or "package" in name:
        what = "Word" if kind == "docx" else "Excel" if kind == "xlsx" else "Office"
        return f"الملف تالف أو ليس ملف {what} صحيحًا. افتحه في {what} واحفظه من جديد ثم ارفعه."
    return "تعذّرت قراءة الملف: قد يكون تالفًا أو بصيغة لا نقرؤها. يبقى محفوظًا في التحقيق كما هو."


def process_document(db: Session, c: Case, d: CaseDocument) -> CaseDocument:
    fname = dec(c, d.filename_enc, "")
    try:
        raw = read_document(c, d)
        pages, method = _extract(d.kind, raw, fname)
        tables = read_tables(d.kind, raw, fname) if d.kind in ("xlsx", "text") else []
    except CaseError as e:
        d.status, d.error = "failed", str(e)
        return d
    except Exception as e:  # noqa: BLE001 — ملف تالف أو محمي بكلمة مرور
        import logging

        logging.getLogger(__name__).info("document %s unreadable: %r", d.id, e)
        d.status, d.error = "failed", unreadable_message(d.kind, e)
        return d
    meta = analyze_text(pages)
    if tables:
        rows = table_rows(tables)
        if rows["money"] or rows["events"] or rows["report"]["rows"]:
            meta["table_report"] = rows["report"]
        if rows["money"] or rows["events"]:
            # صفوف رُفعت من قبل (الجدول نفسه بعد تعديل، أو جدول آخر بالصفوف نفسها): تحذير دون تكرار
            seen_m, seen_e = set(), set()
            for r_ in db.scalars(select(CaseRecord).where(CaseRecord.case_id == c.id, CaseRecord.kind.in_(("money", "event")),
                                                         CaseRecord.doc_id != d.id)):
                b_ = dec(c, r_.body_enc, {}) or {}
                if b_.get("source") != "table":
                    continue
                day = r_.at_date.date().isoformat() if r_.at_date else ""
                if r_.kind == "money":
                    seen_m.add(_money_key(day, r_.amount, b_.get("from"), b_.get("to"), b_.get("currency_code") or b_.get("currency")))
                else:
                    seen_e.add((day, normalize_ar(b_.get("title", ""))))
            dup_rows = set()
            fresh_m = []
            for x in rows["money"]:
                k = _money_key(x["date"], x["amount"], x["from"], x["to"], x["currency_code"] or x["currency"])
                if k in seen_m:
                    dup_rows.add((x["page"], x["row"]))
                    continue
                seen_m.add(k)
                fresh_m.append(x)
            fresh_e = []
            for x in rows["events"]:
                k = (x["date"], normalize_ar(x["title"]))
                if (x["page"], x["row"]) in dup_rows or k in seen_e:
                    dup_rows.add((x["page"], x["row"]))
                    continue
                seen_e.add(k)
                fresh_e.append(x)
            rows["money"], rows["events"] = fresh_m, fresh_e
            if dup_rows:
                meta["table_report"]["duplicates"] = len(dup_rows)
                meta["table_report"]["duplicate_rows"] = sorted(r for _, r in dup_rows)[:200]
        if rows["money"] or rows["events"] or meta.get("table_report", {}).get("duplicates"):
            # جدول حركات: صفوفه نفسها هي الحركات والأحداث، فلا نستخرج منه بالتخمين مرة ثانية
            meta["dates"], meta["money"] = [], []
            meta["table_money"], meta["table_events"], meta["table_columns"] = rows["money"], rows["events"], rows["columns"]
            for x in rows["money"]:
                if x["from"] and x["to"]:
                    a, b = sorted([normalize_ar(x["from"]), normalize_ar(x["to"])])
                    same = next((p for p in meta["pairs"] if p["a"] == a and p["b"] == b), None)
                    if same is not None:
                        same["relation"] = "تحويل مالي"
                    else:
                        meta["pairs"].append({"a": a, "b": b, "snippet": x["purpose"] or f"{x['from']} ← {x['to']}", "page": x["page"],
                                              "relation": "تحويل مالي"})
                    for name in (x["from"], x["to"]):
                        n = normalize_ar(name)
                        if n not in {e["norm"] for e in meta["entities"]}:
                            meta["entities"].append({"name": name, "norm": n, "kind": "org" if ORG_START.match(n) else "person",
                                                     "count": 1, "pages": [x["page"]]})
    d.text_enc, d.meta_enc, d.pages, d.method, d.status = enc(c, pages), enc(c, meta), len(pages), method, "ready"
    names = {e["norm"]: e for e in meta["entities"]}
    for p in meta["pairs"]:
        for side in ("a", "b"):
            names.setdefault(p[side], {"name": p[side], "norm": p[side], "kind": ""})
    existing = {}
    for r in db.scalars(select(CaseRecord).where(CaseRecord.case_id == c.id, CaseRecord.kind == "link")):
        b = dec(c, r.body_enc, {})
        existing[(b.get("a_norm"), b.get("b_norm"))] = (r, b)
    for p in meta["pairs"]:
        key = (p["a"], p["b"])
        src = {"doc": d.number, "page": p["page"], "snippet": p["snippet"]}
        if key in existing:
            r, b = existing[key]
            changed = False
            if all(s["doc"] != d.number for s in b.get("sources", [])):
                b["sources"].append(src)
                changed = True
            if p.get("relation") and b.get("relation") == "ذُكرا معًا":  # جدول الحركات يبيّن نوع الصلة
                b["relation"] = p["relation"]
                changed = True
            if p.get("relation") == "تحويل مالي" and r.status == "suggested":  # صف جدول حركات: الصلة مؤكدة كالحركة نفسها
                r.status = "confirmed"
            if changed:
                r.body_enc = enc(c, b)
            continue
        body = {"a": names[p["a"]]["name"], "a_norm": p["a"], "a_kind": names[p["a"]]["kind"], "b": names[p["b"]]["name"],
                "b_norm": p["b"], "b_kind": names[p["b"]]["kind"], "relation": p.get("relation", "ذُكرا معًا"), "sources": [src]}
        # الصلة من صف جدول حركات مؤكدة (خط متصل على الخريطة)، ومن نص الوثيقة مقترحة (متقطع) حتى يؤكدها الصحفي
        r = CaseRecord(case_id=c.id, kind="link", status="confirmed" if p.get("relation") == "تحويل مالي" else "suggested",
                       doc_id=d.id, body_enc=enc(c, body))
        db.add(r)
        existing[key] = (r, body)
    for x in meta["dates"]:
        db.add(CaseRecord(case_id=c.id, kind="event", status="suggested", doc_id=d.id,
                          at_date=datetime.fromisoformat(x["date"]).replace(tzinfo=timezone.utc),
                          body_enc=enc(c, {"title": x["sentence"][:160], "detail": x["sentence"], "page": x["page"]})))
    from marsad.cases import ledger

    for x in meta["money"]:
        code, label = ledger.currency(x["currency"])
        db.add(CaseRecord(case_id=c.id, kind="money", status="suggested", doc_id=d.id, amount=x["amount"],
                          body_enc=enc(c, {"from": x.get("from", ""), "to": x.get("to", ""), "currency": label, "currency_code": code,
                                           "purpose": x["sentence"][:200], "page": x["page"],
                                           **({"note": "الطرفان من الجملة السابقة في الوثيقة"} if x.get("inferred") else {})})))
    for x in meta.get("table_money", []):
        db.add(CaseRecord(case_id=c.id, kind="money", status="suggested" if x.get("partial") else "confirmed", doc_id=d.id, amount=x["amount"],
                          at_date=datetime.fromisoformat(x["date"]).replace(tzinfo=timezone.utc) if x.get("date") else None,
                          body_enc=enc(c, {"from": x["from"], "to": x["to"], "currency": x["currency"], "currency_code": x.get("currency_code", ""),
                                           "purpose": x["purpose"], "page": x["page"], "row": x["row"], "source": "table",
                                           **({"precision": "month"} if x.get("precision") == "month" else {})})))
    for x in meta.get("table_events", []):
        db.add(CaseRecord(case_id=c.id, kind="event", status="suggested" if x.get("partial") else "confirmed", doc_id=d.id,
                          at_date=datetime.fromisoformat(x["date"]).replace(tzinfo=timezone.utc),
                          body_enc=enc(c, {"title": x["title"], "detail": x["title"], "page": x["page"], "row": x["row"], "source": "table",
                                           **({"precision": "month"} if x.get("precision") == "month" else {})})))
    custody(db, c, None, "extract", d, detail=f"استُخرج النص ({method}، {count_ar(len(pages), PAGE)}، {count_ar(len(meta['entities']), ENTITY, zero='دون أسماء')})")
    touch(c)
    return d


def doc_view(c: Case, d: CaseDocument, text: bool = False) -> dict:
    meta = dec(c, d.meta_enc, {}) or {}
    v = {"id": d.id, "number": d.number, "filename": dec(c, d.filename_enc, ""), "kind": d.kind, "size": d.size, "sha256": d.sha256,
         "status": d.status, "method": d.method, "pages": d.pages, "error": d.error, "added_at": d.added_at.isoformat(),
         "entities": meta.get("entities", [])[:40], "entity_count": len(meta.get("entities", [])),
         "table_report": meta.get("table_report")}
    if text:
        v["text"] = dec(c, d.text_enc, [])
    return v


# ---------- السجلات (ملاحظات، مهام، أحداث، صلات، مال) ----------

def record_view(c: Case, r: CaseRecord, docs: dict[int, int]) -> dict:
    from marsad.cases import ledger

    body = dec(c, r.body_enc, {}) or {}
    if r.kind == "money":  # سجلات أقدم بـ«دينار» و«JOD»: عملة واحدة تُعرض «د.أ» فلا تنقسم المجاميع
        code, label = ledger.currency(body.get("currency_code") or body.get("currency") or "")
        body = {**body, "currency": label, "currency_code": code}
    date = r.at_date.date().isoformat() if r.at_date else None
    return {"id": r.id, "kind": r.kind, "status": r.status, "date": date,
            "date_label": ledger.date_label(date, body.get("precision", "day")),
            "amount": r.amount, "doc": docs.get(r.doc_id) if r.doc_id else None, "author_id": r.author_id,
            "assignee_id": r.assignee_id, "updated_at": r.updated_at.isoformat(), **body}


def graph(c: Case, links: list[dict], include_suggested: bool = True) -> dict:
    nodes: dict[str, dict] = {}
    edges = []
    for l in links:
        if l["status"] == "rejected" or (l["status"] == "suggested" and not include_suggested):
            continue
        for side in ("a", "b"):
            n = nodes.setdefault(l[f"{side}_norm"], {"id": l[f"{side}_norm"], "name": l[side], "kind": l.get(f"{side}_kind", ""), "degree": 0})
            n["degree"] += 1
        edges.append({"id": l["id"], "a": l["a_norm"], "b": l["b_norm"], "relation": l.get("relation", ""), "status": l["status"],
                      "sources": l.get("sources", [])})
    return {"nodes": sorted(nodes.values(), key=lambda n: -n["degree"]), "edges": edges}


# ---------- العقوبات والأشخاص ذوو النفوذ ----------

SANCTION_CHUNK = 2000


def import_sanctions(db: Session, list_name: str, src, filename: str = "", progress=None) -> int:
    """يقبل ملف OpenSanctions «targets.simple.csv» أو ملفًا بسيطًا بأعمدة name,aliases,countries,program (CSV بأي ترميز أو Excel).

    src: بايتات الملف أو مساره على القرص (للقوائم الكبيرة: يُقرأ صفًا صفًا). القائمة القديمة بالاسم نفسه تُحذف دفعة واحدة،
    والجديدة تُدرج دفعات من 2000 صف. progress(done, total_bytes_or_rows) اختياري."""
    from pathlib import Path

    from sqlalchemy import delete, insert

    from marsad.core import tables

    try:
        if isinstance(src, (bytes, bytearray)):
            table, _ = tables.read_table(bytes(src), filename)
            rows_iter, total = iter(table), len(table)
        else:
            rows_iter, info = tables.iter_file(Path(src), filename)
            total = 0
            if info.get("format") != "Excel":  # عدد الأسطر تقريبًا للنسبة المئوية (قراءة سريعة بلا تحليل)
                with open(src, "rb") as fh:
                    while chunk := fh.read(1024 * 1024):
                        total += chunk.count(b"\n")
                if info.get("encoding", "").startswith("UTF-16"):
                    total = max(1, total)
        header = next(rows_iter, None)
    except tables.TableError as e:
        raise CaseError(str(e)) from None
    if not header:
        raise CaseError("الملف فارغ.")
    cols = {str(h).strip().lower(): i for i, h in enumerate(header)}
    if "name" not in cols and "الاسم" in cols:
        cols["name"] = cols["الاسم"]
    if "name" not in cols:
        found = "، ".join(f"«{h}»" for h in header if h)[:200]
        raise CaseError(f"الملف يحتاج عمود name على الأقل. الأعمدة التي وجدناها: {found or 'لا شيء'}.")
    db.execute(delete(SanctionEntry).where(SanctionEntry.list_name == list_name[:100]))

    def get(r: list[str], k: str) -> str:
        i = cols.get(k)
        return r[i] if i is not None and i < len(r) else ""

    pep_list = "pep" in list_name.lower()
    n, batch = 0, []
    try:
        for r in rows_iter:
            name = get(r, "name").strip()
            if not name:
                continue
            aliases = [a.strip() for a in re.split(r"[;|]", get(r, "aliases")) if a.strip()]
            topics = get(r, "sanctions") or get(r, "program")
            batch.append({"list_name": list_name[:100], "ext_id": get(r, "id")[:120], "schema": get(r, "schema")[:30],
                          "name": name[:400], "norm": normalize_ar(name)[:400],
                          "aliases": "|".join(normalize_ar(a) for a in aliases)[:20000],
                          "countries": get(r, "countries")[:200], "programs": topics[:5000],
                          "is_pep": "role.pep" in get(r, "topics") or pep_list})
            n += 1
            if len(batch) >= SANCTION_CHUNK:
                db.execute(insert(SanctionEntry), batch)
                batch = []
                if progress:
                    progress(n, max(total, n + 1))
    except tables.TableError as e:
        raise CaseError(str(e)) from None
    if batch:
        db.execute(insert(SanctionEntry), batch)
    db.flush()
    return n


def _name_match(q: str, cand: str) -> float:
    if not q or not cand:
        return 0.0
    if q == cand:
        return 1.0
    qt, ct = set(q.split()), set(cand.split())
    if len(qt) >= 2 and qt <= ct or len(ct) >= 2 and ct <= qt:
        return 0.92
    return similar(q, cand)


def match_sanctions(db: Session, names: list[str], threshold: float = 0.9) -> list[dict]:
    if not names:
        return []
    out = []
    entries = list(db.scalars(select(SanctionEntry)))
    for name in names:
        q = normalize_ar(name)
        best = []
        for e in entries:
            s = max([_name_match(q, e.norm)] + [_name_match(q, a) for a in e.aliases.split("|") if a])
            if s >= threshold:
                best.append({"name": name, "match": e.name, "list": e.list_name, "score": round(s, 2), "countries": e.countries,
                             "programs": e.programs[:300], "pep": e.is_pep, "ext_id": e.ext_id})
        out += sorted(best, key=lambda x: -x["score"])[:5]
    return out


# ---------- بناء القصة ----------

CITE = re.compile(r"\[(وثيقة|دليل|مادة)\s*(\d+)(?:\s*ص\s*(\d+))?(?:\s*صف\s*\d+)?\]")  # «[وثيقة 2 صف 4]» لصف جدول
FACTUAL = re.compile(r"\d|«|\"|" + "|".join(["قال", "أكد", "اكد", "أعلن", "اعلن", "بلغ", "بلغت", "حصل", "حصلت", "وقع", "وقّع", "دفع", "تبين", "تبيّن", "كشف", "كشفت"]))
CHECKLIST = [
    ("sourced", "كل معلومة لها مصدر", "auto"),
    ("right_of_reply", "حق الرد أُرسل للأطراف المذكورة", "manual"),
    ("balance", "عُرضت رواية كل طرف", "manual"),
    ("legal", "مراجعة قانونية", "manual"),
    ("editor", "اعتماد المحرّر", "approve"),
]


def _ref_exists(db: Session, docs: dict, kind: str, num: int) -> bool:
    from marsad.models.claims import Evidence
    from marsad.models.monitoring import Item

    if kind == "وثيقة":
        return num in docs
    if kind == "مادة":
        return db.get(Item, num) is not None
    return db.get(Evidence, num) is not None


def draft_check(db: Session, c: Case, body: str) -> dict:
    """كل جملة فيها معلومة (رقم، اقتباس، فعل إخبار) بلا إحالة إلى دليل تُعلَّم؛ والإحالات إلى أدلة غير موجودة كذلك."""
    docs = {d.number: d for d in db.scalars(select(CaseDocument).where(CaseDocument.case_id == c.id))}
    sentences, unsourced, broken, cited = [], [], [], set()
    for s in _sentences(body):
        refs = CITE.findall(s)
        for kind, num, _page in refs:
            if not _ref_exists(db, docs, kind, int(num)):
                broken.append(f"[{kind} {num}]")
            elif kind == "وثيقة":
                cited.add(int(num))
        needs = bool(FACTUAL.search(CITE.sub("", s)))
        ok = bool(refs) or not needs
        sentences.append({"text": s, "sourced": ok, "needs_source": needs})
        if not ok:
            unsourced.append(s)
    return {"sentences": sentences, "unsourced": unsourced, "broken_refs": sorted(set(broken)), "cited_docs": sorted(cited),
            "all_sourced": not unsourced and not broken and bool(sentences)}


def _cite(doc: int | None, page=None, table: bool = False, row=None) -> str:
    """إحالة الجملة إلى مصدرها: الوثيقة وصفحتها، وللجدول صفّه («[وثيقة 2 صف 4]») كما في كل الشاشات."""
    if not doc:
        return ""
    if table:
        return f" [وثيقة {doc}" + (f" صف {row}" if row else "") + "]"
    return f" [وثيقة {doc}" + (f" ص {page}" if page else "") + "]"


_DATE_IN_TITLE = re.compile(r"\s*(?:بتاريخ|في|يوم)\s+\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}")


def _d(iso: str | None, precision: str | None = "day") -> str:
    from marsad.cases import ledger

    return ledger.date_label(iso, precision or "day")


def _amount(x: float) -> str:
    return f"{x:,.0f}" if float(x).is_integer() else f"{x:,.2f}"


def fact_sentences(links: list[dict], events: list[dict], money: list[dict]) -> list[str]:
    """جمل خبرية من الحقائق المؤكدة، كل جملة بإحالتها إلى الوثيقة التي جاءت منها. ما لا مصدر له يبقى بلا إحالة فيظهر في الفحص."""
    out: list[str] = []
    from marsad.text import normalize_ar as _n

    paid = {frozenset((_n(m.get("from") or ""), _n(m.get("to") or ""))) for m in money}
    for l in links:
        src = (l.get("sources") or [{}])[0]
        rel = (l.get("relation") or "").strip()
        table = bool(src.get("row")) or rel == "تحويل مالي"
        cite = _cite(src.get("doc") or l.get("doc"), src.get("page"), table, src.get("row"))
        if rel in ("", "ذُكرا معًا"):
            out.append(f"ورد اسم {l['a']} مع {l['b']} في الوثيقة نفسها{cite}.")
        elif rel == "تحويل مالي":
            if frozenset((_n(l["a"]), _n(l["b"]))) in paid:
                continue  # جملة حركة المال أدناه تقول من دفع لمن وكم؛ «بين أ وب» تُضيّع الاتجاه
            out.append(f"جرى تحويل مالي بين {l['a']} و{l['b']}{cite}.")
        else:
            out.append(f"بين {l['a']} و{l['b']} صلة: {rel}{cite}.")
    money_rows = {(m["doc"], m.get("row")) for m in money if m.get("source") == "table"}
    for e in events:
        if e.get("source") == "table" and (e["doc"], e.get("row")) in money_rows:
            continue  # صف الجدول نفسه يرد في حركة المال
        title = _DATE_IN_TITLE.sub("", (e.get("title") or "").strip()).strip().rstrip(".")  # التاريخ في أول الجملة لا مكررًا داخلها
        out.append(f"في {_d(e['date'], e.get('precision'))}، {title}{_cite(e['doc'], e.get('page'), e.get('source') == 'table', e.get('row'))}.")
    for m in sorted(money, key=lambda m: m.get("date") or ""):
        from marsad.cases import ledger

        cur = ledger.currency_word(m.get("currency_code") or m.get("currency") or "").strip()
        amt = f"{_amount(m['amount'])} {cur}".strip()
        when = f"في {_d(m['date'], m.get('precision'))}، " if m.get("date") else ""
        payer, payee = (m.get("from") or "").strip(), (m.get("to") or "").strip()
        if payer and payee:
            core_ = f"دفعت {payer} مبلغ {amt} إلى {payee}"
        elif payer:
            core_ = f"دفعت {payer} مبلغ {amt}"
        elif payee:
            core_ = f"تلقّت {payee} مبلغ {amt}"
        else:
            core_ = f"دُفع مبلغ {amt}"
        purpose = (m.get("purpose") or "").strip()
        if purpose and m.get("source") == "table":
            core_ += f" ({purpose})"
        out.append(f"{when}{core_}{_cite(m['doc'], m.get('page'), m.get('source') == 'table', m.get('row'))}.")
    return out


def skeleton(db: Session, c: Case) -> dict:
    """هيكل القصة من القضية: الأطراف المؤكدة، الخط الزمني المؤكد، حركة المال، والأسئلة المفتوحة (المهام غير المنجزة)،
    ومسودة أولى من جمل مُسندة إلى أدلتها."""
    docs = {d.id: d.number for d in db.scalars(select(CaseDocument).where(CaseDocument.case_id == c.id))}
    recs = [record_view(c, r, docs) for r in db.scalars(select(CaseRecord).where(CaseRecord.case_id == c.id))]
    links = [r for r in recs if r["kind"] == "link" and r["status"] == "confirmed"]
    parties = sorted({x for l in links for x in (l["a"], l["b"])})
    events = sorted([r for r in recs if r["kind"] == "event" and r["status"] == "confirmed"], key=lambda r: r["date"] or "")
    money = [r for r in recs if r["kind"] == "money" and r["status"] == "confirmed"]
    questions = [r.get("title", "") for r in recs if r["kind"] == "task" and r["status"] != "done"]
    lines = fact_sentences(links, events, money)
    return {"parties": parties, "timeline": events, "money": money, "questions": questions, "suggested_body": "\n".join(lines),
            "facts": lines}


def export_docx(db: Session, c: Case, d: Draft, author: User) -> bytes:
    """مسودة Word باتجاه عربي، وكل إحالة مرتبطة بدليلها في قائمة المصادر: اسم الوثيقة وصفحتها وبصمتها."""
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    content = dec(c, d.body_enc, {}) or {}
    docs = {x.number: x for x in db.scalars(select(CaseDocument).where(CaseDocument.case_id == c.id))}
    out = docx.Document()
    st = out.styles["Normal"]
    st.font.name = "Arial"
    st.font.size = Pt(12)
    st.element.rPr.rFonts.set(qn("w:cs"), "Arial")

    from marsad.core.exports import xml_safe

    def _para(text, **kw):  # محارف التحكم تكسر ملف Word
        return out.add_paragraph(xml_safe(str(text)), **kw)

    def _head(text, **kw):
        return out.add_heading(xml_safe(str(text)), **kw)

    def rtl(p):
        pPr = p._p.get_or_add_pPr()
        b = OxmlElement("w:bidi")
        b.set(qn("w:val"), "1")
        pPr.append(b)
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        for r in p.runs:
            rPr = r._r.get_or_add_rPr()
            x = OxmlElement("w:rtl")
            x.set(qn("w:val"), "1")
            rPr.append(x)
        return p

    rtl(_head(d.title or c.title, level=1))
    if content.get("angle"):
        rtl(_para(f"الزاوية: {content['angle']}"))
    check = draft_check(db, c, content.get("body", ""))
    order: list[tuple[str, int, str | None]] = []
    for para in [p for p in content.get("body", "").split("\n") if p.strip()]:
        def num(m):
            key = (m.group(1), int(m.group(2)), m.group(3))
            if key not in order:
                order.append(key)
            return f"[{order.index(key) + 1}]"

        rtl(_para(CITE.sub(num, para)))
    if check["unsourced"]:
        p = rtl(_para(f"تنبيه: {len(check['unsourced'])} جملة فيها معلومة بلا مصدر."))
        p.runs[0].bold = True
    rtl(_head("المصادر", level=2))
    for n, (kind, number, page) in enumerate(order, 1):
        if kind == "وثيقة" and number in docs:
            x = docs[number]
            line = f"[{n}] وثيقة {number}: {dec(c, x.filename_enc, '')}" + (f"، ص {page}" if page else "") + f" — SHA-256: {x.sha256}"
        else:
            line = f"[{n}] {kind} {number}" + (f"، ص {page}" if page else "")
        rtl(_para(line))
    if content.get("questions"):
        rtl(_head("أسئلة مفتوحة", level=2))
        for q in content["questions"]:
            rtl(_para(q, style="List Bullet"))
    rtl(_para(f"مسودة داخلية · الإصدار {d.version} · {author.full_name or author.email} · {_now_ar(db)}"))
    buf = io.BytesIO()
    out.save(buf)
    return buf.getvalue()
