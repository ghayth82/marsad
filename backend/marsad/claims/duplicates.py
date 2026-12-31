"""الشائعات المكررة (قرار غيث E2، 26/12): تنبيه قبل الحفظ، «ضمّها الآن» رواية للموجودة، «سجّلها مستقلة» بعلامة «تشبه #N»،
و«ادمج الشائعتين» للمحرّر في أي وقت، و«فكّ الدمج» خلال سبعة أيام.

قواعد ثابتة:
- لا يُحذف شيء: الأدلة والأحكام والروايات والملاحظات والظهورات تنتقل إلى الشائعة الباقية، والمدموجة تبقى بحالة «merged»
  ويُحوَّل رابطها إلى الباقية.
- إن اختلف الحكمان (المقترحان أو المعتمدان) لا يُختار أحدهما آليًا: يُعرض الخلاف والمحرّر يختار، أو يتركهما للمعتمد
  إن كانا مقترحين لم يُعتمدا.
- كل خطوة في السجل.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.claims.core import ClaimError, current_verdict, pending_verdicts, similar_claims
from marsad.db import utcnow
from marsad.models import User
from marsad.models.claims import Appeal, Claim, ClaimItem, ClaimNote, Evidence, Verdict
from marsad.models.editorial import ClaimMerge, Publication
from marsad.text import clean_input, normalize_ar

UNMERGE_DAYS = 7
STATUS_AR = {"new": "جديدة", "assigned": "مُسندة", "investigating": "قيد التحقق", "proposed": "حكم مقترح",
             "verdict": "حكم معتمد", "dismissed": "أُغلقت (لا تستحق)", "archived": "مؤرشفة", "triage": "بانتظار الفرز",
             "merged": "مدموجة"}
ORDER = ["triage", "new", "assigned", "investigating", "proposed", "verdict"]  # تقدّم العمل (للحالة بعد الدمج)
CLOSED = ("archived", "merged")


class MergeChoiceNeeded(ClaimError):
    """الحكمان مختلفان: الخلاف يُعرض على المحرّر، والقرار له."""

    def __init__(self, msg: str, options: list[dict], can_leave: bool):
        super().__init__(msg)
        self.options, self.can_leave = options, can_leave


def _name(db: Session, uid: int | None) -> str:
    u = db.get(User, uid) if uid else None
    return (u.full_name or u.email.split("@")[0]) if u else ""


def describe(db: Session, c: Claim) -> dict:
    """ما يحتاجه الصحفي ليقرر: الشائعة، صاحبها (المُسندة إليه أو من سجّلها)، حالتها، وحكمها إن وُجد."""
    v = current_verdict(c)
    owner = _name(db, c.assignee_id) or _name(db, c.created_by)
    return {"id": c.id, "text": c.text, "status": c.status, "status_ar": STATUS_AR.get(c.status, c.status),
            "owner": owner, "owner_role": "مُسندة إلى" if c.assignee_id else ("سجّلها" if owner else ""),
            "verdict": v.label if v else None, "verdict_status": v.status if v else None,
            "verdict_grade": v.evidence_grade if v else None, "link": f"/claims/{c.id}",
            "first_seen_at": c.first_seen_at.isoformat() if c.first_seen_at else None,
            "versions": len((c.meta or {}).get("versions") or [])}


_STOP = set("من في على عن الى إلى الي بعد قبل منه منها فيه فيها هذا هذه ذلك تلك التي الذي الذين ان أن إن مع او أو ثم قد كل كان "
             "كانت تم يتم بسبب لا ما لم لن هو هي هم عند حتى اليوم امس غدا".split())


def _tokens(text: str) -> set[str]:
    """كلمات المعنى بعد التوحيد والجذع الخفيف: «وإغلاقه» = «إغلاق»، «الأمن» = «أمن»، دون حروف الجر والربط."""
    from marsad.text import stem_ar

    out = set()
    for w in normalize_ar(text or "").split():
        if w in _STOP or len(w) < 2:
            continue
        w = stem_ar(w)
        if len(w) > 3 and w.startswith("و"):
            w = stem_ar(w[1:])
        for suf in ("ها", "هم", "ه"):
            if len(w) > len(suf) + 2 and w.endswith(suf):
                w = w[: -len(suf)]
                break
        if w and w not in _STOP:
            out.add(w)
    return out


def _overlap(a: set[str], b: set[str]) -> float:
    common = a & b
    if len(common) < 4:
        return 0.0
    return len(common) / min(len(a), len(b))


def _by_words(db: Session, text: str, seen: set[int], scan: int = 2000) -> list[dict]:
    """الشائعة نفسها بترتيب كلمات آخر («الأمن العام يعلن إغلاق جسر…» = «انهيار جزء من الجسر وإغلاقه من قبل الأمن العام»)."""
    from marsad.claims.guards import differences, differs_ar

    t = _tokens(text)
    if len(t) < 4:
        return []
    out = []
    rows = db.execute(select(Claim.id, Claim.text).where(Claim.status.notin_(CLOSED)).order_by(Claim.id.desc()).limit(scan)).all()
    for cid, ctext in rows:
        if cid in seen:
            continue
        ov = _overlap(t, _tokens(ctext))
        if ov >= 0.75:
            x = {"id": cid, "score": round(0.9 * ov, 2), "by": "words"}
            d = differences(text, ctext)
            if d:
                x["differs_ar"] = differs_ar(d)
            out.append(x)
    return out


from marsad import estimates  # noqa: E402


def candidates(db: Session, text: str, exclude: int | None = None, limit: int = 3) -> list[dict]:
    """الشائعات الشبيهة بنص قبل حفظه، في كل الحالات (حتى المقترح حكمها ولم يُعتمد)، دون المؤرشفة والمدموجة."""
    out = []
    found = similar_claims(db, text, limit=limit + 3)
    found += _by_words(db, text, {x["id"] for x in found} | ({exclude} if exclude else set()))
    for x in found:
        c = db.get(Claim, x["id"])
        if c is None or c.status in CLOSED or c.id == exclude:
            continue
        out.append({**describe(db, c), "score": x["score"], **({"differs_ar": x["differs_ar"]} if x.get("differs_ar") else {}),
                    **({"by": x["by"]} if x.get("by") else {}),
                    "estimate": estimates.text_similarity(x["score"], x.get("by"), text, c.text, x.get("differs_ar", ""))})
    # الشبيهة حقًا أولًا؛ «شبيهة لكن تختلف في…» تبقى ظاهرة بعلامتها
    return sorted(out, key=lambda x: (bool(x.get("differs_ar")), -x["score"]))[:limit]


def mark_similar(db: Session, user: User | None, c: Claim, other: Claim, score: float | None = None, how: str = "user") -> None:
    """«سجّلها مستقلة»: تُحفظ بعلامة «تشبه #N» فيدمجها المحرّر لاحقًا إن رأى ذلك."""
    if other.id == c.id:
        return
    c.meta = {**(c.meta or {}), "similar_to": {"id": other.id, "score": score, "how": how, "at": utcnow().isoformat()}}
    record(db, user, "claim.similar_mark", "claim", str(c.id), None, {"similar_to": other.id, "how": how})


