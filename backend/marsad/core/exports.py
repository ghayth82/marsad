"""خدمة التصدير الموحّدة: جدول أو مستند يُخرَج بخمس صيغ يفهمها غير التقني.

- Excel: ورقة من اليمين، عناوين عربية عريضة، عرض أعمدة مناسب، صف العناوين ثابت، والتواريخ تواريخ Excel حقيقية بالتوقيت المحلي.
- CSV: UTF-8 مع BOM (يفتحه Excel بالعربية مباشرة) وعناوين عربية.
- Word: فقرات وجداول من اليمين.
- JSON: للأنظمة الأخرى.
- عرض طباعة: صفحة A4 بخط البرنامج العربي، تُحفظ PDF من نافذة الطباعة (لا مكتبة PDF تدعم العربية دون اتصال).
- نص: للنسخ إلى واتساب أو البريد.

لا شعارات ولا أسماء مؤسسات على أي ملف؛ اسم الجهة فقط إن أضافه المدير في الإعدادات.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from html import escape
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from marsad.core.arabic import count_ar

FORMATS = ("xlsx", "csv", "docx", "json", "print", "text")
MEDIA = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "csv": "text/csv; charset=utf-8",
         "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "json": "application/json",
         "print": "text/html; charset=utf-8", "text": "text/plain; charset=utf-8"}
EXT = {"xlsx": ".xlsx", "csv": ".csv", "docx": ".docx", "json": ".json", "print": ".html", "text": ".txt"}
PRINT_CSP = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; font-src 'self'; img-src 'self' data:"
DOCX_MAX_ROWS = 2000  # جدول Word أطول من هذا يصعب فتحه؛ الجدول كاملًا في Excel
PRINT_MAX_ROWS = 5000
TEXT_MAX_ROWS = 50


class ExportError(ValueError):
    """صيغة لا تناسب هذا المحتوى."""


# ---------- نص آمن في الملفات ----------

# محارف لا يقبلها XML (Excel وWord) ولا معنى لها في جدول: محارف التحكم عدا السطر والجدولة، وأنصاف الأزواج المنفردة
_XML_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")
# أول حرف يجعل Excel أو LibreOffice يقرأ الخانة معادلة (حقن المعادلات)
FORMULA_START = ("=", "+", "-", "@", "\t", "\r", "\uff1d", "\uff0b", "\uff0d", "\uff20")


def xml_safe(s: str) -> str:
    return _XML_BAD.sub("", s) if s else s


def csv_safe(s: str) -> str:
    """نص يبدأ بما قد يُقرأ معادلة يُسبق بفاصلة عليا فيظهر نصًا في Excel."""
    return "'" + s if s and s.startswith(FORMULA_START) else s


def _clean(v: Any):
    """نسخة من المحتوى بلا محارف تحكم في نصوصه (تكسر Excel وWord)."""
    if isinstance(v, str):
        return xml_safe(v)
    if isinstance(v, Table):
        return Table(xml_safe(v.title), [tuple(_clean(x) for x in c) for c in v.columns],
                     [{k: _clean(x) for k, x in r.items()} for r in v.rows], _clean(v.meta))
    if isinstance(v, Doc):
        return Doc(xml_safe(v.title), [tuple(_clean(x) for x in b) for b in v.blocks], _clean(v.meta))
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_clean(x) for x in v]
    if isinstance(v, tuple):
        return tuple(_clean(x) for x in v)
    return v


# ---------- البنية ----------

@dataclass
class Table:
    """جدول: columns = [(المفتاح، العنوان العربي)] أو [(المفتاح، العنوان، النوع)] والنوع url أو text."""

    title: str
    columns: list[tuple]
    rows: list[dict]
    meta: dict = field(default_factory=dict)  # period: (من، إلى)، notice، subtitle، note، count_label (بدل «عدد الصفوف» في الطباعة)
    # widths: {المفتاح: نسبة مئوية من عرض الصفحة} لـWord والطباعة؛ ما لم يُذكر يتقاسم الباقي

    def cols(self) -> list[tuple[str, str, str]]:
        return [(c[0], c[1], c[2] if len(c) > 2 else "") for c in self.columns]


@dataclass
class Doc:
    """مستند: كتل بالترتيب. الكتل:
    ("h", نص) عنوان · ("p", نص) فقرة · ("notice", نص) تنبيه بارز · ("kv", [(عنوان، قيمة)]) · ("stats", [(رقم، وصف)])
    · ("list", [نص أو (نص، رابط)]) · ("table", Table)."""

    title: str
    blocks: list[tuple]
    meta: dict = field(default_factory=dict)

    def tables(self) -> list[Table]:
        return [b[1] for b in self.blocks if b[0] == "table"]


@dataclass
class Ctx:
    tz: ZoneInfo
    org: str = ""
    now: datetime | None = None

    @property
    def generated(self) -> datetime:
        return (self.now or datetime.now(timezone.utc)).astimezone(self.tz)


def context(db) -> Ctx:
    """التوقيت المحلي من جدول التقارير (الافتراضي عمّان)، واسم الجهة إن أضافه المدير."""
    from marsad.reports.core import schedule

    try:
        tz = ZoneInfo(schedule(db)["tz"])
    except Exception:  # noqa: BLE001
        tz = ZoneInfo("Asia/Amman")
    from marsad.core.branding import BRAND, org_display_name

    org = org_display_name(db, fallback="")
    if org == BRAND:
        org = ""  # العلامة تظهر أصلًا في التذييل
    return Ctx(tz=tz, org=org)


# ---------- الوقت بالعربية: يوم/شهر/سنة بالتوقيت المحلي ----------

DAYS_AR = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]


class WallTime(datetime):
    """وقت محلي مقصود كما هو (مثل وقت النشر بتوقيت بلد الموقع): لا يُحوَّل إلى توقيت البرنامج عند العرض."""


def wall(dt: datetime, tz: ZoneInfo) -> WallTime:
    """الوقت بتوقيت المنطقة tz، معلَّمًا كي لا يُحوَّل مرة ثانية في Excel وCSV وWord والطباعة."""
    d = (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(tz)
    return WallTime(d.year, d.month, d.day, d.hour, d.minute, d.second, d.microsecond, tzinfo=d.tzinfo)


def local(dt: datetime, tz: ZoneInfo) -> datetime:
    if isinstance(dt, WallTime):
        return dt
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(tz)


def fmt_date(d: datetime | date | None, tz: ZoneInfo | None = None) -> str:
    if d is None:
        return ""
    if isinstance(d, datetime) and tz:
        d = local(d, tz)
    return f"{d.day}/{d.month}/{d.year}"


def fmt_dt(dt: datetime | None, tz: ZoneInfo) -> str:
    if dt is None:
        return ""
    d = local(dt, tz)
    return f"{d.day}/{d.month}/{d.year} {d:%H:%M}"


def fmt_long(dt: datetime, tz: ZoneInfo) -> str:
    """«الثلاثاء 8/12/2026 الساعة 14:05»."""
    d = local(dt, tz)
    return f"{DAYS_AR[d.weekday()]} {d.day}/{d.month}/{d.year} الساعة {d:%H:%M}"


def _period_text(meta: dict, tz: ZoneInfo) -> str:
    p = meta.get("period")
    if not p:
        return ""
    a, b = p
    if a and b:
        return f"من {fmt_date(a, tz)} إلى {fmt_date(b, tz)}"
    if a:
        return f"منذ {fmt_date(a, tz)}"
    return f"حتى {fmt_date(b, tz)}" if b else ""


def _plain(v: Any, tz: ZoneInfo) -> str:
    """القيمة نصًا (للـCSV والطباعة وWord والنص)."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "نعم" if v else "لا"
    if isinstance(v, datetime):
        return fmt_dt(v, tz)
    if isinstance(v, date):
        return fmt_date(v)
    if isinstance(v, float):
        return f"{v:,.2f}".rstrip("0").rstrip(".") if v != int(v) else f"{int(v):,}"
    if isinstance(v, (list, tuple)):
        return "، ".join(_plain(x, tz) for x in v)
    return str(v)


