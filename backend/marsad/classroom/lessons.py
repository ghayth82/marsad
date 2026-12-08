"""الدروس التفاعلية: محتواها ملفات JSON في مجلد lessons/ بجانب هذا الملف، تُحرَّر دون تغيير الكود.

بنية الملف: key, order, title, minutes, summary, explain [فقرات], steps [{title, text}],
example {title, material, steps [..], result}, practice [{q, choices [4], answer (رقم الخيار الصحيح من 0), why}].

الخيارات تُعرض بترتيب ثابت مخلوط (حتى لا يكون الصحيح في الموضع نفسه دائمًا)، والجواب لا يصل إلى المتصفح قبل الإجابة.
"""

from __future__ import annotations

import hashlib
import json
import random
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.db import utcnow
from marsad.models import User
from marsad.models.classroom import LessonProgress

DIR = Path(__file__).with_name("lessons")
REQUIRED = ("key", "title", "explain", "example", "practice")


REVEAL_AFTER = 2  # يُكشف الجواب بعد محاولتين خاطئتين


class LessonError(ValueError):
    pass


def _shuffle(key: str, i: int, q: dict) -> dict:
    order = list(range(len(q["choices"])))
    random.Random(int(hashlib.sha256(f"{key}:{i}".encode()).hexdigest()[:8], 16)).shuffle(order)
    return {**q, "choices": [q["choices"][j] for j in order], "answer": order.index(q["answer"])}


def _validate(d: dict, name: str) -> dict:
    missing = [k for k in REQUIRED if not d.get(k)]
    if missing:
        raise LessonError(f"الدرس {name} ينقصه: {', '.join(missing)}")
    for i, q in enumerate(d["practice"]):
        if not (isinstance(q.get("choices"), list) and len(q["choices"]) >= 2 and isinstance(q.get("answer"), int)
                and 0 <= q["answer"] < len(q["choices"])):
            raise LessonError(f"الدرس {name}: السؤال {i + 1} يحتاج خيارين على الأقل ورقم الجواب الصحيح")
    return {**d, "practice": [_shuffle(d["key"], i, q) for i, q in enumerate(d["practice"])]}


@lru_cache(maxsize=1)
def _load() -> tuple[dict, ...]:
    out = []
    for f in sorted(DIR.glob("*.json")):
        out.append(_validate(json.loads(f.read_text(encoding="utf-8")), f.name))
    return tuple(sorted(out, key=lambda d: (d.get("order", 99), d["key"])))


def all_lessons() -> list[dict]:
    return list(_load())


def get(key: str) -> dict | None:
    return next((d for d in _load() if d["key"] == key), None)


def public(d: dict) -> dict:
    """الدرس دون أجوبة التمرين وتعليلها."""
    return {**d, "practice": [{"q": q["q"], "choices": q["choices"]} for q in d["practice"]]}


def progress(db: Session, user: User) -> dict[str, LessonProgress]:
    return {p.lesson_key: p for p in db.scalars(select(LessonProgress).where(LessonProgress.user_id == user.id))}


def check(db: Session, user: User, key: str, qi: int, choice: int) -> dict:
    d = get(key)
    if d is None:
        raise LessonError("الدرس غير موجود")
    if not 0 <= qi < len(d["practice"]):
        raise LessonError("السؤال غير موجود")
    q = d["practice"][qi]
    if not 0 <= choice < len(q["choices"]):
        raise LessonError("اختر أحد الخيارات")
    p = db.scalar(select(LessonProgress).where(LessonProgress.user_id == user.id, LessonProgress.lesson_key == key))
    if p is None:
        p = LessonProgress(user_id=user.id, lesson_key=key, answers={})
        db.add(p)
    correct = choice == q["answer"]
    answers = dict(p.answers or {})
    prev = answers.get(str(qi)) or {}
    if prev.get("solved") or prev.get("revealed"):
        # حُلّ أو كُشف جوابه من قبل: التحقق يُعرض دون أن يغيّر الدرجة
        return {"correct": correct, "answer": q["answer"], "why": q["why"], "revealed": True,
                "completed": p.completed_at is not None, "solved": _solved(answers), "total": len(d["practice"]), "tries": prev.get("tries", 0)}
    tries = int(prev.get("tries", 0)) + 1
    revealed = not correct and tries >= REVEAL_AFTER
    answers[str(qi)] = {"first": prev["first"] if prev else correct, "solved": correct, "revealed": revealed, "tries": tries}
    p.answers = answers
    done = all(answers.get(str(i), {}).get("solved") or answers.get(str(i), {}).get("revealed") for i in range(len(d["practice"])))
    if done and p.completed_at is None:
        p.completed_at = utcnow()
    db.flush()
    out = {"correct": correct, "completed": p.completed_at is not None, "solved": _solved(answers), "total": len(d["practice"]),
           "tries": tries, "revealed": revealed or correct}
    if correct or revealed:  # الجواب وتعليله بعد إصابة أو بعد محاولتين خاطئتين، لا من أول خطأ
        out.update({"answer": q["answer"], "why": q["why"]})
    else:
        out["hint"] = "ليس هذا. فكّر مرة أخرى؛ ستظهر الإجابة وتعليلها بعد المحاولة الثانية."
    return out


def _solved(answers: dict) -> int:
    return sum(1 for a in answers.values() if a.get("solved"))


def summary(p: LessonProgress | None, d: dict) -> dict:
    """solved: ما أصابه (ولو بعد محاولة)؛ first_try: ما أصابه من أول محاولة، وهو درجة الدرس في الشهادة."""
    answers = (p.answers if p else None) or {}
    total = len(d["practice"])
    first = sum(1 for a in answers.values() if a.get("first"))
    return {"solved": _solved(answers), "total": total, "answered": sum(1 for a in answers.values() if a.get("solved") or a.get("revealed")),
            "first_try": first, "completed_at": p.completed_at.isoformat() if p and p.completed_at else None}
