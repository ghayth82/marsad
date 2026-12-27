"""الرصد: فحص المصادر، حفظ المواد بنصها الكامل ونسخة مؤرشفة، وتتبّع التعديل والحذف.

مبدأ أساسي: لا يُحذف شيء رُصد. التعديل نسخة جديدة، والحذف نسخة بعلامة «محذوف» تبقى معها آخر نسخة مؤرشفة.
"""

from __future__ import annotations

import difflib
import gzip
import hashlib
import logging
from datetime import datetime, timedelta

import trafilatura
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from marsad.db import utcnow
from marsad.models.engines import Notification
from marsad.models.monitoring import Item, ItemVersion, Outlet, Source
from marsad.monitor import fetch, readers
from marsad.text import normalize_ar

log = logging.getLogger("marsad.monitor")
ERRORS_BEFORE_ALERT = 3


def content_hash(title: str, text: str) -> str:
    return hashlib.sha256((" ".join(title.split()) + "\n" + " ".join(text.split())).encode()).hexdigest()


def archive_html(raw: bytes, captured: datetime, outlet: str = "", title: str = "") -> tuple[str, str]:
    """يحفظ الصفحة كما وصلت (مضغوطة) في «الرصد/السنة-الشهر/المصدر» باسم يدل عليها، ويُرجع المسار النسبي وبصمة SHA-256."""
    from marsad.core import naming

    sha = hashlib.sha256(raw).hexdigest()
    src_name = naming.clean(outlet, 40) or "مصدر غير معروف"
    rel, path = naming.place("monitor", f"{captured:%Y-%m}", src_name,
                             name=naming.file_name(src_name, title or "بدون عنوان", sha, captured, ".html.gz"))
    if not path.exists():
        path.write_bytes(gzip.compress(raw))
    return rel, sha


def page_published(html: str, title: str = "", country: str = "") -> datetime | None:
    """وقت النشر بالساعة من صفحة الخبر (البيانات المقروءة آليًا ثم الوقت الظاهر تحت العنوان)، أو None."""
    from marsad.monitor import pubtime

    return pubtime.from_page(html, title, country)[0]


def extract(raw: bytes, url: str, content_type: str = "") -> dict:
    """النص الكامل والعنوان والتاريخ والكاتب والصورة من صفحة الخبر (بترميزها الصحيح، لا UTF-8 مفروضًا)."""
    from marsad.monitor.fetch import decode_bytes

    html = decode_bytes(raw, content_type)[0]
    text = trafilatura.extract(html, url=url, include_comments=False, include_tables=False, favor_precision=True) or ""
    md = trafilatura.extract_metadata(html, default_url=url)
    return {"text": text.strip(), "title": (md.title if md else "") or "", "author": (md.author if md else "") or "",
            "date": readers._dt(md.date) if md and md.date else None,
            "date_has_time": bool(md and md.date and readers.has_time(md.date)),
            "raw_html": html,
            "image": md.image if md and md.image else ""}


def published_date_only(item: Item) -> bool:
    """تاريخ نشر دون ساعة: لا يُعرض كساعة، ولا يُعتمد في «من نشر أولًا».
    يشمل مواد رُصدت قبل هذا الإصلاح من خرائط مواقع (منتصف الليل بتوقيت غرينتش بالضبط)."""
    if (item.meta or {}).get("published_date_only"):
        return True
    p = item.published_at
    return bool(p and item.source and item.source.kind == "sitemap"
                and (p.hour, p.minute, p.second, p.microsecond) == (0, 0, 0, 0) and (p.utcoffset() or timedelta()) == timedelta())


def _version(item: Item, change: str, archive: tuple[str, str] | None, at: datetime) -> ItemVersion:
    v = ItemVersion(version=item.version, change=change, title=item.title, text=item.text,
                    content_hash=item.content_hash, captured_at=at,
                    archive_path=archive[0] if archive else "", archive_sha256=archive[1] if archive else "")
    item.versions.append(v)
    return v


def _analyze(db: Session, item: Item) -> None:
    """تجميع القصة والكيانات والتصريحات. أي عطل هنا لا يوقف الرصد."""
    try:
        from marsad.analysis.core import analyze_item

        db.flush()
        with db.begin_nested():
            analyze_item(db, item)
    except Exception:
        log.warning("analysis failed for item %s", item.id, exc_info=True)


