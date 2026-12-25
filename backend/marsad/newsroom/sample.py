"""«جرّب على بيانات تجريبية» (N7): مساحة تجريبية ليوم التقييم، واضحة العلامة وقابلة للإزالة.

- تُحمَّل في تثبيت لم تُسجَّل فيه شائعة بعد فقط، فلا تختلط ببيانات حقيقية.
- كل ما فيها مخترع: مواقع بأسماء وهمية على نطاق `.invalid` (لا يُفتح أبدًا، والمصادر متوقفة فلا يُجلب شيء)،
  وحسابات لا وجود لها، و40 شائعة في كل المراحل، وحملة، وتصحيح، واعتراض، وأرقام في تبويب الأثر.
- شريط دائم «مساحة تجريبية — لا شيء هنا حقيقي» ما دامت محمّلة، وزر واحد يزيلها كلها (الصفوف التي أضافتها وحدها).
"""

from __future__ import annotations

import hashlib
import random
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.models.claims import Appeal, Claim, ClaimItem, Evidence, Verdict
from marsad.models.monitoring import Item, ItemVersion, Outlet, Source
from marsad.newsroom.common import NewsroomError
from marsad.rbac.service import get_setting, set_setting
from marsad.text import normalize_ar

KEY = "newsroom.sample"
BAND = "مساحة تجريبية — لا شيء هنا حقيقي"
OUTLETS = ["صحيفة الأفق (تجريبي)", "موقع المدار (تجريبي)", "قناة الواحة (تجريبي)", "شبكة النخلة (تجريبي)"]
RUMORS = [
    ("الحكومة تقرر تعطيل الدوام الرسمي أسبوعًا كاملًا بسبب المنخفض", "مضلل"),
    ("صورة لفيضان في وسط المدينة اليوم", "خطأ"),
    ("رفع سعر الخبز إلى دينار للكيلو اعتبارًا من الشهر المقبل", "خطأ"),
    ("وزارة الصحة تعلن عن لقاح جديد إلزامي لطلاب المدارس", "مضلل"),
    ("صرف الرواتب قبل موعدها بثلاثة أيام هذا الشهر", "صحيح"),
    ("إغلاق الطريق الصحراوي بالكامل لمدة شهر للصيانة", "صحيح جزئيًا"),
    ("انقطاع الكهرباء عن العاصمة ليومين بسبب عطل في المحطة", "خطأ"),
    ("تسريب أسئلة امتحان الرياضيات قبل موعده", "غير مثبت"),
    ("فيديو لحريق في سوق شعبي يعود لهذا الأسبوع", "مضلل"),
    ("منح كل أسرة مبلغ مئتي دينار دعمًا للتدفئة", "خطأ"),
]
STATES = ["new", "assigned", "investigating", "proposed", "verdict", "dismissed"]


def state(db: Session) -> dict:
    s = get_setting(db, KEY, {}) or {}
    return {"active": bool(s.get("active")), "band": BAND if s.get("active") else "", "counts": {k: len(v) for k, v in (s.get("ids") or {}).items()},
            "can_load": not s.get("active") and not db.scalar(select(func.count(Claim.id)))}


