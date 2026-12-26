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
       # same-origin لا no-referrer: لا يُرسل شيء إلى المواقع الخارجية، ويُرسل المتصفح Origin الحقيقي مع نموذج البلاغات
       # (مع no-referrer يصير Origin «null» فيُرفض البلاغ كأنه من موقع آخر)
       "Referrer-Policy": "same-origin", "Cache-Control": "no-store"}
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


def settings_view(db: Session) -> dict:
    """للواجهة: المفاتيح، و«عنوان الصفحات العامة» وتنبيهه (r5 B11)."""
    from marsad.core import public_page as pp

    from marsad.observatory import public_out

    base = pp.public_base(db)
    return {**settings(db), "public_base": base, "public_base_warning": pp.base_warning(base),
            "allowed_numbers": [x for x in public_out.allowed_list(db) if x not in public_out.BUILTIN_NUMBERS],
            "builtin_numbers": list(public_out.BUILTIN_NUMBERS)}


def save_settings(db: Session, actor, **changes) -> dict:
    from marsad.core import public_page as pp

    s = settings(db)
    base = changes.pop("public_base", None)
    nums = changes.pop("allowed_numbers", None)
    if nums is not None:
        from marsad.observatory import public_out

        clean = list(dict.fromkeys(" ".join(str(x).split())[:30] for x in nums if public_out._digits(str(x))))[:30]
        if any(len(public_out._digits(x)) < 3 for x in clean):
            raise PageError("الرقم الرسمي ثلاث خانات على الأقل.")
        before = [x for x in public_out.allowed_list(db) if x not in public_out.BUILTIN_NUMBERS]
        if clean != before:
            set_setting(db, public_out.ALLOWED_KEY, clean, actor)
            record(db, actor, "public_pages.allowed_numbers", "setting", public_out.ALLOWED_KEY, {"numbers": before}, {"numbers": clean})
    for k, v in changes.items():
        if k in s and v is not None:
            s[k] = bool(v)
    set_setting(db, PAGES_KEY, s, actor)
    if base is not None:
        try:
            url = pp.check_base(base)
        except ValueError as e:
            raise PageError(str(e)) from None
        if url != pp.public_base(db):
            record(db, actor, "public_pages.base_url", "setting", pp.BASE_KEY, {"url": pp.public_base(db)}, {"url": url})
            set_setting(db, pp.BASE_KEY, url, actor)
    db.flush()
    return settings_view(db)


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


class _Org(str):
    """اسم الجهة ومعه الجلسة، فيبني `_shell` الغلاف العام الواحد من أي صفحة تمرّر `_org(db)`."""

    db: Session | None = None


def _shell(title: str, body: str, org: str = "", db: Session | None = None, **kw) -> str:
    """الغلاف العام الواحد (core/public_page.shell): اسم الجهة نفسه وروابط التذييل نفسها في كل الصفحات العامة (r5 B8)."""
    from marsad.core.public_page import shell

    return shell(db if db is not None else getattr(org, "db", None), title, body, **kw)


def _org(db: Session) -> str:
    """اسم الجهة نفسه الذي يظهر في الردود والبطاقات (القالب المشترك)."""
    from marsad.core.public_page import org_name

    o = _Org(org_name(db))
    o.db = db
    return o


# ---------- صفحة الحكم ----------

def page_for(db: Session, c: Claim) -> VerdictPage | None:
    return db.scalars(select(VerdictPage).where(VerdictPage.claim_id == c.id, VerdictPage.status == "active")
                      .order_by(VerdictPage.id.desc())).first()


def _latest(db: Session, claim_id: int) -> VerdictPage | None:
    return db.scalars(select(VerdictPage).where(VerdictPage.claim_id == claim_id).order_by(VerdictPage.id.desc())).first()


