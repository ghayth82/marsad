"""بوابة المحركات: كل مهمة ذكية تمر من هنا.

- وضع المحرك الواحد: محرك واحد (افتراضي أو لكل مهمة).
- وضع المحركات المتعددة: كل محرك ينفّذ المهمة كاملة وحده، ثم محرك دمج يقترح مخرجًا واحدًا
  مع نسبة كل معلومة لمحركها وعرض كل خلاف.
- القرار دائمًا للصحفي: لا يُعتمد مخرج دون decide()، ويُسجَّل من اعتمده ومتى.
- حد الإنفاق الشهري لكل محرك مدفوع: عند بلوغه يتوقف ويصل تنبيه.
- تعطّل محرك لا يوقف البقية.
"""

from __future__ import annotations

import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad import crypto
from marsad.audit import record
from marsad.db import get_db, utcnow
from marsad.engines import catalog, prompts, retry
from marsad.engines.providers import PROVIDERS, ProviderError, complete
from marsad.models import User
from marsad.models.engines import Engine, EngineBatch, EngineDecision, EngineRun, MergeRun, Notification
from marsad.rbac.service import get_setting, set_setting
from marsad.text import similar

SETTINGS_KEY = "engines.settings"
DEFAULT_SETTINGS = {
    "mode": "single",            # single | multi
    "default_engine_id": None,
    "task_engines": {},          # المهمة ← المحرك (وضع المحرك الواحد)
    "multi_engine_ids": [],
    "merge_engine_id": None,
    "default_limit_usd": 20.0,   # حد افتراضي لكل محرك مدفوع (سؤال البناء 8)
    "enabled": True,             # مفتاح «المساعد الذكي»: متوقف = لا تشغيل لأي مهمة
}


class EngineError(Exception):
    pass


# ---------- الإعدادات ----------

def get_engine_settings(db: Session) -> dict:
    return {**DEFAULT_SETTINGS, **(get_setting(db, SETTINGS_KEY, {}) or {})}


def save_engine_settings(db: Session, actor: User, changes: dict) -> dict:
    cur = get_engine_settings(db)
    new = {**cur, **{k: v for k, v in changes.items() if k in DEFAULT_SETTINGS}}
    if new["mode"] not in ("single", "multi"):
        raise EngineError("الوضع إما محرك واحد أو عدة محركات")
    ids = {e.id for e in db.scalars(select(Engine))}
    for k in ("default_engine_id", "merge_engine_id"):
        if new[k] is not None and new[k] not in ids:
            raise EngineError("محرك غير موجود")
    if any(i not in ids for i in new["multi_engine_ids"]) or any(v not in ids for v in new["task_engines"].values()):
        raise EngineError("محرك غير موجود")
    if new["mode"] == "multi" and len(new["multi_engine_ids"]) < 2:
        raise EngineError("وضع المحركات المتعددة يحتاج محركين على الأقل")
    set_setting(db, SETTINGS_KEY, new, actor)
    return new


# ---------- الكلفة والحدود ----------

def _month_start(now: datetime | None = None) -> datetime:
    now = now or utcnow()
    return datetime(now.year, now.month, 1, tzinfo=timezone.utc)


def month_spend(db: Session, engine_id: int) -> float:
    total = db.scalar(select(func.coalesce(func.sum(EngineRun.cost_usd), 0.0)).where(
        EngineRun.engine_id == engine_id, EngineRun.created_at >= _month_start()))
    return round(float(total or 0.0), 6)  # تشغيلات الدمج مسجّلة كتشغيلات للمحرك أيضًا


# حجز الكلفة المتوقعة قبل الاستدعاء (r3 #8): طلبات متزامنة كانت تمر كلها من فحص الحد ثم تتجاوزه معًا.
# الحجز في ذاكرة العملية (البرنامج على الجهاز والخادم يعملان بعملية واحدة)، ويُفك بعد حفظ التشغيلات في القاعدة.
_SPEND_LOCK = threading.Lock()
_reserved: dict[int, float] = {}
_held: dict[int, list[tuple[int, float]]] = {}  # رقم الطلب ← [(المحرك، المبلغ المحجوز)]
_spent: dict[int, list[tuple[int, str, float]]] = {}  # رقم الطلب ← [(المحرك، اسمه، الكلفة الحقيقية)] حتى يُحفظ


