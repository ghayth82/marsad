"""ما يُضاف إلى الصفحات العامة: معاينة المشاركة (Open Graph)، تعريف الحكم وقوة الأدلة، «أرسلها لمن أرسلها لك»،
«هل ساعدك هذا؟»، وروابط التذييل («منهجيتنا · سجل التصحيحات · أرسل لنا ما تشك فيه»)؛ والصفحات الجديدة:
«من نحن ومنهجيتنا»، «تحقق من بطاقة»، «ابحث في أحكامنا»، و«تنبيه مسبق».

كلها HTML بلا JavaScript ولا ملفات تعريف ولا طلبات خارجية، فتبقى خفيفة على الهواتف القديمة وشبكات 2G/3G.
`decorate` لا يكتب في القاعدة (يُستدعى بعد اكتمال الصفحة)؛ العدّ في مسار الصفحة نفسه (`count_view`).
"""

from __future__ import annotations

import json
import re
from html import escape
from urllib.parse import quote, urlencode

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.reach import core

FOOT_MARK = "data-reach-foot"
OG_MARK = 'property="og:title"'
VIEW = ("مشاهدة", "مشاهدتان", "مشاهدات", "مشاهدة", True)
NETS = {"wa": "واتساب", "tg": "تيليغرام", "x": "إكس", "fb": "فيسبوك"}


# ---------- الحكم ----------

def resolve_verdict(db: Session, path: str):
    """(الشائعة، الحكم الحالي، صفحة الحكم) لمسار صفحة حكم عامة نشطة، وإلا None."""
    from marsad.deskx import public as dpub
    from marsad.models.claims import Claim
    from marsad.models.deskx import VerdictPage

    m = re.match(r"^/public/(?:v|verdict|verdicts|c)/([A-Za-z0-9_\-]{6,64})/?$", path)
    if not m:
        return None
    key = m.group(1)
    p = db.scalar(select(VerdictPage).where(VerdictPage.token == key))
    if p is None:
        return None
    c = db.get(Claim, p.claim_id)
    if c is None:
        return None
    if p.status != "active":
        from marsad.deskx import pages

        p = pages.page_for(db, c)
        if p is None:
            return None
    v = dpub.approved(c)
    if v is None:
        return None
    from marsad.claims import sensitivity

    if sensitivity.blocks_public(db, c):  # تجريبية أو مرتبطة بتحقيق أو سرية (r1 #1، r3 #1)
        return None
    return c, v, p


def definition(label: str, sublabel: str = "", grade_plain: str = "") -> str:
    from marsad.claims.standards import GLOSSARY

    g = {x["term"]: x["definition"] for x in GLOSSARY}
    parts = []
    if label in g:
        parts.append(f"«{label}»: {g[label]}")
    if sublabel and sublabel in g:
        parts.append(f"«{sublabel}»: {g[sublabel]}")
    if grade_plain:
        parts.append(f"قوة الأدلة: {grade_plain}")
    return " ".join(parts)


def built(db: Session, c, v) -> dict | None:
    from marsad.observatory import public_out

    try:
        if public_out.review(db, c, v)["needs_review"]:
            return None
        return public_out.build(db, c, v)
    except (ValueError, public_out.PrivacyPending):
        return None


def share_text(b: dict, url: str) -> str:
    head = b.get("label_full") or b.get("label") or ""
    lines = [f"{head}: {b['truth']}" if b.get("truth") else head, f"يُتداول: «{b.get('claim_short') or b.get('claim')}»", url]
    return "\n".join(x for x in lines if x)


def share_target(net: str, url: str, text: str) -> str:
    if net == "wa":
        return "https://wa.me/?" + urlencode({"text": text if url in text else f"{text}\n{url}"})
    if net == "tg":
        return "https://t.me/share/url?" + urlencode({"url": url, "text": text.replace(url, "").strip()})
    if net == "x":
        return "https://x.com/intent/tweet?" + urlencode({"text": text.replace(url, "").strip()[:200], "url": url})
    return "https://www.facebook.com/sharer/sharer.php?" + urlencode({"u": url})