def _index(item: Item) -> None:
    item.norm = normalize_ar(f"{item.title} {item.text}")
    try:
        from marsad import search

        search.index_items([item])
    except Exception:  # محرك البحث غير متاح لا يوقف الرصد؛ يبقى البحث من القاعدة
        log.debug("search index skipped", exc_info=True)


def store_entry(db: Session, src: Source, e: dict, fetch_full: bool = True) -> Item | None:
    """يحفظ مدخلًا جديدًا (أو يتجاهله إن كان مرصودًا). يُرجع المادة الجديدة أو None."""
    if db.scalar(select(Item.id).where(Item.source_id == src.id, Item.url == e["url"])):
        return None
    now = utcnow()
    title, text, author = e.get("title", ""), e.get("text", ""), e.get("author", "")
    published, media, archive, raw_html = e.get("published_at"), list(e.get("media", [])), None, None
    date_only = bool(published and e.get("date_only"))
    # من أين جاء الوقت: المنصة أو الخلاصة تعطيه بالدقيقة؛ خريطة الموقع قد تعطي التاريخ وحده
    pub_src = ("sitemap_date" if date_only else "platform") if published else ""
    if fetch_full and not e.get("full") and src.kind != "gdelt":
        try:
            r = fetch.get(e["url"])
            x = extract(r.content, e["url"], r.headers.get("content-type", ""))
            text = x["text"] or text or e.get("summary", "")
            title = title or x["title"]
            archive = archive_html(r.content, now, src.outlet.name if src.outlet else "", title)
            raw_html = x.get("raw_html")
            author = author or x["author"]
            if not published or date_only:  # الساعة من صفحة الخبر نفسها تتقدم على تاريخ الخريطة
                from marsad.monitor import pubtime

                found, how = pubtime.from_page(x["raw_html"], title or x["title"], src.outlet.country if src.outlet else "", now)
                if found:
                    published, date_only, pub_src = found, False, how
                elif not published and x["date"]:
                    published, date_only = x["date"], not x.get("date_has_time")
                    pub_src = "page_meta" if not date_only else "sitemap_date"
            if x["image"] and not any(m.get("url") == x["image"] for m in media):
                media.append({"type": "image", "url": x["image"]})
        except fetch.FetchError as err:
            text = text or e.get("summary", "")
            e.setdefault("meta", {})["fetch_error"] = str(err)
    else:
        text = text or e.get("summary", "")
    item = Item(source_id=src.id, outlet_id=src.outlet_id, url=e["url"], title=title.strip(), text=text.strip(),
                author=author[:300], published_at=published, captured_at=now, media=media,
                content_hash=content_hash(title, text), version=1, last_checked_at=now,
                meta={**e.get("meta", {}), **({"published_date_only": True} if date_only and published else {}),
                      **({"published_source": pub_src} if published and pub_src else {})})
    db.add(item)
    _version(item, "new", archive, now)
    _analyze(db, item)
    _index(item)
    if src.outlet is not None and src.outlet.kind == "factcheck":  # أرشيف التحققات العربية (ClaimReview) محليًا
        try:
            with db.begin_nested():
                from marsad import factcheck_archive

                factcheck_archive.harvest(db, item, raw_html)
        except Exception:  # noqa: BLE001 — الأرشيف إضافة: خطأ فيه لا يوقف الرصد
            log.warning("factcheck archive failed for item %s", item.id, exc_info=True)
    return item


COND_KEYS = ("etag", "last_modified")


_SQLITE_CHECKS = __import__("threading").Lock()


def check_source(db: Session, src: Source, fetch_full: bool = True, commit_every: int = 0) -> dict:
    """على SQLite (التطوير والاختبار) فحص واحد في كل مرة: فحصان معًا يقفلان القاعدة («database is locked»).
    PostgreSQL (الجهاز والخادم) يفحص عدة مصادر معًا."""
    if db.get_bind().dialect.name != "sqlite":
        return _check_source(db, src, fetch_full, commit_every)
    with _SQLITE_CHECKS:
        return _check_source(db, src, fetch_full, commit_every)


