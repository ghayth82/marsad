"""الشائعات: سجل الشائعات والأحكام، عودة شائعة مكشوفة، الرادار، شجرة الانتشار، ClaimReview."""

from __future__ import annotations

import math
import re
from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.analysis.core import _stem, cosine, signature
from marsad.audit import record
from marsad.db import utcnow
from marsad.engines.prompts import EVIDENCE_GRADES, VERDICT_LABELS
from marsad.models import User
from marsad.models.claims import Claim, ClaimItem, Verdict
from marsad.models.engines import Notification
from marsad.models.monitoring import Item, Outlet
from marsad.rbac.service import (SOLE_APPROVER_WARNING, PermissionError_, approvers, check_can_approve, has_permission,
                                 sole_approver)
from marsad.text import normalize_ar, similar
from marsad.core.arabic import count_ar

# معايَرة على tests/gold/rumors.json: كل إعادة صياغة ≥ 0.385، وأقرب خبر غير متعلق 0.337
RETURN_ALERT = 0.36
RETURN_SUGGEST = 0.28
DEBUNKED = {"مضلل", "مفبرك", "صحيح جزئيًا"}
RUMOR_MARKERS = re.compile(r"(متداول|يتداول|تداول|انتشر|ينتشر|شاهد|عاجل|صوره متداوله|فيديو متداول|حقيقه|شائعه|اشاعه|نفي|ينفي)")


class ClaimError(Exception):
    pass


def claim_sig(c: Claim) -> dict:
    sig = (c.meta or {}).get("sig")
    if not sig:
        sig = signature(c.text, "")
        c.meta = {**(c.meta or {}), "sig": sig}
    return sig


def current_verdict(c: Claim, approved_only: bool = False) -> Verdict | None:
    vs = [v for v in c.verdicts if v.status == "approved" or (not approved_only and v.status == "proposed")]
    return vs[-1] if vs else None


# ---------- إنشاء الادّعاء وظهوره ----------

def create_claim(db: Session, user: User | None, text: str, item: Item | None = None, speaker: str = "",
                 origin: str = "manual", tags: list[str] | None = None) -> Claim:
    from marsad.claims.parse import parse

    info = parse(text or "") if origin != "auto" else None  # المرصود آليًا نصه من الخبر نفسه
    raw = " ".join((text or "").split())
    text = " ".join(info["clean"].split()) if info and info["clean"] else raw
    if len(text) < 10:
        raise ClaimError("نص الشائعة قصير جدًا: اكتب جملة كاملة (10 أحرف على الأقل)")
    if user is not None and (dup := recent_duplicate(db, user, text)) is not None:
        return dup  # ضغطتان متتاليتان أو طلبان متوازيان بالنص نفسه: شائعة واحدة
    seen = (item.published_at or item.captured_at) if item else (info and info["first_seen"]) or utcnow()
    meta = {}
    if info and (text != raw or info["links"] or info["phones"] or info["dates"] or info["whatsapp"]):
        meta["intake"] = {k: info.get(k) for k in ("original", "links", "phones", "dates", "amounts", "whatsapp", "removed")}
    c = Claim(text=text, norm=normalize_ar(text), speaker=speaker, origin=origin, tags=tags or [],
              created_by=user.id if user else None, first_item_id=item.id if item else None,
              first_seen_at=seen, story_id=item.story_id if item else None, meta=meta)
    db.add(c)
    db.flush()
    if info:  # المرسل يُحفظ بطريقة المدير ويُستبدل بـ«المرسل 1»، ولا رقم هاتف في نص الشائعة (D2، J1)
        from marsad.claims import senders

        senders.capture(db, c, info)
    claim_sig(c)
    if item:
        db.add(ClaimItem(claim_id=c.id, item_id=item.id, kind="first", score=1.0))
    record(db, user, "claim.create", "claim", str(c.id), None, {"text": text, "origin": origin})
    db.flush()
    return c


DUPLICATE_WINDOW = timedelta(seconds=10)


def recent_duplicate(db: Session, user: User, text: str) -> Claim | None:
    """شائعة سجّله المستخدم نفسه بالنص نفسه خلال آخر عشر ثوانٍ (إرسال مكرر لا شائعة جديدة)."""
    n = normalize_ar(" ".join((text or "").split()))
    return db.scalar(select(Claim).where(Claim.created_by == user.id, Claim.norm == n,
                                         Claim.created_at >= utcnow() - DUPLICATE_WINDOW).order_by(Claim.id).limit(1))


