"""Build every guide from one source, for every release:

  1. training guide        dist/guides/دليل-التدريب.docx + .pdf
  2. full test guide       dist/guides/دليل-الفحص-الشامل.docx + جدول-الفحص-الشامل.xlsx
  3. release test guide    dist/guides/دليل-فحص-الإصدار-<v>.docx + .xlsx
  4. interactive guide     dist/guides/interactive/ (index.html + shots/)

Sources: guides/plan.json (units and lessons in learning order), frontend/src/manual/*.md (lesson text, also the in-app
help), guides/extras/*.json (test «يحتاج» and expected results), guides/releases.json (what each version adds), and the
screenshots of e2e/guide_capture.py (capture.json + JPEGs).

    python guides/build_guides.py --shots /tmp/gshots [--only training|tests|release|interactive] [--no-pdf]
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MANUAL = ROOT / "frontend" / "src" / "manual"
sys.path.insert(0, str(HERE))
import docx_rtl as W  # noqa: E402

FIELDS = {"لماذا": "الهدف", "متى تستعمله": "متى تستعمله", "ما الذي تراه": "ما ستراه", "نصائح وأخطاء شائعة": "نصائح وأخطاء شائعة",
          "تمرين": "تمرين عملي", "ما تحتاجه": "ما تحتاجه"}
ORDER = ["الهدف", "متى تستعمله", "ما تحتاجه", "الخطوات", "ما ستراه", "نصائح وأخطاء شائعة", "تمرين عملي"]
ACTION = re.compile(r"(اضغط|افتح|اختر|فعّل|انقر|اكتب في|اكتب|املأ|ضع علامة|ضع|أدخل|الصق في|حدّد|انتقل إلى|اذهب إلى|اسحب|ارفع|"
                    r"أطفئ|شغّل|غيّر|عدّل|أضف|حمّل|نزّل|صدّر|اطبع|أرسل|ابحث في|ارجع إلى|في|ثم)\s*[^«»]{0,14}$")
STATUSES = ["نجح", "فشل", "لا ينطبق", "لم يُختبر"]


def version() -> str:
    return (ROOT / "backend" / "marsad" / "VERSION").read_text(encoding="utf-8").strip()


def lesson_md(file: str, title: str) -> str:
    text = (MANUAL / f"{file}.md").read_text(encoding="utf-8")
    m = re.search(rf"(?ms)^### {re.escape(title)}\n(.*?)(?=^### |^## |\Z)", text)
    return m.group(1) if m else ""


def parse_lesson(body: str) -> dict:
    """Split a manual unit into the guide's fields; numbered steps keep their indented sub-lines."""
    out: dict = {"الخطوات": [], "other": []}
    cur_field = None
    for raw in body.splitlines():
        line = raw.rstrip()
        if not line.strip() or line.strip().startswith("<!--"):
            cur_field = None if not line.strip() else cur_field
            continue
        m = re.match(r"^\*\*([^*]+?):\*\*\s*(.*)", line)
        if m and m.group(1) in FIELDS:
            cur_field = FIELDS[m.group(1)]
            out[cur_field] = m.group(2)
            continue
        s = re.match(r"^(\d+[أب]?)\. (.*)", line)
        if s:
            out["الخطوات"].append({"n": s.group(1), "text": s.group(2), "sub": []})
            cur_field = "step"
            continue
        if cur_field == "step" and raw.startswith("   "):
            out["الخطوات"][-1]["sub"].append(line.strip())
            continue
        if cur_field and cur_field != "step" and not line.startswith(("|", "- ")):
            out[cur_field] += " " + line.strip()
            continue
        if line.startswith("يحتاج:"):
            out["needs_note"] = line.split(":", 1)[1].strip()
            continue
        out["other"].append(line)
    return out


def boldify(text: str, controls: set[str]) -> str:
    text = re.sub(r"`([^`]+)`", "\\1", text)
    """«controls» the reader presses become bold names; menu paths «أ ← ب» become **أ** › **ب**; messages stay quoted."""
    def rep(m):
        q = m.group(1)
        parts = [p.strip() for p in re.split(r"\s*←\s*", q)]
        before = text[max(0, m.start() - 28):m.start()]
        if len(parts) > 1 or q in controls or ACTION.search(before) or m.start() == 0 or before.rstrip().endswith(":"):
            return " › ".join(f"**{p}**" for p in parts)
        return m.group(0)
    return re.sub(r"«([^«»]{1,70})»", rep, text)


