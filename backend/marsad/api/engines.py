"""واجهة بوابة المحركات (الشاشة 13 وبطاقة المقارنة والقرار)."""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad import crypto
from marsad.api.deps import current_user, require
from marsad.audit import record
from marsad.db import get_db
from marsad.engines import prompts
from marsad.engines import service as svc
from marsad.engines.providers import PROVIDERS, ProviderError, complete, list_models
from marsad.models import User
from marsad.models.engines import Engine, EngineBatch, EngineDecision
from marsad.rbac.service import has_permission

router = APIRouter(prefix="/api/engines", tags=["engines"])
use = require("engines.use")
manage = require("engines.manage")


def _fail(e: Exception, code: int = 409):
    raise HTTPException(code, str(e)) from None


def _engine(db: Session, eid: int) -> Engine:
    e = db.get(Engine, eid)
    if e is None:
        raise HTTPException(404, "المحرك غير موجود")
    return e


# ---------- المحركات ----------

@router.get("/providers")
def providers(_: User = Depends(use)):
    return [{"key": k, **v} for k, v in PROVIDERS.items()]


@router.get("/catalog")
def engine_catalog(refresh: bool = False, _: User = Depends(use), db: Session = Depends(get_db)):
    """كل ما يُعرض قبل الاختيار: بطاقات المزوّدين، والنماذج المحلية بمتطلباتها وملاءمتها للجهاز وحالة تنزيلها."""
    from marsad.engines import local
    from marsad.engines.info import PROVIDER_INFO

    hw = local.hardware(refresh)
    active = {e.model: e.id for e in db.scalars(select(Engine).where(Engine.provider == "local"))}
    models = []
    cat = local.catalog()
    for m in cat:
        models.append({**m, "installed": local.installed(m), "download": local.download_state(m["id"]),
                       "fit": local.fit(m, hw), "engine_id": active.get(m["id"]), "loaded": local.RUNNER.current == m["id"]})
    return {"hardware": hw, "providers": PROVIDER_INFO, "local": models, "recommended": local.recommend(hw, cat)}


def _local_or_400(fn, *a):
    from marsad.engines.local import LocalError

    try:
        return fn(*a)
    except LocalError as e:
        raise HTTPException(400, str(e)) from None


@router.post("/local/{mid}/download")
def local_download(mid: str, actor: User = Depends(manage), db: Session = Depends(get_db)):
    from marsad.engines import local
    from marsad.ops import netstate

    if netstate.metered(db):  # «اتصال محدود»: لا تنزيل نماذج (غيغابايتات) على باقة الهاتف
        raise HTTPException(409, "الاتصال محدود الآن (إنترنت من الهاتف أو باقة)، والنموذج حجمه غيغابايتات. نزّله حين تتصل بشبكة "
                                 "غير محدودة، أو أوقف «اتصال محدود» من «الإدارة ← صحة النظام».")
    st = _local_or_400(local.start_download, mid)
    record(db, actor, "engine.local_download", "model", mid, None, None)
    db.commit()
    return st


@router.post("/local/{mid}/cancel")
def local_cancel(mid: str, _: User = Depends(manage)):
    from marsad.engines import local

    local.cancel_download(mid)
    return {"ok": True}


@router.delete("/local/{mid}")
def local_remove(mid: str, actor: User = Depends(manage), db: Session = Depends(get_db)):
    """يحذف ملف النموذج من القرص (ويبقى في القائمة ليُنزَّل متى شئت). المحرك المرتبط به يُعطَّل."""
    from marsad.engines import local

    _local_or_400(local.remove, mid)
    for e in db.scalars(select(Engine).where(Engine.provider == "local", Engine.model == mid)):
        e.enabled = False
    record(db, actor, "engine.local_remove", "model", mid, None, None)
    db.commit()
    return {"ok": True}


@router.post("/local/{mid}/activate")
def local_activate(mid: str, actor: User = Depends(manage), db: Session = Depends(get_db)):
    """يجعل النموذج المنزَّل محركًا يُختار للمهام ويُقارن بغيره (دون مفتاح ولا كلفة)."""
    from marsad.engines import local

    m = _local_or_400(local.get, mid)
    if not local.installed(m):
        raise HTTPException(400, "نزّل النموذج أولًا")
    e = db.scalar(select(Engine).where(Engine.provider == "local", Engine.model == mid))
    if not e:
        e = Engine(name=f"{m['name']} (محلي)", provider="local", model=mid, local=True, price_in=0, price_out=0)
        db.add(e)
    e.enabled = True
    db.flush()
    record(db, actor, "engine.local_activate", "engine", str(e.id), None, {"model": mid})
    db.commit()
    return {"engine_id": e.id}


