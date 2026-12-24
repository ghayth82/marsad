"""التحذير المبكر الموسمي: قواعد (موسم ومواضيع وكلمات) يعدّلها المحرر.

- «متوقع هذا الأسبوع»: القواعد التي يقع موسمها في الأيام السبعة القادمة، ومعها شائعات سابقة من الموسم نفسه وأحكامها.
- التنبيه: حين يرتفع ذكر كلمات قاعدة في الرصد (آخر 24 ساعة) عن معدّلها المعتاد (المعدّل اليومي في الأيام الأربعة عشر قبلها).

التقويم الهجري هنا حسابي (الجدولي)، وقد يختلف عن رؤية الهلال يومًا أو يومين؛ لذلك تُمدّ نافذة المواسم الهجرية يومين
من كل جهة، ويستطيع المحرر إضافة تواريخ دقيقة لكل سنة («تواريخ يحددها المحرر»).
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from marsad.db import utcnow
from marsad.models.claims import Claim, Verdict
from marsad.models.monitoring import Item
from marsad.models.observatory import ClaimPlace, SeasonRule
from marsad.rbac.service import get_setting, set_setting
from marsad.text import clean_input, normalize_ar

MONTHS_AR = ["كانون الثاني", "شباط", "آذار", "نيسان", "أيار", "حزيران", "تموز", "آب", "أيلول", "تشرين الأول", "تشرين الثاني", "كانون الأول"]
HIJRI_AR = ["محرم", "صفر", "ربيع الأول", "ربيع الآخر", "جمادى الأولى", "جمادى الآخرة", "رجب", "شعبان", "رمضان", "شوال", "ذو القعدة", "ذو الحجة"]
TYPES = {"months": "أشهر من السنة", "month_edges": "آخر الشهر وأوله", "hijri": "أشهر وأيام هجرية", "dates": "تواريخ يحددها المحرر"}
SEEDED_KEY = "seasons.seeded"
HIJRI_PAD = 2  # أيام قبل الموسم الهجري وبعده (فرق الحساب عن رؤية الهلال)
WEEK = 7
BASELINE_DAYS = 14
MIN_MENTIONS = 3

SEEDS: list[dict] = [
    {"seeded": "tawjihi", "name": "التوجيهي", "window": {"type": "months", "months": [6, 1]}, "topics": ["التعليم"],
     "keywords": ["توجيهي", "الثانوية العامة", "امتحانات التوجيهي", "نتائج التوجيهي", "تسريب أسئلة"]},
    {"seeded": "salaries", "name": "الرواتب", "window": {"type": "month_edges", "before": 4, "after": 3}, "topics": ["الرواتب"],
     "keywords": ["رواتب", "صرف الرواتب", "زيادة الرواتب", "رواتب المتقاعدين", "موعد الرواتب"]},
    {"seeded": "winter", "name": "المنخفضات والثلوج", "window": {"type": "months", "months": [12, 1, 2]}, "topics": ["الطقس"],
     "keywords": ["منخفض", "ثلوج", "عاصفة ثلجية", "تعطيل الدوام", "الأرصاد الجوية"]},
    {"seeded": "ramadan_eids", "name": "رمضان والأعياد", "window": {"type": "hijri", "months": [9], "days": [[10, 1, 4], [12, 8, 13]]},
     "topics": ["الاقتصاد", "الخدمات"], "keywords": ["رمضان", "عيد الفطر", "عيد الأضحى", "عطلة العيد", "دوام رمضان", "الأضاحي", "الهلال"]},
    {"seeded": "uni_exams", "name": "الامتحانات الجامعية", "window": {"type": "months", "months": [1, 5, 6]}, "topics": ["التعليم"],
     "keywords": ["امتحانات الجامعة", "الامتحانات النهائية", "تأجيل الامتحانات", "الامتحانات الجامعية", "التعلم عن بعد"]},
    {"seeded": "fuel", "name": "أسعار المحروقات", "window": {"type": "month_edges", "before": 3, "after": 1}, "topics": ["الاقتصاد"],
     "keywords": ["أسعار المحروقات", "البنزين", "الديزل", "السولار", "تسعيرة المشتقات النفطية", "أسعار الوقود"]},
    # أُضيفت في 24 ديسمبر: تُضاف مرة واحدة للأنظمة القائمة أيضًا (ما حذفه المحرر لا يعود)
    {"seeded": "tawjihi_results", "name": "نتائج التوجيهي", "window": {"type": "months", "months": [8, 2]}, "topics": ["التعليم"],
     "keywords": ["نتائج التوجيهي", "نتائج الثانوية العامة", "أوائل التوجيهي", "موعد النتائج", "تسريب النتائج", "معدلات القبول"]},
    {"seeded": "back_to_school", "name": "العودة إلى المدارس", "window": {"type": "months", "months": [8, 9]}, "topics": ["التعليم"],
     "keywords": ["دوام المدارس", "بدء العام الدراسي", "العودة إلى المدارس", "الكتب المدرسية", "الزي المدرسي", "تأجيل الدوام"]},
    {"seeded": "summer_heat", "name": "موجات الحر والحرائق", "window": {"type": "months", "months": [6, 7, 8]}, "topics": ["الطقس", "الأمن"],
     "keywords": ["موجة حر", "موجة الحر", "درجات الحرارة", "حرائق", "حريق غابات", "انقطاع الكهرباء", "ضربة شمس"]},
    {"seeded": "new_year", "name": "رأس السنة", "window": {"type": "months", "months": [12, 1]}, "topics": ["الاقتصاد", "الأمن"],
     "keywords": ["رأس السنة", "ليلة رأس السنة", "عطلة رأس السنة", "الألعاب النارية", "أسعار السنة الجديدة", "الضرائب الجديدة"]},
]


class SeasonError(ValueError):
    pass


# ---------- التقويم الهجري (حسابي) ----------

_EPOCH = date(622, 7, 19).toordinal()  # 1 محرم 1 هـ (تقويم ميلادي مُمدّ)


def _hijri_ord(y: int, m: int, d: int) -> int:
    return d + math.ceil(29.5 * (m - 1)) + (y - 1) * 354 + (3 + 11 * y) // 30 + _EPOCH - 1


def to_hijri(g: date) -> tuple[int, int, int]:
    """التاريخ الهجري الحسابي (سنة، شهر، يوم) لتاريخ ميلادي."""
    o = g.toordinal()
    y = (30 * (o - _EPOCH) + 10646) // 10631
    m = min(12, math.ceil((o - (29 + _hijri_ord(y, 1, 1))) / 29.5) + 1)
    m = max(1, m)
    d = o - _hijri_ord(y, m, 1) + 1
    return y, m, d


def from_hijri(y: int, m: int, d: int) -> date:
    return date.fromordinal(_hijri_ord(y, m, d))


# ---------- النوافذ ----------

def _ranges(w: dict) -> list[tuple[date, date]]:
    out = []
    for r in w.get("ranges") or []:
        try:
            a, b = date.fromisoformat(str(r["from"])), date.fromisoformat(str(r["to"]))
        except (KeyError, ValueError, TypeError):
            continue
        out.append((min(a, b), max(a, b)))
    return out


def _hijri_hit(w: dict, d: date) -> bool:
    for k in range(-HIJRI_PAD, HIJRI_PAD + 1):  # الحساب قد يسبق الرؤية أو يتأخر عنها يومًا أو يومين
        _, m, day = to_hijri(d + timedelta(days=k))
        if m in (w.get("months") or []):
            return True
        if any(m == int(x[0]) and int(x[1]) <= day <= int(x[2]) for x in (w.get("days") or []) if len(x) == 3):
            return True
    return False


def in_window(w: dict, d: date) -> bool:
    if any(a <= d <= b for a, b in _ranges(w)):
        return True
    t = w.get("type")
    if t == "months":
        return d.month in (w.get("months") or [])
    if t == "month_edges":
        last = (d.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        return (last.day - d.day) < int(w.get("before", 3)) or d.day <= int(w.get("after", 3))
    if t == "hijri":
        return _hijri_hit(w, d)
    return False


def _days(n: int) -> str:
    return "يوم" if n == 1 else "يومين" if n == 2 else f"{n} أيام" if n <= 10 else f"{n} يومًا"


def describe(w: dict, today: date | None = None) -> str:
    t = w.get("type")
    parts = []
    if t == "months":
        parts.append("، ".join(MONTHS_AR[m - 1] for m in season_order(w.get("months") or [])))
    elif t == "month_edges":
        b, a = int(w.get("before", 3)), int(w.get("after", 3))
        parts.append("، و".join(x for x in (f"آخر {_days(b)} من الشهر" if b else "", f"أول {_days(a)} من الشهر التالي" if a else "") if x))
    elif t == "hijri":
        hm = [HIJRI_AR[m - 1] for m in (w.get("months") or []) if 1 <= m <= 12]
        hd = [f"{a}–{b} {HIJRI_AR[m - 1]}" for m, a, b in (w.get("days") or []) if 1 <= m <= 12]
        parts.append("، ".join(hm + hd) + " (بالحساب، وقد يختلف يومًا أو يومين عن الرؤية)")
    rs = _ranges(w)
    if rs:
        from marsad.core.arabic import date_ar

        parts.append("تواريخ محددة: " + "، ".join(f"{date_ar(a)}–{date_ar(b)}" for a, b in rs[:6]))
    return " · ".join(p for p in parts if p) or "لم يُحدَّد موعد"


def _local_today(db: Session, now: datetime | None = None) -> date:
    from marsad.core.exports import context

    return (now or utcnow()).astimezone(context(db).tz).date()


def week_days(start: date) -> list[date]:
    return [start + timedelta(days=i) for i in range(WEEK)]


def hits_this_week(rule: SeasonRule, start: date) -> list[date]:
    return [d for d in week_days(start) if in_window(rule.window or {}, d)]


# ---------- القواعد ----------

_FIRST_SEEDS = ["tawjihi", "salaries", "winter", "ramadan_eids", "uni_exams", "fuel"]


def ensure_seeded(db: Session) -> None:
    """القواعد الجاهزة تُضاف مرة واحدة لكل قاعدة؛ ما يحذفه المحرر لا يعود. الإعداد يحفظ مفاتيح ما أُضيف من قبل
    (والقيمة القديمة True تعني القواعد الست الأولى)، فتصل القواعد الجديدة إلى الأنظمة القائمة."""
    done = get_setting(db, SEEDED_KEY, False)
    done = set(_FIRST_SEEDS) if done is True else set(done or [])
    todo = [s for s in SEEDS if s["seeded"] not in done]
    if not todo:
        return
    have = set(db.scalars(select(SeasonRule.seeded)))
    for s in todo:
        if s["seeded"] not in have:
            db.add(SeasonRule(**s))
    set_setting(db, SEEDED_KEY, sorted(done | {s["seeded"] for s in todo}))
    db.flush()


def season_order(months: list[int]) -> list[int]:
    """الأشهر بترتيب الموسم لا بترتيب السنة: [12، 1، 2] لا [1، 2، 12]؛ [6، 7، 8] كما هي."""
    ms = sorted(set(m for m in months if 1 <= m <= 12))
    if len(ms) < 2:
        return ms
    gaps = [((ms[(i + 1) % len(ms)] - ms[i]) % 12, i) for i in range(len(ms))]
    _g, i = max(gaps)  # أكبر فجوة بين شهرين متتاليين: الموسم يبدأ بعدها
    start = (i + 1) % len(ms)
    return ms[start:] + ms[:start]


def _clean_list(v, limit: int, size: int = 60) -> list[str]:
    out = []
    for x in v or []:
        x = clean_input(x)[:size]
        if x and x not in out:
            out.append(x)
    return out[:limit]


def _months(v, what: str) -> list[int]:
    out = set()
    for m in v or []:
        try:
            n = int(m)
        except (TypeError, ValueError):
            raise SeasonError(f"{what} رقم من 1 إلى 12") from None
        if not 1 <= n <= 12:
            raise SeasonError(f"{what} رقم من 1 إلى 12")
        out.add(n)
    return sorted(out)


def validate(data: dict) -> dict:
    from marsad.observatory.places import TOPICS

    name = clean_input(data.get("name", ""))
    if len(name) < 2:
        raise SeasonError("اكتب اسم الموسم (مثل: التوجيهي)")
    w = data.get("window") or {}
    t = w.get("type")
    if t not in TYPES:
        raise SeasonError("اختر متى يأتي الموسم")
    out: dict = {"type": t}
    if t == "months":
        months = _months(w.get("months"), "الشهر")
        if not months:
            raise SeasonError("اختر شهرًا واحدًا على الأقل")
        out["months"] = months
    elif t == "month_edges":
        try:
            out["before"], out["after"] = max(0, min(15, int(w.get("before", 3)))), max(0, min(15, int(w.get("after", 3))))
        except (TypeError, ValueError):
            raise SeasonError("عدد الأيام رقم بين 0 و15") from None
        if out["before"] + out["after"] == 0:
            raise SeasonError("حدد يومًا واحدًا على الأقل من آخر الشهر أو أوله")
    elif t == "hijri":
        out["months"] = _months(w.get("months"), "الشهر الهجري")
        days = []
        for x in w.get("days") or []:
            try:
                m, a, b = (int(v) for v in x)
            except (TypeError, ValueError):
                raise SeasonError("أيام الشهر الهجري: الشهر ثم يوم البداية ثم يوم النهاية") from None
            if not 1 <= m <= 12:
                raise SeasonError("الشهر الهجري رقم من 1 إلى 12")
            # بالحساب الجدولي: الأشهر الفردية 30 يومًا والزوجية 29، وذو الحجة 30 في السنة الكبيسة
            last = 30 if m % 2 == 1 or m == 12 else 29
            if not (1 <= a <= last and 1 <= b <= last):
                raise SeasonError(f"شهر {HIJRI_AR[m - 1]} لا يزيد على {last} يومًا")
            if b < a:
                raise SeasonError(f"يوم النهاية قبل يوم البداية في {HIJRI_AR[m - 1]}")
            days.append([m, a, b])
        out["days"] = days
        if not out["months"] and not days:
            raise SeasonError("اختر شهرًا هجريًا أو أيامًا منه")
    ranges = []
    for r in w.get("ranges") or []:
        try:
            a, b = date.fromisoformat(str(r.get("from"))), date.fromisoformat(str(r.get("to")))
        except (ValueError, TypeError, AttributeError):
            raise SeasonError("التاريخ بصيغة يوم/شهر/سنة صحيحة") from None
        if not (1900 <= a.year <= 2100 and 1900 <= b.year <= 2100):
            raise SeasonError("السنة بين 1900 و2100")
        if b < a:
            raise SeasonError("تاريخ النهاية قبل البداية")
        if (b - a).days > 120:
            raise SeasonError("الفترة الواحدة لا تزيد على 120 يومًا")
        ranges.append({"from": a.isoformat(), "to": b.isoformat()})
    if ranges:
        out["ranges"] = ranges[:20]
    if t == "dates" and not ranges:
        raise SeasonError("أضف فترة واحدة على الأقل")
    raw_kw = _clean_list(data.get("keywords"), 30)
    keywords = [k for k in raw_kw if normalize_ar(k)]
    if raw_kw and len(keywords) < len(raw_kw):
        raise SeasonError("كلمة مراقبة بلا حروف (رموز أو مسافات فقط). اكتب كلمة يمكن البحث عنها.")
    if not keywords:
        raise SeasonError("أضف كلمة واحدة على الأقل يُراقب ذكرها في الرصد")
    topics = [t for t in _clean_list(data.get("topics"), 8) if t in TOPICS]
    return {"name": name[:120], "window": out, "topics": topics, "keywords": keywords, "active": bool(data.get("active", True))}


def view(r: SeasonRule, today: date | None = None) -> dict:
    out = {"id": r.id, "name": r.name, "window": r.window or {}, "when": describe(r.window or {}), "topics": r.topics or [],
           "keywords": r.keywords or [], "active": r.active, "seeded": bool(r.seeded),
           "last_alert_at": r.last_alert_at.isoformat() if r.last_alert_at else None}
    if today is not None:
        hits = hits_this_week(r, today)
        out["this_week"] = [d.isoformat() for d in hits]
        out["now"] = in_window(r.window or {}, today)
    return out


# ---------- ذكر الكلمات في الرصد ----------

def _kw_clause(keywords: list[str]):
    terms = [normalize_ar(k) for k in keywords if normalize_ar(k)]
    return or_(*[Item.norm.contains(t, autoescape=True) for t in terms]) if terms else None


def mentions(db: Session, rule: SeasonRule, now: datetime | None = None) -> dict:
    """المواد التي ذكرت كلمات القاعدة في آخر 24 ساعة، ومعدّلها اليومي في الأيام الأربعة عشر قبلها."""
    now = now or utcnow()
    clause = _kw_clause(rule.keywords or [])
    if clause is None:
        return {"recent": 0, "baseline": 0.0, "rising": False}
    recent = db.scalar(select(func.count(Item.id)).where(clause, Item.captured_at >= now - timedelta(hours=24),
                                                         Item.captured_at <= now)) or 0
    base_n = db.scalar(select(func.count(Item.id)).where(clause, Item.captured_at >= now - timedelta(days=BASELINE_DAYS + 1),
                                                         Item.captured_at < now - timedelta(hours=24))) or 0
    baseline = base_n / BASELINE_DAYS
    rising = recent >= MIN_MENTIONS and recent >= 2 * baseline + 1
    return {"recent": int(recent), "baseline": round(baseline, 1), "rising": bool(rising)}


def scan(db: Session, now: datetime | None = None) -> int:
    """تنبيه «موسم بدأ الحديث عنه» لكل قاعدة مفعّلة موسمها قريب وارتفع ذكرها؛ مرة في اليوم على الأكثر لكل قاعدة."""
    from marsad.core.arabic import count_ar
    from marsad.models.engines import Notification

    now = now or utcnow()
    today = _local_today(db, now)
    made = 0
    for r in db.scalars(select(SeasonRule).where(SeasonRule.active.is_(True))):
        if not hits_this_week(r, today - timedelta(days=2)):  # الموسم جارٍ أو قريب
            continue
        last = r.last_alert_at
        if last is not None and (last if last.tzinfo else last.replace(tzinfo=timezone.utc)) > now - timedelta(hours=24):
            continue
        m = mentions(db, r, now)
        if not m["rising"]:
            continue
        usual = f"نحو {m['baseline']:g} يوميًا عادة" if m["baseline"] else "ولم تُذكر تقريبًا في الأسبوعين السابقين"
        db.add(Notification(kind="rumor.season", text=f"موسم «{r.name}»: بدأ الحديث عنه في الرصد — {count_ar(m['recent'], 'item')} "
                                                      f"في 24 ساعة ({usual}). راجع شائعات المواسم السابقة: /observatory/seasons"))
        r.last_alert_at = now
        made += 1
    return made


# ---------- «متوقع هذا الأسبوع» ----------

def past_rumors(db: Session, rule: SeasonRule, today: date, limit: int = 5, scan_n: int = 3000) -> list[dict]:
    """شائعات سابقة من الموسم نفسه (قبل هذا الأسبوع) بموضوع القاعدة أو كلماتها، وأحكامها المعتمدة."""
    from marsad.core.exports import context

    tz = context(db).tz
    terms = [normalize_ar(k) for k in rule.keywords or [] if normalize_ar(k)]
    topics = set(rule.topics or [])
    cutoff = today - timedelta(days=WEEK)
    approved = select(Verdict.claim_id).where(Verdict.status == "approved")
    rows = db.scalars(select(Claim).where(Claim.id.in_(approved)).order_by(Claim.id.desc()).limit(scan_n)).all()
    place = {p.claim_id: p.topic for p in db.scalars(select(ClaimPlace).where(ClaimPlace.claim_id.in_([c.id for c in rows])))}
    out = []
    for c in rows:
        when = (c.first_seen_at or c.created_at)
        when = (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).astimezone(tz).date()
        if when > cutoff or not in_window(rule.window or {}, when):
            continue
        norm = c.norm or normalize_ar(c.text)
        if not (any(t in norm for t in terms) or (topics and place.get(c.id) in topics)):
            continue
        v = next((x for x in reversed(c.verdicts) if x.status == "approved"), None)
        if v is None:
            continue
        out.append({"id": c.id, "text": c.text[:200], "label": v.label, "date": when.isoformat(), "link": f"/claims/{c.id}",
                    "year": when.year, "last_year": (today - when).days >= 180})
        if len(out) >= limit * 6:
            break
    # شائعات الموسم نفسه في السنوات الماضية أولًا (ما عاد بعد سنة أهم ما يُتوقع)، ثم ما سبق هذا الأسبوع من الموسم الحالي
    older = [x for x in out if x["last_year"]]
    recent = [x for x in out if not x["last_year"]]
    k = min(len(older), max(limit - len(recent), (limit + 1) // 2))
    return (older[:k] + recent)[:limit]


def expected(db: Session, now: datetime | None = None) -> dict:
    today = _local_today(db, now)
    ensure_seeded(db)
    out = []
    for r in db.scalars(select(SeasonRule).where(SeasonRule.active.is_(True)).order_by(SeasonRule.id)):
        hits = hits_this_week(r, today)
        if not hits:
            continue
        m = mentions(db, r, now)
        out.append({**view(r, today), "starts": hits[0].isoformat(), "mentions": m, "past": past_rumors(db, r, today)})
    return {"today": today.isoformat(), "seasons": out, "hijri_today": list(to_hijri(today))}
