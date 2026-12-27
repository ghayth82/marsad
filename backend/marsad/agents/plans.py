"""«اقترح خطة تحقق»: وكيل تخطيط يقرأ فقط، ويقترح خطوات مرتبة، كل خطوة أداة حقيقية في البرنامج.

مأخوذ من فكرة في opencode (MIT): وكيل «plan» لا يكتب شيئًا، وحد أقصى للخطوات (steps)، ووكلاء «مساعدون» لخطوة واحدة.

- التخطيط قراءة فقط: يرسل الشائعة وأدلتها إلى المساعد الذكي (بقواعده: المحلي أولًا، سبب الإرسال، حد الإنفاق، «اسمح / اسأل / امنع»)
  ولا يغيّر شيئًا في الشائعة.
- عدة محركات اقترحت خططًا مختلفة: تُعرض كلها جنبًا إلى جنب والصحفي يختار (قاعدة الخلاف). ودائمًا «خطة أساسية» دون مساعد.
- كل خطوة: «نفّذ هذه الخطوة» (تمر بالقواعد ثم تشغّل الأداة) / «تخطَّها» / «عدّلها». النتيجة دليل مقترح لا يُضاف إلا بـ«اقبله دليلًا».
- المحتوى من الشائعات والصفحات بيانات لا تعليمات، ومخرج الوكيل لا ينشر ولا يغيّر حكمًا ولا يرسل رسالة.
- الخطط محفوظة على الشائعة (سجلّها)، وتدخل التقرير الداخلي، ولا تُنشر.
"""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.agents import permissions as perm
from marsad.agents import tools as T
from marsad.audit import record
from marsad.claims import sensitivity
from marsad.db import utcnow
from marsad.engines import prompts
from marsad.models import User
from marsad.models.agents import VerificationAgent, VerificationPlan
from marsad.rbac.service import get_setting, set_setting

PLAN_TASK = "plan_verification"
STEP_TASK = "agent_step"
SETTINGS_KEY = "agents.plans"
DEFAULTS = {"max_steps": 8, "default_agent_id": None}
BASIC = "خطة أساسية (دون مساعد)"
STEP_STATUS = {"proposed": "مقترحة", "done": "نُفّذت", "running": "قيد التنفيذ", "skipped": "تُخطّيت", "failed": "تعذّرت",
               "blocked": "ممنوعة", "accepted": "أُضيف دليلها"}

prompts.PROMPTS.setdefault(PLAN_TASK, {
    "name": "اقتراح خطة تحقق",
    "version": "1.0",
    "guide": True,
    "system": "أنت مخطِّط تحقق صحفي يعمل بالعربية، يقترح ولا ينفّذ. " + prompts.GUARD,
    "instruction": (
        "اقترح خطة تحقق مرتبة للشائعة التالية: خطوات قليلة واضحة، كل خطوة أداة واحدة من قائمة الأدوات المذكورة فقط (بمفتاحها). "
        "لا تحكم على الشائعة ولا تقترح نشرًا أو رسالة أو تغيير حكم. اشرح سبب كل خطوة بجملة قصيرة. "
        'الشكل: {"steps": [{"tool": "مفتاح الأداة", "title": "ما تفعله الخطوة", "why": "لماذا", "params": {}}]}'
    ),
    "max_tokens": 1500,
})
prompts.PROMPTS.setdefault(STEP_TASK, {
    "name": "خطوة من وكيل مساعد",
    "version": "1.0",
    "guide": True,
    "system": "أنت وكيل تحقق مساعد يعمل بالعربية، تحلّل خطوة واحدة وتقترح ولا تحكم. " + prompts.GUARD,
    "instruction": (
        "نفّذ الخطوة المطلوبة على الشائعة والنص المرفقين فقط: ما الذي تجده، وما الذي يحتاج تأكدًا من مصدر. "
        "لا تخترع مصادر أو أرقامًا. لا تحكم على الشائعة. "
        'الشكل: {"findings": "ما وجدته باختصار", "to_check": ["ما يحتاج تأكدًا"], "suggested_evidence": "دليل مقترح بجملة أو فارغ"}'
    ),
    "max_tokens": 1200,
})


