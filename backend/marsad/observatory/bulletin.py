"""نشرة الشائعات الأسبوعية: مسودة تلقائية (في موعد أسبوعي يحدده المدير) أو بضغطة «أنشئ الآن».

ما تحويه: أحكام الأسبوع المعتمدة (ومعها «كيف تحققنا» إن اعتُمد)، والأكثر انتشارًا (بعدد المواد والمنشورات التي ظهر فيها
الشائعة خلال الأسبوع)، وما عاد من شائعات محكومة، والموضوعات. لا تقييم مواقع فيها إطلاقًا، ولا أسماء جهات النشر، ولا أسماء
الصحفيين. المحرر يحررها ويعتمدها؛ لا تُنشر وحدها أبدًا، والصفحة العامة (إن فعّلها المدير) تعرض المعتمد فقط.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.core.arabic import count_ar, date_ar
from marsad.db import utcnow
from marsad.models import User
from marsad.models.claims import Claim, ClaimItem, Verdict
from marsad.models.observatory import Bulletin
from marsad.observatory import howwe, places
from marsad.rbac.service import get_setting, set_setting
from marsad.text import clean_input

SCHEDULE_KEY = "bulletin.schedule"
PUBLIC_KEY = "bulletins.public"
TIP_KEY = "bulletin.tip_channel"  # قناة البلاغات المعلنة («أرسله إلينا»): واتساب أو بريد أو رابط يحدده المدير
# ترتيب مجموعات الأحكام في النشرة: الأخطر أولًا
VERDICT_ORDER = ["مفبرك", "خطأ", "مضلل", "صحيح جزئيًا", "غير مؤكد", "صحيح"]
DEFAULT_SCHEDULE = {"enabled": True, "weekday": 6, "time": "09:00"}  # الأحد التاسعة صباحًا بالتوقيت المحلي
DAYS_AR = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
SECTION_KEYS = ["intro", "verdicts", "spread", "returns", "topics", "closing"]
MAX_SECTIONS = 12
MAX_BODY = 12000
TOP = 6
TOP_PUBLIC = 15  # أحكام الأسبوع في النشرة؛ ما زاد يُذكر عدده


class BulletinError(ValueError):
    pass


def _tz(db: Session) -> ZoneInfo:
    from marsad.core.exports import context

    return context(db).tz


def schedule(db: Session) -> dict:
    return {**DEFAULT_SCHEDULE, **(get_setting(db, SCHEDULE_KEY, {}) or {})}


def set_schedule(db: Session, user: User, data: dict) -> dict:
    try:
        wd = int(data.get("weekday", 6))
        h, m = (int(x) for x in str(data.get("time", "09:00")).split(":"))
    except (TypeError, ValueError):
        raise BulletinError("الوقت بصيغة ساعة:دقيقة مثل 09:00") from None
    if not (0 <= wd <= 6 and 0 <= h <= 23 and 0 <= m <= 59):
        raise BulletinError("اختر يومًا ووقتًا صحيحين")
    sc = {"enabled": bool(data.get("enabled", True)), "weekday": wd, "time": f"{h:02d}:{m:02d}"}
    set_setting(db, SCHEDULE_KEY, sc, user)
    return sc


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def tip_channel(db: Session) -> str:
    return clean_input(str(get_setting(db, TIP_KEY, "") or ""))[:200]


def set_tip_channel(db: Session, user: User, text: str) -> str:
    t = clean_input(text or "")[:200]
    set_setting(db, TIP_KEY, t, user)
    return t


def _q(text: str, n: int = 160, claim: Claim | None = None, db: Session | None = None) -> str:
    """نص شائعة للجمهور: قصير محايد (دون «عاجل:» و«انشروها»)، دون روابط ورموز تعبيرية ومحارف اتجاه، ودون هواتف وأرقام
    هوية وحسابات أبدًا، وبقرارات المحرر في الأسماء (القالب الواحد public_out، r5 B10)."""
    from marsad.observatory import privacy
    from marsad.text import public_text

    if claim is not None:
        from marsad.observatory import public_out

        # auto=False: الأسماء التي لم يقرر فيها أحد تبقى ليراها المحرر في فحص خصوصية النشرة نفسها قبل اعتمادها
        return f"«{public_out.neutral_claim(db, claim, min(n, 120), auto=False)}»"
    t = public_text(text)
    t = privacy.public_claim_text(claim, t) if claim is not None else privacy.scrub(t)
    return f"«{t if len(t) <= n else t[: n - 1] + '…'}»"


def _page_url(db: Session, c: Claim) -> str:
    """رابط صفحة «كيف تحققنا» الكامل إن نُشرت وكُتب «عنوان الصفحات العامة» (الرابط النسبي لا يفيد في واتساب)."""
    try:
        from marsad.core import public_page as pp
        from marsad.deskx import pages

        p = pages.page_for(db, c)
        if p is None or not pages.settings(db)["verdict_pages"] or not pp.public_base(db):
            return ""
        return pp.abs_url(db, f"/public/v/{p.token}")
    except Exception:  # noqa: BLE001 — الرابط إضافة لا تمنع النشرة
        return ""


def truth_of(db: Session, c: Claim, v: Verdict) -> str:
    """«الحقيقة» أولًا (شطيرة الحقيقة): من «كيف تحققنا» المعتمد دون سطر الرصد وسطر النتيجة، وإلا سطر الحقيقة من القالب
    الواحد (شرح الحكم المعتمد)، فلا يبقى حكم دون سطر حقيقة (r5 B10)."""
    from marsad.observatory import privacy, public_out

    how = howwe.approved_text(db, c, v)
    if not how:
        return public_out.truth(db, c, v, auto=False, n=420)
    keep = [x.strip() for x in how.split("\n") if x.strip() and not x.strip().startswith(("رصدنا", "النتيجة"))]
    t = " ".join(" ".join(keep).split())
    t = privacy.public_claim_text(c, t)
    return t if len(t) <= 420 else t[:419].rsplit(" ", 1)[0] + "…"


def _label(c: Claim) -> str:
    v = howwe.current(c)
    return f"الحكم: {v.label}" if v else "لم يصدر حكم بعد"


def _more(n: int) -> str:
    return f"- و{count_ar(n, 'claim')} غيرها في سجل المرصد." if n > 0 else ""


def returns_in(db: Session, start: datetime, end: datetime) -> Counter:
    """الشائعات المحكومة التي عادت في الفترة: ظهورها في الرصد بعد 30 يومًا من حكمها (ClaimItem.kind == "return")،
    وشائعات جديدة سُجّلت في الفترة تشبه شائعة حُكم عليه قبل 30 يومًا أو أكثر (meta.rumor_return): تُحسب للشائعة القديم."""
    n: Counter = Counter(cid for (cid,) in db.execute(select(ClaimItem.claim_id).where(
        ClaimItem.added_at >= start, ClaimItem.added_at < end, ClaimItem.kind == "return")).all())
    for c in db.scalars(select(Claim).where(Claim.created_at >= start, Claim.created_at < end)):
        hits = (c.meta or {}).get("rumor_return") or []
        if hits and hits[0].get("claim_id"):
            n[int(hits[0]["claim_id"])] += 1
    return n


def _secret(db: Session, claims: list) -> set[int]:
    """شائعات معلّمة سرية أو مرتبطة بتحقيق (أما «تذكر أشخاصًا عاديين» فتدخل بأسماء مجهّلة)."""
    from marsad.org.public_api import withheld_reasons

    return {cid for cid, why in withheld_reasons(db, claims).items() if why != "تذكر أشخاصًا عاديين"}


def build(db: Session, start: datetime, end: datetime) -> tuple[list[dict], dict]:
    """أقسام المسودة وما بُنيت منه. الفترة [start, end).

    ما يُنشر للجمهور شائعات لها حكم معتمد فقط: ما انتشر دون حكم يُذكر للمحرر في البيانات ولا يدخل النص.
    كل قائمة بحد أعلى (TOP_PUBLIC) ثم «و N غيرها»، فلا تصير النشرة بآلاف الأسطر."""
    from marsad.reports.core import _latest_verdicts

    tz = _tz(db)
    verdicts = _latest_verdicts(db, start, end)
    hidden = _secret(db, [c for c, _, _ in verdicts])  # السري والمرتبط بتحقيق لا يدخل النشرة العامة (J1)
    verdicts = [x for x in verdicts if x[0].id not in hidden]
    new_count = db.scalar(select(func.count(Claim.id)).where(Claim.created_at >= start, Claim.created_at < end)) or 0

    apps = db.execute(select(ClaimItem.claim_id, ClaimItem.kind).where(ClaimItem.added_at >= start, ClaimItem.added_at < end)).all()
    spread_n = Counter(cid for cid, _ in apps)
    returns_n = returns_in(db, start, end)
    spread_all = [(db.get(Claim, cid), n) for cid, n in spread_n.most_common() if n >= 2]
    spread_all = [(c, n) for c, n in spread_all if c is not None]
    hidden |= _secret(db, [c for c, _ in spread_all])
    spread_all = [(c, n) for c, n in spread_all if c.id not in hidden]
    spread = [(c, n) for c, n in spread_all if howwe.current(c) is not None]
    unverified = [(c, n) for c, n in spread_all if howwe.current(c) is None][:20]
    returned = [(db.get(Claim, cid), n) for cid, n in returns_n.most_common()]
    returned = [(c, n) for c, n in returned if c is not None and howwe.current(c) is not None and c.id not in _secret(db, [c])]

    active_ids = {c.id for c, _, _ in verdicts} | set(spread_n) | set(
        db.scalars(select(Claim.id).where(Claim.created_at >= start, Claim.created_at < end)))
    topics: Counter = Counter()
    for cid in active_ids:
        c = db.get(Claim, cid)
        if c is not None:
            t = places.ensure(db, c).topic
            topics[t or "أخرى"] += 1

    last_day = (_aware(end).astimezone(tz) - timedelta(seconds=1)).date()
    period = f"من {date_ar(_aware(start).astimezone(tz).date())} إلى {date_ar(last_day)}"
    secs: list[dict] = []
    got = f"سجّلنا {count_ar(new_count, 'claim')} للتحقق" if new_count else "لم نسجّل شائعات جديدة"
    # مفعول به: «اعتمدنا حكمًا واحدًا / حكمين»
    done = (f"اعتمدنا {'حكمًا واحدًا' if len(verdicts) == 1 else count_ar(len(verdicts), 'verdict', genitive=True)} بعد التحقق"
            if verdicts else "لم نعتمد أحكامًا")
    secs.append({"key": "intro", "title": "ملخص الأسبوع", "body": f"خلال الأسبوع {period}: {got}، و{done}."})
    # الأحكام بترتيب اعتمادها؛ وإن زادت على الحد فالأكثر انتشارًا أولًا ثم الأحدث
    ordered = sorted(verdicts, key=lambda x: (-spread_n.get(x[0].id, 0), -(_aware(x[1].approved_at).timestamp() if x[1].approved_at else 0)))
    shown = sorted(ordered[:TOP_PUBLIC], key=lambda x: _aware(x[1].approved_at) if x[1].approved_at else _aware(start))
    lines = []
    groups: dict[str, list] = {}
    for c, v, corrected in shown:
        groups.setdefault(v.label, []).append((c, v, corrected))
    for label in sorted(groups, key=lambda x: VERDICT_ORDER.index(x) if x in VERDICT_ORDER else 99):
        if lines:
            lines.append("")
        lines.append(f"**{label}**")
        for c, v, corrected in groups[label]:
            truth = truth_of(db, c, v)
            fix = ""
            if corrected:  # إشعار التصحيح بتاريخه وما كان وما صار (معايير النشر)
                from marsad.claims.standards import correction_line

                fix = " · " + (correction_line(db, c, tz) or "صُحّح بعد اعتماده")
            label_txt = f"{v.label} ({v.sublabel})" if getattr(v, "sublabel", "") else v.label
            # الحكم وسطر الحقيقة أولًا، ثم ما يُتداول قصيرًا محايدًا، ثم رابط «كيف تحققنا» إن نُشر (r5 B10)
            lines.append(f"- الحكم: **{label_txt}**" + (f": {truth}" if truth else "") + fix)
            lines.append(f"  يُتداول: {_q(c.text, claim=c, db=db)}")
            page = _page_url(db, c)
            if page:
                lines.append(f"  كيف تحققنا: {page}")
    if len(verdicts) > TOP_PUBLIC:
        lines.append("")
        lines.append(_more(len(verdicts) - TOP_PUBLIC))
    secs.append({"key": "verdicts", "title": "أحكام الأسبوع", "body": "\n".join(lines) or "لم تُعتمد أحكام هذا الأسبوع."})
    sp = [f"- {_q(c.text, claim=c, db=db)} — ظهر {count_ar(n, 'time')} في ما رصدناه من أخبار ومنشورات · {_label(c)}" for c, n in spread[:TOP]]
    secs.append({"key": "spread", "title": "الأكثر انتشارًا",
                 "body": "\n".join(sp) or "لم يتكرر ظهور شائعة محكوم عليها هذا الأسبوع."})
    rt = [f"- {_q(c.text, claim=c, db=db)} — عادت {count_ar(n, 'time')} بعد التحقق منها · {_label(c)}" for c, n in returned[:TOP]]
    if len(returned) > TOP:
        rt.append(_more(len(returned) - TOP))
    secs.append({"key": "returns", "title": "شائعات عادت", "body": "\n".join(rt) or "لم تعد شائعة سبق التحقق منها هذا الأسبوع."})
    secs.append({"key": "topics", "title": "الموضوعات",
                 "body": "\n".join(f"- {t}: {count_ar(n, 'claim')}" for t, n in topics.most_common()) or "لا شائعات هذا الأسبوع."})
    tip = tip_channel(db)
    closing = ("إن وصلتك صورة أو رسالة أو مقطع لست متأكدًا منه، لا تشاركه قبل أن تتحقق، وأرسله إلينا لنفحصه: " + tip + "." if tip
               else "إن وصلتك صورة أو رسالة أو مقطع لست متأكدًا منه، لا تشاركه قبل أن تتحقق منه.")
    secs.append({"key": "closing", "title": "قبل أن تشارك", "body": closing})
    data = {"verdicts": [c.id for c, _, _ in verdicts], "spread": [[c.id, n] for c, n in spread[:TOP]],
            "returns": [[c.id, n] for c, n in returned[:TOP]], "topics": dict(topics), "new_claims": new_count,
            # للمحرر فقط: انتشرت ولم يصدر حكمها، فلا تدخل النشرة
            "unverified_spread": [{"id": c.id, "text": c.text[:200], "n": n} for c, n in unverified],
            "private_claims": [c.id for c, _, _ in verdicts if (c.meta or {}).get("private_people")]}
    return secs, data


def title_for(db: Session, start: datetime, end: datetime) -> str:
    tz = _tz(db)
    last_day = (_aware(end).astimezone(tz) - timedelta(seconds=1)).date()
    base = f"نشرة الشائعات الأسبوعية {date_ar(_aware(start).astimezone(tz).date())} – {date_ar(last_day)}"
    same = db.scalar(select(func.count(Bulletin.id)).where(Bulletin.title.like(f"{base}%"))) or 0
    return base if not same else f"{base} (النسخة {same + 1})"


def _notify_editors(db: Session, b: Bulletin, skip: int | None = None) -> None:
    """«المسودة جاهزة» لمن يعتمد فقط (المحررون)، لا لكل الفريق."""
    from marsad.models.engines import Notification
    from marsad.rbac.service import approvers

    for u in approvers(db, "verdicts.approve"):
        if u.id != skip:
            db.add(Notification(user_id=u.id, kind="report.bulletin",
                                text=f"مسودة «{b.title}» جاهزة للمراجعة والاعتماد: /observatory/bulletin/{b.id}"))


def week_draft(db: Session, start: datetime, end: datetime) -> Bulletin | None:
    """مسودة موجودة للفترة نفسها تقريبًا (يوم من كل جهة): تُعرض على من يضغط «أنشئ الآن» بدل نسخة مكررة."""
    return db.scalar(select(Bulletin).where(Bulletin.status == "draft", Bulletin.period_start >= start - timedelta(days=1),
                                            Bulletin.period_start <= start + timedelta(days=1),
                                            Bulletin.period_end >= end - timedelta(days=1)).order_by(Bulletin.id.desc()).limit(1))


def generate(db: Session, user: User | None, start: datetime | None = None, end: datetime | None = None, auto: bool = False,
             now: datetime | None = None) -> Bulletin:
    tz = _tz(db)
    now = now or utcnow()
    if end is None:  # حتى بداية اليوم المحلي: أسبوع كامل من الأيام المنتهية
        end = datetime.combine(now.astimezone(tz).date(), time(0), tz).astimezone(timezone.utc) if auto else now
    if start is None:
        start = end - timedelta(days=7)
    if end <= start:
        raise BulletinError("بداية الفترة قبل نهايتها")
    if end - start > timedelta(days=31):
        raise BulletinError("النشرة لفترة لا تزيد على شهر")
    secs, data = build(db, start, end)
    b = Bulletin(period_start=start, period_end=end, local_date=now.astimezone(tz).date().isoformat(), title=title_for(db, start, end),
                 sections=secs, data=data, status="draft", auto=auto, created_by=user.id if user else None)
    db.add(b)
    db.flush()
    record(db, user, "bulletin.create", "bulletin", str(b.id), None, {"auto": auto, "title": b.title})
    _notify_editors(db, b, skip=user.id if user else None)
    return b


def due(db: Session, now: datetime | None = None) -> bool:
    sc = schedule(db)
    if not sc.get("enabled", True):
        return False
    now = now or utcnow()
    local = now.astimezone(_tz(db))
    h, m = (int(x) for x in sc["time"].split(":"))
    if local.weekday() != int(sc["weekday"]) or local.time() < time(h, m):
        return False
    return db.scalar(select(Bulletin.id).where(Bulletin.auto.is_(True), Bulletin.local_date == local.date().isoformat())) is None


def run_due(db: Session, now: datetime | None = None) -> Bulletin | None:
    if due(db, now):
        return generate(db, None, auto=True, now=now)
    return None


def validate_sections(sections) -> list[dict]:
    if not isinstance(sections, list) or not sections:
        raise BulletinError("النشرة تحتاج قسمًا واحدًا على الأقل")
    if len(sections) > MAX_SECTIONS:
        raise BulletinError(f"النشرة لا تزيد على {MAX_SECTIONS} قسمًا")
    out, total = [], 0
    for i, s in enumerate(sections):
        if not isinstance(s, dict):
            raise BulletinError("قسم غير صالح")
        title = clean_input(s.get("title", ""))[:200]
        body = clean_input(str(s.get("body", "")).replace("\r\n", "\n"), multiline=True)
        total += len(body)
        if not title:
            raise BulletinError(f"اكتب عنوانًا للقسم {i + 1}")
        out.append({"key": str(s.get("key", "") or f"s{i + 1}")[:20], "title": title, "body": body})
    if total > MAX_BODY:
        raise BulletinError("النشرة أطول من اللازم. اختصر بعض الأقسام.")
    return out


def update(db: Session, user: User, b: Bulletin, title: str | None, sections) -> Bulletin:
    secs = validate_sections(sections)
    was = b.status
    if title is not None:
        t = clean_input(title)[:300]
        if len(t) < 3:
            raise BulletinError("اكتب عنوانًا للنشرة")
        b.title = t
    b.sections = secs
    b.status, b.approved_by, b.approved_at = "draft", None, None  # أي تعديل بعد الاعتماد يعيدها مسودة تُعتمد من جديد
    b.updated_by, b.updated_at = user.id, utcnow()
    record(db, user, "bulletin.edit", "bulletin", str(b.id), {"status": was}, {"status": "draft", "title": b.title})
    return b


def privacy_flags(db: Session, b: Bulletin) -> list[dict]:
    """أسماء في نص النشرة قد تكون لأشخاص عاديين: [{section, title, text, why, suggestion}]. تُراجع قبل الاعتماد."""
    from marsad.observatory import privacy

    out, seen = [], set()
    tip = tip_channel(db)
    for sec in b.sections or []:
        for f in privacy.scan(plain(sec.get("body", "")).replace(tip, "") if tip else plain(sec.get("body", ""))):
            k = (sec.get("key"), f["text"])
            if k in seen:
                continue
            seen.add(k)
            out.append({"section": sec.get("key"), "section_title": sec.get("title", ""), "text": f["text"], "why": f["why"],
                        "suggestion": f["suggestion"], "estimate": f.get("estimate")})
    return out


def replace_name(db: Session, user: User, b: Bulletin, name: str, by: str) -> int:
    """«استبدل» بضغطة: الاسم في كل أقسام النشرة يصير «مواطن» أو «مواطنة» أو «شخص». تعديل يعيدها مسودة."""
    from marsad.observatory import privacy

    if by not in privacy.REPLACEMENTS:
        raise BulletinError("اختر البديل: مواطن أو مواطنة أو شخص")
    name = clean_input(name)[:120]
    if len(name) < 2:
        raise BulletinError("الاسم غير صحيح")
    n = 0
    secs = []
    for sec in b.sections or []:
        body = privacy.replace(sec.get("body", ""), name, by)
        n += body != sec.get("body", "")
        secs.append({**sec, "body": body})
    if n:
        update(db, user, b, None, secs)
        record(db, user, "bulletin.privacy_replace", "bulletin", str(b.id), None, {"by": by, "sections": n})
    # يُحفظ القرار: كل قسم يُضاف بعده («أهم شائعة») يُطبَّق عليه، فلا يعود الاسم (s6 #1)
    reps = [r for r in (b.data or {}).get("replacements", []) if r.get("name") != name] + [{"name": name, "by": by}]
    b.data = {**(b.data or {}), "replacements": reps}
    return n


def apply_replacements(b: Bulletin, text: str) -> str:
    from marsad.observatory import privacy

    for r in sorted((b.data or {}).get("replacements", []), key=lambda x: -len(x.get("name", ""))):
        text = privacy.replace(text, r["name"], r["by"])
    return text


def approve(db: Session, user: User, b: Bulletin, ok: bool = True, privacy_checked: bool = False) -> str | None:
    """الاعتماد بقاعدة المراجعة الثنائية كالأحكام: من كتب النشرة أو عدّلها آخرًا لا يعتمدها، إلا إن كان الوحيد الذي يملك
    صلاحية الاعتماد (فيُسمح مع تحذير صريح). يعيد التحذير إن وُجد. PermissionError_ إن رُفض.
    وإن أُبرز في النص اسم قد يكون لشخص عادي، لا يُعتمد قبل علامة «راجعتُ الخصوصية» (BulletinError)."""
    from marsad.observatory import privacy
    from marsad.rbac.service import check_can_approve

    was = b.status
    warning = None
    if ok:
        flags = privacy_flags(db, b)
        if flags and not privacy_checked:
            raise BulletinError(privacy.CHECK_MSG)
        warning = check_can_approve(db, user, b.updated_by or b.created_by, "verdicts.approve")
        b.data = {**(b.data or {}), "privacy_reviewed": {"by": user.id, "flags": len(flags)} if flags else None}
        b.status, b.approved_by, b.approved_at = "approved", user.id, utcnow()
    else:
        b.status, b.approved_by, b.approved_at = "draft", None, None
    record(db, user, "bulletin.approve" if ok else "bulletin.unapprove", "bulletin", str(b.id), {"status": was},
           {"status": b.status, **({"self_approved": True} if warning else {})})
    return warning


def pin(db: Session, user: User, b: Bulletin, claim_id: int | None) -> Bulletin:
    """«أهم شائعة»: شائعة واحدة من أحكام النشرة يظهر أولًا في قسم خاص بشطيرة الحقيقة. None يزيل التثبيت."""
    secs = [x for x in (b.sections or []) if x.get("key") != "pinned"]
    data = dict(b.data or {})
    if claim_id is None:
        data.pop("pinned", None)
    else:
        if claim_id not in (data.get("verdicts") or []):
            raise BulletinError("ثبّت شائعة من أحكام هذه النشرة")
        c = db.get(Claim, claim_id)
        v = howwe.current(c) if c else None
        if c is None or v is None:
            raise BulletinError("لهذه الشائعة حكم غير معتمد")
        truth = truth_of(db, c, v)
        body = (f"الحقيقة: {truth}\n\nالمتداول: {_q(c.text, claim=c)}\n\nالحكم: **{v.label}**" if truth
                else f"المتداول: {_q(c.text, claim=c)}\n\nالحكم: **{v.label}**")
        secs.insert(0, {"key": "pinned", "title": "أهم شائعة هذا الأسبوع", "body": apply_replacements(b, body)})
        data["pinned"] = claim_id
    update(db, user, b, None, secs)
    b.data = data
    return b


def count(db: Session, b: Bulletin, what: str) -> None:
    """عدّاد بسيط للصفحة العامة (مشاهدة أو مشاركة): رقم في النشرة فقط، دون ملفات تعريف ولا عنوان ولا أي بيانات عن الزائر."""
    from sqlalchemy import update as sa_update

    col = Bulletin.views if what == "views" else Bulletin.shares
    db.execute(sa_update(Bulletin).where(Bulletin.id == b.id).values({col: func.coalesce(col, 0) + 1}))


def _pin_options(db: Session, b: Bulletin) -> dict[str, str]:
    """نص مختصر لكل شائعة يمكن تثبيتها (s6 #4)، بعد الحذف الآلي والاستبدالات، ليعرف المحرر ما يثبّت."""
    out = {}
    for cid in ((b.data or {}).get("verdicts") or [])[:50]:
        c = db.get(Claim, cid)
        if c is not None:
            out[str(cid)] = apply_replacements(b, _q(c.text, 70, claim=c)).strip("«»")
    return out


def view(db: Session, b: Bulletin, full: bool = True) -> dict:
    out = {"id": b.id, "title": b.title, "status": b.status, "auto": b.auto, "period_start": b.period_start.isoformat(),
           "period_end": b.period_end.isoformat(), "created_at": b.created_at.isoformat(),
           "approved_at": b.approved_at.isoformat() if b.approved_at else None,
           "updated_at": b.updated_at.isoformat() if b.updated_at else None}
    if full:
        users = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_([x for x in (b.approved_by, b.updated_by) if x])))}
        out.update({"sections": b.sections or [], "data": b.data or {}, "approved_by": users.get(b.approved_by, ""),
                    "updated_by": users.get(b.updated_by, ""), "privacy": privacy_flags(db, b), "tip_channel": tip_channel(db),
                    "views": b.views or 0, "shares": b.shares or 0, "pinned": (b.data or {}).get("pinned"),
                    "pin_options": _pin_options(db, b)})
    return out


