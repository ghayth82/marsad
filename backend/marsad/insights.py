"""لوحات صغيرة من بيانات موجودة: دقة المحركات حسب المهمة واللهجة والموضوع، و«ماذا فعلتُ اليوم»، ونصوص الرد الجاهزة.

لا جداول جديدة: كل شيء يُحسب من قرارات الصحفيين (engine_decisions) وسجل العمليات (audit_log) والأحكام المعتمدة.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.text import normalize_ar, similar

# ---------- اللهجة (تقدير بقواعد شفافة، للتجميع لا للحكم) ----------

DIALECTS: list[tuple[str, re.Pattern]] = [
    ("أردنية وشامية", re.compile(r"(?:^|\s)(هسا|هسه|شو|ليش|كتير|منيح|هيك|هاد|هاي|بدي|بدو|مش|عشان|لسا|زلمه|يعني هيك|وين)(?:\s|$)")),
    ("خليجية", re.compile(r"(?:^|\s)(وش|ايش|شلون|زين|واجد|حيل|ابغي|ابي|يبي|الحين|عشان كذا|مب|وايد)(?:\s|$)")),
    ("مصرية", re.compile(r"(?:^|\s)(ازاي|دلوقتي|عايز|عاوز|كده|اوي|بتاع|مفيش|ايه ده|حاجه)(?:\s|$)")),
    ("مغاربية", re.compile(r"(?:^|\s)(بزاف|واش|كيفاش|دابا|ديال|برشا|ياسر|علاش)(?:\s|$)")),
    ("عراقية", re.compile(r"(?:^|\s)(شكو|ماكو|اكو|هواي|شنو|ليش هيچ|گاعد)(?:\s|$)")),
]
MSA = "فصحى"


def dialect_of(text: str) -> str:
    n = normalize_ar(text or "")
    best, hits = MSA, 0
    for name, rx in DIALECTS:
        k = len(rx.findall(n))
        if k > hits:
            best, hits = name, k
    return best


def _text_of(inp: dict) -> str:
    return str((inp or {}).get("text") or (inp or {}).get("claim") or "")


def engine_accuracy(db: Session, by: str = "task") -> dict:
    """اتفاق كل محرك مع قرار الصحفي، مجمّعًا حسب المهمة أو اللهجة أو الموضوع. للبحث والاستئناس لا للحكم."""
    from marsad.analytics.topics import topic_of
    from marsad.engines import prompts
    from marsad.models.engines import EngineBatch, EngineDecision

    if by not in ("task", "dialect", "topic"):
        by = "task"
    stats: dict[tuple[str, str, str], list[int]] = {}
    for d in db.scalars(select(EngineDecision)):
        b = db.get(EngineBatch, d.batch_id)
        if b is None:
            continue
        text = _text_of(b.input)
        group = prompts.PROMPTS.get(b.task, {}).get("name", b.task) if by == "task" else dialect_of(text) if by == "dialect" else topic_of(text)
        for r in b.runs:
            if r.status != "ok" or r.task != b.task or not isinstance(r.output, dict):
                continue
            s = stats.setdefault((r.engine_name, group, b.task), [0, 0])
            if b.task == "classify_verdict":
                s[1] += 1
                s[0] += int(r.output.get("label") == (d.output or {}).get("label"))
            elif b.task == "extract_claims":
                for c in (d.output or {}).get("claims", []):
                    s[1] += 1
                    s[0] += int(any(similar(c.get("text", ""), x.get("text", "")) >= 0.8 for x in r.output.get("claims", [])))
            else:  # مهام أخرى: اختار الصحفي مخرج هذا المحرك كما هو؟
                s[1] += 1
                s[0] += int(d.source == f"run:{r.id}" or r.output == d.output)
    rows = [{"engine": e, "group": g, "task": t, "agree": v[0], "total": v[1], "rate": round(v[0] / v[1], 3) if v[1] else None}
            for (e, g, t), v in sorted(stats.items())]
    return {"by": by, "rows": rows,
            "note": "نسبة اتفاق المحرك مع ما قرره الصحفي في النهاية. أرقام صغيرة لا تكفي للحكم على محرك؛ اللهجة والموضوع تقدير آلي بقواعد."}


# ---------- «ماذا فعلتُ اليوم» ----------

GROUPS = [
    ("claims", "ادّعاءات عملتَ عليها", ("claim.", "tip.claim", "tip.reply_match", "live.")),
    ("evidence", "أدلة أضفتها", ("evidence.", "snapshot.", "labs.", "media.")),
    ("verdicts", "أحكام اقترحتها أو اعتمدتها", ("verdict.", "howwe.")),
    ("other", "أعمال أخرى", ()),
]


def day_log(db: Session, user, day: datetime | None = None, tz=None) -> dict:
    """سجل اليوم للمستخدم من سجل العمليات: للتسليم بين المناوبات. day بتوقيت الجهة المحلي."""
    from marsad import audit_view
    from marsad.core.exports import context
    from marsad.models.accounts import AuditLog

    tz = tz or context(db).tz
    local = (day or datetime.now(tz)).astimezone(tz)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    rows = [a for a in db.scalars(select(AuditLog).where(AuditLog.actor_id == user.id, AuditLog.at >= start, AuditLog.at < end)
                                  .order_by(AuditLog.at)).all()
            if not a.action.startswith(("auth.", "session.", "prefs.", "presence.", "security."))]
    groups = {k: {"key": k, "label": lab, "items": []} for k, lab, _ in GROUPS}
    claims: set[str] = set()
    for a, v in zip(rows, audit_view.view(db, rows)):
        key = next((k for k, _, pre in GROUPS if pre and a.action.startswith(pre)), "other")
        link = f"/claims/{a.target_id}" if a.target_type == "claim" and a.target_id.isdigit() else ""
        if a.target_type == "claim":
            claims.add(a.target_id)
        groups[key]["items"].append({"at": a.at.astimezone(tz).strftime("%H:%M"), "action": a.action, "label": v["action_ar"],
                                     "target": v["target"], "link": link})
    return {"date": start.date().isoformat(), "total": sum(len(g["items"]) for g in groups.values()), "claims": len(claims),
            "groups": [g for g in groups.values() if g["items"]]}


def day_doc(db: Session, user, log: dict):
    from marsad.core.arabic import date_ar
    from marsad.core.exports import Doc

    d = datetime.fromisoformat(log["date"])
    blocks: list[tuple] = [("kv", [("الصحفي", user.full_name or user.email), ("اليوم", date_ar(d)),
                                   ("عدد الأعمال", str(log["total"])), ("ادّعاءات", str(log["claims"]))])]
    for g in log["groups"]:
        blocks.append(("h", f"{g['label']} ({len(g['items'])})"))
        blocks.append(("list", [f"{x['at']} — {x['label']}" + (f" ({x['target']})" if x["target"] else "") for x in g["items"]]))
    blocks.append(("h", "للمناوبة التالية"))
    blocks.append(("p", "ما بقي مفتوحًا: راجع «الشائعات» بحالة «قيد التحقق» و«مقترح»."))
    return Doc(f"سجل التسليم - {log['date']}", blocks, {"name": f"سجل التسليم {log['date']}"})


# ---------- نصوص الرد الجاهزة ----------

X_LIMIT = 280
WA_LIMIT = 700


def _cut(t: str, n: int) -> str:
    t = " ".join((t or "").split())
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0] + "…"


def reply_templates(db: Session, c) -> dict:
    """ردود عامة جاهزة من حكم معتمد: واتساب (قصير) وإكس (280 حرفًا). دون تقييمات ودون أسماء أشخاص عاديين."""
    from marsad.claims.core import current_verdict
    from marsad.observatory.howwe import approved_text

    v = current_verdict(c, approved_only=True)
    if v is None:
        raise ValueError("الردود الجاهزة لأحكام الادّعاءات المعتمدة فقط")
    label = v.sublabel or v.label
    how = (approved_text(db, c, v) or "").strip()
    reason = _cut(how or (v.explanation or ""), 220)
    link = v.published_url if (v.published_url or "").startswith("https://") else ""
    private = bool((c.meta or {}).get("private_people"))
    claim = "ما يُتداول" if private else f"«{_cut(c.text, 160)}»"
    wa = "\n".join(x for x in [f"*{label}*: {claim}", reason, link] if x)
    room = X_LIMIT - len(label) - len(link) - 6
    x_claim = "ما يُتداول" if private else f"«{_cut(c.text, max(40, room // 2))}»"
    x_reason = _cut(reason, max(0, room - len(x_claim)))
    x = " ".join(p for p in [f"{label}:", x_claim, x_reason, link] if p)
    if len(x) > X_LIMIT:
        x = _cut(x, X_LIMIT)
    return {"label": label, "whatsapp": _cut(wa, WA_LIMIT) if len(wa) > WA_LIMIT else wa, "x": x, "x_len": len(x),
            "link": link, "reason": reason, "draft": False, "private_people": private}
