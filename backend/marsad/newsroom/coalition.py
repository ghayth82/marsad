"""وضع التحالف للمراصد الشريكة (N6) ومؤشرات الحملات المشتركة (N22). يبني على «المراصد الشريكة» القائمة.

- «نعمل عليها»: نص الشائعة (بعد فحص الخصوصية، دون أي رابط بتحقيق أو مصدر) يُشارك مع شركاء نختارهم «قيد التحقق»،
  فلا يتكرر العمل نفسه. التبادل بملف («ملف التحالف») يرسله المحرّر بنفسه ويستورده الشريك؛ البرنامج لا يرسل شيئًا.
- «حكم مشترك»: ClaimReview بأسماء كل الشركاء (author مصفوفة)، بعد أن يسجّل المحرّر موافقة كل شريك.
- «خلاف مع مرصد شريك»: حكم شريك على شائعة مطابقة يختلف عن حكمنا المعتمد ← ملاحظة على البطاقة، والقرار للصحفي.
  لا شيء يتغيّر تلقائيًا.
- تقرير التحالف: أعداد أحكام الشركاء حسب الفترة والموضوع، دون ترتيب لأحد.
- مؤشرات الحملة: روابط المنشورات العامة وبصماتها وحسابات عامة فقط ونافذة الوقت ووسوم DISARM اختيارية، بموافقة المحرّر.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.models.capabilities import PartnerFeed, PartnerVerdict
from marsad.models.claims import Claim
from marsad.models.newsroom import CoalitionItem
from marsad.newsroom.common import NewsroomError
from marsad.text import normalize_ar

FORMAT = "marsad-coalition"
VERSION = 1
MAX_FILE = 5 * 1024 * 1024
DISARM = {"T0019": "إغراق المعلومات", "T0022": "نظرية مؤامرة", "T0023": "تشويه الحقائق", "T0049": "إغراق الوسوم",
          "T0084": "إعادة استخدام محتوى قديم", "T0085": "نص مصطنع", "T0086": "صورة مصطنعة", "T0087": "فيديو مصطنع",
          "T0097": "انتحال شخصية", "T0104": "حسابات مزيفة"}


def _scrub(db: Session, c: Claim) -> str:
    """النص كما يخرج للجمهور: محايد، دون أرقام هواتف وحسابات، وبقرارات المحرّر في الأسماء."""
    from marsad.observatory import public_out

    try:
        return public_out.neutral_claim(db, c, 400, auto=True)
    except Exception:  # noqa: BLE001 — فحص الخصوصية لا يُتجاوز: لا نص إن تعذّر
        raise NewsroomError("تعذّر فحص الخصوصية لهذا النص؛ لا يُشارك.") from None


def share_working(db: Session, actor, c: Claim, feed_ids: list[int]) -> CoalitionItem:
    feeds = [f for f in db.scalars(select(PartnerFeed).where(PartnerFeed.id.in_(feed_ids or [-1])))]
    if not feeds:
        raise NewsroomError("اختر شريكًا واحدًا على الأقل من «المراصد الشريكة».")
    from marsad.claims import sensitivity

    why = sensitivity.blocks_public(db, c)  # تحقيق، سرية، تجريبية (من البيانات نفسها)
    if why:
        raise NewsroomError("شائعة سرية أو مرتبطة بتحقيق أو تجريبية: لا تُشارك.")
    row = db.scalar(select(CoalitionItem).where(CoalitionItem.direction == "out", CoalitionItem.claim_id == c.id))
    text = _scrub(db, c)
    if row is None:
        row = CoalitionItem(direction="out", claim_id=c.id, ext_id=f"w-{c.id}-{hashlib.sha256(text.encode()).hexdigest()[:8]}",
                            created_by=actor.id)
        db.add(row)
    row.text, row.norm, row.shared_with, row.status, row.updated_at = text, normalize_ar(text), [f.id for f in feeds], "working", utcnow()
    db.flush()
    record(db, actor, "coalition.share", "claim", str(c.id), None, {"partners": [f.name for f in feeds]})
    return row


def stop_working(db: Session, actor, c: Claim) -> None:
    row = db.scalar(select(CoalitionItem).where(CoalitionItem.direction == "out", CoalitionItem.claim_id == c.id))
    if row is not None:
        row.status, row.updated_at = "withdrawn", utcnow()
        record(db, actor, "coalition.unshare", "claim", str(c.id))


def export_file(db: Session, actor, feed_id: int | None = None, campaign_ids: list[int] | None = None) -> bytes:
    """«ملف التحالف» لشريك واحد (أو لكل من شاركناهم): ما نعمل عليه، ومؤشرات حملات اعتمد المحرّر مشاركتها."""
    from marsad.core.branding import org_display_name

    from marsad.claims import sensitivity

    rows = db.scalars(select(CoalitionItem).where(CoalitionItem.direction == "out")).all()
    claims = [db.get(Claim, r.claim_id) for r in rows if r.claim_id]
    hide = sensitivity.withheld(db, [c for c in claims if c is not None], private=False)  # صارت سرية أو من تحقيق بعد المشاركة
    rows = [r for r in rows if r.claim_id not in hide]
    working = [{"id": r.ext_id, "text": r.text, "status": r.status, "since": r.created_at.isoformat(), "updated": r.updated_at.isoformat()}
               for r in rows if feed_id is None or feed_id in (r.shared_with or [])]
    indicators = [campaign_indicators(db, cid) for cid in (campaign_ids or [])]
    record(db, actor, "coalition.export", "partner", str(feed_id or ""), None, {"working": len(working), "campaigns": len(indicators)})
    return json.dumps({"format": FORMAT, "version": VERSION, "from": org_display_name(db), "created_at": utcnow().isoformat(),
                       "working": working, "indicators": indicators}, ensure_ascii=False, indent=1).encode("utf-8")


def import_file(db: Session, actor, f: PartnerFeed, raw: bytes) -> dict:
    if len(raw) > MAX_FILE:
        raise NewsroomError("الملف أكبر من 5 ميغابايت.")
    try:
        d = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError):
        raise NewsroomError("ليس «ملف تحالف» صالحًا (JSON).") from None
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        raise NewsroomError("ليس «ملف تحالف» من مرصد شريك.")
    from marsad.text import clean_input

    seen, n = set(), 0
    for w in (d.get("working") or [])[:2000]:
        ext = str(w.get("id", ""))[:300]
        text = clean_input(str(w.get("text", "")))[:2000]
        if not ext or len(text) < 5:
            continue
        seen.add(ext)
        row = db.scalar(select(CoalitionItem).where(CoalitionItem.direction == "in", CoalitionItem.feed_id == f.id, CoalitionItem.ext_id == ext))
        if row is None:
            row = CoalitionItem(direction="in", feed_id=f.id, ext_id=ext, created_by=actor.id)
            db.add(row)
            n += 1
        row.text, row.norm = text, normalize_ar(text)
        row.status = w.get("status") if w.get("status") in ("working", "done", "withdrawn") else "working"
        row.updated_at = utcnow()
    for row in db.scalars(select(CoalitionItem).where(CoalitionItem.direction == "in", CoalitionItem.feed_id == f.id)):
        if row.ext_id not in seen and row.status == "working":
            row.status = "withdrawn"  # لم يعد في ملف الشريك: سحبه
    camps = 0
    for ind in (d.get("indicators") or [])[:50]:
        camps += import_indicators(db, actor, f, ind)
    record(db, actor, "coalition.import", "partner", str(f.id), None, {"working": n, "campaigns": camps})
    db.flush()
    return {"working": n, "campaigns": camps}


def working_matches(db: Session, text: str, threshold: float = 0.55, limit: int = 3) -> list[dict]:
    """«نعمل عليها» عند الشركاء القريبة من نص: تظهر في «هل تحقق منها أحد قبلي؟»."""
    from marsad.federation import _lex

    t = normalize_ar(text or "")
    if len(t) < 10:
        return []
    feeds = {f.id: f.name for f in db.scalars(select(PartnerFeed))}
    out = []
    for r in db.scalars(select(CoalitionItem).where(CoalitionItem.direction == "in", CoalitionItem.status == "working")):
        s = _lex(t, r.norm)
        if s >= threshold:
            out.append({"partner": feeds.get(r.feed_id, ""), "text": r.text[:300], "score": round(s, 2), "since": r.created_at.isoformat(),
                        "kind": "coalition", "banner": f"مرصد شريك ({feeds.get(r.feed_id, '')}) يعمل على شائعة مشابهة الآن — تواصلوا قبل أن يتكرر العمل"})
    return sorted(out, key=lambda x: -x["score"])[:limit]


# ---------- الحكم المشترك ----------

def joint_view(db: Session, c: Claim) -> dict:
    j = (c.meta or {}).get("joint") or {}
    return {"partners": j.get("partners", []), "ready": bool(j.get("partners")) and all(p.get("approved") for p in j["partners"])}


def set_joint(db: Session, actor, c: Claim, partners: list[dict]) -> dict:
    """partners: [{"feed_id", "approved": bool}]. موافقة كل شريك يسجّلها المحرّر بعد أن يعتمد الشريك الحكم عنده."""
    feeds = {f.id: f for f in db.scalars(select(PartnerFeed))}
    out = []
    for p in partners[:10]:
        f = feeds.get(int(p.get("feed_id") or 0))
        if f is None:
            raise NewsroomError("شريك غير معروف")
        out.append({"feed_id": f.id, "name": f.name, "approved": bool(p.get("approved")),
                    "at": utcnow().isoformat() if p.get("approved") else None, "by": actor.id})
    meta = dict(c.meta or {})
    if out:
        meta["joint"] = {"partners": out}
    else:
        meta.pop("joint", None)
    c.meta = meta
    record(db, actor, "coalition.joint", "claim", str(c.id), None, {"partners": [(p["name"], p["approved"]) for p in out]})
    return joint_view(db, c)


def joint_author(c: Claim, org: dict):
    """ClaimReview: جهتنا وحدها، أو مصفوفة بكل الشركاء إن وافقوا جميعًا على الحكم المشترك."""
    j = (c.meta or {}).get("joint") or {}
    ps = j.get("partners") or []
    if not ps or not all(p.get("approved") for p in ps):
        return org
    return [org] + [{"@type": "Organization", "name": p["name"]} for p in ps]


# ---------- الخلاف مع شريك ----------

def conflicts(db: Session, c: Claim) -> list[dict]:
    from marsad import federation
    from marsad.claims.core import current_verdict

    v = current_verdict(c, approved_only=True)
    if v is None:
        return []
    out = []
    for m in federation.partner_matches(db, c.text, limit=5, threshold=0.7):
        if m.get("verdict") and m["verdict"] not in (v.label, v.sublabel):
            out.append({**m, "ours": v.label,
                        "note": f"خلاف مع مرصد شريك ({m['partner']}): حكمه «{m['verdict']}» وحكمنا «{v.label}». "
                                "راجع أدلته؛ القرار لك ولا يتغيّر شيء تلقائيًا."})
    return out


def report(db: Session, days: int = 90) -> dict:
    from marsad.analytics.topics import OTHER, TOPICS

    since = utcnow() - timedelta(days=days)
    feeds = {f.id: f.name for f in db.scalars(select(PartnerFeed))}
    by_feed: dict[str, int] = {}
    by_topic: dict[str, int] = {}
    for p in db.scalars(select(PartnerVerdict).where(PartnerVerdict.imported_at >= since)):
        by_feed[feeds.get(p.feed_id, "")] = by_feed.get(feeds.get(p.feed_id, ""), 0) + 1
        t = next((k for k, words in TOPICS.items() if any(normalize_ar(w) in (p.norm or "") for w in words)), OTHER)
        by_topic[t] = by_topic.get(t, 0) + 1
    working_in = db.scalars(select(CoalitionItem).where(CoalitionItem.direction == "in", CoalitionItem.status == "working")).all()
    working_out = db.scalars(select(CoalitionItem).where(CoalitionItem.direction == "out", CoalitionItem.status == "working")).all()
    joint = sum(1 for c in db.scalars(select(Claim).where(Claim.status == "verdict")) if joint_view(db, c)["ready"])
    return {"days": days, "partners": [{"name": k, "n": v} for k, v in sorted(by_feed.items())],
            "topics": [{"name": k, "n": v} for k, v in sorted(by_topic.items(), key=lambda x: -x[1])],
            "working_in": len(working_in), "working_out": len(working_out), "joint": joint,
            "note": "أعداد للتنسيق داخل التحالف، لا ترتيب لأي شريك."}


# ---------- مؤشرات الحملات ----------

def _public_accounts(db: Session) -> set[str]:
    from marsad.models.monitoring import Source

    return {normalize_ar(s.name or "").strip() for s in db.scalars(select(Source))} | \
           {(s.url or "").rstrip("/").rsplit("/", 1)[-1].lstrip("@").lower() for s in db.scalars(select(Source))}


def campaign_indicators(db: Session, cid: int, techniques: list[str] | None = None) -> dict:
    """مؤشرات حملة قابلة للمشاركة: منشورات عامة (رابط وبصمة) وحسابات عامة نرصدها فقط؛ الأفراد يُحذفون."""
    from marsad.models.campaigns import Campaign

    c = db.get(Campaign, cid)
    if c is None:
        raise NewsroomError("الحملة غير موجودة")
    from marsad.claims import sensitivity

    if c.id in sensitivity.sample_ids(db, "campaigns"):
        raise NewsroomError("حملة من المساحة التجريبية: لا تُشارك.")
    public = _public_accounts(db)
    posts, hidden = [], 0
    for it in (c.items or [])[:500]:
        acc = str(it.get("account") or it.get("outlet") or "")
        key_a, key_b = normalize_ar(acc).strip(), acc.lstrip("@").lower()
        ok = bool(acc) and (key_a in public or key_b in public)
        if not ok:
            hidden += 1
        posts.append({"url": it.get("url", "") if ok else "", "time": it.get("time", ""),
                      "hash": hashlib.sha256(normalize_ar(it.get("title", "") or "").encode()).hexdigest(),
                      "account": acc if ok else ""})
    techs = [t for t in (techniques or []) if t in DISARM]
    return {"campaign_id": c.id, "text_hash": hashlib.sha256(normalize_ar(c.text or "").encode()).hexdigest(),
            "window": {"start": c.first_at.isoformat() if c.first_at else "", "end": c.last_at.isoformat() if c.last_at else ""},
            "posts": [p for p in posts if p["url"] or p["hash"]], "hidden_private": hidden, "size": c.size,
            "techniques": [{"id": t, "name": DISARM[t]} for t in techs]}


def import_indicators(db: Session, actor, f: PartnerFeed, ind: dict) -> int:
    from marsad.models.campaigns import Campaign

    if not isinstance(ind, dict) or not ind.get("text_hash"):
        return 0
    key = f"partner:{f.id}:{str(ind['text_hash'])[:32]}"
    if db.scalars(select(Campaign).where(Campaign.note.like(f"%{key}%"))).first():
        return 0

    def dt(s):
        try:
            return datetime.fromisoformat(s) if s else None
        except ValueError:
            return None

    posts = [{"url": str(p.get("url", ""))[:1000], "account": str(p.get("account", ""))[:300], "time": str(p.get("time", ""))[:40],
              "title": "", "hash": str(p.get("hash", ""))[:64]} for p in (ind.get("posts") or [])[:500]]
    techs = "، ".join(f"{t.get('id')} {t.get('name', '')}" for t in (ind.get("techniques") or [])[:10] if isinstance(t, dict))
    db.add(Campaign(text=f"مؤشرات من شريك ({f.name})", items=posts, item_ids=[], accounts=sorted({p["account"] for p in posts if p["account"]}),
                    first_at=dt((ind.get("window") or {}).get("start")), last_at=dt((ind.get("window") or {}).get("end")),
                    size=len(posts), status="new",
                    note=f"مؤشرات من شريك: {f.name}. لم نتحقق منها بعد." + (f" أساليب DISARM: {techs}." if techs else "") + f" [{key}]"))
    return 1
