"""حساب اللوحات. كل مؤشر يُعاد بالشكل {"n": العدد, "drill": {"kind": ..., "ids": [...]}}
فيفتح الصحفي المواد أو الشائعات التي حُسب منها. الحساب في Python على مواد الفترة فقط،
فيعمل بالشكل نفسه على PostgreSQL وSQLite.

الأداء: الاستعلامات تختار الأعمدة اللازمة فقط (لا نص الخبر كاملًا ولا نسخه)، والمحافظات تُقرأ من الحساب
المسبق (item_facets) وما لم يُحسب بعد يُحسب في وقته، والنتيجة تُحفظ في الذاكرة دقائق (analytics.cache)."""

from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from sqlalchemy import event, func, select
from sqlalchemy.orm import Session, lazyload

from marsad.analytics.topics import OTHER, TOPICS, claim_topic, governorates_in
from marsad.db import utcnow
from marsad.engines.prompts import VERDICT_LABELS
from marsad.models import User
from marsad.models.analysis import Story
from marsad.models.analytics import ItemFacet
from marsad.models.claims import Claim, ClaimItem, Verdict
from marsad.models.engines import EngineRun
from marsad.models.monitoring import Item, ItemVersion, Outlet, Source
from marsad.text import normalize_ar
from marsad.core.arabic import count_ar

TZ = "Asia/Amman"
DRILL_CAP = 1000
CHUNK = 2000  # حد قائمة IN في استعلام واحد
FACETS_VERSION = "2"  # 2: كاشف المحافظات الواحد (سلطنة عمان، معانٍ) (K3)؛ يُرفع حين تتغير قواعد المحافظات فيُعاد الحساب المسبق
EFFECT_HOURS = 6

PLATFORMS = {"rss": "مواقع", "sitemap": "مواقع", "page": "مواقع", "telegram": "تيليغرام", "youtube": "يوتيوب",
             "gdelt": "تغطية إعلامية عالمية", "social": "التواصل", "manual": "إدخال يدوي"}
NO_ITEM = "إدخال يدوي"
TIP = "بلاغ من الجمهور"


def _aware(d: datetime | None) -> datetime | None:
    if d is None:
        return None
    return d if d.tzinfo else d.replace(tzinfo=ZoneInfo("UTC"))


def m(ids, kind: str) -> dict:
    ids = list(dict.fromkeys(ids))
    return {"n": len(ids), "drill": {"kind": kind, "ids": ids[:DRILL_CAP]}}


def period(days: int | None = 30, start: str | None = None, end: str | None = None,
           now: datetime | None = None) -> tuple[datetime, datetime]:
    now = now or utcnow()
    if start:
        tz = ZoneInfo(TZ)
        s = datetime.fromisoformat(start)
        s = s if s.tzinfo else s.replace(tzinfo=tz)
        e = datetime.fromisoformat(end) if end else now
        e = e if e.tzinfo else e.replace(tzinfo=tz)
        if len(end or "") == 10:  # تاريخ فقط: حتى نهاية اليوم
            e += timedelta(days=1)
        return s, (min(e, now) if e > s else now)
    return now - timedelta(days=max(1, min(int(days or 30), 3650))), now


# ---------- مساعدات الادّعاءات ----------

def item_time(it: Item) -> datetime:
    return _aware(it.published_at or it.captured_at)


def claim_seen(c: Claim) -> datetime:
    return _aware(c.first_seen_at or c.created_at)


def first_approval(c: Claim) -> Verdict | None:
    ok = [v for v in c.verdicts if v.status == "approved" and v.approved_at]
    return min(ok, key=lambda v: _aware(v.approved_at)) if ok else None


def final_verdict(c: Claim) -> Verdict | None:
    ok = [v for v in c.verdicts if v.status == "approved"]
    return ok[-1] if ok else None


def chunks(ids, n: int = CHUNK):
    ids = list(ids)
    for i in range(0, len(ids), n):
        yield ids[i:i + n]


def _kind_label(kind: str | None, meta: dict | None) -> str:
    kind = kind or "manual"
    if kind == "social":
        return (meta or {}).get("platform") or PLATFORMS["social"]
    return PLATFORMS.get(kind, kind)


def _fill_platforms(db: Session, item_ids, cache: dict) -> None:
    """منصة أول ظهور لعدة شائعات باستعلام واحد لكل دفعة، بدل جلب كل خبر وحده."""
    need = [i for i in set(item_ids) if i and i not in cache]
    for ch in chunks(need):
        for iid, kind, meta in db.execute(select(Item.id, Source.kind, Source.meta)
                                          .join(Source, Source.id == Item.source_id).where(Item.id.in_(ch))):
            cache[iid] = _kind_label(kind, meta)
    for i in need:
        cache.setdefault(i, PLATFORMS["manual"])  # خبر حُذف: كما كان يُعامل