def reserve(db: Session, engine_id: int, est: float, lim: float | None, batch_id: int | None = None) -> bool:
    """يحجز est من حد المحرك إن بقي مكان، ذريًا بين الخيوط. دون حد (محلي): يُقبل دائمًا."""
    if lim is None:
        return True
    with _SPEND_LOCK:
        if month_spend(db, engine_id) + _reserved.get(engine_id, 0.0) + (est or 0.0) > lim + 1e-9:
            return False
        _reserved[engine_id] = _reserved.get(engine_id, 0.0) + (est or 0.0)
        if batch_id is not None:
            _held.setdefault(batch_id, []).append((engine_id, est or 0.0))
    return True


def release(batch_id: int) -> None:
    """يفك حجوزات الطلب بعد حفظ كلفته الحقيقية (أو فشله)."""
    with _SPEND_LOCK:
        for eid, amt in _held.pop(batch_id, []):
            _reserved[eid] = max(0.0, _reserved.get(eid, 0.0) - amt)
            if _reserved[eid] <= 1e-12:
                _reserved.pop(eid, None)


def reserved(engine_id: int) -> float:
    with _SPEND_LOCK:
        return _reserved.get(engine_id, 0.0)


def limit_for(db: Session, e: Engine) -> float | None:
    if e.local:
        return None
    return e.monthly_limit_usd if e.monthly_limit_usd is not None else get_engine_settings(db)["default_limit_usd"]


def prices(db: Session | None, e: Engine) -> dict:
    """السعر المعتمد للمحرك: ما أدخله المدير يغلب، وإلا من قائمة الأسعار العامة."""
    if e.local:
        return {"in": 0.0, "out": 0.0, "source": "local", "date": ""}
    if e.price_in is not None and e.price_out is not None:
        return {"in": e.price_in, "out": e.price_out, "source": e.price_source or "manual", "date": e.price_date or ""}
    row = catalog.lookup(db, e.provider, e.model, e.base_url)
    if row and row.get("in") is not None and row.get("out") is not None:
        return {"in": row["in"], "out": row["out"], "source": "catalog", "date": row.get("date", "")}
    return {"in": None, "out": None, "source": "", "date": ""}


def limits(db: Session | None, e: Engine) -> dict:
    """حد السياق (كل ما يُرسل ويُستقبل) وحد المخرج، بالرموز: ما أدخله المدير، وإلا من القائمة."""
    row = None if e.local else catalog.lookup(db, e.provider, e.model, e.base_url)
    ctx = e.context_limit or (row or {}).get("context")
    out = e.output_limit or (row or {}).get("output")
    return {"context": int(ctx) if ctx else None, "output": int(out) if out else None,
            "source": "manual" if e.context_limit else ("catalog" if row and row.get("context") else "")}


def cost(e: Engine, tin: int, tout: int, db: Session | None = None) -> float | None:
    if e.local:
        return 0.0
    p = prices(db, e)
    if p["in"] is None or p["out"] is None:
        return None
    return round(tin / 1e6 * p["in"] + tout / 1e6 * p["out"], 6)


TOO_LONG = "النص أطول مما يقبله هذا النموذج"


def fit(db: Session | None, e: Engine, tin: int, max_tokens: int) -> tuple[int, str]:
    """(حد المخرج بعد مراعاة النموذج، رسالة المنع إن كان المدخل أطول من سياقه)."""
    lim = limits(db, e)
    out = min(max_tokens, lim["output"]) if lim["output"] else max_tokens
    if lim["context"] and tin + out > lim["context"]:
        return out, (f"{TOO_LONG} (نحو {tin:,} رمزًا، وحده {lim['context']:,}). "
                     "اختصر النص أو اختر نموذجًا يقبل نصًا أطول.")
    return out, ""


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 3)  # تقدير محافظ للعربية