def share_block(scope: str, key: str, url: str) -> str:
    links = " · ".join(f'<a href="/public/share/{scope}/{escape(key)}/{n}" rel="nofollow noopener noreferrer">{ar}</a>'
                       for n, ar in NETS.items())
    copy_url = url + ("&" if "?" in url else "?") + "c=copy"
    return (f'<div class="box" data-share><h2 style="margin-top:0">أرسلها لمن أرسل لك الشائعة</h2>'
            f'<p class="mu">بهدوء ودون إحراج: قد يكون صدّقها بحسن نية.</p><p>{links}</p>'
            f'<label for="u">أو انسخ الرابط</label><input id="u" dir="ltr" readonly value="{escape(copy_url)}"></div>')


def feedback_block(scope: str, key: str, thanks: bool) -> str:
    if thanks:
        return '<div class="box green" data-feedback role="status">شكرًا لك. رأيك يصلنا رقمًا فقط، دون اسمك أو جهازك.</div>'
    where = "".join(f'<option value="{k}">{escape(v)}</option>' for k, v in core.WHERE.items())
    return f"""<form class="box" method="post" action="/public/feedback/{scope}/{escape(key)}" data-feedback>
<h2 style="margin-top:0">هل ساعدك هذا؟</h2>
<label for="wh">أين وصلتك الشائعة؟ (اختياري)</label><select id="wh" name="where" style="width:100%;font:inherit;padding:8px;border:1px solid #cbd5e1;border-radius:8px;background:#fff"><option value="">—</option>{where}</select>
<button type="submit" name="helpful" value="yes" style="min-width:96px">نعم</button> <button type="submit" name="helpful" value="no" style="min-width:96px;background:#475569">لا</button>
<p class="mu">لا نحفظ من أنت: نزيد رقمًا في عدّاد فقط.</p></form>"""


def footer_links(db: Session, here: str = "") -> str:
    from marsad.deskx import pages

    s = core.settings(db)
    links = []
    if s["about_page"] and here != "about":
        links.append('<a href="/public/about">منهجيتنا</a>')
    try:
        from marsad.org import corrections

        if corrections.is_public(db) and here != "corrections":
            links.append('<a href="/public/corrections">سجل التصحيحات</a>')
    except Exception:  # noqa: BLE001 — التذييل لا يوقف الصفحة
        pass
    ps = pages.settings(db)
    if ps.get("tip_form") and here != "tip":
        links.append('<a href="/public/tip">أرسل لنا ما تشك فيه</a>')
    if s["public_search"] and ps.get("verdict_pages") and here != "search":
        links.append('<a href="/public/search">ابحث في أحكامنا</a>')
    if not links:
        return ""
    return f'<nav class="mu" {FOOT_MARK} aria-label="روابط الجهة" style="margin-top:24px">{" · ".join(links)}</nav>'


def og_meta(*, title: str, desc: str, url: str, site: str, image: str = "", kind: str = "article") -> str:
    tags = [("og:type", kind), ("og:title", title), ("og:description", desc), ("og:locale", "ar_AR"), ("og:site_name", site)]
    if url:
        tags.append(("og:url", url))
    if image:
        tags += [("og:image", image), ("og:image:width", "1200"), ("og:image:height", "630"), ("og:image:alt", title)]
    out = "".join(f'<meta property="{k}" content="{escape(v[:300])}">' for k, v in tags if v)
    out += f'<meta name="twitter:card" content="{"summary_large_image" if image else "summary"}">'
    out += f'<meta name="description" content="{escape(desc[:300])}">'
    return out


def _inject_head(html: str, extra: str) -> str:
    if "</head>" in html:
        return html.replace("</head>", extra + "</head>", 1)
    return html.replace("<title>", extra + "<title>", 1)


def _inject_before_foot(html: str, block: str) -> str:
    for anchor in ("<h2>هل وجدت خطأ؟</h2>", '<p class="mu" style="margin-top:32px">', "</body>"):
        if anchor in html:
            return html.replace(anchor, block + anchor, 1)
    return html + block


