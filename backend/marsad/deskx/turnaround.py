"""«سرعة الاستجابة»: الوسيط من أول ظهور الشائعة إلى اعتماد حكمها، بحسب الأولوية والموضوع والمنصة وعضو الفريق.

داخلي فقط (صلاحية «إحصاءات الفريق»): لا يُنشر، ولا أسماء مواقع فيه، ويصف العمل لا يرتّب الأشخاص.
«صحّحه ناشره» من تقرير الأثر نفسه، لكل موضوع.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.models import User
from marsad.models.claims import Claim, Verdict

PRIORITY = {"urgent": "عاجل", "high": "مهم", "normal": "عادي"}
URGENT_SLA_H = 6  # إن لم تُحدَّد مهلة للشائعة العاجلة
NOTE = "داخلي للفريق: يصف سرعة العمل لا يرتّب الأشخاص، ولا يُنشر."
# تعريف واحد مكتوب (r5 #8): هذا التبويب يعدّ الأحكام التي اعتُمدت في الفترة؛ تبويب «التحقق» يعدّ الشائعات التي ظهرت فيها
DEFINITION = "من أول ظهور إلى الاعتماد — للأحكام التي اعتُمدت في الفترة (أول اعتماد لكل شائعة؛ التصحيح لا يُعدّ استجابة جديدة)."


def _aware(d: datetime | None) -> datetime | None:
    return None if d is None else (d if d.tzinfo else d.replace(tzinfo=timezone.utc))


def _row(label: str, hours: list[float]) -> dict:
    return {"label": label, "n": len(hours), "median_h": round(median(hours), 1) if hours else None,
            "fastest_h": round(min(hours), 1) if hours else None, "slowest_h": round(max(hours), 1) if hours else None}


def compute(db: Session, start: datetime, end: datetime) -> dict:
    from marsad.analytics import core as an
    from marsad.analytics.topics import topic_of
    from marsad.claims.standards import hours_text

    vs = db.scalars(select(Verdict).where(Verdict.status == "approved", Verdict.approved_at >= start, Verdict.approved_at < end)).all()
    cids = {v.claim_id for v in vs}
    claims = {c.id: c for c in db.scalars(an._claims_q().where(Claim.id.in_(list(cids) or [-1])))}
    by_pri, by_topic, by_plat, by_member = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
    urgent = {"n": 0, "in_sla": 0}
    cache: dict = {}
    topic_of_claim: dict[int, str] = {}
    all_h = []
    for c in claims.values():
        fa = an.first_approval(c)
        if fa is None or not (start <= _aware(fa.approved_at) < end):
            continue  # التصحيح لاحقًا لا يُعدّ استجابة جديدة
        t0 = _aware(c.first_seen_at or c.created_at)
        h = max(0.0, (_aware(fa.approved_at) - t0).total_seconds() / 3600)
        all_h.append(h)
        by_pri[PRIORITY.get(c.priority or "normal", "عادي")].append(h)
        tp = topic_of(c.text, c.tags)
        topic_of_claim[c.id] = tp
        by_topic[tp].append(h)
        try:
            by_plat[an.platform_of(db, c, cache) or "غير معروف"].append(h)
        except Exception:  # noqa: BLE001 — المنصة تفصيل لا يمنع بقية الأرقام
            by_plat["غير معروف"].append(h)
        by_member[c.assignee_id or fa.author_id].append(h)
        if c.priority == "urgent":
            urgent["n"] += 1
            due = _aware(c.due_at)
            limit = due if due else t0 + timedelta(hours=URGENT_SLA_H)
            if _aware(fa.approved_at) <= limit:
                urgent["in_sla"] += 1
    names = {u.id: u.full_name or u.email.split("@")[0] for u in db.scalars(select(User).where(User.id.in_([k for k in by_member if k] or [-1])))}
    corrected_by_topic: dict[str, int] = defaultdict(int)
    try:
        imp = an.impact(db, start, end)
        for cid in imp["publisher_corrected"]["drill"]["ids"]:
            corrected_by_topic[topic_of_claim.get(cid) or "غير محدد"] += 1
    except Exception:  # noqa: BLE001 — تقرير الأثر قد يطول؛ غيابه لا يمنع السرعة
        pass

    def table(d: dict, label=lambda k: k) -> list[dict]:
        return sorted((_row(label(k), v) for k, v in d.items()), key=lambda r: (-r["n"], r["label"]))

    topics = table(by_topic)
    for r in topics:
        r["publisher_corrected"] = corrected_by_topic.get(r["label"], 0)
    overall = _row("الكل", all_h)
    # «زمن النشر» (r5 #9): من الاعتماد إلى أول نشر مسجّل، ومن أول ظهور إلى أول نشر، للأحكام المعتمدة في الفترة نفسها
    from marsad.claims.publications import first_publication

    firsts = first_publication(db, list(claims))
    to_pub, seen_to_pub = [], []
    for cid, at in firsts.items():
        c = claims.get(cid)
        fa = an.first_approval(c) if c is not None else None
        if fa is None or not (start <= _aware(fa.approved_at) < end):
            continue
        to_pub.append(max(0.0, (at - _aware(fa.approved_at)).total_seconds() / 3600))
        seen_to_pub.append(max(0.0, (at - _aware(c.first_seen_at or c.created_at)).total_seconds() / 3600))
    pub = _row("من الاعتماد إلى أول نشر", to_pub)
    pub_seen = _row("من أول ظهور إلى أول نشر", seen_to_pub)
    return {
        "definition": DEFINITION,
        "publish": {"approval_to_publish": {**pub, "median_text": hours_text(pub["median_h"])},
                    "seen_to_publish": {**pub_seen, "median_text": hours_text(pub_seen["median_h"])},
                    "unpublished": max(0, overall["n"] - len(to_pub)),
                    "note": "من سجل النشر على بطاقة الشائعة («سجّلتُ النشر»). الحكم الذي لم يُسجَّل نشره لا يدخل هذا الرقم."},
        "overall": {**overall, "median_text": hours_text(overall["median_h"])},
        "by_priority": [_row(p, by_pri[p]) for p in ("عاجل", "مهم", "عادي") if by_pri.get(p)],
        "by_topic": topics, "by_platform": table(by_plat),
        "by_member": table(by_member, lambda k: names.get(k, "غير مُسند")),
        "urgent_sla": {**urgent, "pct": round(100 * urgent["in_sla"] / urgent["n"], 1) if urgent["n"] else None,
                       "rule": f"ضمن المهلة المحددة للشائعة، أو {URGENT_SLA_H} ساعات إن لم تُحدَّد مهلة"},
        "note": NOTE,
    }
