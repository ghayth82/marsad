"""مطابقة البلاغات بالأحكام السابقة (نمط قنوات البلاغات لدى منصات التحقق).

حين يصل بلاغ (بوت تيليغرام)، يُقارن نصه وملفه بالادّعاءات التي لها حكم معتمد (بالكلمات، وبالمعنى إن فُعّلت)،
وبأحكام المراصد الشريكة. المحرّر يرى «يطابق حكمًا سابقًا» وردًا جاهزًا (الحكم + كيف تحققنا + رابط المقال إن نُشر)،
فيراجعه ويرسله بضغطة. لا يُرسل شيء وحده أبدًا. حكم الشريك لا يُرسل ردًا باسمنا: يُعرض للاستئناس فقط.
واتساب: ينتظر حساب واتساب للأعمال (WhatsApp Business API)؛ لا ربط به الآن.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.models import User
from marsad.models.claims import Claim
from marsad.models.tools import Tip

THRESHOLD = 0.6


def _approved(c: Claim):
    return next((v for v in reversed(c.verdicts) if v.status == "approved"), None)


def compute(db: Session, tip: Tip) -> list[dict]:
    """المطابقات: أحكامنا المعتمدة أولًا، ثم أحكام الشركاء. تُحفظ في tip.matches."""
    from marsad.claims.core import similar_claims
    from marsad.federation import partner_matches

    out: list[dict] = []
    seen: set[int] = set()
    text = (tip.text or "").strip()
    if tip.media_id:
        from marsad.labs import seen as seen_mod
        from marsad.models.labs import MediaFile

        m = db.get(MediaFile, tip.media_id)
        if m is not None:
            for r in seen_mod.for_media(db, m):
                if r.get("verdict_status") == "approved" and r["claim_id"] not in seen:
                    seen.add(r["claim_id"])
                    out.append({"kind": "ours", "claim_id": r["claim_id"], "score": 1.0 if r["exact"] else 0.9,
                                "by": "file" if r["exact"] else "image", "verdict": r["verdict"], "text": r["text"]})
    if len(text) >= 10:
        for s in similar_claims(db, text[:4000], limit=5, threshold=THRESHOLD):
            if s["id"] in seen:
                continue
            c = db.get(Claim, s["id"])
            v = _approved(c) if c else None
            if v is None:
                continue
            seen.add(c.id)
            out.append({"kind": "ours", "claim_id": c.id, "score": s["score"], "by": s.get("by", "words"),
                        "verdict": v.label, "text": c.text[:300]})
        for p in partner_matches(db, text[:4000], limit=2):
            out.append({"kind": "partner", "partner_id": p["partner_id"], "partner": p["partner"], "score": p["score"],
                        "by": p["by"], "verdict": p["verdict"], "text": p["text"], "url": p["url"]})
    tip.matches = out[:6]
    return tip.matches


def reply_text(db: Session, tip: Tip, c: Claim) -> str:
    """الرد الجاهز: الحكم وسطر «كيف تحققنا» المعتمد ورابط المقال إن نُشر. يراجعه المحرّر قبل الإرسال."""
    from marsad.observatory.howwe import approved_text

    v = _approved(c)
    if v is None:
        raise ValueError("لا حكم معتمد لهذا الادّعاء")
    how = (approved_text(db, c, v) or "").strip()
    expl = (v.explanation or "").strip()
    lines = [f"نتيجة التحقق من بلاغك {tip.code}:", f"«{c.text[:300]}»", f"الحكم: {v.sublabel or v.label}"]
    if how:
        lines.append(f"كيف تحققنا: {how[:600]}")
    elif expl:
        lines.append(expl[:600])
    if (v.published_url or "").startswith("https://"):
        lines.append(v.published_url)
    lines.append("شكرًا لمساعدتك.")
    return "\n".join(lines)


def suggestions(db: Session, tip: Tip) -> list[dict]:
    """للمحرّر: كل مطابقة ومعها الرد الجاهز (لأحكامنا فقط)."""
    rows = tip.matches if tip.matches is not None else compute(db, tip)
    out = []
    for m in rows or []:
        m = dict(m)
        if m.get("kind") == "ours":
            c = db.get(Claim, m["claim_id"])
            if c is None or _approved(c) is None:
                continue
            m["reply"] = reply_text(db, tip, c)
            m["link"] = f"/claims/{c.id}"
            m["banner"] = f"يطابق حكمًا سابقًا: الشائعة #{c.id} (حكمها: {m['verdict']})" + (" — قريب بالمعنى" if m.get("by") == "meaning" else "")
        else:
            m["banner"] = f"حكم من مرصد شريك ({m.get('partner')}): {m.get('verdict') or 'بلا وصف'} — للاستئناس، لا يُرسل باسمنا"
        out.append(m)
    return out


class TiplineError(Exception):
    pass


def send_match(db: Session, user: User, tip: Tip, claim_id: int, text: str) -> Tip:
    """يرسل الرد بعد ضغطة المحرّر. يربط البلاغ بالادّعاء ويُسجَّل في السجل."""
    from marsad.tools import tips as tips_mod

    if tip.status not in ("new", "claim"):
        raise TiplineError("عولج هذا البلاغ من قبل")
    c = db.get(Claim, claim_id)
    if c is None or _approved(c) is None:
        raise TiplineError("الحكم المطابق لم يعد معتمدًا؛ افتح البلاغ وعالجه يدويًا")
    body = (text or "").strip() or reply_text(db, tip, c)
    if not tips_mod._send(db, tip, body[:3500]):
        raise TiplineError("تعذّر الإرسال: البوت غير موصول أو مُحي معرّف المحادثة (بعد 90 يومًا)")
    before = {"status": tip.status}
    tip.status, tip.claim_id, tip.handled_by = "answered", c.id, user.id
    record(db, user, "tip.reply_match", "tip", tip.code, before, {"claim_id": c.id})
    return tip