def estimate(db: Session, task: str, data: dict, engine_ids: list[int]) -> dict:
    system, user = prompts.render(task, data)
    tin = estimate_tokens(system + user)
    tout = prompts.PROMPTS[task]["max_tokens"]
    rows = []
    for e in db.scalars(select(Engine).where(Engine.id.in_(engine_ids))):
        out_cap, too_long = fit(db, e, tin, tout)
        c = cost(e, tin, out_cap, db)
        lim = limit_for(db, e)
        spent = month_spend(db, e.id)
        p = prices(db, e)
        rows.append({"engine_id": e.id, "name": e.name, "max_cost_usd": c, "spent_usd": spent, "limit_usd": lim,
                     "would_exceed": bool(lim is not None and c is not None and spent + c > lim),
                     "price_source": p["source"], "context_limit": limits(db, e)["context"], "too_long": too_long})
    total = sum(r["max_cost_usd"] or 0 for r in rows)
    return {"input_tokens_est": tin, "max_output_tokens": tout, "engines": rows, "max_total_usd": round(total, 6),
            "too_long": next((r["too_long"] for r in rows if r["too_long"]), "")}


def notify(db: Session, kind: str, text: str, user_id: int | None = None) -> None:
    today = _month_start().replace(day=utcnow().day)
    exists = db.scalar(select(Notification.id).where(Notification.kind == kind, Notification.text == text,
                                                     Notification.created_at >= today))
    if not exists:
        db.add(Notification(kind=kind, text=text, user_id=user_id))


# ---------- التشغيل ----------

def resolve_engines(db: Session, task: str, mode: str | None, engine_ids: list[int] | None,
                    merge_engine_id: int | None) -> tuple[str, list[int], int | None]:
    st = get_engine_settings(db)
    mode = mode or st["mode"]
    if engine_ids:
        ids = engine_ids
    elif mode == "multi":
        ids = st["multi_engine_ids"]
    else:
        one = st["task_engines"].get(task) or st["default_engine_id"]
        ids = [one] if one else []
    if not ids:
        raise EngineError("المساعد الذكي غير جاهز: لم تُختر خدمة بعد. يُعدّه مدير البرنامج من «الإعدادات ← المساعد الذكي» في دقيقة.")
    if mode == "single":
        ids = ids[:1]
    merge = (merge_engine_id or st["merge_engine_id"]) if mode == "multi" else None
    return mode, ids, merge


PRIVACY_KEY = "privacy.cloud_case_data"  # True (الافتراضي): بيانات التحقيقات لا تُرسل إلى خدمات سحابية


class NeedsReason(EngineError):
    """إرسال بيانات شخصية إلى خدمة سحابية يحتاج سببًا يكتبه الصحفي (يُسجَّل)."""


def block_cloud_personal(db: Session) -> bool:
    return bool(get_setting(db, PRIVACY_KEY, True))


def _privacy_route(db: Session, user: User, task: str, ids: list[int], merge: int | None,
                   reason: str | None) -> tuple[list[int], int | None]:
    """بيانات تحقيق أو مصادر أو بلاغات (قانون حماية البيانات الشخصية): النموذج المحلي أولًا.
    - إن منع المدير الخدمات السحابية لهذه البيانات (الافتراضي): تُستعمل المحركات المحلية وحدها، وإن لم يوجد محلي يُرفض الطلب.
    - وإن سمح: الإرسال إلى خدمة سحابية يحتاج سببًا يكتبه الصحفي، ويُسجَّل في سجل العمليات."""
    rows = {e.id: e for e in db.scalars(select(Engine).where(Engine.id.in_(ids + ([merge] if merge else []))))}
    cloud = [i for i in ids if i in rows and not rows[i].local]
    merge_cloud = bool(merge and merge in rows and not rows[merge].local)
    if not cloud and not merge_cloud:
        return ids, merge
    if block_cloud_personal(db):
        local = [i for i in ids if i in rows and rows[i].local]
        if not local:
            other = db.scalar(select(Engine.id).where(Engine.local.is_(True), Engine.enabled.is_(True)).order_by(Engine.id))
            if other is None:
                raise EngineError("بيانات التحقيقات لا تُرسل إلى خدمات الذكاء الاصطناعي السحابية (خارج البلد) بقرار المدير. "
                                  "فعّل نموذجًا محليًا مجانيًا من «الإعدادات ← المساعد الذكي»، فيعمل على هذا الجهاز وحده.")
            local = [other]
        return local, (merge if merge and not merge_cloud else None)
    why = " ".join((reason or "").split())
    if len(why) < 5:
        names = "، ".join(rows[i].name for i in cloud) or (rows[merge].name if merge_cloud else "")
        raise NeedsReason(f"هذا النص من تحقيق وقد يحوي بيانات شخصية، والمحرك «{names}» خدمة سحابية تعالجه خارج البلد. "
                          "اكتب سبب الإرسال (يُحفظ في سجل العمليات)، أو استعمل نموذجًا محليًا.")
    record(db, user, "engines.cloud_personal", "task", task, None, {"engines": cloud, "reason": why[:300]})
    return ids, merge


