"""الدروس التفاعلية: محتواها ملفات JSON في مجلد lessons/ بجانب هذا الملف، تُحرَّر دون تغيير الكود.

بنية الملف: key, order, title, minutes, summary, explain [فقرات], steps [{title, text}],
example {title, material, steps [..], result}, practice [{concept, variants [{q, choices [4], answer, why}] (ثلاث صيغ على الأقل)}].
(الصيغة القديمة {q, choices, answer, why} للسؤال الواحد ما زالت مقبولة.)

- لكل طالب صيغة من كل سؤال، وترتيب خيارات خاص به وبالسؤال (لا يكون الصحيح في الموضع نفسه للجميع).
- النجاح: سؤالان من ثلاثة على الأقل من أول محاولة (PASS_MARK). من لم ينجح يعيد الدرس بعد 24 ساعة بصيغ أخرى للأسئلة.
- الجواب لا يصل إلى المتصفح قبل الإجابة، ويُكشف بعد محاولتين خاطئتين.
"""

from __future__ import annotations

import hashlib
import json
import random
from datetime import timedelta, timezone
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.db import utcnow
from marsad.models import User
from marsad.models.classroom import ClassMember, CustomLesson, LessonProgress, TrainingClass

DIR = Path(__file__).with_name("lessons")
REQUIRED = ("key", "title", "explain", "example", "practice")
REVEAL_AFTER = 2  # يُكشف الجواب بعد محاولتين خاطئتين
PASS_MARK = 2  # من ثلاثة أسئلة، من أول محاولة
MIN_VARIANTS = 3
RETAKE_AFTER = timedelta(hours=24)


class LessonError(ValueError):
    pass


def _seed(*parts) -> int:
    return int(hashlib.sha256(":".join(str(p) for p in parts).encode()).hexdigest()[:12], 16)


def _check_q(q: dict, where: str) -> None:
    if not (isinstance(q.get("choices"), list) and len(q["choices"]) >= 2 and isinstance(q.get("answer"), int)
            and 0 <= q["answer"] < len(q["choices"]) and q.get("q")):
        raise LessonError(f"{where} يحتاج نص السؤال وخيارين على الأقل ورقم الجواب الصحيح")
    if len(set(q["choices"])) != len(q["choices"]):
        raise LessonError(f"{where}: خياران متطابقان")


def _validate(d: dict, name: str) -> dict:
    missing = [k for k in REQUIRED if not d.get(k)]
    if missing:
        raise LessonError(f"الدرس {name} ينقصه: {', '.join(missing)}")
    slots = []
    for i, q in enumerate(d["practice"]):
        variants = q.get("variants") if isinstance(q, dict) and "variants" in q else [q]
        for k, v in enumerate(variants):
            _check_q(v, f"الدرس {name}: السؤال {i + 1} (الصيغة {k + 1})")
        slots.append({"concept": q.get("concept", ""), "variants": variants})
    return {**d, "practice": slots}


@lru_cache(maxsize=1)
def _load() -> tuple[dict, ...]:
    out = []
    for f in sorted(DIR.glob("*.json")):
        out.append(_validate(json.loads(f.read_text(encoding="utf-8")), f.name))
    return tuple(sorted(out, key=lambda d: (d.get("order", 99), d["key"])))


def all_lessons() -> list[dict]:
    return list(_load())


def get(key: str) -> dict | None:
    """درس أصلي كما في ملفه (دون تعديلات المدير). لما يراه المستخدم: find()."""
    return next((d for d in _load() if d["key"] == key), None)


# ---------- الدروس المكتوبة داخل البرنامج (محرّر الدروس) ----------

MIN_QUESTIONS = 3  # النجاح سؤالان من ثلاثة: لا يقل الدرس عن ثلاثة أسئلة
EDITABLE = ("title", "minutes", "summary", "explain", "steps", "example", "practice")


def builtin_keys() -> set[str]:
    return {d["key"] for d in _load()}


