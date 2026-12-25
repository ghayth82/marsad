"""«مواقع يديرها الطرف نفسه؟» (r1 N5): معرّفات التحليلات والإعلانات والتحقق المشتركة بين صفحات المواقع الرئيسية.

مؤشر داخلي فقط، يظهر في «تقييم المواقع» وفي التحقيقات، ولا يُنشر أبدًا (لا تقييم علني لأي موقع).
تُهمل القيم الشائعة (معرّفات الشبكات والاستضافات المشتركة)، ولا يكفي المؤشر وحده للحكم.
"""

from __future__ import annotations

import re
import ssl
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.db import utcnow
from marsad.models.reach import SiteSignal

PATTERNS: list[tuple[str, re.Pattern]] = [
    ("ga", re.compile(r"\b(UA-\d{4,10}-\d{1,4}|G-[A-Z0-9]{8,12})\b")),
    ("gtm", re.compile(r"\b(GTM-[A-Z0-9]{5,9})\b")),
    ("adsense", re.compile(r"\b(ca-pub-\d{10,20}|pub-\d{10,20})\b")),
    ("pixel", re.compile(r"fbq\(\s*['\"]init['\"]\s*,\s*['\"](\d{10,20})['\"]")),
    ("verify", re.compile(r"<meta[^>]+name=['\"](?:google-site-verification|facebook-domain-verification|yandex-verification|"
                          r"msvalidate\.01|p:domain_verify)['\"][^>]+content=['\"]([A-Za-z0-9_\-]{8,90})['\"]", re.I)),
    ("verify", re.compile(r"<meta[^>]+content=['\"]([A-Za-z0-9_\-]{8,90})['\"][^>]+name=['\"](?:google-site-verification|"
                          r"facebook-domain-verification|yandex-verification)['\"]", re.I)),
]
KIND_AR = {"ga": "Google Analytics", "gtm": "Google Tag Manager", "adsense": "حساب إعلانات AdSense", "pixel": "Meta Pixel",
           "verify": "رمز التحقق من ملكية الموقع", "cert": "شهادة أمان مشتركة"}
IGNORE = {"pub-0000000000000000", "ca-pub-0000000000000000", "G-XXXXXXXXXX", "UA-000000-1", "GTM-XXXXXX"}
CDN_SANS = ("cloudflaressl.com", "sni.cloudflaressl.com", "wordpress.com", "wpengine.com", "blogspot.com", "squarespace.com",
            "wixsite.com", "shopify.com", "github.io", "netlify.app", "vercel.app", "akamaized.net", "fastly.net", "azureedge.net")


def extract(html: str) -> list[tuple[str, str]]:
    out = []
    for kind, rx in PATTERNS:
        for m in rx.finditer(html or ""):
            v = m.group(1)
            if v and v not in IGNORE:
                out.append((kind, "ca-pub-" + v[4:] if v.startswith("pub-") else v))
    return list(dict.fromkeys(out))


def cert_names(host: str, port: int = 443, timeout: float = 6.0) -> list[str]:
    """أسماء الشهادة البديلة (SAN) دون اسم الموقع نفسه ودون شبكات التوزيع المشتركة."""
    import socket

    from marsad.monitor.fetch import check_address

    check_address(f"https://{host}/")
    ctx = ssl.create_default_context()
    with socket.create_connection((host, port), timeout=timeout) as s, ctx.wrap_socket(s, server_hostname=host) as t:
        cert = t.getpeercert() or {}
    names = [v for k, v in cert.get("subjectAltName", ()) if k == "DNS"]
    base = host.lower().removeprefix("www.")
    return [n.lower().lstrip("*.") for n in names if base not in n.lower() and not any(n.lower().endswith(c) for c in CDN_SANS)][:30]


def record_signals(db: Session, outlet_id: int, html: str, sans: list[str] | None = None) -> int:
    pairs = extract(html) + [("cert", n) for n in (sans or [])]
    n = 0
    for kind, value in pairs:
        row = db.scalar(select(SiteSignal).where(SiteSignal.outlet_id == outlet_id, SiteSignal.kind == kind, SiteSignal.value == value[:200]))
        if row is None:
            db.add(SiteSignal(outlet_id=outlet_id, kind=kind, value=value[:200]))
            n += 1
        else:
            row.seen_at = utcnow()
    db.flush()
    return n


def scan(db: Session, outlet_ids: list[int] | None = None, limit: int = 60) -> dict:
    """يفتح الصفحة الرئيسية لكل موقع (بالأداة الآمنة نفسها للرصد) ويستخرج المعرّفات. يضغطه الصحفي."""
    from urllib.parse import urlparse

    from marsad.models.monitoring import Outlet
    from marsad.monitor import fetch

    q = select(Outlet).order_by(Outlet.id)
    if outlet_ids:
        q = q.where(Outlet.id.in_(outlet_ids))
    done, errors, added = 0, 0, 0
    for o in db.scalars(q.limit(limit)):
        home = (o.website or "").strip()
        if home and not home.startswith(("http://", "https://")):
            home = "https://" + home
        if not home:
            continue
        try:
            r = fetch.get(home, max_bytes=2 * 1024 * 1024)
            html, _enc = fetch.decode_bytes(r.content, r.headers.get("content-type", ""))
            sans = []
            try:
                sans = cert_names(urlparse(str(r.url)).hostname or "")
            except Exception:  # noqa: BLE001 — الشهادة مؤشر إضافي
                sans = []
            added += record_signals(db, o.id, html, sans)
            done += 1
        except Exception:  # noqa: BLE001 — موقع لا يُفتح لا يوقف البقية
            errors += 1
    return {"checked": done, "errors": errors, "new": added}


def groups(db: Session) -> list[dict]:
    """مجموعات المواقع التي تشترك في معرّف واحد على الأقل."""
    from marsad.models.monitoring import Outlet

    by: dict[tuple[str, str], set[int]] = defaultdict(set)
    for s in db.scalars(select(SiteSignal)):
        by[(s.kind, s.value)].add(s.outlet_id)
    shared = {k: v for k, v in by.items() if len(v) >= 2 and len(v) <= 25}  # قيمة عند كثير من المواقع: غالبًا شبكة مشتركة
    names = dict(db.execute(select(Outlet.id, Outlet.name)).all())
    out = []
    for (kind, value), ids in sorted(shared.items(), key=lambda x: (-len(x[1]), x[0])):
        out.append({"kind": kind, "kind_ar": KIND_AR.get(kind, kind), "value": value, "outlets": [{"id": i, "name": names.get(i, f"موقع {i}")} for i in sorted(ids)],
                    "strength": "مؤشر قوي" if kind in ("adsense", "ga", "pixel", "verify") else "مؤشر"})
    return out
