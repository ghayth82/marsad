"""ملف الوكيل: markdown بترويسة (مأخوذ من فكرة في opencode (MIT): .opencode/agent/*.md).

الشكل (المفاتيح بالعربية أو الإنجليزية):

    ---
    الاسم: وكيل الصور
    الوصف: يقترح خطة لفحص صورة منتشرة
    المحرك:                       (فارغ = المساعد الافتراضي؛ أو اسم محرك كما في «المساعد الذكي»)
    النوع: رئيسي                  (رئيسي = يقترح خطة كاملة؛ مساعد = يُستدعى لخطوة واحدة)
    الخطوات: 6                    (أقصى عدد للخطوات)
    الأدوات: search_archive, reverse_image, seen_before
    الصلاحيات:
      fetch_url *: امنع
      send_cloud سري: امنع
    ---
    تعليمات الوكيل بلغة عادية…

يُحفظ في القاعدة (لا يُقرأ من مسار على القرص)، ويُصدَّر بالشكل نفسه.
"""

from __future__ import annotations

import re

from marsad.agents import permissions as perm
from marsad.agents import tools as T

KEYS = {
    "name": "name", "الاسم": "name", "description": "description", "الوصف": "description",
    "engine": "engine", "model": "engine", "المحرك": "engine", "mode": "mode", "النوع": "mode",
    "steps": "steps", "الخطوات": "steps", "tools": "tools", "الأدوات": "tools",
    "permission": "rules", "permissions": "rules", "الصلاحيات": "rules", "القواعد": "rules",
}
MODES = {"main": "main", "primary": "main", "رئيسي": "main", "helper": "helper", "subagent": "helper", "مساعد": "helper"}
MODE_AR = {"main": "رئيسي", "helper": "مساعد"}
EFFECT_IN = {"allow": "allow", "ask": "ask", "deny": "deny", "اسمح": "allow", "اسأل": "ask", "امنع": "deny"}
SENS_IN = {v: k for k, v in perm.SENSITIVITY.items()}
TOOL_IN = {**{k: k for k in T.TOOLS}, **{v["name"]: k for k, v in T.TOOLS.items()}}
MAX_STEPS = 12
MAX_LEN = 20000


class AgentFileError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("؛ ".join(errors))
        self.errors = errors


def parse(text: str) -> dict:
    """يحلّل الملف ويتحقق منه. يرفع AgentFileError بقائمة أخطاء مفهومة (مع رقم السطر)."""
    src = (text or "").replace("\r\n", "\n").lstrip("\ufeff")
    errors: list[str] = []
    if len(src) > MAX_LEN:
        raise AgentFileError([f"الملف أطول من {MAX_LEN} حرف"])
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", src, re.S)
    if not m:
        raise AgentFileError(["الملف يبدأ بسطر «---» ثم الترويسة ثم «---»، وبعدها التعليمات."])
    head, body = m.group(1), m.group(2).strip()
    out: dict = {"name": "", "description": "", "engine": "", "mode": "main", "steps": 6, "tools": [], "rules": [], "instructions": body}
    cur = None
    for n, line in enumerate(head.split("\n"), start=2):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[:1] in (" ", "\t") and cur == "rules":
            _rule(line.strip(), n, out, errors)
            continue
        if line.lstrip().startswith("- ") and cur == "tools":
            _tools(line.strip()[2:], n, out, errors)
            continue
        if ":" not in line:
            errors.append(f"السطر {n}: «{line.strip()[:40]}» ليس «مفتاح: قيمة»")
            continue
        k, v = line.split(":", 1)
        key = KEYS.get(k.strip().lower()) or KEYS.get(k.strip())
        v = v.strip()
        if key is None:
            errors.append(f"السطر {n}: مفتاح غير معروف «{k.strip()}»")
            cur = None
            continue
        cur = key
        if key in ("name", "description", "engine"):
            out[key] = v.strip("\"'")
        elif key == "mode":
            if v and v.lower() not in MODES and v not in MODES:
                errors.append(f"السطر {n}: النوع «رئيسي» أو «مساعد»")
            out["mode"] = MODES.get(v.lower()) or MODES.get(v) or "main"
        elif key == "steps":
            if not v.isdigit() or not 1 <= int(v) <= MAX_STEPS:
                errors.append(f"السطر {n}: الخطوات رقم من 1 إلى {MAX_STEPS}")
            else:
                out["steps"] = int(v)
        elif key == "tools" and v:
            _tools(v.strip("[]"), n, out, errors)
        elif key == "rules" and v:
            errors.append(f"السطر {n}: اكتب كل قاعدة في سطر تحت «الصلاحيات:» بمسافة في أوله")
    if not out["name"]:
        errors.append("اسم الوكيل مطلوب («الاسم:»)")
    elif len(out["name"]) > 80:
        errors.append("اسم الوكيل أطول من 80 حرفًا")
    if len(out["description"]) > 400:
        errors.append("الوصف أطول من 400 حرف")
    if not out["tools"]:
        errors.append("اختر أداة واحدة على الأقل («الأدوات:»)")
    if out["mode"] == "helper" and "ask_agent" in out["tools"]:
        errors.append("الوكيل المساعد لا يستدعي وكيلًا آخر")
    if len(out["instructions"]) < 10:
        errors.append("اكتب تعليمات الوكيل بعد الترويسة")
    if errors:
        raise AgentFileError(errors)
    return out


def _tools(v: str, n: int, out: dict, errors: list[str]) -> None:
    for t in re.split(r"[,،]", v):
        t = t.strip().strip("\"'")
        if not t:
            continue
        key = TOOL_IN.get(t)
        if key is None:
            errors.append(f"السطر {n}: أداة غير معروفة «{t}»")
        elif key not in out["tools"]:
            out["tools"].append(key)


def _rule(line: str, n: int, out: dict, errors: list[str]) -> None:
    line = line.removeprefix("- ")
    if ":" not in line:
        errors.append(f"السطر {n}: القاعدة «الفعل المورد: الأثر» (مثل «fetch_url *: امنع»)")
        return
    left, eff = line.rsplit(":", 1)
    parts = left.split()
    action = parts[0] if parts else ""
    resource = " ".join(parts[1:]).strip("\"'") or "*"
    if action == "send_cloud":
        resource = SENS_IN.get(resource, resource)
    effect = EFFECT_IN.get(eff.strip())
    if effect is None:
        errors.append(f"السطر {n}: الأثر «اسمح» أو «اسأل» أو «امنع»")
        return
    try:
        out["rules"].append({k: v for k, v in perm.validate_rule({"action": action, "resource": resource, "effect": effect}).items()
                             if k in ("action", "resource", "effect")})
    except perm.RuleError as e:
        errors.append(f"السطر {n}: {e}")


def dump(a: dict) -> str:
    """يكتب الوكيل ملفًا بالشكل نفسه (المفاتيح بالعربية)."""
    rules = "".join(f"\n  {r['action']} {perm.SENSITIVITY.get(r['resource'], r['resource']) if r['action'] == 'send_cloud' else r['resource']}: "
                    f"{perm.EFFECTS[r['effect']]}" for r in a.get("rules") or [])
    return (f"---\nالاسم: {a['name']}\nالوصف: {a.get('description') or ''}\nالمحرك: {a.get('engine') or ''}\n"
            f"النوع: {MODE_AR.get(a.get('mode') or 'main', 'رئيسي')}\nالخطوات: {a.get('steps') or 6}\n"
            f"الأدوات: {', '.join(a.get('tools') or [])}\nالصلاحيات:{rules}\n---\n\n{(a.get('instructions') or '').strip()}\n")
