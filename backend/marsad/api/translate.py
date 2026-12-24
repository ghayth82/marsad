"""«ترجم»: ترجمة مادة مرصودة أو دليل بالمساعد الذكي، تُحفظ معها ويُعرض الأصل والترجمة جنبًا إلى جنب."""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from marsad.api.deps import current_user
from marsad.audit import record
from marsad.db import get_db, utcnow
from marsad.desk import translate as svc
from marsad.engines import service as engines
from marsad.models import User
from marsad.models.desk import Translation
from marsad.models.engines import EngineBatch
from marsad.rbac.service import effective_permissions

router = APIRouter(prefix="/api/translate", tags=["translate"])
NO_PERM = "الترجمة بالمساعد الذكي تحتاج صلاحية «استخدام محركات الذكاء الاصطناعي». اطلبها من المدير."


def _check_view(db: Session, user: User, kind: str, tid: int) -> None:
    perms = effective_permissions(user)
    if kind == "item":
        if "monitor.view" not in perms and not {"claims.create", "verdicts.approve", "cases.create"} & perms:
            raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
    elif kind == "evidence":
        from marsad.models.claims import Evidence

        e = db.get(Evidence, tid)
        if e is None:
            raise HTTPException(404, "هذا الدليل غير موجود.")
        if e.claim_id:
            if not {"monitor.view", "claims.create", "verdicts.propose", "verdicts.approve"} & perms:
                raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
        elif e.case_id:
            from marsad.api.cases import _case

            _case(db, e.case_id, user)
    else:
        raise HTTPException(404, "غير موجود")


def status_for(db: Session, user: User) -> dict:
    if "engines.use" not in effective_permissions(user):
        return {"ready": False, "can_run": False, "message": NO_PERM}
    st = engines.get_engine_settings(db)
    if not st.get("enabled", True):
        return {"ready": False, "can_run": True,
                "message": "المساعد الذكي متوقف الآن، فلا ترجمة. يشغّله مدير البرنامج من «الإعدادات ← المساعد الذكي»."}
    try:
        engines.resolve_engines(db, "translate", None, None, None)
    except engines.EngineError:
        return {"ready": False, "can_run": True,
                "message": "المساعد الذكي غير جاهز: لم تُختر خدمة بعد، فلا ترجمة. يُعدّه مدير البرنامج من «الإعدادات ← المساعد الذكي» في دقيقة."}
    return {"ready": True, "can_run": True, "message": "", "mode": st.get("mode", "single")}


@router.get("/status")
def status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return status_for(db, user)


