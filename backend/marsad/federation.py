"""أرشيف الأحكام المشترك بين مراصد التحقق (ClaimReview).

- الصادر: موجز بالأحكام المعتمدة المنشورة للعامة فقط (لها رابط مقال عام)، بصيغة ClaimReview دون درجة رقمية،
  ودون أي بيانات شخصية أو بيانات تحقيق: يُستبعد كل ادّعاء مرتبط بتحقيق أو معلَّم سريًا أو «يذكر أشخاصًا عاديين»
  (org.public_api.withheld). الموجز مطفأ افتراضيًا، ويُفتح برمز يولّده المدير ويُعطيه للشريك بنفسه.
- الوارد: المدير يضيف موجز شريك (رابطه ورمزه، أو ملفًا)؛ أحكامه تظهر «حكم من مرصد شريك» في «شوهدت من قبل»
  ومطابقة البلاغات، ولا تصير حكمًا لنا أبدًا. لا يُحفظ منها إلا نص الادّعاء والحكم ورابط المقال وتاريخه واسم الشريك.
"""

from __future__ import annotations

import hashlib
import json
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.models.capabilities import PartnerFeed, PartnerVerdict
from marsad.text import normalize_ar, similar

OUTGOING = "federation.outgoing"
MAX_FEED = 5 * 1024 * 1024
MAX_ITEMS = 5000


class FederationError(Exception):
    pass


# ---------- الصادر ----------

def outgoing(db: Session) -> dict:
    from marsad.rbac.service import get_setting

    return {"enabled": False, "token_hash": "", **(get_setting(db, OUTGOING, {}) or {})}


def outgoing_view(db: Session) -> dict:
    o = outgoing(db)
    return {"enabled": bool(o["enabled"]), "has_token": bool(o["token_hash"]), "path": "/api/federation/feed",
            "count": len(feed_items(db)) if o["enabled"] else None,
            "explain": "الموجز يحوي أحكامكم المعتمدة المنشورة للعامة فقط (برابط مقالها)، دون درجات ولا أسماء أشخاص عاديين "
                       "ولا شيء من التحقيقات. لا يصل إليه إلا من تعطيه الرمز بنفسك."}


def set_outgoing(db: Session, actor, enabled: bool, new_token: bool = False) -> tuple[dict, str | None]:
    from marsad.rbac.service import set_setting

    o = outgoing(db)
    token = None
    if new_token or (enabled and not o["token_hash"]):
        token = "mf_" + secrets.token_urlsafe(24)
        o["token_hash"] = hashlib.sha256(token.encode()).hexdigest()
    o["enabled"] = bool(enabled)
    set_setting(db, OUTGOING, o, actor)
    db.flush()
    record(db, actor, "federation.outgoing", "setting", OUTGOING, None, {"enabled": o["enabled"], "new_token": bool(token)})
    return outgoing_view(db), token


def token_ok(db: Session, token: str | None) -> bool:
    o = outgoing(db)
    if not o["enabled"] or not o["token_hash"] or not token:
        return False
    return secrets.compare_digest(hashlib.sha256(token.encode()).hexdigest(), o["token_hash"])


def feed_items(db: Session, limit: int = MAX_ITEMS) -> list[dict]:
    from marsad.claims import standards
    from marsad.models.claims import Claim, Verdict
    from marsad.org.public_api import withheld

    ids = list(db.scalars(select(Verdict.claim_id).where(Verdict.status == "approved", Verdict.published_url != "")
                          .distinct().order_by(Verdict.claim_id.desc()).limit(limit)))
    claims = list(db.scalars(select(Claim).where(Claim.id.in_(ids), Claim.status != "archived"))) if ids else []
    hide = withheld(db, claims)
    auth = standards.author(db)
    out = []
    for c in claims:
        if c.id in hide:
            continue
        cr = standards.claimreview(db, c, auth)
        if cr is None:
            continue
        cr["reviewRating"] = {"@type": "Rating", "alternateName": cr["reviewRating"].get("alternateName", "")}  # دون درجة رقمية
        cr.get("itemReviewed", {}).pop("author", None)  # اسم القائل لا يخرج إلى الشركاء
        cr["identifier"] = hashlib.sha256(f"{c.id}|{cr['url']}".encode()).hexdigest()[:24]
        k = standards.correction_info(db, c)
        if k is not None:  # الشريك يعرف أن الحكم صُحّح فيحدّث ما عنده (IFCN)
            cr["correction"] = {"dateModified": k["at"].isoformat(), "previousRating": k["before"], "rating": k["after"]}
            cr["dateModified"] = k["at"].isoformat()
        out.append(cr)
    return out


