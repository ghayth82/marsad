"""المصادر والجهات (الشاشة 2) والرصد المباشر والبحث (الشاشة 3)."""

from __future__ import annotations

import logging
import threading
import gzip
import json
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad import search as search_mod
from marsad.api.deps import require
from marsad.audit import record
from marsad.core.paths import data_file
from marsad.db import get_db, utcnow
from marsad.models import User
from marsad.models.monitoring import Item, ItemVersion, Outlet, Source
from marsad.monitor import service as mon
from marsad.monitor import source_import
from marsad.monitor.discover import (canonical_url, discover, explain_error, guess_kind, host_of, normalize_url,
                                     outlet_kind_for, outlet_name_from_host)
from marsad.monitor.readers import social_kind
from marsad.monitor.fetch import FetchError
from marsad.text import clean_input

router = APIRouter(prefix="/api", tags=["sources"])
view_sources = require("sources.view")
manage_sources = require("sources.manage")
view_items = require("monitor.view")
SEED = Path(__file__).resolve().parents[1] / "monitor" / "seed_sources.json"
KINDS_AR = {"rss": "خلاصة الأخبار", "sitemap": "خريطة الموقع", "page": "متابعة صفحة الموقع", "telegram": "قناة تيليغرام",
            "youtube": "قناة يوتيوب", "gdelt": "أخبار العالم (GDELT)", "social": "منصة تواصل", "manual": "يدوي"}


def _dt(d):
    return d.isoformat() if d else None


log = logging.getLogger(__name__)
_CHECKING: set[int] = set()  # مصادر يجري فحصها الآن في هذه العملية
_CHECK_LOCK = threading.Lock()


def source_out(s: Source) -> dict:
    silent = bool(s.status == "ok" and s.last_item_at and
                  utcnow() - s.last_item_at > timedelta(minutes=max(24 * 60, s.check_minutes * 40)))
    return {"id": s.id, "outlet_id": s.outlet_id, "url": s.url, "kind": s.kind, "kind_ar": KINDS_AR.get(s.kind, s.kind),
            "read_url": s.read_url, "title": s.title, "tags": s.tags, "check_minutes": s.check_minutes,
            "active": s.active, "status": s.status, "last_checked_at": _dt(s.last_checked_at),
            "last_ok_at": _dt(s.last_ok_at), "last_item_at": _dt(s.last_item_at), "last_error": s.last_error,
            "consecutive_errors": s.consecutive_errors, "silent": silent, "checking": s.id in _CHECKING}


def outlet_out(db: Session, o: Outlet, items: int | None = None) -> dict:
    n = items if items is not None else db.scalar(select(func.count(Item.id)).where(Item.outlet_id == o.id))
    from marsad.org import officials

    return {"id": o.id, "name": o.name, "kind": o.kind, "country": o.country, "website": o.website,
            "logo_url": o.logo_url, "tags": o.tags, "items": n, "sources": [source_out(s) for s in o.sources],
            "official_status": officials.status(db, o)}


def _pub_src(i: Item) -> str:
    from marsad.monitor.pubtime import SOURCE_AR

    if not i.published_at:
        return ""
    k = (i.meta or {}).get("published_source") or ("sitemap_date" if mon.published_date_only(i) else "")
    return SOURCE_AR.get(k, "")


def _pub_tz(i: Item) -> dict:
    """«21:45 بتوقيت مصر»: منطقة بلد الجهة لعرض وقت النشر كما يراه قارئ الموقع."""
    from marsad.monitor.pubtime import tz_info

    o = i.source.outlet if i.source else None
    t = tz_info(o.country if o else "")
    return {"published_tz": t["tz"], "published_tz_label": t["tz_label"], "published_tz_assumed": t["tz_assumed"]}


def item_out(i: Item, full: bool = False) -> dict:
    d = {"id": i.id, "url": i.url, "title": i.title, "excerpt": i.text[:280], "source_id": i.source_id,
         "outlet_id": i.outlet_id, "source_title": i.source.title, "source_kind": i.source.kind,
         "published_at": _dt(i.published_at), "captured_at": _dt(i.captured_at), "status": i.status,
         "version": i.version, "media": i.media, "author": i.author, "story_id": i.story_id,
         "published_date_only": mon.published_date_only(i), "published_source": _pub_src(i),
         **_pub_tz(i)}
    if full:
        d["text"] = i.text
        d["meta"] = i.meta
        d["versions"] = [{"version": v.version, "change": v.change, "title": v.title, "captured_at": _dt(v.captured_at),
                          "archived": bool(v.archive_path), "archive_sha256": v.archive_sha256} for v in i.versions]
    return d


# ---------- الجهات ----------

