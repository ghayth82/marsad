"""«شوهدت من قبل»: هل هذه الصورة أو الفيديو أو النص دليل في شائعة سجّلناها من قبل؟

يُستدعى في كل مكان تصل منه مادة: مختبر الصور والفيديو، الإدخال الذكي، «أرسل إلى المرصد»، وصور الأخبار المرصودة.
- الملف نفسه: البصمة نفسها (SHA-256) لملف مرفق دليلًا في ادّعاء (أو نسخته في المختبر، أو لقطة من فيديو مرفق).
- الصورة الشبيهة جدًا: البصمة الإدراكية (pHash) على بعد SEEN_HAMMING بت أو أقل من 64، فتبقى المطابقة بعد إعادة الضغط والتصغير
  (واتساب، لقطة شاشة).
- النص: تشابه النص الموحّد مع نص ادّعاء سابق له حكم (similar_claims).

النتيجة شريط للصحفي برابط الشائعة وحكمها، والقرار له: الشبه البصري مؤشر، والتطابق التام دليل على أنه الملف نفسه.
"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.labs.media import hamming
from marsad.models.claims import Claim, Evidence
from marsad.models.labs import MediaFile

SEEN_HAMMING = 8  # من 64: «شبيهة جدًا» (أشد من مطابقة الأرشيف HAMMING_MATCH=10، لأن الشريط يربط بحكم سابق)
SCAN = 20000  # أدلة الملفات التي تُقارن (الأحدث أولًا)


def hashes_of(raw: bytes | None = None, path: Path | None = None) -> dict:
    """{sha256، phash} لملف لم يُحفظ بعد. phash فارغة لما ليس صورة أو صورة تالفة."""
    from marsad.labs import media

    if path is not None:
        sha = media.sha256_file(path)
    else:
        sha = hashlib.sha256(raw or b"").hexdigest()
    ph = ""
    try:
        from PIL import Image

        src = str(path) if path is not None else io.BytesIO(raw or b"")
        with Image.open(src) as im:
            im.load()
            ph = media.phash(im)
    except Exception:  # noqa: BLE001 — ليس صورة، أو تالفة، أو ضخمة: المطابقة بالبصمة التامة فقط
        ph = ""
    return {"sha256": sha, "phash": ph}


def _verdict(c: Claim) -> tuple[str | None, str | None]:
    from marsad.claims.core import current_verdict

    v = current_verdict(c, approved_only=True)
    if v is not None:
        return v.label, "approved"
    v = current_verdict(c)
    return (v.label, v.status) if v is not None else (None, None)


def media_seen_before(db: Session, *, sha: str = "", phash: str = "", frames: list[str] | None = None, media_id: int | None = None,
                      exclude_claim: int | None = None, limit: int = 5) -> list[dict]:
    """الادّعاءات التي فيها هذا الملف (أو صورة شبيهة جدًا به) دليلًا، الأقرب أولًا.

    sha: البصمة التامة. phash: البصمة الإدراكية للصورة. frames: بصمات لقطات فيديو (فيديو يُقارن بلقطاته).
    media_id: سجل المختبر نفسه (إن كان مرفقًا بادّعاء بسجله)."""
    q_hashes = [h for h in [phash, *(frames or [])] if h]
    if not sha and not q_hashes and media_id is None:
        return []
    evs = db.execute(select(Evidence.id, Evidence.claim_id, Evidence.sha256, Evidence.data, Evidence.kind)
                     .where(Evidence.claim_id.is_not(None)).order_by(Evidence.id.desc()).limit(SCAN)).all()
    evs = [e for e in evs if e.sha256 or (e.data or {}).get("media_id") or (e.data or {}).get("image_sha")]
    if not evs:
        return []
    # بصمة كل ملف معروف، ولقطات كل فيديو
    shas = {e.sha256 for e in evs if e.sha256} | {(e.data or {}).get("image_sha") for e in evs if (e.data or {}).get("image_sha")}
    mids = {int((e.data or {}).get("media_id")) for e in evs if str((e.data or {}).get("media_id") or "").isdigit()}
    ph_by_sha: dict[str, str] = {}
    ph_by_mid: dict[int, list[str]] = {}
    sha_by_mid: dict[int, str] = {}
    if q_hashes:
        for m_sha, m_ph in db.execute(select(MediaFile.sha256, MediaFile.phash).where(MediaFile.phash != "", MediaFile.sha256.in_(shas))):
            ph_by_sha[m_sha] = m_ph
        if mids:
            for mid, pid, m_ph in db.execute(select(MediaFile.id, MediaFile.parent_id, MediaFile.phash)
                                             .where(MediaFile.phash != "", (MediaFile.id.in_(mids)) | (MediaFile.parent_id.in_(mids)))):
                ph_by_mid.setdefault(pid or mid, []).append(m_ph)
    if mids:
        sha_by_mid = dict(db.execute(select(MediaFile.id, MediaFile.sha256).where(MediaFile.id.in_(mids))).all())
    best: dict[int, dict] = {}
    for e in evs:
        if exclude_claim is not None and e.claim_id == exclude_claim:
            continue
        d = e.data or {}
        mid = int(d["media_id"]) if str(d.get("media_id") or "").isdigit() else None
        ev_shas = {x for x in (e.sha256, d.get("image_sha"), sha_by_mid.get(mid) if mid else None) if x}
        exact = bool(sha and sha in ev_shas) or (media_id is not None and mid == media_id)
        dist = 0 if exact else 64
        if not exact and q_hashes:
            cands = [ph_by_sha[x] for x in ev_shas if x in ph_by_sha] + (ph_by_mid.get(mid, []) if mid else [])
            if cands:
                dist = min(hamming(a, b) for a in q_hashes for b in cands)
        if not exact and dist > SEEN_HAMMING:
            continue
        prev = best.get(e.claim_id)
        if prev is None or (exact and not prev["exact"]) or dist < prev["distance"]:
            best[e.claim_id] = {"claim_id": e.claim_id, "evidence_id": e.id, "exact": exact, "distance": dist}
    if not best:
        return []
    claims = {c.id: c for c in db.scalars(select(Claim).where(Claim.id.in_(best)))}
    out = []
    for b in sorted(best.values(), key=lambda x: (not x["exact"], x["distance"], -x["claim_id"])):
        c = claims.get(b["claim_id"])
        if c is None:
            continue
        label, vstatus = _verdict(c)
        out.append({**b, "text": c.text[:300], "status": c.status, "verdict": label, "verdict_status": vstatus,
                    "link": f"/claims/{c.id}", "banner": banner(b["exact"], c.id, label, vstatus),
                    "estimate": estimates.image_similarity(b["exact"], b["distance"])})
        if len(out) >= limit:
            break
    return out


from marsad import estimates  # noqa: E402


def banner(exact: bool, claim_id: int, verdict: str | None, vstatus: str | None, kind: str = "image") -> str:
    """«هذه الصورة نفسها دليل في الشائعة #2 (حكمها: مفبرك)»."""
    what = {"image": "هذه الصورة", "video": "هذا الفيديو", "text": "هذا النص"}.get(kind, "هذا الملف")
    how = "نفسها" if kind == "image" else "نفسه"
    if not exact:
        how = "شبيهة جدًا بصورة" if kind == "image" else "شبيه جدًا بملف"
        lead = f"{what} {how} هي دليل في الشائعة #{claim_id}"
    else:
        lead = f"{what} {how} دليل في الشائعة #{claim_id}"
    if verdict:
        lead += f" (حكمها: {verdict}{'، مقترح لم يُعتمد بعد' if vstatus == 'proposed' else ''})"
    else:
        lead += " (لم يصدر فيها حكم بعد)"
    return lead


