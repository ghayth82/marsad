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

    o = {"enabled": False, "token_hash": "", "tokens": [], **(get_setting(db, OUTGOING, {}) or {})}
    if o.get("token_hash") and not any(t.get("legacy") for t in o["tokens"]):
        # رمز مشترك من نسخة سابقة: يبقى صالحًا ويظهر في القائمة باسم واضح ليُلغى وحده
        o["tokens"] = [{"id": "legacy", "name": "الرمز المشترك القديم (لكل الشركاء)", "hash": o["token_hash"], "legacy": True,
                        "created_at": "", "last_used_at": o.get("legacy_last_used"), "pulls": o.get("legacy_pulls", 0),
                        "revoked_at": None}, *o["tokens"]]
    return o


def _token_view(t: dict) -> dict:
    return {"id": t["id"], "name": t["name"], "created_at": t.get("created_at") or None, "last_used_at": t.get("last_used_at"),
            "pulls": int(t.get("pulls") or 0), "revoked": bool(t.get("revoked_at")), "legacy": bool(t.get("legacy"))}


def outgoing_view(db: Session) -> dict:
    o = outgoing(db)
    live = [t for t in o["tokens"] if not t.get("revoked_at")]
    return {"enabled": bool(o["enabled"]), "has_token": bool(live), "path": "/api/federation/feed",
            "count": len(feed_items(db)) if o["enabled"] else None,
            "tokens": [_token_view(t) for t in o["tokens"]],
            "explain": "الموجز يحوي أحكامكم المعتمدة المنشورة للعامة فقط (برابط مقالها)، دون درجات ولا أسماء أشخاص عاديين "
                       "ولا شيء من التحقيقات. لكل شريك رمزه: تلغيه وحده دون أن ينقطع غيره. يُرسل الرمز في الترويسة "
                       "Authorization: Bearer فقط، لا في الرابط."}


def _save(db: Session, o: dict, actor) -> None:
    """يحفظ الإعداد دون سطر «تغيير إعداد» في سجل العمليات (فيه بصمات الرموز)؛ كل عملية تُسجَّل باسمها الواضح."""
    from marsad.audit import quiet_setting

    o = {k: v for k, v in o.items() if k != "tokens"} | {"tokens": [t for t in o["tokens"] if not t.get("legacy")]}
    quiet_setting(db, OUTGOING, o)
    db.flush()


def set_outgoing(db: Session, actor, enabled: bool, new_token: bool = False, partner: str = "") -> tuple[dict, str | None]:
    """فتح الموجز وإطفاؤه. «new_token» ينشئ رمزًا لشريك واحد باسمه (لا يُبطل رموز الآخرين)."""
    o = outgoing(db)
    token = None
    if new_token or (enabled and not any(not t.get("revoked_at") for t in o["tokens"])):
        token, _ = _new_token(o, partner or "شريك")
    o["enabled"] = bool(enabled)
    _save(db, o, actor)
    record(db, actor, "federation.outgoing", "setting", OUTGOING, None, {"enabled": o["enabled"], "new_token": bool(token),
                                                                       "partner": partner or None})
    return outgoing_view(db), token


def _new_token(o: dict, name: str) -> tuple[str, dict]:
    name = " ".join((name or "").split())[:120] or "شريك"
    token = "mf_" + secrets.token_urlsafe(24)
    t = {"id": secrets.token_hex(4), "name": name, "hash": hashlib.sha256(token.encode()).hexdigest(),
         "created_at": utcnow().isoformat(timespec="seconds"), "last_used_at": None, "pulls": 0, "revoked_at": None}
    o["tokens"] = [*o["tokens"], t]
    return token, t


def add_partner_token(db: Session, actor, name: str) -> tuple[dict, str]:
    if len(" ".join((name or "").split())) < 2:
        raise FederationError("اكتب اسم الشريك الذي ستعطيه الرمز")
    o = outgoing(db)
    token, t = _new_token(o, name)
    _save(db, o, actor)
    record(db, actor, "federation.token_add", "setting", OUTGOING, None, {"partner": t["name"], "id": t["id"]})
    return outgoing_view(db), token