def _head_lines(obj: Table | Doc, ctx: Ctx) -> list[str]:
    meta = obj.meta
    out = []
    if meta.get("subtitle"):
        out.append(meta["subtitle"])
    if (p := _period_text(meta, ctx.tz)):
        out.append(f"الفترة: {p}")
    if meta.get("filters"):
        out.append(f"التصفية: {meta['filters']}")
    if meta.get("note"):
        out.append(meta["note"])
    out.append(f"أُنشئ في: {fmt_long(ctx.generated, ctx.tz)}")
    if ctx.org:
        out.append(ctx.org)
    return out


# ---------- Excel ----------

_SHEET_BAD = re.compile(r"[\[\]:*?/\\]")


def _sheet_name(title: str, used: set[str]) -> str:
    """اسم ورقة Excel قصير (الحد 31 حرفًا) يُقطع عند كلمة لا في وسطها."""
    base = " ".join(_SHEET_BAD.sub(" ", title).split()).strip("' ") or "ورقة"
    if len(base) > 28:
        cut = base[:28]
        base = (cut[:cut.rfind(" ")] if " " in cut[10:] else cut).strip(" ()-،")
    name, n = base, 1
    while name in used:
        n += 1
        name = f"{base[:25]} {n}"
    used.add(name)
    return name


