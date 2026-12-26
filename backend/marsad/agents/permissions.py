"""«اسمح / اسأل / امنع»: ما يُسمح للمساعد الذكي (المحركات والوكلاء) أن يفعله أو يطلقه في البرنامج.

مأخوذ من فكرة في opencode (MIT): قاعدة = {الفعل، المورد بنمط فيه *، الأثر}، وآخر قاعدة مطابقة هي التي تحكم.
أُعيدت كتابته بلغة البرنامج وقواعده:

- القواعد الأساسية (BASE) ثم قواعد المدير بترتيبها، وآخر مطابقة تحكم.
- قاعدة يقفلها المدير («لا يغيّرها غير المدير»): لا تسوّيها موافقة «دائمًا لهذا» من الصحفي، ولا يغيّرها غير مدير البرنامج.
- قواعد الوكيل تضيّق ولا توسّع: الأثر النهائي هو الأشد بين قاعدة المدير وقاعدة الوكيل (امنع > اسأل > اسمح).
- عدة موارد في طلب واحد (شائعة «سري» تذكر «أشخاصًا عاديين»): الأشد بينها.
- «اسأل»: تسوّيه قاعدة شخصية («دائمًا لهذا») أو موافقة «مرة واحدة» لم تُستعمل خلال 15 دقيقة، وإلا يُطلب من الصحفي.
- «امنع» لا تسوّيه أي موافقة. و«إضافة دليل» لا تكون «اسمح» أبدًا: المساعد لا يكتب دليلًا دون ضغطة الصحفي.

كل ذلك يُفرض في الخادم؛ الواجهة تعرض بطاقة الطلب فقط.
"""

from __future__ import annotations

import fnmatch
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.models import User
from marsad.models.agents import AssistantGrant
from marsad.rbac.service import get_setting, set_setting

SETTINGS_KEY = "assistant.rules"
ONCE_MINUTES = 15

EFFECTS = {"allow": "اسمح", "ask": "اسأل", "deny": "امنع"}
_RANK = {"allow": 0, "ask": 1, "deny": 2}

SENSITIVITY = {"public": "عام", "secret": "سري", "case": "تحقيق", "private_people": "أشخاص عاديون"}
GROUPS = {"@official": "المواقع الرسمية الموثّقة", "@shorteners": "الروابط المختصرة", "@known": "المواقع المعروفة"}

ACTIONS: dict[str, dict] = {
    "send_cloud": {"name": "إرسال نص إلى خدمة ذكاء اصطناعي سحابية", "resource": "حساسية المادة",
                   "resources": SENSITIVITY,
                   "hint": "النماذج المحلية على هذا الجهاز لا تحتاج هذا الإذن. قاعدة «سبب الإرسال» لمواد التحقيقات تبقى كما هي."},
    "fetch_url": {"name": "فتح رابط من البرنامج", "resource": "الموقع",
                  "resources": GROUPS, "hint": "يفتح البرنامج الرابط بطبقة الجلب الآمنة؛ صاحب الموقع قد يعرف أن أحدًا فتحه."},
    "use_archive": {"name": "القراءة من أرشيف المرصد", "resource": "ما يُقرأ",
                    "resources": {"claims": "الشائعات وأحكامها", "items": "الأخبار المرصودة", "factchecks": "أحكام منصات التحقق",
                                  "figures": "الأرقام المرجعية", "officials": "الجهات الرسمية"},
                    "hint": "قراءة فقط: لا تغيّر شيئًا."},
    "add_evidence": {"name": "إضافة دليل مقترح إلى شائعة", "resource": "الأداة التي أنتجته",
                     "resources": {}, "hint": "لا يُضاف دليل إلا بضغطة «اقبله دليلًا» من الصحفي، مهما كانت القاعدة."},
    "run_lab": {"name": "تشغيل أداة من المختبر", "resource": "الأداة", "resources": {}, "hint": "أدوات تعمل على هذا الجهاز."},
    "web_search": {"name": "البحث في خدمة على الإنترنت", "resource": "الخدمة", "resources": {"google_factcheck": "Google Fact Check"},
                   "hint": "يُرسل نص الشائعة إلى الخدمة."},
}