def revoke_partner_token(db: Session, actor, tid: str) -> dict:
    o = outgoing(db)
    hit = next((t for t in o["tokens"] if t["id"] == tid), None)
    if hit is None:
        raise FederationError("الرمز غير موجود")
    if hit.get("legacy"):
        o["token_hash"] = ""
    hit["revoked_at"] = utcnow().isoformat(timespec="seconds")
    _save(db, o, actor)
    record(db, actor, "federation.token_revoke", "setting", OUTGOING, None, {"partner": hit["name"], "id": tid})
    return outgoing_view(db)


def token_ok(db: Session, token: str | None) -> bool:
    return token_owner(db, token) is not None


def token_owner(db: Session, token: str | None, touch: bool = False) -> str | None:
    """اسم الشريك صاحب الرمز إن كان صالحًا والموجز مفتوحًا. «touch» يسجّل آخر سحب وعدد مرات السحب."""
    o = outgoing(db)
    if not o["enabled"] or not token:
        return None
    h = hashlib.sha256(token.encode()).hexdigest()
    for t in o["tokens"]:
        if not t.get("revoked_at") and secrets.compare_digest(h, t["hash"]):
            if touch:
                t["last_used_at"] = utcnow().isoformat(timespec="seconds")
                t["pulls"] = int(t.get("pulls") or 0) + 1
                if t.get("legacy"):
                    o["legacy_pulls"], o["legacy_last_used"] = t["pulls"], t["last_used_at"]
                _save(db, o, None)
            return t["name"]
    return None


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
        corr = x.get("correction") if isinstance(x.get("correction"), dict) else {}
        out.append({"ext_id": str(x.get("identifier") or url or hashlib.sha256(text.encode()).hexdigest()[:24])[:300],
                    "claim_text": text, "label": str(rating.get("alternateName") or "")[:40], "url": url,
                    "reviewed_at": str(x.get("datePublished") or "")[:40], "partner": str(auth.get("name") or "")[:200],
                    "correction": {"at": str(corr.get("dateModified") or x.get("dateModified") or "")[:40],
                                   "before": str(corr.get("previousRating") or "")[:40],
                                   "after": str(corr.get("rating") or "")[:40]} if corr else None})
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


