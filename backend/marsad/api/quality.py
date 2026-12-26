"""«الإدارة ← جودة التحليل العربي»: فحص القواعد العربية على العيّنة المضمّنة وأمثلة غرفة الأخبار، وحد المعنى لكل نموذج،
والتعلّم من قرارات المكتب، وكلمات العامية الجديدة، وأرشيف أحكام منصات التحقق. كله دون شبكة، ولا يتغير شيء وحده."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from marsad import quality
from marsad.api.deps import require
from marsad.audit import record
from marsad.db import get_db
from marsad.models import EvalExample, User

router = APIRouter(prefix="/api", tags=["quality"])
ADMIN = require("system.manage")
WORK = require("claims.create")


@router.get("/admin/quality")
def overview(_: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad import eval as ev
    from marsad import factcheck_archive, semantic, worthiness_model

    sem = semantic.status(db)
    return {"tasks": ev.TASKS_AR, "history": quality.history(db), "examples": quality.example_counts(db),
            "example_tasks": list(ev.EXAMPLE_TASKS), "gold_version": ev.GOLD_VERSION, "baseline": ev.baseline(),
            "semantic": {k: sem.get(k) for k in ("enabled", "model", "threshold", "model_threshold", "threshold_custom", "ready",
                                                 "reason", "query_prompt")},
            "desk_learning": worthiness_model.state(db), "archive": factcheck_archive.stats(db),
            "regions": list(quality.REGIONS), "rules": quality.rule_precision(db)}


class RunIn(BaseModel):
    ocr: bool = False


@router.post("/admin/quality/run")
def run(body: RunIn, user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    """«شغّل الفحص»: العيّنة المضمّنة وأمثلة غرفة الأخبار (بضع ثوانٍ؛ قراءة الصور اختيارية لأنها أبطأ)."""
    out = quality.run(db, user, skip_ocr=not body.ocr)
    db.commit()
    return out


@router.get("/admin/quality/examples")
def examples(_: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from sqlalchemy import select

    rows = db.scalars(select(EvalExample).order_by(EvalExample.id.desc()).limit(500))
    return [{"id": x.id, "task": x.task, "text": x.text, "expected": x.expected, "note": x.note, "at": x.created_at.isoformat()}
            for x in rows]


@router.delete("/admin/quality/examples/{eid}")
def delete_example(eid: int, user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    x = db.get(EvalExample, eid)
    if x is None:
        raise HTTPException(404, "المثال غير موجود")
    db.delete(x)
    record(db, user, "quality.example_delete", "eval_example", str(eid), None, {"task": x.task})
    db.commit()
    return {"ok": True}


class ExampleIn(BaseModel):
    task: str
    text: str = Field(min_length=3, max_length=4000)
    expected: dict = {}
    note: str = Field("", max_length=500)
    confirm: bool = False


@router.post("/quality/examples")
def add_example(body: ExampleIn, user: User = Depends(WORK), db: Session = Depends(get_db)):
    """«أضف كمثال للفحص»: الصحفي يكتب الجواب الصحيح لخطأ رآه. لا يُحفظ إلا بتأكيده، وبعد حذف بيانات الأشخاص."""
    if not body.confirm:
        raise HTTPException(422, "أكّد أولًا: يُحفظ المثال على هذا الجهاز بعد حذف الأرقام والأسماء الخاصة، ويستطيع المدير حذفه.")
    try:
        eid = quality.add_example(db, user, body.task, body.text, body.expected, body.note)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return {"id": eid, "message": "حُفظ المثال. يدخل في «جودة التحليل العربي» عند التشغيل القادم."}


@router.post("/admin/quality/calibrate")
def calibrate(_: User = Depends(ADMIN), db: Session = Depends(get_db)):
    """«احسب أفضل حد لهذا النموذج»: اقتراح فقط، والمدير يطبّقه."""
    from marsad import semantic

    return semantic.calibrate(db)


class ThresholdIn(BaseModel):
    threshold: float | None = None
    reset: bool = False


@router.post("/admin/quality/threshold")
def set_threshold(body: ThresholdIn, user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad import semantic

    try:
        cfg = semantic.save_config(db, user, {"threshold_reset": True} if body.reset else {"threshold": body.threshold})
    except (ValueError, TypeError) as e:
        raise HTTPException(422, str(e)) from None
    record(db, user, "quality.threshold", "semantic", cfg["model"], None,
           {"threshold": semantic.threshold_of(cfg), "custom": bool(cfg.get("threshold_custom"))})
    db.commit()
    return {"threshold": semantic.threshold_of(cfg), "custom": bool(cfg.get("threshold_custom"))}


class LearnIn(BaseModel):
    on: bool | None = None
    train: bool = False
    reset: bool = False


@router.post("/admin/quality/desk-learning")
def desk_learning(body: LearnIn, user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    """«تعلّم من قرارات المكتب»: يشغّله المدير بعد 300 مثال؛ «درّبه الآن» و«ابدأ من جديد»."""
    from marsad import worthiness_model as wm

    model = wm.train(db) if body.train else None
    st = wm.save(db, user, on=body.on, model=model, reset=body.reset)
    record(db, user, "quality.desk_learning", "worthiness", "desk", None,
           {"on": st["on"], "trained": bool(model), "reset": body.reset, "labels": st["labels"]})
    db.commit()
    return st


@router.get("/admin/quality/dialect-suggestions")
def dialect_suggestions(_: User = Depends(ADMIN), db: Session = Depends(get_db)):
    return {"words": quality.dialect_suggestions(db)}


class WordIn(BaseModel):
    word: str = Field(min_length=1, max_length=30)
    msa: str = Field("", max_length=40)
    region: str = "عامة"


@router.post("/admin/quality/dialect")
def add_word(body: WordIn, user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    try:
        out = quality.add_word(db, user, body.word, body.msa, body.region)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return out