@router.get("/outlets")
def outlets(response: Response, limit: int | None = None, offset: int = 0, fields: str = "full", q: str = "", ids: str = "",
            envelope: bool = False, _: User = Depends(view_sources), db: Session = Depends(get_db)):
    """الجهات بالاسم. دون limit: كلها (كما كانت). limit/offset للصفحات (العدد الكلي في X-Total-Count)،
    وfields=summary للأسماء فقط دون المصادر وعدد الأخبار (للقوائم المنسدلة). استعلامان فقط مهما كثرت الجهات.
    ids=1,2 لجهات بعينها (تحديث ما يُفحص الآن دون إعادة القائمة كلها)؛ envelope=1 يعيد {"total", "outlets"}."""
    from sqlalchemy.orm import selectinload

    stmt = select(Outlet).order_by(Outlet.name, Outlet.id)
    if q.strip():
        # الاسم أو الموقع أو رابط أحد مصادره أو عنوانه أو الوسم (ما تصفّي به صفحة «المصادر» حين لا تُحمَّل كل الجهات)
        from sqlalchemy import String, cast, or_

        t = clean_input(q)[:100]
        src = select(Source.id).where(Source.outlet_id == Outlet.id,
                                      or_(Source.url.icontains(t, autoescape=True), Source.title.icontains(t, autoescape=True)))
        stmt = stmt.where(or_(Outlet.name.icontains(t, autoescape=True), Outlet.website.icontains(t, autoescape=True),
                              cast(Outlet.tags, String).icontains(t, autoescape=True),
                              cast(Outlet.tags, String).icontains(json.dumps(t)[1:-1], autoescape=True),  # الوسم العربي مخزّن بـ \\u
                              src.exists()))
    if ids.strip():
        try:
            stmt = stmt.where(Outlet.id.in_([int(x) for x in ids.split(",") if x.strip()][:1000]))
        except ValueError:
            raise HTTPException(422, "قائمة غير صحيحة") from None
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    response.headers["X-Total-Count"] = str(total)
    if limit is not None:
        stmt = stmt.limit(max(1, min(limit, 1000))).offset(max(0, offset))
    if fields == "summary":
        out = [{"id": o.id, "name": o.name, "kind": o.kind, "country": o.country, "website": o.website}
               for o in db.scalars(stmt)]
    else:
        rows = list(db.scalars(stmt.options(selectinload(Outlet.sources))))
        oids = [o.id for o in rows]
        counts = dict(db.execute(select(Item.outlet_id, func.count(Item.id)).where(Item.outlet_id.in_(oids))
                                 .group_by(Item.outlet_id)).all()) if oids else {}
        out = [outlet_out(db, o, counts.get(o.id, 0)) for o in rows]
    return {"total": total, "outlets": out} if envelope else out


OUTLET_KINDS = ("news", "official", "party", "public_figure", "institution", "factcheck", "channel", "suspect", "other")


class OutletIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: str = "news"
    country: str = Field("", max_length=80)
    website: str = Field("", max_length=2000)
    tags: list[str] = []
    confirm_lookalike: bool = False  # «أضِفها رغم الشبه»: موقع يشبه موقعًا معروفًا وليس هو (K2)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = clean_input(v)
        if not v:
            raise ValueError("اكتب اسم الجهة")
        return v

    @field_validator("kind")
    @classmethod
    def _kind(cls, v: str) -> str:
        if v not in OUTLET_KINDS:
            raise ValueError("نوع الجهة غير معروف")
        return v

    @field_validator("country")
    @classmethod
    def _country(cls, v: str) -> str:
        return clean_input(v)

    @field_validator("website")
    @classmethod
    def _website(cls, v: str) -> str:
        v = clean_input(v)
        if not v:
            return ""
        if "://" in v and not v.lower().startswith(("http://", "https://")):
            raise ValueError("موقع الجهة يبدأ بـ http أو https")
        try:
            return normalize_url(v)
        except ValueError:
            raise ValueError("رابط موقع الجهة غير صحيح") from None

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        return [t for t in (clean_input(x)[:60] for x in v) if t][:50]


@router.post("/outlets")
def create_outlet(body: OutletIn, actor: User = Depends(manage_sources), db: Session = Depends(get_db)):
    from marsad.org import officials

    look = [] if body.confirm_lookalike else officials.lookalike_warning(db, body.website)
    if look:
        return _lookalike(look)
    o = Outlet(**body.model_dump(exclude={"confirm_lookalike"}))
    db.add(o)
    db.flush()
    record(db, actor, "outlet.create", "outlet", str(o.id), None, {"name": o.name})
    st = officials.on_set(db, actor, o, None, confirm_lookalike=True)  # الجهة الرسمية: موثّقة أو «بانتظار التوثيق»
    db.commit()
    return {**outlet_out(db, o), **({"official_status": st} if st else {})}


def _aware(t):
    from datetime import timezone

    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _lookalike(look: list[dict]) -> JSONResponse:
    """409 مع الشبه: الواجهة تعرضه وتطلب التأكيد (confirm_lookalike)."""
    return JSONResponse({"detail": "موقع هذه الجهة " + "؛ ".join(x["why"] for x in look[:2])
                                   + ". تأكد أنه الموقع الصحيح قبل إضافته، أو اختر نوع «نراقبه (مشبوه)».",
                         "lookalikes": look[:5], "confirm_field": "confirm_lookalike"}, status_code=409)


@router.put("/outlets/{oid}")
def update_outlet(oid: int, body: OutletIn, actor: User = Depends(manage_sources), db: Session = Depends(get_db)):
    from marsad.org import officials

    o = db.get(Outlet, oid) or _404()
    old_country, old_kind, old_site = o.country, o.kind, o.website
    if body.website != old_site and not body.confirm_lookalike:
        look = officials.lookalike_warning(db, body.website)
        if look:
            return _lookalike(look)
    for k, v in body.model_dump(exclude={"confirm_lookalike"}).items():
        setattr(o, k, v)
    record(db, actor, "outlet.update", "outlet", str(oid), {"country": old_country}, body.model_dump(exclude={"confirm_lookalike"}))
    if o.kind != old_kind or o.website != old_site:
        officials.on_set(db, actor, o, old_kind if o.website == old_site else None, confirm_lookalike=True)
    db.commit()
    if old_country != o.country:  # التوقيت تغيّر: تُعاد قراءة الأوقات الظاهرة في صفحات الجهة من الأرشيف
        from marsad.monitor.pubtime import refresh_from_archive

        refresh_from_archive(db, outlet_id=oid, recheck_text=True)
    return outlet_out(db, o)


