"""«المشاريع والمنح» (N3): وسم العمل بمشروع ممول، وتقرير لكل مشروع.

المشروع: اسم، ممول، بداية ونهاية، وقواعد اختيارية للوسم التلقائي (موضوع، وسم، مكتب). الشائعات والحملات والصفوف
والنشرات تحمل صفرًا أو أكثر من المشاريع. اسم الممول داخلي ما لم يُكتب في صفحة الشفافية.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.models import User
from marsad.models.claims import Claim
from marsad.models.newsroom import Project, ProjectLink
from marsad.newsroom.common import NewsroomError, tz
from marsad.text import clean_input

KINDS = {"claim": "شائعة", "campaign": "حملة منسّقة", "class": "صف تدريبي", "bulletin": "نشرة"}


def view(db: Session, p: Project) -> dict:
    counts = {k: 0 for k in KINDS}
    for k, in db.execute(select(ProjectLink.kind).where(ProjectLink.project_id == p.id)).all():
        counts[k] = counts.get(k, 0) + 1
    return {"id": p.id, "name": p.name, "funder": p.funder, "starts_on": p.starts_on, "ends_on": p.ends_on, "rules": p.rules or {},
            "note": p.note, "active": p.active, "counts": counts}


def _date(s: str, label: str) -> str:
    if not s:
        return ""
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        raise NewsroomError(f"{label}: تاريخ غير صحيح.") from None


def save(db: Session, actor: User, body: dict, p: Project | None = None) -> Project:
    from marsad.core.branding import is_blocked

    name = clean_input(str(body.get("name", "")))[:200].strip()
    if len(name) < 2:
        raise NewsroomError("اكتب اسم المشروع.")
    funder = clean_input(str(body.get("funder", "")))[:200].strip()
    if is_blocked(name) or is_blocked(funder):
        raise NewsroomError("اسم جهة غير مسموح على مخرجات البرنامج.")
    a, b = _date(body.get("starts_on", ""), "البداية"), _date(body.get("ends_on", ""), "النهاية")
    if a and b and b < a:
        raise NewsroomError("نهاية المشروع قبل بدايته.")
    rules = body.get("rules") or {}
    rules = {"topics": [str(x)[:60] for x in (rules.get("topics") or [])][:20], "tags": [str(x)[:60] for x in (rules.get("tags") or [])][:20],
             "desk_id": int(rules["desk_id"]) if rules.get("desk_id") else None}
    before = None if p is None else view(db, p)
    if p is None:
        p = Project(created_by=actor.id)
        db.add(p)
    p.name, p.funder, p.starts_on, p.ends_on, p.rules = name, funder, a, b, rules
    p.note = clean_input(str(body.get("note", "")), multiline=True)[:2000]
    p.active = bool(body.get("active", True))
    db.flush()
    record(db, actor, "project.save", "project", str(p.id), before, {"name": p.name})
    return p


def link(db: Session, actor: User, p: Project, kind: str, target_id: int, on: bool = True, auto: bool = False) -> bool:
    if kind not in KINDS:
        raise NewsroomError("نوع غير معروف")
    row = db.scalar(select(ProjectLink).where(ProjectLink.project_id == p.id, ProjectLink.kind == kind, ProjectLink.target_id == target_id))
    if on and row is None:
        db.add(ProjectLink(project_id=p.id, kind=kind, target_id=target_id, auto=auto, created_by=actor.id if actor else None))
        if not auto:
            record(db, actor, "project.tag", kind, str(target_id), None, {"project_id": p.id})
        return True
    if not on and row is not None:
        db.delete(row)
        record(db, actor, "project.untag", kind, str(target_id), {"project_id": p.id}, None)
        return True
    return False


def of(db: Session, kind: str, target_id: int) -> list[dict]:
    rows = db.execute(select(Project.id, Project.name, ProjectLink.auto).join(ProjectLink, ProjectLink.project_id == Project.id)
                      .where(ProjectLink.kind == kind, ProjectLink.target_id == target_id)).all()
    return [{"id": i, "name": n, "auto": a} for i, n, a in rows]


def span(db: Session, p: Project) -> tuple[datetime, datetime]:
    z = tz(db)
    s = datetime.combine(date.fromisoformat(p.starts_on), time(0), z) if p.starts_on else datetime(2000, 1, 1, tzinfo=z)
    e = datetime.combine(date.fromisoformat(p.ends_on) + timedelta(days=1), time(0), z) if p.ends_on else datetime(2100, 1, 1, tzinfo=z)
    return s, e


def apply_rules(db: Session, actor: User | None, p: Project) -> int:
    """الوسم التلقائي: شائعات فترة المشروع التي تطابق موضوعه أو وسمه أو مكتبه. لا يُزال وسم وضعه إنسان."""
    from marsad.analytics.topics import claim_topic

    r = p.rules or {}
    if not (r.get("topics") or r.get("tags") or r.get("desk_id")):
        return 0
    s, e = span(db, p)
    n = 0
    for c in db.scalars(select(Claim).where(Claim.created_at >= s, Claim.created_at < e).order_by(Claim.id).limit(5000)):
        hit = (r.get("desk_id") and (c.meta or {}).get("desk_id") == r["desk_id"]) or \
              (r.get("tags") and set(r["tags"]) & set(c.tags or [])) or \
              (r.get("topics") and claim_topic(db, c.id, c.text, c.tags) in r["topics"])
        if hit and link(db, actor, p, "claim", c.id, True, auto=True):
            n += 1
    return n


def claim_ids(db: Session, project_id: int) -> set[int]:
    return set(db.scalars(select(ProjectLink.target_id).where(ProjectLink.project_id == project_id, ProjectLink.kind == "claim")))


def report_doc(db: Session, p: Project):
    """«تقرير المشروع»: المخرجات والنتائج والخط الزمني والتصحيحات، لشائعات المشروع وحده."""
    from marsad.core.arabic import date_ar
    from marsad.core.exports import Doc, Table
    from marsad.newsroom import impact

    s, e = span(db, p)
    now = datetime.now(tz(db))
    e = min(e, now)
    ids = claim_ids(db, p.id)
    mt = impact.metrics(db, s, e, ids)
    counts = view(db, p)["counts"]
    blocks: list[tuple] = [
        ("kv", [("المشروع", p.name), ("الممول", p.funder or "—"),
                ("المدة", f"{date_ar(s) if p.starts_on else '—'} — {date_ar(e) if p.ends_on else 'مستمر'}")]),
        ("h", "المخرجات"),
        ("stats", [(mt["verified"], "تحققات معتمدة"), (counts["campaign"], "حملات منسّقة رُصدت"), (counts["class"], "صفوف تدريبية"),
                   (counts["bulletin"], "نشرات"), (mt["corrections"], "تصحيحات علنية")]),
        ("h", "النتائج"),
        ("kv", [(x["label"], x["display"]) for x in mt["rows"]]),
        ("h", "الخط الزمني"),
        ("table", Table("تحققات المشروع شهريًا", [("month", "الشهر"), ("n", "تحققات معتمدة")], mt["monthly"])),
        ("h", "الطريقة"), ("p", impact.METHOD_NOTE),
    ]
    return Doc(f"تقرير المشروع — {p.name}", blocks, {"name": f"تقرير المشروع {p.name}", "period": (s, e)})