def add_version(db: Session, user: User, target: Claim, text: str, url: str = "", source: str = "",
                item_id: int | None = None) -> dict:
    """«ضمّها الآن»: النص الجديد رواية أخرى للشائعة الموجودة (برابطه ومصدره)، لا شائعة ثانية."""
    from marsad.claims.parse import parse

    if target.status in CLOSED:
        raise ClaimError("هذه الشائعة مدموجة أو مؤرشفة؛ افتح الشائعة الباقية.")
    info = parse(clean_input(text or "", multiline=True)[:20000])
    t = " ".join((info["clean"] or "").split())[:2000]
    if len(t) < 5:
        raise ClaimError("نص الرواية قصير جدًا.")
    links = [u for u in ([url.strip()] if url and url.strip() else []) + list(info.get("links") or []) if u][:5]
    row = {"text": t, "links": links, "source": clean_input(source or "")[:200], "by": user.id, "at": utcnow().isoformat()}
    if item_id:
        from marsad.claims.core import add_appearance
        from marsad.models.monitoring import Item

        it = db.get(Item, item_id)
        if it is not None:
            add_appearance(db, target, it, 0.9)
            row["item_id"] = it.id
    vers = list((target.meta or {}).get("versions") or [])
    vers.append(row)
    target.meta = {**(target.meta or {}), "versions": vers[-200:]}
    target.search_norm = normalize_ar(f"{target.search_norm or ''} {t}")[:60000]
    record(db, user, "claim.version_add", "claim", str(target.id), None, {"text": t[:300], "links": links})
    from marsad.claims.core import _notify

    _notify(db, [target.assignee_id or target.created_by], "claim.version",
            f"＋ رواية أخرى أُضيفت إلى شائعتك: «{t[:80]}»", target, skip=user.id)
    db.flush()
    return row