def _device_offline(db: Session, err: Exception, now: datetime, url: str = "") -> bool:
    """خطأ شبكة والجهاز نفسه دون إنترنت: لا يُعدّ عطلًا في المصدر (تنبيه واحد للجهاز كله بدل تنبيه لكل مصدر)."""
    from marsad.ops import netstate

    try:
        if not netstate.network_error(err):
            return False
        netstate.note_check(url, False)
        return netstate.confirm_offline(db, now)
    except Exception:  # noqa: BLE001 — فحص الاتصال لا يوقف الرصد
        log.debug("connectivity probe failed", exc_info=True)
        db.rollback()  # دون هذا تفشل الجملة التالية بـ PendingRollbackError ويفشل فحص المصدر كله
        return False


def _source_error(db: Session, src: Source, msg: str) -> None:
    """«توقف رصد المصدر»: تنبيه لكل مصدر، إلا إن تتابعت أكثر من ثلاثة في عشر دقائق فتنبيه واحد مجمَّع يُحدَّث عدده."""
    from datetime import timedelta

    from sqlalchemy import func, select

    since = utcnow() - timedelta(minutes=10)
    group = db.scalar(select(Notification).where(Notification.kind == "source.errors", Notification.created_at >= since,
                                                 Notification.read_at.is_(None)).order_by(Notification.id.desc()).limit(1))
    if group is not None:
        import re

        m = re.search(r"تعذّر رصد (\d+)", group.text)
        n = (int(m.group(1)) if m else 4) + 1
        group.text = _group_text(db, n, group.created_at)
        return
    recent = db.scalar(select(func.count(Notification.id)).where(Notification.kind == "source.error",
                                                                 Notification.created_at >= since)) or 0
    if recent >= 3:
        db.add(Notification(kind="source.errors", text=_group_text(db, recent + 1, since)))
        db.flush()  # الجلسة دون autoflush: يراه العدّ التالي في المعاملة نفسها
        return
    db.add(Notification(kind="source.error", text=f"توقف رصد المصدر «{src.title or src.url}»: {msg}"))
    db.flush()


def _group_text(db: Session, n: int, since) -> str:
    from marsad.core.arabic import count_ar
    from marsad.ops.netstate import when_ar

    return (f"تعذّر رصد {count_ar(n, 'source')} منذ {when_ar(db, since)}. افتح «المصادر» وصفِّ بـ«متوقف» لترى الأسباب؛ "
            "إن كانت كلها أخطاء اتصال فالمشكلة غالبًا في شبكة الجهاز لا في المواقع.")