def publish(db: Session, actor: User, c: Claim) -> VerdictPage:
    """رابط واحد ثابت لكل شائعة (r5 B3): النشر بعد تصحيح أو بعد سحب يعيد الرابط نفسه، فلا يموت QR مطبوع."""
    from marsad.deskx import public

    if not settings(db)["verdict_pages"]:
        raise PageError("صفحات «كيف تحققنا» العامة متوقفة. يفعّلها المدير من «الإدارة ← الصفحات العامة».")
    v = public.approved(c)
    if v is None:
        raise PageError("الصفحة العامة لأحكام الشائعات المعتمدة فقط.")
    from marsad.claims import sensitivity

    why = sensitivity.blocks_public(db, c)  # تحقيق، سرية، تجريبية: من البيانات نفسها (r3 #1، r1 #1)
    if why:
        raise PageError(why)
    public.build(db, c)  # يرفع NotReviewed إن لم تُراجَع الخصوصية
    p = _latest(db, c.id)
    if p is not None and p.status == "active" and p.verdict_id == v.id:
        return p
    if p is None:
        p = VerdictPage(claim_id=c.id, verdict_id=v.id, token=secrets.token_urlsafe(24), created_by=actor.id)
        db.add(p)
        db.flush()
        record(db, actor, "verdict_page.publish", "claim", str(c.id), None, {"page": p.id, "verdict_id": v.id})
    else:
        before = {"status": p.status, "verdict_id": p.verdict_id}
        p.status, p.verdict_id, p.revoked_at, p.revoked_by = "active", v.id, None, None
        db.flush()
        record(db, actor, "verdict_page.publish", "claim", str(c.id), before, {"page": p.id, "verdict_id": v.id, "same_link": True})
    return p


def revoke(db: Session, actor: User, c: Claim) -> None:
    """«اسحب الصفحة»: الطريقة الوحيدة لإيقاف الرابط. التصحيح لا يسحبه."""
    p = page_for(db, c)
    if p is None:
        raise PageError("لا صفحة منشورة لهذه الشائعة.")
    p.status, p.revoked_at, p.revoked_by = "revoked", utcnow(), actor.id
    db.flush()
    record(db, actor, "verdict_page.revoke", "claim", str(c.id), None, {"page": p.id})


def _blocked(db: Session, c: Claim) -> bool:
    from marsad.claims import sensitivity

    return bool(sensitivity.blocks_public(db, c))


def _in_confidential_case(db: Session, c: Claim) -> bool:
    from marsad.claims import sensitivity

    return "case" in sensitivity.of(db, c)


def _sources(db: Session, c: Claim, v=None) -> list[dict]:
    """مصادر الحكم كما وُجدت عند اعتماده، دون أصل الشائعة إلا نسخة مؤرشفة، ودون أسماء الشركاء (deskx/public)."""
    from marsad.deskx import public

    return public.public_sources(db, c, v)


def page_view(db: Session, p: VerdictPage) -> dict:
    from marsad.core import public_page as pp
    from marsad.deskx import public

    c = db.get(Claim, p.claim_id)
    cur = public.approved(c) if c is not None else None
    corrected = p.status == "active" and cur is not None and cur.id != p.verdict_id
    path = f"/public/v/{p.token}"
    return {"active": p.status == "active", "path": path, "url": pp.abs_url(db, path), "views": p.views,
            "created_at": p.created_at.isoformat(), "verdict_id": p.verdict_id, "current_verdict_id": cur.id if cur else None,
            "corrected": corrected,
            "corrected_hint": ("صُحّح الحكم بعد نشر الصفحة: يظهر الحكم المصحّح على الرابط نفسه بعد «راجعتُ الخصوصية». "
                               "اضغط «حدّث الصفحة» ليُسجَّل." if corrected else "")}


def _redirect_target(db: Session, p: VerdictPage) -> str | None:
    """رابط قديم لشائعة لها الآن صفحة أحدث فعّالة (من قبل أن يصير الرابط ثابتًا): يُحوَّل إليها."""
    if p.status == "active":
        return None
    q = _latest(db, p.claim_id)
    return f"/public/v/{q.token}" if q is not None and q.id != p.id and q.status == "active" else None


def redirect_for(db: Session, token: str) -> str | None:
    if not settings(db)["verdict_pages"]:
        return None
    p = db.scalar(select(VerdictPage).where(VerdictPage.token == token))
    return _redirect_target(db, p) if p is not None else None


TONE = {"مفبرك": "red", "خطأ": "red", "مضلل": "red", "صحيح": "green"}