class PlanError(ValueError):
    pass


# ---------- الإعدادات ----------

def settings(db: Session) -> dict:
    return {**DEFAULTS, **(get_setting(db, SETTINGS_KEY, {}) or {})}


def save_settings(db: Session, actor: User, changes: dict) -> dict:
    cur = settings(db)
    new = {**cur, **{k: v for k, v in changes.items() if k in DEFAULTS}}
    try:
        new["max_steps"] = int(new["max_steps"])
    except (TypeError, ValueError):
        raise PlanError("أقصى عدد للخطوات رقم") from None
    if not 1 <= new["max_steps"] <= 12:
        raise PlanError("أقصى عدد للخطوات من 1 إلى 12")
    if new["default_agent_id"] is not None:
        a = db.get(VerificationAgent, int(new["default_agent_id"]))
        if a is None or a.mode != "main":
            raise PlanError("الوكيل الافتراضي وكيل «رئيسي» موجود")
    set_setting(db, SETTINGS_KEY, new, actor)
    return new


# ---------- الوكلاء ----------

def agent_dict(a: VerificationAgent | None) -> dict | None:
    if a is None:
        return None
    return {"id": a.id, "name": a.name, "rules": list(a.rules or []), "tools": list(a.tools or []), "mode": a.mode,
            "steps": a.steps, "engine": a.engine, "instructions": a.instructions}


def _usable(db: Session, agent_id: int | None, mode: str = "main") -> VerificationAgent | None:
    if not agent_id:
        return None
    a = db.get(VerificationAgent, int(agent_id))
    if a is None or not a.enabled:
        raise PlanError("الوكيل غير موجود أو متوقف. يشغّله المدير من «الإدارة ← وكلاء التحقق».")
    if a.mode != mode:
        raise PlanError("هذا وكيل «مساعد» يُستدعى لخطوة واحدة، لا لخطة كاملة." if mode == "main" else "اختر وكيلًا «مساعدًا».")
    return a


def helpers(db: Session) -> list[VerificationAgent]:
    return list(db.scalars(select(VerificationAgent).where(VerificationAgent.enabled.is_(True), VerificationAgent.mode == "helper")
                           .order_by(VerificationAgent.name)))


def allowed_tools(db: Session, a: VerificationAgent | None) -> list[str]:
    keys = list(a.tools) if a else [k for k in T.TOOLS]
    if "ask_agent" in keys and not helpers(db):
        keys.remove("ask_agent")
    return [k for k in keys if k in T.TOOLS]


def _engine_ids(db: Session, a: VerificationAgent | None) -> list[int] | None:
    if a is None or not a.engine:
        return None
    from marsad.models.engines import Engine

    e = db.scalar(select(Engine).where(Engine.name == a.engine))
    if e is None or not e.enabled:
        raise PlanError(f"محرك الوكيل «{a.engine}» غير موجود أو متوقف. عدّل ملف الوكيل أو اترك «المحرك:» فارغًا.")
    return [e.id]


def guide(db: Session, a: VerificationAgent | None, tools: list[str], max_steps: int) -> str:
    lines = []
    if a is not None and a.instructions:
        lines.append(f"تعليمات الوكيل «{a.name}» (من مدير البرنامج):\n{a.instructions.strip()}")
    lines.append("الأدوات المتاحة (استعمل المفتاح في tool):")
    for k in tools:
        t = T.TOOLS[k]
        ps = "، ".join(f"{pk}: {pv}" for pk, pv in t["params"].items())
        lines.append(f"- {k}: {t['name']} — {t['desc']}" + (f" (params: {ps})" if ps else ""))
        if k == "ask_agent":
            names = "، ".join(f"«{h.name}» ({h.description})" for h in helpers(db))
            lines.append(f"  الوكلاء المساعدون: {names}")
    lines.append(f"أقصى عدد للخطوات: {max_steps}.")
    return "\n".join(lines)


# ---------- الاقتراح ----------