# القواعد الأساسية (آمنة افتراضيًا). قواعد المدير تأتي بعدها فتغلبها، إلا ما يمنعه validate_rule.
BASE: list[dict] = [
    {"action": "*", "resource": "*", "effect": "ask"},
    {"action": "send_cloud", "resource": "*", "effect": "ask"},
    {"action": "send_cloud", "resource": "public", "effect": "allow"},
    {"action": "fetch_url", "resource": "*", "effect": "ask"},
    {"action": "fetch_url", "resource": "@known", "effect": "allow"},
    {"action": "fetch_url", "resource": "@official", "effect": "allow"},
    {"action": "fetch_url", "resource": "@shorteners", "effect": "deny"},
    {"action": "use_archive", "resource": "*", "effect": "allow"},
    {"action": "add_evidence", "resource": "*", "effect": "ask"},
    {"action": "run_lab", "resource": "*", "effect": "allow"},
    {"action": "web_search", "resource": "*", "effect": "ask"},
]


class PermissionError_(Exception):
    """رفض أو طلب إذن؛ لا يرث EngineError كي لا تحوّله المسارات إلى رسالة 422 عادية."""


class NeedsPermission(PermissionError_):
    def __init__(self, request: dict):
        super().__init__(request["message"])
        self.request = request


class Denied(PermissionError_):
    def __init__(self, message: str, action: str = "", resource: str = ""):
        super().__init__(message)
        self.action, self.resource = action, resource


class RuleError(ValueError):
    pass


# ---------- القواعد ----------

def admin_rules(db: Session) -> list[dict]:
    return list((get_setting(db, SETTINGS_KEY, {}) or {}).get("rules") or [])


def validate_rule(r: dict) -> dict:
    action = str(r.get("action", "")).strip()
    resource = str(r.get("resource", "")).strip() or "*"
    effect = str(r.get("effect", "")).strip()
    if action != "*" and action not in ACTIONS:
        raise RuleError(f"فعل غير معروف: «{action}»")
    if effect not in EFFECTS:
        raise RuleError("الأثر واحد من: اسمح، اسأل، امنع")
    if len(resource) > 200:
        raise RuleError("المورد طويل جدًا")
    if action == "send_cloud":
        resource = {v: k for k, v in SENSITIVITY.items()}.get(resource, resource)
    if effect == "allow" and action in ("add_evidence", "*"):
        raise RuleError("لا يُسمح للمساعد بإضافة دليل دون موافقة الصحفي: اختر «اسأل» أو «امنع».")
    if action == "send_cloud" and resource not in SENSITIVITY and resource != "*":
        raise RuleError("مورد الإرسال السحابي واحد من: عام، سري، تحقيق، أشخاص عاديون (أو * للكل).")
    return {"action": action, "resource": resource.lower() if action == "fetch_url" else resource, "effect": effect,
            "locked": bool(r.get("locked")), "note": str(r.get("note", "") or "")[:200]}


def save_admin_rules(db: Session, actor: User, rules: list[dict], *, can_lock: bool) -> list[dict]:
    """يحفظ قواعد المدير. القاعدة المقفلة لا يحذفها ولا يعدّلها ولا يضيفها إلا مدير البرنامج (can_lock)."""
    clean = [validate_rule(r) for r in rules]
    if not can_lock:
        old_locked = [r for r in admin_rules(db) if r.get("locked")]
        new_locked = [r for r in clean if r["locked"]]
        if [_sig(r) for r in old_locked] != [_sig(r) for r in new_locked]:
            raise RuleError("القواعد المقفلة لا يغيّرها غير مدير البرنامج.")
    set_setting(db, SETTINGS_KEY, {"rules": clean}, actor)
    record(db, actor, "assistant.rules", "setting", SETTINGS_KEY, None, {"rules": len(clean), "locked": sum(r["locked"] for r in clean)})
    return clean


def _sig(r: dict) -> tuple:
    return (r.get("action"), r.get("resource"), r.get("effect"))


def ruleset(db: Session) -> list[dict]:
    return [{**r, "base": True, "locked": False} for r in BASE] + [{**r, "base": False} for r in admin_rules(db)]


# ---------- المطابقة ----------

def _group(db: Session | None, group: str, resource: str) -> bool:
    from marsad.deskx import links

    host = resource.lower().removeprefix("www.")
    dom = links.registrable(host)
    if group == "@shorteners":
        return host in links.SHORTENERS or dom in links.SHORTENERS
    if group == "@official":
        return dom in set(links._outlet_domains(db, True)) or host.endswith((".gov.jo", ".mil.jo"))
    if group == "@known":
        return dom in set(links.KNOWN) and not links.is_platform(host)
    return False