def feed(db: Session) -> dict:
    from marsad.claims import standards

    return {"@context": "https://schema.org", "@type": "DataFeed", "name": standards.author(db)["name"],
            "dateModified": utcnow().isoformat(timespec="seconds"), "dataFeedElement": feed_items(db)}


# ---------- الوارد ----------

def parse_feed(raw: bytes | str) -> list[dict]:
    """ClaimReview واحد، أو قائمة، أو DataFeed. يعيد ما يُحفظ فقط."""
    try:
        d = json.loads(raw if isinstance(raw, str) else raw.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError):
        raise FederationError("الملف ليس موجز JSON صالحًا (ClaimReview)") from None
    if isinstance(d, dict):
        items = d.get("dataFeedElement") or d.get("items") or ([d] if d.get("@type") == "ClaimReview" else [])
    elif isinstance(d, list):
        items = d
    else:
        items = []
    out = []
    for x in items[:MAX_ITEMS]:
        if isinstance(x, dict) and x.get("@type") == "DataFeedItem":
            x = x.get("item") or {}
        if not isinstance(x, dict) or not str(x.get("claimReviewed") or "").strip():
            continue
        rating = x.get("reviewRating") if isinstance(x.get("reviewRating"), dict) else {}
        auth = x.get("author") if isinstance(x.get("author"), dict) else {}
        url = str(x.get("url") or "")[:1000]
        text = " ".join(str(x["claimReviewed"]).split())[:4000]
        out.append({"ext_id": str(x.get("identifier") or url or hashlib.sha256(text.encode()).hexdigest()[:24])[:300],
                    "claim_text": text, "label": str(rating.get("alternateName") or "")[:40], "url": url,
                    "reviewed_at": str(x.get("datePublished") or "")[:40], "partner": str(auth.get("name") or "")[:200]})
    return out


def add_feed(db: Session, actor, name: str, url: str = "", token: str = "") -> PartnerFeed:
    from marsad import crypto

    name = " ".join((name or "").split())
    if len(name) < 2:
        raise FederationError("اكتب اسم المرصد الشريك")
    url = (url or "").strip()
    if url:
        if not url.startswith(("https://", "http://")):
            raise FederationError("رابط الموجز يبدأ بـ https://")
        if token.strip() and not url.startswith("https://"):
            raise FederationError("مع رمز الشريك يجب أن يبدأ الرابط بـ https:// (رابط http يكشف الرمز لمن على الطريق)")
        from marsad.monitor.fetch import FetchError, check_address

        try:
            check_address(url)
        except FetchError as e:
            raise FederationError(f"لا يُسمح بهذا العنوان: {e}") from None
    f = PartnerFeed(name=name[:200], url=url[:1000], token_enc=crypto.encrypt(token.strip()) if token.strip() else None,
                    created_by=actor.id if actor else None)
    db.add(f)
    db.flush()
    record(db, actor, "federation.feed_add", "partner_feed", str(f.id), None, {"name": f.name, "url": f.url})
    return f


def import_items(db: Session, f: PartnerFeed, items: list[dict]) -> dict:
    have = {p.ext_id: p for p in db.scalars(select(PartnerVerdict).where(PartnerVerdict.feed_id == f.id))}
    new = upd = 0
    for x in items:
        p = have.get(x["ext_id"])
        if p is None:
            p = PartnerVerdict(feed_id=f.id, ext_id=x["ext_id"])
            db.add(p)
            have[x["ext_id"]] = p
            new += 1
        elif (p.claim_text, p.label, p.url) != (x["claim_text"], x["label"], x["url"]):
            upd += 1
        p.claim_text, p.norm, p.label, p.url = x["claim_text"], normalize_ar(x["claim_text"]), x["label"], x["url"]
        p.reviewed_at, p.partner = x["reviewed_at"], x["partner"] or f.name
        p.imported_at = utcnow()
    f.count = len(have)
    f.last_fetched_at, f.last_status = utcnow(), f"استُورد {len(items)} حكمًا ({new} جديد)"
    db.flush()
    return {"items": len(items), "new": new, "updated": upd}