# ---------- الدمج ----------

def _active(c: Claim) -> list[Verdict]:
    """الأحكام الحيّة: المقترحة المنتظرة والمعتمد الحالي."""
    out = list(pending_verdicts(c))
    a = current_verdict(c, approved_only=True)
    if a is not None:
        out.append(a)
    return out


def _opt(db: Session, v: Verdict, c: Claim) -> dict:
    return {"verdict_id": v.id, "claim_id": c.id, "label": v.label, "grade": v.evidence_grade, "status": v.status,
            "status_ar": "معتمد" if v.status == "approved" else "مقترح", "explanation": (v.explanation or "")[:300],
            "author": _name(db, v.author_id)}


def conflicts(db: Session, a: Claim, b: Claim) -> list[dict]:
    """أحكام الشائعتين إن اختلفت (حكمًا أو درجة)؛ قائمة فارغة إن اتفقت أو لم يكن إلا جانب واحد."""
    va, vb = _active(a), _active(b)
    if not va or not vb:
        return []
    keys = {(v.label, v.evidence_grade) for v in va + vb}
    if len(keys) <= 1:
        return []
    return [_opt(db, v, a) for v in va] + [_opt(db, v, b) for v in vb]


def _progress(*sts: str) -> str:
    known = [s for s in sts if s in ORDER]
    return max(known, key=ORDER.index) if known else (sts[0] if sts else "new")