def assistant_status(db: Session) -> dict:
    """هل يستطيع المساعد اقتراح خطة الآن؟ (r2 P2-13): إن لم يكن جاهزًا تتقدّم «الخطة الأساسية» ويُذكر السبب."""
    from marsad.engines import service as engines
    from marsad.models.engines import Engine

    if not engines.get_engine_settings(db).get("enabled", True):
        return {"ready": False, "reason": "المساعد الذكي متوقف الآن. يشغّله مدير البرنامج."}
    try:
        _, ids, _ = engines.resolve_engines(db, PLAN_TASK, None, None, None)
    except engines.EngineError:
        return {"ready": False, "reason": "المساعد الذكي غير جاهز: لم تُختر خدمة بعد. يُعدّه مدير البرنامج."}
    if not db.scalar(select(Engine.id).where(Engine.id.in_(ids), Engine.enabled.is_(True)).limit(1)):
        return {"ready": False, "reason": "المساعد الذكي غير جاهز: كل المحركات موقوفة. يشغّلها مدير البرنامج."}
    return {"ready": True, "reason": ""}


def claim_media(c) -> list[dict]:
    """صور الشائعة وفيديوهاتها المرفقة أدلةً، ليختار منها الصحفي في «هل ظهرت من قبل؟» بدل رقم الملف."""
    out, seen = [], set()
    for e in c.evidence:
        mid = (e.data or {}).get("media_id")
        if mid and mid not in seen:
            seen.add(mid)
            out.append({"id": int(mid), "title": (e.title or "ملف")[:120], "kind": (e.data or {}).get("media_kind") or "image"})
    return out


def _claim_text(db: Session, c) -> str:
    from marsad.models.monitoring import Item

    first = db.get(Item, c.first_item_id) if c.first_item_id else None
    notes = "\n".join(f"- دليل ({e.kind}): {e.title} {e.url}".strip() for e in c.evidence)
    return "\n\n".join(x for x in [first.text[:4000] if first and first.text else "", notes] if x)


def propose(db: Session, user: User, c, *, agent_id: int | None = None, mode: str | None = None,
            engine_ids: list[int] | None = None, cloud_reason: str | None = None, basic_only: bool = False) -> VerificationPlan:
    from marsad.engines import service as engines

    st = settings(db)
    a = _usable(db, agent_id or st["default_agent_id"]) if (agent_id or st["default_agent_id"]) else None
    tools = allowed_tools(db, a)
    max_steps = max(1, min(int(a.steps if a else st["max_steps"]), int(st["max_steps"])))
    plan = VerificationPlan(claim_id=c.id, agent_id=a.id if a else None, agent_name=a.name if a else "", max_steps=max_steps,
                            created_by=user.id, status="proposing")
    if not basic_only:
        data = {"claim": c.text, "text": _claim_text(db, c), "guide": guide(db, a, tools, max_steps)}
        case_id = sensitivity.case_id(db, c)  # من البيانات نفسها: صفحة أو دليل من تحقيق (r3 #1)
        b = engines.create_batch(db, user, PLAN_TASK, data, mode, engine_ids or _engine_ids(db, a), None,
                                 case_id=case_id, sensitivity=perm.claim_sensitivity(c, db),
                                 agent=agent_dict(a), cloud_reason=cloud_reason)
        b.merge_engine_id = None  # الخطط تُعرض جنبًا إلى جنب والصحفي يختار، لا دمج
        plan.batch_id = b.id
    db.add(plan)
    db.flush()
    record(db, user, "plan.propose", "claim", str(c.id), None,
           {"plan_id": plan.id, "agent": plan.agent_name, "batch_id": plan.batch_id, "basic": basic_only})
    return plan


_NUM = re.compile(r"[0-9٠-٩]+(?:[.,٫][0-9٠-٩]+)?\s*(?:٪|%|بالمئة|مليون|ألف|مليار)?")
_IMG = re.compile(r"(صورة|صور|فيديو|مقطع|تسجيل مصور)")
_OFFICIAL = re.compile(r"(وزير|وزارة|الحكومة|رئيس الوزراء|الناطق|المتحدث|مديرية|دائرة|هيئة|بيان رسمي|مسؤول|الأمن العام|الامن العام|"
                       r"الشرطة|الدفاع المدني|القوات المسلحة|الجيش|أمانة|امانة|بلدية|سلطة|مؤسسة)")