def _xl_value(v: Any, tz: ZoneInfo):
    if isinstance(v, datetime):
        return local(v, tz).replace(tzinfo=None), "d/m/yyyy hh:mm"
    if isinstance(v, date):
        return v, "d/m/yyyy"
    if isinstance(v, bool):
        return ("نعم" if v else "لا"), None
    if isinstance(v, (int, float)) or v is None:
        return v, None
    if isinstance(v, (list, tuple)):
        return "، ".join(_plain(x, tz) for x in v), None
    s = str(v)
    return (s[:32000] if len(s) > 32000 else s), None


def _put(ws, row: int, column: int, value: Any):
    """خانة Excel: النص يبقى نصًا ولو بدأ بـ= أو + أو - أو @ (لا يُقرأ معادلة)، والأرقام الحقيقية أرقام."""
    c = ws.cell(row=row, column=column)
    if isinstance(value, str):
        c.value = xml_safe(value)
        if c.data_type == "f" or value.startswith(FORMULA_START):
            c.data_type = "s"
            c.quotePrefix = True  # يبقى نصًا ولو عدّله المستخدم في Excel
    else:
        c.value = value
    return c


def _write_table(ws, t: Table, ctx: Ctx, with_head: bool = True) -> None:
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    ws.sheet_view.rightToLeft = True
    cols = t.cols()
    r = 1
    if with_head:
        _put(ws, 1, 1, t.title).font = Font(bold=True, size=14)
        info = " · ".join(_head_lines(t, ctx))
        if t.meta.get("notice"):
            info = f"{t.meta['notice']} · {info}"
        c = _put(ws, 2, 1, info)
        c.font = Font(italic=True, color="555555", bold=bool(t.meta.get("notice")))
        r = 3
    head_fill = PatternFill("solid", fgColor="E6EEF0")
    widths = [len(label) + 2 for _k, label, _t in cols]
    for j, (_k, label, _t) in enumerate(cols, 1):
        c = _put(ws, r, j, label)
        c.font = Font(bold=True)
        c.fill = head_fill
        c.alignment = Alignment(horizontal="right", vertical="center", wrap_text=True)
    for i, row in enumerate(t.rows, r + 1):
        for j, (k, _label, kind) in enumerate(cols, 1):
            val, fmt = _xl_value(row.get(k), ctx.tz)
            c = _put(ws, i, j, val)
            if fmt:
                c.number_format = fmt
                widths[j - 1] = max(widths[j - 1], 17)
            else:
                widths[j - 1] = max(widths[j - 1], min(len(str(val or "")), 60) + 2)
            if kind == "url" and isinstance(val, str) and val.startswith(("http://", "https://")):
                c.hyperlink = val
                c.font = Font(color="0563C1", underline="single")
            if isinstance(val, str) and len(val) > 60:
                c.alignment = Alignment(wrap_text=True, vertical="top", horizontal="right")
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(j)].width = max(8, min(w, 62))
    ws.freeze_panes = ws.cell(row=r + 1, column=1)
    if cols:
        ws.auto_filter.ref = f"A{r}:{get_column_letter(len(cols))}{r + max(len(t.rows), 1)}"
    ws.page_setup.orientation = "landscape" if len(cols) > 5 else "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.print_title_rows = f"{r}:{r}"


BIG_XLSX = 5000  # جدول أكبر يُكتب صفًا صفًا (write_only): ذاكرة أقل بكثير، دون تنسيق الأعمدة التفصيلي


