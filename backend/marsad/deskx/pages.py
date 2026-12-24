"""الصفحات العامة لأدوات المكتب: صفحة «كيف تحققنا» لكل حكم منشور، ونموذج البلاغات العام.

كلتاهما متوقفة افتراضيًا ويفعّلها المدير. صفحات HTML بسيطة دون JavaScript ولا ملفات تعريف (cookies) ولا عدّاد زوار
يحفظ عنوانًا، بسياسة أمان تمنع تحميل أي شيء من خارجها.

صفحة الحكم: تُنشأ فقط حين يضغط المحرّر «انشر صفحة الحكم»، برابط لا يُخمَّن. فيها الحكم أولًا، و«كيف تحققنا» المعتمد،
وروابط المصادر العامة فقط، والتاريخ، واسم الجهة، ورابط التصحيحات وقناة البلاغات. لا أسماء صحفيين ولا تقييم مواقع.
إن سُحبت أو صُحّح الحكم بعدها تقول «سُحب هذا الحكم أو صُحّح».

نموذج البلاغات: نص ورابط وصورة واحدة على الأكثر، بحد للمحاولات من كل جهاز (في الذاكرة فقط، دون حفظ عنوانه)،
وحقل خفي يصطاد البرامج الآلية، ورقم متابعة. وسيلة التواصل اختيارية وتُحفظ مشفّرة 90 يومًا مثل تيليغرام.
البلاغ يصل صندوق البلاغات نفسه، والرد يظهر في صفحة المتابعة بعد أن يضغط المحرّر.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from html import escape

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.models import User
from marsad.models.claims import Claim
from marsad.models.deskx import VerdictPage
from marsad.rbac.service import get_setting, set_setting

PAGES_KEY = "public_pages"  # {"verdict_pages": bool, "tip_form": bool}
CSP = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'self'; base-uri 'none'",
       "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}
TIP_TEXT_MAX = 4000
TIP_IMAGE_MAX = 8 * 1024 * 1024
TIP_PER_HOUR = 5
TIP_PER_DAY = 20
LOOKUP_PER_HOUR = 60
_RL: dict[str, list[float]] = {}
_RL_LOCK = threading.Lock()
_SALT = secrets.token_hex(16)  # يتغير مع كل تشغيل: بصمة الجهاز لا تُربط بشيء بعد إعادة التشغيل


class PageError(ValueError):
    pass


def settings(db: Session) -> dict:
    s = get_setting(db, PAGES_KEY, {}) or {}
    return {"verdict_pages": bool(s.get("verdict_pages")), "tip_form": bool(s.get("tip_form"))}


def save_settings(db: Session, actor, **changes) -> dict:
    s = settings(db)
    for k, v in changes.items():
        if k in s and v is not None:
            s[k] = bool(v)
    set_setting(db, PAGES_KEY, s, actor)
    db.flush()
    return s


def rate_ok(ip: str, bucket: str, per_hour: int, per_day: int | None = None) -> bool:
    """حد المحاولات لكل جهاز في الذاكرة. يُحفظ بصمة العنوان مع ملح عشوائي، لا العنوان."""
    key = bucket + ":" + hashlib.sha256((_SALT + (ip or "?")).encode()).hexdigest()[:20]
    now = time.time()
    with _RL_LOCK:
        if len(_RL) > 50000:
            for k in [k for k, v in _RL.items() if not v or now - v[-1] > 86400]:
                _RL.pop(k, None)
        hits = [t for t in _RL.get(key, []) if now - t < 86400]
        if sum(1 for t in hits if now - t < 3600) >= per_hour or (per_day and len(hits) >= per_day):
            _RL[key] = hits
            return False
        hits.append(now)
        _RL[key] = hits
    return True


def _shell(title: str, body: str, org: str) -> str:
    return f"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>{escape(title)} — {escape(org)}</title>
<style>body{{font-family:system-ui,'Noto Sans Arabic',Tahoma,sans-serif;max-width:720px;margin:24px auto;padding:0 16px;line-height:1.8;color:#18202a;background:#fff}}
h1{{font-size:22px}}h2{{font-size:17px;margin-top:24px}}.v{{font-size:20px;font-weight:700;padding:12px 14px;border-radius:10px;background:#f1f5f9}}
.red{{background:#fee2e2;color:#991b1b}}.green{{background:#dcfce7;color:#166534}}.amber{{background:#fef3c7;color:#92400e}}
.mu{{color:#64748b;font-size:14px}}label{{display:block;margin-top:12px;font-weight:600}}input,textarea{{width:100%;box-sizing:border-box;font:inherit;padding:8px;border:1px solid #cbd5e1;border-radius:8px}}
textarea{{min-height:140px}}button{{margin-top:16px;font:inherit;font-weight:700;padding:10px 18px;border:0;border-radius:8px;background:#0f766e;color:#fff}}
.hp{{position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden}}.box{{border:1px solid #e2e8f0;border-radius:10px;padding:12px 14px;margin-top:12px}}
code{{font-size:20px;font-weight:700;letter-spacing:1px}}</style></head><body>{body}
<p class="mu" style="margin-top:32px">{escape(org)}</p></body></html>"""