@router.post("/outlets/{oid}/verify-official")
def verify_official(oid: int, actor: User = Depends(require("verdicts.approve")), db: Session = Depends(get_db)):
    """«وثّق الجهة»: محرّر يؤكد أن الجهة الرسمية وموقعها صحيحان، فتصير مصدرًا أوليًا وموقعًا موثّقًا (K2)."""
    from marsad.org import officials

    o = db.get(Outlet, oid) or _404()
    try:
        officials.verify(db, actor, o)
    except officials.OfficialError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return outlet_out(db, o)


def _404():
    raise HTTPException(404, "غير موجود")


# ---------- المصادر ----------

class UrlIn(BaseModel):
    url: str


def human_error(e: Exception, url: str = "") -> JSONResponse:
    """422 برسالة مفهومة في detail (تقرؤها كل الواجهات)، والنص التقني وإمكان «أضِفه رغم ذلك» حقولًا إضافية."""
    x = explain_error(e)
    guess = guess_kind(url) if url and x["can_force"] else {}
    return JSONResponse({"detail": x["message"], "code": x["code"], "details": x["details"], "can_force": x["can_force"],
                         "url": url, "kind_guess": guess.get("kind", "")}, status_code=422)


@router.post("/sources/discover")
def discover_source(body: UrlIn, _: User = Depends(manage_sources), db: Session = Depends(get_db)):
    try:
        out = discover(body.url)
    except (ValueError, FetchError) as e:
        try:
            url = normalize_url(body.url)
        except ValueError:
            url = ""
        return human_error(e, url)
    dup = duplicate_of(db, out.get("url") or body.url)
    if dup is None and out.get("url") != body.url:
        try:
            dup = duplicate_of(db, normalize_url(body.url))
        except ValueError:
            dup = None
    if dup is not None:  # تنبيه عند «افحص الرابط» لا بعد «أضف»: المصدر موجود، وهذا رابطه
        out["duplicate"] = {"source_id": dup.id, "outlet_id": dup.outlet_id, "title": dup.title or dup.url,
                            "outlet": dup.outlet.name if dup.outlet else ""}
    # صفحات المنصات المكتشفة المضافة مصادرَ من قبل: «مضاف من قبل» ولا تُعلَّم تلقائيًا
    for so in out.get("social") or []:
        try:
            so["existing"] = duplicate_of(db, so["url"]) is not None or duplicate_of(db, normalize_url(so["url"])) is not None
        except ValueError:
            so["existing"] = False
    return out


class SourceIn(BaseModel):
    url: str
    outlet_id: int | None = None
    outlet_name: str | None = None
    outlet_kind: str = "news"
    country: str = ""
    kind: str | None = None
    read_url: str | None = None
    title: str | None = None
    check_minutes: int = Field(15, ge=5, le=1440)
    tags: list[str] = []
    meta: dict = {}
    also: list[str] = []  # روابط المنصات المكتشفة لإضافتها لنفس الجهة
    confirm_lookalike: bool = False  # موقع يشبه موقعًا معروفًا وليس هو: يُضاف بعد التأكيد (K2)


SHARED_HOSTS = {"t.me", "x.com", "youtube.com", "youtu.be", "facebook.com", "instagram.com", "tiktok.com", "fb.com"}


def existing_canonicals(db: Session) -> dict[str, int]:
    """الصيغة الموحّدة لكل رابط مصدر محفوظ ← رقمه (لكشف التكرار: www. و/ الأخيرة ومتغيرات التتبع لا تصنع مصدرًا جديدًا)."""
    return {canonical_url(u): i for i, u in db.execute(select(Source.id, Source.url))}


def duplicate_of(db: Session, url: str) -> Source | None:
    sid = existing_canonicals(db).get(canonical_url(url))
    return db.get(Source, sid) if sid else None


_HOST_KINDS = ("rss", "sitemap", "page")


def _own_host(url: str) -> str:
    """نطاق الموقع إن كان موقعًا خاصًا بجهة (لا منصة مشتركة ولا GDELT ولا حساب تواصل)، وإلا ""."""
    h = host_of(url)
    if not h or h in SHARED_HOSTS or h.startswith("gdelt") or social_kind(url):
        return ""
    return h