@router.post("/local/unload")
def local_unload(_: User = Depends(manage)):
    """يُفرغ الذاكرة من النموذج المحمّل (يُحمَّل من جديد عند أول طلب)."""
    from marsad.engines import local

    local.RUNNER.stop()
    return {"ok": True}


@router.get("/tasks")
def tasks(_: User = Depends(use)):
    return [{"key": k, "name": v["name"], "version": v["version"]} for k, v in prompts.PROMPTS.items()] + [
        {"key": "labels", "verdicts": prompts.VERDICT_LABELS, "evidence": prompts.EVIDENCE_GRADES}]


MONEY_FIELDS = ("price_in", "price_out", "monthly_limit_usd", "effective_limit_usd", "spent_usd")


@router.get("")
def list_engines(user: User = Depends(use), db: Session = Depends(get_db)):
    acc = svc.accuracy(db)
    engines = [svc.engine_public(db, e, acc) for e in db.scalars(select(Engine).order_by(Engine.id))]
    st = svc.get_engine_settings(db)
    if not has_permission(user, "engines.manage"):  # الكلفة وحدود الإنفاق لمن يدير المحركات فقط
        engines = [{k: v for k, v in e.items() if k not in MONEY_FIELDS} for e in engines]
        st = {k: v for k, v in st.items() if k != "default_limit_usd"}
    return {"engines": engines, "settings": st, "accuracy": acc}


class EngineIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    provider: str
    model: str = Field(min_length=1)
    base_url: str = ""
    api_key: str | None = None  # يُكتب فقط ولا يُقرأ أبدًا؛ "" يحذفه
    price_in: float | None = Field(None, ge=0)
    price_out: float | None = Field(None, ge=0)
    monthly_limit_usd: float | None = Field(None, ge=0)
    enabled: bool = True
    options: dict | None = None  # غير مرسَل = يبقى كما هو (نموذج «تعديل» لا يرسله فلا تُمحى خيارات المزوّد)
    # "catalog": السعر كما ملأته قائمة الأسعار العامة دون تعديل؛ "manual": أدخله المدير؛ غير مرسَل = يُستنتج
    price_source: str | None = None
    context_limit: int | None = Field(None, ge=1)
    output_limit: int | None = Field(None, ge=1)


def _apply(db: Session, e: Engine, body: EngineIn) -> None:
    if body.provider not in PROVIDERS:
        raise HTTPException(422, "مزوّد غير معروف")
    from marsad.engines import catalog

    local = PROVIDERS[body.provider]["local"]
    pin, pout, source, date = body.price_in, body.price_out, "manual", ""
    row = None if local else catalog.lookup(db, body.provider, body.model.strip(), body.base_url.strip())
    if not local and (pin is None or pout is None) and row and row.get("in") is not None and row.get("out") is not None:
        pin, pout = (pin if pin is not None else row["in"]), (pout if pout is not None else row["out"])
        source = "catalog" if (body.price_in is None and body.price_out is None) else "manual"
    elif not local and row and body.price_source == "catalog" and pin == row.get("in") and pout == row.get("out"):
        source = "catalog"  # ملأتها القائمة ولم يغيّرها المدير
    if source == "catalog":
        date = (row or {}).get("date", "")
    if not local and body.enabled and (pin is None or pout is None):
        raise HTTPException(422, "أدخل سعر المحرك (لكل مليون رمز) ليُحسب حد الإنفاق، أو احفظه معطّلًا. "
                                 "هذا النموذج ليس في قائمة الأسعار العامة.")
    e.name, e.provider, e.model, e.base_url = body.name.strip(), body.provider, body.model.strip(), body.base_url.strip()
    e.local, e.price_in, e.price_out = local, pin, pout
    e.price_source, e.price_date = ("" if local or pin is None else source), date
    e.context_limit, e.output_limit = body.context_limit, body.output_limit
    e.monthly_limit_usd, e.enabled = body.monthly_limit_usd, body.enabled
    if body.options is not None:
        e.options = body.options
    elif e.options is None:
        e.options = {}
    if body.api_key is not None:
        if body.api_key.strip():
            e.api_key_enc, e.api_key_hint = crypto.encrypt(body.api_key.strip()), crypto.mask(body.api_key.strip())
        else:
            e.api_key_enc, e.api_key_hint = None, ""