def for_media(db: Session, m: MediaFile, exclude_claim: int | None = None) -> list[dict]:
    """«شوهدت من قبل» لملف في المختبر: صورة بصمتها، وفيديو بصمات لقطاته."""
    frames = []
    if m.kind == "video":
        frames = [k.phash for k in db.scalars(select(MediaFile).where(MediaFile.parent_id == m.id)) if k.phash]
    rows = media_seen_before(db, sha=m.sha256, phash=m.phash, frames=frames, media_id=m.id, exclude_claim=exclude_claim)
    kind = "video" if m.kind == "video" else "image" if m.kind in ("image", "keyframe") else "file"
    for r in rows:
        r["banner"] = banner(r["exact"], r["claim_id"], r["verdict"], r["verdict_status"], kind)
    return rows


def text_seen_before(db: Session, text: str, limit: int = 3) -> list[dict]:
    """نص يشبه ادّعاءً سابقًا صدر فيه حكم (أو اقتُرح). «عودة الشائعة» (حكم مكشوف قبل 30 يومًا فأكثر) لها شريطها
    الخاص (RumorReturn)، فلا تُكرَّر هنا."""
    from datetime import timedelta

    from marsad.campaigns import RETURN_DAYS
    from marsad.claims.core import DEBUNKED, first_approved_at, similar_claims
    from marsad.db import utcnow

    out = []
    for s in similar_claims(db, text, limit=limit + 3, threshold=0.6):
        if not s.get("verdict"):
            continue
        c = db.get(Claim, s["id"])
        if c is None:
            continue
        label, vstatus = _verdict(c)
        first = first_approved_at(c)
        if label in DEBUNKED and first is not None and utcnow() - first >= timedelta(days=RETURN_DAYS):
            continue
        out.append({"claim_id": c.id, "text": c.text[:300], "status": c.status, "verdict": label, "verdict_status": vstatus,
                    "score": s["score"], "exact": s["score"] >= 0.95 and s.get("by") != "meaning", "distance": 0, "link": f"/claims/{c.id}",
                    "by": s.get("by", "words"), "estimate": estimates.text_similarity(s["score"], s.get("by", "words"), text, c.text),
                    "banner": banner(True, c.id, label, vstatus, "text").replace("نفسه دليل في", "قريب بالمعنى من نص" if s.get("by") == "meaning" else "يشبه نص")})
        if len(out) >= limit:
            break
    # أحكام المراصد الشريكة (marsad.federation): تظهر منفصلة «حكم من مرصد شريك»، لا حكمًا لنا
    from marsad.federation import partner_matches

    return out + partner_matches(db, text, limit=2)