def _org(db: Session) -> str:
    """اسم الجهة نفسه الذي يظهر في الردود والبطاقات (القالب المشترك)، وإلا الاسم المعروض."""
    try:
        from marsad.observatory.public_out import newsroom

        return newsroom(db)["name"]
    except (ImportError, KeyError):
        from marsad.core.branding import org_display_name

        return org_display_name(db)


# ---------- صفحة الحكم ----------

def page_for(db: Session, c: Claim) -> VerdictPage | None:
    return db.scalars(select(VerdictPage).where(VerdictPage.claim_id == c.id, VerdictPage.status == "active")
                      .order_by(VerdictPage.id.desc())).first()


def publish(db: Session, actor: User, c: Claim) -> VerdictPage:
    from marsad.deskx import public

    if not settings(db)["verdict_pages"]:
        raise PageError("صفحات «كيف تحققنا» العامة متوقفة. يفعّلها المدير من «الإدارة ← الصفحات العامة».")
    v = public.approved(c)
    if v is None:
        raise PageError("الصفحة العامة لأحكام الشائعات المعتمدة فقط.")
    if (c.meta or {}).get("confidential") or _in_confidential_case(db, c):
        raise PageError("الشائعة مرتبطة بتحقيق سري، فلا تُنشر لها صفحة عامة.")
    public.build(db, c)  # يرفع NotReviewed إن لم تُراجَع الخصوصية
    p = page_for(db, c)
    if p is not None and p.verdict_id == v.id:
        return p
    if p is not None:
        p.status, p.revoked_at, p.revoked_by = "revoked", utcnow(), actor.id
    p = VerdictPage(claim_id=c.id, verdict_id=v.id, token=secrets.token_urlsafe(24), created_by=actor.id)
    db.add(p)
    db.flush()
    record(db, actor, "verdict_page.publish", "claim", str(c.id), None, {"page": p.id, "verdict_id": v.id})
    return p


def revoke(db: Session, actor: User, c: Claim) -> None:
    p = page_for(db, c)
    if p is None:
        raise PageError("لا صفحة منشورة لهذه الشائعة.")
    p.status, p.revoked_at, p.revoked_by = "revoked", utcnow(), actor.id
    db.flush()
    record(db, actor, "verdict_page.revoke", "claim", str(c.id), None, {"page": p.id})


def _in_confidential_case(db: Session, c: Claim) -> bool:
    return bool((c.meta or {}).get("case_id"))