@router.post("")
def create_engine(body: EngineIn, actor: User = Depends(manage), db: Session = Depends(get_db)):
    e = Engine(name=body.name, provider=body.provider, model=body.model)
    _apply(db, e, body)
    db.add(e)
    db.flush()
    record(db, actor, "engine.create", "engine", str(e.id), None, {"name": e.name, "provider": e.provider, "model": e.model})
    db.commit()
    return svc.engine_public(db, e)


@router.put("/{eid}")
def update_engine(eid: int, body: EngineIn, actor: User = Depends(manage), db: Session = Depends(get_db)):
    e = _engine(db, eid)
    before = {"name": e.name, "model": e.model, "price_in": e.price_in, "price_out": e.price_out,
              "limit": e.monthly_limit_usd, "enabled": e.enabled}
    _apply(db, e, body)
    record(db, actor, "engine.update", "engine", str(e.id), before,
           {"name": e.name, "model": e.model, "price_in": e.price_in, "price_out": e.price_out,
            "limit": e.monthly_limit_usd, "enabled": e.enabled, "key_changed": body.api_key is not None})
    db.commit()
    return svc.engine_public(db, e)


@router.delete("/{eid}")
def delete_engine(eid: int, actor: User = Depends(manage), db: Session = Depends(get_db)):
    e = _engine(db, eid)
    st = svc.get_engine_settings(db)
    if eid in (st["default_engine_id"], st["merge_engine_id"]) or eid in st["multi_engine_ids"] \
            or eid in st["task_engines"].values():
        raise HTTPException(409, "المحرك مستخدم في الإعدادات؛ اختر غيره أولًا أو عطّله")
    record(db, actor, "engine.delete", "engine", str(eid), {"name": e.name}, None)
    db.delete(e)
    db.commit()
    return {"ok": True}


@router.post("/{eid}/test")
def test_engine(eid: int, _: User = Depends(manage), db: Session = Depends(get_db)):
    e = _engine(db, eid)
    try:
        c = complete(e.provider, model=e.model, system="أجب بكائن JSON فقط.",
                     user='أعد بالضبط: {"ok": true}', api_key=svc._key(e), base_url=e.base_url,
                     max_tokens=30, options=e.options or {})
    except (ProviderError, ValueError) as err:
        return {"ok": False, "error": str(err)}
    return {"ok": True, "model_version": c.model_version, "reply": c.text[:200]}


class ModelsIn(BaseModel):
    provider: str
    api_key: str | None = None
    base_url: str = ""
    engine_id: int | None = None  # لاستخدام المفتاح المحفوظ عند التعديل دون إعادة كتابته


@router.post("/models")
def models(body: ModelsIn, _: User = Depends(manage), db: Session = Depends(get_db)):
    """يجلب أسماء النماذج من المزوّد بعد إدخال المفتاح (المزوّدون لا يُرجعون الأسعار)."""
    key = (body.api_key or "").strip() or None
    if key is None and body.engine_id:
        try:
            key = svc._key(_engine(db, body.engine_id))
        except ValueError as e:
            _fail(e, 422)
    try:
        return {"models": list_models(body.provider, api_key=key, base_url=body.base_url)}
    except ProviderError as e:
        _fail(e, 422)


# ---------- قائمة الأسعار العامة (models.dev) ----------

@router.get("/prices")
def catalog_info(_: User = Depends(manage), db: Session = Depends(get_db)):
    from marsad.engines import catalog

    return catalog.info(db)


@router.get("/prices/lookup")
def catalog_lookup(provider: str, model: str, base_url: str = "", _: User = Depends(manage), db: Session = Depends(get_db)):
    """سعر النموذج وحدوده من القائمة، لملء نموذج «أضف محركًا» حين يختار المدير نموذجًا."""
    from marsad.engines import catalog

    row = catalog.lookup(db, provider, model, base_url)
    return {"found": row is not None, "model": row}


def _system(user: User = Depends(current_user)) -> User:
    if not has_permission(user, "system.manage"):
        raise HTTPException(403, "تحديث قائمة الأسعار لمدير النظام")
    return user