def claim_for_item(db: Session, item_id: int) -> Claim | None:
    """أول شائعة مرتبطة بهذا الخبر (ظهرت فيه أو سُجّلت منه)، فلا يُسجَّل الخبر نفسه شائعة ثانية."""
    return db.scalar(select(Claim).join(ClaimItem, ClaimItem.claim_id == Claim.id)
                     .where(ClaimItem.item_id == item_id, Claim.status != "archived").order_by(Claim.id).limit(1))


def search_blob(c: Claim) -> str:
    """نص البحث الموحّد: عناوين الأدلة وملاحظاتها ونصوصها البشرية، والأحكام بتصنيفها الفرعي وشرحها."""
    from marsad.desk.prepublish import HUMAN_DATA

    parts: list[str] = []
    for e in c.evidence:
        parts += [e.title or "", e.note or ""] + [str(v) for k, v in (e.data or {}).items() if k in HUMAN_DATA and isinstance(v, str)]
    for v in c.verdicts:
        parts += [v.label or "", getattr(v, "sublabel", "") or "", v.explanation or ""]
    return normalize_ar(" ".join(x for x in parts if x))[:60000]


def refresh_search(db: Session, c: Claim) -> None:
    """يُستدعى بعد إضافة دليل أو حكم: يحدّث نص البحث فيُعاد فهرسة الشائعة (Meilisearch) ويصل إليه البحث في القاعدة."""
    db.flush()
    db.expire(c, ["evidence", "verdicts"])
    blob = search_blob(c)
    if blob != (c.search_norm or ""):
        c.search_norm = blob


def similar_claims(db: Session, text: str, limit: int = 3, threshold: float = 0.55, scan: int = 3000) -> list[dict]:
    """شائعات قريبة من النص (قبل تسجيله): تشابه الحروف بعد التوحيد، أو تطابق الكلمات."""
    from marsad.claims.parse import clean_text

    t = normalize_ar(clean_text(text)[0])
    if len(t) < 10:
        return []
    words = set(t.split())
    out = []
    for c in db.scalars(select(Claim).where(Claim.status != "archived").order_by(Claim.id.desc()).limit(scan)):
        n = c.norm or normalize_ar(c.text)
        cw = set(n.split())
        jac = len(words & cw) / len(words | cw) if words and cw else 0.0
        if jac < 0.2 and not (t in n or n in t):
            continue
        score = max(similar(t, n), jac, 0.9 if (t in n or n in t) and min(len(t), len(n)) >= 15 else 0.0)
        if score >= threshold:
            v = current_verdict(c)
            out.append({"id": c.id, "text": c.text, "score": round(score, 2), "status": c.status,
                        "verdict": v.label if v else None, "link": f"/claims/{c.id}"})
    _add_semantic(db, text, out, limit)
    return sorted(out, key=lambda x: -x["score"])[:limit]


def _add_semantic(db: Session, text: str, out: list[dict], limit: int) -> None:
    """المطابقة بالمعنى (اختيارية، marsad.semantic): الشائعة نفسها بلهجة أو كلمات أخرى. تُعلَّم «قريب بالمعنى»."""
    from marsad import semantic

    near = semantic.neighbors(db, text, "claim", limit=limit + 3)
    if not near:
        return
    have = {x["id"]: x for x in out}
    for cid, sim in near:
        if cid in have:
            have[cid]["semantic"] = sim
            continue
        c = db.get(Claim, cid)
        if c is None or c.status == "archived":
            continue
        v = current_verdict(c)
        out.append({"id": c.id, "text": c.text, "score": round(sim, 2), "status": c.status, "semantic": sim, "by": "meaning",
                    "verdict": v.label if v else None, "link": f"/claims/{c.id}"})


def add_appearance(db: Session, c: Claim, item: Item, score: float, kind: str = "appearance") -> ClaimItem | None:
    if db.scalar(select(ClaimItem.id).where(ClaimItem.claim_id == c.id, ClaimItem.item_id == item.id)):
        return None
    ci = ClaimItem(claim_id=c.id, item_id=item.id, score=round(score, 3), kind=kind)
    db.add(ci)
    t = item.published_at or item.captured_at
    if c.first_seen_at is None or (t and t < c.first_seen_at):
        c.first_seen_at, c.first_item_id = t, item.id
    db.flush()
    return ci


