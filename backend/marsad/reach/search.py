"""«ابحث في أحكامنا» للجمهور، و«قد تكون هذه هي» في نموذج البلاغات قبل الإرسال (r1 N2).

استرجاع فقط: لا يولّد نصًا، فلا اختلاق ممكن. يعرض فقط أحكامًا معتمدة لها صفحة «كيف تحققنا» عامة نشطة، ونصها
مرّ بفحص الخصوصية، وليست سرية ولا مرتبطة بتحقيق. متوقف افتراضيًا (مفتاح عند المدير بجانب الصفحات العامة).
"""

from __future__ import annotations

from html import escape

from sqlalchemy.orm import Session

from marsad.reach import core

SEARCH_PER_HOUR = 60
THRESHOLD = 0.5


def enabled(db: Session) -> bool:
    from marsad.deskx import pages

    return bool(core.settings(db)["public_search"] and pages.settings(db).get("verdict_pages"))


def _publishable(db: Session, c) -> dict | None:
    from marsad.deskx import pages
    from marsad.reach.public import built

    from marsad.claims import sensitivity

    if sensitivity.blocks_public(db, c):  # تحقيق، سرية، تجريبية (من البيانات نفسها)
        return None
    p = pages.page_for(db, c)
    if p is None:
        return None
    from marsad.deskx import public as dpub

    v = dpub.approved(c)
    if v is None:
        return None
    b = built(db, c, v)
    if b is None:
        return None
    return {"claim_id": c.id, "label": b["label_full"] or b["label"], "truth": b["truth"], "claim": b["claim_short"],
            "date": b["date"], "path": f"/public/v/{p.token}"}


def matches(db: Session, text: str, limit: int = 3) -> list[dict]:
    from marsad.claims.core import similar_claims
    from marsad.models.claims import Claim

    text = (text or "").strip()[:2000]
    if len(text) < 6:
        return []
    out = []
    for s in similar_claims(db, text, limit=limit * 4, threshold=THRESHOLD):
        c = db.get(Claim, s["id"])
        if c is None:
            continue
        r = _publishable(db, c)
        if r:
            out.append({**r, "score": round(float(s.get("score", 0)), 2)})
        if len(out) >= limit:
            break
    return out


def render(rows: list[dict]) -> str:
    items = "".join(f'<li class="box"><p><strong>{escape(r["label"])}</strong>' + (f": {escape(r['truth'])}" if r["truth"] else "")
                    + f'</p><p class="mu">يُتداول: «{escape(r["claim"])}» · {escape(r["date"])}</p>'
                      f'<p><a href="{escape(r["path"])}">كيف تحققنا</a></p></li>' for r in rows)
    return f'<ul style="list-style:none;padding:0" data-matches>{items}</ul>'


def tip_suggestions(db: Session, text: str) -> str:
    """كتلة «قد تكون هذه هي» تُعرض فوق نموذج البلاغ قبل إرساله (دون JavaScript): المستخدم يقرأ، أو يضغط «لا، أرسلها»."""
    if not enabled(db):
        return ""
    rows = matches(db, text, 3)
    if not rows:
        return ""
    return ('<div class="box amber" data-tip-matches role="status"><h2 style="margin-top:0">قد تكون هذه هي</h2>'
            '<p>تحققنا من شيء يشبه ما كتبت. اقرأه أولًا؛ إن لم يكن هو فاضغط «لا، أرسلها» أسفل النموذج.</p>' + render(rows) + "</div>")