def merge(db: Session, user: User, survivor: Claim, merged: Claim, keep_verdict_id: int | None = None,
          leave_pending: bool = False, note: str = "") -> ClaimMerge:
    if survivor.id == merged.id:
        raise ClaimError("اختر شائعتين مختلفتين.")
    for c in (survivor, merged):
        if c.status in CLOSED:
            raise ClaimError(f"الشائعة #{c.id} مدموجة أو مؤرشفة من قبل.")
    opts = conflicts(db, survivor, merged)
    if opts:
        approved_conflict = any(o["status"] == "approved" for o in opts)
        if keep_verdict_id is None and not leave_pending:
            raise MergeChoiceNeeded("حكما الشائعتين مختلفان. اختر الحكم الذي يبقى، أو اتركهما للمعتمد إن كانا مقترحين.",
                                    opts, can_leave=not approved_conflict)
        if leave_pending and approved_conflict:
            raise ClaimError("أحد الحكمين معتمد؛ اختر الحكم الذي يبقى صراحةً.")
        if keep_verdict_id is not None and keep_verdict_id not in {o["verdict_id"] for o in opts}:
            raise ClaimError("الحكم المختار ليس من أحكام الشائعتين.")
    before = {"survivor": {"status": survivor.status, "first_seen_at": survivor.first_seen_at.isoformat() if survivor.first_seen_at else None,
                           "versions": len((survivor.meta or {}).get("versions") or [])},
              "merged": {"status": merged.status, "meta_similar_to": (merged.meta or {}).get("similar_to")}}
    moved: dict = {"evidence": [], "verdicts": [], "notes": [], "appearances": [], "appeals": [], "publications": [], "tips": [],
                   "crisis_links": [], "verdict_status": {}, "before": before}
    keep = db.get(Verdict, keep_verdict_id) if keep_verdict_id else None
    if keep is not None:  # الحكم المختار يبقى، وما خالفه «مستبدَل» بملاحظة (حالته السابقة محفوظة لفكّ الدمج)
        from marsad.claims.core import _note

        for v in _active(survivor) + _active(merged):
            if v.id != keep.id and (v.label, v.evidence_grade) != (keep.label, keep.evidence_grade):
                moved["verdict_status"][str(v.id)] = v.status
                v.status = "superseded"
                _note(survivor if v.claim_id == survivor.id else merged, v,
                      note=f"استُبدل عند دمج الشائعتين #{survivor.id} و#{merged.id}؛ اختار المحرّر «{keep.label}»", by=user.id)
    for e in list(merged.evidence):
        e.claim_id = survivor.id
        moved["evidence"].append(e.id)
    for v in list(merged.verdicts):
        v.claim_id = survivor.id
        moved["verdicts"].append(v.id)
    have = {a.item_id for a in survivor.appearances}
    for a in list(merged.appearances):
        if a.item_id in have:
            continue
        a.claim_id = survivor.id
        moved["appearances"].append(a.id)
    for model, key in ((ClaimNote, "notes"), (Appeal, "appeals"), (Publication, "publications")):
        for row in db.scalars(select(model).where(model.claim_id == merged.id)):
            row.claim_id = survivor.id
            moved[key].append(row.id)
    from marsad.models.tools import Tip

    for t in db.scalars(select(Tip).where(Tip.claim_id == merged.id)):
        t.claim_id = survivor.id
        moved["tips"].append(t.id)
    from marsad.models.deskx import CrisisLink

    have_ev = {x.event_id for x in db.scalars(select(CrisisLink).where(CrisisLink.kind == "claim", CrisisLink.ref_id == survivor.id))}
    for ln in db.scalars(select(CrisisLink).where(CrisisLink.kind == "claim", CrisisLink.ref_id == merged.id)):
        if ln.event_id not in have_ev:
            ln.ref_id = survivor.id
            moved["crisis_links"].append(ln.id)
    # نص المدموجة ورواياتها روايات للباقية
    sv = list((survivor.meta or {}).get("versions") or [])
    sv.append({"text": merged.text, "links": [], "source": f"الشائعة #{merged.id} (مدموجة)", "by": user.id,
               "at": utcnow().isoformat(), "from_claim": merged.id})
    sv += [{**x, "from_claim": merged.id} for x in ((merged.meta or {}).get("versions") or [])]
    survivor.meta = {**{k: val for k, val in (survivor.meta or {}).items() if not (k == "similar_to" and (val or {}).get("id") == merged.id)},
                     "versions": sv[-200:]}
    if merged.first_seen_at and (survivor.first_seen_at is None or merged.first_seen_at < survivor.first_seen_at):
        survivor.first_seen_at = merged.first_seen_at
    survivor.search_norm = normalize_ar(f"{survivor.search_norm or ''} {merged.text}")[:60000]
    merged.meta = {**(merged.meta or {}), "merged_into": survivor.id}
    merged.status = "merged"
    db.flush()
    db.expire(survivor, ["evidence", "verdicts", "appearances"])
    db.expire(merged, ["evidence", "verdicts", "appearances"])
    survivor.status = _status_after(survivor, before["survivor"]["status"], before["merged"]["status"])
    m = ClaimMerge(survivor_id=survivor.id, merged_id=merged.id, moved=moved, note=clean_input(note or "")[:1000], by=user.id)
    db.add(m)
    db.flush()
    record(db, user, "claim.merge", "claim", str(survivor.id), None,
           {"merged": merged.id, "merge_id": m.id, "kept_verdict": keep.id if keep else None, "leave_pending": bool(leave_pending),
            "moved": {k: len(v) for k, v in moved.items() if isinstance(v, list)}})
    from marsad.claims.core import _notify, refresh_search

    refresh_search(db, survivor)
    _notify(db, [merged.assignee_id or merged.created_by], "claim.merged",
            f"⇄ دُمجت الشائعة #{merged.id} في #{survivor.id}؛ كل ما فيها انتقل إليها.", survivor, skip=user.id)
    return m


def _status_after(c: Claim, *before: str) -> str:
    if current_verdict(c, approved_only=True) is not None:
        return "verdict"
    if pending_verdicts(c):
        return "proposed"
    st = _progress(*before)
    return "investigating" if st in ("proposed", "verdict") else st