def _inject_foot(html: str, block: str) -> str:
    if not block or FOOT_MARK in html:
        return html
    if block.startswith("<nav"):  # لا رابط مكرر: ما في الصفحة أصلًا لا يُعاد في التذييل
        links = [(u, t) for u, t in re.findall(r'<a href="([^"]+)">([^<]+)</a>', block) if f'href="{u}"' not in html]
        if not links:
            return html
        block = f'<nav class="mu" {FOOT_MARK} aria-label="روابط الجهة" style="margin-top:24px">' + " · ".join(
            f'<a href="{u}">{t}</a>' for u, t in links) + "</nav>"
    if "</footer>" in html and block.startswith("<nav"):  # الغلاف العام الواحد: الروابط الإضافية داخل تذييله
        links = re.findall(r'<a href="([^"]+)">([^<]+)</a>', block)
        extra = [f'<a href="{u}">{t}</a>' for u, t in links if f'href="{u}"' not in html]
        if not extra:
            return html
        return html.replace("</footer>", f'<p class="mu" {FOOT_MARK}>{" · ".join(extra)}</p></footer>', 1)
    if "</body>" in html:
        return html.replace("</body>", block + "</body>", 1)
    if "</html>" in html:
        return html.replace("</html>", block + "</html>", 1)
    return html + block


def card_path(c) -> str:
    return ((c.meta or {}).get("og_card") or {}).get("rel", "")


def decorate_verdict(db: Session, html: str, c, v, p, base: str, path: str, thanks: bool = False) -> str:
    from marsad.observatory import public_out

    b = built(db, c, v)
    if b is None or "سُحب هذا الحكم" in html:
        return html
    s = core.settings(db)
    url = f"{base}{path}"
    img = f"{base}/public/card/{p.token}.png" if card_path(c) and ((c.meta or {}).get("og_card") or {}).get("verdict_id") == v.id else ""
    if OG_MARK not in html:
        title = f"{b['label_full'] or b['label']}: {public_out.cut(b['truth'], 90)}" if b["truth"] else (b["label_full"] or b["label"])
        desc = " ".join(x for x in [b["truth"], f"يُتداول: «{b['claim_short']}»"] if x)
        html = _inject_head(html, og_meta(title=title, desc=desc, url=url, site=b["org"], image=img))
    elif img and 'property="og:image"' not in html:
        html = html.replace('<meta name="twitter:card" content="summary">', "", 1)
        html = _inject_head(html, f'<meta property="og:image" content="{escape(img)}"><meta property="og:image:width" content="1200">'
                                  f'<meta property="og:image:height" content="630"><meta name="twitter:card" content="summary_large_image">')
    if s["index"]:
        html = html.replace('<meta name="robots" content="noindex">', "", 1)
        from marsad.claims import standards

        try:
            cr = standards.claimreview(db, c)
        except Exception:  # noqa: BLE001 — ClaimReview اختياري هنا
            cr = None
        if cr:
            cr["url"] = url
            js = json.dumps(cr, ensure_ascii=False).replace("</", "<\\/")
            html = _inject_head(html, f'<script type="application/ld+json">{js}</script>')
    d = definition(v.label, v.sublabel or "", "" if "قوة الأدلة:" in html else b.get("grade_plain", ""))
    if d and "data-def" not in html:
        m = re.search(r'<(p|h1) class="v[^"]*">.*?</(?:p|h1)>', html, re.S)
        if m:
            html = html[: m.end()] + f'<p class="mu" data-def>{escape(d)}</p>' + html[m.end():]
    blocks = ""
    if s["share_links"] and "data-share" not in html:
        blocks += share_block("v", p.token, url)
    if s["feedback"] and "data-feedback" not in html:
        blocks += feedback_block("v", p.token, thanks)
    if blocks:
        html = _inject_before_foot(html, blocks)
    return html