def import_items(db: Session, f: PartnerFeed, items: list[dict], full: bool = False) -> dict:
    """يحفظ أحكام الشريك. الاسم المعروض دائمًا هو الاسم الذي سجّله المدير، لا ما يقوله الموجز عن نفسه.

    - تغيّر الحكم مع إشعار تصحيح من الشريك (correction): يُطبَّق ويُحفظ في السجل «صحّح الشريك حكمه من … إلى …».
    - تغيّر الحكم دون إشعار تصحيح: لا يُطبَّق، بل ينتظر في «تغيّرت أحكام الشريك» حتى يقبله المدير أو يرفضه.
    - «full» (جلب الموجز كاملًا من رابطه): ما غاب عنه يُعلَّم «سحبه الشريك» ولا يظهر في المطابقة.
    - حد للجديد في الجلب الواحد بعد أول استيراد، وتنبيه للمدير عند قفزة أو تغيّرات كثيرة.
    """
    have = {p.ext_id: p for p in db.scalars(select(PartnerVerdict).where(PartnerVerdict.feed_id == f.id))}
    first = not have
    new = upd = held = corrected = skipped = withdrawn = back = 0
    now = utcnow().isoformat(timespec="seconds")
    seen: set[str] = set()
    changed_ids: list[int] = []
    for x in items:
        seen.add(x["ext_id"])
        p = have.get(x["ext_id"])
        if p is None:
            if not first and new >= MAX_NEW_PER_FETCH:
                skipped += 1
                continue
            p = PartnerVerdict(feed_id=f.id, ext_id=x["ext_id"], label=x["label"], data={})
            db.add(p)
            have[x["ext_id"]] = p
            new += 1
        else:
            d = dict(p.data or {})
            if d.pop("withdrawn", None):
                back += 1
                d.setdefault("history", []).append({"at": now, "event": "عاد إلى الموجز"})
            if x["label"] != p.label:
                corr = x.get("correction") or {}
                hist = d.setdefault("history", [])
                if corr.get("after") and corr.get("after") == x["label"]:
                    hist.append({"at": now, "event": "تصحيح", "from": p.label, "to": x["label"], "partner_at": corr.get("at") or ""})
                    d["correction"] = {"from": p.label, "to": x["label"], "at": corr.get("at") or now}
                    d.pop("pending", None)
                    p.label = x["label"]
                    corrected += 1
                elif (d.get("pending") or {}).get("label") != x["label"]:
                    hist.append({"at": now, "event": "تغيّر دون إشعار تصحيح", "from": p.label, "to": x["label"]})
                    d["pending"] = {"label": x["label"], "at": now}
                    held += 1
                if p.id:
                    changed_ids.append(p.id)
            elif d.get("pending"):
                d.pop("pending", None)  # عاد الشريك إلى حكمه الأول
            if (p.claim_text, p.url) != (x["claim_text"], x["url"]):
                upd += 1
                d.setdefault("history", []).append({"at": now, "event": "تغيّر النص أو الرابط", "text": p.claim_text[:300], "url": p.url})
            d["history"] = d.get("history", [])[-20:]
            p.data = d
        d = dict(p.data or {})
        declared = " ".join((x.get("partner") or "").split())
        if declared and declared != f.name:
            d["declared_author"] = declared[:200]
        else:
            d.pop("declared_author", None)
        p.data = d
        p.claim_text, p.norm, p.url = x["claim_text"], normalize_ar(x["claim_text"]), x["url"]
        p.reviewed_at, p.partner = x["reviewed_at"], f.name
        p.imported_at = utcnow()
    if full:
        for ext, p in have.items():
            d = dict(p.data or {})
            if ext not in seen and not d.get("withdrawn") and p.id:
                d["withdrawn"] = now
                d.setdefault("history", []).append({"at": now, "event": "سحبه الشريك من موجزه"})
                p.data = d
                withdrawn += 1
                changed_ids.append(p.id)
    f.count = sum(1 for p in have.values() if not (p.data or {}).get("withdrawn"))
    parts = [f"استُورد {len(items)} حكمًا ({new} جديد)"]
    if corrected:
        parts.append(f"{corrected} صحّحه الشريك")
    if held:
        parts.append(f"{held} تغيّر دون إشعار تصحيح وينتظر مراجعتك")
    if withdrawn:
        parts.append(f"{withdrawn} سحبه الشريك")
    if skipped:
        parts.append(f"{skipped} لم يُستورد (أكثر من {MAX_NEW_PER_FETCH} جديد في مرة واحدة)")
    f.last_fetched_at, f.last_status = utcnow(), " · ".join(parts)[:300]
    db.flush()
    _alert(db, f, new=new if not first else 0, held=held, corrected=corrected, withdrawn=withdrawn, skipped=skipped,
           changed_ids=changed_ids)
    return {"items": len(items), "new": new, "updated": upd, "corrected": corrected, "held": held, "withdrawn": withdrawn,
            "returned": back, "skipped": skipped}


MAX_NEW_PER_FETCH = 300
ALERT_CHANGES = 3
ALERT_NEW = 100


def _alert(db: Session, f: PartnerFeed, new: int, held: int, corrected: int, withdrawn: int, skipped: int,
           changed_ids: list[int]) -> None:
    """تنبيه المدير (federation.*) حين يغيّر الشريك أحكامًا كثيرة أو يقفز عدد الجديد، وتنبيه مكتب البلاغات
    حين تغيّر حكم شريك استند إليه بلاغ."""
    from marsad.models.engines import Notification

    bits = []
    if held + corrected + withdrawn >= ALERT_CHANGES:
        bits.append(f"غيّر {held + corrected + withdrawn} من أحكامه في جلب واحد ({held} دون إشعار تصحيح، {corrected} تصحيح، "
                    f"{withdrawn} سحب)")
    if new >= ALERT_NEW or skipped:
        bits.append(f"أضاف {new + skipped} حكمًا جديدًا دفعة واحدة")
    if bits:
        db.add(Notification(kind="federation.changed", text=f"المرصد الشريك «{f.name}»: " + "؛ ".join(bits)
                            + ". راجع «تغيّرت أحكام الشريك» /admin/partners"))
    if changed_ids:
        from marsad.models.tools import Tip

        ids = set(changed_ids)
        for t in db.scalars(select(Tip).where(Tip.matches.is_not(None)).order_by(Tip.id.desc()).limit(2000)):
            if any(isinstance(m, dict) and m.get("partner_id") in ids for m in (t.matches or [])):
                db.add(Notification(kind="tip.partner_changed",
                                    text=f"تغيّر حكم المرصد الشريك «{f.name}» الذي طابق البلاغ {t.code or t.id}؛ راجع ردك /tools/tips"))