def fetch_feed(db: Session, f: PartnerFeed) -> dict:
    from marsad import crypto
    from marsad.monitor import fetch as F

    if not f.url:
        raise FederationError("هذا الشريك بملف لا برابط: استورد ملفه من جديد")
    headers = {"Accept": "application/json"}
    if f.token_enc:
        if not f.url.startswith("https://"):
            f.last_fetched_at, f.last_status = utcnow(), "لم يُجلب: الرابط http والرمز محفوظ. غيّر الرابط إلى https://"
            raise FederationError(f.last_status)
        headers["Authorization"] = f"Bearer {crypto.decrypt(f.token_enc)}"
    try:
        F.check_address(f.url)
        with F._client() as c:
            r = F._open(c, f.url, headers, MAX_FEED)
    except Exception as e:  # noqa: BLE001 — أي فشل يُسجَّل على الشريك ولا يوقف غيره
        f.last_fetched_at, f.last_status = utcnow(), f"تعذّر الجلب: {e.__class__.__name__}"
        raise FederationError(f.last_status) from None
    if r.status_code >= 400:
        f.last_fetched_at, f.last_status = utcnow(), f"رد الشريك برمز {r.status_code}"
        raise FederationError(f.last_status)
    return import_items(db, f, parse_feed(r.content))


def refresh_all(db: Session, every_hours: int = 6) -> int:
    """يجلب موجزات الشركاء كل ست ساعات (العامل يستدعيه كل ربع ساعة)."""
    from datetime import timedelta

    n = 0
    now = utcnow()
    for f in db.scalars(select(PartnerFeed).where(PartnerFeed.enabled.is_(True), PartnerFeed.url != "")):
        last = f.last_fetched_at
        if last is not None and now - (last if last.tzinfo else last.replace(tzinfo=now.tzinfo)) < timedelta(hours=every_hours):
            continue
        try:
            fetch_feed(db, f)
            n += 1
        except FederationError:
            pass
    return n


def feed_view(f: PartnerFeed) -> dict:
    return {"id": f.id, "name": f.name, "url": f.url, "has_token": bool(f.token_enc), "enabled": f.enabled, "count": f.count,
            "last_fetched_at": f.last_fetched_at.isoformat() if f.last_fetched_at else None, "last_status": f.last_status}


# ---------- المطابقة ----------

def _lex(t: str, n: str) -> float:
    w, cw = set(t.split()), set(n.split())
    jac = len(w & cw) / len(w | cw) if w and cw else 0.0
    if jac < 0.2 and not (t in n or n in t):
        return 0.0
    return max(similar(t, n), jac, 0.9 if (t in n or n in t) and min(len(t), len(n)) >= 15 else 0.0)


def partner_matches(db: Session, text: str, limit: int = 3, threshold: float = 0.6) -> list[dict]:
    """أحكام المراصد الشريكة القريبة من النص (بالكلمات، وبالمعنى إن كانت مفعّلة). «حكم من مرصد شريك» لا حكمنا."""
    from marsad import semantic

    t = normalize_ar(text or "")
    if len(t) < 10:
        return []
    feeds = {f.id: f for f in db.scalars(select(PartnerFeed).where(PartnerFeed.enabled.is_(True)))}
    if not feeds:
        return []
    scores: dict[int, tuple[float, str]] = {}
    for pid, norm, fid in db.execute(select(PartnerVerdict.id, PartnerVerdict.norm, PartnerVerdict.feed_id)
                                     .order_by(PartnerVerdict.id.desc()).limit(20000)):
        if fid not in feeds:
            continue
        s = _lex(t, norm)
        if s >= threshold:
            scores[pid] = (s, "words")
    for pid, sim in semantic.neighbors(db, text, "partner", limit=limit + 2):
        if sim > scores.get(pid, (0, ""))[0]:
            scores[pid] = (sim, "meaning")
    out = []
    for pid, (s, by) in sorted(scores.items(), key=lambda x: -x[1][0])[:limit]:
        p = db.get(PartnerVerdict, pid)
        if p is None or p.feed_id not in feeds:
            continue
        out.append({"partner_id": p.id, "partner": p.partner or feeds[p.feed_id].name, "text": p.claim_text[:300],
                    "verdict": p.label, "url": p.url, "reviewed_at": p.reviewed_at, "score": round(s, 2), "by": by,
                    "kind": "partner", "banner": f"حكم من مرصد شريك ({p.partner or feeds[p.feed_id].name}): {p.label or 'بلا وصف'}"
                                                 " — ليس حكمًا لنا؛ تحقّق قبل الاستناد إليه"})
    return out