class CatalogIn(BaseModel):
    url: str | None = None


@router.post("/prices/refresh")
def catalog_refresh(body: CatalogIn, actor: User = Depends(_system), db: Session = Depends(get_db)):
    """«حدّث قائمة الأسعار»: يجلبها من جهاز المستخدم بطلبه فقط. الفشل يبقي القائمة الحالية برسالة واضحة."""
    from marsad.engines import catalog

    try:
        url = None
        if body.url is not None:
            catalog.set_url(db, actor, body.url)
            url = body.url.strip() or catalog.DEFAULT_URL  # الإعداد لم يُكتب في القاعدة بعد: يُمرَّر العنوان نفسه
        out = catalog.refresh(db, actor, url)
    except catalog.CatalogError as e:
        db.commit()  # العنوان الجديد يُحفظ ولو فشل الجلب
        return JSONResponse({"detail": str(e), "catalog": catalog.info(db)}, status_code=422)
    db.commit()
    return out


@router.put("/prices/url")
def catalog_url(body: CatalogIn, actor: User = Depends(_system), db: Session = Depends(get_db)):
    from marsad.engines import catalog

    try:
        out = catalog.set_url(db, actor, body.url or "")
    except catalog.CatalogError as e:
        _fail(e, 422)
    db.commit()
    return out


@router.post("/prices/reset")
def catalog_reset(actor: User = Depends(_system), db: Session = Depends(get_db)):
    from marsad.engines import catalog

    out = catalog.reset(db, actor)
    db.commit()
    return out


@router.put("/settings/current")
def put_settings(changes: dict, actor: User = Depends(manage), db: Session = Depends(get_db)):
    try:
        out = svc.save_engine_settings(db, actor, changes)
    except svc.EngineError as e:
        _fail(e, 422)
    db.commit()
    return out


# ---------- الإعداد السريع («المساعد الذكي» لغير التقنيين) ----------

def _make_default(db: Session, actor: User, e: Engine) -> None:
    """المحرك الجديد يصير المساعد الافتراضي لكل المهام (محرك واحد)، والمساعد يعمل."""
    st = svc.get_engine_settings(db)
    changes = {"default_engine_id": e.id, "enabled": True}
    if st["mode"] == "multi" and len(st["multi_engine_ids"]) < 2:
        changes["mode"] = "single"
    svc.save_engine_settings(db, actor, changes)


class QuickCloudIn(BaseModel):
    provider: str
    api_key: str = Field(min_length=1)


_QUICK_FAIL = {
    401: "المفتاح غير صحيح. انسخه كاملًا من صفحة المفاتيح في حسابك ثم الصقه هنا.",
    403: "المفتاح صحيح لكنه لا يملك صلاحية. تأكد أن الحساب مفعّل وفيه رصيد.",
    429: "الخدمة مشغولة أو انتهى رصيد الحساب. انتظر قليلًا أو أضف رصيدًا ثم حاول ثانية.",
}


NETWORK_MSG = ("تعذّر الوصول إلى الخدمة من هذا الجهاز (الشبكة أو الوكيل). لم نتحقق من المفتاح بعد؛ "
               "اطلب من مسؤول الشبكة السماح بعنوان الخدمة ثم حاول ثانية.")


def _is_network(t: str) -> bool:
    """نفس علامات الأرشفة (monitor.fetch.classify): وكيل، 407، اسم لا يُحل، اتصال مرفوض أو مقطوع، مهلة."""
    low = t.lower()
    return any(x in low for x in ("proxy", "407", "الشبكة أو الوكيل", "connecterror", "connecttimeout", "readtimeout",
                                  "timeout", "name resolution", "getaddrinfo", "refused", "unreachable",
                                  "remoteprotocolerror", "ssl", "certificate"))


def _plain_provider_error(e: Exception) -> str:
    t = str(e)
    if _is_network(t):  # قبل رموز 401/403: ردّ الوكيل ليس حكمًا على المفتاح
        return NETWORK_MSG
    for code, msg in _QUICK_FAIL.items():
        if f"({code})" in t:
            return msg
    if "تعذّر الاتصال" in t:
        return NETWORK_MSG
    return "لم تقبل الخدمة المفتاح. تأكد منه ثم حاول ثانية."


