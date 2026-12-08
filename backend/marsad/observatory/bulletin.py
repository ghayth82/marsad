"""نشرة الإشاعات الأسبوعية: مسودة تلقائية (في موعد أسبوعي يحدده المدير) أو بضغطة «أنشئ الآن».

ما تحويه: أحكام الأسبوع المعتمدة (ومعها «كيف تحققنا» إن اعتُمد)، والأكثر انتشارًا (بعدد المواد والمنشورات التي ظهر فيها
الادّعاء خلال الأسبوع)، وما عاد من إشاعات محكومة، والموضوعات. لا تقييم مواقع فيها إطلاقًا، ولا أسماء جهات النشر، ولا أسماء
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

SCHEDULE_KEY = "bulletin.schedule"
PUBLIC_KEY = "bulletins.public"
DEFAULT_SCHEDULE = {"enabled": True, "weekday": 6, "time": "09:00"}  # الأحد التاسعة صباحًا بالتوقيت المحلي
DAYS_AR = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
SECTION_KEYS = ["intro", "verdicts", "spread", "returns", "topics", "closing"]
MAX_SECTIONS = 12
MAX_BODY = 12000
TOP = 6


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


def _q(text: str, n: int = 160) -> str:
    t = " ".join((text or "").split())
    return f"«{t if len(t) <= n else t[: n - 1] + '…'}»"


def _label(c: Claim) -> str:
    v = howwe.current(c)
    return f"الحكم: {v.label}" if v else "لم يصدر حكم بعد"


def build(db: Session, start: datetime, end: datetime) -> tuple[list[dict], dict]:
    """أقسام المسودة وما بُنيت منه. الفترة [start, end)."""
    from marsad.reports.core import _latest_verdicts

    tz = _tz(db)
    verdicts = _latest_verdicts(db, start, end)
    new_count = db.scalar(select(func.count(Claim.id)).where(Claim.created_at >= start, Claim.created_at < end)) or 0

    apps = db.execute(select(ClaimItem.claim_id, ClaimItem.kind).where(ClaimItem.added_at >= start, ClaimItem.added_at < end)).all()
    spread_n = Counter(cid for cid, _ in apps)
    returns_n = Counter(cid for cid, kind in apps if kind == "return")
    spread = [(db.get(Claim, cid), n) for cid, n in spread_n.most_common(TOP)]
    spread = [(c, n) for c, n in spread if c is not None and n >= 2]
    returned = [(db.get(Claim, cid), n) for cid, n in returns_n.most_common(TOP)]
    returned = [(c, n) for c, n in returned if c is not None]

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
    got = f"سجّلنا {count_ar(new_count, 'claim')} للتحقق" if new_count else "لم نسجّل ادّعاءات جديدة"
    done = f"اعتمدنا {count_ar(len(verdicts), 'verdict')} بعد التحقق" if verdicts else "لم نعتمد أحكامًا"
    secs.append({"key": "intro", "title": "ملخص الأسبوع", "body": f"خلال الأسبوع {period}: {got}، و{done}."})
    lines = []
    for c, v, corrected in verdicts:
        lines.append(f"- {_q(c.text)} — **{v.label}** (درجة الدليل: {v.evidence_grade})" + (" · صُحّح بعد اعتماده" if corrected else ""))
        how = howwe.approved_text(db, c, v)
        if how:
            lines.append("  كيف تحققنا: " + " ".join(how.split()))
    secs.append({"key": "verdicts", "title": "أحكام الأسبوع", "body": "\n".join(lines) or "لم تُعتمد أحكام هذا الأسبوع."})
    secs.append({"key": "spread", "title": "الأكثر انتشارًا",
                 "body": "\n".join(f"- {_q(c.text)} — ظهر {count_ar(n, 'time')} في ما رصدناه من مواد ومنشورات · {_label(c)}"
                                   for c, n in spread) or "لم يتكرر ظهور ادّعاء بعينه هذا الأسبوع."})
    secs.append({"key": "returns", "title": "إشاعات عادت",
                 "body": "\n".join(f"- {_q(c.text)} — عادت {count_ar(n, 'time')} بعد التحقق منها · {_label(c)}" for c, n in returned)
                 or "لم تعد إشاعة سبق التحقق منها هذا الأسبوع."})
    secs.append({"key": "topics", "title": "الموضوعات",
                 "body": "\n".join(f"- {t}: {count_ar(n, 'claim')}" for t, n in topics.most_common()) or "لا ادّعاءات هذا الأسبوع."})
    secs.append({"key": "closing", "title": "قبل أن تشارك",
                 "body": "إن وصلتك صورة أو رسالة أو مقطع لست متأكدًا منه، لا تشاركه قبل أن تتحقق، وأرسله إلينا لنفحصه."})
    data = {"verdicts": [c.id for c, _, _ in verdicts], "spread": [[c.id, n] for c, n in spread],
            "returns": [[c.id, n] for c, n in returned], "topics": dict(topics), "new_claims": new_count}
    return secs, data


def title_for(db: Session, start: datetime, end: datetime) -> str:
    tz = _tz(db)
    last_day = (_aware(end).astimezone(tz) - timedelta(seconds=1)).date()
    return f"نشرة الإشاعات الأسبوعية {date_ar(_aware(start).astimezone(tz).date())} – {date_ar(last_day)}"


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
    from marsad.models.engines import Notification

    db.add(Notification(kind="report.bulletin", text=f"مسودة «{b.title}» جاهزة للمراجعة والاعتماد: /observatory/bulletin/{b.id}"))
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
        title = str(s.get("title", "")).strip()[:200]
        body = str(s.get("body", "")).replace("\r\n", "\n").strip()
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
        t = title.strip()[:300]
        if len(t) < 3:
            raise BulletinError("اكتب عنوانًا للنشرة")
        b.title = t
    b.sections = secs
    b.status, b.approved_by, b.approved_at = "draft", None, None  # أي تعديل بعد الاعتماد يعيدها مسودة تُعتمد من جديد
    b.updated_by, b.updated_at = user.id, utcnow()
    record(db, user, "bulletin.edit", "bulletin", str(b.id), {"status": was}, {"status": "draft", "title": b.title})
    return b


def approve(db: Session, user: User, b: Bulletin, ok: bool = True) -> Bulletin:
    was = b.status
    if ok:
        b.status, b.approved_by, b.approved_at = "approved", user.id, utcnow()
    else:
        b.status, b.approved_by, b.approved_at = "draft", None, None
    record(db, user, "bulletin.approve" if ok else "bulletin.unapprove", "bulletin", str(b.id), {"status": was}, {"status": b.status})
    return b


def view(db: Session, b: Bulletin, full: bool = True) -> dict:
    out = {"id": b.id, "title": b.title, "status": b.status, "auto": b.auto, "period_start": b.period_start.isoformat(),
           "period_end": b.period_end.isoformat(), "created_at": b.created_at.isoformat(),
           "approved_at": b.approved_at.isoformat() if b.approved_at else None,
           "updated_at": b.updated_at.isoformat() if b.updated_at else None}
    if full:
        users = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_([x for x in (b.approved_by, b.updated_by) if x])))}
        out.update({"sections": b.sections or [], "data": b.data or {}, "approved_by": users.get(b.approved_by, ""),
                    "updated_by": users.get(b.updated_by, "")})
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
        bl.append(("notice", "مسودة لم يعتمدها المحرر بعد. لا تنشرها قبل اعتمادها."))
    for s in b.sections or []:
        bl.append(("h", s.get("title", "")))
        bl.extend(blocks(s.get("body", "")))
    return Doc(b.title, bl, {"name": b.title})


def share_text(b: Bulletin) -> str:
    parts = [f"*{b.title}*"]
    for s in b.sections or []:
        parts.append(f"\n*{s.get('title', '')}*")
        for kind, val in blocks(s.get("body", "")):
            parts.extend(f"• {x}" for x in val) if kind == "list" else parts.append(val)
    return "\n".join(parts).strip()


def is_public(db: Session) -> bool:
    return bool(get_setting(db, PUBLIC_KEY, False))


def public_html(db: Session, items: list[Bulletin], one: bool = False) -> str:
    from html import escape

    from marsad.core.branding import org_display_name

    org = org_display_name(db)
    arts = []
    for b in items:
        body = []
        for s in b.sections or []:
            body.append(f"<h3>{escape(s.get('title', ''))}</h3>")
            for kind, val in blocks(s.get("body", "")):
                if kind == "list":
                    body.append("<ul>" + "".join(f"<li>{escape(x)}</li>" for x in val) + "</ul>")
                else:
                    body.append(f"<p>{escape(val)}</p>")
        head = f"<h2>{escape(b.title)}</h2>" if one else f'<h2><a href="/public/bulletins/{b.id}">{escape(b.title)}</a></h2>'
        arts.append(f"<article>{head}{''.join(body) if one or len(items) == 1 else ''}</article>")
    content = "".join(arts) or "<p>لا نشرات منشورة بعد.</p>"
    return f"""<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>نشرة الإشاعات — {escape(org)}</title>
<style>body{{font-family:system-ui,'Noto Sans Arabic',sans-serif;max-width:760px;margin:24px auto;padding:0 16px;line-height:1.8;color:#18202a}}
article{{border-bottom:1px solid #dde1e5;padding:14px 0}}h2{{font-size:19px;margin:4px 0}}h3{{font-size:16px;margin:14px 0 4px}}.m{{color:#5b6673;font-size:14px}}a{{color:#1d4ed8}}</style>
<h1>نشرة الإشاعات الأسبوعية</h1><p class="m">{escape(org)}: ما تحققنا منه كل أسبوع، بعد مراجعة المحرر واعتماده.</p>{content}</html>"""