def basic_steps(db: Session, c, tools: list[str], max_steps: int) -> list[dict]:
    """خطة أساسية بقواعد ثابتة (دون مساعد): تعمل دون اتصال ودون مفتاح."""
    text = c.text or ""
    want: list[tuple[str, str, dict]] = [("seen_before", "هل مرّت هذه الشائعة على المكتب من قبل؟", {})]
    official = bool(_OFFICIAL.search(text) or c.speaker)
    if official:  # تُنسب إلى جهة رسمية: حسابها الرسمي قبل البحث العكسي (r5 #19)
        want.append(("official_sources", "راجع الحساب الرسمي للجهة المذكورة: هل نشرت هذا أو نفته؟", {}))
    if T._claim_urls(c):
        want.append(("link_check", "في الشائعة رابط: إلى أين يصل ومن يملكه؟", {"url": T._claim_urls(c)[0], "mode": "offline"}))
    if _IMG.search(text):
        want += [("reverse_image", "تذكر الشائعة صورة أو فيديو: ابحث عن أقدم ظهور له.", {}),
                 ("media_lab", "افحص الملف نفسه (البيانات الوصفية والمصدر).", {})]
    if _NUM.search(text):
        want.append(("official_figures", "في الشائعة رقم: هل يطابق الرقم الرسمي؟", {}))
    # «هل ظهرت من قبل؟» مرة واحدة: الخطوة الأولى تبحث في الأرشيف، فلا تتكرر «ما في أرشيف المرصد» بعدها (r5 #19)
    want += [("factcheck_archive", "هل تحققت منها منصة تحقق أخرى؟", {}),
             ("ask_human", "اسأل الجهة المعنية أو شاهدًا مباشرة.", {})]
    if "seen_before" not in tools:
        want.insert(-1, ("search_archive", "ما الذي في أرشيف المرصد عن الموضوع؟", {}))
    out, seen = [], set()
    for tool, why, params in want:
        if tool in tools and tool not in seen:
            seen.add(tool)
            out.append({"tool": tool, "title": T.tool_name(tool), "why": why, "params": params})
    return _number(out[:max_steps])


def _clean_params(tool: str, params) -> dict:
    if not isinstance(params, dict):
        return {}
    allowed = T.TOOLS[tool]["params"]
    out = {}
    for k, v in params.items():
        if k in allowed and isinstance(v, (str, int, float)):
            out[k] = str(v)[:500] if isinstance(v, str) else v
    if "media_id" in out:  # رقم ملف صحيح فقط (r3 #4): «abc» كان يرفع خطأ 500
        try:
            out["media_id"] = int(str(out["media_id"]).strip())
        except ValueError:
            out.pop("media_id")
    return out


def normalize(out: dict | None, tools: list[str], max_steps: int) -> tuple[list[dict], list[str]]:
    """خطوات صالحة فقط من مخرج المحرك: أداة من القائمة، ونص قصير، ومعاملات معروفة. ما رُفض يُذكر."""
    steps, dropped = [], []
    raw = (out or {}).get("steps") if isinstance(out, dict) else None
    for s in raw if isinstance(raw, list) else []:
        if not isinstance(s, dict):
            continue
        tool = str(s.get("tool", "")).strip()
        if tool not in tools:
            dropped.append(tool or "—")
            continue
        params = _clean_params(tool, s.get("params"))
        step = {"tool": tool, "title": str(s.get("title") or T.tool_name(tool))[:200],
                "why": str(s.get("why") or "")[:400], "params": params}
        if tool == "link_check" and params.get("url") and params.get("mode") != "archive":
            # رابط كتبه المحرك (قد يُبنى من نص سري): «دون فتح» حتى يختار الصحفي غيرها في «عدّلها» (r3 #5)
            params["mode"], step["ai_url"] = "offline", True
        steps.append(step)
    if len(steps) > max_steps:
        dropped += [f"خطوات زائدة ({len(steps) - max_steps})"]
        steps = steps[:max_steps]
    return _number(steps), dropped