def _sources(c: Claim) -> list[tuple[str, str]]:
    """روابط المصادر العامة فقط: لا ملفات، ولا ملاحظات، ولا أدلة سرية أو داخلية."""
    from marsad.claims.standards import public_url_ok

    out = []
    for e in c.evidence:
        d = e.data or {}
        if e.kind not in ("link", "official", "item") or d.get("confidential") or d.get("withheld") or d.get("internal"):
            continue
        if e.url and public_url_ok(e.url):
            out.append((e.title or e.url, e.url))
    return list(dict.fromkeys(out))[:15]


def page_view(db: Session, p: VerdictPage) -> dict:
    return {"active": p.status == "active", "path": f"/public/v/{p.token}", "views": p.views,
            "created_at": p.created_at.isoformat(), "verdict_id": p.verdict_id}


def verdict_html(db: Session, token: str) -> str | None:
    from marsad.deskx import public

    if not settings(db)["verdict_pages"]:
        return None
    p = db.scalar(select(VerdictPage).where(VerdictPage.token == token))
    if p is None:
        return None
    org = _org(db)
    c = db.get(Claim, p.claim_id)
    cur = public.approved(c) if c else None
    corr = '<p><a href="/public/corrections">سجل التصحيحات</a></p>'
    if p.status != "active" or c is None or cur is None or cur.id != p.verdict_id:
        body = ("<h1>سُحب هذا الحكم أو صُحّح</h1><p>لم تعد هذه الصفحة تعرض الحكم الحالي. "
                "إن كان الحكم قد صُحّح فستجد التصحيح في سجل التصحيحات.</p>" + corr)
        return _shell("سُحب هذا الحكم أو صُحّح", body, org)
    try:
        b = public.build(db, c)
    except (public.NotReviewed, ValueError):
        return _shell("الصفحة غير متاحة الآن", "<h1>الصفحة غير متاحة الآن</h1>", org)
    tone = {"مفبرك": "red", "مضلل": "red", "صحيح": "green"}.get(cur.label, "amber")
    parts = [f'<p class="mu">تحقق صحفي · {escape(b["date"])}</p>',
             f'<p class="v {tone}">{escape(b["label_full"] or b["label"])}</p>']
    if b["truth"]:
        parts.append(f"<p><strong>{escape(b['truth'])}</strong></p>")
    parts.append(f'<p class="mu">يُتداول: «{escape(b["claim"])}»</p>')
    if b["correction"]:
        parts.append(f'<p class="box">{escape(b["correction"])}</p>')
    if b["how"]:
        parts.append("<h2>كيف تحققنا</h2>" + "".join(f"<p>{escape(x)}</p>" for x in b["how"].split("\n") if x.strip()))
    src = _sources(c)
    if src:
        parts.append("<h2>المصادر</h2><ul>" + "".join(f'<li><a href="{escape(u)}" rel="noopener noreferrer nofollow">{escape(t[:140])}</a></li>'
                                                         for t, u in src) + "</ul>")
    if b["link"]:
        parts.append(f'<p><a href="{escape(b["link"])}" rel="noopener noreferrer">المقال الكامل</a></p>')
    if b["truth"]:
        parts.append(f"<p><strong>الخلاصة:</strong> {escape(b['truth'])}</p>")
    tips = []
    if settings(db)["tip_form"]:
        tips.append('<a href="/public/tip">أرسل لنا ما تشك فيه</a>')
    from marsad.reports import alerts

    bot = alerts.bot_info(db).get("username")
    if bot:
        tips.append(f'<a href="https://t.me/{escape(bot)}" rel="noopener noreferrer">بوت البلاغات على تيليغرام</a>')
    parts.append("<h2>هل وجدت خطأ؟</h2><p>نصحّح أخطاءنا علنًا. " + " · ".join(['<a href="/public/corrections">سجل التصحيحات</a>'] + tips) + "</p>")
    try:
        p.views = (p.views or 0) + 1  # رقم فقط، دون عنوان الزائر
        db.flush()
    except Exception:  # noqa: BLE001 — العدّاد لا يمنع العرض
        pass
    return _shell(b["label_full"] or b["label"], "".join(parts), org)


