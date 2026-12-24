"""قارئ الجداول الموحَّد لكل استيراد في البرنامج (المصادر، جهات الاتصال، الأرقام الرسمية، قوائم العقوبات).

يقبل الملف كما يرسله الناس: CSV بأي ترميز (UTF-8 مع BOM أو دونه، UTF-16 «نص يونيكود» من Excel، cp1256) وأي فاصل
(فاصلة، فاصلة منقوطة، Tab، خط عمودي)، أو Excel ‎.xlsx. ما ليس جدولًا (صورة، PDF، ملف تالف، Excel قديم، نص مشوّه)
يُرفض برسالة عربية تقول ما الخطوة التالية (TableError)، لا خطأ داخلي 500.

- read_table: الجدول كله في الذاكرة، بحد للصفوف (max_rows) يُرفض بعده برسالة، فلا يقرأ 400 ألف صف ثم يقول «لا عمود».
- head_rows: أول صفوف فقط (للتحقق من سطر العناوين قبل قراءة الملف كله).
- iter_file: قراءة متدفقة من ملف على القرص لقوائم ضخمة (قوائم العقوبات حتى 200 ميغابايت) دون تحميلها كلها.
- map_header: عناوين الأعمدة بالعربية أو الإنجليزية ← أسماء الحقول.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections.abc import Iterator
from pathlib import Path

from marsad.text import normalize_ar


class TableError(ValueError):
    pass


BAD_EXCEL = "الملف تالف أو ليس ملف Excel صحيحًا. افتحه في Excel واحفظه من جديد (‎.xlsx أو CSV) ثم أعد المحاولة."
NOT_TABLE = ("هذا الملف ليس جدولًا نصيًا (CSV) ولا ملف Excel؛ يبدو ملفًا من نوع آخر. "
             "احفظ القائمة من Excel بصيغة CSV أو ‎.xlsx، أو الصق الروابط مباشرة.")
OLD_EXCEL = "هذا ملف Excel قديم (‎.xls). افتحه في Excel واحفظه بصيغة ‎.xlsx أو CSV، ثم أعد المحاولة."
PDF = "هذا ملف PDF، لا جدول. انسخ ما فيه إلى Excel واحفظه بصيغة ‎.xlsx أو CSV."
NOT_XLSX_ZIP = "هذا ملف مضغوط أو مستند Word، لا جدول. احفظ القائمة من Excel أو كملف CSV."
BAD_CSV = ("تعذّرت قراءة الملف جدولًا: فيه خلية طويلة جدًا أو علامات اقتباس غير مغلقة. "
           "افتحه في Excel واحفظه من جديد بصيغة CSV أو xlsx.")
_CTRL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
DELIMS_AR = {",": "فاصلة", ";": "فاصلة منقوطة", "\t": "Tab", "|": "خط عمودي", "": "سطر لكل رابط"}
CELL_MAX = 8 * 1024 * 1024


def too_many(limit: int) -> TableError:
    return TableError(f"الملف فيه أكثر من {limit:,} صف، وهذا أكبر مما يُستورد مرة واحدة. قسّمه إلى ملفات أصغر ثم أعد المحاولة.")


def cell(v) -> str:
    """خلية نظيفة: دون محارف التحكم، ودون الفاصلة العليا التي نضعها أمام ما قد يُقرأ معادلة عند التصدير."""
    t = _CTRL.sub("", "" if v is None else str(v)).strip()
    if len(t) > 1 and t[0] == "'" and t[1] in "=+-@":
        t = t[1:]
    return t


def decode(raw: bytes) -> tuple[str, str]:
    """(النص، اسم الترميز بالعربية)."""
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", errors="replace"), "UTF-8"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace"), "UTF-16 (نص يونيكود من Excel)"
    enc = _utf16_guess(raw[:4000])
    if enc:
        return raw.decode(enc, errors="replace"), "UTF-16 (نص يونيكود من Excel)"
    try:
        return raw.decode("utf-8"), "UTF-8"
    except UnicodeDecodeError:
        return raw.decode("cp1256", errors="replace"), "Windows-1256 (عربي ويندوز)"


def _utf16_guess(head: bytes) -> str | None:
    """UTF-16 دون BOM: البايت العالي لكل حرف 0 (لاتيني) أو 6 (عربي)."""
    if len(head) < 4:
        return None
    odd, even = head[1::2], head[0::2]

    def hi(b: bytes) -> float:
        return sum(x in (0, 6) for x in b) / max(1, len(b))

    if hi(odd) > 0.85 and hi(even) < 0.5:
        return "utf-16-le"
    if hi(even) > 0.85 and hi(odd) < 0.5:
        return "utf-16-be"
    return None


def _binary(raw: bytes) -> bool:
    """ملف ثنائي (صورة، برنامج، ملف مضغوط بامتداد ‎.csv): بايتات صفرية دون أن يكون UTF-16."""
    head = raw[:4000]
    if not head or raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return False
    return head.count(0) > max(4, len(head) * 0.01)


def _garbled(text: str) -> bool:
    """نص فكّه الترميز لكنه رموز بلا معنى: محارف تحكم أو بدائل (�) كثيرة."""
    head = text[:4000]
    if not head:
        return False
    bad = sum(1 for ch in head if ch == "\ufffd" or (ord(ch) < 32 and ch not in "\t\n\r"))
    return bad > max(3, len(head) * 0.02)


_IMAGE_MAGIC = (b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"RIFF", b"\x1f\x8b", b"7z\xbc\xaf", b"Rar!")


def _kind(raw: bytes, filename: str) -> str:
    """xlsx | xls | pdf | binary | text."""
    name = (filename or "").lower()
    if raw[:2] == b"PK" or name.endswith((".xlsx", ".xlsm")):
        return "xlsx"
    if raw[:4] == b"\xd0\xcf\x11\xe0":
        return "xls"
    if raw[:4] == b"%PDF":
        return "pdf"
    if raw.startswith(_IMAGE_MAGIC) and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "binary"
    return "text"


def _check_kind(raw: bytes, filename: str) -> str:
    k = _kind(raw, filename)
    if k == "xls":
        raise TableError(OLD_EXCEL)
    if k == "pdf":
        raise TableError(PDF)
    if k == "binary":
        raise TableError(NOT_TABLE)
    return k


def _open_xlsx(src):
    from openpyxl import load_workbook

    try:
        if isinstance(src, (bytes, bytearray)):
            with zipfile.ZipFile(io.BytesIO(src)) as z:
                if not any(n.startswith("xl/") for n in z.namelist()):
                    raise TableError(NOT_XLSX_ZIP)
            return load_workbook(io.BytesIO(src), read_only=True, data_only=True)
        with zipfile.ZipFile(src) as z:
            if not any(n.startswith("xl/") for n in z.namelist()):
                raise TableError(NOT_XLSX_ZIP)
        return load_workbook(src, read_only=True, data_only=True)
    except TableError:
        raise
    except Exception:  # noqa: BLE001 — zip مكسور، XML ناقص، ليس Excel
        raise TableError(BAD_EXCEL) from None


def _xlsx_iter(src) -> Iterator[list[str]]:
    """صفوف أول ورقة فيها بيانات، صفًا صفًا (read_only: لا يُحمَّل الملف كله)."""
    wb = _open_xlsx(src)
    try:
        try:
            sheets = list(wb.worksheets)
        except Exception:  # noqa: BLE001
            raise TableError(BAD_EXCEL) from None
        for ws in sheets:
            got = False
            try:
                for r in ws.iter_rows(values_only=True):
                    row = [cell(v) for v in r]
                    if any(row):
                        got = True
                        yield row
            except TableError:
                raise
            except Exception:  # noqa: BLE001
                raise TableError(BAD_EXCEL) from None
            if got:
                return
    finally:
        try:
            wb.close()
        except Exception:  # noqa: BLE001
            pass


def _sniff_delim(lines: list[str]) -> str:
    from marsad.monitor.discover import looks_like_url

    sample = "\n".join(lines[:30])
    try:
        delim = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        counts = {d: sample.count(d) for d in (",", ";", "\t", "|")}
        best = max(counts, key=lambda k: counts[k])
        delim = best if counts[best] else ""
    if delim and all(looks_like_url(ln.strip()) for ln in lines[:20]) and not any(delim in ln for ln in lines[:20] if delim != ","):
        delim = ""  # قائمة روابط فقط: الفاصلة داخل الرابط ليست فاصل أعمدة
    return delim


def _text_rows(lines: Iterator[str], first: list[str], delim: str) -> Iterator[list[str]]:
    import itertools

    csv.field_size_limit(max(csv.field_size_limit(), CELL_MAX))
    src = itertools.chain(first, lines)
    if not delim:
        for ln in src:
            if ln.strip():
                yield [cell(ln)]
        return
    try:
        for r in csv.reader((ln for ln in src if ln.strip()), delimiter=delim):
            yield [cell(c) for c in r]
    except csv.Error:
        raise TableError(BAD_CSV) from None


def read_text_table(text: str, enc: str = "", max_rows: int | None = None) -> tuple[list[list[str]], dict]:
    text = _CTRL.sub("", text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n"))
    lines = [ln for ln in text.split("\n") if ln.strip()]
    if not lines:
        raise TableError("الملف فارغ.")
    if max_rows is not None and len(lines) > max_rows + 1:
        raise too_many(max_rows)
    delim = _sniff_delim(lines)
    rows = list(_text_rows(iter(()), lines, delim))
    return rows, {"format": "CSV" if delim else "نص", "encoding": enc, "delimiter": DELIMS_AR.get(delim, delim)}


def read_table(raw: bytes, filename: str = "", max_rows: int | None = None) -> tuple[list[list[str]], dict]:
    """الجدول خامًا (صفوف من خلايا) ومعلومات القراءة. max_rows: أكثر منه يُرفض برسالة (دون قراءة الباقي)."""
    if not raw:
        raise TableError("الملف فارغ.")
    if _check_kind(raw, filename) == "xlsx":
        out: list[list[str]] = []
        for r in _xlsx_iter(bytes(raw)):
            out.append(r)
            if max_rows is not None and len(out) > max_rows + 1:
                raise too_many(max_rows)
        return out, {"format": "Excel", "encoding": "", "delimiter": ""}
    text, enc = decode(raw)
    if (not enc.startswith("UTF-16") and _binary(raw)) or _garbled(text):
        raise TableError(NOT_TABLE)
    return read_text_table(text, enc, max_rows)


def head_rows(raw: bytes, filename: str = "", n: int = 5) -> tuple[list[list[str]], dict]:
    """أول n صفوف غير فارغة فقط: للتحقق من سطر العناوين قبل قراءة ملف ضخم."""
    if not raw:
        raise TableError("الملف فارغ.")
    if _check_kind(raw, filename) == "xlsx":
        out = []
        for r in _xlsx_iter(bytes(raw)):
            out.append(r)
            if len(out) >= n:
                break
        return out, {"format": "Excel", "encoding": "", "delimiter": ""}
    text, enc = decode(raw[:256 * 1024])
    if (not enc.startswith("UTF-16") and _binary(raw)) or _garbled(text):
        raise TableError(NOT_TABLE)
    lines = [ln for ln in _CTRL.sub("", text.lstrip("\ufeff")).replace("\r", "\n").split("\n") if ln.strip()][: n + 1]
    if len(raw) > 256 * 1024 and len(lines) > 1:
        lines = lines[:-1]  # السطر الأخير قد يكون مقطوعًا
    if not lines:
        raise TableError("الملف فارغ.")
    delim = _sniff_delim(lines)
    return list(_text_rows(iter(()), lines, delim))[:n], {"format": "CSV" if delim else "نص", "encoding": enc,
                                                         "delimiter": DELIMS_AR.get(delim, delim)}


def iter_file(path: Path, filename: str = "") -> tuple[Iterator[list[str]], dict]:
    """قراءة متدفقة لملف كبير على القرص: (مكرّر الصفوف، المعلومات). لا يُحمَّل الملف كله في الذاكرة."""
    with open(path, "rb") as f:
        head = f.read(64 * 1024)
    if not head:
        raise TableError("الملف فارغ.")
    if _check_kind(head, filename) == "xlsx":
        return _xlsx_iter(str(path)), {"format": "Excel", "encoding": "", "delimiter": ""}
    if head.startswith(b"\xef\xbb\xbf"):
        enc, label = "utf-8-sig", "UTF-8"
    elif head.startswith((b"\xff\xfe", b"\xfe\xff")):
        enc, label = "utf-16", "UTF-16 (نص يونيكود من Excel)"
    elif _utf16_guess(head[:4000]):
        enc, label = _utf16_guess(head[:4000]), "UTF-16 (نص يونيكود من Excel)"  # type: ignore[assignment]
    else:
        try:
            head.decode("utf-8")
            enc, label = "utf-8", "UTF-8"
        except UnicodeDecodeError as e:
            # آخر حرف قد ينقطع عند حد القراءة: نقبل الخطأ في آخر 4 بايتات فقط
            enc, label = ("utf-8", "UTF-8") if e.start >= len(head) - 4 else ("cp1256", "Windows-1256 (عربي ويندوز)")
    text_head = head.decode(enc if enc != "utf-8-sig" else "utf-8", errors="replace")
    if (not label.startswith("UTF-16") and _binary(head)) or _garbled(text_head):
        raise TableError(NOT_TABLE)
    fh = open(path, encoding=enc, errors="replace", newline="")  # noqa: SIM115 — يُغلق حين ينتهي المكرّر
    lines = (_CTRL.sub("", ln).rstrip("\r\n") for ln in fh)
    first = []
    for ln in lines:
        if ln.strip():
            first.append(ln)
        if len(first) >= 30:
            break
    if not first:
        fh.close()
        raise TableError("الملف فارغ.")
    delim = _sniff_delim(first)

    def gen() -> Iterator[list[str]]:
        try:
            yield from _text_rows(lines, first, delim)
        finally:
            fh.close()

    return gen(), {"format": "CSV" if delim else "نص", "encoding": label, "delimiter": DELIMS_AR.get(delim, delim)}


def lookup(synonyms: dict[str, list[str]]) -> dict[str, str]:
    """{العنوان بعد التوحيد: الحقل} من {الحقل: [عناوين محتملة]}."""
    out = {}
    for field, names in synonyms.items():
        for v in [field, *names]:
            out[normalize_ar(v).replace("_", " ").strip()] = field
    return out


def map_header(header: list[str], table: dict[str, str]) -> dict[int, str]:
    """{رقم العمود: الحقل} لكل عنوان معروف (الأول يفوز إن تكرر الحقل)."""
    out: dict[int, str] = {}
    for i, h in enumerate(header):
        f = table.get(normalize_ar(str(h)).replace("_", " ").strip())
        if f and f not in out.values():
            out[i] = f
    return out
