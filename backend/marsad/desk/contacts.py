"""دفتر المصادر البشرية: كل مصدر مشفّر، خاص بصاحبه، ولا يراه غيره إلا من شاركه معه بالاسم.

- لا يدخل البحث العام، ولا يراه المدير، ولا يُكتب اسمه في سجل التدقيق (الرقم فقط).
- البحث داخل الدفتر يفك تشفير مصادر المستخدم نفسه ثم يطابق في الذاكرة (الدفتر الشخصي صغير).
- الاستيراد: CSV أو Excel بعناوين عربية أو إنجليزية، أو بطاقات vCard.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from marsad import crypto
from marsad.db import utcnow
from marsad.models import User
from marsad.models.desk import Contact, ContactLink, ContactLog, ContactShare
from marsad.text import normalize_ar

FIELDS = ("name", "title", "org", "field", "methods", "reliability", "reliability_reason", "notes")
METHODS = {"phone": "هاتف", "mobile": "جوال", "whatsapp": "واتساب", "signal": "سيغنال", "telegram": "تيليغرام",
           "email": "بريد", "x": "إكس", "facebook": "فيسبوك", "address": "عنوان", "other": "أخرى"}
LOG_METHODS = {"call": "مكالمة", "meeting": "لقاء", "message": "رسالة", "email": "بريد", "other": "أخرى"}
RELIABILITY = {1: "ضعيفة", 2: "محدودة", 3: "متوسطة", 4: "جيدة", 5: "عالية جدًا"}
MAX_IMPORT = 2000


class ContactError(ValueError):
    pass


def _clip(v, n: int) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(v or "")).strip()[:n]


def clean(data: dict) -> dict:
    """يتحقق من حقول المصدر ويطبّعها. الاسم إلزامي، والموثوقية من 1 إلى 5 (أو فارغة)."""
    name = _clip(data.get("name"), 200)
    if not name:
        raise ContactError("اكتب اسم المصدر.")
    rel = data.get("reliability")
    if rel in (None, "", 0, "0"):
        rel = None
    else:
        try:
            rel = int(str(rel).strip())
        except ValueError:
            raise ContactError("الموثوقية رقم من 1 إلى 5.") from None
        if not 1 <= rel <= 5:
            raise ContactError("الموثوقية رقم من 1 إلى 5.")
    methods = []
    for m in (data.get("methods") or [])[:20]:
        if not isinstance(m, dict):
            continue
        val = _clip(m.get("value"), 300)
        if not val:
            continue
        kind = m.get("kind") if m.get("kind") in METHODS else "other"
        methods.append({"kind": kind, "value": val, "label": _clip(m.get("label"), 60)})
    return {"name": name, "title": _clip(data.get("title"), 200), "org": _clip(data.get("org"), 200),
            "field": _clip(data.get("field"), 120), "methods": methods, "reliability": rel,
            "reliability_reason": _clip(data.get("reliability_reason"), 1000), "notes": _clip(data.get("notes"), 5000)}


def enc(obj, ring=None, cid: int | None = None) -> str:
    """بمفتاح المصدر (الخزنة الخاصة) إن وُجد؛ وإلا بسر البرنامج (مصدر لم يُنقل بعد إلى التشفير الخاص)."""
    from marsad.desk import vault

    dek = ring.dek(cid) if ring is not None and cid is not None else None
    if dek is not None:
        return vault.enc_with(dek, obj)
    return crypto.encrypt(json.dumps(obj, ensure_ascii=False))


def dec(token: str, default=None, ring=None, cid: int | None = None):
    if not token:
        return default
    from marsad.desk import vault

    try:
        if token.startswith(vault.PREFIX):
            return vault.dec_with(ring.dek(cid) if ring is not None and cid is not None else None, token)
        return json.loads(crypto.decrypt(token))
    except (ValueError, TypeError, Exception):  # noqa: BLE001 — مفتاح غير متاح أو بيانات تالفة
        return default


LOCKED = {"name": "(مقفل: افتح دفترك)", "title": "", "org": "", "field": "", "methods": [], "reliability": None,
          "reliability_reason": "", "notes": "", "unreadable": True, "locked": True}


def data_of(c: Contact, ring=None) -> dict:
    d = dec(c.data_enc, None, ring, c.id)
    if d is None:
        from marsad.desk import vault

        if c.data_enc.startswith(vault.PREFIX):
            return dict(LOCKED)
        return {"name": "(تعذّر فك التشفير)", "title": "", "org": "", "field": "", "methods": [], "reliability": None,
                "reliability_reason": "", "notes": "", "unreadable": True}
    return d


# ---------- الرؤية ----------

def visible_ids_clause(user: User):
    shared = select(ContactShare.contact_id).where(ContactShare.user_id == user.id)
    return or_(Contact.owner_id == user.id, Contact.id.in_(shared))


def can_view(db: Session, user: User, c: Contact) -> bool:
    if c.owner_id == user.id:
        return True
    return db.scalar(select(ContactShare.id).where(ContactShare.contact_id == c.id, ContactShare.user_id == user.id)) is not None


def visible(db: Session, user: User) -> list[Contact]:
    return list(db.scalars(select(Contact).where(visible_ids_clause(user)).order_by(Contact.id.desc())))


# ---------- البحث ----------

def haystack(d: dict) -> str:
    parts = [d.get("name", ""), d.get("title", ""), d.get("org", ""), d.get("field", ""), d.get("notes", ""),
             d.get("reliability_reason", "")] + [m.get("value", "") for m in d.get("methods", [])]
    return normalize_ar(" ".join(p for p in parts if p))


def matches(d: dict, q: str) -> bool:
    words = normalize_ar(q).split()
    if not words:
        return True
    h = haystack(d)
    return all(w in h for w in words)


# ---------- العرض ----------

def names(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: u.full_name or u.email.split("@")[0] for u in db.scalars(select(User).where(User.id.in_(ids)))}


def view(db: Session, user: User, c: Contact, full: bool = False,
         shares: list | None = None, who: dict[int, str] | None = None, data: dict | None = None, ring=None) -> dict:
    """shares/who: محمّلة مسبقًا للقائمة كلها (استعلامان بدل استعلامين لكل مصدر). data: ما فُك تشفيره سلفًا."""
    d = data if data is not None else data_of(c, ring)
    if shares is None:
        shares = list(db.scalars(select(ContactShare).where(ContactShare.contact_id == c.id)))
    out = {"id": c.id, **d, "reliability_ar": RELIABILITY.get(d.get("reliability") or 0, ""),
           "mine": c.owner_id == user.id, "owner": "", "shared_with": [],
           "last_contacted_at": c.last_contacted_at.isoformat() if c.last_contacted_at else None,
           "created_at": c.created_at.isoformat(), "updated_at": c.updated_at.isoformat()}
    if who is None:
        who = names(db, [c.owner_id] + [s.user_id for s in shares])
    if c.owner_id != user.id:
        out["owner"] = who.get(c.owner_id, "")
    else:  # صاحب المصدر وحده يعرف مع من شاركه
        out["shared_with"] = [{"id": s.user_id, "name": who.get(s.user_id, "")} for s in shares]
    if full:
        out["links"] = links_view(db, c, ring)
        logs = list(db.scalars(select(ContactLog).where(ContactLog.contact_id == c.id).order_by(ContactLog.at.desc()).limit(200)))
        lw = names(db, [x.user_id for x in logs])
        out["log"] = [{"id": x.id, "at": x.at.isoformat(), "method": x.method, "method_ar": LOG_METHODS.get(x.method, x.method),
                       "note": dec(x.note_enc, "", ring, c.id), "by": lw.get(x.user_id, "")} for x in logs]
    return out


def view_many(db: Session, user: User, contacts: list[Contact], data: dict[int, dict] | None = None, ring=None) -> list[dict]:
    ids = [c.id for c in contacts]
    by: dict[int, list] = {i: [] for i in ids}
    for k in range(0, len(ids), 500):
        for s in db.scalars(select(ContactShare).where(ContactShare.contact_id.in_(ids[k:k + 500]))):
            by[s.contact_id].append(s)
    who = names(db, [c.owner_id for c in contacts] + [s.user_id for v in by.values() for s in v])
    return [view(db, user, c, shares=by[c.id], who=who, data=(data or {}).get(c.id), ring=ring) for c in contacts]


def links_view(db: Session, c: Contact, ring=None) -> list[dict]:
    from marsad.models.analysis import Entity
    from marsad.models.claims import Claim

    rows = list(db.scalars(select(ContactLink).where(ContactLink.contact_id == c.id).order_by(ContactLink.id)))
    ent = {e.id: e for e in db.scalars(select(Entity).where(Entity.id.in_([r.target_id for r in rows if r.kind == "entity"])))}
    cl = {x.id: x for x in db.scalars(select(Claim).where(Claim.id.in_([r.target_id for r in rows if r.kind == "claim"])))}
    out = []
    for r in rows:
        if r.kind == "entity":
            e = ent.get(r.target_id)
            title, path = (e.name if e else "(حُذف)"), f"/entities/{r.target_id}"
        else:
            x = cl.get(r.target_id)
            title, path = ((x.text[:160] if x else "(حُذف)"), f"/claims/{r.target_id}")
        out.append({"id": r.id, "kind": r.kind, "target_id": r.target_id, "title": title, "path": path,
                    "note": dec(r.note_enc, "", ring, c.id), "created_at": r.created_at.isoformat()})
    return out


# ---------- الكتابة ----------

def create(db: Session, user: User, data: dict, ring) -> Contact:
    """مصدر جديد بمفتاح خاص به، مغلّف لصاحبه وحده (الخزنة: desk/vault.py). يحتاج الدفتر مفتوحًا."""
    d = clean(data)
    dek = ring.new_contact_key()
    c = Contact(owner_id=user.id, data_enc="")
    db.add(c)
    db.flush()
    ring.grant(c.id, dek, user)
    c.data_enc = enc(d, ring, c.id)
    return c


def update(c: Contact, data: dict, ring) -> None:
    from marsad.desk import vault

    if c.data_enc.startswith(vault.PREFIX) and ring.dek(c.id) is None:
        raise vault.VaultLocked("دفتر مصادرك مقفل في هذه الجلسة. افتحه بكلمة مرورك ثم أعد المحاولة.")
    c.data_enc = enc(clean(data), ring, c.id)
    c.updated_at = utcnow()


def add_log(db: Session, user: User, c: Contact, at: datetime | None, method: str, note: str, ring=None) -> ContactLog:
    at = at or utcnow()
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    if at > utcnow():
        raise ContactError("تاريخ التواصل في المستقبل. اختر تاريخ اليوم أو ما قبله.")
    lg = ContactLog(contact_id=c.id, user_id=user.id, at=at, method=method if method in LOG_METHODS else "other",
                    note_enc=enc(_clip(note, 3000), ring, c.id) if note.strip() else "")
    db.add(lg)
    last = c.last_contacted_at
    if last is not None and last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    if last is None or at > last:
        c.last_contacted_at = at
    return lg


# ---------- الاستيراد ----------

SYN = {
    "name": ["name", "full name", "الاسم", "اسم", "الاسم الكامل", "المصدر", "اسم المصدر"],
    "title": ["title", "job title", "position", "role", "الصفة", "المنصب", "الوظيفة", "المسمى", "المسمى الوظيفي"],
    "org": ["org", "organization", "organisation", "company", "الجهة", "المؤسسة", "الشركة", "جهة العمل"],
    "field": ["field", "beat", "topic", "area", "المجال", "التخصص", "الاختصاص", "القطاع"],
    "phone": ["phone", "telephone", "tel", "الهاتف", "رقم الهاتف", "تلفون"],
    "mobile": ["mobile", "cell", "الجوال", "الموبايل", "الخلوي", "النقال"],
    "whatsapp": ["whatsapp", "واتساب", "واتس اب", "واتس"],
    "email": ["email", "e-mail", "mail", "البريد", "البريد الالكتروني", "الايميل", "ايميل"],
    "telegram": ["telegram", "تيليغرام", "تلغرام", "تليجرام"],
    "signal": ["signal", "سيغنال", "سيجنال"],
    "reliability": ["reliability", "rating", "الموثوقية", "الثقة", "درجة الموثوقية"],
    "reliability_reason": ["reliability reason", "reason", "سبب الموثوقية", "السبب"],
    "notes": ["notes", "note", "comments", "ملاحظات", "الملاحظات", "ملاحظة"],
}
_LOOK = {normalize_ar(v): k for k, vs in SYN.items() for v in vs}
FIELD_AR = {"name": "الاسم", "title": "الصفة", "org": "الجهة", "field": "المجال", "phone": "الهاتف", "mobile": "الجوال",
            "whatsapp": "واتساب", "email": "البريد", "telegram": "تيليغرام", "signal": "سيغنال", "reliability": "الموثوقية",
            "reliability_reason": "سبب الموثوقية", "notes": "ملاحظات"}
METHOD_KEYS = ("phone", "mobile", "whatsapp", "email", "telegram", "signal")


def _record(cells: dict) -> dict:
    methods = [{"kind": k, "value": cells[k]} for k in METHOD_KEYS if cells.get(k)]
    return {"name": cells.get("name", ""), "title": cells.get("title", ""), "org": cells.get("org", ""),
            "field": cells.get("field", ""), "methods": methods, "reliability": cells.get("reliability") or None,
            "reliability_reason": cells.get("reliability_reason", ""), "notes": cells.get("notes", "")}


def parse_table(raw: bytes, filename: str) -> tuple[list[dict], dict]:
    from marsad.core import tables

    def header_map(header: list) -> dict[int, str]:
        mapping = {i: f for i, h in enumerate(header) if (f := _LOOK.get(normalize_ar(str(h)).replace("_", " ").strip()))}
        if "name" not in mapping.values():
            found = "، ".join(f"«{h}»" for h in header if str(h).strip())[:200]
            raise ContactError("لم نجد عمود الاسم. اجعل أول سطر عناوين الأعمدة وسمِّ عمود الأسماء «الاسم» أو name. "
                               f"الأعمدة التي وجدناها: {found or 'لا شيء'}.")
        return mapping

    try:
        head, _ = tables.head_rows(raw, filename, 1)  # سطر العناوين أولًا: لا تُقرأ 400 ألف صف ثم يُقال «لا عمود اسم»
        if not head:
            raise ContactError("الملف فارغ.")
        header_map(head[0])
        # أكثر من الحد بقليل يكفي ليُقال «يُستورد أول 2000 فقط»؛ أكبر من ذلك بكثير يُرفض دون قراءة الباقي
        table, info = tables.read_table(raw, filename, max_rows=MAX_IMPORT * 10)
    except tables.TableError as e:
        raise ContactError(str(e)) from None
    table = [r for r in table if any(str(c).strip() for c in r)]
    if not table:
        raise ContactError("الملف فارغ.")
    header = table[0]
    mapping = header_map(header)
    rows = []
    for n, r in enumerate(table[1:], start=2):
        cells = {f: str(r[i]).strip() for i, f in mapping.items() if i < len(r) and str(r[i]).strip()}
        rows.append({"line": n, **_record(cells)})
    cols = {FIELD_AR[f]: str(header[i]) for i, f in mapping.items()}
    return rows, {**info, "columns": cols}


def _vunescape(v: str) -> str:
    return v.replace("\\n", "\n").replace("\\N", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def _qp_join(text: str) -> str:
    out: list[str] = []
    joining = False
    for line in text.split("\n"):
        if joining and out:
            out[-1] = out[-1][:-1] + line.lstrip()
        else:
            out.append(line)
        head = out[-1].split(":", 1)[0].upper() if ":" in out[-1] else ""
        joining = ("QUOTED-PRINTABLE" in head or joining) and out[-1].endswith("=")
    return "\n".join(out)


def _qp_decode(val: str, ptxt: str) -> str:
    """قيمة QUOTED-PRINTABLE بترميزها (CHARSET=UTF-8 افتراضيًا، أو windows-1256 وغيره)."""
    import quopri

    m = re.search(r"CHARSET=([\w\-]+)", ptxt)
    charset = (m.group(1) if m else "UTF-8").lower()
    raw = quopri.decodestring(val.encode("latin-1", "ignore"))
    try:
        return raw.decode(charset)
    except (LookupError, UnicodeDecodeError):
        return raw.decode("utf-8", "replace")


def parse_vcard(raw: bytes) -> list[dict]:
    from marsad.monitor.source_import import decode

    text, _enc = decode(raw)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _qp_join(text)  # سطر QUOTED-PRINTABLE ينتهي بـ «=» يكمل في التالي
    text = re.sub(r"\n[ \t]", "", text)  # الأسطر المطوية
    cards, cur, n = [], None, 0
    for line in text.split("\n"):
        n += 1
        up = line.strip().upper()
        if up == "BEGIN:VCARD":
            cur = {"line": n, "name": "", "title": "", "org": "", "field": "", "methods": [], "reliability": None,
                   "reliability_reason": "", "notes": "", "_n": ""}
            continue
        if up == "END:VCARD":
            if cur is not None:
                cur["name"] = cur["name"] or " ".join(p for p in reversed(cur.pop("_n").split(";")[:2]) if p).strip()
                cur.pop("_n", None)
                cards.append(cur)
            cur = None
            continue
        if cur is None or ":" not in line:
            continue
        key, val = line.split(":", 1)
        prop, *params = key.split(";")
        prop = prop.split(".")[-1].upper()
        ptxt = ";".join(params).upper()
        if "QUOTED-PRINTABLE" in ptxt:
            val = _qp_decode(val, ptxt)
        val = _vunescape(val.strip())
        if not val:
            continue
        kind_param = next((x.split("=", 1)[1].lower() for x in params if x.upper().startswith("X-MARSAD=")), "")
        if prop == "FN":
            cur["name"] = val
        elif prop == "N":
            cur["_n"] = val
        elif prop == "TITLE" or prop == "ROLE":
            cur["title"] = cur["title"] or val
        elif prop == "ORG":
            cur["org"] = val.replace(";", " - ").strip(" -")
        elif prop == "TEL":
            val = re.sub(r"^tel:", "", val, flags=re.I)  # TEL;VALUE=uri:tel:+962…
            kind = kind_param if kind_param in METHODS else ("mobile" if "CELL" in ptxt else "phone")
            cur["methods"].append({"kind": kind, "value": val})
        elif prop.startswith("X-MARSAD-") and prop[9:].lower() in METHODS:  # ما لا مكان له في vCard (تيليغرام، إكس…)
            cur["methods"].append({"kind": prop[9:].lower(), "value": val})
        elif prop == "EMAIL":
            cur["methods"].append({"kind": "email", "value": val})
        elif prop == "NOTE":
            cur["notes"] = val
        elif prop == "CATEGORIES":
            cur["field"] = val.split(",")[0]
        elif prop == "ADR":
            cur["methods"].append({"kind": "address", "value": " ".join(p.strip() for p in val.split(";") if p.strip()).strip()})
    if not cards:
        raise ContactError("لم نجد بطاقات اتصال في الملف (vCard). صدّرها من الهاتف أو البريد بصيغة ‎.vcf ثم أعد المحاولة.")
    return cards


def parse(raw: bytes, filename: str) -> tuple[list[dict], dict]:
    name = (filename or "").lower()
    if name.endswith((".vcf", ".vcard")) or raw.lstrip()[:11].upper() == b"BEGIN:VCARD":
        return parse_vcard(raw), {"format": "vCard"}
    return parse_table(raw, filename)


def preview(db: Session, user: User, rows: list[dict], ring=None) -> list[dict]:
    """كل سطر: ما سيُحفظ، أو سبب رفضه، وهل يشبه مصدرًا في دفترك بالاسم نفسه."""
    mine = list(db.scalars(select(Contact).where(Contact.owner_id == user.id)))
    if ring is not None:
        ring.preload([c.id for c in mine])
    existing = {normalize_ar(data_of(c, ring).get("name", "")) for c in mine}
    seen: set[str] = set()
    out = []
    for r in rows[:MAX_IMPORT]:
        row = {"line": r.get("line"), "error": "", "duplicate": ""}
        try:
            d = clean(r)
            row["data"] = d
            key = normalize_ar(d["name"])
            if key in existing:
                row["duplicate"] = "في دفترك مصدر بالاسم نفسه"
            elif key in seen:
                row["duplicate"] = "مكرر في الملف"
            seen.add(key)
        except ContactError as e:
            row["error"], row["data"] = str(e), None
        out.append(row)
    return out


# ---------- التصدير ----------

def vcard(d: dict) -> str:
    def esc(v: str) -> str:
        return str(v or "").replace("\\", "\\\\").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")

    lines = ["BEGIN:VCARD", "VERSION:3.0", f"FN:{esc(d.get('name'))}", f"N:{esc(d.get('name'))};;;;"]
    if d.get("title"):
        lines.append(f"TITLE:{esc(d['title'])}")
    if d.get("org"):
        lines.append(f"ORG:{esc(d['org'])}")
    if d.get("field"):
        lines.append(f"CATEGORIES:{esc(d['field'])}")
    for m in d.get("methods", []):
        if m["kind"] in ("phone", "mobile"):
            lines.append(f"TEL;TYPE={'CELL' if m['kind'] == 'mobile' else 'VOICE'}:{esc(m['value'])}")
        elif m["kind"] in ("whatsapp", "signal"):  # رقم يتصل به الهاتف، ونوعه محفوظ للاستيراد من جديد
            lines.append(f"TEL;TYPE=CELL;X-MARSAD={m['kind']}:{esc(m['value'])}")
        elif m["kind"] == "email":
            lines.append(f"EMAIL:{esc(m['value'])}")
        elif m["kind"] == "address":
            lines.append(f"ADR:;;{esc(m['value'])};;;;")
        elif m["kind"] in METHODS:
            lines.append(f"X-MARSAD-{m['kind'].upper()}:{esc(m['value'])}")
    if d.get("notes"):
        lines.append(f"NOTE:{esc(d['notes'])}")
    lines.append("END:VCARD")
    return "\r\n".join(lines)