def load_capture(shots: Path) -> dict:
    f = shots / "capture.json"
    if not f.exists():
        return {}
    return {(r["file"], r["lesson"]): r for r in json.loads(f.read_text(encoding="utf-8"))}


def load_extras() -> dict:
    out = {}
    for f in sorted((HERE / "extras").glob("*.json")):
        out.update(json.loads(f.read_text(encoding="utf-8")))
    return out


def lessons():
    plan = json.loads((HERE / "plan.json").read_text(encoding="utf-8"))
    for ui, unit in enumerate(plan, 1):
        for li, les in enumerate(unit["lessons"], 1):
            yield ui, li, unit["unit"], les


def jpeg_for_doc(src: Path, cache: Path) -> Path:
    dst = cache / src.name
    if not dst.exists():
        im = Image.open(src).convert("RGB")
        im.thumbnail((1100, 1100))
        im.save(dst, "JPEG", quality=62, optimize=True, progressive=True)
    return dst


# ---------------------------------------------------------------- training guide

def build_training(out: Path, shots: Path, cap: dict, extras: dict) -> Path:
    doc = W.new_document()
    cache = out / ".img"
    cache.mkdir(parents=True, exist_ok=True)
    W.para(doc, "دليل التدريب", style="Title")
    W.para(doc, f"مرصد التحقق — الإصدار {version()}", size=13)
    W.para(doc, "يأخذك هذا الدليل خطوة بخطوة على كل وظائف البرنامج، مرتبة بترتيب التعلّم: من التثبيت إلى الإدارة.")
    W.para(doc, "**كيف تقرأ الصور:** في كل صورة إطار أحمر حول الزر أو الخانة التي تستعملها، وعليه دائرة حمراء فيها رقم الخطوة نفسه في النص.")
    W.para(doc, "**أسماء الأزرار** مكتوبة بالخط العريض كما تظهر في البرنامج تمامًا، والعلامة **›** تعني: افتح ما قبلها ثم اختر ما بعدها.")
    W.para(doc, "**الصورة التوضيحية:** الخطوات التي تحدث خارج البرنامج (نوافذ ويندوز، الهاتف، برامج أخرى) لها رسم توضيحي مكتوب تحته «صورة توضيحية».")
    W.para(doc, "الوحدات", style="Heading 2")
    plan = json.loads((HERE / "plan.json").read_text(encoding="utf-8"))
    W.table(doc, [["الوحدة", "الدروس"]] + [[f"{i}. {u['unit']}", str(len(u["lessons"]))] for i, u in enumerate(plan, 1)])
    last_unit = None
    for ui, li, uname, les in lessons():
        if ui != last_unit:
            W.page_break(doc)
            W.para(doc, f"الوحدة {ui}: {uname}", style="Heading 1")
            last_unit = ui
        data = parse_lesson(lesson_md(les["file"], les["title"]))
        ex = extras.get(les["title"], {})
        for k in ("متى تستعمله", "نصائح وأخطاء شائعة"):
            if ex.get(k) and not data.get(k):
                data[k] = ex[k]
        rec = cap.get((les["file"], les["title"]), {})
        step_img = {s["n"]: s for s in rec.get("steps", []) if s.get("image")}
        controls = {c for s in rec.get("steps", []) for c in s.get("controls", [])}
        W.para(doc, f"{li}. {les['title']}", style="Heading 2")
        for field in ORDER:
            if field == "الخطوات":
                if not data["الخطوات"]:
                    continue
                W.para(doc, "الخطوات", style="Heading 3")
                for st in data["الخطوات"]:
                    W.para(doc, f"**{st['n']}.** " + boldify(st["text"], controls))
                    for sub in st["sub"]:
                        W.para(doc, "    " + boldify(re.sub(r"^- ", "• ", sub), controls))
                    s = step_img.get(st["n"])
                    if s and s.get("plain") and ex.get("illustrations"):
                        s = None  # a drawn illustration explains an outside step better than the app's start screen
                    if s and (shots / s["image"]).exists():
                        W.image(doc, jpeg_for_doc(shots / s["image"], cache), width_cm=13.5)
                    elif ex.get("illustrations", {}).get(st["n"]):
                        ill = HERE / "illustrations" / ex["illustrations"][st["n"]]
                        if ill.exists():
                            W.image(doc, jpeg_for_doc(ill, cache), width_cm=12, caption="صورة توضيحية")
                continue
            if data.get(field):
                W.para(doc, field, style="Heading 3")
                W.para(doc, boldify(data[field], controls))
        rows = [r for r in data["other"] if r.startswith("|") and not re.match(r"^\|[-\s|]+\|$", r)]
        if rows:
            W.table(doc, [[c.strip() for c in r.strip("|").split("|")] for r in rows])
    tmp = out / ".training.docx"
    doc.save(tmp)
    dst = out / "دليل-التدريب.docx"
    W.embed_font_and_finish(tmp, dst)
    tmp.unlink()
    return dst