def _xlsx_streamed(t: Table, ctx: Ctx) -> bytes:
    """جدول كبير (عشرات الآلاف من الصفوف): الورقة تُكتب صفًا صفًا إلى ملف مؤقت بدل بنائها كلها في الذاكرة.
    العناوين بخط عريض، والتاريخ بصيغته، والروابط كما هي؛ عرض الأعمدة ثابت معقول."""
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    wb = Workbook(write_only=True)
    ws = wb.create_sheet(_sheet_name(t.meta.get("sheet") or t.title, set()))
    ws.sheet_view.rightToLeft = True
    cols = t.cols()
    for j, (_k, label, kind) in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(j)].width = 17 if kind in ("date", "datetime") else 30
    ws.freeze_panes = "A4"

    def cell(v, **kw):
        c = WriteOnlyCell(ws, value=v)
        for k, x in kw.items():
            setattr(c, k, x)
        return c

    ws.append([cell(t.title, font=Font(bold=True, size=14))])
    info = " · ".join(_head_lines(t, ctx))
    if t.meta.get("notice"):
        info = f"{t.meta['notice']} · {info}"
    ws.append([cell(info, font=Font(italic=True, color="555555"))])
    ws.append([cell(label, font=Font(bold=True)) for _k, label, _t in cols])
    for row in t.rows:
        out = []
        for k, _label, _kind in cols:
            val, fmt = _xl_value(row.get(k), ctx.tz)
            out.append(cell(val, number_format=fmt) if fmt else val)
        ws.append(out)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_xlsx(obj: Table | Doc, ctx: Ctx) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    if isinstance(obj, Table) and len(obj.rows) > BIG_XLSX:
        return _xlsx_streamed(obj, ctx)
    wb = Workbook()
    ws = wb.active
    used: set[str] = set()
    if isinstance(obj, Table):
        ws.title = _sheet_name(obj.meta.get("sheet") or obj.title, used)
        _write_table(ws, obj, ctx)
    else:
        ws.title = _sheet_name("ملخص", used)
        ws.sheet_view.rightToLeft = True
        ws.column_dimensions["A"].width = 34
        ws.column_dimensions["B"].width = 70
        _put(ws, 1, 1, obj.title).font = Font(bold=True, size=14)
        r = 2
        for line in _head_lines(obj, ctx):
            _put(ws, r, 1, line).font = Font(color="555555")
            r += 1
        r += 1
        wrap = Alignment(wrap_text=True, vertical="top", horizontal="right")
        for b in obj.blocks:
            kind = b[0]
            if kind == "h":
                _put(ws, r, 1, b[1]).font = Font(bold=True, size=12)
            elif kind in ("p", "notice"):
                c = _put(ws, r, 1, b[1])
                c.font = Font(bold=kind == "notice")
                ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
                c.alignment = wrap
            elif kind in ("kv", "stats"):
                for x in b[1]:
                    label, val = (x[0], x[1]) if kind == "kv" else (x[1], x[0])
                    _put(ws, r, 1, label).font = Font(bold=True)
                    v, fmt = _xl_value(val, ctx.tz)
                    c = _put(ws, r, 2, v)
                    c.alignment = wrap
                    if fmt:
                        c.number_format = fmt
                    r += 1
                r -= 1
            elif kind == "list":
                for x in b[1] or [("لا شيء", "")]:
                    text, url = (x if isinstance(x, tuple) else (x, ""))
                    c = _put(ws, r, 1, f"• {text}")
                    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
                    c.alignment = wrap
                    if url.startswith(("http://", "https://")):
                        c.hyperlink = url
                    r += 1
                r -= 1
            elif kind == "table":
                sheet = b[1].meta.get("sheet") or b[1].title
                _put(ws, r, 1, f"الجدول في ورقة «{_sheet_name(sheet, set(used))}»").font = Font(color="555555")
                _write_table(wb.create_sheet(_sheet_name(sheet, used)), b[1], ctx)
            r += 1
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------- CSV ----------

def _csv_cell(v: Any, tz: ZoneInfo) -> str:
    s = _plain(v, tz)
    # الرقم الحقيقي (ولو سالبًا) يبقى رقمًا؛ النص الذي قد يُقرأ معادلة يُسبق بفاصلة عليا
    return s if isinstance(v, (int, float, datetime, date)) else csv_safe(s)


def to_csv(obj: Table | Doc, ctx: Ctx) -> bytes:
    tables = [obj] if isinstance(obj, Table) else obj.tables()
    if not tables:
        raise ExportError("لا جدول في هذا المحتوى؛ اختر Word أو PDF.")
    buf = io.StringIO()
    w = csv.writer(buf)
    for n, t in enumerate(tables):
        if n:
            w.writerow([])
            w.writerow([csv_safe(t.title)])
        cols = t.cols()
        w.writerow([csv_safe(label) for _k, label, _t in cols])
        for row in t.rows:
            w.writerow([_csv_cell(row.get(k), ctx.tz) for k, _l, _t in cols])
    return ("﻿" + buf.getvalue()).encode("utf-8")


# ---------- JSON ----------

def _jsonable(v: Any):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, Table):
        return {"title": v.title, "meta": _jsonable(v.meta), "columns": [{"key": k, "label": label} for k, label, _t in v.cols()],
                "rows": [{k: _jsonable(r.get(k)) for k, _l, _t in v.cols()} for r in v.rows]}
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    return v


def to_json(obj: Table | Doc, ctx: Ctx) -> bytes:
    out = _jsonable(obj) if isinstance(obj, Table) else {
        "title": obj.title, "meta": _jsonable(obj.meta),
        "blocks": [{"type": b[0], "value": _jsonable(b[1])} for b in obj.blocks]}
    out["generated_at"] = ctx.generated.isoformat()
    return json.dumps(out, ensure_ascii=False, indent=1).encode("utf-8")