def _number(steps: list[dict]) -> list[dict]:
    return [{**s, "n": i, "status": s.get("status", "proposed")} for i, s in enumerate(steps, 1)]


def _agent(db: Session, plan: VerificationPlan) -> VerificationAgent | None:
    return db.get(VerificationAgent, plan.agent_id) if plan.agent_id else None


def proposals(db: Session, plan: VerificationPlan, c) -> dict:
    """ما اقترحه كل محرك (قراءة فقط)، والخطة الأساسية، وهل اختلفت الخطط."""
    from marsad.models.engines import EngineBatch

    a = _agent(db, plan)
    tools = allowed_tools(db, a)
    rows = []
    status = "done"
    if plan.batch_id:
        b = db.get(EngineBatch, plan.batch_id)
        status = b.status if b else "done"
        for r in (b.runs if b else []):
            if r.task != PLAN_TASK:
                continue
            steps, dropped = normalize(r.output, tools, plan.max_steps) if r.status == "ok" else ([], [])
            rows.append({"run_id": r.id, "engine": r.engine_name, "status": r.status, "error": r.error or "",
                         "steps": steps, "dropped": dropped})
    ok = [r for r in rows if r["status"] == "ok" and r["steps"]]
    sigs = {tuple(s["tool"] for s in r["steps"]) for r in ok}
    rows.append({"run_id": 0, "engine": BASIC, "status": "ok", "error": "", "steps": basic_steps(db, c, tools, plan.max_steps),
                 "dropped": [], "basic": True})
    return {"batch_status": status, "proposals": rows, "differ": len(sigs) > 1,
            "differ_text": "اقترحت المحركات خططًا مختلفة: قارن بينها واختر ما تراه، فالقرار لك." if len(sigs) > 1 else ""}


def choose(db: Session, user: User, plan: VerificationPlan, c, run_id: int) -> VerificationPlan:
    if plan.status != "proposing":
        raise PlanError("اختيرت خطة هذا الطلب من قبل")
    p = proposals(db, plan, c)
    pick = next((r for r in p["proposals"] if r["run_id"] == run_id), None)
    if pick is None or pick["status"] != "ok" or not pick["steps"]:
        raise PlanError("هذا الاقتراح غير متاح (لم يكتمل أو لا خطوات صالحة فيه)")
    if run_id and p["batch_status"] != "done":
        raise PlanError("انتظر انتهاء الاقتراحات")
    plan.steps, plan.source, plan.status = pick["steps"], pick["engine"], "active"
    plan.chosen_by, plan.chosen_at = user.id, utcnow()
    others = [r["engine"] for r in p["proposals"] if r["run_id"] != run_id and r["status"] == "ok" and r["steps"]]
    record(db, user, "plan.choose", "claim", str(c.id), None,
           {"plan_id": plan.id, "source": pick["engine"], "steps": len(pick["steps"]), "others": others, "differ": p["differ"]})
    return plan


# ---------- الخطوات ----------

def _step(plan: VerificationPlan, n: int) -> dict:
    for s in plan.steps or []:
        if s["n"] == n:
            return s
    raise PlanError("الخطوة غير موجودة")


def _save(plan: VerificationPlan, step: dict) -> None:
    plan.steps = [step if s["n"] == step["n"] else s for s in plan.steps]  # نسخة جديدة كي يُحفظ تغيير JSON


def _active(plan: VerificationPlan) -> None:
    if plan.status != "active":
        raise PlanError("اختر خطة أولًا" if plan.status == "proposing" else "أُغلقت هذه الخطة")


def _ctx(plan: VerificationPlan, n: int) -> dict:
    return {"claim_id": plan.claim_id, "plan_id": plan.id, "step": n}