# ---------------------------------------------------------------- test guides

def tests_rows(extras: dict, only: set[str] | None = None) -> list[dict]:
    rows = []
    n = 0
    for ui, li, uname, les in lessons():
        if only is not None and les["title"] not in only:
            continue
        data = parse_lesson(lesson_md(les["file"], les["title"]))
        ex = extras.get(les["title"], {})
        n += 1
        steps = ex.get("test_steps") or [re.sub(r"[«»`]", "", s["text"]) for s in data["الخطوات"]]
        expected = ex.get("expected") or data.get("ما ستراه", "")
        rows.append({"id": f"ف{n:03d}", "lesson": f"{ui}.{li}", "ui": ui, "li": li, "unit": uname, "title": les["title"], "file": les["file"],
                     "steps": steps, "expected": re.sub(r"[«»`]", "", expected), "needs": ex.get("needs", "")})
    return rows


# ---------------------------------------------------------------- carrying results over between versions

def steps_cell(r: dict) -> str:
    return "\n".join(f"{i}. {s}" for i, s in enumerate(r["steps"], 1))


def fingerprint(title: str, steps: str, expected: str) -> str:
    """What a test asks, as written in the sheet. A changed step or expected result changes it."""
    import hashlib

    norm = lambda t: " ".join(str(t or "").replace("*", "").split())  # noqa: E731
    return hashlib.sha1(f"{norm(title)}|{norm(steps)}|{norm(expected)}".encode("utf-8")).hexdigest()[:12]


def load_previous(xlsx: Path) -> dict:
    """A completed full test sheet: lesson title -> {fp, status, notes}. Works for sheets made before fingerprints existed."""
    from openpyxl import load_workbook

    ws = load_workbook(xlsx, data_only=True)["الاختبارات"]
    head = [str(c.value or "").strip() for c in ws[1]]
    col = {h: i for i, h in enumerate(head)}
    need = ["الدرس", "الخطوات", "النتيجة المتوقعة", "الحالة"]
    if any(h not in col for h in need):
        raise SystemExit(f"{xlsx.name}: ليس جدول الفحص الشامل (الأعمدة: {head})")
    out = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        title = str(row[col["الدرس"]] or "").strip()
        if not title:
            continue
        out[title] = {"fp": fingerprint(title, row[col["الخطوات"]], row[col["النتيجة المتوقعة"]]),
                      "status": str(row[col["الحالة"]] or "لم يُختبر").strip(),
                      "notes": str(row[col["ملاحظات"]] or "").strip() if "ملاحظات" in col else ""}
    return out


def carry_over(rows: list[dict], prev: dict | None) -> dict:
    """Keep the tester's result for every test that did not change; a changed or new test goes back to «لم يُختبر»."""
    counts = {"kept": 0, "changed": 0, "new": 0}
    for r in rows:
        r["fp"] = fingerprint(r["title"], steps_cell(r), r["expected"])
        r["status"], r["notes"], r["change"] = "لم يُختبر", "", ""
        if prev is None:
            continue
        old = prev.get(r["title"])
        if old is None:
            r["change"] = "جديد"
            counts["new"] += 1
        elif old["fp"] != r["fp"]:
            r["change"] = "عُدّل: أعد الفحص"
            r["notes"] = f"قبل التعديل: {old['status']}" + (f" — {old['notes']}" if old["notes"] else "")
            counts["changed"] += 1
        else:
            r["status"], r["notes"] = old["status"] or "لم يُختبر", old["notes"]
            counts["kept"] += 1
    return counts