def matches(db: Session | None, pattern: str, resource: str) -> bool:
    if pattern == "*":
        return True
    if pattern.startswith("@") and pattern in GROUPS:
        return _group(db, pattern, resource)
    return fnmatch.fnmatchcase(resource.lower(), pattern.lower())


def _last(db: Session | None, rules: list[dict], action: str, resource: str) -> dict | None:
    for r in reversed(rules):
        if (r["action"] == "*" or r["action"] == action) and matches(db, r["resource"], resource):
            return r
    return None


def _stricter(a: str, b: str) -> str:
    return a if _RANK[a] >= _RANK[b] else b


def _layers(agent_rules) -> list[list[dict]]:
    """قواعد وكيل واحد (قائمة)، أو عدة وكلاء معًا (قائمة قوائم: الخطة الرئيسية ووكيلها المساعد)؛ كل طبقة تضيّق وحدها."""
    if not agent_rules:
        return []
    if isinstance(agent_rules[0], list):
        return [x for x in agent_rules if x]
    return [agent_rules]


def evaluate(db: Session, action: str, resource: str, agent_rules: list | None = None) -> dict:
    """الأثر لهذا المورد: آخر قاعدة مطابقة (الأساسية ثم المدير)، ثم يضيّقه الوكيل إن كانت له قاعدة."""
    rule = _last(db, ruleset(db), action, resource) or {"action": action, "resource": "*", "effect": "ask", "locked": False, "base": True}
    effect, by = rule["effect"], "admin" if not rule.get("base") else "base"
    for layer in _layers(agent_rules):
        ar = _last(db, [validate_rule(x) for x in layer], action, resource)
        if ar and _RANK[ar["effect"]] > _RANK[effect]:
            effect, by = ar["effect"], "agent"
    if action == "add_evidence" and effect == "allow":  # احتياط: لا يصل «اسمح» هنا أبدًا
        effect = "ask"
    return {"effect": effect, "locked": bool(rule.get("locked")), "by": by, "rule": rule}


def evaluate_all(db: Session, action: str, resources: list[str], agent_rules: list | None = None) -> dict:
    worst = None
    for res in resources or ["*"]:
        e = {**evaluate(db, action, res, agent_rules), "resource": res}
        if worst is None or _RANK[e["effect"]] > _RANK[worst["effect"]] or (e["effect"] == worst["effect"] and e["locked"]):
            worst = e
    return worst


# ---------- الموافقات ----------

def personal_rules(db: Session, user: User) -> list[AssistantGrant]:
    return list(db.scalars(select(AssistantGrant).where(AssistantGrant.user_id == user.id, AssistantGrant.kind == "always")
                           .order_by(AssistantGrant.id)))


def _settled(db: Session, user: User, action: str, resource: str, consume: bool, allow_always: bool = True) -> str | None:
    if allow_always:
        for g in personal_rules(db, user):
            # موافقة شخصية لمورد واحد بعينه؛ نمط قديم محفوظ قبل 27 ديسمبر (مثل «**») لا يسوّي شيئًا (r3 #2)
            if g.action == action and not any(ch in _WILD for ch in g.resource) and g.resource.lower() == resource.lower():
                return "always"
    now = utcnow()
    g = db.scalar(select(AssistantGrant).where(
        AssistantGrant.user_id == user.id, AssistantGrant.kind == "once", AssistantGrant.action == action,
        AssistantGrant.resource == resource, AssistantGrant.used_at.is_(None), AssistantGrant.expires_at > now,
    ).order_by(AssistantGrant.id))
    if g is None:
        return None
    if consume:
        g.used_at = now  # تُستهلك مع نجاح العملية نفسها (إن فشلت يُلغى الاستهلاك مع إلغاء الطلب كله)
    return "once"


def label(action: str, resource: str) -> str:
    a = ACTIONS.get(action, {})
    return (a.get("resources") or {}).get(resource, resource)