# ---------- النص المنسّق ← تصدير وصفحة عامة ----------

_BOLD = re.compile(r"\*\*(.+?)\*\*")


def plain(s: str) -> str:
    return _BOLD.sub(r"\1", s)


def blocks(body: str) -> list[tuple]:
    """جسم القسم ← كتل: فقرات، وقوائم (أسطر تبدأ بـ «- »)، والسطر المزاح تحت بند القائمة يُلحق به."""
    out: list[tuple] = []
    items: list[str] = []
    for raw in (body or "").split("\n"):
        line = raw.rstrip()
        if not line.strip():
            if items:
                out.append(("list", items))
                items = []
            continue
        if line.lstrip().startswith(("- ", "• ")) and not raw.startswith("  "):
            items.append(plain(line.lstrip()[2:].strip()))
        elif raw.startswith("  ") and items:
            items[-1] += " — " + plain(line.strip())
        else:
            if items:
                out.append(("list", items))
                items = []
            out.append(("p", plain(line.strip())))
    if items:
        out.append(("list", items))
    return out


def doc(db: Session, b: Bulletin):
    from marsad.core.exports import Doc

    bl: list[tuple] = []
    if b.status != "approved":
        bl.append(("notice", "مسودة لم يعتمدها المحرّر بعد. لا تنشرها قبل اعتمادها."))
    for s in b.sections or []:
        bl.append(("h", s.get("title", "")))
        bl.extend(blocks(_safe(db, s.get("body", ""))))
    return Doc(b.title, bl, {"name": b.title})