class SourceIndex:
    """فهرس يُبنى مرة واحدة لكل عملية استيراد: الروابط الموحّدة، ونطاق كل جهة، وأسماء الجهات.
    يُحدَّث مع كل مصدر يُضاف، فلا تُقرأ جداول المصادر والجهات كلها عند كل سطر."""

    def __init__(self, db: Session):
        self.db = db
        self.canon: dict[str, int] = existing_canonicals(db)
        self.by_site: dict[str, int] = {}  # نطاق موقع الجهة ← رقمها
        self.by_source: dict[str, int] = {}  # نطاق مصدر (خلاصة، خريطة، صفحة) ← رقم جهته
        self.names: dict[str, int] = {}
        for oid, name, website in db.execute(select(Outlet.id, Outlet.name, Outlet.website).order_by(Outlet.id)):
            self.names.setdefault(name, oid)
            if website:
                self.by_site.setdefault(host_of(website), oid)
        for oid, url in db.execute(select(Source.outlet_id, Source.url).where(Source.kind.in_(_HOST_KINDS)).order_by(Source.id)):
            self.by_source.setdefault(host_of(url), oid)

    def duplicate(self, url: str) -> bool:
        return canonical_url(url) in self.canon

    def outlet_for_host(self, url: str) -> Outlet | None:
        h = _own_host(url)
        oid = (self.by_site.get(h) or self.by_source.get(h)) if h else None
        return self.db.get(Outlet, oid) if oid else None

    def outlet_named(self, name: str, website: str, logo: str, kind: str) -> Outlet:
        oid = self.names.get(name)
        if oid is not None and (o := self.db.get(Outlet, oid)) is not None:
            return o
        o = mon.find_or_create_outlet(self.db, name, website=website, logo=logo, kind=kind)
        self.names[name] = o.id
        if o.website:
            self.by_site.setdefault(host_of(o.website), o.id)
        return o

    def added(self, s: Source) -> None:
        self.canon[canonical_url(s.url)] = s.id
        if s.kind in _HOST_KINDS:
            self.by_source.setdefault(host_of(s.url), s.outlet_id)


def outlet_for_host(db: Session, url: str) -> Outlet | None:
    """جهة موجودة للموقع نفسه (قسم آخر أو خلاصة أخرى من النطاق نفسه). لا يُطبَّق على المنصات المشتركة."""
    return SourceIndex(db).outlet_for_host(url) if _own_host(url) else None


def _add_source(db: Session, actor: User, body: SourceIn, idx: SourceIndex | None = None) -> Source:
    url = normalize_url(body.url)
    found = body.kind is None
    idx = idx or SourceIndex(db)
    if idx.duplicate(url):
        raise HTTPException(409, "هذا المصدر مضاف مسبقًا")
    info = discover(url) if found else {"url": url, "kind": body.kind, "read_url": body.read_url or url,
                                        "title": body.title or body.outlet_name or outlet_name_from_host(url),
                                        "outlet_name": body.outlet_name or outlet_name_from_host(url),
                                        "logo_url": "", "meta": body.meta}
    if idx.duplicate(info["url"]):
        raise HTTPException(409, "هذا المصدر مضاف مسبقًا")
    same_host = None if body.outlet_id or body.outlet_name else idx.outlet_for_host(info["url"])
    from marsad.org import officials

    if not body.outlet_id and same_host is None and not body.confirm_lookalike and info["kind"] not in ("telegram", "youtube", "social", "gdelt"):
        look = officials.lookalike_warning(db, info["url"])
        if look:
            raise officials.OfficialError("هذا الموقع " + "؛ ".join(x["why"] for x in look[:2])
                                          + ". تأكد أنه الموقع الصحيح قبل رصده، أو اختر نوع «نراقبه (مشبوه)».", look)
    if body.outlet_id:
        outlet = db.get(Outlet, body.outlet_id) or _404()
    elif same_host is not None:
        outlet = same_host
    else:
        before_ids = set(idx.names.values())
        outlet = idx.outlet_named(clean_input(body.outlet_name or info["outlet_name"]) or outlet_name_from_host(info["url"]),
                                  website=info["url"] if info["kind"] not in ("telegram", "youtube", "social") else "",
                                  logo=info.get("logo_url", ""), kind=outlet_kind_for(info["url"], body.outlet_kind))
        if body.country and not outlet.country:
            outlet.country = body.country
        outlet.tags = sorted(set(outlet.tags or []) | set(body.tags))
        if outlet.kind in officials.OFFICIAL_KINDS and outlet.id and outlet.id not in before_ids \
                and (outlet.created_at is None or (utcnow() - _aware(outlet.created_at)).total_seconds() < 60):
            officials.on_set(db, actor, outlet, None, confirm_lookalike=True)  # جهة رسمية جديدة: موثّقة أو «بانتظار التوثيق»
    s = Source(outlet_id=outlet.id, url=info["url"], kind=info["kind"], read_url=info["read_url"],
               title=body.title or info["title"], check_minutes=body.check_minutes, tags=body.tags,
               meta={**info.get("meta", {}), **body.meta}, status="paused" if info["kind"] == "social" else "new")
    db.add(s)
    db.flush()
    record(db, actor, "source.create", "source", str(s.id), None, {"url": s.url, "kind": s.kind, "outlet": outlet.name})
    idx.added(s)
    return s