def create_batch(db: Session, user: User, task: str, data: dict, mode: str | None = None,
                 engine_ids: list[int] | None = None, merge_engine_id: int | None = None, *,
                 case_id: int | None = None, private: bool = False, personal: bool = False,
                 cloud_reason: str | None = None, background: bool = False,
                 sensitivity: list[str] | None = None, agent: dict | None = None) -> EngineBatch:
    """case_id: الطلب من مادة قضية (يراه أعضاؤها وحدهم). private: يراه صاحبه وحده.
    personal: نص من تحقيق أو دفتر المصادر أو البلاغات (يمر بقاعدة حماية البيانات: _privacy_route)."""
    if task not in prompts.PROMPTS:
        raise EngineError("مهمة غير معروفة")
    if not get_engine_settings(db).get("enabled", True):
        raise EngineError("المساعد الذكي متوقف الآن. يشغّله مدير البرنامج من «الإعدادات ← المساعد الذكي».")
    if not (str(data.get("text", "")).strip() or str(data.get("claim", "")).strip()):
        raise EngineError("لا يوجد نص للتحليل")
    mode, ids, merge = resolve_engines(db, task, mode, engine_ids, merge_engine_id)
    if case_id or personal:
        ids, merge = _privacy_route(db, user, task, ids, merge, cloud_reason)
    from marsad.agents import permissions as assistant_rules  # «اسمح / اسأل / امنع» للإرسال السحابي (O2)

    ids, merge = assistant_rules.route_cloud(db, user, task, ids, merge, sensitivity or (
        ["case"] if case_id else ["private_people"] if personal else ["public"]), agent)
    found = {e.id: e for e in db.scalars(select(Engine).where(Engine.id.in_(ids)))}
    missing = [i for i in ids if i not in found]
    if missing:
        raise EngineError("محرك غير موجود")
    disabled = [found[i].name for i in ids if not found[i].enabled]
    if disabled:
        raise EngineError(f"هذا المحرك متوقف: {'، '.join(disabled)}. اختر غيره أو شغّله من «خيارات متقدمة».")
    if task in ("translate", "arabizi") and "glossary" not in data:
        data = {**data, "glossary": glossary_for(db, task, data)}
    b = EngineBatch(task=task, input=data, mode=mode, engine_ids=ids, merge_engine_id=merge, created_by=user.id,
                    case_id=case_id, private=bool(private or case_id), background=background)
    db.add(b)
    db.flush()
    record(db, user, "engines.run", "batch", str(b.id), None, {"task": task, "mode": mode, "engines": ids})
    return b


# انتظار المزوّد أثناء التشغيل (في الذاكرة، لا كتابة في القاعدة): الطلب ← المحرك ← {attempt, total, kind, until}
WAITING: dict[int, dict[str, dict]] = {}
_WAIT_LOCK = threading.Lock()
SLEEP = time.sleep  # الاختبارات تستبدله فلا تنام


def waiting(batch_id: int) -> list[dict]:
    with _WAIT_LOCK:
        rows = dict(WAITING.get(batch_id) or {})
    return [{"engine": k, **v, "text": retry.waiting_text(v["attempt"], v["total"], v["kind"])} for k, v in rows.items()]


def _set_wait(batch_id: int | None, engine: str, value: dict | None) -> None:
    if batch_id is None:
        return
    with _WAIT_LOCK:
        cur = WAITING.setdefault(batch_id, {})
        if value is None:
            cur.pop(engine, None)
            if not cur:
                WAITING.pop(batch_id, None)
        else:
            cur[engine] = value