def build_test_docx(out: Path, name: str, title: str, intro: list[str], rows: list[dict], shots: Path, cap: dict,
                    tail_rows: list[dict] | None = None) -> Path:
    doc = W.new_document()
    cache = out / ".img"
    cache.mkdir(parents=True, exist_ok=True)
    W.para(doc, title, style="Title")
    W.para(doc, f"مرصد التحقق — الإصدار {version()}", size=13)
    for t in intro:
        W.para(doc, t)
    seen_lessons = set()
    last_unit = None
    for r in rows + (tail_rows or []):
        if r.get("unit") and r["unit"] != last_unit:
            W.para(doc, r["unit"], style="Heading 1")
            last_unit = r["unit"]
        W.para(doc, f"{r['id']} — {r['title']}" + (f" (الدرس {r['li']} من الوحدة {r['ui']})" if r.get("ui") else ""), style="Heading 3")
        if r.get("change"):
            W.para(doc, f"**{r['change']}** في الإصدار {version()}.")
        if r["lesson"] not in seen_lessons:
            seen_lessons.add(r["lesson"])
            rec = cap.get((r.get("file"), r["title"]), {})
            first = next((s for s in rec.get("steps", []) if s.get("image")), None)
            if first and (shots / first["image"]).exists():
                W.image(doc, jpeg_for_doc(shots / first["image"], cache), width_cm=11)
        W.para(doc, "**الخطوات:**")
        for i, s in enumerate(r["steps"], 1):
            W.para(doc, f"{i}. {s}")
        W.para(doc, f"**النتيجة المتوقعة:** {r['expected']}")
        if r["needs"]:
            W.para(doc, f"**يحتاج:** {r['needs']}")
        W.para(doc, "**النتيجة:** ☐ نجح  ☐ فشل  ☐ لا ينطبق  ☐ لم يُختبر")
    tmp = out / f".{name}.docx"
    doc.save(tmp)
    dst = out / f"{name}.docx"
    W.embed_font_and_finish(tmp, dst)
    tmp.unlink()
    return dst


def build_test_xlsx(out: Path, name: str, rows: list[dict], tail_rows: list[dict] | None = None) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "الاختبارات"
    ws.sheet_view.rightToLeft = True
    head = ["رقم الاختبار", "رقم الدرس", "الوحدة", "الدرس", "الخطوات", "النتيجة المتوقعة", "يحتاج", "الحالة", "ملاحظات", "التغيير", "البصمة"]
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="0F5E4F")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    allr = rows + (tail_rows or [])
    for r in allr:
        ws.append([r["id"], r["lesson"], r.get("unit", ""), r["title"], steps_cell(r),
                   r["expected"], r["needs"], r.get("status") or "لم يُختبر", r.get("notes", ""), r.get("change", ""),
                   r.get("fp") or fingerprint(r["title"], steps_cell(r), r["expected"])])
    last = len(allr) + 1
    dv = DataValidation(type="list", formula1='"' + ",".join(STATUSES) + '"', allow_blank=False,
                        error="اختر من القائمة", errorTitle="الحالة")
    ws.add_data_validation(dv)
    dv.add(f"H2:H{last}")
    for col, w in zip("ABCDEFGHIJK", (11, 9, 26, 34, 60, 50, 18, 13, 30, 16, 14)):
        ws.column_dimensions[col].width = w
    ws.column_dimensions["K"].hidden = True  # the test's fingerprint, to carry results over to the next version
    for row in ws.iter_rows(min_row=2, max_row=last):
        for c in row:
            c.alignment = Alignment(vertical="top", wrap_text=True)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:J{last}"
    sm = wb.create_sheet("الملخص")
    sm.sheet_view.rightToLeft = True
    sm.append(["الحالة", "العدد", "النسبة"])
    for c in sm[1]:
        c.font = Font(bold=True)
    for i, st in enumerate(STATUSES, 2):
        sm.append([st, f'=COUNTIF(الاختبارات!H2:H{last},A{i})', f"=IF(B$7=0,0,B{i}/B$7)"])
        sm[f"C{i}"].number_format = "0%"
    sm.append(["المجموع", f"=COUNTA(الاختبارات!A2:A{last})", ""])
    sm.append(["نُفّذ (نجح + فشل)", "=B2+B3", "=IF(B7=0,0,B8/B7)"])
    sm["C8"].number_format = "0%"
    sm.append(["عُدّل أو جديد (يحتاج فحصًا)", f'=COUNTIF(الاختبارات!J2:J{last},"عُدّل*")+COUNTIF(الاختبارات!J2:J{last},"جديد")', ""])
    sm.column_dimensions["A"].width = 26
    sm.column_dimensions["B"].width = 10
    dst = out / f"{name}.xlsx"
    wb.save(dst)
    return dst


