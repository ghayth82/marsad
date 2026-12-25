"""مراجعة توازن الاختيار الداخلية (N20): على من نتحقق؟ حصص التحققات حسب صفة القائل (وقائمته) وحسب الموضوع.

قاعدة مكتب الانتخابات باقية: لا لوحة نتائج، ولا «كم كذبة»، ولا أحكام لكل شخص. حصص فقط، داخلية، تدخل «ملف الاعتماد»
دليلًا على سياسة الاختيار (IFCN المبدأ الأول: ألّا نركّز بلا مبرر على طرف واحد).
"""

from __future__ import annotations

from collections import Counter
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.db import utcnow
from marsad.models.claims import Claim, Verdict

NOTE = "حصص من التحققات لا أحكام: لا عدد «أكاذيب» لأحد، ولا ترتيب. داخلي للفريق ولملف الاعتماد."
MIN_SHOW = 5  # لا تُعرض قائمة أو حزب أقل من 5 تحققات (لا يُستنتج منها شخص)


def panel(db: Session, days: int = 365) -> dict:
    from marsad.analytics.topics import claim_topic
    from marsad.models.deskx import SpeakerLink, SpeakerProfile

    since = utcnow() - timedelta(days=days)
    ids = set(db.scalars(select(Verdict.claim_id).where(Verdict.status == "approved", Verdict.approved_at >= since)))
    if not ids:
        return {"total": 0, "by_role": [], "by_list": [], "by_topic": [], "note": NOTE, "days": days}
    roles, lists, topics = Counter(), Counter(), Counter()
    links = {cid: eid for cid, eid in db.execute(select(SpeakerLink.claim_id, SpeakerLink.entity_id).where(SpeakerLink.claim_id.in_(ids)))}
    profs = {p.entity_id: p for p in db.scalars(select(SpeakerProfile).where(SpeakerProfile.entity_id.in_(set(links.values()) or {-1})))}
    for c in db.scalars(select(Claim).where(Claim.id.in_(ids))):
        p = profs.get(links.get(c.id))
        roles[(p.role if p and p.role else ("دون قائل محدد" if not c.speaker else "قائل غير مصنّف"))] += 1
        if p and p.list_name:
            lists[p.list_name] += 1
        topics[claim_topic(db, c.id, c.text, c.tags)] += 1
    n = len(ids)
    share = lambda cnt, floor=0: [{"key": k, "n": v, "pct": round(100 * v / n, 1)} for k, v in cnt.most_common() if v >= floor]  # noqa: E731
    return {"total": n, "by_role": share(roles), "by_list": share(lists, MIN_SHOW), "by_topic": share(topics), "note": NOTE, "days": days}