def run_step(db: Session, user: User, plan: VerificationPlan, c, n: int) -> dict:
    """ينفّذ الخطوة عبر القواعد. «اسأل» يرفع NeedsPermission (بطاقة الطلب)؛ «امنع» يُحفظ في الخطوة «ممنوعة»."""
    _active(plan)
    s = dict(_step(plan, n))
    if s["status"] in ("accepted", "skipped"):
        raise PlanError("هذه الخطوة انتهت")
    a = _agent(db, plan)
    if s["tool"] not in allowed_tools(db, a):
        raise PlanError("هذه الأداة ليست من أدوات الوكيل")
    ad = agent_dict(a)
    try:
        if s["tool"] == "ask_agent":
            res = _ask_helper(db, user, plan, c, s, ad)
        else:
            res = T.run(db, user, s["tool"], s.get("params") or {}, c, agent=ad, ctx=_ctx(plan, n))
        s["status"] = "running" if res.get("batch_id") else "done"
    except perm.Denied as e:
        res, s["status"] = {"summary": str(e), "details": {}, "evidence": None}, "blocked"
    except (T.ToolError, PlanError) as e:
        res, s["status"] = {"summary": str(e), "details": {}, "evidence": None}, "failed"
    s["result"] = {k: v for k, v in res.items() if k != "evidence"}
    s["suggestion"] = res.get("evidence")
    s["batch_id"] = res.get("batch_id")
    s["by"], s["at"] = user.id, utcnow().isoformat()
    _save(plan, s)
    record(db, user, "plan.step_run", "claim", str(c.id), None,
           {"plan_id": plan.id, "step": n, "tool": s["tool"], "status": s["status"], **_opened(s, res)})
    return s


def _opened(s: dict, res: dict) -> dict:
    """ما فتحه البرنامج في هذه الخطوة، لسجل العمليات (r3 #15): المواقع وطريقة الفتح، دون نص الشائعة."""
    from urllib.parse import urlsplit

    d = (res or {}).get("details") or {}
    if s["tool"] == "link_check" and d.get("link_check"):
        r = d["link_check"]
        hosts = [h.get("host") for h in r.get("hops") or [] if h.get("host")]
        try:
            first = (urlsplit(r.get("url") or "").hostname or "").lower()
        except ValueError:
            first = ""
        return {"mode": r.get("mode", ""), "hosts": list(dict.fromkeys([first, *hosts]))[:12] if first or hosts else [],
                "opened": bool(r.get("opened_warning"))}
    if s["tool"] == "link_check":
        return {"mode": (s.get("params") or {}).get("mode", "")}
    if s["tool"] == "weather" and d.get("weather"):
        wr = d["weather"]
        src = str(wr.get("source") or wr.get("source_name") or "")
        return {"host": "cds.climate.copernicus.eu" if "era5" in src.lower() or "copernicus" in src.lower() else "archive-api.open-meteo.com",
                "mode": "direct", "source": str(wr.get("source_name") or "")[:80]}
    return {}


def _ask_helper(db: Session, user: User, plan: VerificationPlan, c, s: dict, main: dict | None) -> dict:
    from marsad.engines import service as engines

    name = str((s.get("params") or {}).get("agent") or "").strip()
    h = next((x for x in helpers(db) if x.name == name), None)
    if h is None:
        names = "، ".join(f"«{x.name}»" for x in helpers(db)) or "لا يوجد"
        raise PlanError(f"اختر وكيلًا مساعدًا مشغّلًا في «عدّلها» ({names}).")
    hd = agent_dict(h)
    layered = {"name": h.name, "layers": [x for x in [(main or {}).get("rules") or [], hd["rules"]] if x]}
    task_line = f"الخطوة المطلوبة: {s.get('title')}. {s.get('why') or ''}"
    data = {"claim": c.text, "text": _claim_text(db, c), "guide": guide(db, h, [], 1).replace("أقصى عدد للخطوات: 1.", "") + "\n" + task_line}
    case_id = sensitivity.case_id(db, c)
    b = engines.create_batch(db, user, STEP_TASK, data, "single", _engine_ids(db, h), None, case_id=case_id,
                             sensitivity=perm.claim_sensitivity(c, db), agent=layered)
    return {"summary": f"أُرسلت الخطوة إلى «{h.name}». ستظهر النتيجة هنا حين تكتمل.", "details": {"agent": h.name}, "batch_id": b.id}