def _device_online() -> bool:
    from marsad.ops import netstate

    try:
        return bool(netstate.PROBE())
    except OSError:
        return False


def _call(e: Engine, api_key: str | None, system: str, user: str, max_tokens: int, *, batch_id: int | None = None,
          background: bool = False, may_retry=None) -> dict:
    t0 = time.monotonic()

    def once(attempt: int):
        return complete(e.provider, model=e.model, system=system, user=user, api_key=api_key,
                        base_url=e.base_url, max_tokens=max_tokens, options=e.options or {}, attempt=attempt)

    def on_wait(attempt: int, total: int, delay: float, kind: str) -> None:
        _set_wait(batch_id, e.name, {"attempt": attempt, "total": total, "kind": kind, "wait_s": round(delay, 1)})

    try:
        out = retry.run(once, background=background, sleep=SLEEP, may_retry=may_retry, on_wait=on_wait,
                        device_online=_device_online, max_attempts=3 if e.local else retry.MAX_ATTEMPTS)
        return {"ok": True, "c": out.value, "attempts": out.attempts, "ms": int((time.monotonic() - t0) * 1000)}
    except ProviderError as err:
        return {"ok": False, "error": str(err), "attempts": getattr(err, "attempts", 1),
                "ms": int((time.monotonic() - t0) * 1000)}
    except Exception as err:  # noqa: BLE001 — أي عطل غير متوقع لا يوقف المحركات الأخرى
        return {"ok": False, "error": f"عطل غير متوقع: {err.__class__.__name__}", "attempts": 1,
                "ms": int((time.monotonic() - t0) * 1000)}
    finally:
        _set_wait(batch_id, e.name, None)


def _still_within_limit(engine_id: int, est: float | None, lim: float | None):
    """قبل كل إعادة: هل ما زالت ضمن حد الإنفاق؟ (قراءة فقط، بجلسة خاصة بالخيط)."""
    if lim is None:
        return None

    def check() -> bool:
        db = next(get_db())
        try:
            return month_spend(db, engine_id) + max(reserved(engine_id), est or 0) <= lim  # الحجوزات الجارية معها
        finally:
            db.close()
    return check


def glossary_for(db: Session, task: str, data: dict) -> list[dict]:
    """مدخلات قاموس المصطلحات التي تخص النص (تُحفظ مع الطلب، فيُعاد إنتاجه كما أُرسل)."""
    from marsad.desk import glossary
    from marsad.desk.translate import TARGETS, detect

    text = str(data.get("text") or "")
    if task == "arabizi":
        src, tgt = "arabizi", "ar"
    else:
        tgt = next((k for k, v in TARGETS.items() if v == data.get("target")), "ar")
        src = detect(text) or "*"
    try:
        return glossary.relevant(db, text, src, tgt)
    except Exception:  # noqa: BLE001 — القاموس لا يمنع الترجمة
        return []


def _glossary_check(task: str, data: dict, output: dict | None) -> list[dict]:
    if task not in ("translate", "arabizi") or not output or not data.get("glossary"):
        return []
    from marsad.desk.glossary import check

    text = output.get("translation") if task == "translate" else output.get("arabic")
    return check(list(data["glossary"]), str(data.get("text") or ""), str(text or ""))


def _key(e: Engine) -> str | None:
    return crypto.decrypt(e.api_key_enc) if e.api_key_enc else None


