"""«marsad eval»: فحص جودة التحليل العربي من سطر الأوامر، دون شبكة.

    python -m marsad.evaluate               # كل المهام، جدول مختصر
    python -m marsad.evaluate --task match --task dates --json
    python -m marsad.evaluate --gate        # يفشل (رمز 1) إن نزل رقم رئيسي أكثر من 3 نقاط عن marsad/eval/baseline.json
    python -m marsad.evaluate --write-baseline
"""

from __future__ import annotations

import argparse
import json
import sys


def main(argv: list[str] | None = None) -> int:
    from marsad import eval as ev

    ap = argparse.ArgumentParser(prog="marsad eval", description="فحص جودة التحليل العربي على العيّنة الذهبية")
    ap.add_argument("--task", action="append", choices=sorted(ev.TASKS), help="مهمة واحدة (تتكرر)")
    ap.add_argument("--json", action="store_true", help="النتائج كاملة بصيغة JSON")
    ap.add_argument("--gate", action="store_true", help="يفشل إن نزل رقم أكثر من 3 نقاط عن الأساس")
    ap.add_argument("--no-ocr", action="store_true", help="دون قراءة الصور (أسرع)")
    ap.add_argument("--write-baseline", action="store_true", help="يكتب الأرقام الحالية أساسًا جديدًا (للمطوّر)")
    a = ap.parse_args(argv)
    res = ev.run(a.task, skip_ocr=a.no_ocr)
    if a.write_baseline:
        base = {**ev.baseline(), **{k: {"primary": v.get("primary")} for k, v in res.items() if v.get("primary") is not None}}
        ev.BASELINE.write_text(json.dumps(base, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    else:
        for row in ev.summary(res):
            p = "—" if row["primary"] is None else row["primary"]
            print(f"{row['name']}: {p} (الأساس {row['baseline']}) {json.dumps(row['detail'], ensure_ascii=False)}"
                  + (f" [{row['skipped']}]" if row["skipped"] else ""))
    if a.gate:
        bad = ev.gate(res)
        if bad:
            print("نزلت الجودة:", "؛ ".join(bad), file=sys.stderr)
            return 1
    return 0


def cli() -> int:
    """نقطة الدخول «marsad eval …» (pyproject [project.scripts])."""
    args = sys.argv[1:]
    if args and args[0] == "eval":
        args = args[1:]
    return main(args)


if __name__ == "__main__":
    raise SystemExit(main())