def clean(data: dict, key: str) -> dict:
    """يتحقق من درس مكتوب في المحرّر ويعيده بالشكل الذي تقرؤه بقية الوحدة."""
    from marsad.text import clean_input

    if not isinstance(data, dict):
        raise LessonError("محتوى الدرس غير صالح")
    d = {k: data.get(k) for k in EDITABLE if data.get(k) is not None}
    d["title"] = clean_input(str(d.get("title") or ""))[:200]
    if not d["title"]:
        raise LessonError("اكتب عنوان الدرس")
    explain = d.get("explain") or []
    if isinstance(explain, str):
        explain = [p for p in (x.strip() for x in explain.split("\n\n")) if p]
    d["explain"] = [str(x).strip() for x in explain if str(x).strip()]
    if not d["explain"]:
        raise LessonError("اكتب فقرة شرح واحدة على الأقل")
    d["steps"] = [{"title": str(x.get("title", "")).strip(), "text": str(x.get("text", "")).strip()}
                  for x in (d.get("steps") or []) if isinstance(x, dict) and (x.get("title") or x.get("text"))]
    ex = d.get("example") or {}
    if not (isinstance(ex, dict) and (ex.get("material") or ex.get("title"))):
        raise LessonError("اكتب مثالًا للدرس: المادة على الأقل")
    d["example"] = {"title": str(ex.get("title", "")).strip(), "material": str(ex.get("material", "")).strip(),
                    "steps": [str(x).strip() for x in (ex.get("steps") or []) if str(x).strip()],
                    "result": str(ex.get("result", "")).strip()}
    prac = d.get("practice") or []
    if len(prac) < MIN_QUESTIONS:
        raise LessonError(f"الدرس يحتاج {MIN_QUESTIONS} أسئلة على الأقل (النجاح سؤالان من ثلاثة من أول محاولة)")
    slots = []
    for i, q in enumerate(prac):
        variants = q.get("variants") if isinstance(q, dict) and "variants" in q else [q]
        vs = []
        for v in variants or []:
            if not isinstance(v, dict):
                continue
            choices = [str(c).strip() for c in (v.get("choices") or []) if str(c).strip()]
            vs.append({"q": str(v.get("q", "")).strip(), "choices": choices, "answer": v.get("answer"),
                       "why": str(v.get("why", "")).strip()})
        if not vs:
            raise LessonError(f"السؤال {i + 1} بلا صيغة")
        slots.append({"concept": str((q or {}).get("concept", "")).strip(), "variants": vs})
    d["practice"] = slots
    try:
        m = int(d.get("minutes") or 10)
    except (TypeError, ValueError):
        m = 10
    d["minutes"] = max(1, min(m, 240))
    d["summary"] = str(d.get("summary") or "").strip()[:500]
    return _validate({**d, "key": key}, d["title"])


def _from_row(r: CustomLesson, base: dict | None = None) -> dict:
    key = r.builtin_key or r.key  # تعديل الدرس الأصلي يبقى بمفتاحه، فتبقى درجات الطلاب فيه
    d = _validate({**(r.data or {}), "key": key}, key)
    order = (base or {}).get("order", (r.data or {}).get("order", 50))
    return {**d, "order": order, "custom": r.builtin_key is None, "edited": r.builtin_key is not None,
            "scope": r.scope, "owner_id": r.owner_id, "row_id": r.id}


def _my_class_ids(db: Session, user: User) -> set[int]:
    ids = set(db.scalars(select(ClassMember.class_id).where(ClassMember.user_id == user.id)))
    ids |= set(db.scalars(select(TrainingClass.id).where(TrainingClass.teacher_id == user.id)))
    return ids


def catalog(db: Session, user: User | None = None, everything: bool = False) -> list[dict]:
    """الدروس كما يراها المستخدم: الأصلية بتعديلات المدير (والمخفي منها لا يظهر)، ثم دروس المدير للجميع،
    ودروس المدرّسين لطلاب صفوفهم. everything=True: كل الدروس القائمة (للمدير ولتحليل الأسئلة)."""
    rows = list(db.scalars(select(CustomLesson)))
    over = {r.builtin_key: r for r in rows if r.builtin_key}
    out = []
    for d in _load():
        r = over.get(d["key"])
        if r is not None and r.hidden:
            continue
        out.append(_from_row(r, d) if r is not None and r.data else d)
    mine = _my_class_ids(db, user) if user is not None and not everything else set()
    for r in rows:
        if r.builtin_key or r.hidden:
            continue
        if everything or r.scope == "all" or (user is not None and r.owner_id == user.id) or (set(r.class_ids or []) & mine):
            try:
                out.append(_from_row(r))
            except LessonError:
                continue
    return sorted(out, key=lambda d: (d.get("order", 99), d["key"]))


def find(db: Session, user: User | None, key: str) -> dict | None:
    return next((d for d in catalog(db, user) if d["key"] == key), None)


def variant_index(d: dict, user_id: int, qi: int, rnd: int) -> int:
    """صيغة السؤال qi للطالب في الجولة rnd: تختلف من جولة إلى التي بعدها."""
    n = len(d["practice"][qi]["variants"])
    return (_seed("v", user_id, d["key"], qi) + rnd) % n