def platform_of(db: Session, c: Claim, cache: dict) -> str:
    if c.origin == "tip":
        return TIP
    if not c.first_item_id:
        return NO_ITEM
    if c.first_item_id not in cache:
        _fill_platforms(db, [c.first_item_id], cache)
    return cache[c.first_item_id]


@event.listens_for(Session, "after_flush")
@event.listens_for(Session, "after_transaction_end")
def _forget_memo(session, *_):
    """ذاكرة الطلب الواحد تُنسى عند أي كتابة أو نهاية معاملة، فلا تُرى أرقام قديمة في جلسة طويلة."""
    session.info.pop("stats_claims_in", None)
    session.info.pop("stats_platforms", None)


def _claims_q():
    # الأحكام تُحمَّل دفعة واحدة؛ الظهورات والأدلة لا تلزم الإحصاءات فلا تُحمَّل إلا عند طلبها
    return select(Claim).options(lazyload(Claim.appearances), lazyload(Claim.evidence))


def claims_in(db: Session, start: datetime, end: datetime, topic: str | None = None,
              platform: str | None = None) -> list[tuple[Claim, str, str]]:
    """شائعات ظهرت أول مرة في الفترة، مع موضوعها ومنصتها. تُحفظ في الجلسة فلا تُحسب مرتين لطلب واحد."""
    memo = db.info.setdefault("stats_claims_in", {})
    key = (start, end, topic, platform)
    if key in memo:
        return memo[key]
    rows = db.scalars(_claims_q().where(func.coalesce(Claim.first_seen_at, Claim.created_at) >= start,
                                        func.coalesce(Claim.first_seen_at, Claim.created_at) < end)
                      .order_by(Claim.id)).all()
    cache: dict = db.info.setdefault("stats_platforms", {})
    _fill_platforms(db, [c.first_item_id for c in rows if c.origin != "tip"], cache)
    out = []
    for c in rows:
        t, p = claim_topic(db, c.id, c.text, c.tags), platform_of(db, c, cache)
        if topic and t != topic or platform and p != platform:
            continue
        out.append((c, t, p))
    memo[key] = out
    return out