@router.post("/sources")
def create_source(body: SourceIn, bg: BackgroundTasks, actor: User = Depends(manage_sources), db: Session = Depends(get_db)):
    from marsad.org import officials

    try:
        s = _add_source(db, actor, body)
        extra, skipped = [], []
        for u in body.also:  # فشل صفحة واحدة لا يوقف إضافة الجهة ولا بقية صفحاتها
            try:
                with db.begin_nested():
                    extra.append(_add_source(db, actor, SourceIn(url=u, outlet_id=s.outlet_id, check_minutes=body.check_minutes,
                                                                 tags=body.tags)))
            except HTTPException as e:
                skipped.append({"url": u, "reason": str(e.detail)})
            except (ValueError, FetchError) as e:
                skipped.append({"url": u, "reason": str(e)})
    except officials.OfficialError as e:
        db.rollback()
        return JSONResponse({"detail": str(e), "lookalikes": e.lookalikes[:5], "confirm_field": "confirm_lookalike"}, status_code=409)
    except (ValueError, FetchError) as e:
        db.rollback()
        try:
            url = normalize_url(body.url)
        except ValueError:
            url = ""
        return human_error(e, url)
    db.commit()
    for x in [s, *extra]:
        bg.add_task(check_now_bg, x.id)  # يبدأ الرصد فورًا
    return {"source": source_out(s), "also": [source_out(x) for x in extra], "skipped": skipped}


class ForceIn(BaseModel):
    url: str
    outlet_name: str | None = None
    country: str = ""
    tags: list[str] = []


@router.post("/sources/force")
def force_source(body: ForceIn, bg: BackgroundTasks, actor: User = Depends(manage_sources), db: Session = Depends(get_db)):
    """«أضِفه رغم ذلك»: يُحفظ المصدر دون فحص بنوع مخمَّن، ويكتشف الرصد طريقة قراءته حين يصل إلى الموقع."""
    try:
        url = normalize_url(body.url)
    except ValueError as e:
        return human_error(e)
    g = guess_kind(url)
    kind = g["kind"] if g["kind"] in ("rss", "sitemap", "page", "gdelt") else "page"
    s = _add_source(db, actor, SourceIn(url=url, kind=kind, read_url=url, title=body.outlet_name or outlet_name_from_host(url),
                                        outlet_name=body.outlet_name or outlet_name_from_host(url), country=body.country, tags=body.tags,
                                        meta={"auto_discover": True, "unchecked": True}))
    db.commit()
    bg.add_task(check_now_bg, s.id)
    return {"source": source_out(s)}


def _claim(source_id: int) -> bool:
    with _CHECK_LOCK:
        if source_id in _CHECKING:
            return False
        _CHECKING.add(source_id)
        return True


def check_now_bg(source_id: int, claimed: bool = False) -> None:
    """فحص في الخلفية: يحفظ الحالة والمواد تباعًا فتظهر في الواجهة أثناء الفحص."""
    from marsad.db import get_db as _g

    if not claimed and not _claim(source_id):
        return  # فحص آخر لهذا المصدر جارٍ
    db = next(_g())
    try:
        s = db.get(Source, source_id)
        if s:
            mon.check_source(db, s, commit_every=5)
            db.commit()
            # «افحص الآن» يعيد فحص أحدث أخبار المصدر نفسه أيضًا (آخر 48 ساعة، 20 خبرًا)، فيظهر «عُدّل» الآن
            # لا بعد ساعتين حين يمر الفحص الدوري في الخلفية
            from datetime import timedelta

            from marsad.db import utcnow
            from marsad.models.monitoring import Item

            recent = db.scalars(select(Item).where(Item.source_id == s.id, Item.captured_at >= utcnow() - timedelta(hours=48),
                                                   Item.captured_at < utcnow() - timedelta(minutes=2),
                                                   Item.status != "deleted").order_by(Item.captured_at.desc()).limit(20)).all()
            for it in recent:
                try:
                    mon.recheck_item(db, it)
                    db.commit()
                except Exception:  # noqa: BLE001 — خبر تعذّر فحصه لا يوقف البقية
                    db.rollback()
    except Exception:
        db.rollback()
        log.exception("فشل فحص المصدر %s", source_id)
    finally:
        _CHECKING.discard(source_id)
        db.close()


class SourceUpdate(BaseModel):
    title: str | None = None
    check_minutes: int | None = Field(None, ge=5, le=1440)
    tags: list[str] | None = None
    active: bool | None = None
    outlet_id: int | None = None
    read_url: str | None = None


@router.put("/sources/{sid}")
def update_source(sid: int, body: SourceUpdate, actor: User = Depends(manage_sources), db: Session = Depends(get_db)):
    s = db.get(Source, sid) or _404()
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(s, k, v)
    if body.active is True and s.status == "error":
        s.status, s.consecutive_errors = "new", 0
    record(db, actor, "source.update", "source", str(sid), None, changes)
    db.commit()
    return source_out(s)


@router.delete("/sources/{sid}")
def delete_source(sid: int, actor: User = Depends(manage_sources), db: Session = Depends(get_db)):
    """إيقاف الرصد فقط: المواد المرصودة لا تُحذف أبدًا (مبدأ الأرشيف)."""
    s = db.get(Source, sid) or _404()
    s.active = False
    s.status = "paused"
    record(db, actor, "source.pause", "source", str(sid))
    db.commit()
    return source_out(s)


@router.post("/sources/{sid}/check")
def check_now(sid: int, bg: BackgroundTasks, wait: bool = False, actor: User = Depends(manage_sources),
              db: Session = Depends(get_db)):
    """يبدأ الفحص في الخلفية ويعود فورًا (قد يستغرق فحص موقع كامل دقائق). wait=true للفحص المتزامن."""
    s = db.get(Source, sid) or _404()
    if wait:
        r = mon.check_source(db, s)
        db.commit()
        return {**r, "started": False, "source": source_out(s)}
    if not _claim(sid):
        return {"started": False, "already": True, "source": source_out(s)}
    db.commit()
    bg.add_task(check_now_bg, sid, True)
    return {"started": True, "already": False, "source": source_out(s)}