def _run_engines(db: Session, batch: EngineBatch, engines: list[Engine], system: str, user: str,
                 max_tokens: int, prompt_id: str, prompt_version: str, task: str,
                 validate_fn) -> list[EngineRun]:
    """يشغّل المحركات معًا، ويسجّل كل تشغيل. المحرك الذي بلغ حده لا يُستدعى، ولا النص الأطول من سياق النموذج."""
    allowed, runs = [], []
    tin = estimate_tokens(system + user)
    for e in engines:
        lim, spent = limit_for(db, e), month_spend(db, e.id)
        out_cap, too_long = fit(db, e, tin, max_tokens)
        est = cost(e, tin, out_cap, db)
        if too_long:
            runs.append(EngineRun(batch_id=batch.id, engine_id=e.id, engine_name=e.name, task=task, prompt_id=prompt_id,
                                  prompt_version=prompt_version, model=e.model, request={"system": system, "user": user},
                                  status="error", error=too_long, meta={"attempts": 0, "too_long": True}))
            continue
        if not e.local and est is None:
            runs.append(EngineRun(batch_id=batch.id, engine_id=e.id, engine_name=e.name, task=task, prompt_id=prompt_id,
                                  prompt_version=prompt_version, model=e.model, request={"system": system, "user": user},
                                  status="error", error="أدخل سعر هذا المحرك في شاشة المحركات ليُحسب حد الإنفاق"))
            continue
        if lim is not None and (spent + (est or 0) > lim or not reserve(db, e.id, est or 0.0, lim, batch.id)):
            runs.append(EngineRun(batch_id=batch.id, engine_id=e.id, engine_name=e.name, task=task, prompt_id=prompt_id,
                                  prompt_version=prompt_version, model=e.model, request={"system": system, "user": user},
                                  status="limit", error=f"بلغ حد الإنفاق الشهري ({lim:g} $)"))
            notify(db, "engine.limit", f"توقف المحرك «{e.name}»: بلغ حد الإنفاق الشهري ({lim:g} $).")
            continue
        try:
            key = _key(e)
        except ValueError as err:
            runs.append(EngineRun(batch_id=batch.id, engine_id=e.id, engine_name=e.name, task=task, prompt_id=prompt_id,
                                  prompt_version=prompt_version, model=e.model, request={"system": system, "user": user},
                                  status="error", error=str(err)))
            continue
        allowed.append((e, key, out_cap, _still_within_limit(e.id, est, lim)))

    with ThreadPoolExecutor(max_workers=max(1, len(allowed))) as pool:
        futures = [(e, pool.submit(_call, e, key, system, user, cap, batch_id=batch.id,
                                   background=bool(batch.background), may_retry=check))
                   for e, key, cap, check in allowed]
        results = [(e, f.result()) for e, f in futures]
    # الكلفة الحقيقية لكل استدعاء ناجح تُحفظ حتى إن فشل حفظ الطلب بعدها (r3 #8): لا إنفاق غير مسجّل
    _spent[batch.id] = [(e.id, e.name, cost(e, r["c"].input_tokens, r["c"].output_tokens, db) or 0.0)
                        for e, r in results if r.get("ok") and not e.local]

    for e, r in results:
        run = EngineRun(batch_id=batch.id, engine_id=e.id, engine_name=e.name, task=task, prompt_id=prompt_id,
                        prompt_version=prompt_version, model=e.model, request={"system": system, "user": user},
                        duration_ms=r["ms"], meta={"attempts": r.get("attempts", 1)})
        if not r["ok"]:
            run.status, run.error = "error", r["error"]
            notify(db, "engine.error", f"تعطّل المحرك «{e.name}» أثناء مهمة؛ أكملت المحركات الأخرى. السبب: {r['error']}")
        else:
            c = r["c"]
            run.output_text, run.model_version = c.text, c.model_version
            run.input_tokens, run.output_tokens = c.input_tokens, c.output_tokens
            run.cost_usd = cost(e, c.input_tokens, c.output_tokens, db)  # المحاولة الناجحة وحدها تُحسب
            try:
                run.output, run.status = validate_fn(prompts.parse_json(c.text)), "ok"
            except (ValueError, TypeError) as err:
                run.status, run.error = "invalid", f"مخرج غير صالح: {err}"
            if run.status == "ok" and task in ("translate", "arabizi"):
                v = _glossary_check(task, batch.input or {}, run.output)
                run.meta = {**(run.meta or {}), "glossary": v}
        runs.append(run)
    for run in runs:
        db.add(run)
    db.flush()
    return runs