def helper_result(db: Session, s: dict) -> dict | None:
    """نتيجة الوكيل المساعد (قراءة فقط): الحالة والمخرج إن اكتمل."""
    from marsad.models.engines import EngineBatch

    if not s.get("batch_id"):
        return None
    b = db.get(EngineBatch, s["batch_id"])
    if b is None:
        return None
    run = next((r for r in b.runs if r.task == STEP_TASK), None)
    out = run.output if run is not None and run.status == "ok" else None
    findings = str((out or {}).get("findings") or "")[:3000]
    to_check = [str(x)[:300] for x in ((out or {}).get("to_check") or []) if isinstance(x, (str, int, float))][:8]
    return {"status": b.status, "ok": out is not None, "error": run.error if run is not None and run.status != "ok" else "",
            "engine": run.engine_name if run is not None else "", "findings": findings, "to_check": to_check,
            "suggested": str((out or {}).get("suggested_evidence") or "")[:1000]}


def skip_step(db: Session, user: User, plan: VerificationPlan, c, n: int) -> dict:
    _active(plan)
    s = dict(_step(plan, n))
    if s["status"] == "accepted":
        raise PlanError("أُضيف دليل هذه الخطوة؛ لا تُتخطّى")
    s["status"], s["by"], s["at"] = "skipped", user.id, utcnow().isoformat()
    _save(plan, s)
    record(db, user, "plan.step_skip", "claim", str(c.id), None, {"plan_id": plan.id, "step": n, "tool": s["tool"]})
    return s


def edit_step(db: Session, user: User, plan: VerificationPlan, c, n: int, changes: dict) -> dict:
    _active(plan)
    s = dict(_step(plan, n))
    if s["status"] == "accepted":
        raise PlanError("أُضيف دليل هذه الخطوة؛ لا تُعدَّل")
    tool = changes.get("tool") or s["tool"]
    if tool not in allowed_tools(db, _agent(db, plan)):
        raise PlanError("هذه الأداة ليست من أدوات الوكيل")
    before = {k: s.get(k) for k in ("tool", "title", "why", "params")}
    s["tool"] = tool
    for k in ("title", "why"):
        if k in changes:
            s[k] = str(changes[k] or "")[:400]
    if "params" in changes:
        s["params"] = _clean_params(tool, changes["params"])
        s.pop("ai_url", None)  # اختار الصحفي الرابط والطريقة بنفسه
    s["status"], s["edited"] = "proposed", True
    s.pop("result", None)
    s.pop("suggestion", None)
    s.pop("batch_id", None)
    _save(plan, s)
    record(db, user, "plan.step_edit", "claim", str(c.id), before, {"plan_id": plan.id, "step": n, **{k: s.get(k) for k in before}})
    return s