def decorate_live(db: Session, html: str, e, base: str, path: str) -> str:
    s = core.settings(db)
    url = f"{base}{path}"
    if OG_MARK not in html:
        from marsad.deskx import pages

        desc = " ".join((e.known or "").split())[:200] or "صفحة متجددة: كل سطر فيها راجعه محرّر قبل نشره."
        html = _inject_head(html, og_meta(title=e.title, desc=desc, url=url, site=pages._org(db)))
    if s["share_links"] and "data-share" not in html and e.public_token:
        html = _inject_foot(html.replace(FOOT_MARK, "data-x"), share_block("live", e.public_token, url))
    return html


def decorate(db: Session, path: str, html: str, query: dict, base: str) -> str:
    """يُستدعى لكل صفحة HTML عامة بعد بنائها (قراءة فقط)."""
    if not path.startswith("/public/"):
        return html
    here = ""
    try:
        r = resolve_verdict(db, path)
        if r is not None:
            html = decorate_verdict(db, html, *r, base=base, path=path, thanks=bool(query.get("thanks")))
        elif path.startswith("/public/live/"):
            from marsad.models.deskx import CrisisEvent

            e = db.scalar(select(CrisisEvent).where(CrisisEvent.public_token == path.rsplit("/", 1)[-1][:64]))
            if e is not None:
                html = decorate_live(db, html, e, base, path)
        elif path.startswith("/public/tip"):
            here = "tip"
            if OG_MARK not in html:
                from marsad.deskx import pages

                html = _inject_head(html, og_meta(title="أرسل لنا ما تشك فيه", kind="website", url=f"{base}/public/tip", site=pages._org(db),
                                                  desc="خبر أو رابط أو صورة وصلتك وتشك في صحتها؟ أرسلها، وسيصلك رقم متابعة تعرف به النتيجة."))
        elif path.startswith("/public/bulletins"):
            html = _inject_foot(html, prebunk_section(db))
            if OG_MARK not in html:
                from marsad.deskx import pages

                t = re.search(r"<title>(.*?)</title>", html, re.S)
                html = _inject_head(html, og_meta(title=re.sub(r"<[^>]+>", "", t.group(1)) if t else "النشرة", kind="website",
                                                  desc="ما تحققنا منه: الحكم والحقيقة أولًا.", url=f"{base}{path}", site=pages._org(db)))
        elif path.startswith("/public/corrections"):
            here = "corrections"
        elif path.startswith("/public/about"):
            here = "about"
        elif path.startswith("/public/search"):
            here = "search"
        html = _inject_foot(html, footer_links(db, here))
    except Exception:  # noqa: BLE001 — الإضافات لا تكسر الصفحة العامة أبدًا
        import logging

        logging.getLogger("marsad.reach").exception("تعذّرت إضافات الصفحة العامة %s", path)
        return html
    return html


def prebunk_section(db: Session) -> str:
    """في النشرة العامة: «شائعات متوقعة هذا الموسم» من التنبيهات المسبقة المعتمدة."""
    from marsad.reach import prebunk as pb

    rows = pb.season_section(db)
    if not rows:
        return ""
    items = "".join(f'<li><a href="/public/p/{escape(p.token)}">{escape(p.title)}</a></li>' for p in rows if p.token)
    return f'<section data-prebunks><h2>شائعات متوقعة هذا الموسم</h2><ul>{items}</ul></section>' if items else ""


def count_verdict(db: Session, request, token: str) -> None:
    r = resolve_verdict(db, f"/public/v/{token}")
    if r is not None:
        count_view(db, request, "verdict", r[0].id)


def tip_suggestions_page(db: Session, text: str, link: str = "", contact: str = "") -> str | None:
    """نموذج البلاغ نفسه وفوقه «قد تكون هذه هي» (أحكام منشورة تشبه ما كُتب)، وزر «لا، أرسلها» يرسله كما هو."""
    from marsad.deskx import pages
    from marsad.reach import search as rs

    block = rs.tip_suggestions(db, text)
    if not block:
        return None
    html = pages.tip_form_html(db, "", {"text": text, "link": link, "contact": contact})
    html = html.replace('<form method="post" action="/public/tip"', block + '<form method="post" action="/public/tip"', 1)
    html = html.replace('<button type="submit">أرسل البلاغ</button>',
                        '<input type="hidden" name="confirm" value="1"><button type="submit">لا، أرسلها</button>', 1)
    return html


