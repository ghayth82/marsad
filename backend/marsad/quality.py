"""خدمة «جودة التحليل العربي»: تشغيل الفحص وحفظ نتائجه، وأمثلة غرفة الأخبار، وكلمات العامية التي يضيفها المدير.

كل شيء محلي ودون شبكة. نتائج التشغيل أرقام فقط. المثال يُنقّى بـ privacy.scrub قبل حفظه (قانون حماية البيانات:
لا يُحفظ إلا بعد أن يؤكده الصحفي، والمدير يحذفه).
"""

from __future__ import annotations

from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.text import DIALECT, add_dialect_word, normalize_ar

DIALECT_KEY = "dialect_extra"
REGIONS = ("شامية", "خليجية", "مصرية", "عامة")


def load_extra_dialect(db: Session) -> int:
    """الكلمات العامية التي أضافها المدير (system_settings) تُضاف إلى القاموس في الذاكرة. يُستدعى عند بدء الخادم والعامل."""
    from marsad.rbac.service import get_setting

    n = 0
    for w, v in (get_setting(db, DIALECT_KEY, {}) or {}).items():
        n += add_dialect_word(w, v.get("msa", ""), [v.get("region") or "عامة"])
    return n


def add_word(db: Session, actor, word: str, msa: str, region: str) -> dict:
    from marsad.rbac.service import get_setting, set_setting

    w, m = " ".join((word or "").split()), " ".join((msa or "").split())
    if not w or " " in w or len(w) > 30 or len(m) > 40:
        raise ValueError("اكتب كلمة عامية واحدة ومقابلها الفصيح (كلمة أو كلمتان)")
    if region not in REGIONS:
        raise ValueError("المنطقة: شامية أو خليجية أو مصرية أو عامة")
    cur = dict(get_setting(db, DIALECT_KEY, {}) or {})
    cur[w] = {"msa": m, "region": region}
    set_setting(db, DIALECT_KEY, cur, actor)
    add_dialect_word(w, m, [region])
    record(db, actor, "quality.dialect_add", "dialect", w, None, {"msa": m, "region": region})
    return {"word": w, "msa": m, "region": region}


def dialect_suggestions(db: Session, limit: int = 30) -> list[dict]:
    """«كلمة عامية جديدة؟»: كلمات تتكرر في الشائعات (منشورات الناس) ولا تكاد تظهر في الأخبار المرصودة، وليست في القاموس.
    اقتراح يراه المدير؛ لا يُضاف شيء وحده."""
    from marsad.models import Claim, Item
    from marsad.text import canon_word, strip_prefix

    claim_df: Counter = Counter()
    for (n,) in db.execute(select(Claim.norm).order_by(Claim.id.desc()).limit(2000)):
        claim_df.update({w for w in (n or "").split() if 2 <= len(w) <= 12 and not w.isdigit()})
    news_df: Counter = Counter()
    for (n,) in db.execute(select(Item.norm).order_by(Item.id.desc()).limit(4000)):
        news_df.update(set((n or "").split()))
    out = []
    for w, c in claim_df.most_common(3000):
        if c < 3:
            break
        if w in DIALECT or strip_prefix(w) in DIALECT or canon_word(w) != w:
            continue
        if news_df[w] > c // 3:  # كلمة شائعة في الأخبار الفصحى أيضًا
            continue
        out.append({"word": w, "claims": c, "news": news_df[w]})
        if len(out) >= limit:
            break
    return out


# ---------- أمثلة غرفة الأخبار ----------

def add_example(db: Session, user, task: str, text: str, expected: dict, note: str = "") -> int:
    from marsad import eval as ev
    from marsad.models import EvalExample
    from marsad.observatory import privacy

    if task not in ev.EXAMPLE_TASKS:
        raise ValueError("نوع المثال غير معروف")
    t = privacy.scrub(" ".join((text or "").split()))[:2000]
    if len(t) < 3:
        raise ValueError("نص المثال قصير جدًا")
    exp = {k: v for k, v in (expected or {}).items() if k in ("ref", "same", "msa", "dates", "base", "worthy", "entities", "topic",
                                                                "governorates")}
    if task == "match" and exp.get("ref"):
        exp["ref"] = privacy.scrub(str(exp["ref"]))[:2000]
    ex = EvalExample(task=task, text=t, expected=exp, note=" ".join((note or "").split())[:500], created_by=user.id)
    db.add(ex)
    db.flush()
    record(db, user, "quality.example_add", "eval_example", str(ex.id), None, {"task": task})
    return ex.id


def examples_by_task(db: Session) -> dict[str, list[dict]]:
    from marsad.models import EvalExample

    out: dict[str, list[dict]] = {}
    for ex in db.scalars(select(EvalExample).order_by(EvalExample.id)):
        out.setdefault(ex.task, []).append({"text": ex.text, "expected": ex.expected or {}})
    return out