def verdict_html(db: Session, token: str, count: bool = True) -> str | None:
    """صفحة الحكم. count=False لبرامج معاينة الروابط والمستخدمين الداخلين (r5 B13)."""
    from marsad.claims.standards import correction_info
    from marsad.core import public_page as pp
    from marsad.deskx import public

    if not settings(db)["verdict_pages"]:
        return None
    p = db.scalar(select(VerdictPage).where(VerdictPage.token == token))
    if p is None:
        return None
    c = db.get(Claim, p.claim_id)
    cur = public.approved(c) if c else None
    if c is not None and cur is not None and p.status == "active" and _blocked(db, c):  # صارت مرتبطة بتحقيق أو سرية بعد النشر
        return _shell("الصفحة غير متاحة الآن", "<h1>الصفحة غير متاحة الآن</h1>", db=db)
    if p.status != "active" or c is None or cur is None:
        body = ("<h1>سُحب هذا الحكم</h1><p>لم تعد هذه الصفحة تعرض حكمًا. "
                "إن كان الحكم قد صُحّح فستجد التصحيح في سجل التصحيحات.</p>"
                '<p><a href="/public/corrections">سجل التصحيحات</a></p>')
        return _shell("سُحب هذا الحكم", body, db=db)
    try:
        b = public.build(db, c)
    except (public.NotReviewed, ValueError):
        if cur.id != p.verdict_id:  # صُحّح الحكم ولم تُراجَع خصوصية النص الجديد بعد
            body = ("<h1>صُحّح هذا الحكم</h1><p>راجعنا هذا الحكم وصحّحناه، والنص المصحّح يُراجَع الآن قبل نشره. "
                    "عد إلى هذا الرابط بعد قليل.</p><p><a href=\"/public/corrections\">سجل التصحيحات</a></p>")
            return _shell("صُحّح هذا الحكم", body, db=db)
        return _shell("الصفحة غير متاحة الآن", "<h1>الصفحة غير متاحة الآن</h1>", db=db)
    tone = TONE.get(cur.label, "amber")
    label = b["label_full"] or b["label"]
    parts = []
    k = correction_info(db, c)
    if k is not None and b["correction"]:  # التصحيح أعلى الصفحة بتاريخه (مبدأ IFCN للتصحيحات)
        parts.append(f'<p class="box amber" role="note"><strong>{escape(b["correction"])}</strong></p>')
    parts.append(f'<p class="mu">تحقق صحفي · {escape(b["date"])}</p>')
    parts.append(f'<h1 class="v {tone}">{escape(label)}</h1>')
    if b["truth"]:
        parts.append(f"<p><strong>{escape(b['truth'])}</strong></p>")
    if b.get("grade_plain"):
        parts.append(f'<p class="mu">قوة الأدلة: {escape(b["grade_plain"])}</p>')
    parts.append(f'<p class="mu">يُتداول: «{escape(b["claim"])}»</p>')
    if b["how"]:
        parts.append("<h2>كيف تحققنا</h2>" + "".join(f"<p>{escape(x)}</p>" for x in b["how"].split("\n") if x.strip()))
    src = _sources(db, c, cur)
    if src:
        parts.append("<h2>المصادر</h2><ul>" + "".join(
            f'<li><a href="{escape(x["url"])}" rel="noopener noreferrer nofollow">{escape(x["text"])}</a></li>' if x["url"]
            else f"<li>{escape(x['text'])}</li>" for x in src) + "</ul>")
    if b["link"]:
        parts.append(f'<p><a href="{escape(b["link"])}" rel="noopener noreferrer">المقال الكامل</a></p>')
    if b["truth"] and b["how"]:  # «الخلاصة» حين يفصل «كيف تحققنا» بينها وبين سطر الحقيقة فقط (r5 N14)
        parts.append(f"<p><strong>الخلاصة:</strong> {escape(b['truth'])}</p>")
    tips = []
    if settings(db)["tip_form"]:
        tips.append('<a href="/public/tip">أرسل لنا ما تشك فيه</a>')
    from marsad.reports import alerts

    bot = alerts.bot_info(db).get("username")
    if bot:
        tips.append(f'<a href="https://t.me/{escape(bot)}" rel="noopener noreferrer">بوت البلاغات على تيليغرام</a>')
    parts.append("<h2>هل وجدت خطأ؟</h2><p>نصحّح أخطاءنا علنًا. " + " · ".join(['<a href="/public/corrections">سجل التصحيحات</a>'] + tips) + "</p>")
    if count:
        try:
            p.views = (p.views or 0) + 1  # رقم فقط، دون عنوان الزائر؛ برامج المعاينة لا تُعدّ
            db.flush()
        except Exception:  # noqa: BLE001 — العدّاد لا يمنع العرض
            pass
    og = {"title": f"{label}: {b['truth']}"[:200] if b["truth"] else label, "type": "article",
          "description": f"يُتداول: «{b['claim_short'] if b.get('claim_short') else b['claim']}»",
          "url": pp.abs_url(db, f"/public/v/{p.token}") if pp.public_base(db) else ""}
    return _shell(label, "".join(parts), db=db, og=og, footer=False)


# ---------- نموذج البلاغات العام ----------

def _code(db: Session) -> str:
    from marsad.models.tools import Tip

    while True:
        c = "W-" + secrets.token_hex(4).upper()
        if not db.scalar(select(Tip.id).where(Tip.code == c)):
            return c