@router.get("/{kind}/{tid}")
def get_translation(kind: str, tid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _check_view(db, user, kind, tid)
    src = svc.source_text(db, kind, tid)
    if src is None:
        raise HTTPException(404, "غير موجود")
    t = svc.latest(db, kind, tid)
    if t is not None and t.status == "pending":
        svc.resolve(db, t)
        db.commit()
    lang = svc.detect(src[0])
    return {"source_lang": lang, "source_lang_ar": svc.lang_ar(lang), "needs": bool(src[0].strip()) and lang != "ar",
            "translation": svc.view(db, t), "assistant": status_for(db, user), "targets": svc.TARGETS}


class RunIn(BaseModel):
    target: str = "ar"
    cloud_reason: str | None = None  # سبب إرسال نص من تحقيق إلى خدمة سحابية (إن سمح المدير بذلك)


@router.post("/{kind}/{tid}")
def run(kind: str, tid: int, body: RunIn, bg: BackgroundTasks, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _check_view(db, user, kind, tid)
    if "engines.use" not in effective_permissions(user):
        raise HTTPException(403, NO_PERM)
    src = svc.source_text(db, kind, tid)
    if src is None:
        raise HTTPException(404, "غير موجود")
    current = svc.latest(db, kind, tid)
    if current is not None and current.status == "pending":
        svc.resolve(db, current)
        if current.status == "pending":  # ترجمة جارية: لا نبدأ طلبًا مكررًا يدفع كلفته مرتين
            db.commit()
            return svc.view(db, current)
    text = src[0].strip()
    if not text:
        raise HTTPException(422, "لا نص محفوظ هنا لترجمته. افتح الرابط الأصلي وانسخ النص إلى دليل.")
    target = body.target if body.target in svc.TARGETS else "ar"
    lang = svc.detect(text)
    if lang == target:
        # «النص بالعربية أصلًا»: الباء متصلة بأداة التعريف (لا «بـالعربية»)
        raise HTTPException(422, f"النص {lang_in(svc.lang_ar(lang))} أصلًا؛ لا حاجة لترجمته.")
    truncated = len(text) > svc.MAX_CHARS
    original = text[:svc.MAX_CHARS]
    case_id = None
    if kind == "evidence":
        from marsad.models.claims import Evidence

        case_id = getattr(db.get(Evidence, tid), "case_id", None)
    try:
        b = engines.create_batch(db, user, "translate", {"text": original, "target": svc.TARGETS[target]},
                                 case_id=case_id, private=True, cloud_reason=body.cloud_reason)
    except engines.NeedsReason as e:
        from fastapi.responses import JSONResponse

        db.rollback()
        return JSONResponse({"detail": str(e), "needs_reason": True}, status_code=409)
    except engines.EngineError as e:
        raise HTTPException(422, f"تعذّرت الترجمة: {e}") from None
    t = Translation(kind=kind, target_id=tid, source_lang=lang, target_lang=target, original=original, batch_id=b.id,
                    status="pending", truncated=truncated, created_by=user.id)
    db.add(t)
    db.flush()
    record(db, user, "translate.run", kind, tid, None, {"batch_id": b.id, "lang": lang})
    db.commit()
    bg.add_task(engines.execute_batch, b.id)
    return svc.view(db, t)


class ChooseIn(BaseModel):
    run_id: int | None = None
    text: str | None = None


@router.post("/{kind}/{tid}/choose")
def choose(kind: str, tid: int, body: ChooseIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """الصحفي يختار ترجمة من بين ترجمات المحركات، أو يعدّل الترجمة ويحفظها."""
    _check_view(db, user, kind, tid)
    if not {"engines.use", "claims.create"} & effective_permissions(user):
        raise HTTPException(403, "حفظ الترجمة أو تعديلها يحتاج صلاحية «استخدام محركات الذكاء الاصطناعي» أو «إنشاء ادعاء». اطلبها من المدير.")
    t = svc.latest(db, kind, tid)
    if t is None or t.status not in ("choose", "ready"):
        raise HTTPException(409, "لا ترجمة جاهزة للاختيار. اضغط «ترجم» أولًا.")
    b = db.get(EngineBatch, t.batch_id) if t.batch_id else None
    text, engine, source = None, "", "manual"
    if body.run_id is not None:
        c = next((c for c in (svc.candidates(b) if b else []) if c["run_id"] == body.run_id), None)
        if c is None:
            raise HTTPException(404, "هذه الترجمة غير موجودة.")
        text, engine, source = c["text"], c["engine"], "engine"
    if body.text is not None:
        if not body.text.strip():
            raise HTTPException(422, "الترجمة فارغة.")
        if text is None or body.text.strip() != text.strip():
            engine = f"{engine} (عدّلها {user.full_name or 'الصحفي'})" if engine else f"عدّلها {user.full_name or 'الصحفي'}"
            source = "manual"
        text = body.text.strip()[:60000]
    if text is None:
        raise HTTPException(422, "اختر ترجمة أو اكتبها.")
    t.translated, t.engine, t.status, t.chosen_by, t.updated_at = text, engine[:200], "ready", user.id, utcnow()
    if b is not None and b.status == "done":
        try:
            engines.decide(db, user, b, {"translation": text, "source_lang": t.source_lang}, source)
        except engines.EngineError:
            pass
    record(db, user, "translate.choose", kind, tid, None, {"translation_id": t.id, "source": source})
    db.commit()
    return svc.view(db, t)


def lang_in(name: str) -> str:
    """«العربية» ← «بالعربية»، واسم بلا «ال» ← «بلغة …»."""
    return f"ب{name}" if name.startswith("ال") else f"بلغة «{name}»"
