"""رموز الوصول للأنظمة الخارجية وإشعارات Webhook الموقّعة.

الرمز: «mrs_» ثم 40 حرفًا عشوائيًا؛ يُعرض مرة واحدة ويُحفظ SHA-256 منه فقط.
التوقيع: X-Marsad-Signature: sha256=HMAC(السر، "<الطابع الزمني>.<جسم الطلب>")، والطابع في X-Marsad-Timestamp.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timedelta
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad import crypto
from marsad.audit import record
from marsad.db import utcnow
from marsad.models import User
from marsad.models.org import ApiToken, Webhook, WebhookDelivery

SCOPES = {"verdicts.read": "قراءة الأحكام المعتمدة", "claims.read": "قراءة الشائعات ذات الحكم المعتمد وما أرسله الشريك نفسه",
          "claims.read.open": "قراءة الشائعات قيد التحقق (لم يُعتمد حكمها بعد)", "claims.write": "إنشاء شائعة",
          "mcp.read": "القراءة عبر MCP (أدوات الذكاء الاصطناعي)"}
READS_PER_MINUTE = 60  # حد القراءة لكل رمز (الأحكام والشائعات)
EVENTS = {"verdict.approved": "اعتماد حكم", "verdict.corrected": "تصحيح حكم معتمد"}
BACKOFF_MIN = [0, 1, 5, 30, 120, 720]  # دقائق بين المحاولات
PREFIX = "mrs_"


class ApiError_(ValueError):
    pass


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def parse_ips(raw: list[str] | str | None) -> list[str]:
    """عناوين أو شبكات (مثل 203.0.113.7 أو 198.51.100.0/24). فارغ = أي عنوان."""
    import ipaddress

    items = raw.replace("،", ",").replace("\n", ",").split(",") if isinstance(raw, str) else list(raw or [])
    out = []
    for x in (i.strip() for i in items):
        if not x:
            continue
        try:
            out.append(str(ipaddress.ip_network(x, strict=False)))
        except ValueError:
            raise ApiError_(f"«{x[:60]}» ليس عنوانًا صحيحًا (مثل 203.0.113.7 أو 198.51.100.0/24)") from None
    return out[:50]


def ip_allowed(t: ApiToken, ip: str) -> bool:
    import ipaddress

    nets = t.allow_ips or []
    if not nets:
        return True
    try:
        a = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return False
    return any(a in ipaddress.ip_network(n, strict=False) for n in nets)


def create_token(db: Session, actor: User, name: str, scopes: list[str], expires_days: int | None,
                 daily_limit: int = 200, allow_ips: list[str] | str | None = None) -> tuple[ApiToken, str]:
    scopes = [s for s in dict.fromkeys(scopes) if s in SCOPES]
    if not scopes:
        raise ApiError_("اختر صلاحية واحدة على الأقل")
    if not name.strip():
        raise ApiError_("اسم الرمز مطلوب (مثل: نظام النشر)")
    raw = PREFIX + secrets.token_urlsafe(30)
    if not 1 <= int(daily_limit or 0) <= 5000:
        raise ApiError_("الحد اليومي بين 1 و5000 شائعة")
    t = ApiToken(name=name.strip()[:120], prefix=raw[:10], token_hash=_hash(raw), scopes=scopes, created_by=actor.id,
                 daily_limit=int(daily_limit), allow_ips=parse_ips(allow_ips) or None,
                 expires_at=utcnow() + timedelta(days=expires_days) if expires_days else None)
    db.add(t)
    db.flush()
    record(db, actor, "api.token.create", "api_token", str(t.id), None, {"name": t.name, "scopes": scopes, "allow_ips": t.allow_ips,
                                                                         "expires_at": t.expires_at.isoformat() if t.expires_at else None})
    from marsad.org import sensitive

    sensitive.alert(db, actor, "api.token.create", f"أنشأ رمز وصول للأنظمة الخارجية «{t.name}» بصلاحيات: "
                    + "، ".join(SCOPES[x] for x in scopes))
    return t, raw


def revoke(db: Session, actor: User, t: ApiToken) -> None:
    t.revoked_at = utcnow()
    record(db, actor, "api.token.revoke", "api_token", str(t.id), None, {"name": t.name})


_reads: dict[int, list[float]] = {}


def read_rate_ok(t: ApiToken, per_minute: int | None = None) -> bool:
    """حد القراءة لكل رمز (في ذاكرة العملية): لا يسحب شريك الأرشيف كله في دقائق."""
    per_minute = per_minute or READS_PER_MINUTE
    now = time.monotonic()
    w = [x for x in _reads.get(t.id, []) if now - x < 60]
    if len(w) >= per_minute:
        _reads[t.id] = w
        return False
    w.append(now)
    _reads[t.id] = w
    return True


def canary(t: ApiToken, claim_id: int) -> str:
    """علامة لكل رمز ولكل شائعة: لا تضر من يستعملها، وتدل على الرمز الذي خرج منه موجز مسرَّب."""
    key = hashlib.sha256(("marsad-canary:" + crypto.master_secret()).encode()).digest()
    return hmac.new(key, f"{t.id}|{claim_id}".encode(), hashlib.sha256).hexdigest()[:10]


def trace_canary(db: Session, ref: str, claim_id: int) -> ApiToken | None:
    ref = (ref or "").strip().lower()
    for t in db.scalars(select(ApiToken)):
        if hmac.compare_digest(canary(t, claim_id), ref):
            return t
    return None


def authenticate(db: Session, header: str | None, scope: str, ip: str | None = None) -> ApiToken:
    """يعيد الرمز إن كان صالحًا ويملك الصلاحية، وإلا يرفع خطأ برسالة ورمز HTTP."""
    if not header or not header.lower().startswith("bearer "):
        raise PermissionError("401|أرسل الرمز في الترويسة Authorization: Bearer <الرمز>")
    t = db.scalar(select(ApiToken).where(ApiToken.token_hash == _hash(header[7:].strip())))
    now = utcnow()
    if t is None:
        raise PermissionError("401|رمز غير صالح")
    if t.revoked_at is not None:
        raise PermissionError("401|الرمز ملغى. أنشئ رمزًا جديدًا من «تفضيلاتي» والصقه في الإضافة.")
    exp = t.expires_at if (t.expires_at is None or t.expires_at.tzinfo) else t.expires_at.replace(tzinfo=now.tzinfo)
    if exp is not None and exp <= now:
        raise PermissionError("401|انتهت صلاحية الرمز")
    if scope not in (t.scopes or []):
        raise PermissionError("403|الرمز لا يملك هذه الصلاحية")
    if ip is not None and not ip_allowed(t, ip):
        record(db, None, "api.token.blocked_ip", "api_token", str(t.id), None, {"name": t.name})
        raise PermissionError("403|هذا الرمز لا يُقبل من هذا العنوان (قائمة العناوين المسموحة)")
    t.last_used_at, t.uses = now, (t.uses or 0) + 1
    return t


def token_view(t: ApiToken) -> dict:
    now = utcnow()
    exp = t.expires_at
    return {"id": t.id, "name": t.name, "prefix": t.prefix, "scopes": t.scopes, "expires_at": exp.isoformat() if exp else None,
            "revoked": t.revoked_at is not None, "expired": bool(exp and exp <= now), "last_used_at": t.last_used_at.isoformat() if t.last_used_at else None,
            "uses": t.uses, "created_at": t.created_at.isoformat(), "daily_limit": t.daily_limit if t.daily_limit is not None else 200,
            "allow_ips": t.allow_ips or [],
            "used_today": (t.quota_n or 0) if t.quota_day == now.date().isoformat() else 0}


# ---------- Webhook ----------

def create_webhook(db: Session, actor: User, url: str, events: list[str]) -> tuple[Webhook, str]:
    u = urlparse(url.strip())
    if u.scheme not in ("http", "https") or not u.netloc:
        raise ApiError_("الرابط يبدأ بـ https://")
    from marsad.monitor.fetch import FetchError, check_address

    try:
        check_address(url.strip())  # لا إرسال إلى هذا الجهاز أو الشبكة الداخلية (إلا بـMARSAD_ALLOW_PRIVATE_FETCH على الخادم)
    except FetchError as e:
        raise ApiError_(WEBHOOK_BLOCKED if e.code == "blocked_address" else e.message) from None
    events = [e for e in dict.fromkeys(events) if e in EVENTS]
    if not events:
        raise ApiError_("اختر حدثًا واحدًا على الأقل")
    secret = secrets.token_hex(24)
    w = Webhook(url=url.strip()[:1000], secret_enc=crypto.encrypt(secret), events=events, created_by=actor.id)
    db.add(w)
    db.flush()
    record(db, actor, "api.webhook.create", "webhook", str(w.id), None, {"url": w.url, "events": events})
    from marsad.org import sensitive

    sensitive.alert(db, actor, "api.webhook.create", f"أضاف Webhook يرسل أحكامنا إلى {urlparse(w.url).netloc}")
    return w, secret


WEBHOOK_BLOCKED = ("هذا الرابط يشير إلى عنوان داخلي (هذا الجهاز أو الشبكة المحلية)، والبرنامج لا يرسل إليه حمايةً للشبكة. "
                   "لإرسال الأحداث إلى نظام داخلي في مؤسستك يفعّل مسؤول الخادم خيار العناوين الداخلية "
                   "(MARSAD_ALLOW_PRIVATE_FETCH=1).")


def _post(url: str, body: bytes, headers: dict) -> httpx.Response:
    """إرسال آمن: يُفحص العنوان قبل الإرسال، والاتصال بالعنوان المفحوص نفسه (لا إعادة ربط DNS)، ولا تُتبع إعادة التوجيه."""
    from marsad.monitor.fetch import _pinned_transport, check_address

    check_address(url)
    with httpx.Client(transport=_pinned_transport(), follow_redirects=False, timeout=15) as c:
        return c.post(url, content=body, headers=headers)


def sign(secret: str, ts: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()


def emit(db: Session, event: str, payload: dict) -> int:
    """يضع الحدث في صندوق الصادر لكل Webhook مشترك؛ الإرسال في الخلفية (deliver)."""
    n = 0
    for w in db.scalars(select(Webhook).where(Webhook.active.is_(True))).all():
        if event in (w.events or []):
            db.add(WebhookDelivery(webhook_id=w.id, event=event, payload={"event": event, "created_at": utcnow().isoformat(), "data": payload}))
            n += 1
    return n


def deliver(db: Session, now: datetime | None = None, limit: int = 50) -> dict:
    now = now or utcnow()
    sent = failed = 0
    rows = db.scalars(select(WebhookDelivery).where(WebhookDelivery.status == "pending", WebhookDelivery.next_at <= now)
                      .order_by(WebhookDelivery.id).limit(limit)).all()
    for d in rows:
        w = db.get(Webhook, d.webhook_id)
        if w is None or not w.active:
            d.status = "failed"
            continue
        body = json.dumps({**d.payload, "delivery_id": d.id}, ensure_ascii=False).encode()
        ts = str(int(time.time()))
        headers = {"Content-Type": "application/json; charset=utf-8", "X-Marsad-Event": d.event, "X-Marsad-Delivery": str(d.id),
                   "X-Marsad-Timestamp": ts, "X-Marsad-Signature": sign(crypto.decrypt(w.secret_enc), ts, body),
                   "User-Agent": "Marsad-Webhook/1"}
        d.attempts += 1
        from marsad.monitor.fetch import FetchError

        try:
            r = _post(w.url, body, headers)
            d.last_code = r.status_code
            ok = 200 <= r.status_code < 300
            d.last_error = "" if ok else r.text[:300]
        except FetchError as e:
            ok, d.last_code = False, 0
            d.last_error = (WEBHOOK_BLOCKED if e.code == "blocked_address" else e.message)[:300]
            if e.code == "blocked_address":
                d.attempts = len(BACKOFF_MIN)  # لن ينجح بإعادة المحاولة
        except httpx.HTTPError as e:
            ok, d.last_code, d.last_error = False, 0, e.__class__.__name__
        if ok:
            d.status, d.sent_at = "sent", now
            sent += 1
        elif d.attempts >= len(BACKOFF_MIN):
            d.status = "failed"
            failed += 1
        else:
            d.next_at = now + timedelta(minutes=BACKOFF_MIN[d.attempts])
    return {"sent": sent, "failed": failed}


def webhook_view(db: Session, w: Webhook) -> dict:
    last = db.scalars(select(WebhookDelivery).where(WebhookDelivery.webhook_id == w.id).order_by(WebhookDelivery.id.desc()).limit(10)).all()
    return {"id": w.id, "url": w.url, "events": w.events, "active": w.active, "created_at": w.created_at.isoformat(),
            "deliveries": [{"id": d.id, "event": d.event, "status": d.status, "attempts": d.attempts, "last_code": d.last_code,
                            "last_error": d.last_error, "created_at": d.created_at.isoformat()} for d in last]}


# ---------- ما لا يخرج إلى الشركاء ----------

CONFIDENTIAL_FLAGS = ("confidential", "private_people")  # في meta الشائعة


def withheld(db: Session, claims: list) -> set[int]:
    """شائعات لا تظهر في الواجهة العامة (/api/v1/claims): المرتبطة بتحقيق (دليل أو صفحة محفوظة من تحقيق)،
    والمعلّمة سرية أو «تذكر أشخاصًا عاديين». تبقى كما هي داخل البرنامج."""
    from sqlalchemy import select

    from marsad.models.claims import Evidence
    from marsad.models.tools import Snapshot

    ids = [c.id for c in claims]
    if not ids:
        return set()
    out = {c.id for c in claims if any((c.meta or {}).get(f) for f in CONFIDENTIAL_FLAGS)}
    out |= set(db.scalars(select(Evidence.claim_id).where(Evidence.claim_id.in_(ids), Evidence.case_id.is_not(None))))
    out |= set(db.scalars(select(Snapshot.claim_id).where(Snapshot.claim_id.in_(ids), Snapshot.case_id.is_not(None))))
    return out


def withheld_reasons(db: Session, claims: list) -> dict[int, str]:
    """لماذا تُحجب كل شائعة عن الشركاء، بكلمات واضحة (لمعاينة «ما يخرج إلى الشركاء»)."""
    from sqlalchemy import select

    from marsad.models.claims import Evidence
    from marsad.models.tools import Snapshot

    ids = [c.id for c in claims]
    if not ids:
        return {}
    out: dict[int, str] = {}
    for c in claims:
        m = c.meta or {}
        if m.get("confidential"):
            out[c.id] = "معلّمة سرية"
        elif m.get("private_people"):
            out[c.id] = "تذكر أشخاصًا عاديين"
    for cid in set(db.scalars(select(Evidence.claim_id).where(Evidence.claim_id.in_(ids), Evidence.case_id.is_not(None)))) | \
            set(db.scalars(select(Snapshot.claim_id).where(Snapshot.claim_id.in_(ids), Snapshot.case_id.is_not(None)))):
        out.setdefault(cid, "مرتبطة بتحقيق")
    return out


def partner_payload(db: Session, c, v, previous=None, public=None) -> dict:
    """الحكم كما يخرج إلى الشركاء (الواجهة البرمجية وWebhook): دون أسماء الصحفيين، ونص الشائعة والشرح والقائل بعد فحص
    الخصوصية الآلي (لا أرقام ولا حسابات، وتُجهَّل أسماء الأشخاص العاديين)، ومعه إشعار التصحيح إن صُحّح."""
    from marsad.claims.standards import correction_info
    from marsad.observatory import public_out

    pub = public if public is not None else public_out.public_people(db)
    out = {"claim_id": c.id, "claim": public_out.partner_text(db, c, c.text, pub),
           "speaker": public_out.partner_text(db, c, c.speaker or "", pub) if c.speaker else "", "label": v.label,
           "evidence_grade": v.evidence_grade, "explanation": public_out.partner_text(db, c, v.explanation or "", pub),
           "approved_at": v.approved_at.isoformat() if v.approved_at else None,
           "first_seen_at": c.first_seen_at.isoformat() if c.first_seen_at else None}
    if previous is not None:
        out["previous"] = {"label": previous.label, "evidence_grade": previous.evidence_grade}
    k = correction_info(db, c)
    if k is not None:
        out["correction"] = {"at": k["at"].isoformat(), "before": k["before"], "after": k["after"]}
    return out


def emit_verdict(db: Session, event: str, c, v, previous=None) -> int:
    """حدث الحكم إلى Webhook الشركاء، إلا إن كانت الشائعة محجوبة (سرية، مرتبطة بتحقيق، تذكر أشخاصًا عاديين):
    حينها يُسجَّل «حُجب عن الشركاء» في سجل العمليات ولا يخرج شيء."""
    why = withheld_reasons(db, [c]).get(c.id)
    if why:
        if db.scalar(select(Webhook.id).where(Webhook.active.is_(True)).limit(1)) is not None:
            record(db, None, "partner.withheld", "claim", str(c.id), None, {"event": event, "why": why})
        return 0
    return emit(db, event, partner_payload(db, c, v, previous))


# ---------- حصة الرمز ----------

def take_quota(db: Session, t: ApiToken, n: int = 1) -> None:
    """حد يومي لما يرسله رمز واحد (الافتراضي 200 شائعة في اليوم بتوقيت UTC).

    يُحدَّث بجملة UPDATE واحدة مشروطة بالحد: طلبان متزامنان لا يتجاوزانه معًا (PostgreSQL وSQLite)."""
    from sqlalchemy import case, update

    day = utcnow().date().isoformat()
    limit = t.daily_limit if t.daily_limit is not None else 200
    res = db.execute(update(ApiToken).where(ApiToken.id == t.id,
                                            ((ApiToken.quota_day != day) & (n <= limit)) | (ApiToken.quota_n + n <= limit))
                     .values(quota_n=case((ApiToken.quota_day == day, ApiToken.quota_n + n), else_=n), quota_day=day)
                     .execution_options(synchronize_session=False))
    if res.rowcount != 1:
        raise PermissionError(f"429|تجاوز الرمز حده اليومي ({limit} شائعة). حاول غدًا أو اطلب من المدير رفع الحد.")
    db.commit()
    db.refresh(t)