@router.get("/sources/export")
def export_sources(_: User = Depends(require("sources.view", "data.export")), db: Session = Depends(get_db)):
    """قائمة المصادر بالأعمدة التي يقرؤها الاستيراد (للنقل إلى جهاز آخر). الجدول العربي: /api/export/sources."""
    from marsad.core import exports

    keys = ["outlet", "outlet_kind", "country", "url", "kind", "read_url", "title", "check_minutes", "tags", "active"]
    rows = [dict(zip(keys, [s.outlet.name, s.outlet.kind, s.outlet.country, s.url, s.kind, s.read_url, s.title,
                            s.check_minutes, "|".join(s.tags), int(s.active)]))
            for s in db.scalars(select(Source).order_by(Source.outlet_id, Source.id))]
    return exports.respond(exports.Table("المصادر", [(k, k) for k in keys], rows), "csv", exports.context(db),
                           key="monitor", label="نقل", title="المصادر للاستيراد")


class ImportIn(BaseModel):
    csv: str | None = None
    rows: list[dict] | None = None
    discover: bool = False  # True: يفحص كل رابط ليكتشف نوعه (أبطأ)


def _records_from_text(text: str) -> list[dict]:
    table, _ = source_import.read_text_table(text)
    recs, _ = source_import.to_records(table)
    return recs


def _minutes(v) -> int:
    try:
        return min(1440, max(5, int(float(str(v)))))
    except (TypeError, ValueError):
        return 15


def _import_rows(db: Session, actor: User, rows: list[dict], do_discover: bool = False) -> dict:
    """يضيف السجلات واحدًا واحدًا. لكل سطر نتيجته: أُضيف، أو موجود، أو لم يُضف وسببه."""
    added, skipped, errors, results = [], 0, [], []
    idx = SourceIndex(db)
    for n, r in enumerate(rows, start=1):
        line = r.get("line", n)
        url = str(r.get("url") or "").strip()
        if not url:
            if r.get("outlet") or r.get("name"):
                errors.append({"url": "", "line": line, "error": "لا رابط في هذا السطر"})
                results.append({"line": line, "url": "", "status": "error", "reason": "لا رابط في هذا السطر"})
            continue
        try:
            norm = normalize_url(url)
            if idx.duplicate(norm):
                skipped += 1
                results.append({"line": line, "url": norm, "status": "duplicate", "reason": "مضاف مسبقًا"})
                continue
            given = source_import.kind_value(str(r.get("kind") or "")) or (r.get("kind") if r.get("kind") in KINDS_AR else None)
            guessed = guess_kind(norm)["kind"]
            kind = None if do_discover else (given or ("gdelt" if norm.startswith("gdelt:") else
                                                       guessed if guessed in ("rss", "sitemap", "page") else "page"))
            if kind in ("telegram", "youtube", "social") and not do_discover:
                kind = None  # القنوات والمنصات تُكتشف من الرابط نفسه دون زيارة الموقع
            meta = {"query": norm[6:]} if norm.startswith("gdelt:") else {}
            if kind == "page" and not r.get("read_url") and (not given or r.get("kind_given") is False):
                meta["auto_discover"] = True  # يُصحَّح النوع عند أول فحص (خلاصة RSS قبل الصفحة، كما في لصق رابط واحد)
            read = r.get("read_url") or None
            if kind == "gdelt":
                from marsad.monitor.readers import gdelt_url

                read = gdelt_url(norm[6:])
            with db.begin_nested():
                s = _add_source(db, actor, SourceIn(
                    url=norm, outlet_name=r.get("outlet") or r.get("name") or None,
                    outlet_kind=r.get("outlet_kind") or r.get("kind_outlet") or "news",
                    country=r.get("country", "") or "", kind=kind, read_url=read, title=r.get("title") or r.get("name"),
                    check_minutes=_minutes(r.get("check_minutes")), tags=source_import.tags_value(r.get("tags")), meta=meta,
                    confirm_lookalike=True), idx)  # الاستيراد لا يتوقف؛ الجهة الرسمية الشبيهة تُحفظ «بانتظار التوثيق»
            added.append(s.id)
            results.append({"line": line, "url": norm, "status": "added", "reason": "", "source_id": s.id})
        except HTTPException as e:
            if e.status_code == 409:
                skipped += 1
                results.append({"line": line, "url": url, "status": "duplicate", "reason": "مضاف مسبقًا"})
                continue
            errors.append({"url": url, "line": line, "error": str(e.detail)})
            results.append({"line": line, "url": url, "status": "error", "reason": str(e.detail)})
        except (ValueError, FetchError) as e:
            msg = explain_error(e)["message"]
            errors.append({"url": url, "line": line, "error": msg})
            results.append({"line": line, "url": url, "status": "error", "reason": msg})
    return {"added": len(added), "skipped": skipped, "errors": errors, "results": results, "ids": added}