@router.post("/quick/cloud")
def quick_cloud(body: QuickCloudIn, actor: User = Depends(manage), db: Session = Depends(get_db)):
    """خطوة واحدة: المفتاح ← قائمة النماذج ← اختيار نموذج معقول ← تجربة ← حفظ وتفعيل بحد الإنفاق الافتراضي.
    الخطأ يُرجع رسالة مفهومة في detail والنص التقني في details."""
    from marsad.engines.info import QUICK_CLOUD, pick_model, quick_price

    if body.provider not in QUICK_CLOUD:
        raise HTTPException(422, "اختر Claude أو Gemini أو OpenAI")
    key = body.api_key.strip()
    try:
        found = list_models(body.provider, api_key=key)
    except ProviderError as e:
        return JSONResponse({"detail": _plain_provider_error(e), "details": str(e)}, status_code=422)
    m = pick_model(body.provider, found)
    if m is None:
        return JSONResponse({"detail": "الحساب لا يتيح أي نموذج مناسب بعد. تأكد من تفعيل الحساب ثم حاول ثانية.",
                             "details": ""}, status_code=422)
    try:
        complete(body.provider, model=m["id"], system="أجب بكائن JSON فقط.", user='أعد بالضبط: {"ok": true}',
                 api_key=key, max_tokens=30)
    except (ProviderError, ValueError) as e:
        return JSONResponse({"detail": _plain_provider_error(e), "details": str(e)}, status_code=422)
    from marsad.engines import catalog

    row = catalog.lookup(db, body.provider, m["id"])
    if row and row.get("in") is not None and row.get("out") is not None:
        pin, pout, psrc, pdate = row["in"], row["out"], "catalog", row.get("date", "")
    else:
        (pin, pout), psrc, pdate = quick_price(body.provider, m["id"]), "manual", ""
    e = db.scalar(select(Engine).where(Engine.provider == body.provider).order_by(Engine.id))
    if e is None:
        e = Engine(name=QUICK_CLOUD[body.provider]["name"], provider=body.provider, model=m["id"])
        db.add(e)
    e.model, e.local, e.enabled = m["id"], False, True
    e.price_in, e.price_out = pin, pout  # حد الإنفاق الافتراضي يُطبَّق لأن monthly_limit_usd فارغ
    e.price_source, e.price_date = psrc, pdate
    e.api_key_enc, e.api_key_hint = crypto.encrypt(key), crypto.mask(key)
    db.flush()
    _make_default(db, actor, e)
    record(db, actor, "engine.quick_cloud", "engine", str(e.id), None, {"provider": e.provider, "model": e.model})
    db.commit()
    return {"engine": svc.engine_public(db, e), "model": m["id"], "model_label": m.get("label") or m["id"]}


@router.post("/quick/local/{mid}")
def quick_local(mid: str, actor: User = Depends(manage), db: Session = Depends(get_db)):
    """بعد التنزيل: يفعّل النموذج المحلي ويجعله المساعد الافتراضي."""
    out = local_activate(mid, actor, db)
    e = _engine(db, out["engine_id"])
    _make_default(db, actor, e)
    db.commit()
    return {"engine": svc.engine_public(db, e)}


class AssistantIn(BaseModel):
    enabled: bool


@router.put("/assistant/switch")
def assistant_switch(body: AssistantIn, actor: User = Depends(manage), db: Session = Depends(get_db)):
    out = svc.save_engine_settings(db, actor, {"enabled": body.enabled})
    db.commit()
    return out


# ---------- التشغيل والمقارنة والقرار ----------

class RunIn(BaseModel):
    task: str
    input: dict
    mode: str | None = None
    engine_ids: list[int] | None = None
    merge_engine_id: int | None = None


@router.post("/estimate")
def estimate(body: RunIn, _: User = Depends(use), db: Session = Depends(get_db)):
    try:
        mode, ids, merge = svc.resolve_engines(db, body.task, body.mode, body.engine_ids, body.merge_engine_id)
        out = svc.estimate(db, body.task, body.input, ids + ([merge] if merge else []))
    except (svc.EngineError, KeyError) as e:
        _fail(e, 422)
    return {**out, "mode": mode}


