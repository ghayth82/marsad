"""قراءة قوائم المصادر كما يرسلها الناس: CSV بأي ترميز وفاصل، ملف Excel، أو قائمة روابط بلا عناوين.

- الترميز: UTF-8 (مع BOM أو دونه)، UTF-16 (حفظ Excel «نص يونيكود»)، cp1256 (ويندوز العربي القديم).
- الفاصل: فاصلة أو فاصلة منقوطة أو Tab (يُكتشف بـ csv.Sniffer).
- العناوين بالعربية أو الإنجليزية: «الجهة/الموقع/الاسم» ← outlet، «الرابط/url/link» ← url…
- ملف بلا عمود روابط يُرفض برسالة واضحة، لا «أُضيف 0» صامتة.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile

from marsad.monitor.discover import canonical_url, clean_url, guess_kind, looks_like_url, outlet_name_from_host
from marsad.text import normalize_ar


class ImportProblem(ValueError):
    pass


BAD_EXCEL = "الملف تالف أو ليس ملف Excel صحيحًا. افتحه في Excel واحفظه من جديد (‎.xlsx أو CSV) ثم أعد المحاولة."
NOT_TABLE = ("هذا الملف ليس جدولًا نصيًا (CSV) ولا ملف Excel؛ يبدو ملفًا من نوع آخر. "
             "احفظ القائمة من Excel بصيغة CSV أو ‎.xlsx، أو الصق الروابط مباشرة.")
_CTRL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _cell(v) -> str:
    """خلية نظيفة: دون محارف التحكم، ودون الفاصلة العليا التي نضعها أمام ما قد يُقرأ معادلة عند التصدير."""
    t = _CTRL.sub("", "" if v is None else str(v)).strip()
    if len(t) > 1 and t[0] == "'" and t[1] in "=+-@":
        t = t[1:]
    return t


# عنوان العمود (بعد التوحيد) ← الحقل
SYNONYMS: dict[str, list[str]] = {
    "outlet": ["outlet", "name", "site", "source name", "outlet name", "الجهة", "الجهه", "الموقع", "الاسم", "اسم الجهة",
               "اسم الموقع", "المصدر", "الوسيلة", "الوسيله", "اسم المصدر", "الصحيفة", "الصحيفه", "القناة", "القناه"],
    "url": ["url", "link", "links", "website", "web", "address", "href", "الرابط", "رابط", "الروابط", "العنوان", "رابط الموقع",
            "الموقع الالكتروني", "الموقع الإلكتروني", "عنوان الموقع", "اللينك", "لينك"],
    "kind": ["kind", "type", "source kind", "النوع", "نوع المصدر", "طريقة القراءة"],
    "tags": ["tags", "tag", "labels", "الوسوم", "وسوم", "الوسم", "تصنيف", "التصنيف", "التصنيفات"],
    "country": ["country", "البلد", "الدولة", "الدوله", "بلد"],
    "outlet_kind": ["outlet_kind", "outlet kind", "نوع الجهة", "نوع الجهه", "الفئة", "الفئه"],
    "title": ["title", "عنوان المصدر"],
    "read_url": ["read_url", "feed", "rss", "رابط الخلاصة", "الخلاصة"],
    "check_minutes": ["check_minutes", "minutes", "التواتر", "كل كم دقيقة"],
    "active": ["active"],
}
_LOOKUP = {normalize_ar(v): k for k, vs in SYNONYMS.items() for v in vs}
FIELD_AR = {"outlet": "الجهة", "url": "الرابط", "kind": "النوع", "tags": "الوسوم", "country": "البلد",
            "outlet_kind": "نوع الجهة", "title": "العنوان", "read_url": "رابط الخلاصة", "check_minutes": "التواتر", "active": "مفعّل"}
# قيم «النوع» بالعربية ← نوع المصدر
KIND_VALUES = {"rss": "rss", "خلاصه": "rss", "خلاصه rss": "rss", "sitemap": "sitemap", "خريطه الموقع": "sitemap",
               "page": "page", "صفحه": "page", "موقع": "page", "موقع اخباري": "page", "الصفحه العامه": "page",
               "telegram": "telegram", "تيليغرام": "telegram", "تلغرام": "telegram", "قناه تيليغرام": "telegram",
               "youtube": "youtube", "يوتيوب": "youtube", "قناه يوتيوب": "youtube", "gdelt": "gdelt",
               "social": "social", "منصه تواصل": "social"}


def decode(raw: bytes) -> tuple[str, str]:
    """(النص، اسم الترميز بالعربية)."""
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", errors="replace"), "UTF-8"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace"), "UTF-16 (نص يونيكود من Excel)"
    head = raw[:4000]
    if len(head) >= 4:  # UTF-16 دون BOM: البايت العالي لكل حرف 0 (لاتيني) أو 6 (عربي)
        odd, even = head[1::2], head[0::2]
        hi = lambda b: sum(x in (0, 6) for x in b) / max(1, len(b))  # noqa: E731
        if hi(odd) > 0.85 and hi(even) < 0.5:
            return raw.decode("utf-16-le", errors="replace"), "UTF-16 (نص يونيكود من Excel)"
        if hi(even) > 0.85 and hi(odd) < 0.5:
            return raw.decode("utf-16-be", errors="replace"), "UTF-16 (نص يونيكود من Excel)"
    try:
        return raw.decode("utf-8"), "UTF-8"
    except UnicodeDecodeError:
        return raw.decode("cp1256", errors="replace"), "Windows-1256 (عربي ويندوز)"


def _xlsx_rows(raw: bytes) -> list[list[str]]:
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception:  # noqa: BLE001 — ملف تالف بأي شكل (zip مكسور، XML ناقص، ليس Excel)
        raise ImportProblem(BAD_EXCEL) from None
    out: list[list[str]] = []
    try:
        sheets = list(wb.worksheets)
    except Exception:  # noqa: BLE001
        raise ImportProblem(BAD_EXCEL) from None
    for ws in sheets:  # أول ورقة فيها بيانات
        try:
            rows = [[_cell(v) for v in r] for r in ws.iter_rows(values_only=True)]
        except ImportProblem:
            raise
        except Exception:  # noqa: BLE001
            raise ImportProblem(BAD_EXCEL) from None
        rows = [r for r in rows if any(r)]
        if rows:
            out = rows
            break
    wb.close()
    return out


DELIMS_AR = {",": "فاصلة", ";": "فاصلة منقوطة", "\t": "Tab", "|": "خط عمودي", "": "سطر لكل رابط"}


def read_table(raw: bytes, filename: str = "") -> tuple[list[list[str]], dict]:
    """الجدول خامًا (صفوف من خلايا) ومعلومات القراءة."""
    name = (filename or "").lower()
    if raw[:2] == b"PK" or name.endswith((".xlsx", ".xlsm")):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                if not any(n.startswith("xl/") for n in z.namelist()):
                    raise ImportProblem("هذا ملف مضغوط أو مستند Word، لا جدول. احفظ القائمة من Excel أو كملف CSV.")
            return _xlsx_rows(raw), {"format": "Excel", "encoding": "", "delimiter": ""}
        except zipfile.BadZipFile:
            raise ImportProblem(BAD_EXCEL) from None
    if raw[:4] == b"\xd0\xcf\x11\xe0":
        raise ImportProblem("هذا ملف Excel قديم (‎.xls). افتحه في Excel واحفظه بصيغة ‎.xlsx أو CSV، ثم أعد المحاولة.")
    if raw[:4] == b"%PDF":
        raise ImportProblem("هذا ملف PDF، لا جدول. انسخ الروابط منه والصقها هنا، أو احفظ القائمة من Excel.")
    text, enc = decode(raw)
    if (not enc.startswith("UTF-16") and _binary(raw)) or _garbled(text):
        raise ImportProblem(NOT_TABLE)
    return read_text_table(text, enc)


def _binary(raw: bytes) -> bool:
    """ملف ثنائي (صورة، برنامج، ملف مضغوط بامتداد ‎.csv): بايتات صفرية دون أن يكون UTF-16."""
    head = raw[:4000]
    if not head or raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return False
    zeros = head.count(0)
    # يُستدعى لما ليس UTF-16 (ذاك فيه أصفار منتظمة)؛ صفر عابر في نص لا يجعله ثنائيًا
    return zeros > max(4, len(head) * 0.01)


def _garbled(text: str) -> bool:
    """نص فكّه الترميز لكنه رموز بلا معنى: محارف تحكم أو بدائل (�) كثيرة."""
    head = text[:4000]
    if not head:
        return False
    bad = sum(1 for ch in head if ch == "\ufffd" or (ord(ch) < 32 and ch not in "\t\n\r"))
    return bad > max(3, len(head) * 0.02)


def read_text_table(text: str, enc: str = "") -> tuple[list[list[str]], dict]:
    text = _CTRL.sub("", text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n"))
    lines = [ln for ln in text.split("\n") if ln.strip()]
    if not lines:
        raise ImportProblem("الملف فارغ.")
    sample = "\n".join(lines[:30])
    delim = ""
    try:
        delim = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        counts = {d: sample.count(d) for d in (",", ";", "\t", "|")}
        best = max(counts, key=counts.get)
        delim = best if counts[best] else ""
    if delim and all(looks_like_url(ln.strip()) for ln in lines[:20]) and not any(delim in ln for ln in lines[:20] if delim != ","):
        delim = ""  # قائمة روابط فقط: الفاصلة داخل الرابط ليست فاصل أعمدة
    if delim:
        csv.field_size_limit(max(csv.field_size_limit(), 8 * 1024 * 1024))  # خلية طويلة (ملاحظات) حتى 8 ميغابايت
        try:
            rows = [[_cell(c) for c in r] for r in csv.reader(io.StringIO("\n".join(lines)), delimiter=delim)]
        except csv.Error:
            raise ImportProblem("تعذّرت قراءة الملف جدولًا: فيه خلية طويلة جدًا أو علامات اقتباس غير مغلقة. "
                                "افتحه في Excel واحفظه من جديد بصيغة CSV أو xlsx.") from None
    else:
        rows = [[_cell(ln)] for ln in lines]
    return rows, {"format": "CSV" if delim else "نص", "encoding": enc, "delimiter": DELIMS_AR.get(delim, delim)}


def _field(header: str) -> str | None:
    h = normalize_ar(header).replace("_", " ").strip()
    return _LOOKUP.get(h) or _LOOKUP.get(h.replace(" ", "_")) or (header.strip().lower() if header.strip().lower() in FIELD_AR else None)


def to_records(table: list[list[str]]) -> tuple[list[dict], dict]:
    """صفوف ← سجلات {outlet، url، kind، tags، …} مع خريطة الأعمدة. يرفع ImportProblem إن لم يوجد عمود روابط."""
    table = [r for r in table if any(c.strip() for c in r)]
    if not table:
        raise ImportProblem("الملف فارغ.")
    table = [[_cell(c) for c in r] for r in table]
    header = table[0]
    mapping = {i: f for i, h in enumerate(header) if (f := _field(h))}
    has_header = bool(mapping)
    body = table[1:] if has_header else table
    if has_header and not body:
        raise ImportProblem("الملف لا يحتوي صفوفًا: فيه سطر العناوين فقط. أضف الروابط تحت العناوين ثم أعد المحاولة.")
    if "url" not in mapping.values():
        # لا عنوان للروابط: نبحث عن العمود الذي معظم خلاياه روابط (قائمة روابط بلا عناوين)
        width = max(len(r) for r in table)
        best, score = None, 0.0
        for i in range(width):
            cells = [r[i] for r in body if i < len(r) and r[i].strip()]
            s = sum(looks_like_url(c) for c in cells) / len(cells) if cells else 0
            if s > score:
                best, score = i, s
        if best is None or score < 0.5:
            names = "، ".join(f"«{h}»" for h in header if h.strip())[:200]
            raise ImportProblem("لم نجد في الملف عمودًا للروابط. اجعل أول سطر عناوين الأعمدة، وسمِّ عمود الروابط «الرابط» "
                                f"أو url، أو أرسل قائمة فيها رابط واحد في كل سطر. الأعمدة التي وجدناها: {names or 'لا شيء'}.")
        if has_header and looks_like_url(header[best]):
            body, has_header = table, False  # السطر الأول نفسه بيانات
        mapping = {**{k: v for k, v in mapping.items() if v != "url"}, best: "url"}
        if not has_header:
            # بلا عناوين: العمود النصي الذي يسبق الرابط أو يليه هو اسم الجهة
            for i in range(max(len(r) for r in table)):
                if i != best and i not in mapping:
                    mapping[i] = "outlet"
                    break
    recs = []
    for n, r in enumerate(body, start=2 if has_header else 1):
        rec: dict = {"line": n}
        for i, f in mapping.items():
            if i < len(r) and r[i].strip() and f not in rec:
                rec[f] = r[i].strip()
        if rec.get("url") or rec.get("outlet"):
            recs.append(rec)
    cols = {FIELD_AR.get(f, f): (header[i] if has_header and i < len(header) else f"العمود {i + 1}") for i, f in mapping.items()}
    return recs, {"has_header": has_header, "columns": cols}


def kind_value(v: str) -> str | None:
    return KIND_VALUES.get(normalize_ar(v or "")) if v else None


def tags_value(v) -> list[str]:
    if isinstance(v, list):
        return [str(t).strip() for t in v if str(t).strip()]
    return [t.strip() for t in re.split(r"[|،,;؛]", str(v or "")) if t.strip()]


def preview(recs: list[dict], existing: set[str]) -> list[dict]:
    """كل سطر: الجهة، الرابط كما سيُحفظ، النوع المتوقع، هل هو مكرر، وسبب الخطأ إن وُجد."""
    seen: dict[str, int] = {}
    out = []
    for r in recs:
        raw = r.get("url", "")
        row = {"line": r["line"], "input": raw, "outlet": r.get("outlet", ""), "url": "", "kind": "", "kind_label": "",
               "tags": tags_value(r.get("tags")), "country": r.get("country", ""), "duplicate": "", "error": ""}
        if not raw:
            row["error"] = "لا رابط في هذا السطر"
            out.append(row)
            continue
        try:
            url = clean_url(raw)
        except ValueError as e:
            row["error"] = str(e) if "رابط" in str(e) else f"الرابط غير صحيح: {e}"
            out.append(row)
            continue
        g = guess_kind(url)
        row["url"], row["kind_label"] = url, g["label"]
        given = kind_value(r.get("kind", "")) or (r.get("kind") if r.get("kind") in KIND_VALUES.values() else "")
        row["kind"] = given or g["kind"]
        row["kind_given"] = bool(given)  # نوع كتبه المستخدم في الملف؛ وإلا يُكتشف عند الإضافة (RSS قبل الصفحة)
        row["outlet"] = row["outlet"] or outlet_name_from_host(url)
        c = canonical_url(url)
        if c in existing:
            row["duplicate"] = "مضاف مسبقًا"
        elif c in seen:
            row["duplicate"] = f"مكرر في الملف (السطر {seen[c]})"
        else:
            seen[c] = r["line"]
        out.append(row)
    return out