def _safe(db: Session | None, body: str) -> str:
    """ما يخرج للجمهور يمر دائمًا بحذف أرقام الاتصال والهوية والحسابات (ما عدا قناة البلاغات المعلنة)."""
    from marsad.observatory import privacy

    return privacy.scrub(body or "", [tip_channel(db)] if db is not None else [])


def share_text(b: Bulletin, db: Session | None = None) -> str:
    parts = [f"*{b.title}*"]
    for s in b.sections or []:
        parts.append(f"\n*{s.get('title', '')}*")
        for kind, val in blocks(_safe(db, s.get("body", ""))):
            parts.extend(f"• {x}" for x in val) if kind == "list" else parts.append(val)
    return "\n".join(parts).strip()


def is_public(db: Session) -> bool:
    return bool(get_setting(db, PUBLIC_KEY, False))


SHARE_NETS = {"whatsapp": "https://wa.me/?text={t}%20{u}", "facebook": "https://www.facebook.com/sharer/sharer.php?u={u}",
              "x": "https://twitter.com/intent/tweet?text={t}&url={u}", "telegram": "https://t.me/share/url?url={u}&text={t}"}
SHARE_AR = {"whatsapp": "واتساب", "facebook": "فيسبوك", "x": "إكس", "telegram": "تيليغرام"}