# ---------- نموذج البلاغات العام ----------

def _code(db: Session) -> str:
    from marsad.models.tools import Tip

    while True:
        c = "W-" + secrets.token_hex(4).upper()
        if not db.scalar(select(Tip.id).where(Tip.code == c)):
            return c


def tip_form_html(db: Session, error: str = "", values: dict | None = None) -> str:
    v = values or {}
    err = f'<p class="box red" role="alert">{escape(error)}</p>' if error else ""
    body = f"""<h1>أرسل لنا ما تشك فيه</h1>
<p>خبر أو رابط أو صورة وصلتك وتشك في صحتها؟ أرسلها هنا، وسيصلك رقم متابعة تعرف به النتيجة.</p>{err}
<form method="post" action="/public/tip" enctype="multipart/form-data">
<label for="t">ما الذي وصلك؟</label><textarea id="t" name="text" maxlength="{TIP_TEXT_MAX}" required>{escape(v.get('text', ''))}</textarea>
<label for="l">الرابط (اختياري)</label><input id="l" name="link" dir="ltr" maxlength="1000" value="{escape(v.get('link', ''))}">
<label for="i">صورة واحدة (اختيارية، حتى 8 ميغابايت)</label><input id="i" type="file" name="image" accept="image/jpeg,image/png,image/webp">
<label for="c">كيف نتواصل معك؟ (اختياري: بريد أو هاتف)</label><input id="c" name="contact" maxlength="200" value="{escape(v.get('contact', ''))}">
<div class="hp" aria-hidden="true"><label for="w">لا تملأ هذا الحقل</label><input id="w" name="website" tabindex="-1" autocomplete="off"></div>
<button type="submit">أرسل البلاغ</button></form>
<div class="box mu"><strong>الخصوصية:</strong> لا نستعمل ملفات تعريف (cookies) ولا أدوات تتبّع، ولا نحفظ عنوان جهازك.
وسيلة التواصل اختيارية، وتُحفظ مشفّرة وتُمحى بعد 90 يومًا. لا ننشر اسمك ولا وسيلة تواصلك. البلاغ نفسه قد نحتفظ به بعد ذلك دون صاحبه.</div>
<p><a href="/public/tip/status">تابع بلاغًا أرسلته</a></p>"""
    return _shell("أرسل لنا ما تشك فيه", body, _org(db))