def _hours(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds() / 3600


def _stat(vals: list[float]) -> dict:
    if not vals:
        return {"median": None, "mean": None, "count": 0}
    return {"median": round(statistics.median(vals), 1), "mean": round(statistics.fmean(vals), 1), "count": len(vals)}


# ---------- لوحة التحقق ----------

def verification(db: Session, start: datetime, end: datetime, topic: str | None = None, platform: str | None = None) -> dict:
    cl = claims_in(db, start, end, topic, platform)
    decided, labels, ttv = [], defaultdict(list), []
    by_topic, by_platform = defaultdict(list), defaultdict(list)
    for c, t, p in cl:
        by_topic[t].append(c.id)
        by_platform[p].append(c.id)
        v = first_approval(c)
        if v:
            decided.append(c.id)
            labels[final_verdict(c).label].append(c.id)
            ttv.append(max(0.0, _hours(claim_seen(c), _aware(v.approved_at))))
    ids = [c.id for c, _, _ in cl]
    # الشائعات العائدة: ادّعاءات عادت بكلمات أخرى داخل الفترة (أيًّا كان تاريخ ظهورها الأول)
    ret_rows = db.execute(select(ClaimItem.claim_id, func.count()).where(ClaimItem.kind == "return",
                                                                         ClaimItem.added_at >= start, ClaimItem.added_at < end)
                          .group_by(ClaimItem.claim_id)).all()
    allowed = None if not (topic or platform) else set(ids) | _keep_many(db, [cid for cid, _ in ret_rows], topic, platform)
    returns = sorted(((cid, n) for cid, n in ret_rows if allowed is None or cid in allowed), key=lambda x: -x[1])
    decided_set = set(decided)
    top_text = dict(db.execute(select(Claim.id, Claim.text).where(Claim.id.in_([cid for cid, _ in returns[:10]] or [0]))).all())
    return {
        "claims": m(ids, "claims"),
        "decided": m(decided, "claims"),
        "pending": m([i for i in ids if i not in decided_set], "claims"),
        # أحكام قديمة خارج السلم (إن وُجدت) تُعدّ في سطرها لا تسقط، فيبقى المجموع مساويًا لـ«حُسمت»
        "labels": [{"label": lb, **m(labels.get(lb, []), "claims")} for lb in VERDICT_LABELS]
        + [{"label": lb, **m(ids_, "claims")} for lb, ids_ in labels.items() if lb not in VERDICT_LABELS and ids_],
        "time_to_verdict_hours": _stat(ttv),
        # تعريف مكتوب (r5 #8): غير «سرعة الاستجابة» التي تعدّ الأحكام المعتمدة في الفترة
        "time_to_verdict_definition": "من أول ظهور إلى الاعتماد — للشائعات التي ظهرت في الفترة وحُسمت.",
        "by_topic": sorted(({"key": k, **m(v, "claims")} for k, v in by_topic.items()), key=lambda x: -x["n"]),
        "by_platform": sorted(({"key": k, **m(v, "claims")} for k, v in by_platform.items()), key=lambda x: -x["n"]),
        "returns": {**m([cid for cid, _ in returns], "claims"),
                    "top": [{"claim_id": cid, "times": n, "text": (top_text.get(cid) or "")[:140]} for cid, n in returns[:10]]},
    }


def _keep_many(db: Session, cids: list[int], topic: str | None, platform: str | None) -> set[int]:
    out: set[int] = set()
    cache: dict = db.info.setdefault("stats_platforms", {})
    for ch in chunks(cids):
        rows = db.execute(select(Claim.id, Claim.text, Claim.tags, Claim.origin, Claim.first_item_id).where(Claim.id.in_(ch))).all()
        _fill_platforms(db, [r.first_item_id for r in rows if r.origin != "tip"], cache)
        for r in rows:
            if topic and claim_topic(db, r.id, r.text, r.tags) != topic:
                continue
            if platform and platform_of(db, r, cache) != platform:
                continue
            out.add(r.id)
    return out


def _keep(db: Session, cid: int, topic: str | None, platform: str | None) -> bool:
    return cid in _keep_many(db, [cid], topic, platform)


_ITEM_TIME_COLS = (Item.id, Item.source_id, Item.outlet_id, Item.published_at, Item.captured_at)


# ---------- لوحة الانتشار ----------

def spread(db: Session, c: Claim) -> dict:
    """منحنى انتشار شائعة: مواد ومصادر في كل ساعة (أو يوم إن طال)، وعلامة الحكم، وأثر التصحيح."""
    rows = db.execute(select(*_ITEM_TIME_COLS).join(ClaimItem, ClaimItem.item_id == Item.id).where(ClaimItem.claim_id == c.id)).all()
    pts = sorted(((item_time(it), it) for it in rows), key=lambda x: (x[0], x[1].id))
    v = first_approval(c)
    vt = _aware(v.approved_at) if v else None
    if not pts:
        return {"claim_id": c.id, "bucket": "hour", "points": [], "verdict_at": vt.isoformat() if vt else None, "effect": None}
    t0, t1 = pts[0][0], max(pts[-1][0], vt or pts[-1][0])
    hourly = _hours(t0, t1) <= 24 * 14
    step = timedelta(hours=1) if hourly else timedelta(days=1)
    base = t0.replace(minute=0, second=0, microsecond=0) if hourly else t0.replace(hour=0, minute=0, second=0, microsecond=0)
    buckets: dict[int, list] = defaultdict(list)
    for t, it in pts:
        buckets[int((t - base) / step)].append(it)
    n = int((t1 - base) / step) + 1
    points = [{"t": (base + i * step).isoformat(), "items": len(buckets.get(i, [])),
               "sources": len({x.source_id for x in buckets.get(i, [])}), "ids": [x.id for x in buckets.get(i, [])]}
              for i in range(n)]
    return {"claim_id": c.id, "text": c.text, "bucket": "hour" if hourly else "day", "points": points,
            "verdict_at": vt.isoformat() if vt else None, "effect": effect(pts, vt)}


def effect(pts: list[tuple[datetime, object]], vt: datetime | None, hours: int = EFFECT_HOURS) -> dict | None:
    """معدّل الانتشار في الساعات الست قبل الحكم مقابل الست بعده."""
    if vt is None:
        return None
    w = timedelta(hours=hours)
    before = [it.id for t, it in pts if vt - w <= t < vt]
    after = [it.id for t, it in pts if vt <= t < vt + w]
    drop = None if not before else round(100 * (len(before) - len(after)) / len(before))
    return {"hours": hours, "before": m(before, "items"), "after": m(after, "items"), "drop_pct": drop}


def spread_overview(db: Session, start: datetime, end: datetime, topic: str | None = None,
                    platform: str | None = None, top: int = 12) -> dict:
    cl = claims_in(db, start, end, topic, platform)
    counts = dict(db.execute(select(ClaimItem.claim_id, func.count()).where(ClaimItem.claim_id.in_([c.id for c, _, _ in cl]))
                             .group_by(ClaimItem.claim_id)).all()) if cl else {}
    ranked = sorted(cl, key=lambda x: -counts.get(x[0].id, 0))[:top]
    return {"claims": [{"claim_id": c.id, "text": c.text[:160], "topic": t, "platform": p, "appearances": counts.get(c.id, 0),
                        "verdict": (final_verdict(c).label if final_verdict(c) else None), **{"spread": spread(db, c)}}
                       for c, t, p in ranked]}


def _in_window(start: datetime, end: datetime):
    w = func.coalesce(Item.published_at, Item.captured_at)  # يطابق الفهرس ix_items_when
    return (w >= start, w < end)


def items_in(db: Session, start: datetime, end: datetime, *cols):
    """أخبار الفترة: بالأعمدة المطلوبة فقط إن حُددت (أسرع بكثير من الصفوف الكاملة مع نسخها)."""
    if cols:
        return db.execute(select(*cols).where(*_in_window(start, end))).all()
    return db.scalars(select(Item).where(*_in_window(start, end))).all()


def facet_sig(content_hash: str | None) -> str:
    return f"{FACETS_VERSION}:{content_hash or ''}"


def govs_of(norm: str | None, title: str | None, text: str | None) -> list[str]:
    return governorates_in(norm or normalize_ar(f"{title or ''} {text or ''}"))


def refresh_facets(db: Session, limit: int = 5000) -> int:
    """الحساب المسبق: يملأ item_facets لأحدث الأخبار التي لم تُحسب أو تغيّر نصها. يعيد عدد ما حُسب."""
    rows = db.execute(select(Item.id, Item.content_hash, Item.norm, Item.title, Item.text)
                      .outerjoin(ItemFacet, ItemFacet.item_id == Item.id)
                      .where((ItemFacet.item_id.is_(None)) | (ItemFacet.sig != (FACETS_VERSION + ":") + Item.content_hash))
                      .order_by(Item.id.desc()).limit(limit)).all()
    if not rows:
        return 0
    have = set()
    for ch in chunks([r.id for r in rows]):
        have |= set(db.scalars(select(ItemFacet.item_id).where(ItemFacet.item_id.in_(ch))))
    now = utcnow()
    for r in rows:
        govs = "|".join(govs_of(r.norm, r.title, r.text))
        if r.id in have:
            f = db.get(ItemFacet, r.id)
            f.sig, f.govs, f.computed_at = facet_sig(r.content_hash), govs, now
        else:
            db.add(ItemFacet(item_id=r.id, sig=facet_sig(r.content_hash), govs=govs, computed_at=now))
    db.flush()
    return len(rows)


def geography(db: Session, start: datetime, end: datetime) -> dict:
    gov = defaultdict(list)
    heat = defaultdict(list)  # (يوم، ساعة) بتوقيت عمّان
    tz = ZoneInfo(TZ)
    rows = db.execute(select(Item.id, Item.published_at, Item.captured_at, Item.content_hash, ItemFacet.sig, ItemFacet.govs)
                      .outerjoin(ItemFacet, ItemFacet.item_id == Item.id).where(*_in_window(start, end))).all()
    stale = [r.id for r in rows if r.sig != facet_sig(r.content_hash)]
    fresh: dict[int, list[str]] = {}
    for ch in chunks(stale, 500):  # ما لم يُحسب مسبقًا بعد: يُحسب الآن دون كتابة (الطلب للقراءة فقط)
        for r in db.execute(select(Item.id, Item.norm, Item.title, Item.text).where(Item.id.in_(ch))):
            fresh[r.id] = govs_of(r.norm, r.title, r.text)
    for r in rows:
        gs = fresh[r.id] if r.id in fresh else ([g for g in r.govs.split("|") if g] if r.govs else [])
        for g in gs:
            gov[g].append(r.id)
        lt = item_time(r).astimezone(tz)
        heat[(lt.weekday(), lt.hour)].append(r.id)
    from marsad.analytics.topics import GOVERNORATES
    return {"governorates": [{"key": g, **m(gov.get(g, []), "items")} for g in GOVERNORATES],
            "heatmap": [{"day": d, "hour": h, **m(heat.get((d, h), []), "items")} for d in range(7) for h in range(24)]}


# ---------- لوحة المصادر ----------

def _domain(url: str) -> str:
    h = urlparse(url or "").netloc.lower()
    return h[4:] if h.startswith("www.") else h


def credits(item, first, first_outlet: Outlet | None) -> bool:
    """هل تذكر المادة الناشر الأول باسمه أو بنطاق موقعه؟"""
    body = item.norm or normalize_ar(f"{item.title} {item.text}")
    raw = f"{item.title} {item.text}".lower()
    name = normalize_ar(first_outlet.name) if first_outlet else ""
    dom = _domain(first.url)
    return bool(name and name in body) or bool(dom and dom in raw) or bool(first.url and first.url in raw)


_SRC_COLS = (Item.id, Item.outlet_id, Item.status, Item.story_id, Item.url, Item.published_at, Item.captured_at)


def sources(db: Session, start: datetime, end: datetime) -> dict:
    items = items_in(db, start, end, *_SRC_COLS)
    by_outlet: dict[int, list] = defaultdict(list)
    for it in items:
        by_outlet[it.outlet_id].append(it)
    # التعديل والحذف من سجل النسخ (المادة قد تُعدَّل ثم تعود). على الأخبار مباشرة لا قائمة معرّفات طويلة
    edited = set(db.scalars(select(ItemVersion.item_id).join(Item, Item.id == ItemVersion.item_id)
                            .where(ItemVersion.change == "edit", *_in_window(start, end)).distinct()).all()) if items else set()
    deleted = {i.id for i in items if i.status == "deleted"}
    story_ids = {i.story_id for i in items if i.story_id}
    first_ids: dict[int, int] = {}
    for ch in chunks(story_ids):
        first_ids.update({sid: fid for sid, fid in db.execute(select(Story.id, Story.first_item_id).where(Story.id.in_(ch))) if fid})
    first_rows = {}
    for ch in chunks(set(first_ids.values())):
        first_rows.update({r.id: r for r in db.execute(select(*_SRC_COLS).where(Item.id.in_(ch)))})
    first_of = {sid: first_rows[fid] for sid, fid in first_ids.items() if fid in first_rows}
    # النص يلزم فقط لفحص النسبة: أخبار في قصة نشرها غير ناشرها الأول
    need_text = [it.id for it in items if (f := first_of.get(it.story_id)) and f.id != it.id and f.outlet_id != it.outlet_id]
    texts: dict[int, tuple] = {}
    for ch in chunks(need_text, 500):
        texts.update({r.id: r for r in db.execute(select(Item.id, Item.title, Item.text, Item.norm).where(Item.id.in_(ch)))})
    delays, firsts, uncredited = defaultdict(list), defaultdict(list), defaultdict(list)
    outlets = {}
    for ch in chunks(set(by_outlet) | {f.outlet_id for f in first_rows.values()}):
        outlets.update({o.id: o for o in db.scalars(select(Outlet).where(Outlet.id.in_(ch))).all()})
    for it in items:
        f = first_of.get(it.story_id)
        if not f:
            continue
        if f.id == it.id:
            firsts[it.outlet_id].append(it.id)
            continue
        if f.outlet_id == it.outlet_id:
            continue
        delays[it.outlet_id].append(max(0.0, (item_time(it) - item_time(f)).total_seconds() / 60))
        fo = outlets.get(f.outlet_id) or db.get(Outlet, f.outlet_id)
        if not credits(texts.get(it.id) or it, f, fo):
            uncredited[it.outlet_id].append(it.id)
    rows = []
    for oid, its in by_outlet.items():
        ids = [i.id for i in its]
        e = [i for i in ids if i in edited]
        d = [i for i in ids if i in deleted]
        rows.append({"outlet_id": oid, "name": outlets[oid].name if oid in outlets else str(oid), "items": m(ids, "items"),
                     "edited": m(e, "items"), "deleted": m(d, "items"),
                     "edited_pct": round(100 * len(e) / len(ids), 1), "deleted_pct": round(100 * len(d) / len(ids), 1),
                     "first": m(firsts.get(oid, []), "items"),
                     "delay_minutes": _stat(delays.get(oid, [])),
                     "uncredited": m(uncredited.get(oid, []), "items")})
    rows.sort(key=lambda r: -r["items"]["n"])
    return {"outlets": rows, "note": "أرقام داخلية للعمل، لا تُنشر."}


# ---------- لوحة الفريق والمؤسسة ----------

def kappa_multi(pairs: list[tuple[str, str]]) -> float | None:
    """معامل كوهين كابا لتصنيفين متعددي الفئات على العناصر نفسها."""
    n = len(pairs)
    if n < 5:
        return None
    po = sum(a == b for a, b in pairs) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return 1.0 if pe == 1 else round((po - pe) / (1 - pe), 3)


def team(db: Session, start: datetime, end: datetime) -> dict:
    users = {u.id: u for u in db.scalars(select(User)).all()}
    per: dict[int, dict] = defaultdict(lambda: {"created": [], "proposed": [], "approved": [], "hours": []})
    for cid, by in db.execute(select(Claim.id, Claim.created_by).where(Claim.created_at >= start, Claim.created_at < end)
                              .order_by(Claim.id)).all():
        if by:
            per[by]["created"].append(cid)
    vs = db.scalars(select(Verdict).where(Verdict.created_at >= start, Verdict.created_at < end)).all()
    # «قبول المراجع الثاني» يُحسب على ما راجعه غير كاتبه فقط؛ الاعتماد الذاتي يُعدّ وحده (K5 B1)
    decided = [v for v in vs if v.status in ("approved", "rejected") and v.author_id]
    reviewed = [v for v in decided if v.approved_by != v.author_id]
    self_approved = [v.claim_id for v in decided if v.approved_by == v.author_id and v.status == "approved"]
    for v in vs:
        if v.author_id:
            per[v.author_id]["proposed"].append(v.claim_id)
    approved = db.scalars(select(Verdict).where(Verdict.approved_at >= start, Verdict.approved_at < end,
                                                Verdict.status == "approved")).all()
    seen = {}
    for ch in chunks({v.claim_id for v in approved if v.author_id}):
        seen.update({r.id: claim_seen(r) for r in db.execute(select(Claim.id, Claim.first_seen_at, Claim.created_at)
                                                                  .where(Claim.id.in_(ch)))})
    for v in approved:
        if v.approved_by:
            per[v.approved_by]["approved"].append(v.claim_id)
        if v.author_id and v.claim_id in seen:
            per[v.author_id]["hours"].append(max(0.0, _hours(seen[v.claim_id], _aware(v.approved_at))))
    # اتفاق المحرك مع الحكم النهائي: كل ادّعاء له اقتراح من المحركات وحكم معتمد
    pairs = []
    # المعرّفات أولًا: DISTINCT على صفوف فيها JSON لا يعمل في PostgreSQL
    eng_ids = db.scalars(select(Verdict.claim_id).where(Verdict.engine_batch_id.is_not(None), Verdict.created_at >= start,
                                                       Verdict.created_at < end).distinct()).all()
    for c in (c for ch in chunks(eng_ids) for c in db.scalars(_claims_q().where(Claim.id.in_(ch)).order_by(Claim.id)).all()):
        eng = next((v for v in c.verdicts if v.engine_batch_id), None)
        fin = final_verdict(c)
        if eng and fin:
            pairs.append((eng.label, fin.label))
    cost = db.scalar(select(func.coalesce(func.sum(EngineRun.cost_usd), 0.0)).where(EngineRun.created_at >= start,
                                                                                 EngineRun.created_at < end)) or 0.0
    approved_n = db.scalar(select(func.count()).select_from(Verdict).where(Verdict.status == "approved",
                                                                          Verdict.approved_at >= start, Verdict.approved_at < end)) or 0
    acc = [v for v in reviewed if v.status == "approved"]
    return {
        "people": sorted(({"user_id": uid, "name": users[uid].full_name if uid in users else "—",
                           "created": m(d["created"], "claims"), "proposed": m(d["proposed"], "claims"),
                           "approved": m(d["approved"], "claims"), "hours_to_verdict": _stat(d["hours"])}
                          for uid, d in per.items()), key=lambda r: r["name"]),
        "review_acceptance_pct": round(100 * len(acc) / len(reviewed), 1) if reviewed else None,
        "reviewed": len(reviewed),
        "self_approved": m(self_approved, "claims"),
        "engine_agreement": {"pairs": len(pairs), "kappa": kappa_multi(pairs),
                             "agree_pct": round(100 * sum(a == b for a, b in pairs) / len(pairs), 1) if pairs else None},
        "engine_cost_usd": round(float(cost), 4),
        "cost_per_verdict_usd": round(float(cost) / approved_n, 4) if approved_n else None,
        "note": "تصف حجم العمل لا ترتّب الأشخاص.",
    }


# ---------- تقرير الأثر ----------

def impact(db: Session, start: datetime, end: datetime) -> dict:
    vs = db.scalars(select(Verdict).where(Verdict.status == "approved", Verdict.approved_at >= start,
                                          Verdict.approved_at < end)).all()
    loaded = {}
    for ch in chunks({v.claim_id for v in vs}):
        loaded.update({c.id: c for c in db.scalars(_claims_q().where(Claim.id.in_(ch))).all()})
    claims = {}
    for v in vs:
        c = loaded.get(v.claim_id)
        fa = first_approval(c) if c else None
        if fa and fa.id == v.id:  # أول اعتماد فقط، فلا يُعدّ التصحيح تحققًا جديدًا
            claims[c.id] = (c, _aware(v.approved_at))
    apps: dict[int, list[int]] = defaultdict(list)
    for ch in chunks(claims):
        for cid, iid in db.execute(select(ClaimItem.claim_id, ClaimItem.item_id).where(ClaimItem.claim_id.in_(ch))
                                   .order_by(ClaimItem.id)):
            apps[cid].append(iid)
    corrected, corrected_items, dropped, measured, misleading = [], [], [], [], []
    other_edit, other_items = [], []
    for cid, (c, vt) in claims.items():
        fin = final_verdict(c)
        if fin and fin.label != "صحيح":
            misleading.append(cid)
        item_ids = apps.get(cid, [])
        rows_ = []
        for ch in chunks(item_ids):
            changed = db.scalars(select(ItemVersion).where(ItemVersion.item_id.in_(ch),
                                                          ItemVersion.change.in_(("edit", "delete")),
                                                          ItemVersion.captured_at > vt).order_by(ItemVersion.id)).all()
            # «صحّحه ناشره» فقط إن حُذف الخبر، أو اختفت منه الجملة التي طابقت الشائعة أو تغيّرت (K5 B7)؛
            # تصويب إملائي أو صورة مضافة أو تحديث للصفحة «عُدّل لسبب آخر»
            for ver in changed:
                if ver.change == "delete" or _claim_sentence_changed(db, c, ver):
                    corrected_items.append(ver.item_id)
                    if cid not in corrected:
                        corrected.append(cid)
                else:
                    other_items.append(ver.item_id)
                    if cid not in other_edit:
                        other_edit.append(cid)
            rows_ += db.execute(select(*_ITEM_TIME_COLS).where(Item.id.in_(ch))).all()
        pts = sorted(((item_time(it), it) for it in rows_), key=lambda x: (x[0], x[1].id))
        e = effect(pts, vt)
        if e and e["before"]["n"]:
            measured.append(cid)
            if e["after"]["n"] < e["before"]["n"]:
                dropped.append(cid)
    n = len(claims)
    return {
        "verified": m(list(claims), "claims"),
        "not_true": m(misleading, "claims"),
        "publisher_corrected": {**m(corrected, "claims"), "items": m(corrected_items, "items"),
                                "pct": round(100 * len(corrected) / n, 1) if n else None},
        "edited_other": {**m([x for x in other_edit if x not in corrected], "claims"), "items": m(other_items, "items")},
        "spread_measured": m(measured, "claims"),
        "spread_dropped": {**m(dropped, "claims"), "pct": round(100 * len(dropped) / len(measured), 1) if measured else None},
        "spread_baseline": _spread_baseline(db, start, end, claims),
        "method": ("«صحّحه ناشره»: خبر ظهرت فيه الشائعة حُذف، أو اختفت منه الجملة التي طابقت الشائعة أو تغيّرت، بعد اعتماد الحكم. "
                   "أي تعديل آخر (تصويب، صورة، تحديث الصفحة) يُعدّ «عُدّل لسبب آخر». "
                   f"«هبط انتشارها»: عدد الأخبار في {count_ar(EFFECT_HOURS, 'hour')} بعد الحكم أقل منه في {count_ar(EFFECT_HOURS, 'hour')} قبله، "
                   "ويُقارن بشائعات لم نتحقق منها في الفترة نفسها وبالعمر نفسه."),
        "caveat": CAUSAL_CAVEAT,
    }


CAUSAL_CAVEAT = "هذه الأرقام وصفية لا سببية: تقول ما حدث بعد التحقق، لا أن التحقق سببه."
_SENT = re.compile(r"(?<=[.!؟?\n])\s+")


def _sentences(t: str) -> list[str]:
    return [x for x in (normalize_ar(p).strip() for p in _SENT.split(t or "")) if len(x) > 8]


def _overlap(a: str, b: str) -> float:
    ta, tb = set(a.split()), set(b.split())
    return len(ta & tb) / max(1, min(len(ta), len(tb))) if ta and tb else 0.0


def _claim_sentence_changed(db: Session, c: Claim, ver: ItemVersion) -> bool:
    """هل غيّر هذا التعديل الجملة التي طابقت الشائعة؟ تُطابَق الشائعة على النسخة السابقة ثم يُبحث عن جملتها في الجديدة."""
    import difflib

    prev = db.scalars(select(ItemVersion).where(ItemVersion.item_id == ver.item_id, ItemVersion.version < ver.version)
                      .order_by(ItemVersion.version.desc()).limit(1)).first()
    if prev is None:
        return False
    claim = c.norm or normalize_ar(c.text)
    old = _sentences(f"{prev.title}\n{prev.text}")
    best = max(old, key=lambda x: _overlap(claim, x), default="")
    if not best or _overlap(claim, best) < 0.5:
        return False  # الشائعة لم تكن في نص الخبر نفسه (في عنوان آخر أو صورة): لا نعدّه تصحيحًا
    new = _sentences(f"{ver.title}\n{ver.text}")
    return not any(difflib.SequenceMatcher(None, best, x).ratio() >= 0.9 for x in new)


def _spread_baseline(db: Session, start: datetime, end: datetime, checked: dict) -> dict:
    """خط أساس: شائعات لم يُعتمد لها حكم في الفترة نفسها، يُقاس انتشارها حول العمر نفسه (وسيط زمن التحقق)."""
    delays = [h for h in (_hours(_aware(claim_seen(c)), vt) for c, vt in checked.values()) if h >= 0]
    if not delays:
        return {"measured": 0, "dropped": 0, "pct": None}
    age = timedelta(hours=statistics.median(delays))
    rows = db.scalars(_claims_q().where(Claim.created_at >= start, Claim.created_at < end, Claim.id.not_in(list(checked) or [-1]))
                      .order_by(Claim.id).limit(500)).all()
    measured = dropped = 0
    for c in rows:
        if final_verdict(c) is not None:
            continue
        ids = [a.item_id for a in c.appearances]
        if not ids:
            continue
        its = db.execute(select(*_ITEM_TIME_COLS).where(Item.id.in_(ids))).all()
        e = effect(sorted(((item_time(it), it) for it in its), key=lambda x: (x[0], x[1].id)), _aware(claim_seen(c)) + age)
        if e and e["before"]["n"]:
            measured += 1
            dropped += e["after"]["n"] < e["before"]["n"]
    return {"measured": measured, "dropped": dropped, "pct": round(100 * dropped / measured, 1) if measured else None}


# ---------- الفلاتر والتفصيل ----------

def options() -> dict:
    return {"topics": list(TOPICS) + [OTHER], "platforms": sorted(set(PLATFORMS.values()) | {TIP}),
            "periods": [7, 30, 90]}


def rows(db: Session, kind: str, ids: list[int]) -> list[dict]:
    ids = ids[:DRILL_CAP]
    if kind == "claims":
        found = {c.id: c for c in db.scalars(_claims_q().where(Claim.id.in_(ids))).all()}
        out = []
        for i in ids:
            if i in found:
                c = found[i]
                fv = final_verdict(c)
                out.append({"id": i, "title": c.text[:200], "link": f"/claims/{i}", "external": False,
                            "meta": fv.label if fv else "دون حكم", "at": claim_seen(c).isoformat()})
        return out
    if kind == "items":
        found = {it.id: it for it in db.execute(select(Item.id, Item.title, Item.url, Item.outlet_id, Item.published_at,
                                                         Item.captured_at).where(Item.id.in_(ids))).all()}
        outlets = dict(db.execute(select(Outlet.id, Outlet.name).where(Outlet.id.in_({it.outlet_id for it in found.values()} or {0}))).all())
        return [{"id": i, "title": found[i].title or found[i].url, "link": found[i].url, "external": True,
                 "meta": outlets.get(found[i].outlet_id, ""), "at": item_time(found[i]).isoformat()}
                for i in ids if i in found]
    raise ValueError("نوع غير معروف")


PANELS = ("verification", "spread", "geography", "sources", "impact", "team")


def panel(db: Session, name: str, start: datetime, end: datetime, topic: str | None = None, platform: str | None = None) -> dict:
    if name == "verification":
        return verification(db, start, end, topic, platform)
    if name == "spread":
        return spread_overview(db, start, end, topic, platform)
    if name == "geography":
        return geography(db, start, end)
    if name == "sources":
        return sources(db, start, end)
    if name == "impact":
        return impact(db, start, end)
    if name == "team":
        return team(db, start, end)
    raise ValueError("لوحة غير معروفة")


def data_version(db: Session) -> tuple:
    """بصمة البيانات التي تُبنى عليها الإحصاءات: أي خبر أو نسخة أو شائعة أو حكم أو اعتماد جديد يغيّرها."""
    from marsad.analytics import cache

    mx = lambda c: select(func.max(c)).scalar_subquery()  # noqa: E731
    return cache.fingerprint(db, mx(Item.id), mx(ItemVersion.id), mx(Claim.id), mx(ClaimItem.id), mx(Verdict.id),
                             mx(Verdict.approved_at), mx(Story.id), mx(EngineRun.id),
                             select(func.count()).select_from(Verdict).where(Verdict.status == "approved").scalar_subquery())


def cached_panels(db: Session, names, days: int | None = 30, start: str | None = None, end: str | None = None,
                  topic: str | None = None, platform: str | None = None, fresh: bool = False) -> dict:
    """اللوحات المطلوبة من الذاكرة القصيرة إن لم تتغير البيانات، وإلا تُحسب. الفترة تُحسب مرة لكل نتيجة محفوظة."""
    from marsad.analytics import cache

    span = ("range", start, end) if start else ("days", int(days or 30))
    ver = data_version(db)
    out: dict = {"panels": {}, "computed_at": None, "cached": True}
    for name in names:
        def compute(name=name):
            s, e = period(days, start, end)
            return {"start": s, "end": e, "data": panel(db, name, s, e, topic, platform)}
        val, at, hit = cache.get(db, ("stats", name, span, topic, platform, ver), compute, fresh=fresh)
        out["panels"][name] = val["data"]
        out.setdefault("start", val["start"])
        out.setdefault("end", val["end"])
        out["computed_at"] = min(out["computed_at"] or at, at)
        out["cached"] = out["cached"] and hit
    return out


def all_dashboards(db: Session, start: datetime, end: datetime, topic: str | None, platform: str | None,
                   with_team: bool) -> dict:
    out = {"period": {"start": start.isoformat(), "end": end.isoformat()},
           "verification": verification(db, start, end, topic, platform),
           "spread": spread_overview(db, start, end, topic, platform),
           "geography": geography(db, start, end),
           "sources": sources(db, start, end),
           "impact": impact(db, start, end)}
    if with_team:
        out["team"] = team(db, start, end)
    return out
