"""سجل التصحيحات: كل تعديل لحكم معتمد يُسجَّل بما كان وما صار وسببه، وصفحة عامة اختيارية دون أسماء ودون تقييمات."""

from __future__ import annotations

from html import escape

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.models.claims import Claim, Verdict
from marsad.models.org import Correction
from marsad.rbac.service import get_setting
from marsad.core.arabic import date_ar

PUBLIC_KEY = "corrections.public"


def record_correction(db: Session, c: Claim, old: Verdict, new: Verdict, reason: str, by: int | None) -> Correction:
    snap = lambda v: {"label": v.label, "grade": v.evidence_grade, "explanation": v.explanation,  # noqa: E731
                      "approved_at": v.approved_at.isoformat() if v.approved_at else None}
    k = Correction(claim_id=c.id, before=snap(old), after=snap(new), reason=reason.strip(), verdict_id=new.id, by=by)
    db.add(k)
    db.flush()
    return k


def _pub(db: Session, c: Claim | None, t: str) -> str:
    """ما يخرج للجمهور من سجل التصحيحات يمر بفحص الخصوصية الواحد (public_out.clean): قرارات المحرر في الأسماء،
    ويُستبدل ما لم يُقرَّر فيه، ودون هواتف وحسابات وأرقام هوية (r5 B2)."""
    from marsad.observatory import public_out

    return public_out.clean(db, c, t, auto=True) if t else t


def _claim_line(db: Session, c: Claim | None) -> str:
    from marsad.observatory import public_out

    return public_out.neutral_claim(db, c, 80, auto=True) if c is not None else ""


def view(db: Session, k: Correction, internal: bool = True) -> dict:
    c = db.get(Claim, k.claim_id)
    out = {"id": k.id, "claim_id": k.claim_id, "claim": c.text if c else "", "before": {x: k.before.get(x) for x in ("label", "grade", "explanation")},
           "after": {x: k.after.get(x) for x in ("label", "grade", "explanation")}, "reason": k.reason, "at": k.at.isoformat(),
           "public": k.public}
    if internal:
        out["by"] = k.by
    else:  # للجمهور (corrections.json): ما يمر بالصفحة العامة نفسه
        out["claim"], out["reason"] = _claim_line(db, c), _pub(db, c, out["reason"])
        for side in ("before", "after"):
            out[side]["explanation"] = _pub(db, c, out[side].get("explanation"))
        page = _page_path(db, c)
        if page:
            out["page"] = page
    return out


def _page_path(db: Session, c: Claim | None) -> str:
    if c is None:
        return ""
    try:
        from marsad.deskx import pages

        p = pages.page_for(db, c)
        return f"/public/v/{p.token}" if p is not None and pages.settings(db)["verdict_pages"] else ""
    except Exception:  # noqa: BLE001 — رابط الصفحة إضافة لا تمنع السجل
        return ""


def listing(db: Session, public_only: bool = False) -> list[Correction]:
    q = select(Correction).order_by(Correction.at.desc()).limit(500)
    if public_only:
        q = q.where(Correction.public.is_(True))
    rows = list(db.scalars(q).all())
    if public_only:  # التجريبية والمرتبطة بتحقيق والسرية لا تظهر في السجل العام (r1 #1)
        from marsad.claims import sensitivity

        claims = [c for c in (db.get(Claim, k.claim_id) for k in rows if k.claim_id) if c is not None]
        hide = sensitivity.withheld(db, claims, private=False)
        rows = [k for k in rows if k.claim_id not in hide]
    return rows


def is_public(db: Session) -> bool:
    return bool(get_setting(db, PUBLIC_KEY, False))


def public_html(db: Session) -> str:
    """سجل التصحيحات للجمهور: الحكم الحالي وسطر الحقيقة أولًا، ثم ما يُتداول قصيرًا محايدًا (دون «انشروها»)، ثم ما كان
    وما صار وسببه، ورابط صفحة الحكم إن وُجدت. باسم غرفة الأخبار وبتوقيتها (r5 B8، B10)."""
    from marsad.core.arabic import tz_ar
    from marsad.core.exports import context
    from marsad.core.public_page import org_name, shell

    org = org_name(db)
    tz = context(db).tz
    rows = []
    for k in listing(db, public_only=True):
        c = db.get(Claim, k.claim_id)
        when = k.at.astimezone(tz)
        truth = _pub(db, c, " ".join((k.after.get("explanation") or "").split()))
        page = _page_path(db, c)
        more = f'<p><a href="{page}">كيف تحققنا</a></p>' if page else ""
        rows.append(f"""<article><time datetime="{when.date().isoformat()}">{date_ar(when)}</time>
<h2>الحكم: {escape(k.after.get('label', ''))}{(': ' + escape(truth)) if truth else ''}</h2>
<p class="mu">يُتداول: «{escape(_claim_line(db, c))}»</p>
<p><b>كان الحكم:</b> {escape(k.before.get('label', ''))} · <b>صار:</b> {escape(k.after.get('label', ''))}</p>
<p><b>سبب التصحيح:</b> {escape(_pub(db, c, k.reason or '') or '—')}</p>{more}</article>""")
    body = "".join(rows) or "<p>لا تصحيحات حتى الآن.</p>"
    head = (f'<h1>سجل التصحيحات</h1><p class="mu">{escape(org)} يصحّح أحكامه علنًا حين تظهر أدلة جديدة. '
            f"كل تصحيح بما كان وما صار وسببه. التواريخ بتوقيت {escape(tz_ar(str(tz)))}.</p>")
    return shell(db, "سجل التصحيحات", head + body)
