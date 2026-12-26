"""«صدّر الصفحات العامة» (ملفات HTML ثابتة لموقع الجهة أو استضافة مجانية) و«حزمة إعادة النشر للشركاء».

الصفحات الثابتة: HTML نفسه الذي تعرضه المسارات العامة، بروابط نسبية، في ملف ZIP واحد يُحفظ في «ملفات النقل»
باسم بقواعد التسمية. بعد كل تصحيح يظهر «لم تُرفع النسخة المصححة بعد» حتى يضغط المحرّر «رفعتها».
حزمة إعادة النشر: أحكام عامة معتمدة (نص الحقيقة أولًا بعد فحص الخصوصية، والنص البديل، وصورة المعاينة إن وُجدت،
وسطر الرخصة)، للتنزيل فقط: المدير يرسلها بنفسه، ولا يُرسل البرنامج شيئًا.
"""

from __future__ import annotations

import hashlib
import io
import re
import zipfile
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.reach import core

STATE_KEY = "reach.static_export"


def _active_pages(db: Session):
    from marsad.claims import sensitivity
    from marsad.deskx import public as dpub
    from marsad.models.claims import Claim
    from marsad.models.deskx import VerdictPage

    seen = set()
    for p in db.scalars(select(VerdictPage).where(VerdictPage.status == "active").order_by(VerdictPage.id.desc())):
        if p.claim_id in seen:
            continue
        seen.add(p.claim_id)
        c = db.get(Claim, p.claim_id)
        v = dpub.approved(c) if c else None
        if c is not None and v is not None and not sensitivity.blocks_public(db, c):
            yield c, v, p


def _rel(html: str, depth: int, tokens: dict[str, int], base: str) -> str:
    up = "../" * depth
    for tok, cid in tokens.items():
        html = html.replace(f'href="/public/v/{tok}"', f'href="{up}verdicts/{cid}.html"')
    html = html.replace('href="/public/corrections"', f'href="{up}corrections.html"')
    html = html.replace('href="/public/about"', f'href="{up}about.html"')
    if base and not core.base_is_local(base):
        html = re.sub(r'href="(/public/(?:tip|search)[^"]*)"', lambda m: f'href="{base}{m.group(1)}"', html)
    else:
        html = re.sub(r'(?: · )?<a href="/public/(?:tip|search)[^"]*">[^<]*</a>', "", html)
    html = re.sub(r'<form[^>]*action="/public/feedback[^"]*"[^>]*>.*?</form>', "", html, flags=re.S)
    return html


def _static_share(html: str, url: str, text: str) -> str:
    """في الصفحة الثابتة: روابط المشاركة مباشرة (لا عدّاد)."""
    from marsad.reach.public import NETS, share_target

    for n in NETS:
        html = re.sub(rf'href="/public/share/[a-z]+/[^"/]+/{n}"', f'href="{share_target(n, url, text).replace("&", "&amp;")}"', html)
    return html


def build_static(db: Session, user, base: str = "") -> tuple[bytes, str, dict]:
    from marsad.core import naming
    from marsad.deskx import crisis, pages
    from marsad.models.deskx import CrisisEvent
    from marsad.models.reach import Prebunk
    from marsad.reach import cards
    from marsad.reach import public as rp
    from marsad.reach.public import built, share_text

    base = core.base_url(db, base)
    if not pages.settings(db)["verdict_pages"]:
        raise ValueError("صفحات «كيف تحققنا» العامة متوقفة. يفعّلها المدير أولًا من «الإدارة ← الصفحات العامة».")
    buf = io.BytesIO()
    z = zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED)
    rows = list(_active_pages(db))
    tokens = {p.token: c.id for c, _v, p in rows}
    index, state = [], {}
    for c, v, p in rows:
        before = p.views
        html = pages.verdict_html(db, p.token)
        p.views = before  # التصدير ليس مشاهدة
        if not html or "سُحب هذا الحكم" in html:
            continue
        b = built(db, c, v)
        if b is None:
            continue
        url = f"{base}/public/v/{p.token}" if base else ""
        html = rp.decorate(db, f"/public/v/{p.token}", html, {}, base)
        html = _static_share(html, url, share_text(b, url)) if url else re.sub(r'<div class="box" data-share>.*?</div>', "", html, flags=re.S)
        z.writestr(f"verdicts/{c.id}.html", _rel(html, 1, tokens, base))
        f = cards.og_card_file(db, c)
        if f:
            z.writestr(f"cards/{c.id}.png", f[0].read_bytes())
        index.append(f'<li><a href="verdicts/{c.id}.html">{b["label_full"] or b["label"]}: {b["truth"][:120]}</a></li>')
        state[str(c.id)] = v.id
    for e in db.scalars(select(CrisisEvent).where(CrisisEvent.public_token.is_not(None))):
        from marsad.core.exports import context

        html = crisis.public_html(db, e, context(db).tz, pages._org(db))
        html = re.sub(r'<div class="box" data-share>.*?</div>', "", rp.decorate(db, f"/public/live/{e.public_token}", html, {}, base), flags=re.S)
        z.writestr(f"live/{e.id}.html", _rel(html, 1, tokens, base))
        index.append(f'<li><a href="live/{e.id}.html">{e.title}</a></li>')
    for pb in db.scalars(select(Prebunk).where(Prebunk.status == "approved")):
        html = rp.prebunk_html(db, pb.token, base)
        if html:
            html = re.sub(r'<div class="box" data-share>.*?</div>', "", html, flags=re.S)
            z.writestr(f"prebunks/{pb.id}.html", _rel(html, 1, tokens, base))
            index.append(f'<li><a href="prebunks/{pb.id}.html">تنبيه مسبق: {pb.title}</a></li>')
    try:
        from marsad.org import corrections

        if corrections.is_public(db):
            z.writestr("corrections.html", _rel(corrections.public_html(db), 0, tokens, base))
    except Exception:  # noqa: BLE001 — سجل التصحيحات اختياري في الحزمة
        pass
    about = rp.about_html(db, base)
    if about:
        z.writestr("about.html", _rel(about, 0, tokens, base))
    from html import escape

    idx = rp.shell(db, "ما تحققنا منه", "<h1>ما تحققنا منه</h1><ul>" + "".join(index) + "</ul>")
    z.writestr("index.html", _rel(idx, 0, tokens, base).replace(escape("ما تحققنا منه"), "ما تحققنا منه"))
    z.writestr("اقرأني.txt", "ارفع محتوى هذا المجلد كما هو إلى موقعكم أو إلى استضافة صفحات ثابتة مجانية.\n"
                             "الروابط داخلية نسبية. أعد التصدير والرفع بعد كل تصحيح.\n")
    z.close()
    raw = buf.getvalue()
    from marsad.core.exports import context

    name = naming.file_name("الصفحات العامة", pages._org(db), hashlib.sha256(raw).hexdigest(), utcnow().astimezone(context(db).tz), ".zip")
    rel = naming.save_copy("exports", "الصفحات العامة", name=name, raw=raw)
    from marsad.rbac.service import set_setting

    set_setting(db, STATE_KEY, {"at": utcnow().isoformat(), "verdicts": state, "uploaded_at": None, "file": rel or ""}, user)
    record(db, user, "public.static_export", "setting", STATE_KEY, None, {"pages": len(state)})
    return raw, name, {"pages": len(state), "saved": rel}