def count_view(db: Session, request, scope: str, ref: int) -> None:
    """في مسار الصفحة نفسه وقبل حفظه: مشاهدة واحدة (دون الروبوتات ومعاينات الروابط ومن دخل البرنامج)، وقناة الوصول ?c=."""
    from marsad.api.deps import SESSION_COOKIE

    try:
        if core.is_bot(request.headers.get("user-agent", "")) or request.cookies.get(SESSION_COOKIE):
            return
        core.bump(db, scope, ref, "view")
        ch = (request.query_params.get("c") or "")[:8]
        if ch in core.CHANNELS:
            core.bump(db, scope, ref, f"via_{ch}")
    except Exception:  # noqa: BLE001 — العدّ لا يمنع العرض
        pass


# ---------- صفحات جديدة ----------

def shell(db: Session, title: str, body: str, *, desc: str = "", url: str = "", here: str = "") -> str:
    try:
        from marsad.core.public_page import shell as common

        html = common(db, title, body, og={"title": title, "description": desc or title, "url": url, "type": "website"})
    except (ImportError, TypeError):
        from marsad.deskx import pages

        org = pages._org(db)
        html = pages._shell(title, body, org)
        html = _inject_head(html, og_meta(title=title, desc=desc or title, url=url, site=org, kind="website"))
    return _inject_foot(html, footer_links(db, here))


def about_html(db: Session, base: str = "") -> str | None:
    """«من نحن ومنهجيتنا»: حقول صفحة الشفافية كما يكتبها المدير، وتعريف كل حكم، ودرجات الأدلة، وأعداد الوصول الشهرية."""
    from marsad.api import claims_standards as cs
    from marsad.claims.standards import GLOSSARY
    from marsad.observatory.public_out import GRADE_PLAIN
    from marsad.rbac.service import get_setting

    if not core.settings(db)["about_page"]:
        return None
    saved = get_setting(db, cs.TRANSPARENCY_KEY, {}) or {}
    parts = ["<h1>من نحن ومنهجيتنا</h1>"]
    gen = getattr(cs, "methodology_text", None)
    for k, label in cs.TRANSPARENCY_FIELDS:
        v = saved.get(k) if saved.get(k) is not None else cs.TRANSPARENCY_DEFAULTS.get(k, "")
        if k == "methodology" and callable(gen) and not saved.get(k):
            try:
                v = gen(db) or v
            except Exception:  # noqa: BLE001 — النص المحفوظ يكفي
                pass
        if isinstance(v, str) and v.strip():
            parts.append(f"<h2>{escape(label)}</h2>" + "".join(f"<p>{escape(x)}</p>" for x in v.split("\n") if x.strip()))
    parts.append("<h2>ماذا تعني أحكامنا</h2><dl>" + "".join(
        f"<dt><strong>{escape(g['term'])}</strong></dt><dd>{escape(g['definition'])}</dd>" for g in GLOSSARY if g["kind"] == "core") + "</dl>")
    parts.append("<h2>أوصاف ترافق الحكم</h2><dl>" + "".join(
        f"<dt><strong>{escape(g['term'])}</strong></dt><dd>{escape(g['definition'])}</dd>" for g in GLOSSARY if g["kind"] == "sub") + "</dl>")
    parts.append("<h2>قوة الأدلة</h2><ul>" + "".join(f"<li>{escape(v)}</li>" for v in GRADE_PLAIN.values()) + "</ul>")
    rows = core.month_totals(db)
    if rows:
        from marsad.core.arabic import count_ar

        def month_ar(m: str) -> str:
            y, mm = m.split("-")
            return f"{int(mm)}/{y}"

        parts.append("<h2>وصول صفحات أحكامنا</h2><p class='mu'>أعداد مجمّعة فقط: لا نحفظ من زار ولا من ضغط.</p><ul>" + "".join(
            f"<li>{month_ar(r['month'])}: {count_ar(r['views'], VIEW, zero='لا مشاهدات')}"
            f" · ساعدهم: {r['yes']} · لم يساعدهم: {r['no']} · مشاركات: {r['shares']}</li>" for r in rows) + "</ul>")
    return shell(db, "من نحن ومنهجيتنا", "".join(parts), desc="من نحن، وكيف نختار الشائعات ونتحقق منها ونصحّح أخطاءنا، وماذا تعني أحكامنا.",
                 url=f"{base}/public/about", here="about")


