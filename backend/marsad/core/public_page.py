"""الصفحات العامة كلها بغلاف واحد: اسم الجهة نفسه، وروابط التذييل نفسها، والعنوان العام للروابط ورموز QR.

- `shell`: صفحة HTML عربية خفيفة دون JavaScript ولا ملفات تعريف ولا خطوط خارجية، باسم غرفة الأخبار (لا اسم البرنامج)،
  وتذييل «منهجيتنا · سجل التصحيحات · أرسل لنا ما تشك فيه» بحسب ما فعّله المدير، ووسوم المعاينة (Open Graph) إن أُعطيت.
- «عنوان الصفحات العامة» (r5 B11): العنوان الذي يفتحه الجمهور (موقع الجهة أو نطاق الصفحات العامة). منه تُبنى رموز QR
  والروابط في الردود والبطاقات. دونه تُبنى من عنوان البرنامج نفسه، مع تنبيه إن كان عنوانًا داخليًا (127.0.0.1 أو شبكة خاصة).
- `unavailable`: رابط مُرسَل ثم سُحب أو أُوقف نشره يفتح صفحة عربية بسيطة لا نص JSON.
- `is_preview_bot`: برامج معاينة الروابط (واتساب، فيسبوك، إكس، تيليغرام…) لا تُعدّ مشاهدات.
"""

from __future__ import annotations

import ipaddress
import re
from html import escape
from urllib.parse import urlparse

from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

PUBLIC_CSP = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'self'; base-uri 'none'",
              "Referrer-Policy": "same-origin"}
BASE_KEY = "public.base_url"

CSS = """body{font-family:system-ui,'Noto Sans Arabic',Tahoma,sans-serif;max-width:720px;margin:24px auto;padding:0 16px;line-height:1.8;color:#18202a;background:#fff}
h1{font-size:22px;line-height:1.5}h2{font-size:17px;margin-top:24px}h3{font-size:16px;margin:14px 0 4px}a{color:#1d4ed8}
.v{font-size:20px;font-weight:700;padding:12px 14px;border-radius:10px;background:#f1f5f9;margin:8px 0}
.red{background:#fee2e2;color:#991b1b}.green{background:#dcfce7;color:#166534}.amber{background:#fef3c7;color:#92400e}
.mu{color:#5b6673;font-size:14px}label{display:block;margin-top:12px;font-weight:600}
input,textarea{width:100%;box-sizing:border-box;font:inherit;padding:8px;border:1px solid #cbd5e1;border-radius:8px}
textarea{min-height:140px}button{margin-top:16px;font:inherit;font-weight:700;padding:10px 18px;border:0;border-radius:8px;background:#0f766e;color:#fff}
.hp{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
.box{border:1px solid #e2e8f0;border-radius:10px;padding:12px 14px;margin-top:12px}article{border-bottom:1px solid #dde1e5;padding:14px 0}
code{font-size:20px;font-weight:700;letter-spacing:1px}ul.l{list-style:none;padding:0}ul.l li{border-bottom:1px solid #e2e8f0;padding:10px 0}
time{color:#5b6673;font-size:13px}footer{margin-top:32px;border-top:1px solid #e2e8f0;padding-top:12px}
.sh a{display:inline-block;margin:4px 0 4px 12px}"""


# ---------- اسم الجهة ----------

def org_name(db: Session) -> str:
    """اسم غرفة الأخبار على كل الصفحات العامة: القالب المشترك نفسه (public_out.newsroom)، لا اسم البرنامج (r5 B8)."""
    from marsad.observatory.public_out import newsroom

    return newsroom(db)["name"]


# ---------- العنوان العام ----------

def internal_host(url: str) -> bool:
    """عنوان لا يفتحه الجمهور: localhost أو 127.0.0.1 أو شبكة خاصة أو اسم دون نقطة."""
    h = (urlparse(url).hostname or "").lower()
    if not h or h in ("localhost", "0.0.0.0") or h.endswith((".local", ".lan", ".internal", ".home")) or "." not in h:
        return True
    try:
        ip = ipaddress.ip_address(h)
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
    except ValueError:
        return False


def public_base(db: Session) -> str:
    from marsad.rbac.service import get_setting

    return str(get_setting(db, BASE_KEY, "") or "").strip().rstrip("/")