def share_url(net: str, page_url: str, title: str) -> str:
    from urllib.parse import quote

    return SHARE_NETS[net].format(u=quote(page_url, safe=""), t=quote(title, safe=""))


def public_html(db: Session, items: list[Bulletin], one: bool = False) -> str:
    from html import escape

    from marsad.core.public_page import org_name, shell

    org = org_name(db)
    arts = []
    for b in items:
        body = []
        for s in b.sections or []:
            body.append(f"<h3>{escape(s.get('title', ''))}</h3>")
            for kind, val in blocks(_safe(db, s.get("body", ""))):
                if kind == "list":
                    body.append("<ul>" + "".join(f"<li>{escape(x)}</li>" for x in val) + "</ul>")
                else:
                    body.append(f"<p>{escape(val)}</p>")
        head = f"<h2>{escape(b.title)}</h2>" if one else f'<h2><a href="/public/bulletins/{b.id}">{escape(b.title)}</a></h2>'
        share = ""
        if one:  # روابط مشاركة عادية (لا أزرار من مواقع أخرى ولا ملفات تعريف): تمر بالعدّاد ثم تفتح الموقع
            share = '<p class="sh mu">شارك النشرة: ' + " · ".join(
                f'<a href="/public/bulletins/{b.id}/share/{k}" rel="nofollow noopener">{v}</a>' for k, v in SHARE_AR.items()) + "</p>"
        arts.append(f"<article>{head}{''.join(body) if one or len(items) == 1 else ''}{share}</article>")
    content = "".join(arts) or "<p>لا نشرات منشورة بعد.</p>"
    intro = f'<h1>نشرة الشائعات الأسبوعية</h1><p class="mu">{escape(org)}: ما تحققنا منه كل أسبوع، بعد مراجعة المحرر واعتماده.</p>'
    return shell(db, "نشرة الشائعات", intro + content)