def recalc_check(xlsx: Path) -> int:
    """Recalculate with LibreOffice and count formula errors in the result (must be zero)."""
    tmpd = xlsx.parent / ".recalc"
    tmpd.mkdir(exist_ok=True)
    subprocess.run(["soffice", "--headless", "--convert-to", "xlsx", "--outdir", str(tmpd), str(xlsx)],
                   check=True, capture_output=True, timeout=300)
    from openpyxl import load_workbook

    wb = load_workbook(tmpd / xlsx.name, data_only=True)
    errors = sum(1 for ws in wb for row in ws.iter_rows() for c in row
                 if isinstance(c.value, str) and c.value.startswith("#"))
    shutil.rmtree(tmpd, ignore_errors=True)
    return errors


def to_pdf(docx: Path) -> Path:
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(docx.parent), str(docx)],
                   check=True, capture_output=True, timeout=1200)
    return docx.with_suffix(".pdf")


# ---------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="/tmp/gshots")
    ap.add_argument("--out", default=str(ROOT / "dist" / "guides"))
    ap.add_argument("--only", action="append")
    ap.add_argument("--no-pdf", action="store_true")
    ap.add_argument("--previous", help="the completed full test sheet (.xlsx): unchanged tests keep their results")
    a = ap.parse_args()
    shots, out = Path(a.shots), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cap, extras = load_capture(shots), load_extras()
    want = set(a.only or ["training", "tests", "interactive"])
    prev = load_previous(Path(a.previous)) if a.previous else None
    made = []
    if "training" in want:
        d = build_training(out, shots, cap, extras)
        made.append(d)
        if not a.no_pdf:
            made.append(to_pdf(d))
    if "tests" in want:
        rows = tests_rows(extras)
        counts = carry_over(rows, prev)
        intro = ["اختبار لكل وظيفة، بترتيب دليل التدريب، وبجانب كل اختبار رقم درسه. «يحتاج» مكتوب فقط حين لا يعمل الاختبار دونه.",
                 "سجّل النتائج في «جدول الفحص الشامل» (Excel): عمود «الحالة» قائمة، وورقة «الملخص» تحسب الأعداد."]
        if prev is not None:
            intro.append(f"مقارنة بجدولك المكتمل: بقيت نتيجة {counts['kept']} اختبارًا كما هي، و{counts['changed']} عُدّلت "
                         f"و{counts['new']} جديدة تحتاج فحصًا (عمود «التغيير»).")
            print("carried over:", counts)
        made.append(build_test_docx(out, "دليل-الفحص-الشامل", "دليل الفحص الشامل", intro, rows, shots, cap))
        x = build_test_xlsx(out, "جدول-الفحص-الشامل", rows)
        made.append(x)
        errs = recalc_check(x)
        if errs:
            raise SystemExit(f"{x.name}: {errs} formula errors")
    if "release" in want:
        rel = json.loads((HERE / "releases.json").read_text(encoding="utf-8"))
        cur = rel[0]
        rows = tests_rows(extras, set(cur["lessons"]))
        tail = [{"id": "ف-آخر", "lesson": "—", "unit": "التحقق من الإصدار", "title": "رقم الإصدار", "file": "",
                 "steps": ["افتح **تفضيلاتي** › **حول البرنامج**."], "expected": f"رقم الإصدار يظهر في تفضيلاتي › حول البرنامج: {cur['version']}", "needs": ""}]
        intro = [f"ما الجديد في الإصدار {cur['version']} مقارنة بالإصدار {cur['previous']}:"] + [f"• {x}" for x in cur["new"]] + \
                ["تجد أدناه اختبارات الجديد فقط، وآخرها التأكد من رقم الإصدار."]
        name = f"دليل-فحص-الإصدار-{cur['version']}"
        made.append(build_test_docx(out, name, f"دليل فحص الإصدار {cur['version']}", intro, rows, shots, cap, tail))
        x = build_test_xlsx(out, f"جدول-فحص-الإصدار-{cur['version']}", rows, tail)
        made.append(x)
        if recalc_check(x):
            raise SystemExit(f"{x.name}: formula errors")
    if "interactive" in want:
        import interactive

        irows = tests_rows(extras)
        carry_over(irows, None)
        made.append(interactive.build(out / "interactive", shots, cap, extras, irows))
    for m in made:
        print(m)
    return 0


if __name__ == "__main__":
    sys.exit(main())
