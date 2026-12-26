"""البحث العام من الشريط العلوي: كل الأنواع في طلب واحد، وكل نوع حسب صلاحية المستخدم.

الأخبار والشائعات والأشخاص والقصص من Meilisearch إن كان يعمل، وإلا من القاعدة بالنص الموحّد.
التحقيقات بعناوينها فقط، ولا يظهر منها إلا ما يحق للمستخدم فتحه (عضو في فريقها).
"""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad import search
from marsad.api.deps import current_user
from marsad.core.arabic import count_ar
from marsad.db import get_db
from marsad.models import User
from marsad.rbac.service import effective_permissions
from marsad.text import normalize_ar, search_terms

router = APIRouter(prefix="/api", tags=["search"])

PER_TYPE = 8


def _contains(col, nq: str):
    return [search.term_match(col, t) for t in search_terms(nq)]


def _by_ids(db: Session, model, ids: list[int]) -> list:
    found = {o.id: o for o in db.scalars(select(model).where(model.id.in_(ids)))}
    return [found[i] for i in ids if i in found]


def _items(db: Session, q: str, limit: int) -> tuple[list[dict], int]:
    rows, total, _ = search.search(db, q, limit=limit)
    return [{"id": i.id, "title": i.title or "(دون عنوان)", "sub": i.source.title if i.source else "",
             "at": (i.published_at or i.captured_at).isoformat() if (i.published_at or i.captured_at) else None,
             "link": f"/live?item={i.id}"} for i in rows], total


def _claims(db: Session, q: str, nq: str, limit: int, user: User | None = None) -> list[dict]:
    from marsad.models.claims import Claim

    hit = search.search_ids("claims", q, sort=["created_ts:desc"], limit=limit)
    if hit is not None:
        rows = _by_ids(db, Claim, hit[0])
    else:
        # النص أو الأدلة أو الأحكام (نص البحث الموحّد للادّعاء)
        conds = [search.term_match([Claim.norm, Claim.search_norm], t) for t in search_terms(nq)]
        rows = db.scalars(select(Claim).where(*conds).order_by(Claim.created_at.desc()).limit(limit)).all()
    from marsad.claims import sensitivity
    from marsad.claims.core import current_verdict

    hide = sensitivity.travel_hidden(db, user, list(rows))  # «القفل السريع»: لا يظهر المخفي في البحث العام (r3 #3)
    out = []
    for c in rows:
        if c.id in hide:
            continue
        v = current_verdict(c)
        out.append({"id": c.id, "title": c.text[:200], "sub": c.speaker or "", "at": c.created_at.isoformat() if c.created_at else None,
                    "link": f"/claims/{c.id}", "verdict": None if v is None else
                    {"label": v.label, "sublabel": v.sublabel or "", "proposed": v.status == "proposed"}})
    return out


def _entities(db: Session, q: str, nq: str, limit: int) -> list[dict]:
    from marsad.models.analysis import Entity

    hit = search.search_ids("entities", q, limit=limit)
    if hit is not None:
        rows = _by_ids(db, Entity, hit[0])
    else:
        rows = db.scalars(select(Entity).where(*_contains(Entity.norm, nq)).limit(limit)).all()
    kinds = {"person": "شخص", "org": "جهة", "place": "مكان"}
    return [{"id": e.id, "title": e.name, "sub": kinds.get(e.kind, ""), "at": None, "link": f"/entities/{e.id}"} for e in rows]


def _stories(db: Session, q: str, nq: str, limit: int) -> list[dict]:
    from marsad.models.analysis import Story

    hit = search.search_ids("stories", q, limit=limit)
    if hit is not None:
        rows = _by_ids(db, Story, hit[0])
    else:
        rows = db.scalars(select(Story).where(*_contains(Story.norm, nq)).order_by(Story.updated_at.desc()).limit(limit)).all()
    return [{"id": s.id, "title": s.title or "(قصة دون عنوان)", "sub": "", "at": s.updated_at.isoformat() if s.updated_at else None,
             "link": f"/stories/{s.id}", "count": s.item_count} for s in rows]


def _cases(db: Session, user: User, nq: str, limit: int) -> list[dict]:
    from marsad.cases import core

    out = []
    for c, _access in core.user_cases(db, user):  # ما يحق له فتحه فقط
        if all(search.text_has(normalize_ar(c.title or ""), t) for t in search_terms(nq)):
            out.append({"id": c.id, "title": c.title, "sub": "", "at": c.updated_at.isoformat() if c.updated_at else None,
                        "link": f"/cases/{c.id}"})
        if len(out) >= limit:
            break
    return out