@router.post("/runs")
def run(body: RunIn, bg: BackgroundTasks, user: User = Depends(use), db: Session = Depends(get_db)):
    try:
        # تجربة يدوية من صفحة المحركات: نصها قد يكون سريًا، فيراها صاحبها وحده
        b = svc.create_batch(db, user, body.task, body.input, body.mode, body.engine_ids, body.merge_engine_id, private=True)
    except svc.EngineError as e:
        _fail(e, 422)
    db.commit()
    bg.add_task(svc.execute_batch, b.id)
    return {"batch_id": b.id, "status": b.status}


def retry_text(attempts) -> str:
    from marsad.engines.retry import retries_text

    return retries_text(int(attempts or 1))


def glossary_text(n: int) -> str:
    from marsad.desk.glossary import violations_text

    return violations_text(n)


def _confidence(db: Session, b) -> dict | None:
    """درجة الثقة في اقتراح الحكم، مع أسبابها (marsad/estimates.py)."""
    if b.task != "classify_verdict" or b.status != "done":
        return None
    from marsad import estimates

    return estimates.verdict_confidence(db, b)


def batch_out(db: Session, b: EngineBatch, user: User | None = None) -> dict:
    """الكلفة لمن يدير المحركات فقط (user=None: كاملة، للاستعمال الداخلي)."""
    d = db.scalar(select(EngineDecision).where(EngineDecision.batch_id == b.id))
    out = {
        "id": b.id, "task": b.task, "task_name": prompts.PROMPTS[b.task]["name"], "input": b.input, "mode": b.mode,
        "status": b.status, "created_at": b.created_at.isoformat(), "created_by": b.created_by,
        "runs": [{"id": r.id, "engine_id": r.engine_id, "engine": r.engine_name, "task": r.task, "status": r.status,
                  "error": r.error, "output": r.output, "model": r.model, "model_version": r.model_version,
                  "prompt": f"{r.prompt_id}@{r.prompt_version}", "input_tokens": r.input_tokens,
                  "output_tokens": r.output_tokens, "cost_usd": r.cost_usd, "duration_ms": r.duration_ms,
                  "attempts": (r.meta or {}).get("attempts", 1), "retries_text": retry_text((r.meta or {}).get("attempts", 1)),
                  "glossary": (r.meta or {}).get("glossary") or [],
                  "glossary_text": glossary_text(len((r.meta or {}).get("glossary") or []))}
                 for r in b.runs if r.task == b.task],
        "waiting": svc.waiting(b.id) if b.status != "done" else [],
        "merges": [{"id": m.id, "engine": m.merge_engine_name, "status": m.status, "error": m.error, "output": m.output,
                    "cost_usd": next((r.cost_usd for r in b.runs if r.id == m.engine_run_id), None),
                    "created_at": m.created_at.isoformat()} for m in b.merges],
        "comparison": svc.compare(b),
        "confidence": _confidence(db, b),
        "total_cost_usd": round(sum(r.cost_usd or 0 for r in b.runs), 6),
        "decision": None if d is None else {"output": d.output, "source": d.source, "note": d.note,
                                            "decided_by": d.decided_by, "decided_at": d.decided_at.isoformat()},
    }
    if user is not None and not has_permission(user, "engines.manage"):
        out["total_cost_usd"] = None
        for x in out["runs"] + out["merges"]:
            x["cost_usd"] = None
    return out


def batch_access(db: Session, user: User, b: EngineBatch) -> str | None:
    """«full»: يرى المحتوى. «meta»: الحالة والكلفة فقط (مدير المحركات). None: لا يراه أصلًا.

    - صاحب الطلب يراه دائمًا.
    - طلب من دليل قضية: لأعضاء القضية وحدهم (ولو كان المستخدم مديرًا: سرية التحقيقات).
    - طلب خاص (ترجمة، تجربة يدوية): لصاحبه وحده.
    - غير ذلك (اقتراح حكم لادّعاء مشترك): لكل من يستخدم المحركات.
    """
    if b.created_by is not None and b.created_by == user.id:
        return "full"
    if b.case_id:
        from marsad.cases import core as cases_core
        from marsad.models.cases import Case

        try:
            cases_core.require_access(db, db.get(Case, b.case_id), user)
            return "full"
        except cases_core.CaseError:
            pass
    elif not b.private:
        return "full"
    return "meta" if has_permission(user, "engines.manage") else None