# نفي أو تصحيح أو تحقق: مادة تنقض الشائعة لا تعيد نشرها، فلا تُعدّ «عودة»
DENIAL = re.compile(r"(نفي|تنفي|ينفي|نفت|نفى|غير صحيح|عار(ي)? عن الصح|لا صح[هة]|لا اساس|شائع[هة]|اشاع[هة]|حقيق[هة]|توضيح|"
                    r"تحذر من|يحذر من|مضلل|مفبرك|زائف|كاذب|تكذيب|تصحيح)")
RETURN_ALERT_GAP = timedelta(days=7)  # تنبيه واحد لكل شائعة في الأسبوع مهما تكرر ظهورها


def first_approved_at(c: Claim) -> datetime | None:
    ts = [v.approved_at for v in c.verdicts if v.status in ("approved", "reopened") and v.approved_at is not None]
    if not ts:
        return None
    t = min(ts)
    from datetime import timezone

    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def is_denial(item: Item) -> bool:
    """مادة من جهة رسمية أو مؤسسة، أو فيها نفي أو تصحيح: تنقض الشائعة ولا تعيدها."""
    o = item.source.outlet if item.source is not None else None
    if o is not None and o.kind in ("official", "institution", "factcheck"):
        return True
    return bool(DENIAL.search(normalize_ar(f"{item.title or ''} {(item.text or '')[:800]}")))


def is_return(c: Claim, v: Verdict | None, item: Item, now: datetime | None = None) -> bool:
    """عودة شائعة: حكمها «مكشوف» اعتُمد أول مرة قبل 30 يومًا أو أكثر، والمادة الجديدة تعيد نشرها لا تنفيها."""
    from marsad.campaigns import RETURN_DAYS

    if not (v and v.label in DEBUNKED):
        return False
    first = first_approved_at(c)
    if first is None or (now or utcnow()) - first < timedelta(days=RETURN_DAYS):
        return False
    return not is_denial(item)


def match_item(db: Session, item: Item) -> list[dict]:
    """يقارن مادة جديدة بالشائعات المسجّلة. عودة شائعة مكشوفة (بعد 30 يومًا من حكمها، ولا تنفيها المادة) = تنبيه
    واحد للشائعة برابط التحقق السابق؛ ما عدا ذلك يُسجَّل ظهورًا عاديًا."""
    sig = signature(item.title, item.text)
    out = []
    now = utcnow()
    from marsad import semantic

    meaning = dict(semantic.neighbors(db, f"{item.title}. {item.text[:1500]}", "claim", limit=5))  # فارغ إن كانت مطفأة
    for c in db.scalars(select(Claim).where(Claim.status != "archived")):
        s = cosine(sig, claim_sig(c))
        if c.id in meaning:  # قريب بالمعنى فوق الحد: يُعامل معاملة التطابق الحرفي القوي (والقرار للصحفي)
            s = max(s, RETURN_ALERT)
        if s < RETURN_SUGGEST:
            continue
        v = current_verdict(c, approved_only=True)
        debunked = bool(v and v.label in DEBUNKED)
        level = "alert" if s >= RETURN_ALERT else "suggest"
        returned = level == "alert" and is_return(c, v, item, now)
        if level == "alert":
            ci = add_appearance(db, c, item, s, "return" if returned else "appearance")
            last = (c.meta or {}).get("return_alerted_at")
            recent = False
            if last:
                try:
                    lt = datetime.fromisoformat(last)
                    recent = now - (lt if lt.tzinfo else lt.replace(tzinfo=now.tzinfo)) < RETURN_ALERT_GAP
                except ValueError:
                    recent = False
            if ci and returned and not recent:
                c.meta = {**(c.meta or {}), "return_alerted_at": now.isoformat()}
                db.add(Notification(kind="rumor.return", text=f"عادت شائعة مكشوفة ({v.label}): «{c.text[:120]}» — في «{item.title[:120]}». "
                                                               f"التحقق السابق: /claims/{c.id}"))
        else:
            c.meta = {**(c.meta or {}), "suggestions": sorted({*(c.meta or {}).get("suggestions", []), item.id})[-50:]}
        out.append({"claim_id": c.id, "score": round(s, 3), "level": level, "debunked": debunked, "returned": returned})
    return out


