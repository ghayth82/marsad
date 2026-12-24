"""قراءة قوائم المصادر كما يرسلها الناس: CSV بأي ترميز وفاصل، ملف Excel، أو قائمة روابط بلا عناوين.

- الترميز: UTF-8 (مع BOM أو دونه)، UTF-16 (حفظ Excel «نص يونيكود»)، cp1256 (ويندوز العربي القديم).
- الفاصل: فاصلة أو فاصلة منقوطة أو Tab (يُكتشف بـ csv.Sniffer).
- العناوين بالعربية أو الإنجليزية: «الجهة/الموقع/الاسم» ← outlet، «الرابط/url/link» ← url…
- ملف بلا عمود روابط يُرفض برسالة واضحة، لا «أُضيف 0» صامتة.
"""

from __future__ import annotations

import re

from marsad.monitor.discover import canonical_url, clean_url, guess_kind, looks_like_url, outlet_name_from_host
from marsad.text import normalize_ar


from marsad.core import tables
from marsad.core.tables import BAD_EXCEL, DELIMS_AR, NOT_TABLE, TableError  # noqa: F401 — للتوافق
from marsad.core.tables import _binary, _garbled  # noqa: F401
from marsad.core.tables import cell as _cell
from marsad.core.tables import decode  # noqa: F401

ImportProblem = TableError  # قارئ الجداول الموحَّد (core/tables.py) يرفع TableError؛ الاسم القديم باقٍ للتوافق
IMPORT_ROWS = 20_000  # أكثر من هذا في قائمة مصادر واحدة يُرفض برسالة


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


def read_table(raw: bytes, filename: str = "", max_rows: int | None = IMPORT_ROWS) -> tuple[list[list[str]], dict]:
    """الجدول خامًا (صفوف من خلايا) ومعلومات القراءة، عبر القارئ الموحَّد."""
    return tables.read_table(raw, filename, max_rows)


def read_text_table(text: str, enc: str = "", max_rows: int | None = IMPORT_ROWS) -> tuple[list[list[str]], dict]:
    return tables.read_text_table(text, enc, max_rows)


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