def can_unmerge(m: ClaimMerge) -> bool:
    at = m.at if m.at.tzinfo else m.at.replace(tzinfo=utcnow().tzinfo)
    return m.undone_at is None and utcnow() - at <= timedelta(days=UNMERGE_DAYS)


def unmerge(db: Session, user: User, m: ClaimMerge) -> ClaimMerge:
    """«فكّ الدمج» خلال سبعة أيام: كل ما نُقل يعود إلى شائعته، والأحكام المستبدلة تعود إلى حالتها. ما أُضيف بعد الدمج يبقى."""
    if m.undone_at is not None:
        raise ClaimError("فُكّ هذا الدمج من قبل.")
    if not can_unmerge(m):
        raise ClaimError(f"مضى على الدمج أكثر من {UNMERGE_DAYS} أيام؛ لا يُفكّ بعدها. سجّل شائعة جديدة إن لزم.")
    s, x = db.get(Claim, m.survivor_id), db.get(Claim, m.merged_id)
    if s is None or x is None:
        raise ClaimError("إحدى الشائعتين لم تعد موجودة.")
    mv = m.moved or {}
    for model, key in ((Evidence, "evidence"), (Verdict, "verdicts"), (ClaimItem, "appearances"), (ClaimNote, "notes"),
                       (Appeal, "appeals"), (Publication, "publications")):
        for i in mv.get(key, []):
            row = db.get(model, i)
            if row is not None and row.claim_id == s.id:
                row.claim_id = x.id
    from marsad.models.deskx import CrisisLink
    from marsad.models.tools import Tip

    for i in mv.get("tips", []):
        t = db.get(Tip, i)
        if t is not None and t.claim_id == s.id:
            t.claim_id = x.id
    for i in mv.get("crisis_links", []):
        ln = db.get(CrisisLink, i)
        if ln is not None and ln.ref_id == s.id:
            ln.ref_id = x.id
    for vid, st in (mv.get("verdict_status") or {}).items():
        v = db.get(Verdict, int(vid))
        if v is not None and v.status == "superseded":
            v.status = st
    b = mv.get("before") or {}
    s.meta = {**(s.meta or {}), "versions": [v for v in ((s.meta or {}).get("versions") or []) if v.get("from_claim") != x.id]}
    if (b.get("survivor") or {}).get("first_seen_at"):
        from datetime import datetime

        s.first_seen_at = datetime.fromisoformat(b["survivor"]["first_seen_at"])
    x.meta = {k: v for k, v in (x.meta or {}).items() if k != "merged_into"}
    if (b.get("merged") or {}).get("meta_similar_to"):
        x.meta = {**x.meta, "similar_to": b["merged"]["meta_similar_to"]}
    db.flush()
    for c in (s, x):
        db.expire(c, ["evidence", "verdicts", "appearances"])
    s.status = _status_after(s, (b.get("survivor") or {}).get("status", "new"))
    x.status = _status_after(x, (b.get("merged") or {}).get("status", "new"))
    m.undone_at, m.undone_by = utcnow(), user.id
    db.flush()
    from marsad.claims.core import refresh_search

    for c in (s, x):
        c.search_norm = ""
        refresh_search(db, c)
        c.search_norm = normalize_ar(f"{c.search_norm or ''} " + " ".join(v.get("text", "") for v in ((c.meta or {}).get("versions") or [])))[:60000]
    record(db, user, "claim.unmerge", "claim", str(s.id), {"merged": x.id}, {"merge_id": m.id})
    return m


def merges_for(db: Session, c: Claim) -> list[dict]:
    rows = db.scalars(select(ClaimMerge).where((ClaimMerge.survivor_id == c.id) | (ClaimMerge.merged_id == c.id))
                      .order_by(ClaimMerge.id.desc()).limit(20))
    out = []
    for m in rows:
        out.append({"id": m.id, "survivor_id": m.survivor_id, "merged_id": m.merged_id, "at": m.at.isoformat(), "by": _name(db, m.by),
                    "undone_at": m.undone_at.isoformat() if m.undone_at else None, "can_unmerge": can_unmerge(m),
                    "until": (m.at + timedelta(days=UNMERGE_DAYS)).isoformat(),
                    "moved": {k: len(v) for k, v in (m.moved or {}).items() if isinstance(v, list)}})
    return out
