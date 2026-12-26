"""«ما سيُنشر» داخل خطوة الاعتماد (E4، r5 #5): المحرّر يوقّع على القطعة كاملة لا على الحكم وحده.

قبل الاعتماد يُبنى ما سيخرج من الاقتراح المنتظر نفسه، بالقالب الواحد للمخارج العامة (public_out): سطر البطاقة،
ورد واتساب وإكس، ومسودة «كيف تحققنا» (المحفوظة إن وُجدت، وإلا قالب الأدلة)، والعنوان المقترح إن كتبه الكاتب.
قراءة فقط: لا يُكتب شيء في القاعدة هنا (طلب GET).
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.claims import core


class PreviewError(ValueError):
    pass


def preview(db: Session, c, verdict_id: int | None = None) -> dict:
    from marsad.models.observatory import VerificationNote
    from marsad.observatory import howwe, public_out

    pend = core.pending_verdicts(c)
    v = next((x for x in pend if x.id == verdict_id), None) if verdict_id else (pend[-1] if pend else None)
    if v is None:
        raise PreviewError("لا اقتراح ينتظر الاعتماد على هذه الشائعة.")
    b = public_out.build(db, c, v=v)
    names = public_out.suspects(db, c, v)
    open_names = [n["text"] for n in names if n.get("parts") and not n.get("decision")]
    note = db.scalar(select(VerificationNote).where(VerificationNote.verdict_id == v.id))
    if note is not None:
        how_text, how_status = note.text, note.status
    else:
        how_text, how_status = howwe.template(db, c, v), "template"
    how_public = public_out.clean(db, c, how_text, auto=True)
    needs_privacy = bool(public_out.privacy.scan(how_text))
    return {
        "verdict_id": v.id, "label": v.label, "label_full": b["label_full"], "grade": v.evidence_grade,
        "headline": ((v.meta or {}).get("headline") or "").strip(),
        "card": {"label_full": b["label_full"], "truth": b["truth"], "claim_short": b["claim_short"], "org": b["org"],
                 "grade_plain": b["grade_plain"], "correction": b["correction"]},
        "whatsapp": b["whatsapp"], "x": b["x"], "x_len": b["x_len"],
        "org_missing": b["org_missing"], "link_hint": b["link_hint"],
        "how": {"text": how_public, "status": how_status,
                "status_ar": {"approved": "معتمد", "draft": "مسودة لم تُعتمد", "template": "قالب من الأدلة (لم يُراجع)"}.get(how_status, how_status),
                "needs_privacy": needs_privacy},
        "privacy": {"open": open_names, "private_people": bool(public_out.privacy.is_private(c))},
    }