def check_html(db: Session, code: str) -> str:
    """«تحقق من بطاقة»: هل البطاقة صادرة عنّا، وما الحكم الحالي."""
    from marsad.core.arabic import date_ar
    from marsad.core.exports import context
    from marsad.deskx import public as dpub
    from marsad.models.claims import Claim, Verdict
    from marsad.models.reach import CardCode

    form = ('<form method="get" action="/public/check"><label for="k">رمز التحقق المكتوب على البطاقة</label>'
            '<input id="k" name="code" dir="ltr" maxlength="12" placeholder="7K3-Q9X"><button type="submit">تحقق</button></form>')
    body = "<h1>تحقق من بطاقة</h1><p>على كل بطاقة نتيجة ننشرها «رمز التحقق». اكتبه هنا لتعرف إن كانت البطاقة صادرة عنّا فعلًا.</p>"
    code = re.sub(r"[^A-Z0-9-]", "", (code or "").upper())[:12]
    if code:
        k = db.scalar(select(CardCode).where(CardCode.code == code))
        c = db.get(Claim, k.claim_id) if k else None
        if k is None or c is None:
            body += "<p class='box red' role='alert'><strong>لا نعرف هذه البطاقة.</strong> قد يكون الرمز مكتوبًا خطأ، أو تكون البطاقة مزوّرة.</p>"
        else:
            tz = context(db).tz
            cur = dpub.approved(c)
            old = db.get(Verdict, k.verdict_id) if k.verdict_id else None
            b = built(db, c, cur) if cur else None
            line = f"هذه البطاقة صادرة عنّا في {date_ar(k.created_at.astimezone(tz))}."
            if b is None:
                body += f"<p class='box amber'>{escape(line)} الحكم الذي تحمله لم يعد منشورًا.</p>"
            else:
                now = f"الحكم الحالي: {b['label_full'] or b['label']}" + (f" — {b['truth']}" if b["truth"] else "")
                changed = old is not None and cur is not None and old.id != cur.id and (old.label != cur.label)
                body += (f"<p class='box green'><strong>{escape(line)}</strong></p><p>{escape(now)}</p>"
                         + (f"<p class='box amber'>صُحّح الحكم بعد صدور هذه البطاقة: كان «{escape(old.label)}».</p>" if changed else ""))
    return shell(db, "تحقق من بطاقة", body + form, desc="هل البطاقة صادرة عن الجهة فعلًا؟ اكتب رمز التحقق المكتوب عليها.")


def prebunk_html(db: Session, token: str, base: str = "") -> str | None:
    from marsad.models.reach import Prebunk
    from marsad.reach import prebunk as pb

    p = db.scalar(select(Prebunk).where(Prebunk.token == token[:64], Prebunk.status == "approved"))
    if p is None:
        return None
    t = pb.TECH.get(p.technique)
    body = [f'<p class="mu">تنبيه مسبق</p><h1>{escape(p.title)}</h1>']
    body += [f"<p>{escape(x)}</p>" for x in pb.public_text(db, p.text).split("\n") if x.strip()]
    if t:
        body.append(f'<div class="box"><h2 style="margin-top:0">الحيلة: {escape(t["name"])}</h2><p>{escape(t["explain"])}</p>'
                    f'<p><strong>كيف تتحقق بنفسك في دقيقة:</strong> {escape(t["check"])}</p></div>')
    if p.tip.strip():
        body.append(f'<p><strong>نصيحتنا:</strong> {escape(pb.public_text(db, p.tip))}</p>')
    url = f"{base}/public/p/{p.token}"
    if core.settings(db)["share_links"]:
        body.append(share_block("p", p.token, url))
    return shell(db, p.title, "".join(body), desc=pb.public_text(db, p.text)[:200], url=url)