def auto_extract(db: Session, item: Item) -> list[Claim]:
    """شائعات تلقائية من مواد مواقع التواصل والمواد التي تحمل علامات الشائعة (متداول، شاهد...).
    الاستخراج الكامل لأي مادة يتم بالمحركات من بطاقة الشائعة أو شاشة المحركات."""
    if match_item(db, item):  # كل مادة تُقارن بالسجل: ظهور شائعة معروفة أو عودة شائعة مكشوفة
        return []
    src_kind = item.source.kind if item.source else ""
    text = f"{item.title}. {item.text}"
    if src_kind not in ("telegram", "social") and not RUMOR_MARKERS.search(normalize_ar(text[:600])):
        return []
    if is_denial(item):  # نفي رسمي أو تصحيح («الحكومة تنفي…»، جهة رسمية): يُعرض بيانًا رسميًا لا شائعة جديدة
        return []
    first = re.split(r"(?<=[.!؟?])\s+|\n", (item.title or item.text).strip())[0][:400]
    if len(first) < 15 or not (re.search(r"\d", first) or re.search(r"(صوره|فيديو|قرار|اعلن|تعلن|وفاه|مقتل|اغلاق|تعطيل|رفع|خفض)", normalize_ar(first))):
        return []
    return [create_claim(db, None, first, item, origin="auto")]


# ---------- الأحكام ----------

def pending_verdicts(c: Claim) -> list[Verdict]:
    """كل الاقتراحات التي تنتظر الاعتماد، الأقدم أولًا."""
    return [v for v in c.verdicts if v.status == "proposed"]


def disagreement(c: Claim) -> bool:
    """اقتراحان أو أكثر ينتظران الاعتماد بحكمين أو درجتين مختلفين: القرار للصحفي لا للبرنامج."""
    return len({(v.label, v.evidence_grade) for v in pending_verdicts(c)}) > 1


def verdict_notes(c: Claim) -> dict:
    return (c.meta or {}).get("verdict_notes") or {}


def _note(c: Claim, v: Verdict, **kw) -> None:
    notes = dict(verdict_notes(c))
    notes[str(v.id)] = {**notes.get(str(v.id), {}), **kw}
    c.meta = {**(c.meta or {}), "verdict_notes": notes}


def _notify(db: Session, user_ids, kind: str, text: str, c: Claim, skip: int | None = None) -> None:
    for uid in {u for u in user_ids if u is not None and u != skip}:
        db.add(Notification(user_id=uid, kind=kind, text=f"{text}\n/claims/{c.id}"))


def resolve_pending_notes(db: Session, c: Claim) -> int:
    from sqlalchemy import update

    r = db.execute(update(Notification).where(Notification.kind == "verdict.pending", Notification.read_at.is_(None),
                                              Notification.text.like(f"%\n/claims/{c.id}")).values(read_at=utcnow()))
    return r.rowcount or 0


def _short(c: Claim) -> str:
    t = " ".join(c.text.split())
    return t if len(t) <= 120 else t[:117] + "…"


def propose_verdict(db: Session, user: User, c: Claim, label: str, grade: str, explanation: str,
                    engine_batch_id: int | None = None, correction_reason: str = "", sublabel: str = "") -> Verdict:
    if not has_permission(user, "verdicts.propose"):
        raise PermissionError_("لا تملك صلاحية اقتراح حكم")
    if label not in VERDICT_LABELS or grade not in EVIDENCE_GRADES:
        raise ClaimError("الحكم أو درجة الدليل غير معروفين")
    if grade == "قاطع" and not any(e.is_conclusive or e.grade == "قاطع" for e in c.evidence):
        raise ClaimError('درجة "قاطع" تحتاج دليلًا قاطعًا مرفقًا. أرفق الدليل أو اختر "مؤشر قوي"')
    if len(explanation.strip()) < 10:
        raise ClaimError("اكتب شرحًا للحكم")
    from marsad.claims import standards

    try:
        sublabel = standards.check_sublabel(label, sublabel)
    except standards.StandardsError as e:
        raise ClaimError(str(e)) from None
    before = current_verdict(c)
    if current_verdict(c, approved_only=True) is not None and len(correction_reason.strip()) < 5:
        raise ClaimError("لهذه الشائعة حكم معتمد؛ تعديل حكمها تصحيح يُسجَّل علنًا، فاكتب سبب التصحيح")
    v = Verdict(claim_id=c.id, label=label, evidence_grade=grade, explanation=explanation.strip(),
                author_id=user.id, engine_batch_id=engine_batch_id, sublabel=sublabel, meta={})
    if correction_reason.strip():
        c.meta = {**(c.meta or {}), "pending_correction": {"verdict_id": None, "reason": correction_reason.strip()}}
    db.add(v)
    c.status = "proposed"
    db.flush()
    if correction_reason.strip():
        c.meta = {**(c.meta or {}), "pending_correction": {"verdict_id": v.id, "reason": correction_reason.strip()}}
    record(db, user, "verdict.propose", "claim", str(c.id),
           None if before is None else {"label": before.label, "grade": before.evidence_grade, "status": before.status},
           {"label": label, "grade": grade, "verdict_id": v.id, **({"sublabel": sublabel} if sublabel else {})})
    refresh_search(db, c)
    # من يعتمد الأحكام يعرف أن حكمًا ينتظره (عدا كاتبه)
    db.expire(c, ["verdicts"])
    extra = " — يختلف عن اقتراح آخر ينتظر، والقرار لك" if disagreement(c) else ""
    _notify(db, [u.id for u in approvers(db, "verdicts.approve")], "verdict.pending",
            f"⚖ حكم مقترح «{label}» ينتظر اعتمادك{extra}: «{_short(c)}»", c, skip=user.id)
    return v