def _check_source(db: Session, src: Source, fetch_full: bool = True, commit_every: int = 0) -> dict:
    """يفحص المصدر الآن. أي خطأ يُسجَّل؛ وبعد 3 أخطاء متتالية يصل تنبيه، فلا يتوقف مصدر بصمت."""
    now = utcnow()
    # SQLite يقفل القاعدة كلها ما دامت الكتابة مفتوحة، وطلبات الشبكة (الاكتشاف، الخلاصة، المقال الكامل) قد تطول؛
    # فنحفظ قبل كل طلب شبكة وبعد كل مادة هناك، حتى لا ينتظر غيرنا (رفع ملف، اعتماد حكم) خلف فحص مصدر بطيء.
    per_entry = db.get_bind().dialect.name == "sqlite"
    if per_entry:
        db.commit()
    if (src.meta or {}).get("auto_discover"):
        # مصدر من قائمة مستوردة: نكتشف نوعه وطريقة قراءته في أول فحص
        from marsad.monitor.discover import discover

        try:
            info = discover(src.url)
            src.kind, src.read_url = info["kind"], info["read_url"]
            src.meta = {k: v for k, v in {**(src.meta or {}), **info.get("meta", {})}.items() if k != "auto_discover"}
            if info.get("logo_url") and not src.outlet.logo_url:
                src.outlet.logo_url = info["logo_url"]
            if not src.outlet.website:
                src.outlet.website = info["url"]
        except Exception as err:  # noqa: BLE001 — عطل مصدر يُسجَّل ولا يوقف البقية
            src.last_checked_at = now
            if _device_offline(db, err, now, src.read_url or src.url):
                return {"new": 0, "error": "", "offline": True}
            src.consecutive_errors += 1
            src.last_error = f"تعذّر اكتشاف المصدر: {err}"
            if src.consecutive_errors >= ERRORS_BEFORE_ALERT and src.status != "error":
                src.status = "error"
                _source_error(db, src, src.last_error)
            return {"new": 0, "error": src.last_error}
    reader = readers.READERS.get(src.kind)
    if src.kind == "social":
        from functools import partial

        from marsad.monitor import social

        reader = partial(social.read_social, db)
    src.last_checked_at = now
    if reader is None:
        src.status = "paused"
        src.last_error = "هذا النوع يُرصد عبر موصل المنصة حين يُضاف مزوّد البيانات (البند 9)"
        return {"new": 0, "error": src.last_error}
    if per_entry:
        db.commit()
    try:
        entries, meta = reader(src.read_url or src.url, dict(src.meta or {}))
    except Exception as err:  # noqa: BLE001 — كل عطل يُسجَّل ولا يوقف بقية المصادر
        msg = str(err) if isinstance(err, fetch.FetchError) else f"عطل في القراءة: {err.__class__.__name__}"
        if _device_offline(db, err, now, src.read_url or src.url):
            return {"new": 0, "error": "", "offline": True}
        src.consecutive_errors += 1
        src.last_error = msg
        if src.consecutive_errors >= ERRORS_BEFORE_ALERT and src.status != "error":
            src.status = "error"
            _source_error(db, src, msg)
        return {"new": 0, "error": msg}
    from marsad.ops import netstate

    netstate.source_ok(db, src.read_url or src.url, now)  # نجاح فحص: يُعدّ، ويعيد «متصل» إن كان الجهاز «منقطعًا»
    if src.status == "error":
        db.add(Notification(kind="source.recovered", text=f"عاد رصد المصدر «{src.title or src.url}» للعمل."))
    # علامة الطلب المشروط (ETag/Last-Modified) لا تُحفظ إلا بعد حفظ كل المواد: إن تعطّل الحفظ في منتصفه
    # يعيد الفحص القادم قراءة الخلاصة كاملة، ولا يرد الموقع «لم يتغير» (304) فتضيع المواد الباقية بصمت.
    cond = {k: meta[k] for k in COND_KEYS if meta.get(k)}
    src.meta = {**(src.meta or {}), **{k: v for k, v in meta.items() if v and k not in COND_KEYS}}
    src.status, src.consecutive_errors, src.last_error, src.last_ok_at = "ok", 0, "", now
    if commit_every or per_entry:
        db.commit()  # تظهر الحالة فورًا قبل جلب المقالات
    new, failed, first_err = 0, 0, ""
    src_id = src.id
    for e in entries:
        try:
            stored = store_entry(db, src, e, fetch_full=fetch_full)
        except Exception as err:  # noqa: BLE001 — مادة تعذّر حفظها لا توقف البقية؛ تُعاد في الفحص القادم
            db.rollback()
            src = db.get(Source, src_id)
            failed += 1
            first_err = first_err or err.__class__.__name__
            continue
        if stored:
            new += 1
            src.last_item_at = now
            if per_entry or (commit_every and new % commit_every == 0):
                db.commit()  # تظهر المواد تباعًا في الفحص الطويل
        elif per_entry:
            db.commit()
    if failed:
        # لا تُحفظ علامة الطلب المشروط القديمة ولا الجديدة: الفحص القادم يقرأ كل شيء من جديد
        src.meta = {k: v for k, v in (src.meta or {}).items() if k not in COND_KEYS}
        from marsad.core.arabic import count_ar

        src.last_error = (f"فُحص المصدر وحُفظ منه {count_ar(new, 'item', zero='لا شيء')}، وتعذّر حفظ {count_ar(failed, 'item')} ({first_err}). "
                          "ستُعاد المحاولة تلقائيًا في الفحص القادم ولن يضيع شيء.")
        return {"new": new, "error": src.last_error, "partial": True, "failed": failed}
    if cond:
        src.meta = {**(src.meta or {}), **cond}
    return {"new": new, "error": ""}


def diff_versions(a: ItemVersion, b: ItemVersion) -> dict:
    """الفرق بين نسختين: العنوان والنص سطرًا بسطر (للعرض جنبًا إلى جنب)."""
    def lines(t: str) -> list[str]:
        return [x.strip() for x in t.replace("\r", "").split("\n") if x.strip()] or [t]

    return {"title_changed": a.title != b.title, "title_before": a.title, "title_after": b.title,
            "text": [{"op": op[0], "before": " ".join(lines(a.text)[op[1]:op[2]]), "after": " ".join(lines(b.text)[op[3]:op[4]])}
                     for op in difflib.SequenceMatcher(None, lines(a.text), lines(b.text)).get_opcodes() if op[0] != "equal"]}


