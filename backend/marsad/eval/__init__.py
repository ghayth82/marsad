"""«جودة التحليل العربي»: فحص قواعد البرنامج العربية على عيّنة ذهبية مكتوبة باليد، دون شبكة.

العيّنة في marsad/eval/gold/*.jsonl (ملف لكل مهمة): الفصحى والشامية/الأردنية والخليجية والمصرية والعربيزي والمختلطة،
مع أرقام هندية وفارسية وتطويل وتشكيل ومحارف غير مرئية وحروف فارسية، وشبيهات مختلفة (hard negatives).
كل حالة تمر بالدوال الحقيقية التي يستعملها البرنامج. النتيجة أرقام فقط (P/R/F1 والدقة)، ولكل مهمة رقم رئيسي يحرسه CI
(baseline.json: يفشل الفحص إن نزل رقم أكثر من 3 نقاط).

يُشغَّل: python -m marsad.evaluate [--task …] [--json] — أو من «الإدارة ← جودة التحليل العربي».
أمثلة غرفة الأخبار (EvalExample) تُضاف إلى العيّنة حين تُمرَّر (extra)، بعد تنقيتها من بيانات الأشخاص.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

GOLD = Path(__file__).resolve().parent / "gold"
BASELINE = Path(__file__).resolve().parent / "baseline.json"
GOLD_VERSION = "2026-12-25"
GATE_DROP = 3.0  # نقاط مئوية

TASKS_AR = {
    "match": "مطابقة الشائعات (الإدخال والرصد)",
    "dialect": "قاموس العامية",
    "dates": "التواريخ النسبية («بكرا»، «الخميس الجاي»)",
    "worthiness": "الأجدر بالتحقق",
    "scrub": "حذف المعرّفات الشخصية",
    "scan": "كشف أسماء الأشخاص العاديين",
    "entities": "الأشخاص والجهات والأماكن",
    "topic": "الموضوع",
    "governorate": "المحافظة",
    "campaigns": "الحملات المنسّقة",
    "statements": "التصريحات (القول والقائل)",
    "ocr": "قراءة النص في الصور",
}


def load_gold(task: str) -> list[dict]:
    p = GOLD / f"{task}.jsonl"
    if not p.exists():
        return []
    return [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]


def _pct(a: float, b: float) -> float | None:
    return round(100.0 * a / b, 1) if b else None


def _prf(tp: int, fp: int, fn: int) -> dict:
    p, r = _pct(tp, tp + fp), _pct(tp, tp + fn)
    f1 = round(2 * p * r / (p + r), 1) if p and r else 0.0
    return {"P": p, "R": r, "F1": f1, "tp": tp, "fp": fp, "fn": fn}


# ---------- المهام ----------

def task_match(extra: list[dict] | None = None) -> dict:
    """الشائعات المسجلة وصياغاتها: مسار الإدخال («شائعات مشابهة» ≥0.55) ومسار الرصد (تنبيه ≥ RETURN_ALERT واقتراح
    ≥ RETURN_SUGGEST)، مع فحوص «شبيهة لكن تختلف» (الرقم/الاتجاه/المحافظة) كما يطبّقها البرنامج."""
    from marsad.analysis.core import cosine, signature
    from marsad.claims.core import RETURN_ALERT, RETURN_SUGGEST, lexical_score
    from marsad.claims.guards import differences

    reg = {r["id"]: r["text"] for r in load_gold("registry")}
    qs = load_gold("match")
    for x in extra or []:  # مثال غرفة الأخبار: {"text", "expected": {"ref": نص الشائعة، "same": bool}}
        e = x.get("expected") or {}
        if e.get("ref"):
            rid = f"x{len(reg)}"
            reg[rid] = e["ref"]
            qs.append({"text": x["text"], "expected": rid if e.get("same") else None, "dialect": x.get("dialect") or ""})
    sigs = {k: signature(v, "", canon=True) for k, v in reg.items()}
    rows = []
    for q in qs:
        s1 = {k: (0.0 if differences(q["text"], v) else lexical_score(q["text"], v)) for k, v in reg.items()}
        qsig = signature(q["text"], "", canon=True)
        s2 = {k: cosine(qsig, sigs[k]) for k in reg}
        b1, b2 = max(s1, key=s1.get), max(s2, key=s2.get)
        alert = s2[b2] >= RETURN_ALERT and not differences(q["text"], reg[b2])
        rows.append({"exp": q["expected"], "dialect": q.get("dialect") or "", "i_top": b1, "i": s1[b1], "m_top": b2,
                     "m": s2[b2], "alert": alert})

    def prf(ok_fn, top: str) -> dict:
        tp = sum(1 for r in rows if r["exp"] is not None and ok_fn(r) and r[top] == r["exp"])
        fp = sum(1 for r in rows if ok_fn(r) and (r["exp"] is None or r[top] != r["exp"]))
        fn = sum(1 for r in rows if r["exp"] is not None) - tp
        return _prf(tp, fp, fn)

    intake = prf(lambda r: r["i"] >= 0.55, "i_top")
    alert = prf(lambda r: r["alert"], "m_top")
    suggest = prf(lambda r: r["m"] >= RETURN_SUGGEST, "m_top")
    by: dict[str, list[int]] = {}
    for r in rows:
        if r["exp"] is not None:
            d = by.setdefault(r["dialect"] or "فصحى", [0, 0])
            d[1] += 1
            d[0] += int((r["m"] >= RETURN_SUGGEST and r["m_top"] == r["exp"]) or (r["i"] >= 0.55 and r["i_top"] == r["exp"]))
    return {"intake": intake, "alert": alert, "suggest": suggest, "n": len(rows),
            "by_dialect": {k: f"{a}/{b}" for k, (a, b) in by.items()}, "primary": suggest["F1"]}


def task_dialect(extra: list[dict] | None = None) -> dict:
    from marsad.text import canon_word, normalize_ar

    rows = load_gold("dialect") + [{"word": x["text"], "msa": (x.get("expected") or {}).get("msa", "")} for x in extra or []]
    ok = [r for r in rows if canon_word(normalize_ar(r["word"])) == normalize_ar(r["msa"])]
    acc = _pct(len(ok), len(rows))
    return {"covered": len(ok), "n": len(rows), "acc": acc, "missing": [r["word"] for r in rows if r not in ok][:30], "primary": acc}


def task_dates(extra: list[dict] | None = None) -> dict:
    from marsad.claims.parse import clean_text, relative_dates

    rows = load_gold("dates") + [{"text": x["text"], "base": (x.get("expected") or {}).get("base") or "2026-12-24T21:00:00+02:00",
                                  "expected": (x.get("expected") or {}).get("dates") or []} for x in extra or []]
    good, traps, fired, errors = 0, 0, 0, []
    for r in rows:
        base = datetime.fromisoformat(r["base"]).astimezone(timezone.utc)
        got = sorted({d["date"] for d in relative_dates(clean_text(r["text"])[0], base)})
        good += got == sorted(r["expected"])
        if not r["expected"]:
            traps += 1
            fired += bool(got)
        if got != sorted(r["expected"]):
            errors.append({"text": r["text"], "expected": r["expected"], "got": got})
    acc = _pct(good, len(rows))
    return {"exact": good, "n": len(rows), "acc": acc, "traps_fired": f"{fired}/{traps}", "errors": errors[:20], "primary": acc}


def task_worthiness(extra: list[dict] | None = None) -> dict:
    from marsad import worthiness
    from marsad.livesession import MIN_SCORE

    rows = load_gold("worthiness") + [{"text": x["text"], "expected": bool((x.get("expected") or {}).get("worthy"))}
                                      for x in extra or []]
    sc = [(r, worthiness.score(r["text"])["score"]) for r in rows]
    tp = sum(1 for r, s in sc if r["expected"] and s >= MIN_SCORE)
    fp = sum(1 for r, s in sc if not r["expected"] and s >= MIN_SCORE)
    fn = sum(1 for r, s in sc if r["expected"] and s < MIN_SCORE)
    out = _prf(tp, fp, fn)
    return {**out, "n": len(rows), "threshold": MIN_SCORE, "primary": out["F1"],
            "errors": [{"text": r["text"], "expected": r["expected"], "score": s} for r, s in sc
                       if (s >= MIN_SCORE) != r["expected"]][:20]}


def task_scrub(extra: list[dict] | None = None) -> dict:
    from marsad.observatory import privacy

    removed = gone = kept = keep = 0
    errors = []
    for r in load_gold("scrub"):
        out = privacy.scrub(r["text"])
        for g in r["remove"]:
            gone += 1
            removed += g not in out
            if g in out:
                errors.append({"text": r["text"], "leak": g})
        for k in r["keep"]:
            keep += 1
            kept += k in out
            if k not in out:
                errors.append({"text": r["text"], "over": k})
    a, b = _pct(removed, gone), _pct(kept, keep)
    return {"removed": f"{removed}/{gone}", "kept": f"{kept}/{keep}", "errors": errors[:20],
            "primary": round(((a or 0) + (b or 0)) / 2, 1)}


def task_scan(extra: list[dict] | None = None) -> dict:
    from marsad.observatory import privacy
    from marsad.text import normalize_ar

    tp = fn = fp = 0
    errors = []
    for r in load_gold("scan"):
        flags = [normalize_ar(f["text"]) for f in privacy.scan(r["text"])]

        def hit(x: str) -> bool:
            n = normalize_ar(x)
            return any(n in f or f in n for f in flags)

        for p in r["private"]:
            if hit(p):
                tp += 1
            else:
                fn += 1
                errors.append({"text": r["text"], "missed": p})
        for p in r["public"]:
            if hit(p):
                fp += 1
                errors.append({"text": r["text"], "false_flag": p})
    out = _prf(tp, fp, fn)
    return {**out, "errors": errors[:20], "primary": out["F1"]}


def task_entities(extra: list[dict] | None = None) -> dict:
    from marsad.analysis.core import entity_norm, extract_entities

    rows = load_gold("entities") + [{"text": x["text"], "expected": (x.get("expected") or {}).get("entities") or []}
                                    for x in extra or []]
    tp = fp = fn = 0
    errors = []
    for r in rows:
        got = {(e["kind"], e["norm"]) for e in extract_entities(r["text"])}
        gold = {(k, entity_norm(n)) for k, n in r["expected"]}
        tp += len(gold & got)
        fn += len(gold - got)
        fp += len(got - gold)
        if gold != got:
            errors.append({"text": r["text"], "missed": sorted(gold - got), "extra": sorted(got - gold)})
    out = _prf(tp, fp, fn)
    return {**out, "n": len(rows), "errors": errors[:20], "primary": out["F1"]}


def task_topic(extra: list[dict] | None = None) -> dict:
    from marsad.observatory.places import suggest

    rows = load_gold("topic") + [{"text": x["text"], "expected": (x.get("expected") or {}).get("topic", "")} for x in extra or []]
    errors = []
    good = 0
    for r in rows:
        got = suggest(r["text"])["topic"] or "أخرى"
        good += got == r["expected"]
        if got != r["expected"]:
            errors.append({"text": r["text"], "expected": r["expected"], "got": got})
    acc = _pct(good, len(rows))
    return {"acc": acc, "n": len(rows), "errors": errors[:20], "primary": acc}


def task_governorate(extra: list[dict] | None = None) -> dict:
    from marsad.analytics.topics import governorates_in
    from marsad.text import normalize_ar

    rows = load_gold("governorate") + [{"text": x["text"], "expected": (x.get("expected") or {}).get("governorates") or []}
                                       for x in extra or []]
    good, errors = 0, []
    for r in rows:
        got = sorted(governorates_in(normalize_ar(r["text"])))
        good += got == sorted(r["expected"])
        if got != sorted(r["expected"]):
            errors.append({"text": r["text"], "expected": r["expected"], "got": got})
    acc = _pct(good, len(rows))
    return {"acc": acc, "n": len(rows), "errors": errors, "primary": acc}


def task_campaigns(extra: list[dict] | None = None) -> dict:
    """نسخ ونسخ شبه مطابقة وعربيزي، مع نسخ مموّهة بمحارف غير مرئية وحروف فارسية: هل تُجمع ولا تُجمع الأخبار البريئة؟"""
    from marsad import campaigns

    rows = load_gold("campaigns")
    # نسخ مموّهة تُشتق من الرسالة الأولى: حروف فارسية ومحارف عرض صفري (لا تُكتب في الملف كي تبقى مقروءة)
    base = rows[0]["text"]
    rows = rows + [{"group": "G1", "account": "accZ1", "minute": 13, "text": base.replace("ي", "ی").replace("ك", "ک")},
                   {"group": "G1", "account": "accZ2", "minute": 14, "text": base.replace("ا", "ا\u200b")},
                   {"group": "G1", "account": "accZ3", "minute": 15, "text": base.replace(" ", " \u200c")}]
    t0 = datetime(2026, 12, 24, 10, tzinfo=timezone.utc)
    posts = [campaigns.Post(id=i + 1, account=r["account"], outlet=r["account"], kind="social", title="", url=f"https://x/{i}",
                            when=t0 + timedelta(minutes=r["minute"]), text=r["text"]) for i, r in enumerate(rows)]
    lab = {i + 1: r["group"] for i, r in enumerate(rows)}
    groups = campaigns.detect(posts)
    labelled = {g for g in lab.values() if g}
    found, false = set(), 0
    covered = 0
    for c in groups:
        ids = [p["id"] if isinstance(p, dict) else p for p in (c.get("items") or c.get("item_ids") or [])]
        ls = {lab.get(i) for i in ids}
        if None in ls or not ls:
            false += 1
        found |= {x for x in ls if x}
        covered += sum(1 for i in ids if lab.get(i))
    total = sum(1 for g in lab.values() if g)
    rec = _pct(covered, total)
    return {"groups": len(groups), "found": sorted(found), "expected": sorted(labelled), "false_groups": false,
            "posts_grouped": f"{covered}/{total}", "primary": rec if not false else max(0.0, (rec or 0) - 25 * false)}


def task_statements(extra: list[dict] | None = None) -> dict:
    from marsad.analysis.core import entity_norm, extract_statements
    from marsad.text import normalize_ar

    rows = load_gold("statements")
    good, errors = 0, []
    for r in rows:
        st = extract_statements(r["text"])
        sp = entity_norm(r["speaker"])
        ok = any(normalize_ar(r["quote"]) in normalize_ar(x["quote"]) and (sp in x["norm"] or x["norm"] in sp) for x in st)
        good += ok
        if not ok:
            errors.append({"text": r["text"], "got": [(x["speaker"], x["quote"][:60]) for x in st]})
    acc = _pct(good, len(rows))
    return {"acc": acc, "n": len(rows), "errors": errors, "primary": acc}


def task_ocr(extra: list[dict] | None = None) -> dict:
    """صور تُرسم وقت الفحص من نصوص العيّنة، وتُقرأ بالقارئ الحقيقي. تُتخطى إن لم يكن Tesseract أو الخط موجودًا."""
    from marsad.labs import media
    from marsad.text import normalize_ar

    font = _font()
    if not font or not media.ocr_available():
        return {"skipped": "لا يوجد قارئ النص (Tesseract) أو خط عربي على هذا الجهاز", "primary": None}
    rows, total = [], 0.0
    for r in load_gold("ocr"):
        im = _render(r["lines"], r["style"], font)
        got = media.ocr_text(im)
        g, o = normalize_ar(" ".join(r["lines"])), normalize_ar(got)
        cer = _lev(g, o) / max(1, len(g))
        total += cer
        rows.append({"id": r["id"], "CER": round(cer, 3)})
    mean = total / max(1, len(rows))
    return {"cases": rows, "mean_CER": round(mean, 3), "primary": round(100 * (1 - min(1.0, mean)), 1)}


def _font() -> str | None:
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf", "/Library/Fonts/Arial.ttf"):
        if Path(p).exists():
            return p
    return None


def _render(lines: list[str], style: str, font: str):
    import io

    from PIL import Image, ImageDraw, ImageFont

    size = 18 if style == "small_jpeg" else 40
    try:
        f = ImageFont.truetype(font, size, layout_engine=ImageFont.Layout.RAQM)
        kw = {"direction": "rtl", "language": "ar"}
    except (OSError, KeyError, ImportError):
        f, kw = ImageFont.truetype(font, size), {}
    w = 520 if style == "small_jpeg" else 1100
    h = 40 + len(lines) * int(size * 1.8)
    bg, fg = ((30, 30, 30), (235, 235, 235)) if style == "dark" else ((255, 255, 255), (20, 20, 20))
    if style == "chat":
        bg = (220, 248, 198)
    im = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(im)
    for k, ln in enumerate(lines):
        try:
            d.text((w - 20, 20 + k * int(size * 1.8)), ln, font=f, fill=fg, anchor="ra", **kw)
        except (OSError, ValueError, KeyError):
            d.text((w - 20, 20 + k * int(size * 1.8)), ln, font=f, fill=fg, anchor="ra")
    if style == "small_jpeg":
        b = io.BytesIO()
        im.save(b, "JPEG", quality=35)
        im = Image.open(io.BytesIO(b.getvalue()))
    return im


def _lev(a, b) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


TASKS = {"match": task_match, "dialect": task_dialect, "dates": task_dates, "worthiness": task_worthiness, "scrub": task_scrub,
         "scan": task_scan, "entities": task_entities, "topic": task_topic, "governorate": task_governorate,
         "campaigns": task_campaigns, "statements": task_statements, "ocr": task_ocr}
EXAMPLE_TASKS = ("match", "dialect", "dates", "worthiness", "entities", "topic", "governorate")


def run(tasks: list[str] | None = None, extra: dict[str, list[dict]] | None = None, skip_ocr: bool = False) -> dict:
    """{المهمة: نتائجها}؛ extra: أمثلة غرفة الأخبار مجمّعة حسب المهمة."""
    out = {}
    for name in tasks or list(TASKS):
        if name not in TASKS or (skip_ocr and name == "ocr"):
            continue
        out[name] = TASKS[name]((extra or {}).get(name))
    return out


def baseline() -> dict:
    try:
        return json.loads(BASELINE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def gate(results: dict, base: dict | None = None, drop: float = GATE_DROP) -> list[str]:
    """أسماء المهام التي نزل رقمها الرئيسي أكثر من drop نقاط عن الأساس (فارغة = ناجح)."""
    base = base if base is not None else baseline()
    bad = []
    for k, v in results.items():
        b, p = (base.get(k) or {}).get("primary"), v.get("primary")
        if b is not None and p is not None and p < b - drop:
            bad.append(f"{k}: {p} < {b} - {drop}")
    return bad


def summary(results: dict) -> list[dict]:
    """صف لكل مهمة للعرض: الاسم بالعربية والرقم الرئيسي والتفاصيل المختصرة."""
    base = baseline()
    rows = []
    for k, v in results.items():
        rows.append({"task": k, "name": TASKS_AR.get(k, k), "primary": v.get("primary"), "baseline": (base.get(k) or {}).get("primary"),
                     "skipped": v.get("skipped"), "detail": {x: v[x] for x in ("P", "R", "F1", "acc", "n", "by_dialect", "intake", "alert",
                                                                           "suggest", "traps_fired", "removed", "kept", "mean_CER",
                                                                           "posts_grouped", "false_groups") if x in v}})
    return rows
