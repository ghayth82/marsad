"""Results in a completed full test sheet carry over to the next version unless the test itself changed.

    python -m pytest -q guides/test_carry_over.py
"""
import sys
from pathlib import Path

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_guides as B  # noqa: E402


def rows():
    return [{"id": "ف001", "lesson": "1.1", "unit": "و", "title": "أ", "file": "s1", "steps": ["افتح **أ**", "اضغط ب"], "expected": "يظهر ج", "needs": ""},
            {"id": "ف002", "lesson": "1.2", "unit": "و", "title": "ب", "file": "s1", "steps": ["اضغط د"], "expected": "يظهر هـ", "needs": ""},
            {"id": "ف003", "lesson": "1.3", "unit": "و", "title": "ج", "file": "s1", "steps": ["اكتب و"], "expected": "يظهر ز", "needs": ""}]


def test_carry_over(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "KEYS", tmp_path / "keys.json")
    first = rows()
    B.carry_over(first, None)
    x = B.build_test_xlsx(tmp_path, "v1", first)
    wb = load_workbook(x)
    ws = wb["الاختبارات"]
    ws["H2"], ws["I2"] = "نجح", "تمام"
    ws["H3"], ws["I3"] = "فشل", "الزر لا يعمل"
    ws["H4"] = "لا ينطبق"
    done = tmp_path / "done.xlsx"
    wb.save(done)
    prev = B.load_previous([done])
    nxt = rows()
    nxt[1]["expected"] = "يظهر هـ ورسالة"          # changed test
    nxt.pop(2)                                     # removed test
    nxt.insert(0, {"id": "ف000", "lesson": "1.0", "unit": "و", "title": "جديد", "file": "s1", "steps": ["x"], "expected": "y", "needs": ""})
    counts = B.carry_over(nxt, prev)
    by = {r["title"]: r for r in nxt}
    assert counts == {"kept": 1, "changed": 1, "new": 1}
    assert by["أ"]["status"] == "نجح" and by["أ"]["notes"] == "تمام" and by["أ"]["change"] == ""
    assert by["ب"]["status"] == "لم يُختبر" and "فشل" in by["ب"]["notes"]
    assert by["جديد"]["status"] == "لم يُختبر"
    # same version: nothing marked (baseline); next version: the changed and new tests are marked
    monkeypatch.setattr(B, "version", lambda: "9.9.9")
    again = rows()
    again[1]["expected"] = "نص آخر"
    B.carry_over(again, None)
    assert {r["title"]: r["change"] for r in again}["ب"] == "جديد أو معدّل في 9.9.9"
    assert {r["title"]: r["change"] for r in again}["أ"] == ""
    y = B.build_test_xlsx(tmp_path, "v2", nxt)
    ws2 = load_workbook(y)["الاختبارات"]
    assert ws2.cell(1, 11).value == "المعرّف" and len(ws2.cell(2, 11).value) == 12
    got = {ws2.cell(r, 4).value: (ws2.cell(r, 8).value, ws2.cell(r, 10).value) for r in range(2, ws2.max_row + 1)}
    assert got["أ"] == ("نجح", None) or got["أ"][0] == "نجح"
    assert got["ب"][0] == "لم يُختبر"


def test_two_testers_fail_wins(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "KEYS", tmp_path / "keys.json")
    base = rows()
    B.carry_over(base, None)
    files = []
    for who, st, note in (("غيث", "نجح", ""), ("غيث — محرّر", "فشل", "يتجمد")):
        x = B.build_test_xlsx(tmp_path, f"t-{len(files)}", base)
        wb = load_workbook(x)
        ws = wb["الاختبارات"]
        ws.cell(1, 13).value = "الفاحص"
        ws["H2"], ws["I2"], ws.cell(2, 13).value = st, note, who
        p = tmp_path / f"{len(files)}.xlsx"
        wb.save(p)
        files.append(p)
    prev = B.load_previous(files)
    nxt = rows()
    B.carry_over(nxt, prev)
    a = {r["title"]: r for r in nxt}["أ"]
    assert a["status"] == "فشل" and "غيث — محرّر: يتجمد" in a["notes"] and "الفاحصون" in a["notes"]