def execute_batch(batch_id: int) -> None:
    """ينفّذ الطلب (يُستدعى في الخلفية). جلسة قاعدة خاصة به."""
    db = next(get_db())
    try:
        b = db.get(EngineBatch, batch_id)
        if b is None or b.status == "done":
            return
        b.status = "running"
        db.commit()
        engines = [e for e in db.scalars(select(Engine).where(Engine.id.in_(b.engine_ids)))]
        engines.sort(key=lambda e: b.engine_ids.index(e.id))
        p = prompts.PROMPTS[b.task]
        system, user = prompts.render(b.task, b.input)
        _run_engines(db, b, engines, system, user, p["max_tokens"], b.task, p["version"], b.task,
                     lambda out: prompts.validate(b.task, out))
        db.commit()
        _spent.pop(batch_id, None)  # حُفظت الكلفة مع التشغيلات
        release(batch_id)
        db.refresh(b)
        if b.mode == "multi" and b.merge_engine_id:
            ok = [r for r in b.runs if r.status == "ok"]
            if len(ok) >= 2:
                merge(db, b, db.get(Engine, b.merge_engine_id))
        b.status, b.finished_at = "done", utcnow()
        db.commit()
    except Exception as err:
        db.rollback()
        b = db.get(EngineBatch, batch_id)
        if b:
            b.status, b.finished_at = "done", utcnow()
            db.add(MergeRun(batch_id=batch_id, merge_engine_name="—", source_run_ids=[], status="error",
                            error=f"عطل في التنفيذ: {err.__class__.__name__}"))
            for eid, name, usd in _spent.pop(batch_id, []):  # المزوّد أجاب ودُفع له: تُسجَّل الكلفة وإن ضاع الرد
                db.add(EngineRun(batch_id=batch_id, engine_id=eid, engine_name=name, task=b.task, prompt_id=b.task,
                                 prompt_version="", model="", request={}, status="error", cost_usd=usd,
                                 error="أجاب المحرك لكن تعذّر حفظ رده؛ سُجّلت كلفته في حد الإنفاق."))
            db.commit()
        raise
    finally:
        _spent.pop(batch_id, None)
        release(batch_id)
        db.close()


def merge(db: Session, b: EngineBatch, e: Engine | None) -> MergeRun:
    if e is None:
        raise EngineError("اختر محرك الدمج")
    db.refresh(b)
    ok = [r for r in b.runs if r.status == "ok" and r.task == b.task]
    outputs = {r.engine_name: r.output for r in ok}
    system, user = prompts.render_merge(b.task, b.input, outputs)
    mp = prompts.MERGE_PROMPT

    def validate_merge(out: dict) -> dict:
        final = prompts.validate(b.task, out.get("final") or {})
        return {"final": final, "attribution": out.get("attribution") or [],
                "disagreements": out.get("disagreements") or []}

    run = _run_engines(db, b, [e], system, user, mp["max_tokens"], "merge", mp["version"], "merge", validate_merge)[0]
    m = MergeRun(batch_id=b.id, engine_run_id=run.id, merge_engine_name=e.name, source_run_ids=[r.id for r in ok],
                 output=run.output, status=run.status, error=run.error)
    db.add(m)
    db.flush()
    db.refresh(b)
    return m


# ---------- المقارنة (دون محرك) ----------

def compare(b: EngineBatch) -> dict:
    """المتفق عليه والمختلف فيه، محسوبًا مباشرة من المخرجات (لا يعتمد على محرك الدمج)."""
    ok = [r for r in b.runs if r.status == "ok" and r.output and r.task == b.task]
    out: dict = {"engines": len(b.engine_ids), "succeeded": len(ok)}
    if b.task == "classify_verdict" and ok:
        votes = Counter(r.output["label"] for r in ok)
        top, n = votes.most_common(1)[0]
        tie = len([v for v in votes.values() if v == n]) > 1
        out.update({
            "votes": dict(votes),
            "agreement": round(n / len(ok), 3),
            "suggested": None if tie else top,
            "evidence": {r.engine_name: r.output["evidence"] for r in ok},
            "unanimous": len(votes) == 1,
            "disagreement": "none" if len(votes) == 1 else ("minor" if n / len(ok) >= 0.5 else "major"),
        })
        items: list[dict] = []
        for r in ok:
            for it in r.output.get("items", []):
                _group(items, f"{it.get('type', '')}: {it.get('value', '')}", r.engine_name, extra=it)
        out["items"] = _finish(items, len(ok))
    elif b.task == "extract_claims" and ok:
        items: list[dict] = []
        for r in ok:
            for c in r.output["claims"]:
                _group(items, c["text"], r.engine_name, extra=c)
        out["items"] = _finish(items, len(ok))
    return out