def check_base(url: str) -> str:
    """يتحقق من العنوان الذي يكتبه المدير ويعيده موحّدًا، أو يرفع ValueError برسالة واضحة."""
    u = (url or "").strip().rstrip("/")
    if not u:
        return ""
    if not re.match(r"^https?://", u, re.I):
        u = "https://" + u
    p = urlparse(u)
    if not p.hostname or p.query or p.fragment or " " in u:
        raise ValueError("اكتب عنوانًا مثل https://fact.example.org (دون مسار بحث أو علامة #).")
    return f"{p.scheme.lower()}://{p.netloc.lower()}{p.path.rstrip('/')}"


def base_warning(url: str) -> str:
    if not url:
        return ("لم يُكتب «عنوان الصفحات العامة»: الروابط ورموز QR تُبنى من عنوان البرنامج الذي تفتحه الآن، "
                "وقد لا يفتحه الجمهور.")
    if internal_host(url):
        return "هذا عنوان داخلي (جهازك أو شبكة المكتب): لن يفتحه الجمهور من هواتفهم. اكتب عنوان موقعكم العام."
    if url.startswith("http://"):
        return "العنوان يبدأ بـ http: الأفضل https حتى لا تحذّر الهواتف من الصفحة."
    return ""


def abs_url(db: Session, path: str, fallback: str = "") -> str:
    """رابط كامل لصفحة عامة: من «عنوان الصفحات العامة»، وإلا من عنوان الطلب (fallback)."""
    base = public_base(db) or (fallback or "").rstrip("/")
    return f"{base}{path}" if base else path


# ---------- برامج المعاينة ----------

_BOTS = re.compile(r"whatsapp|facebookexternalhit|facebot|twitterbot|telegrambot|slackbot|discordbot|linkedinbot|skypeuripreview|"
                   r"googlebot|bingbot|applebot|embedly|pinterest|redditbot|vkshare|viber|snapchat|bot\b|crawler|spider|preview", re.I)


def is_preview_bot(ua: str) -> bool:
    return bool(_BOTS.search(ua or ""))


# ---------- الغلاف ----------

def footer_links(db: Session) -> list[tuple[str, str]]:
    from marsad.org import corrections

    out: list[tuple[str, str]] = []
    try:
        from marsad.deskx import pages

        s = pages.settings(db)
        if corrections.is_public(db):
            out.append(("سجل التصحيحات", "/public/corrections"))
        if s.get("tip_form"):
            out.append(("أرسل لنا ما تشك فيه", "/public/tip"))
    except Exception:  # noqa: BLE001 — التذييل لا يمنع عرض الصفحة
        pass
    return out


def shell(db: Session, title: str, body: str, *, og: dict | None = None, refresh: int | None = None, footer: bool = True,
          lang: str = "ar") -> str:
    """صفحة عامة كاملة. og: {title, description, url, type} لمعاينة الرابط في واتساب وإكس وتيليغرام."""
    org = org_name(db)
    head = ['<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
            '<meta name="robots" content="noindex">', f"<title>{escape(title)} — {escape(org)}</title>"]
    if refresh:
        head.append(f'<meta http-equiv="refresh" content="{int(refresh)}">')
    if og:
        head.append(f'<meta property="og:site_name" content="{escape(org)}"><meta property="og:locale" content="ar_AR">')
        for k in ("title", "description", "url", "type"):
            if og.get(k):
                head.append(f'<meta property="og:{k}" content="{escape(str(og[k])[:300])}">')
        if og.get("description"):
            head.append(f'<meta name="description" content="{escape(str(og["description"])[:300])}">')
        head.append('<meta name="twitter:card" content="summary">')
    foot = ""
    if footer:
        links = " · ".join(f'<a href="{u}">{escape(t)}</a>' for t, u in footer_links(db))
        foot = f'<footer><p class="mu">{escape(org)}</p>' + (f'<p class="mu">{links}</p>' if links else "") + "</footer>"
    d = "rtl" if lang == "ar" else "ltr"
    return (f'<!doctype html><html lang="{lang}" dir="{d}"><head>{"".join(head)}<style>{CSS}</style></head>'
            f"<body>{body}{foot}</body></html>")


def unavailable_html(db: Session) -> str:
    body = ("<h1>هذه الصفحة غير متاحة الآن</h1>"
            '<p class="mu">ربما سُحبت أو صُحّحت أو أوقفت الجهة نشرها. الرابط الذي وصلك لم يعد يعرض شيئًا.</p>')
    return shell(db, "الصفحة غير متاحة", body)


def unavailable(db: Session) -> HTMLResponse:
    """استجابة 404 بصفحة عربية مقروءة على الهاتف."""
    return HTMLResponse(unavailable_html(db), status_code=404, headers=PUBLIC_CSP)