def question(d: dict, user_id: int, qi: int, rnd: int = 0, v: int | None = None) -> dict:
    """السؤال كما يراه الطالب: الصيغة المختارة، وخياراتها بترتيب خاص بالطالب والسؤال والجولة.
    order[j] = رقم الخيار الأصلي في الموضع j (لتحليل الأسئلة بأرقام ثابتة)."""
    slot = d["practice"][qi]
    if v is None or not 0 <= v < len(slot["variants"]):  # عُدّل الدرس بعد أن أجاب الطالب: صيغة قائمة
        v = variant_index(d, user_id, qi, rnd)
    base = slot["variants"][v]
    order = list(range(len(base["choices"])))
    random.Random(_seed("o", user_id, d["key"], qi, rnd, v)).shuffle(order)
    return {"q": base["q"], "choices": [base["choices"][j] for j in order], "answer": order.index(base["answer"]),
            "why": base.get("why", ""), "v": v, "order": order, "concept": slot.get("concept", "")}


def practice_for(d: dict, user_id: int, p: LessonProgress | None) -> list[dict]:
    rnd = p.round if p else 0
    answers = (p.answers if p else None) or {}
    return [question(d, user_id, i, rnd, (answers.get(str(i)) or {}).get("v")) for i in range(len(d["practice"]))]


def public(d: dict, user_id: int = 0, p: LessonProgress | None = None) -> dict:
    """الدرس دون أجوبة التمرين وتعليلها، بصيغ الطالب وترتيب خياراته."""
    qs = practice_for(d, user_id, p)
    return {**{k: v for k, v in d.items() if k != "practice"}, "practice": [{"q": q["q"], "choices": q["choices"]} for q in qs]}


def progress(db: Session, user: User) -> dict[str, LessonProgress]:
    return {p.lesson_key: p for p in db.scalars(select(LessonProgress).where(LessonProgress.user_id == user.id))}


def _aware(dt):
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def check(db: Session, user: User, key: str, qi: int, choice: int) -> dict:
    d = find(db, user, key)
    if d is None:
        raise LessonError("الدرس غير موجود")
    if not 0 <= qi < len(d["practice"]):
        raise LessonError("السؤال غير موجود")
    p = db.scalar(select(LessonProgress).where(LessonProgress.user_id == user.id, LessonProgress.lesson_key == key))
    if p is None:
        p = LessonProgress(user_id=user.id, lesson_key=key, answers={}, round=0, round_started_at=utcnow(), history=[])
        db.add(p)
    answers = dict(p.answers or {})
    prev = answers.get(str(qi)) or {}
    q = question(d, user.id, qi, p.round or 0, prev.get("v"))
    if not 0 <= choice < len(q["choices"]):
        raise LessonError("اختر أحد الخيارات")
    correct = choice == q["answer"]
    if prev.get("solved") or prev.get("revealed"):
        # حُلّ أو كُشف جوابه من قبل: التحقق يُعرض دون أن يغيّر الدرجة
        return {"correct": correct, "answer": q["answer"], "why": q["why"], "revealed": True,
                "completed": p.completed_at is not None, "solved": _solved(answers), "total": len(d["practice"]),
                "tries": prev.get("tries", 0), **_status(p, d)}
    tries = int(prev.get("tries", 0)) + 1
    revealed = not correct and tries >= REVEAL_AFTER
    answers[str(qi)] = {"first": prev["first"] if prev else correct, "solved": correct, "revealed": revealed, "tries": tries,
                        "v": q["v"], "fc": prev.get("fc", q["order"][choice])}  # fc: أول خيار اختاره (برقمه الأصلي)
    p.answers = answers
    done = all(answers.get(str(i), {}).get("solved") or answers.get(str(i), {}).get("revealed") for i in range(len(d["practice"])))
    if done and p.completed_at is None:
        now = utcnow()
        p.completed_at = now
        first = sum(1 for a in answers.values() if a.get("first"))
        p.best_first = max(p.best_first or 0, first)
        if first >= PASS_MARK and p.passed_at is None:
            p.passed_at = now
        p.history = [*(p.history or []), {"round": p.round or 0, "first_try": first, "completed_at": now.isoformat()}]
    db.flush()
    out = {"correct": correct, "completed": p.completed_at is not None, "solved": _solved(answers), "total": len(d["practice"]),
           "tries": tries, "revealed": revealed or correct, **_status(p, d)}
    if correct or revealed:  # الجواب وتعليله بعد إصابة أو بعد محاولتين خاطئتين، لا من أول خطأ
        out.update({"answer": q["answer"], "why": q["why"]})
    else:
        out["hint"] = "ليس هذا. فكّر مرة أخرى؛ ستظهر الإجابة وتعليلها بعد المحاولة الثانية."
    return out