class ChoiceNeeded(ClaimError):
    """اقتراحات مختلفة تنتظر: يجب أن يختار المعتمِد صراحة."""

    def __init__(self, msg: str, proposals: list[dict]):
        super().__init__(msg)
        self.proposals = proposals


def approve_verdict(db: Session, user: User, c: Claim, approve: bool = True, note: str = "",
                    verdict_id: int | None = None, resolve_others: bool = False) -> tuple[Verdict, str | None]:
    """اعتماد اقتراح أو رفضه. يعيد (الحكم، تحذير إن وُجد).

    إن انتظرت اقتراحات مختلفة (حكمًا أو درجة)، لا يُعتمد أحدها إلا باختيار صريح (resolve_others)،
    فتصير البقية «مستبدَلة» بملاحظة. الرفض يحتاج سببًا، ويُبلَّغ صاحب الاقتراح بالقرار.
    """
    pending = pending_verdicts(c)
    if not pending:
        raise ClaimError("لا يوجد حكم مقترح بانتظار الاعتماد")
    if verdict_id is None:
        v = pending[-1]
    else:
        v = next((x for x in pending if x.id == verdict_id), None)
        if v is None:
            raise ClaimError("هذا الاقتراح لم يعد ينتظر الاعتماد؛ حدّث الصفحة")
    if not approve and len(note.strip()) < 3:
        raise ClaimError("اكتب سبب رفض الحكم المقترح؛ يصل السبب إلى من اقترحه")
    warning = None
    if approve:
        warning = check_can_approve(db, user, v.author_id, "verdicts.approve")
        from marsad.org import workflow

        if workflow.in_workflow(c) and v.author_id is not None and v.author_id == user.id:
            if not sole_approver(db, user, "verdicts.approve"):
                raise PermissionError_("هذه الشائعة في سير العمل التحريري: يعتمد حكمها مراجع ثانٍ غير كاتب الحكم")
            warning = warning or SOLE_APPROVER_WARNING
        others = [x for x in pending if x.id != v.id]
        differ = [x for x in others if (x.label, x.evidence_grade) != (v.label, v.evidence_grade)]
        if differ and not resolve_others:
            raise ChoiceNeeded("تنتظر اقتراحات مختلفة لهذه الشائعة. اختر واحدًا صراحة، فتصير البقية «مستبدَلة» ويبقى أثرها في السجل.",
                               [verdict_view(x) for x in pending])
    else:
        if not has_permission(user, "verdicts.approve"):
            raise PermissionError_("لا تملك صلاحية رفض الحكم المقترح")
        others = []
    previous = current_verdict(c, approved_only=True)
    v.status = "approved" if approve else "rejected"
    v.approved_by, v.approved_at = user.id, utcnow()
    if note.strip():
        _note(c, v, note=note.strip(), by=user.id)
    for x in others:  # البقية: مستبدَلة بالاقتراح المعتمد
        x.status = "superseded"
        _note(c, x, note=f"استُبدل باعتماد اقتراح آخر («{v.label}»)", by=user.id, replaced_by=v.id)
        record(db, user, "verdict.supersede", "claim", str(c.id), {"status": "proposed", "verdict_id": x.id},
               {"status": "superseded", "by": v.id})
        _notify(db, [x.author_id], "verdict.rejected",
                f"↺ لم يُعتمد اقتراحك «{x.label}»؛ اعتُمد اقتراح آخر («{v.label}»): «{_short(c)}»", c, skip=user.id)
    remaining = [x for x in pending_verdicts(c) if x.id != v.id] if not approve else []
    if not remaining:  # لم يعد شيء ينتظر: «حكم مقترح … ينتظر اعتمادك» تُعلَّم مقروءة عند كل المعتمدين
        resolve_pending_notes(db, c)
    if approve:
        c.status = "verdict"
    elif remaining:
        c.status = "proposed"
    else:  # رفض تصحيح لا يمحو الحكم المعتمد السابق
        c.status = "verdict" if previous is not None else "investigating"
    record(db, user, "verdict.approve" if approve else "verdict.reject", "claim", str(c.id),
           {"status": "proposed"}, {"status": v.status, "verdict_id": v.id, "note": note,
                                    **({"self_approved": True} if warning else {})})
    if approve:
        _notify(db, [v.author_id], "verdict.approved", f"✓ اعتُمد حكمك «{v.label}»: «{_short(c)}»", c, skip=user.id)
    else:
        _notify(db, [v.author_id], "verdict.rejected",
                f"✗ رُفض حكمك المقترح «{v.label}». السبب: {note.strip()[:200]} — «{_short(c)}»", c, skip=user.id)
    pending_c = (c.meta or {}).get("pending_correction") or {}
    if pending_c.get("verdict_id") == v.id or (pending_c.get("verdict_id") and not approve and not remaining):
        c.meta = {k: val for k, val in (c.meta or {}).items() if k != "pending_correction"}
    if approve:
        from marsad.org import corrections, public_api

        if previous is None:  # حكم أُعيد فتحه بعد تعديل النص: التصحيح يُقاس عليه
            previous = next((x for x in reversed(c.verdicts) if x.status == "reopened"), None)
        if previous is not None and previous.id != v.id and (previous.label, previous.evidence_grade) != (v.label, v.evidence_grade):
            corrections.record_correction(db, c, previous, v, pending_c.get("reason", "") if pending_c.get("verdict_id") == v.id else "", user.id)
            event = "verdict.corrected"
        else:
            event = "verdict.approved"
        public_api.emit_verdict(db, event, c, v, previous if event == "verdict.corrected" else None)  # المحجوب لا يخرج (J1)
    return v, warning