def run(db: Session, actor, skip_ocr: bool = True) -> dict:
    """يشغّل الفحص على العيّنة المضمّنة وأمثلة غرفة الأخبار، ويحفظ الأرقام في السجل."""
    from marsad import eval as ev
    from marsad.models import EvalRun

    extra = examples_by_task(db)
    res = ev.run(extra=extra, skip_ocr=skip_ocr)
    rows = ev.summary(res)
    slim = {r["task"]: {"primary": r["primary"], **{k: v for k, v in r["detail"].items() if k != "by_dialect"},
                        **({"by_dialect": r["detail"]["by_dialect"]} if "by_dialect" in r["detail"] else {})} for r in rows}
    run_row = EvalRun(results=slim, gold_version=ev.GOLD_VERSION, examples=sum(len(v) for v in extra.values()),
                      created_by=actor.id if actor else None)
    db.add(run_row)
    db.flush()
    record(db, actor, "quality.run", "eval_run", str(run_row.id), None, {"examples": run_row.examples})
    return {"id": run_row.id, "rows": rows, "gate": ev.gate(res), "errors": {k: v.get("errors", [])[:8] for k, v in res.items()}}


def history(db: Session, limit: int = 20) -> list[dict]:
    from marsad.models import EvalRun

    return [{"id": r.id, "at": r.created_at.isoformat(), "examples": r.examples, "gold": r.gold_version,
             "primary": {k: (v or {}).get("primary") for k, v in (r.results or {}).items()}}
            for r in db.scalars(select(EvalRun).order_by(EvalRun.id.desc()).limit(limit))]


def example_counts(db: Session) -> dict[str, int]:
    from marsad.models import EvalExample

    return dict(db.execute(select(EvalExample.task, func.count()).group_by(EvalExample.task)).all())


def norm_word(w: str) -> str:
    return normalize_ar(w)


def rule_precision(db: Session, days: int = 90) -> list[dict]:
    """«دقة القواعد»: لكل قاعدة آلية، كم مرة أبقى الصحفي اقتراحها وكم مرة غيّره في آخر 90 يومًا، وحسب نوع العربية.
    أعداد فقط، دون نصوص. لا يتغير شيء وحده: المدير يقرأ ويقرر."""
    from datetime import timedelta

    from marsad.db import utcnow
    from marsad.models import Campaign, Claim, EvalExample
    from marsad.models.observatory import ClaimPlace
    from marsad.observatory.public_out import decisions

    since = utcnow() - timedelta(days=days)
    rows: dict[str, dict] = {}

    def add(rule: str, kept: bool, dialect: str = "") -> None:
        r = rows.setdefault(rule, {"rule": rule, "kept": 0, "overruled": 0, "by_dialect": {}})
        r["kept" if kept else "overruled"] += 1
        if dialect:
            d = r["by_dialect"].setdefault(dialect, [0, 0])
            d[0 if kept else 1] += 1

    dia = {cid: (m or {}).get("dialect", "") for cid, m in db.execute(select(Claim.id, Claim.meta).where(Claim.created_at >= since))}
    for p in db.scalars(select(ClaimPlace).where(ClaimPlace.manual.is_(True), ClaimPlace.updated_at >= since)):
        if p.auto_topic:
            add("اقتراح الموضوع", p.topic == p.auto_topic, dia.get(p.claim_id, ""))
        if p.auto_governorate:
            add("اقتراح المحافظة", p.governorate == p.auto_governorate, dia.get(p.claim_id, ""))
    for c in db.scalars(select(Claim).where(Claim.created_at >= since)):
        for _, how in decisions(c).items():
            add("اسم قد يدل على شخص عادي (الخصوصية)", how != "keep", dia.get(c.id, ""))
    for st in db.scalars(select(Campaign.status).where(Campaign.detected_at >= since, Campaign.status != "new")):
        add("حملة منسّقة محتملة", st != "dismissed")
    n_rej = db.scalar(select(func.count()).select_from(EvalExample).where(EvalExample.task == "match",
                                                                          EvalExample.created_at >= since)) or 0
    if n_rej:
        rows.setdefault("شائعة مشابهة («ليست هي»)", {"rule": "شائعة مشابهة («ليست هي»)", "kept": 0, "overruled": 0, "by_dialect": {}})
        rows["شائعة مشابهة («ليست هي»)"]["overruled"] += n_rej
    out = []
    for r in rows.values():
        n = r["kept"] + r["overruled"]
        out.append({**r, "n": n, "kept_pct": round(100 * r["kept"] / n) if n else None,
                    "by_dialect": {k: f"{a}/{a + b}" for k, (a, b) in r["by_dialect"].items()}})
    return sorted(out, key=lambda x: -x["n"])