def static_status(db: Session) -> dict:
    """هل النسخة المرفوعة قديمة؟ «لم تُرفع النسخة المصححة بعد» حتى يضغط المحرّر «رفعتها»."""
    from marsad.rbac.service import get_setting

    s = get_setting(db, STATE_KEY, {}) or {}
    if not s.get("at"):
        return {"exported": False, "stale": False, "uploaded": False, "message": ""}
    now = {str(c.id): v.id for c, v, _p in _active_pages(db)}
    old = s.get("verdicts") or {}
    changed = [k for k in now if old.get(k) != now[k]] + [k for k in old if k not in now]
    uploaded = bool(s.get("uploaded_at"))
    msg = ""
    if changed:
        msg = "تغيّرت أحكام أو صُحّحت بعد آخر تصدير: صدّر الصفحات العامة من جديد ثم ارفعها."
    elif not uploaded:
        msg = "لم تُرفع النسخة المصححة بعد. ارفع الملف إلى موقعكم ثم اضغط «رفعتها»."
    return {"exported": True, "at": s["at"], "stale": bool(changed), "changed": len(changed), "uploaded": uploaded,
            "uploaded_at": s.get("uploaded_at"), "message": msg, "file": s.get("file", "")}


def mark_uploaded(db: Session, user) -> dict:
    from marsad.rbac.service import get_setting, set_setting

    s = dict(get_setting(db, STATE_KEY, {}) or {})
    if not s.get("at"):
        raise ValueError("لم تُصدَّر الصفحات العامة بعد.")
    s["uploaded_at"] = utcnow().isoformat()
    set_setting(db, STATE_KEY, s, user)
    record(db, user, "public.static_uploaded", "setting", STATE_KEY)
    return static_status(db)


def republish_kit(db: Session, user, days: int = 7, base: str = "") -> tuple[bytes, str, int]:
    """حزمة أسبوعية للشركاء من الإذاعات والمواقع المحلية: نص كل حكم عام معتمد، ونصه البديل، وصورة معاينته، وسطر الرخصة."""
    from marsad.core import naming
    from marsad.core.exports import context
    from marsad.deskx import pages
    from marsad.reach import cards
    from marsad.reach.public import built

    s = core.settings(db)
    base = core.base_url(db, base)
    since = utcnow() - timedelta(days=max(1, min(days, 60)))
    buf = io.BytesIO()
    z = zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED)
    org = pages._org(db)
    lic = f"الرخصة: {s['license']}. أعيدوا النشر مع ذكر المصدر «{org}» ورابط «كيف تحققنا»."
    n = 0
    for c, v, p in _active_pages(db):
        at = v.approved_at if v.approved_at and v.approved_at.tzinfo else (v.approved_at.replace(tzinfo=since.tzinfo) if v.approved_at else None)
        if at is None or at < since:
            continue
        b = built(db, c, v)
        if b is None:
            continue
        link = f"{base}/public/v/{p.token}" if base and not core.base_is_local(base) else ""
        text = "\n".join(x for x in [b["share"], f"كيف تحققنا: {link}" if link else "", lic] if x)
        z.writestr(f"{c.id}/نص.txt", text)
        z.writestr(f"{c.id}/نص بديل.txt", cards.alt_text(db, c))
        f = cards.og_card_file(db, c)
        if f:
            z.writestr(f"{c.id}/بطاقة.png", f[0].read_bytes())
        n += 1
    z.writestr("اقرأني.txt", f"حزمة إعادة النشر من {org}.\n{lic}\nكل نص هنا مرّ بفحص الخصوصية. لا تعدّلوا الحكم ولا الحقيقة.\n")
    z.close()
    raw = buf.getvalue()
    name = naming.file_name("حزمة إعادة النشر", org, hashlib.sha256(raw).hexdigest(), utcnow().astimezone(context(db).tz), ".zip")
    naming.save_copy("exports", "حزم الشركاء", name=name, raw=raw)
    record(db, user, "public.republish_kit", "setting", core.KEY, None, {"verdicts": n, "days": days})
    return raw, name, n