def tip_form_html(db: Session, error: str = "", values: dict | None = None) -> str:
    from marsad.deskx import abuse  # رمز النموذج وسؤال الحساب أثناء الموجة (K2)

    v = values or {}
    err = f'<p class="box red" role="alert">{escape(error)}</p>' if error else ""
    body = f"""<h1>أرسل لنا ما تشك فيه</h1>
<p>خبر أو رابط أو صورة وصلتك وتشك في صحتها؟ أرسلها هنا، وسيصلك رقم متابعة تعرف به النتيجة.</p>{err}
<form method="post" action="/public/tip" enctype="multipart/form-data">
<label for="t">ما الذي وصلك؟</label><textarea id="t" name="text" maxlength="{TIP_TEXT_MAX}" required>{escape(v.get('text', ''))}</textarea>
<label for="l">الرابط (اختياري)</label><input id="l" name="link" dir="ltr" maxlength="1000" value="{escape(v.get('link', ''))}">
<label for="i">صورة واحدة (اختيارية، حتى 8 ميغابايت)</label><input id="i" type="file" name="image" accept="image/jpeg,image/png,image/webp">
<p class="mu">صور الهاتف قد تحمل مكان التقاطها. إن كانت الصورة من بيتك ولا تريد ذلك، أرسل لقطة شاشة لها بدلًا منها.</p>
<label for="c">كيف نتواصل معك؟ (اختياري: بريد أو هاتف)</label><input id="c" name="contact" maxlength="200" value="{escape(v.get('contact', ''))}">
<p class="mu">نستعمله فقط لإخبارك بالنتيجة أو سؤالك عن المصدر.</p>
<div class="hp" aria-hidden="true"><label for="w">لا تملأ هذا الحقل</label><input id="w" name="website" tabindex="-1" autocomplete="off"></div>
{abuse.form_fields()}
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
        from marsad.deskx import abuse

        too_big = abuse.image_ok(image)  # الأبعاد من رأس الملف قبل فكّه: لا قنابل ضغط (K2)
        if too_big:
            return None, too_big
    urls = list(dict.fromkeys(([ln] if ln else []) + URL_RE.findall(t)))[:10]
    tip = Tip(code=_code(db), channel="web", text=t, urls=urls,
              chat_ref=crypto.encrypt("contact:" + contact.strip()[:200]) if contact.strip() else None)
    if image:
        from marsad.labs import media as lab

        from marsad.deskx import abuse

        try:
            with abuse.UPLOAD_SLOT:  # صورة عامة واحدة تُفك في كل مرة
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
    from marsad.deskx import abuse

    tip.group_id = abuse.group_of(db, tip)  # البلاغات المتشابهة خلال عشر دقائق صف واحد (K2)
    started = abuse.note_tip()
    if started:
        from marsad.audit import record

        record(db, None, "tip.surge", "tip", tip.code)
        db.add(Notification(kind="tip.surge", text=f"📨 موجة بلاغات: أكثر من {abuse.SURGE_PER_MIN} بلاغًا في دقيقة من النموذج العام — "
                                                   "قد يكون إغراقًا منسّقًا. صار النموذج يطلب جوابًا قصيرًا لنصف ساعة، "
                                                   "وتُجمع البلاغات المتشابهة في صف واحد.\n/tips"))
    elif tip.group_id is None and not abuse.surge():
        db.add(Notification(kind="tip.new", text=f"📨 بلاغ جديد من النموذج العام {tip.code}: {(t or 'صورة')[:120]}{hint}\n/tips"))
    return tip.code, ""


def tip_done_html(db: Session, code: str) -> str:
    body = f"""<h1>وصل بلاغك، شكرًا لك</h1><p>رقم المتابعة:</p><p><code dir="ltr">{escape(code)}</code></p>
<p>احتفظ به. افتح الرابط التالي لتعرف النتيجة حين ينتهي التحقق:</p>
<p><a href="/public/tip/status/{escape(code)}" dir="ltr">{escape(_status_url(db, code))}</a></p>
<p class="mu">احفظ لقطة شاشة لهذه الصفحة حتى لا يضيع رقم المتابعة.</p>"""
    return _shell("وصل بلاغك", body, _org(db))


def _status_url(db: Session, code: str) -> str:
    """الرابط الكامل لصفحة المتابعة (من «عنوان الصفحات العامة» إن كُتب) ليُنسخ أو يُصوَّر (r5 N11)."""
    try:
        from marsad.core.public_page import abs_url

        return abs_url(db, f"/public/tip/status/{code}")
    except ImportError:
        return f"/public/tip/status/{code}"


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