@router.post("/sources/import")
def import_sources(body: ImportIn, bg: BackgroundTasks, background: bool = False, actor: User = Depends(manage_sources),
                   db: Session = Depends(get_db)):
    if body.rows is not None:
        rows = body.rows
    else:
        try:
            rows = _records_from_text(body.csv or "")
        except source_import.ImportProblem as e:
            raise HTTPException(422, str(e)) from None
    if background and len(rows) > IMPORT_INLINE:  # قائمة طويلة من الواجهة: في الخلفية مع نسبة التقدّم
        return _import_job(actor, rows, body.discover)
    out = _import_rows(db, actor, rows, body.discover)
    _discover_soon(bg, out.pop("ids"))
    db.commit()
    return out


def _import_job(actor: User, recs: list, discover: bool = False) -> dict:
    from marsad.core import jobs

    def run(jdb, progress, *_a) -> dict:
        u = jdb.get(User, actor.id)
        total = {"added": 0, "skipped": 0, "errors": [], "results": [], "ids": []}
        for k in range(0, len(recs), 100):  # دفعات: التقدّم يظهر، وما أُضيف يُحفظ أولًا بأول
            part = _import_rows(jdb, u, recs[k:k + 100], discover)
            jdb.commit()
            for key in ("added", "skipped"):
                total[key] += part[key]
            for key in ("errors", "results", "ids"):
                total[key] += part[key]
            progress(min(k + 100, len(recs)), len(recs))
        ids = total.pop("ids")
        for sid in ids[:DISCOVER_NOW]:
            if _claim(sid):
                check_now_bg(sid, claimed=True)
        total["errors"] = total["errors"][:500]
        total["results"] = [r for r in total["results"] if r["status"] == "error"][:500]
        return total

    return jobs.start("sources.import", actor.id, run, title="استيراد قائمة المصادر")


DISCOVER_NOW = 30  # أول ثلاثين مصدرًا تُكتشف طريقة قراءتها فورًا في الخلفية، والباقي في دورة الرصد التالية


def _discover_soon(bg: BackgroundTasks, ids: list[int]) -> None:
    """بعد الاستيراد: يكتشف طريقة قراءة كل مصدر جديد (RSS أو خريطة الموقع أو الصفحة) ويفحصه في الخلفية،
    فتظهر حالته («جارٍ الفحص» ثم «يعمل» بنوعه الصحيح) دون انتظار دورة الرصد."""
    if not ids:
        return

    def run(batch: list[int]) -> None:
        for sid in batch:
            if _claim(sid):
                check_now_bg(sid, claimed=True)

    bg.add_task(run, ids[:DISCOVER_NOW])


IMPORT_MAX = 5 * 1024 * 1024


def _upload_records(file: UploadFile | None, text: str) -> tuple[list[dict], dict]:
    try:
        if file is not None:
            file.file.seek(0, 2)
            too_big = file.file.tell() > IMPORT_MAX
            file.file.seek(0)
            raw = b"" if too_big else file.file.read(IMPORT_MAX + 1)
            if too_big or len(raw) > IMPORT_MAX:
                raise source_import.ImportProblem("الملف أكبر من 5 ميغابايت. قسّم القائمة إلى ملفات أصغر.")
            table, info = source_import.read_table(raw, file.filename or "")
        elif text.strip():
            table, info = source_import.read_text_table(text)
        else:
            raise source_import.ImportProblem("اختر ملفًا أو الصق قائمة الروابط.")
        recs, cols = source_import.to_records(table)
    except source_import.ImportProblem as e:
        raise HTTPException(422, str(e)) from None
    return recs, {**info, **cols}


@router.post("/sources/import/preview")
def import_preview(file: UploadFile | None = File(None), text: str = Form(""), _: User = Depends(manage_sources),
                         db: Session = Depends(get_db)):
    """معاينة قبل الإضافة: ما فهمناه من كل سطر (الجهة، الرابط، النوع، مكرر؟، الخطأ)، ولا يُحفظ شيء."""
    recs, info = _upload_records(file, text)
    rows = source_import.preview(recs, set(existing_canonicals(db)))
    return {"rows": rows, "info": info, "total": len(rows),
            "new": sum(1 for r in rows if not r["error"] and not r["duplicate"]),
            "duplicates": sum(1 for r in rows if r["duplicate"]), "errors": sum(1 for r in rows if r["error"])}


@router.post("/sources/import/file")
def import_file(bg: BackgroundTasks, file: UploadFile | None = File(None), text: str = Form(""), background: bool = False,
                      actor: User = Depends(manage_sources), db: Session = Depends(get_db)):
    recs, _ = _upload_records(file, text)
    if not background or len(recs) <= IMPORT_INLINE:
        out = _import_rows(db, actor, recs)
        _discover_soon(bg, out.pop("ids"))
        db.commit()
        return out
    return _import_job(actor, recs)


IMPORT_INLINE = 300  # قائمة أطول تُستورد في الخلفية مع نسبة التقدّم (حين تطلب الواجهة ?background=1)


@router.post("/sources/seed")
def seed(bg: BackgroundTasks, actor: User = Depends(manage_sources), db: Session = Depends(get_db)):
    """يضيف قائمة الخمسين مصدرًا المقترحة (أردنية وعربية ودولية ومنصات تحقق وGDELT). تُعدَّل بعدها كما تشاء."""
    rows = json.loads(SEED.read_text(encoding="utf-8"))
    for r in rows:
        r["outlet"], r["outlet_kind"] = r["name"], r["kind"]
        r["kind"] = "gdelt" if r["url"].startswith("gdelt:") else "page"  # يُصحَّح النوع عند أول فحص
        r["auto_discover"] = True
    out = import_sources(ImportIn(rows=rows), BackgroundTasks(), actor=actor, db=db)  # الخمسون تُفحص في دورة الرصد، لا دفعة واحدة الآن
    for s in db.scalars(select(Source).where(Source.kind == "page", Source.status == "new")):
        s.meta = {**(s.meta or {}), "auto_discover": True}
    db.commit()
    return out