def check(db: Session, user: User | None, action: str, resources: str | list[str], *, agent: dict | None = None,
          context: dict | None = None, consume: bool = True, explicit: bool = False) -> str:
    """يعيد «allow» أو «once» أو «always» أو «settled» (كيف سُمح)، أو يرفع Denied أو NeedsPermission.
    explicit: الطلب نفسه ضغطة واضحة من الصحفي على هذا الفعل بعينه، فتسوّي «اسأل» (لا «امنع»)."""
    res = [resources] if isinstance(resources, str) else list(resources)
    ev = evaluate_all(db, action, res, _agent_rules(agent))
    name = ACTIONS.get(action, {}).get("name", action)
    who = f"الوكيل «{agent['name']}»" if agent and agent.get("name") else "المساعد الذكي"
    if ev["effect"] == "deny":
        why = "بقاعدة الوكيل" if ev["by"] == "agent" else "بقواعد المدير"
        raise Denied(f"{who} ممنوع من «{name}» لـ«{label(action, ev['resource'])}» {why}. "
                     "يغيّرها المدير من «الإدارة ← المساعد الذكي ← ما يُسمح له».", action, ev["resource"])
    if ev["effect"] == "allow":
        return "allow"
    if user is None:  # لا أحد يجيب (عمل في الخلفية): «اسأل» = «امنع»
        raise Denied(f"«{name}» يحتاج موافقة صحفي، ولا أحد يجيب الآن.", action, ev["resource"])
    how = "settled"
    for r in res:
        e = evaluate(db, action, r, _agent_rules(agent))
        if e["effect"] == "allow":
            continue
        if explicit:  # ضغطة الصحفي نفسها على زر واضح (مثل «اقبله دليلًا») هي الجواب
            continue
        if action == "add_evidence":
            raise NeedsPermission(request(action, r, agent=agent, context=context, locked=True))
        how = _settled(db, user, action, r, consume, allow_always=not e["locked"])
        if how is None:
            raise NeedsPermission(request(action, r, agent=agent, context=context, locked=e["locked"]))
    return how


def _agent_rules(agent: dict | None) -> list:
    if not agent:
        return []
    return agent.get("layers") or agent.get("rules") or []


def request(action: str, resource: str, *, agent: dict | None = None, context: dict | None = None, locked: bool = False) -> dict:
    a = ACTIONS.get(action, {})
    who = f"الوكيل «{agent['name']}»" if agent and agent.get("name") else "المساعد الذكي"
    what = label(action, resource)
    msg = f"{who} يطلب: {a.get('name', action)} — «{what}». هل توافق؟"
    return {"action": action, "action_name": a.get("name", action), "resource": resource, "resource_label": what,
            "hint": a.get("hint", ""), "message": msg, "can_always": not locked and action != "add_evidence",
            "agent": (agent or {}).get("name", ""), "context": {k: v for k, v in (context or {}).items() if isinstance(v, (int, str))}}


REPLIES = {"once": "مرة واحدة", "always": "دائمًا لهذا", "reject": "ارفض"}


def answer(db: Session, user: User, action: str, resource: str, reply: str, context: dict | None = None,
           agent_rules: list[dict] | None = None) -> dict:
    if action not in ACTIONS:
        raise RuleError("فعل غير معروف")
    if reply not in REPLIES:
        raise RuleError("الجواب: مرة واحدة، أو دائمًا لهذا، أو ارفض")
    resource = (resource or "").strip()[:300] or "*"
    if action == "fetch_url":
        resource = resource.lower()
    ev = evaluate(db, action, resource, agent_rules)
    ctx = {k: v for k, v in (context or {}).items() if isinstance(v, (int, str))}
    if reply != "reject":
        if ev["effect"] == "deny":
            raise RuleError("هذا ممنوع بقواعد المدير، فلا تسوّيه موافقة.")
        if reply == "always" and (ev["locked"] or action == "add_evidence"):
            raise RuleError("هذه القاعدة مقفلة من المدير: الموافقة «مرة واحدة» فقط.")
        if reply == "always":
            resource = _exact_resource(action, resource)
        g = AssistantGrant(user_id=user.id, action=action, resource=resource, kind=reply, context=ctx,
                           expires_at=utcnow() + timedelta(minutes=ONCE_MINUTES) if reply == "once" else None)
        if reply == "always":
            old = db.scalar(select(AssistantGrant).where(AssistantGrant.user_id == user.id, AssistantGrant.kind == "always",
                                                         AssistantGrant.action == action, AssistantGrant.resource == resource))
            if old is not None:
                g = old
        if g.id is None:
            db.add(g)
    record(db, user, f"assistant.permission_{reply}", "user", str(user.id), None,
           {"action": action, "resource": resource, **ctx})
    db.flush()
    return {"reply": reply, "reply_ar": REPLIES[reply]}


_WILD = set("*?[]@!")