def _sniff_image(raw: bytes) -> str | None:
    if raw[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return ".webp"
    return None


def submit_tip(db: Session, ip: str, text: str, link: str, contact: str, honeypot: str, image: bytes | None, image_name: str = ""):
    """(رقم المتابعة أو None للبرامج الآلية، رسالة الخطأ). البلاغ يصل صندوق البلاغات نفسه."""
    from marsad import crypto
    from marsad.models.engines import Notification
    from marsad.models.tools import Tip
    from marsad.text import clean_input
    from marsad.tools.tips import URL_RE

    if honeypot.strip():
        return None, ""  # برنامج آلي: نرد كأن شيئًا لم يحدث
    if not rate_ok(ip, "tip", TIP_PER_HOUR, TIP_PER_DAY):
        return None, "أرسلت بلاغات كثيرة في وقت قصير. حاول ثانية بعد ساعة."
    t = clean_input(text or "", multiline=True).strip()[:TIP_TEXT_MAX]
    ln = (link or "").strip()[:1000]
    if ln and not ln.lower().startswith(("http://", "https://")):
        ln = "https://" + ln
    if len(t) < 3 and not ln and not image:
        return None, "اكتب ما وصلك، أو الصق الرابط، أو أرفق صورة."
    ext = None
    if image:
        if len(image) > TIP_IMAGE_MAX:
            return None, "الصورة أكبر من 8 ميغابايت."
        ext = _sniff_image(image)
        if not ext:
            return None, "نقبل الصور فقط (JPG أو PNG أو WebP)."
    urls = list(dict.fromkeys(([ln] if ln else []) + URL_RE.findall(t)))[:10]
    tip = Tip(code=_code(db), channel="web", text=t, urls=urls,
              chat_ref=crypto.encrypt("contact:" + contact.strip()[:200]) if contact.strip() else None)
    if image:
        from marsad.labs import media as lab

        try:
            m = lab.ingest(db, image, f"بلاغ{ext}", origin="tip", run=False)
            tip.media_id, tip.media_kind = m.id, m.kind
        except lab.LabError:
            tip.note = "تعذّر قراءة الصورة المرفقة"
    db.add(tip)
    db.flush()
    from marsad import tipline

    try:
        ours = [x for x in tipline.compute(db, tip) if x.get("kind") == "ours"]
    except Exception:  # noqa: BLE001 — المطابقة لا توقف استلام البلاغ
        ours = []
    hint = f" — يطابق حكمًا سابقًا (#{ours[0]['claim_id']})" if ours else ""
    db.add(Notification(kind="tip.new", text=f"📨 بلاغ جديد من النموذج العام {tip.code}: {(t or 'صورة')[:120]}{hint}\n/tips"))
    return tip.code, ""


def tip_done_html(db: Session, code: str) -> str:
    body = f"""<h1>وصل بلاغك، شكرًا لك</h1><p>رقم المتابعة:</p><p><code dir="ltr">{escape(code)}</code></p>
<p>احتفظ به. افتح الرابط التالي لتعرف النتيجة حين ينتهي التحقق:</p>
<p><a href="/public/tip/status/{escape(code)}" dir="ltr">/public/tip/status/{escape(code)}</a></p>"""
    return _shell("وصل بلاغك", body, _org(db))


def tip_status_html(db: Session, code: str, ip: str) -> str:
    from marsad.models.tools import Tip

    org = _org(db)
    form = """<form method="get" action="/public/tip/status"><label for="k">رقم المتابعة</label>
<input id="k" name="code" dir="ltr" maxlength="12" placeholder="W-1A2B3C4D"><button type="submit">اعرض الحالة</button></form>"""
    if not code:
        return _shell("تابع بلاغك", "<h1>تابع بلاغك</h1>" + form, org)
    if not rate_ok(ip, "lookup", LOOKUP_PER_HOUR):
        return _shell("تابع بلاغك", "<h1>تابع بلاغك</h1><p class='box red'>محاولات كثيرة. حاول بعد ساعة.</p>", org)
    tip = db.scalar(select(Tip).where(Tip.code == code.strip().upper(), Tip.channel == "web"))
    if tip is None:
        return _shell("تابع بلاغك", "<h1>تابع بلاغك</h1><p class='box'>لم نجد بلاغًا بهذا الرقم. تأكد من كتابته.</p>" + form, org)
    if tip.replied_at and tip.reply_text:
        st = "<p class='box green'><strong>النتيجة:</strong></p>" + "".join(f"<p>{escape(x)}</p>" for x in tip.reply_text.split("\n") if x.strip())
    elif tip.status == "rejected":
        st = "<p class='box'>راجعنا بلاغك، ولم يُسجَّل للتحقق (قد يكون خارج ما نتحقق منه، أو تحققنا منه سابقًا). شكرًا لك.</p>"
    elif tip.status in ("claim", "answered"):
        st = "<p class='box amber'>بلاغك قيد التحقق الآن. عد إلى هذه الصفحة لاحقًا.</p>"
    else:
        st = "<p class='box'>وصل بلاغك، وسيراجعه فريقنا.</p>"
    return _shell("تابع بلاغك", f"<h1>بلاغ <span dir='ltr'>{escape(tip.code)}</span></h1>{st}", org)