# ---------- المواد والبحث ----------

@router.get("/items")
def items(q: str = "", source_id: int | None = None, outlet_id: int | None = None, status: str | None = None,
          date_from: datetime | None = None, date_to: datetime | None = None, story_id: int | None = None,
          limit: int = 50, offset: int = 0, by: str = "published", _: User = Depends(view_items),
          db: Session = Depends(get_db)):
    if status and status not in ("live", "edited", "deleted"):
        raise HTTPException(422, "حالة غير معروفة")
    if by not in search_mod.BY:
        raise HTTPException(422, "الترتيب إما حسب تاريخ النشر أو تاريخ الرصد")
    limit, offset = max(1, min(limit, 200)), max(0, min(offset, 1_000_000))
    rows, total, how = search_mod.search(db, q, source_id=source_id, outlet_id=outlet_id, status=status,
                                         date_from=date_from, date_to=date_to, story_id=story_id,
                                         limit=min(limit, 200), offset=offset, by=by)
    from marsad.text import normalize_ar as _norm

    capped = bool(_norm(q).strip()) and total > search_mod.COUNT_CAP - 1  # Meilisearch يقف عند 1000، والقاعدة تعدّ حتى 1001
    return {"total": min(total, search_mod.COUNT_CAP) if capped else total, "total_capped": capped, "engine": how,
            "by": by, "items": [item_out(i) for i in rows]}


@router.get("/items/{iid}")
def item(iid: int, _: User = Depends(view_items), db: Session = Depends(get_db)):
    i = db.get(Item, iid) or _404()
    out = item_out(i, full=True)
    vs = i.versions
    out["diffs"] = [{"from": a.version, "to": b.version, **mon.diff_versions(a, b)}
                    for a, b in zip(vs, vs[1:]) if b.change in ("edit", "restore")]
    return out


@router.get("/items/{iid}/archive/{version}/download")
def archived_download(iid: int, version: int, _: User = Depends(view_items), db: Session = Depends(get_db)):
    """الصفحة الأصلية كما وصلت، غير مضغوطة، باسمها المحفوظ (‎.html). بصمتها تطابق البصمة المسجّلة."""
    from marsad.core import naming

    v = db.scalar(select(ItemVersion).where(ItemVersion.item_id == iid, ItemVersion.version == version)) or _404()
    if not v.archive_path:
        raise HTTPException(404, "لا توجد نسخة مؤرشفة لهذه النسخة")
    raw = gzip.decompress(data_file(v.archive_path).read_bytes())
    name = Path(v.archive_path).name.removesuffix(".gz")
    if not name.endswith(".html"):
        name += ".html"
    return Response(raw, media_type="application/octet-stream",
                    headers={**naming.attachment(name), "X-Archive-SHA256": v.archive_sha256, "X-Content-Type-Options": "nosniff"})


@router.get("/items/{iid}/archive/{version}")
def archived(iid: int, version: int, _: User = Depends(view_items), db: Session = Depends(get_db)):
    """النسخة المؤرشفة كما وصلت. تُعرض في وضع معزول: لا سكربتات ولا اتصالات من داخلها."""
    v = db.scalar(select(ItemVersion).where(ItemVersion.item_id == iid, ItemVersion.version == version)) or _404()
    if not v.archive_path:
        raise HTTPException(404, "لا توجد نسخة مؤرشفة لهذه النسخة")
    path = data_file(v.archive_path)
    raw = gzip.decompress(path.read_bytes())
    return Response(raw, media_type="text/html; charset=utf-8", headers={
        "Content-Security-Policy": "sandbox; default-src 'none'; img-src data:; style-src 'unsafe-inline'",
        "X-Archive-SHA256": v.archive_sha256})


@router.get("/monitor/status")
def status(_: User = Depends(view_items), db: Session = Depends(get_db)):
    srcs = list(db.scalars(select(Source).where(Source.active.is_(True))))
    since = utcnow() - timedelta(hours=24)
    return {"sources": len(srcs), "ok": sum(s.status == "ok" for s in srcs),
            "error": sum(s.status == "error" for s in srcs), "paused": sum(s.status == "paused" for s in srcs),
            "new": sum(s.status == "new" for s in srcs),
            # «أخبار جديدة»: نُشرت خلال 24 ساعة (أو رُصدت إن لم يُعلن وقت نشرها)، لا كل ما رُصد اليوم من أخبار قديمة
            "items_24h": db.scalar(select(func.count(Item.id)).where(search_mod.item_when() >= since)),
            "captured_24h": db.scalar(select(func.count(Item.id)).where(Item.captured_at >= since)),
            "edited_24h": db.scalar(select(func.count(ItemVersion.id)).where(ItemVersion.change == "edit", ItemVersion.captured_at >= since)),
            "deleted_24h": db.scalar(select(func.count(ItemVersion.id)).where(ItemVersion.change == "delete", ItemVersion.captured_at >= since)),
            "items_total": db.scalar(select(func.count(Item.id)))}