def accept_step(db: Session, user: User, plan: VerificationPlan, c, n: int, title: str | None = None, note: str | None = None) -> dict:
    """«اقبله دليلًا»: ضغطة الصحفي نفسها هي الموافقة على add_evidence (و«امنع» يبقى نافذًا). الدليل دون درجة: الدرجة للصحفي."""
    from marsad.claims import core
    from marsad.models.claims import Evidence

    _active(plan)
    s = dict(_step(plan, n))
    sug = s.get("suggestion")
    if s["tool"] == "ask_agent" and not sug:
        hr = helper_result(db, s)
        if hr and hr["ok"]:
            sug = {"kind": "note", "title": f"من خطة التحقق: رأي «{(s.get('params') or {}).get('agent', '')}»",
                   "note": hr["findings"] + ("\nيحتاج تأكدًا: " + "؛ ".join(hr["to_check"]) if hr["to_check"] else ""), "url": "", "data": {}}
    if s["status"] == "accepted":
        raise PlanError("أُضيف دليل هذه الخطوة من قبل")
    if not sug:
        raise PlanError("لا دليل مقترح في هذه الخطوة")
    perm.check(db, user, "add_evidence", s["tool"], agent=agent_dict(_agent(db, plan)), context=_ctx(plan, n), explicit=True)
    data = {**(sug.get("data") or {}), "plan_id": plan.id, "plan_step": n, "suggested_by": "assistant",
            "agent": plan.agent_name or "", "tool": s["tool"]}
    e = Evidence(claim_id=c.id, kind=sug.get("kind") or "note", title=(title if title is not None else sug.get("title") or "")[:500],
                 url=sug.get("url") or "", note=(note if note is not None else sug.get("note") or "")[:4000], grade="",
                 added_by=user.id, data=data)
    e.is_conclusive = False
    db.add(e)
    if c.status == "new":
        c.status = "investigating"
    db.flush()
    core.refresh_search(db, c)
    s["status"], s["evidence_id"], s["by"], s["at"] = "accepted", e.id, user.id, utcnow().isoformat()
    _save(plan, s)
    record(db, user, "evidence.add", "claim", str(c.id), None, {"evidence_id": e.id, "kind": e.kind, "grade": "", "plan_id": plan.id})
    record(db, user, "plan.step_accept", "claim", str(c.id), None, {"plan_id": plan.id, "step": n, "evidence_id": e.id})
    return s


def close(db: Session, user: User, plan: VerificationPlan, c) -> None:
    plan.status = "closed"
    record(db, user, "plan.close", "claim", str(c.id), None, {"plan_id": plan.id})


# ---------- العرض ----------

def view(db: Session, plan: VerificationPlan, c, names: dict[int, str] | None = None) -> dict:
    steps = []
    for s in plan.steps or []:
        x = {**s, "tool_name": T.tool_name(s["tool"]), "kind": T.TOOLS.get(s["tool"], {}).get("kind", "auto"),
             "status_ar": STEP_STATUS.get(s["status"], s["status"])}
        if s["tool"] == "ask_agent":
            x["helper"] = helper_result(db, s)
        steps.append(x)
    out = {"id": plan.id, "claim_id": plan.claim_id, "agent": plan.agent_name, "status": plan.status, "source": plan.source,
           "max_steps": plan.max_steps, "created_at": plan.created_at.isoformat(), "created_by": (names or {}).get(plan.created_by or 0, ""),
           "chosen_at": plan.chosen_at.isoformat() if plan.chosen_at else None, "steps": steps, "batch_id": plan.batch_id}
    if plan.status == "proposing":
        out.update(proposals(db, plan, c))
    return out


def for_claim(db: Session, c) -> list[VerificationPlan]:
    return list(db.scalars(select(VerificationPlan).where(VerificationPlan.claim_id == c.id).order_by(VerificationPlan.id.desc())))


def report_blocks(db: Session, c) -> list[tuple]:
    """خطط التحقق في التقرير الداخلي للشائعة (لا تُنشر)."""
    plans = [p for p in for_claim(db, c) if p.status != "proposing"]
    if not plans:
        return []
    from marsad.core.exports import Table

    blocks: list[tuple] = [("h", f"خطط التحقق ({len(plans)})"),
                           ("notice", "خطط اقترحها المساعد الذكي أو «الخطة الأساسية» واختارها الصحفي. داخلية: لا تُنشر.")]
    for p in plans:
        blocks.append(("kv", [("الخطة", f"#{p.id} — {p.source or BASIC}" + (f" — {p.agent_name}" if p.agent_name else "")),
                              ("اختيرت", p.chosen_at or p.created_at)]))
        blocks.append(("table", Table("الخطوات", [("n", "#"), ("tool", "الأداة"), ("title", "الخطوة"), ("status", "الحالة"), ("result", "النتيجة")],
                                      [{"n": s["n"], "tool": T.tool_name(s["tool"]), "title": s.get("title", ""),
                                        "status": STEP_STATUS.get(s["status"], s["status"]),
                                        "result": ((s.get("result") or {}).get("summary") or "")[:300]} for s in p.steps or []],
                                      {"widths": {"n": 4, "tool": 18, "title": 30, "status": 12, "result": 36}})))
    return blocks