def _sources(db: Session, nq: str, limit: int) -> tuple[list[dict], int]:
    """الجهات ومصادرها: بالاسم أو عنوان المصدر أو الرابط (جدول صغير، يُبحث فيه مباشرة)."""
    from marsad.models.monitoring import Outlet, Source

    terms = search_terms(nq)
    out, total = [], 0
    by_outlet: dict[int, list] = {}
    for src in db.scalars(select(Source)):
        by_outlet.setdefault(src.outlet_id, []).append(src)
    for o in db.scalars(select(Outlet).order_by(Outlet.name)):
        srcs = by_outlet.get(o.id, [])
        hay = normalize_ar(" ".join([o.name or "", o.website or "", *[f"{x.title or ''} {x.url}" for x in srcs]]))
        if not all(search.text_has(hay, t) for t in terms):
            continue
        total += 1
        if len(out) < limit:
            sub = count_ar(len(srcs), "source", zero="")
            out.append({"id": o.id, "title": o.name, "sub": sub, "at": None, "link": f"/sources?outlet={o.id}"})
    return out, total


def _media(db: Session, q: str, limit: int, user: User | None = None) -> list[dict]:
    from marsad.api.labs import can_see
    from marsad.models.labs import MediaFile

    words = [w for w in q.lower().split() if w]
    stmt = select(MediaFile).where(MediaFile.kind != "keyframe")
    for w in words:
        stmt = stmt.where(MediaFile.filename.icontains(w, autoescape=True))
    rows = [m for m in db.scalars(stmt.order_by(MediaFile.id.desc()).limit(limit * 3)).all()
            if can_see(db, m, user)][:limit]  # مادة تحقيق: لفريقه وحده، حتى أسماء ملفاتها
    kinds = {"image": "صورة", "video": "فيديو", "audio": "تسجيل صوتي"}
    return [{"id": m.id, "title": m.filename or f"ملف {m.id}", "sub": kinds.get(m.kind, ""),
             "at": m.seen_at.isoformat() if getattr(m, "seen_at", None) else None,
             "link": f"/{'audio-lab' if m.kind == 'audio' else 'media-lab'}/{m.id}"} for m in rows]


@router.get("/search/all")
def search_all(q: str = "", limit: int = PER_TYPE, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """نتائج مجمّعة حسب النوع. النوع الذي لا يملك المستخدم صلاحيته لا يظهر أصلًا (لا قائمة فارغة)."""
    q = q.strip()[:200]
    nq = normalize_ar(q)
    limit = max(1, min(limit, 30))
    perms = effective_permissions(user)
    groups: list[dict] = []
    if not nq:
        return {"q": q, "groups": groups, "total": 0}

    def add(key: str, label: str, rows: list[dict], more: str | None = None, total: int | None = None):
        groups.append({"key": key, "label": label, "items": rows, "total": len(rows) if total is None else total, "more": more})

    if "monitor.view" in perms:
        rows, total = _items(db, q, limit)
        add("items", "أخبار", rows, f"/live?q={quote(q)}", total)
    if {"monitor.view", "claims.create", "verdicts.approve"} & perms:
        add("claims", "الشائعات", _claims(db, q, nq, limit, user), f"/rumors?q={quote(q)}")
    add("cases", "تحقيقات", _cases(db, user, nq, limit), "/cases")  # فرق التحقيق: لكل مستخدم ما هو عضو فيه
    if "monitor.view" in perms:
        add("entities", "أشخاص وجهات", _entities(db, q, nq, limit), f"/entities?q={quote(q)}")
        add("stories", "قصص", _stories(db, q, nq, limit), "/stories")
    if "sources.view" in perms or "monitor.view" in perms:
        rows, total = _sources(db, nq, limit)
        add("sources", "مصادر وجهات", rows, f"/sources?q={quote(q)}", total)
    if "labs.use" in perms:
        add("media", "ملفات فُحصت", _media(db, q, limit, user), "/media-lab")
    groups = [g for g in groups if g["items"]]
    return {"q": q, "groups": groups, "total": sum(g["total"] for g in groups)}