def material_change(old: str, new: str) -> bool:
    """هل تغيّر معنى نص الشائعة؟ المسافات والتشكيل والهمزات لا تُعدّ، أما الأرقام أو أكثر من تصويب طفيف فتُعدّ."""
    import difflib

    a, b = normalize_ar(old or ""), normalize_ar(new or "")
    if " ".join(a.split()) == " ".join(b.split()):
        return False
    digits = lambda t: re.findall(r"\d+", t.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")))  # noqa: E731
    if digits(a) != digits(b):
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() < 0.97


REOPEN_MESSAGE = ("تغيّر نص الشائعة بعد اعتماد حكمها، فأُعيد الحكم إلى «بانتظار المراجعة» ليُراجَع على النص الجديد. "
                  "الحكم السابق محفوظ في السجل، وأُبلغ من اعتمده.")


def reopen_after_edit(db: Session, user: User, c: Claim, old_text: str) -> bool:
    """تعديل جوهري لنص شائعة محكوم: لا يبقى الحكم المعتمد ملتصقًا بصمت بنص لم يُحكم عليه."""
    v = current_verdict(c, approved_only=True)
    if v is None or not material_change(old_text, c.text):
        return False
    v.status = "reopened"
    _note(c, v, note="أُعيد فتحه لأن نص الشائعة تغيّر بعد الاعتماد", by=user.id, old_text=old_text[:2000])
    again = Verdict(claim_id=c.id, label=v.label, evidence_grade=v.evidence_grade, explanation=v.explanation,
                    author_id=v.author_id, engine_batch_id=v.engine_batch_id, sublabel=v.sublabel or "",
                    published_url=v.published_url or "", meta={})
    db.add(again)
    c.status = "proposed"
    db.flush()
    db.expire(c, ["verdicts"])
    _note(c, again, note="الحكم السابق نفسه معروض للمراجعة على النص الجديد", reopened_from=v.id)
    record(db, user, "verdict.reopen", "claim", str(c.id), {"status": "approved", "verdict_id": v.id, "text": old_text[:2000]},
           {"status": "proposed", "verdict_id": again.id, "text": c.text[:2000]})
    _notify(db, [v.approved_by, v.author_id], "verdict.reopened",
            f"↺ عدّل {user.full_name or 'زميل'} نص شائعة معتمدة، فعاد حكمها «{v.label}» إلى المراجعة: «{_short(c)}»", c, skip=user.id)
    return True


def verdict_view(v: Verdict, notes: dict | None = None) -> dict:
    n = (notes or {}).get(str(v.id)) or {}
    return {"id": v.id, "label": v.label, "sublabel": v.sublabel or "", "evidence_grade": v.evidence_grade, "explanation": v.explanation,
            "status": v.status, "status_ar": VERDICT_STATUS_AR.get(v.status, v.status), "author_id": v.author_id,
            "created_at": v.created_at.isoformat() if v.created_at else None, "note": n.get("note", "")}


VERDICT_STATUS_AR = {"proposed": "بانتظار الاعتماد", "approved": "معتمد", "rejected": "مرفوض",
                     "superseded": "مستبدَل", "reopened": "أُعيد فتحه بعد تعديل النص"}


def verdict_payload(c: Claim, v: Verdict, previous: Verdict | None = None) -> dict:
    """الحكم كما يراه نظام خارجي (Webhook والواجهة البرمجية): دون أسماء الصحفيين."""
    out = {"claim_id": c.id, "claim": c.text, "speaker": c.speaker, "label": v.label, "evidence_grade": v.evidence_grade,
           "explanation": v.explanation, "approved_at": v.approved_at.isoformat() if v.approved_at else None,
           "first_seen_at": c.first_seen_at.isoformat() if c.first_seen_at else None}
    if previous is not None:
        out["previous"] = {"label": previous.label, "evidence_grade": previous.evidence_grade}
    return out


# ---------- شجرة الانتشار ----------

def spread_tree(db: Session, c: Claim) -> dict:
    rows = db.execute(select(ClaimItem, Item, Outlet).join(Item, Item.id == ClaimItem.item_id)
                      .join(Outlet, Outlet.id == Item.outlet_id).where(ClaimItem.claim_id == c.id)).all()
    nodes = sorted(rows, key=lambda r: r[1].published_at or r[1].captured_at)
    out = []
    for k, (ci, it, o) in enumerate(nodes):
        parent = None
        if k:
            earlier = nodes[:k]
            # الأب: أقرب سابق بالنص؛ مع تيليغرام يُفضَّل منشور سابق يذكره بالاسم
            named = [e for e in earlier if normalize_ar(e[2].name) in normalize_ar(it.text)]
            parent = (named or [max(earlier, key=lambda e: similar(e[1].text[:1500], it.text[:1500]))])[0][1].id
        out.append({"item_id": it.id, "parent_item_id": parent, "title": it.title, "outlet": o.name, "url": it.url,
                    "time": (it.published_at or it.captured_at).isoformat(), "kind": ci.kind, "score": ci.score,
                    "source_kind": it.source.kind})
    coordinated = coordination(out)
    return {"nodes": out, "coordination": coordinated}


def coordination(nodes: list[dict], window_min: int = 30, min_sources: int = 3) -> list[dict]:
    """مؤشر حملة منسّقة: 3 مصادر مختلفة أو أكثر تنشر النص نفسه تقريبًا خلال 30 دقيقة. مؤشر لا حكم."""
    out = []
    times = [(datetime.fromisoformat(n["time"]), n) for n in nodes]
    for i, (t0, n0) in enumerate(times):
        group = [n for t, n in times[i:] if t - t0 <= timedelta(minutes=window_min)]
        outlets = {n["outlet"] for n in group}
        if len(outlets) >= min_sources and not any(set(x["outlets"]) >= outlets for x in out):
            out.append({"start": t0.isoformat(), "outlets": sorted(outlets), "count": len(group),
                        "note": f"{count_ar(len(outlets), 'source')} خلال {count_ar(window_min, 'minute')}"})
    return out


# ---------- الرادار ----------

def radar(db: Session, hours: int = 3, baseline_days: int = 7, top: int = 15, now: datetime | None = None) -> list[dict]:
    """المواضيع التي تتصاعد فجأة: تكرار الكلمة في آخر ساعات مقارنة بمعدلها في الأيام السابقة.
    يُحفظ دقيقتين ما لم يُرصد خبر جديد، فزيارة «الشائعات» و«الشائعات» لا تعيد الحساب كل مرة."""
    if now is not None:
        return _radar(db, hours, baseline_days, top, now)
    from sqlalchemy import func

    from marsad.analytics import cache

    ver = cache.fingerprint(db, select(func.max(Item.id)).scalar_subquery())
    return cache.get(db, ("radar", hours, baseline_days, top, ver), lambda: _radar(db, hours, baseline_days, top, utcnow()),
                     ttl=120)[0]


def _radar(db: Session, hours: int, baseline_days: int, top: int, now: datetime) -> list[dict]:
    recent_from, base_from = now - timedelta(hours=hours), now - timedelta(days=baseline_days)
    recent, base = Counter(), Counter()
    samples: dict[str, list[int]] = {}
    surface: dict[str, Counter] = {}  # الجذع ← الكلمات كما كُتبت، فيُعرض «تربية دوام» لا «ترب دوام»
    from marsad.analysis.core import STOP

    for it in db.execute(select(Item.id, Item.title, Item.captured_at).where(Item.captured_at >= base_from)):  # العناوين فقط
        raw = re.findall(r"[\w\u0600-\u06FF]+", it.title or "")
        kept = [(w, normalize_ar(w)) for w in raw]
        kept = [(w, n) for w, n in kept if n not in STOP and len(n) > 1]
        toks = [_stem(n) for _, n in kept]
        words = [w for w, _ in kept]
        terms = {st for st, (_, n) in zip(toks, kept) if len(n) > 2}
        pairs = {f"{a} {b}": f"{wa} {wb}" for a, b, wa, wb in zip(toks, toks[1:], words, words[1:])}
        terms |= set(pairs)
        bucket = recent if it.captured_at >= recent_from else base
        if bucket is recent:
            for st, w in zip(toks, words):
                surface.setdefault(st, Counter())[w] += 1
            for k, w in pairs.items():
                surface.setdefault(k, Counter())[w] += 1
        for t in terms:
            bucket[t] += 1
            if bucket is recent:
                samples.setdefault(t, []).append(it.id)
    base_hours = max(1.0, (recent_from - base_from).total_seconds() / 3600)
    out = []
    for term, n in recent.items():
        if n < 3:
            continue
        expected = base[term] / base_hours * hours
        score = (n - expected) / math.sqrt(expected + 1)
        if score >= 2:
            label = surface[term].most_common(1)[0][0] if surface.get(term) else term
            out.append({"term": term, "label": label, "count": n, "expected": round(expected, 2), "score": round(score, 2),
                        "items": samples[term][:10]})
    out.sort(key=lambda x: (-x["score"], -len(x["term"]), x["term"]))  # ترتيب ثابت عند التعادل
    # إزالة الكلمة المفردة إن ظهرت ضمن ثنائية أعلى منها
    final = []
    for x in out:
        if not any(x["term"] in y["term"] and x["term"] != y["term"] and y["count"] >= x["count"] * 0.8 for y in final):
            final.append(x)
    return final[:top]


# ---------- ClaimReview ----------

RATING = {"صحيح": 5, "صحيح جزئيًا": 3, "مضلل": 2, "مفبرك": 1}


def claimreview(db: Session, c: Claim, *_old) -> dict | None:
    """ClaimReview للحكم المعتمد برابط مقاله المنشور للعامة فقط (claims/standards.py)؛ لا عنوان داخلي فيه."""
    from marsad.claims import standards

    return standards.claimreview(db, c)


def official_suggestions(db: Session, c: Claim, limit: int = 5) -> list[dict]:
    """بيانات رسمية محتملة تنفي الشائعة أو تؤكده: مواد من جهات رسمية أو مؤسسات، قريبة من النص."""
    sig = claim_sig(c)
    out = []
    q = select(Item, Outlet).join(Outlet, Outlet.id == Item.outlet_id).where(Outlet.kind.in_(["official", "institution"]))
    if c.first_seen_at:
        q = q.where(Item.captured_at >= c.first_seen_at - timedelta(days=3))
    for it, o in db.execute(q.limit(2000)).all():
        s = cosine(sig, signature(it.title, it.text))
        if s >= 0.2:
            neg = bool(re.search(r"(نفي|تنفي|ينفي|غير صحيح|عار عن الصحه|لا صحه|شائعه|اشاعه)", normalize_ar(f"{it.title} {it.text[:800]}")))
            out.append({"item_id": it.id, "title": it.title, "outlet": o.name, "score": round(s, 3), "denial": neg, "url": it.url})
    return sorted(out, key=lambda x: (-x["denial"], -x["score"]))[:limit]