def search_html(db: Session, q: str, base: str = "") -> str | None:
    from marsad.reach import search as rs

    if not rs.enabled(db):
        return None
    q = (q or "").strip()[:200]
    body = ["<h1>ابحث في أحكامنا</h1><p>اكتب ما وصلك، فنعرض ما تحققنا منه من قبل ونشرناه. لا نولّد أي نص: نعرض أحكامنا المنشورة كما هي.</p>",
            f'<form method="get" action="/public/search"><label for="q">ما الذي وصلك؟</label><input id="q" name="q" value="{escape(q)}" maxlength="200">'
            '<button type="submit">ابحث</button></form>']
    if q:
        rows = rs.matches(db, q, 8)
        body.append(rs.render(rows) if rows else "<p class='box'>لم نجد حكمًا منشورًا يطابق ما كتبت. "
                    + ('<a href="/public/tip">أرسله لنا لنتحقق منه</a>.' if _tip_on(db) else "") + "</p>")
    return shell(db, "ابحث في أحكامنا", "".join(body), desc="هل تحققنا من هذا من قبل؟ ابحث في أحكامنا المنشورة.", url=f"{base}/public/search",
                 here="search")


def _tip_on(db: Session) -> bool:
    from marsad.deskx import pages

    return bool(pages.settings(db).get("tip_form"))


def share_resolve(db: Session, scope: str, key: str, net: str, base: str) -> str | None:
    """رابط الشبكة الاجتماعية للمشاركة (ويُعدّ ضغط «شارك» رقمًا فقط)."""
    from marsad.models.deskx import CrisisEvent
    from marsad.models.reach import Prebunk

    if net not in NETS:
        return None
    if scope == "v":
        r = resolve_verdict(db, f"/public/v/{key}")
        if r is None:
            return None
        c, v, p = r
        b = built(db, c, v)
        if b is None:
            return None
        url = f"{base}/public/v/{p.token}?c={net}"
        core.bump(db, "verdict", c.id, f"share_{net}")
        return share_target(net, url, share_text(b, url))
    if scope == "live":
        e = db.scalar(select(CrisisEvent).where(CrisisEvent.public_token == key[:64]))
        if e is None:
            return None
        url = f"{base}/public/live/{e.public_token}?c={net}"
        core.bump(db, "live", e.id, f"share_{net}")
        return share_target(net, url, f"{e.title}\nما نعرفه حتى الآن، وكل سطر راجعه محرّر:\n{url}")
    if scope == "p":
        p = db.scalar(select(Prebunk).where(Prebunk.token == key[:64], Prebunk.status == "approved"))
        if p is None:
            return None
        from marsad.reach import prebunk as pb

        url = f"{base}/public/p/{p.token}?c={net}"
        core.bump(db, "prebunk", p.id, f"share_{net}")
        return share_target(net, url, f"{p.title}\n{pb.public_text(db, p.text)[:300]}\n{url}")
    return None


def feedback(db: Session, scope: str, key: str, helpful: str, where: str) -> str | None:
    """يزيد العدّاد فقط، ويرجع رابط الصفحة للعودة إليها."""
    if scope != "v":
        return None
    r = resolve_verdict(db, f"/public/v/{key}")
    if r is None:
        return None
    c, _v, p = r
    if helpful in ("yes", "no"):
        core.bump(db, "verdict", c.id, f"helpful_{helpful}")
    if where in core.WHERE:
        core.bump(db, "verdict", c.id, f"where_{where}")
    return f"/public/v/{quote(p.token)}?thanks=1"