# ---------- Word ----------

def rtl(p):
    """فقرة Word من اليمين إلى اليسار، بكل مقاطعها.

    لا محاذاة صريحة: في فقرة bidi تعني «right» عند Word وLibreOffice نهاية السطر (أي اليسار)، فكان النص يظهر
    ملتصقًا باليسار. دون w:jc تبدأ الفقرة من بدايتها، وهي اليمين في الفقرة العربية، في البرنامجين."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    pPr = p._p.get_or_add_pPr()
    if pPr.find(qn("w:bidi")) is None:
        b = OxmlElement("w:bidi")
        b.set(qn("w:val"), "1")
        pPr.append(b)
    jc = pPr.find(qn("w:jc"))
    if jc is not None:
        pPr.remove(jc)
    for r in p.runs:
        rPr = r._r.get_or_add_rPr()
        if rPr.find(qn("w:rtl")) is None:
            x = OxmlElement("w:rtl")
            x.set(qn("w:val"), "1")
            rPr.append(x)
    return p


def new_docx():
    """مستند Word بخط يدعم العربية، صفحة A4، واتجاه القسم من اليمين."""
    import docx
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt

    d = docx.Document()
    st = d.styles["Normal"]
    st.font.name = "Arial"
    st.font.size = Pt(12)
    st.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:cs"), "Arial")
    for s in d.sections:
        s.page_width, s.page_height = Cm(21), Cm(29.7)
        s.left_margin = s.right_margin = Cm(2)
        s.top_margin = s.bottom_margin = Cm(2)
        bidi = OxmlElement("w:bidi")
        s._sectPr.append(bidi)
    return d


def col_widths(t: Table) -> list[float]:
    """نسب الأعمدة (مجموعها 100): ما في meta["widths"]، والباقي بالتساوي على ما لم يُذكر."""
    cols = t.cols()
    given = {k: float(v) for k, v in (t.meta.get("widths") or {}).items() if any(c[0] == k for c in cols)}
    rest = [c[0] for c in cols if c[0] not in given]
    left = max(0.0, 100.0 - sum(given.values()))
    each = left / len(rest) if rest else 0.0
    w = [given.get(c[0], each) for c in cols]
    total = sum(w) or 1.0
    return [x * 100.0 / total for x in w]


def _docx_table(d, t: Table, ctx: Ctx) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt

    cols = t.cols()
    rows = t.rows[:DOCX_MAX_ROWS]
    tbl = d.add_table(rows=1, cols=len(cols))
    tbl.style = "Table Grid"
    tbl.autofit = False
    tblPr = tbl._tbl.tblPr
    bv = OxmlElement("w:bidiVisual")
    bv.set(qn("w:val"), "1")
    tblPr.append(bv)
    sec = d.sections[-1]
    usable = (sec.page_width - sec.left_margin - sec.right_margin) if sec.page_width else Cm(17)
    widths = [int(usable * p / 100) for p in col_widths(t)]
    lay = OxmlElement("w:tblLayout")
    lay.set(qn("w:type"), "fixed")  # الأعمدة بعرضها لا بأطول كلمة فيها
    tblPr.append(lay)
    for gc, w in zip(tbl._tbl.tblGrid.findall(qn("w:gridCol")), widths):
        gc.set(qn("w:w"), str(int(w / 635)))  # EMU ← twips
    for j, (_k, label, _t) in enumerate(cols):
        p = tbl.rows[0].cells[j].paragraphs[0]
        run = p.add_run(label)
        run.bold = True
        run.font.size = Pt(10)
        rtl(p)
    for row in rows:
        cells = tbl.add_row().cells
        for j, (k, _l, _t) in enumerate(cols):
            p = cells[j].paragraphs[0]
            run = p.add_run(_plain(row.get(k), ctx.tz))
            run.font.size = Pt(10)
            rtl(p)
    for r in tbl.rows:
        for cell, w in zip(r.cells, widths):
            cell.width = w
    if len(t.rows) > len(rows):
        rtl(d.add_paragraph(f"عُرض أول {count_ar(len(rows), 'row')} من أصل {len(t.rows):,}. الجدول كاملًا في ملف Excel."))


def to_docx(obj: Table | Doc, ctx: Ctx) -> bytes:
    from docx.shared import Pt, RGBColor

    d = new_docx()
    rtl(d.add_heading(obj.title, level=1))
    for line in _head_lines(obj, ctx):
        p = rtl(d.add_paragraph(line))
        for r in p.runs:
            r.font.size = Pt(10)
            r.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    if obj.meta.get("notice"):
        p = rtl(d.add_paragraph(obj.meta["notice"]))
        p.runs[0].bold = True
    if isinstance(obj, Table):
        _docx_table(d, obj, ctx)
    else:
        prev = ""
        for b in obj.blocks:
            kind, val = b[0], b[1]
            after_h, prev = prev == "h", kind
            if kind == "h":
                rtl(d.add_heading(val, level=2))
            elif kind == "p":
                rtl(d.add_paragraph(val))
            elif kind == "notice":
                p = rtl(d.add_paragraph(val))
                p.runs[0].bold = True
            elif kind == "kv":
                for label, v in val:
                    p = d.add_paragraph()
                    p.add_run(f"{label}: ").bold = True
                    p.add_run(_plain(v, ctx.tz))
                    rtl(p)
            elif kind == "stats":
                rtl(d.add_paragraph(" · ".join(f"{label}: {_plain(n, ctx.tz)}" for n, label in val)))
            elif kind == "list":
                for x in val or ["لا شيء"]:
                    text, url = (x if isinstance(x, tuple) else (x, ""))
                    rtl(d.add_paragraph(f"{text}" + (f" — {url}" if url.startswith("http") else ""), style="List Bullet"))
            elif kind == "table":
                if not after_h:
                    rtl(d.add_heading(val.title, level=3))
                _docx_table(d, val, ctx)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


# ---------- عرض الطباعة ----------

def _static_dir() -> Path | None:
    from marsad.core.paths import app_home

    for c in (os.environ.get("MARSAD_STATIC_DIR"), Path(__file__).resolve().parents[3] / "frontend" / "dist",
              app_home() / "frontend" / "dist"):
        if c and (Path(c) / "assets").is_dir():
            return Path(c)
    return None


def font_faces() -> str:
    """خط البرنامج العربي من ملفات الواجهة نفسها (/assets)، وإلا خط الجهاز."""
    d = _static_dir()
    out = []
    for family, slug in (("Noto Sans Arabic", "noto-sans-arabic"), ("Noto Naskh Arabic", "noto-naskh-arabic")):
        for weight in (400, 700):
            files = sorted((d / "assets").glob(f"{slug}-arabic-{weight}-normal-*.woff2")) if d else []
            src = f"local('{family}')" + (f", url('/assets/{files[0].name}') format('woff2')" if files else "")
            out.append(f"@font-face{{font-family:'{family}';font-weight:{weight};font-display:swap;src:{src}}}")
    return "".join(out)


PRINT_CSS = """
@page{size:A4;margin:16mm 14mm 18mm}
@page{@bottom-center{content:counter(page) " / " counter(pages);font:10px 'Noto Sans Arabic',sans-serif;color:#777}}
*{box-sizing:border-box}
html{-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{font-family:'Noto Sans Arabic','Noto Naskh Arabic',Tahoma,sans-serif;color:#1d2530;background:#eef1f4;margin:0;line-height:1.75;font-size:13px}
.sheet{background:#fff;max-width:210mm;margin:18px auto;padding:16mm 14mm;box-shadow:0 1px 6px rgba(0,0,0,.12)}
.bar{position:sticky;top:0;background:#1d2530;color:#fff;display:flex;gap:10px;align-items:center;padding:8px 16px;font-size:14px}
.bar button{font:inherit;background:#0f766e;color:#fff;border:0;border-radius:8px;padding:6px 16px;cursor:pointer}
.bar span{opacity:.85}
h1{font-size:22px;margin:0 0 4px;line-height:1.4}
h2{font-size:16px;margin:20px 0 6px;padding-bottom:3px;border-bottom:2px solid #0f766e;break-after:avoid}
h3{font-size:14px;margin:14px 0 4px;break-after:avoid}
.meta{color:#5b6673;font-size:12px;margin:0 0 10px}
.meta div{margin:0}
.notice{border:1px solid #b45309;background:#fff7ed;color:#7c2d12;border-radius:6px;padding:6px 10px;font-weight:700;margin:8px 0}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:8px;margin:8px 0}
.stats div{border:1px solid #d7dde3;border-radius:8px;padding:8px 10px}
.stats b{display:block;font-size:22px;line-height:1.3}
dl{display:grid;grid-template-columns:max-content 1fr;gap:2px 14px;margin:6px 0}
dt{font-weight:700;color:#3b4652}dd{margin:0}
ul{margin:4px 0;padding-inline-start:20px}li{margin:2px 0;break-inside:avoid}
table{border-collapse:collapse;width:100%;margin:6px 0;font-size:11.5px}
table.fixed{table-layout:fixed}
th,td{border:1px solid #cfd6dd;padding:4px 6px;text-align:right;vertical-align:top;overflow-wrap:break-word;word-break:normal;hyphens:none}
td a,td bdi{word-break:break-all}
th{background:#e6eef0;font-weight:700}
thead{display:table-header-group}tr{break-inside:avoid}
tbody tr:nth-child(even) td{background:#f8fafb}
a{color:#0f5f8a;text-decoration:none}
.more{color:#5b6673;font-size:12px}
.foot{margin-top:18px;color:#8a949e;font-size:11px;border-top:1px solid #e1e6ea;padding-top:6px}
@media print{body{background:#fff;font-size:12px}.bar{display:none}.sheet{box-shadow:none;margin:0;padding:0;max-width:none}a{color:inherit}}
"""


def _cell_html(v: Any, kind: str, tz: ZoneInfo) -> str:
    s = _plain(v, tz)
    if kind == "url" and s.startswith(("http://", "https://")):
        short = s if len(s) <= 60 else s[:57] + "…"
        return f'<a href="{escape(s)}" dir="ltr">{escape(short)}</a>'
    return escape(s)


def _table_html(t: Table, ctx: Ctx) -> str:
    cols = t.cols()
    rows = t.rows[:PRINT_MAX_ROWS]
    head = "".join(f"<th>{escape(label)}</th>" for _k, label, _t in cols)
    body = "".join("<tr>" + "".join(f"<td>{_cell_html(r.get(k), kind, ctx.tz)}</td>" for k, _l, kind in cols) + "</tr>" for r in rows)
    if not rows:
        body = f'<tr><td colspan="{len(cols)}">لا صفوف.</td></tr>'
    more = (f'<p class="more">عُرض أول {count_ar(len(rows), "row")} من أصل {len(t.rows):,}. الجدول كاملًا في ملف Excel.</p>'
            if len(t.rows) > len(rows) else "")
    if t.meta.get("widths"):  # أعمدة بعرض محدد: لا تتكسر الكلمات حرفًا حرفًا في عمود ضيق
        group = "".join(f'<col style="width:{w:.1f}%">' for w in col_widths(t))
        return f'<table class="fixed"><colgroup>{group}</colgroup><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>{more}'
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>{more}"


def to_print(obj: Table | Doc, ctx: Ctx, autoprint: bool = False) -> bytes:
    parts = []
    if isinstance(obj, Table):
        parts.append(f'<p class="more">{escape(obj.meta.get("count_label") or "عدد الصفوف")}: {len(obj.rows):,}</p>' if obj.rows else "")
        parts.append(_table_html(obj, ctx))
    else:
        prev = ""
        for b in obj.blocks:
            kind, val = b[0], b[1]
            after_h, prev = prev == "h", kind
            if kind == "h":
                parts.append(f"<h2>{escape(val)}</h2>")
            elif kind == "p":
                parts.append(f"<p>{escape(val)}</p>")
            elif kind == "notice":
                parts.append(f'<div class="notice">{escape(val)}</div>')
            elif kind == "kv":
                parts.append("<dl>" + "".join(f"<dt>{escape(k)}</dt><dd>{escape(_plain(v, ctx.tz))}</dd>" for k, v in val) + "</dl>")
            elif kind == "stats":
                parts.append('<div class="stats">' + "".join(f"<div><b>{escape(_plain(n, ctx.tz))}</b>{escape(label)}</div>" for n, label in val) + "</div>")
            elif kind == "list":
                lis = []
                for x in val:
                    text, url = (x if isinstance(x, tuple) else (x, ""))
                    lis.append(f'<li><a href="{escape(url)}">{escape(text)}</a></li>' if url.startswith("http") else f"<li>{escape(text)}</li>")
                parts.append("<ul>" + ("".join(lis) or "<li>لا شيء</li>") + "</ul>")
            elif kind == "table":
                parts.append(("" if after_h else f"<h3>{escape(val.title)}</h3>") + _table_html(val, ctx))
    meta = "".join(f"<div>{escape(x)}</div>" for x in _head_lines(obj, ctx))
    notice = f'<div class="notice">{escape(obj.meta["notice"])}</div>' if obj.meta.get("notice") else ""
    auto = ("<script>window.addEventListener('load',function(){(document.fonts?document.fonts.ready:Promise.resolve())"
            ".then(function(){setTimeout(function(){window.print()},150)})})</script>") if autoprint else ""
    html = f"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(obj.title)}</title><style>{font_faces()}{PRINT_CSS}</style></head><body>
<div class="bar"><button type="button" onclick="window.print()">اطبع أو احفظ PDF</button><span>اختر «حفظ بتنسيق PDF» في نافذة الطباعة لحفظه ملفًا.</span></div>
<main class="sheet"><h1>{escape(obj.title)}</h1><div class="meta">{meta}</div>{notice}{''.join(parts)}
<div class="foot">مرصد التحقق · {escape(fmt_long(ctx.generated, ctx.tz))}</div></main>{auto}</body></html>"""
    return html.encode("utf-8")


# ---------- نص للنسخ (واتساب، بريد) ----------

def to_text(obj: Table | Doc, ctx: Ctx) -> bytes:
    lines = [f"*{obj.title}*"]
    if (p := _period_text(obj.meta, ctx.tz)):
        lines.append(p)
    if obj.meta.get("notice"):
        lines.append(f"⚠️ {obj.meta['notice']}")

    def table_lines(t: Table) -> list[str]:
        cols = t.cols()
        out = []
        for r in t.rows[:TEXT_MAX_ROWS]:
            vals = [(label, _plain(r.get(k), ctx.tz)) for k, label, _t in cols]
            vals = [(label, v) for label, v in vals if v]
            if vals:
                out.append("• " + vals[0][1] + "".join(f" · {label}: {v}" for label, v in vals[1:4]))
        if len(t.rows) > TEXT_MAX_ROWS:
            out.append(f"… وبقية الصفوف ({len(t.rows) - TEXT_MAX_ROWS:,}) في ملف Excel.")
        return out or ["لا صفوف."]

    if isinstance(obj, Table):
        lines += table_lines(obj)
    else:
        prev = ""
        for b in obj.blocks:
            kind, val = b[0], b[1]
            after_h, prev = prev == "h", kind
            if kind == "h":
                lines += ["", f"*{val}*"]
            elif kind in ("p", "notice"):
                lines.append(val)
            elif kind == "kv":
                lines += [f"{k}: {_plain(v, ctx.tz)}" for k, v in val]
            elif kind == "stats":
                lines.append(" · ".join(f"{label}: {_plain(n, ctx.tz)}" for n, label in val))
            elif kind == "list":
                lines += [f"• {x[0] if isinstance(x, tuple) else x}" for x in val] or ["لا شيء"]
            elif kind == "table":
                lines += ([] if after_h else ["", f"*{val.title}*"]) + table_lines(val)  # العنوان مرة واحدة
    lines += ["", f"مرصد التحقق · {fmt_long(ctx.generated, ctx.tz)}"]
    return "\n".join(lines).encode("utf-8")


RENDER = {"xlsx": to_xlsx, "csv": to_csv, "docx": to_docx, "json": to_json, "text": to_text}


def render(obj: Table | Doc, fmt: str, ctx: Ctx, autoprint: bool = False) -> bytes:
    obj = _clean(obj)
    if fmt == "print":
        return to_print(obj, ctx, autoprint)
    if fmt not in RENDER:
        raise ExportError("صيغة غير معروفة")
    return RENDER[fmt](obj, ctx)


def file_name(label: str, title: str, fmt: str, ctx: Ctx, raw: bytes | None = None) -> str:
    """«تصدير - الادعاءات - ab12cd34 - 2026-12-08.xlsx» بتاريخ اليوم المحلي وخانات من بصمة المحتوى إن أُعطي."""
    import hashlib

    from marsad.core import naming

    sha = hashlib.sha256(raw).hexdigest() if raw is not None else ""
    return naming.file_name(label, title, sha, ctx.generated, EXT[fmt])


def respond(obj: Table | Doc, fmt: str, ctx: Ctx, *, key: str, label: str, title: str | None = None,
            folders: tuple[str, ...] = (), save: bool = True, autoprint: bool = False):
    """الاستجابة جاهزة: تنزيل باسم عربي ونسخة في مجلد الوظيفة، أو صفحة طباعة، أو نص للنسخ."""
    from fastapi.responses import HTMLResponse, PlainTextResponse, Response

    from marsad.core import naming

    try:
        raw = render(obj, fmt, ctx, autoprint)
    except ExportError as e:
        from fastapi import HTTPException

        raise HTTPException(422, str(e)) from None
    name = file_name(label, title or obj.title, fmt, ctx, raw)
    if fmt == "text":
        return PlainTextResponse(raw.decode("utf-8"))
    if fmt == "print":  # عرض للطباعة لا تصدير: لا تُحفظ منه نسخة
        return HTMLResponse(raw.decode("utf-8"), headers={"Content-Security-Policy": PRINT_CSP})
    headers = naming.export(key, name, raw, *folders) if save else naming.attachment(name)
    return Response(raw, media_type=MEDIA[fmt], headers=headers)