def load(db: Session, actor) -> dict:
    if (get_setting(db, KEY, {}) or {}).get("active"):
        raise NewsroomError("المساحة التجريبية محمّلة بالفعل.")
    if db.scalar(select(func.count(Claim.id))):
        raise NewsroomError("في البرنامج شائعات حقيقية؛ المساحة التجريبية لتثبيت جديد فقط، فلا تختلط البيانات.")
    rnd = random.Random(2026)
    now = utcnow()
    ids: dict[str, list[int]] = {"outlets": [], "sources": [], "items": [], "claims": [], "campaigns": []}
    outlets, sources = [], []
    for i, name in enumerate(OUTLETS):
        o = Outlet(name=name, kind="news", country="تجريبي", website=f"https://outlet{i + 1}.sample.invalid", tags=["تجريبي"])
        db.add(o)
        db.flush()
        s = Source(outlet_id=o.id, url=f"https://outlet{i + 1}.sample.invalid/feed", kind="manual", title=name, active=False,
                   status="paused", meta={"sample": True})
        db.add(s)
        db.flush()
        outlets.append(o)
        sources.append(s)
        ids["outlets"].append(o.id)
        ids["sources"].append(s.id)
    for n in range(40):
        text, label = RUMORS[n % len(RUMORS)]
        if n >= len(RUMORS):
            text = f"{text} (رواية {n // len(RUMORS) + 1})"
        seen = now - timedelta(days=rnd.randint(1, 55), hours=rnd.randint(0, 23))
        st = STATES[n % len(STATES)]
        c = Claim(text=text, norm=normalize_ar(text), status=st, origin="manual", first_seen_at=seen, created_at=seen,
                  created_by=actor.id, tags=["تجريبي"], meta={"sample": True},
                  priority=["normal", "high", "urgent"][n % 3])
        if st in ("assigned", "investigating", "proposed"):
            c.assignee_id, c.assigned_at, c.due_at = actor.id, seen, now + timedelta(hours=2 + n % 30)  # مهل قادمة لا منتهية كلها
        db.add(c)
        db.flush()
        ids["claims"].append(c.id)
        for k in range(rnd.randint(1, 4)):
            src = sources[(n + k) % len(sources)]
            t = seen + timedelta(hours=k * 2)
            it = Item(source_id=src.id, outlet_id=src.outlet_id, url=f"https://outlet{(n + k) % 4 + 1}.sample.invalid/n/{n}-{k}",
                      title=text, text=f"{text}. خبر تجريبي لا وجود له.", published_at=t, captured_at=t, norm=normalize_ar(text),
                      content_hash=hashlib.sha256(f"{n}-{k}".encode()).hexdigest(), meta={"sample": True})
            db.add(it)
            db.flush()
            ids["items"].append(it.id)
            db.add(ItemVersion(item_id=it.id, version=1, change="new", title=it.title, text=it.text, captured_at=t))
            db.add(ClaimItem(claim_id=c.id, item_id=it.id, kind="first" if k == 0 else "appearance", added_at=t))
            if k == 0:
                c.first_item_id = it.id
        db.add(Evidence(claim_id=c.id, kind="link", title="بيان رسمي (تجريبي)", url="https://gov.sample.invalid/statement",
                        grade="قاطع" if n % 2 else "مؤشر قوي", note="دليل تجريبي", added_by=actor.id, data={"source_level": "primary"}))
        db.add(Evidence(claim_id=c.id, kind="link", title="تقرير صحفي (تجريبي)", url="https://outlet2.sample.invalid/report",
                        grade="مؤشر قوي", added_by=actor.id, data={"source_level": "secondary"}))
        if st in ("proposed", "verdict"):
            v = Verdict(claim_id=c.id, label=label, evidence_grade="قاطع", explanation="شرح تجريبي: لا شيء هنا حقيقي.",
                        author_id=actor.id, status="proposed", created_at=seen + timedelta(hours=3))
            if st == "verdict":
                v.status, v.approved_by, v.approved_at = "approved", actor.id, seen + timedelta(hours=rnd.randint(2, 30))
                v.meta = {"self_approved": True}
                # «صحّحه ناشره»: حُذف أحد الأخبار بعد الحكم
                if n % 4 == 0 and c.first_item_id:
                    db.add(ItemVersion(item_id=c.first_item_id, version=2, change="delete", title="", text="",
                                       captured_at=v.approved_at + timedelta(hours=5)))
            db.add(v)
    db.flush()
    # اعتراض وتصحيح
    target = next((db.get(Claim, i) for i in ids["claims"] if db.get(Claim, i).status == "verdict"), None)
    if target is not None:
        db.add(Appeal(claim_id=target.id, complainant="قارئ (تجريبي)", channel="بريد", text="أرى أن الحكم يحتاج مراجعة (تجريبي)",
                      received_at=now - timedelta(days=3), due_at=now + timedelta(days=4), created_by=actor.id))
        from marsad.models.org import Correction

        db.add(Correction(claim_id=target.id, before={"label": "غير مثبت"}, after={"label": "خطأ"}, reason="دليل جديد (تجريبي)",
                          by=actor.id, at=now - timedelta(days=2)))
    from marsad.models.campaigns import Campaign

    camp = Campaign(text="نص مكرر تجريبي تنشره حسابات مخترعة", items=[{"account": f"@sample_{i}", "title": "نص مكرر تجريبي",
                                                                      "url": "", "time": now.isoformat()} for i in range(6)],
                    accounts=[f"@sample_{i}" for i in range(6)], first_at=now - timedelta(hours=6), last_at=now - timedelta(hours=5),
                    size=6, similarity=0.95, status="new", note="حملة تجريبية")
    db.add(camp)
    db.flush()
    ids["campaigns"].append(camp.id)
    set_setting(db, KEY, {"active": True, "ids": ids, "by": actor.id, "at": now.isoformat()}, actor)
    db.flush()
    record(db, actor, "sample.load", "setting", KEY, None, {k: len(v) for k, v in ids.items()})
    return state(db)


def remove(db: Session, actor) -> dict:
    s = get_setting(db, KEY, {}) or {}
    if not s.get("active"):
        raise NewsroomError("لا مساحة تجريبية محمّلة.")
    ids = s.get("ids") or {}
    from marsad.models.campaigns import Campaign

    n = 0
    for model, key in ((Claim, "claims"), (Campaign, "campaigns"), (Item, "items"), (Source, "sources"), (Outlet, "outlets")):
        for i in ids.get(key, []):
            row = db.get(model, i)
            if row is not None and (key not in ("claims", "items", "sources") or (row.meta or {}).get("sample")):
                db.delete(row)
                n += 1
        db.flush()
    set_setting(db, KEY, {"active": False, "removed_at": utcnow().isoformat()}, actor)
    db.flush()
    record(db, actor, "sample.remove", "setting", KEY, None, {"rows": n})
    return state(db)