def _group(items: list[dict], text: str, engine: str, extra: dict) -> None:
    for g in items:
        if similar(g["text"], text) >= 0.8:
            if engine not in g["engines"]:
                g["engines"].append(engine)
            return
    items.append({"text": text, "engines": [engine], "data": extra})


def _finish(items: list[dict], n: int) -> list[dict]:
    for g in items:
        g["agreed"] = len(g["engines"]) >= 2
        g["share"] = f"{len(g['engines'])} من {n}"
    return sorted(items, key=lambda g: -len(g["engines"]))


# ---------- قرار الصحفي ----------

def decide(db: Session, user: User, b: EngineBatch, output: dict, source: str, note: str = "") -> EngineDecision:
    if b.status != "done":
        raise EngineError("انتظر انتهاء التشغيل")
    try:
        clean = prompts.validate(b.task, output)
    except ValueError as err:
        raise EngineError(str(err)) from None
    d = db.scalar(select(EngineDecision).where(EngineDecision.batch_id == b.id))
    before = None if d is None else {"output": d.output, "source": d.source}
    if d is None:
        d = EngineDecision(batch_id=b.id, output=clean, source=source, note=note, decided_by=user.id)
        db.add(d)
    else:
        d.output, d.source, d.note, d.decided_by, d.decided_at = clean, source, note, user.id, utcnow()
    record(db, user, "engines.decision", "batch", str(b.id), before, {"output": clean, "source": source})
    return d


# ---------- دقة كل محرك ----------

def accuracy(db: Session) -> list[dict]:
    """نسبة اتفاق كل محرك مع قرارات الصحفيين، لكل مهمة. للاستئناس لا للقرار."""
    stats: dict[tuple[str, str], list[int]] = {}
    for d in db.scalars(select(EngineDecision)):
        b = db.get(EngineBatch, d.batch_id)
        for r in b.runs:
            if r.status != "ok" or r.task != b.task:
                continue
            key = (r.engine_name, b.task)
            s = stats.setdefault(key, [0, 0])
            if b.task == "classify_verdict":
                s[0] += int(r.output["label"] == d.output["label"])
                s[1] += 1
            elif b.task == "extract_claims":
                accepted = [c["text"] for c in d.output["claims"]]
                for c in accepted:
                    s[1] += 1
                    s[0] += int(any(similar(c, x["text"]) >= 0.8 for x in r.output["claims"]))
    return [{"engine": k[0], "task": k[1], "task_name": prompts.PROMPTS[k[1]]["name"],
             "agree": v[0], "total": v[1], "rate": round(v[0] / v[1], 3) if v[1] else None}
            for k, v in sorted(stats.items())]


def engine_public(db: Session, e: Engine, acc: list[dict] | None = None) -> dict:
    rates = [a for a in (acc or []) if a["engine"] == e.name and a["total"]]
    agree = sum(a["agree"] for a in rates)
    total = sum(a["total"] for a in rates)
    return {"id": e.id, "name": e.name, "provider": e.provider, "provider_label": PROVIDERS.get(e.provider, {}).get("label", e.provider),
            "model": e.model, "base_url": e.base_url, "local": e.local, "has_key": bool(e.api_key_enc),
            "key_hint": e.api_key_hint, "price_in": e.price_in, "price_out": e.price_out,
            "price_source": e.price_source or ("manual" if e.price_in is not None else ""), "price_date": e.price_date,
            "effective_price": prices(db, e), "limits": limits(db, e), "context_limit": e.context_limit,
            "output_limit": e.output_limit,
            "monthly_limit_usd": e.monthly_limit_usd, "effective_limit_usd": limit_for(db, e),
            "spent_usd": month_spend(db, e.id), "enabled": e.enabled,
            "agreement": round(agree / total, 3) if total else None, "decisions": total,
            "options": {k: v for k, v in (e.options or {}).items() if not k.startswith("fake_")} if e.provider != "fake" else e.options}