def retake_at(p: LessonProgress | None):
    """متى يستطيع الطالب إعادة الدرس بأسئلة بديلة: بعد 24 ساعة من إتمام جولة لم ينجح فيها. None إن لم يلزم."""
    if p is None or p.completed_at is None or p.passed_at is not None:
        return None
    return _aware(p.completed_at) + RETAKE_AFTER


def retake(db: Session, user: User, key: str) -> LessonProgress:
    d = find(db, user, key)
    if d is None:
        raise LessonError("الدرس غير موجود")
    p = db.scalar(select(LessonProgress).where(LessonProgress.user_id == user.id, LessonProgress.lesson_key == key))
    if p is None or p.completed_at is None:
        raise LessonError("أكمل الدرس أولًا.")
    if p.passed_at is not None:
        raise LessonError("نجحت في هذا الدرس من قبل.")
    at = retake_at(p)
    if at and utcnow() < at:
        from marsad.core.exports import context, fmt_dt

        raise LessonError(f"تستطيع إعادة الدرس بأسئلة جديدة بعد {fmt_dt(at, context(db).tz)}. راجع شرح الدرس حتى ذلك الوقت.")
    p.round = (p.round or 0) + 1
    p.answers, p.completed_at, p.round_started_at = {}, None, utcnow()
    db.flush()
    return p


def _solved(answers: dict) -> int:
    return sum(1 for a in answers.values() if a.get("solved"))


def _status(p: LessonProgress | None, d: dict) -> dict:
    at = retake_at(p)
    return {"passed": bool(p and p.passed_at), "pass_mark": PASS_MARK, "best_first": (p.best_first or 0) if p else 0,
            "round": (p.round or 0) if p else 0, "retake_at": at.isoformat() if at else None,
            "can_retake": bool(at and utcnow() >= at)}


def summary(p: LessonProgress | None, d: dict) -> dict:
    """solved: ما أصابه (ولو بعد محاولة)؛ first_try: ما أصابه من أول محاولة في الجولة الحالية؛ best_first: أفضل جولة،
    وهي درجة الدرس في الشهادة؛ passed: سؤالان من ثلاثة على الأقل من أول محاولة."""
    answers = (p.answers if p else None) or {}
    total = len(d["practice"])
    first = sum(1 for a in answers.values() if a.get("first"))
    return {"solved": _solved(answers), "total": total, "answered": sum(1 for a in answers.values() if a.get("solved") or a.get("revealed")),
            "first_try": first, "completed_at": p.completed_at.isoformat() if p and p.completed_at else None, **_status(p, d)}


def item_analysis(db: Session, user_ids: list[int]) -> list[dict]:
    """لكل سؤال في كل درس (بكل صيغه): نسبة الإجابة الصحيحة من أول محاولة، وأكثر خيار خاطئ اختاره الطلاب أولًا."""
    from collections import Counter

    rows = list(db.scalars(select(LessonProgress).where(LessonProgress.user_id.in_(user_ids or [0])))) if user_ids else []
    by_key: dict[str, list[LessonProgress]] = {}
    for p in rows:
        by_key.setdefault(p.lesson_key, []).append(p)
    out = []
    for d in catalog(db, everything=True):
        qs = []
        for i, slot in enumerate(d["practice"]):
            n = ok = 0
            wrong: Counter = Counter()
            for p in by_key.get(d["key"], []):
                a = (p.answers or {}).get(str(i))
                if not a:
                    continue
                n += 1
                ok += bool(a.get("first"))
                if not a.get("first") and a.get("fc") is not None:
                    vi0 = a.get("v") or 0
                    vi0 = vi0 if vi0 < len(slot["variants"]) else 0
                    v = slot["variants"][vi0]
                    if 0 <= a["fc"] < len(v["choices"]):
                        wrong[(vi0, a["fc"])] += 1
            top = wrong.most_common(1)
            common = None
            if top:
                (vi, ci), c = top[0]
                common = {"choice": slot["variants"][vi]["choices"][ci], "question": slot["variants"][vi]["q"], "n": c}
            qs.append({"n": i + 1, "concept": slot.get("concept", ""), "answered": n, "first_try_pct": round(100 * ok / n) if n else None,
                       "common_wrong": common})
        out.append({"key": d["key"], "title": d["title"], "questions": qs})
    return out
