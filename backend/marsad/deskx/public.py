"""ما يخرج للجمهور من أدوات المكتب (مقتطف المقال، صفحة «كيف تحققنا»، الصفحة المتجددة): غلاف رفيع حول فحص الخصوصية الواحد.

إن وُجد القالب المشترك (observatory/public_out: الحقيقة أولًا وفحص الأسماء وقرارات المحرر) يُستعمل هو، وإلا يُكتفى
بالحذف الآلي (privacy.scrub) و«كيف تحققنا» المعتمد. هكذا لا يكون في البرنامج إلا فحص خصوصية واحد.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from marsad.observatory import privacy


class NotReviewed(ValueError):
    pass


def _po():
    try:
        from marsad.observatory import public_out

        return public_out
    except ImportError:  # القالب المشترك لم يُضف بعد
        return None


def approved(c):
    return next((v for v in reversed(c.verdicts) if v.status == "approved"), None)


def build(db: Session, c) -> dict:
    """{label, label_full, truth, claim, how, correction, org, date, link}. يرفع NotReviewed إن لم تُراجَع الخصوصية."""
    from marsad.claims.standards import correction_line, label_text, public_url_ok
    from marsad.core.arabic import date_ar
    from marsad.core.branding import org_display_name
    from marsad.core.exports import context
    from marsad.observatory.howwe import approved_text

    v = approved(c)
    if v is None:
        raise ValueError("لأحكام الشائعات المعتمدة فقط")
    po = _po()
    if po is not None:
        if po.review(db, c, v)["needs_review"]:
            raise NotReviewed("راجع الخصوصية أولًا: في النص أسماء قد تكون لأشخاص عاديين لم يُقرَّر فيها. افتح «النشر ← فحص الخصوصية».")
        b = po.build(db, c, v)
        return {k: b.get(k, "") for k in ("label", "label_full", "truth", "claim", "how", "correction", "org", "date", "link")}
    tz = context(db).tz
    pub = (v.published_url or "").strip()
    return {"label": v.sublabel or v.label, "label_full": label_text(v), "truth": privacy.scrub(" ".join((v.explanation or "").split()))[:400],
            "claim": privacy.scrub(c.text)[:140], "how": privacy.scrub(approved_text(db, c, v) or ""),
            "correction": correction_line(db, c, tz), "org": org_display_name(db),
            "date": date_ar(v.approved_at.astimezone(tz)) if v.approved_at else "", "link": pub if public_url_ok(pub) else ""}


def scrub(text: str) -> str:
    return privacy.scrub(text or "")