def _exact_resource(action: str, resource: str) -> str:
    """«دائمًا لهذا» لمورد واحد بعينه (r3 #2): لا أنماط (* ? [ ] @ !) فلا تسمح ضغطة واحدة بكل شيء.
    الإرسال السحابي: مفتاح حساسية معروف (أو اسمه العربي). فتح رابط: اسم نطاق صحيح بأحرف صغيرة."""
    import re

    r = (resource or "").strip()
    if not r or any(ch in _WILD for ch in r):
        raise RuleError("«دائمًا لهذا» لمورد محدد بعينه، لا لنمط أو للكل.")
    if action == "send_cloud":
        r = {v: k for k, v in SENSITIVITY.items()}.get(r, r)
        if r not in SENSITIVITY:
            raise RuleError("مورد الإرسال السحابي واحد من: عام، سري، تحقيق، أشخاص عاديون.")
    elif action == "fetch_url":
        r = r.lower().rstrip(".")
        if not re.fullmatch(r"(?=.{1,253}$)([a-z0-9\u0621-\u064a-]{1,63}\.)*[a-z0-9\u0621-\u064a-]{1,63}(:\d{1,5})?", r):
            raise RuleError("«دائمًا لهذا» لفتح الروابط: اسم موقع واحد (مثل example.com).")
    elif action == "web_search":
        if r not in ACTIONS["web_search"]["resources"]:
            raise RuleError("خدمة بحث غير معروفة.")
    return r


def remove_personal(db: Session, user: User, gid: int) -> bool:
    g = db.get(AssistantGrant, gid)
    if g is None or g.user_id != user.id or g.kind != "always":
        return False
    record(db, user, "assistant.personal_remove", "user", str(user.id), {"action": g.action, "resource": g.resource}, None)
    db.delete(g)
    return True


def rule_view(r: dict) -> dict:
    a = ACTIONS.get(r["action"], {})
    return {**r, "action_name": "كل الأفعال" if r["action"] == "*" else a.get("name", r["action"]),
            "resource_label": "الكل" if r["resource"] == "*" else label(r["action"], r["resource"]),
            "effect_name": EFFECTS[r["effect"]]}


def catalog() -> dict:
    return {"actions": [{"key": k, **v, "resources": [{"key": rk, "label": rv} for rk, rv in v["resources"].items()]}
                        for k, v in ACTIONS.items()],
            "effects": [{"key": k, "label": v} for k, v in EFFECTS.items()], "replies": REPLIES}


# ---------- حساسية المادة ----------

def claim_sensitivity(c, db: Session | None = None) -> list[str]:
    """موارد «إرسال نص إلى خدمة سحابية» لهذه الشائعة. مع db تُشتق من البيانات نفسها (claims/sensitivity: روابط التحقيق
    وعلامة «سرية» و«أشخاص عاديون»)، وهذا ما تستعمله كل المسارات (r3 #1)."""
    if db is not None:
        from marsad.claims import sensitivity

        return sensitivity.resources(db, c)
    m = c.meta or {}
    out = []
    if m.get("case_id"):
        out.append("case")
    if m.get("confidential"):
        out.append("secret")
    if m.get("private_people"):
        out.append("private_people")
    return out or ["public"]


def route_cloud(db: Session, user: User | None, task: str, ids: list[int], merge: int | None, sensitivity: list[str],
                agent: dict | None = None) -> tuple[list[int], int | None]:
    """قاعدة «send_cloud» في بوابة المحركات (بعد قاعدة حماية البيانات): محرك سحابي لمادة بهذه الحساسية.
    اسمح: كما هو. اسأل: بطاقة طلب للصحفي (NeedsPermission). امنع: المحركات المحلية وحدها، وإن لم يوجد محلي يُرفض الطلب."""
    from marsad.engines.service import EngineError
    from marsad.models.engines import Engine

    rows = {e.id: e for e in db.scalars(select(Engine).where(Engine.id.in_(ids + ([merge] if merge else []))))}
    cloud = [i for i in ids if i in rows and not rows[i].local]
    merge_cloud = bool(merge and merge in rows and not rows[merge].local)
    if not cloud and not merge_cloud:
        return ids, merge
    try:
        check(db, user, "send_cloud", sensitivity, agent=agent, context={"task": task})
    except Denied as e:
        local = [i for i in ids if i in rows and rows[i].local]
        if not local:
            other = db.scalar(select(Engine.id).where(Engine.local.is_(True), Engine.enabled.is_(True)).order_by(Engine.id))
            if other is None:
                raise EngineError(f"{e} فعّل نموذجًا محليًا مجانيًا من «الإعدادات ← المساعد الذكي» فيعمل على هذا الجهاز وحده.") from None
            local = [other]
        return local, (merge if merge and not merge_cloud else None)
    return ids, merge