def recheck_item(db: Session, item: Item) -> str:
    """يعيد فحص مادة: «edit» إن تغيّرت، «delete» إن حُذفت، «same» إن لم تتغير."""
    now = utcnow()
    item.last_checked_at = now
    if item.source.kind in ("telegram", "youtube", "gdelt", "social"):
        return "same"  # تعديل منشورات المنصات يُتتبّع بإعادة قراءة القناة، لا الصفحة
    cond = (item.meta or {}).get("recheck") or {}
    try:
        r = fetch.get(item.url, etag=cond.get("etag", ""), last_modified=cond.get("last_modified", ""))
    except fetch.FetchError as err:
        if err.status in (404, 410):
            if item.status != "deleted":
                item.status = "deleted"
                item.version += 1
                _version(item, "delete", None, now)
                return "delete"
            return "same"
        return "same"  # خطأ مؤقت: لا نستنتج حذفًا
    if r.status_code == 304:
        return "same"  # الطلب المشروط: الموقع يقول «لم تتغير» دون أن يرسل الصفحة
    new_cond = {k: v for k, v in (("etag", r.headers.get("etag", "")), ("last_modified", r.headers.get("last-modified", ""))) if v}
    if new_cond != cond and item.status != "deleted":
        item.meta = {**(item.meta or {}), "recheck": new_cond}
    x = extract(r.content, item.url, r.headers.get("content-type", ""))
    title = x["title"] or item.title
    text = x["text"] or item.text
    h = content_hash(title, text)
    if h == item.content_hash and item.status != "deleted":
        return "same"
    change = "restore" if item.status == "deleted" else "edit"
    item.title, item.text, item.content_hash = title, text, h
    item.status = "edited" if change == "edit" else ("edited" if item.version > 1 else "live")
    item.version += 1
    _version(item, change, archive_html(r.content, now, item.source.outlet.name if item.source and item.source.outlet else "", title), now)
    _analyze(db, item)
    _index(item)
    return change


def due_sources(db: Session, now: datetime | None = None) -> list[Source]:
    now = now or utcnow()
    out = []
    from marsad.monitor import social

    from marsad.ops import netstate

    ready = {p for p in social.PLATFORMS if social.configured(db, p)}
    slow = netstate.METERED_SOURCE_FACTOR if netstate.metered(db) else 1  # «اتصال محدود»: كل مصدر أبطأ أربع مرات
    for s in db.scalars(select(Source).where(Source.active.is_(True))):
        if s.kind == "social" and (s.meta or {}).get("platform") not in ready:
            continue  # موصل بلا مزوّد: لا فحص حتى يُضاف المفتاح
        if s.last_checked_at is None or s.last_checked_at + timedelta(minutes=s.check_minutes * slow) <= now:
            out.append(s)
    return out


def items_to_recheck(db: Session, now: datetime | None = None, limit: int = 200) -> list[Item]:
    """أحدث 48 ساعة: كل ساعتين. حتى 7 أيام: يوميًا."""
    now = now or utcnow()
    q = select(Item).where(Item.captured_at >= now - timedelta(days=7), or_(
        Item.last_checked_at.is_(None),
        (Item.captured_at >= now - timedelta(hours=48)) & (Item.last_checked_at <= now - timedelta(hours=2)),
        Item.last_checked_at <= now - timedelta(days=1)))
    from marsad.ops import netstate

    if netstate.metered(db):
        # «اتصال محدود»: ما يرتبط بشائعة أو تحقيق فقط (تعديله أو حذفه يهم الحكم)
        from marsad.models.claims import ClaimItem, Evidence

        q = q.where(or_(Item.id.in_(select(ClaimItem.item_id)), Item.id.in_(select(Evidence.item_id).where(Evidence.item_id.is_not(None)))))
    return list(db.scalars(q.order_by(Item.last_checked_at).limit(limit)))


def find_or_create_outlet(db: Session, name: str, website: str = "", logo: str = "", kind: str = "news") -> Outlet:
    o = db.scalar(select(Outlet).where(Outlet.name == name))
    if o is None:
        o = Outlet(name=name, website=website, logo_url=logo, kind=kind)
        db.add(o)
        db.flush()
    return o