def _visible(db: Session, user: User, bid: int, need: str = "full") -> EngineBatch:
    b = db.get(EngineBatch, bid)
    level = batch_access(db, user, b) if b is not None else None
    if level is None or (need == "full" and level != "full"):
        raise HTTPException(404, "غير موجود")  # لا نكشف وجود طلب خاص
    return b


def _meta_only(out: dict) -> dict:
    """ما يراه مدير المحركات من طلب خاص: الحالة والكلفة والمحركات، دون النص أو المخرجات."""
    out["input"] = {}
    out["comparison"] = None
    out["hidden"] = True
    for x in out["runs"] + out["merges"]:
        x["output"] = None
    if out["decision"] is not None:
        out["decision"] = {**out["decision"], "output": None, "note": ""}
    return out


@router.get("/batches")
def batches(limit: int = 30, user: User = Depends(use), db: Session = Depends(get_db)):
    from sqlalchemy import or_

    q = select(EngineBatch).order_by(EngineBatch.id.desc()).limit(max(1, min(limit, 200)))
    if not has_permission(user, "engines.manage"):
        from marsad.models.cases import CaseMember

        mine = select(CaseMember.case_id).where(CaseMember.user_id == user.id)
        q = q.where(or_(EngineBatch.created_by == user.id,
                        (EngineBatch.case_id.is_(None)) & (EngineBatch.private.is_(False)),
                        EngineBatch.case_id.in_(mine)))
    out = []
    for b in db.scalars(q):
        full = batch_access(db, user, b) == "full"
        out.append({"id": b.id, "task": b.task, "task_name": prompts.PROMPTS[b.task]["name"], "mode": b.mode,
                    "status": b.status, "created_at": b.created_at.isoformat(), "hidden": not full,
                    "preview": (b.input.get("claim") or b.input.get("text") or "")[:120] if full else "طلب خاص — محتواه لصاحبه"})
    return out


@router.get("/batches/{bid}")
def get_batch(bid: int, user: User = Depends(use), db: Session = Depends(get_db)):
    b = _visible(db, user, bid, need="meta")
    out = batch_out(db, b, user)
    return out if batch_access(db, user, b) == "full" else _meta_only(out)


class MergeIn(BaseModel):
    merge_engine_id: int


@router.post("/batches/{bid}/merge")
def remerge(bid: int, body: MergeIn, user: User = Depends(use), db: Session = Depends(get_db)):
    b = _visible(db, user, bid)
    if b.status != "done":
        raise HTTPException(409, "انتظر انتهاء التشغيل")
    if len([r for r in b.runs if r.status == "ok" and r.task == b.task]) < 2:
        raise HTTPException(409, "الدمج يحتاج مخرجين ناجحين على الأقل")
    try:
        svc.merge(db, b, _engine(db, body.merge_engine_id))
        record(db, user, "engines.merge", "batch", str(bid), None, {"merge_engine_id": body.merge_engine_id})
        db.commit()
    except svc.EngineError as e:
        _fail(e, 422)
    finally:
        svc.release(bid)  # حجز الكلفة يُفك بعد حفظها (r3 #8)
    return batch_out(db, db.get(EngineBatch, bid), user)


class DecisionIn(BaseModel):
    output: dict
    source: str = "manual"
    note: str = ""


@router.post("/batches/{bid}/decision")
def decision(bid: int, body: DecisionIn, user: User = Depends(use), db: Session = Depends(get_db)):
    b = _visible(db, user, bid)
    try:
        svc.decide(db, user, b, body.output, body.source, body.note)
    except svc.EngineError as e:
        _fail(e, 422)
    db.commit()
    db.refresh(b)
    return batch_out(db, b, user)


# ---------- التنبيهات ----------

@router.get("/notifications")
def notifications(user: User = Depends(use), db: Session = Depends(get_db)):
    """للتوافق: التنبيهات غير المقروءة لهذا المستخدم وحده (الواجهة تستعمل /api/me/notifications)."""
    from marsad import notifications as notes

    return [{"id": n["id"], "kind": n["kind"], "text": n["text"], "link": n["link"], "created_at": n["created_at"]}
            for n in notes.listing(db, user, unread_only=True, limit=50)["items"]]


@router.post("/notifications/{nid}/read")
def read_notification(nid: int, user: User = Depends(use), db: Session = Depends(get_db)):
    from marsad import notifications as notes

    if notes.mark_read(db, user, nid):
        db.commit()
    return {"ok": True}