def pending_changes(db: Session, f: PartnerFeed | None = None) -> list[dict]:
    q = select(PartnerVerdict)
    if f is not None:
        q = q.where(PartnerVerdict.feed_id == f.id)
    names = {x.id: x.name for x in db.scalars(select(PartnerFeed))}
    out = []
    for p in db.scalars(q.order_by(PartnerVerdict.id.desc()).limit(20000)):
        pend = (p.data or {}).get("pending")
        if pend:
            out.append({"id": p.id, "feed_id": p.feed_id, "partner": names.get(p.feed_id, ""), "text": p.claim_text[:300],
                        "label": p.label, "new_label": pend["label"], "at": pend["at"], "url": p.url,
                        "history": (p.data or {}).get("history", [])[-5:]})
    return out[:500]


def decide_change(db: Session, actor, pid: int, accept: bool) -> dict:
    p = db.get(PartnerVerdict, pid)
    if p is None or not (p.data or {}).get("pending"):
        raise FederationError("لا تغيير ينتظر على هذا الحكم")
    d = dict(p.data)
    pend = d.pop("pending")
    now = utcnow().isoformat(timespec="seconds")
    d.setdefault("history", []).append({"at": now, "event": "قبله المدير" if accept else "رفضه المدير", "from": p.label,
                                        "to": pend["label"]})
    if accept:
        d["correction"] = {"from": p.label, "to": pend["label"], "at": now}
        p.label = pend["label"]
    else:
        d["rejected"] = pend["label"]
    p.data = d
    record(db, actor, "federation.change_decide", "partner_verdict", str(p.id), {"label": d["correction"]["from"] if accept else p.label},
           {"label": pend["label"], "accepted": accept})
    db.flush()
    return {"id": p.id, "label": p.label}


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
    return import_items(db, f, parse_feed(r.content), full=True)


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


def feed_view(f: PartnerFeed, pending: int = 0) -> dict:
    return {"id": f.id, "name": f.name, "url": f.url, "has_token": bool(f.token_enc), "enabled": f.enabled, "count": f.count,
            "last_fetched_at": f.last_fetched_at.isoformat() if f.last_fetched_at else None, "last_status": f.last_status,
            "pending": pending}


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
    for pid, norm, fid, data in db.execute(select(PartnerVerdict.id, PartnerVerdict.norm, PartnerVerdict.feed_id, PartnerVerdict.data)
                                           .order_by(PartnerVerdict.id.desc()).limit(20000)):
        if fid not in feeds or (data or {}).get("withdrawn"):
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
        if p is None or p.feed_id not in feeds or (p.data or {}).get("withdrawn"):
            continue
        out.append(match_view(p, feeds[p.feed_id], s, by))
    return out


def match_view(p: PartnerVerdict, f: PartnerFeed, score: float = 0.0, by: str = "words") -> dict:
    """البانر باسم الشريك كما سجّله المدير دائمًا؛ ما يقوله الموجز عن نفسه يظهر ثانويًا فقط حين يختلف."""
    d = p.data or {}
    name = f.name
    notes = []
    if d.get("declared_author"):
        notes.append(f"يقول الموجز إنه من: {d['declared_author']}")
    if d.get("correction"):
        notes.append(f"صحّح الشريك حكمه من «{d['correction']['from'] or 'بلا وصف'}» إلى «{d['correction']['to'] or 'بلا وصف'}»")
    if d.get("pending"):
        notes.append(f"غيّر الشريك حكمه إلى «{d['pending']['label'] or 'بلا وصف'}» دون إشعار تصحيح، وينتظر مراجعة المدير")
    banner = f"حكم من مرصد شريك ({name}): {p.label or 'بلا وصف'} — ليس حكمًا لنا؛ تحقّق قبل الاستناد إليه"
    if notes:
        banner += " · " + " · ".join(notes)
    return {"partner_id": p.id, "partner": name, "declared_author": d.get("declared_author") or "", "text": p.claim_text[:300],
            "verdict": p.label, "url": p.url, "reviewed_at": p.reviewed_at, "score": round(score, 2), "by": by,
            "kind": "partner", "correction": d.get("correction"), "pending": d.get("pending"), "banner": banner}
