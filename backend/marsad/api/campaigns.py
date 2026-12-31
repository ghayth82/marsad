"""الحملات المنسّقة و«عودة شائعة». كل نتيجة مؤشر، والقرار للصحفي."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad import campaigns as core
from marsad.api.deps import current_user, require
from marsad.audit import record
from marsad.db import get_db, utcnow
from marsad.models import User
from marsad.models.campaigns import Campaign
from marsad.models.claims import Claim
from marsad.models.monitoring import Item
from marsad.rbac.service import effective_permissions, get_setting, set_setting

router = APIRouter(prefix="/api/campaigns", tags=["campaigns"])
view = require("monitor.view")
STATUS_AR = {"new": "جديدة", "reviewed": "فُحصت", "dismissed": "ليست حملة"}
CLAIM_PERMS = {"claims.create", "verdicts.propose", "verdicts.approve", "monitor.view"}


def _view(c: Campaign, full: bool = False) -> dict:
    mins = ((c.last_at - c.first_at).total_seconds() / 60) if c.first_at and c.last_at else 0
    d = {"id": c.id, "text": c.text if full else c.text[:300], "accounts": c.accounts if full else (c.accounts or [])[:8],
         "accounts_count": len(c.accounts or []), "size": c.size, "first_account": c.first_account,
         "first_at": c.first_at.isoformat() if c.first_at else None, "last_at": c.last_at.isoformat() if c.last_at else None,
         "span_minutes": round(mins, 1), "span_text": core.span_text(mins, True), "similarity": c.similarity, "status": c.status,
         "status_ar": STATUS_AR.get(c.status, c.status), "claim_id": c.claim_id, "note": c.note,
         "detected_at": c.detected_at.isoformat(), "kinds": sorted({x.get("kind") or "" for x in (c.items or [])} - {""}),
         # «شبه نسخ»: حسابات أعادت صياغة النص بكلمتين أو بالعامية
         "tier": (c.params or {}).get("tier", "copy"), "tier_ar": core.TIER_AR.get((c.params or {}).get("tier", "copy"), ""),
         "near_accounts": sorted({x.get("account") for x in (c.items or []) if x.get("near")} - {None}),
         # منشورات فيها حروف مخفية أو فارسية مدسوسة (حيلة للتهرّب من الكشف)
         "hidden": sum(1 for x in (c.items or []) if x.get("hidden")), "hidden_note": core.HIDDEN_NOTE}
    from marsad import estimates

    d["estimate"] = estimates.campaign_confidence(c.similarity, d["accounts_count"], mins, d["hidden"], d["tier"])
    if full:
        d["items"] = c.items or []
        d["params"] = c.params or {}
        d["timeline"] = timeline(c)
    return d


def timeline(c: Campaign) -> list[dict]:
    """عدد المنشورات في كل فترة للرسم الزمني (5 دقائق، أو ربع ساعة، أو ساعة بحسب المدة)، بفترة فارغة قبلها وبعدها."""
    from datetime import datetime, timezone

    pts = sorted((datetime.fromisoformat(x["time"]), x.get("id") or 0, x.get("account", "")) for x in (c.items or []) if x.get("time"))
    if not pts:
        return []
    span = (pts[-1][0] - pts[0][0]).total_seconds()
    step = 300 if span <= 3600 else 900 if span <= 6 * 3600 else 3600
    t0 = pts[0][0].timestamp() // step * step
    buckets: dict[float, list] = {}
    for t, iid, acct in pts:
        k = t0 + (t.timestamp() - t0) // step * step
        buckets.setdefault(k, []).append((iid, acct))
    out = []
    k, end = t0 - step, pts[-1][0].timestamp() + step
    while k <= end and len(out) < 400:
        b = buckets.get(k, [])
        out.append({"t": datetime.fromtimestamp(k, tz=timezone.utc).isoformat(), "items": len(b), "sources": len({a for _, a in b}),
                    "ids": [i for i, _ in b]})
        k += step
    return out


@router.get("")
def list_campaigns(status: str = "", days: int = 7, q: str = "", _: User = Depends(view), db: Session = Depends(get_db)):
    days = max(1, min(days, 90))
    stmt = select(Campaign).where(Campaign.detected_at >= utcnow() - timedelta(days=days))
    if status:
        if status not in STATUS_AR:
            raise HTTPException(422, "حالة غير معروفة")
        stmt = stmt.where(Campaign.status == status)
    rows = list(db.scalars(stmt.order_by(Campaign.first_at.desc()).limit(500)))
    if q.strip():
        from marsad.text import normalize_ar

        nq = normalize_ar(q)
        rows = [c for c in rows if nq in normalize_ar(c.text) or any(nq in normalize_ar(a) for a in c.accounts or [])]
    s = core.settings(db)
    return {"campaigns": [_view(c) for c in rows], "settings": s, "limits": core.LIMITS, "note": core.NOTE,
            "statuses": STATUS_AR, "last_scan": get_setting(db, "campaigns.last_scan", None)}


@router.get("/export")
def export(request: Request, fmt: str = "xlsx", days: int = 7, status: str = "",
           user: User = Depends(require("monitor.view", "data.export")), db: Session = Depends(get_db)):
    from marsad.core import exports as ex

    if fmt not in ("xlsx", "docx", "print", "csv", "text", "json"):
        raise HTTPException(422, "صيغة غير معروفة")
    data = list_campaigns(status=status, days=days, q="", _=user, db=db)["campaigns"]
    base = str(request.base_url).rstrip("/")
    claims = {c.id: c.text for c in db.scalars(select(Claim).where(Claim.id.in_([c["claim_id"] for c in data if c["claim_id"]])))}

    def claim_cell(cid):
        if not cid:
            return ""
        t = " ".join((claims.get(cid) or "").split())
        return f"رقم {cid}: {t[:150]}" if t else f"رقم {cid}"

    rows = [{"id": c["id"], "status": c["status_ar"], "text": c["text"], "first_account": c["first_account"],
             "accounts_count": c["accounts_count"], "size": c["size"], "first_at": _dt(c["first_at"]), "span": c["span_text"],
             "similarity": f"{round(c['similarity'] * 100)}٪", "accounts": "، ".join(c["accounts"]),
             "note": c["note"] or "", "claim": claim_cell(c["claim_id"]),
             "claim_link": f"{base}/claims/{c['claim_id']}" if c["claim_id"] else ""} for c in data]
    t = ex.Table(title="الحملات المنسّقة المحتملة", rows=rows, meta={"notice": core.NOTE},
                 columns=[("id", "الرقم"), ("status", "الحالة"), ("text", "النص المشترك", "text"), ("first_account", "أول من نشر"),
                          ("accounts_count", "عدد الحسابات"), ("size", "عدد المنشورات"), ("first_at", "أول نشر"), ("span", "خلال"),
                          ("similarity", "أدنى تشابه"), ("accounts", "الحسابات", "text"),
                          ("note", "ملاحظة الصحفي", "text"), ("claim", "الشائعة", "text"), ("claim_link", "رابط الشائعة")])
    return ex.respond(t, fmt, ex.context(db), key="claims", label="تصدير", title="الحملات المنسّقة", folders=("الحملات المنسّقة",))


def _dt(iso: str | None):
    from datetime import datetime

    return datetime.fromisoformat(iso) if iso else None


@router.get("/{cid}")
def get_campaign(cid: int, _: User = Depends(view), db: Session = Depends(get_db)):
    c = db.get(Campaign, cid)
    if c is None:
        raise HTTPException(404, "غير موجود")
    return {**_view(c, full=True), "note_ar": core.NOTE}


def run_scan(db: Session) -> dict:
    r = core.scan(db)
    r["returns"] = core.scan_returns(db)
    from marsad.models import SystemSetting

    now = utcnow().isoformat(timespec="seconds")  # دون سجل التدقيق: يتكرر كل عشر دقائق
    row = db.get(SystemSetting, "campaigns.last_scan")
    if row is None:
        db.add(SystemSetting(key="campaigns.last_scan", value=now))
    else:
        row.value = now
    return r


SCAN_PERMS = {"claims.create", "sources.manage", "system.manage"}


@router.post("/scan")
def scan_now(user: User = Depends(view), db: Session = Depends(get_db)):
    if not effective_permissions(user) & SCAN_PERMS:  # الباحث يقرأ النتائج فقط؛ الفحص يكتب حملات وتنبيهات
        raise HTTPException(403, "الفحص الآن للصحفيين والمحررين. النتائج تتحدث وحدها كل عشر دقائق.")
    r = run_scan(db)
    record(db, user, "campaign.scan", "campaign", "", None, {k: r[k] for k in ("posts", "clusters", "new", "updated")})
    db.commit()
    return r


class SettingsIn(BaseModel):
    window_hours: float = Field(6, ge=1, le=72)
    min_accounts: int = Field(3, ge=2, le=50)
    similarity: float = Field(0.6, ge=0.3, le=0.95)
    lookback_hours: int = Field(48, ge=6, le=24 * 14)


@router.put("/settings")
def put_settings(body: SettingsIn, user: User = Depends(require("system.manage")), db: Session = Depends(get_db)):
    s = core.clamp(body.model_dump())
    set_setting(db, core.SETTINGS_KEY, s, user)
    db.commit()
    return s


class StatusIn(BaseModel):
    status: str
    note: str = ""


@router.put("/{cid}/status")
def set_status(cid: int, body: StatusIn, user: User = Depends(require("claims.create")), db: Session = Depends(get_db)):
    c = db.get(Campaign, cid)
    if c is None:
        raise HTTPException(404, "غير موجود")
    if body.status not in STATUS_AR:
        raise HTTPException(422, "حالة غير معروفة")
    before = {"status": c.status, "note": c.note}
    c.status, c.note, c.reviewed_by, c.updated_at = body.status, body.note.strip()[:2000], user.id, utcnow()
    record(db, user, "campaign.status", "campaign", str(c.id), before, {"status": c.status, "note": c.note})
    db.commit()
    return _view(c, full=True)


class ClaimIn(BaseModel):
    text: str = ""


@router.post("/{cid}/claim")
def to_claim(cid: int, body: ClaimIn, user: User = Depends(require("claims.create")), db: Session = Depends(get_db)):
    """يفتح شائعة من النص المشترك، ويربطه بكل مواد المجموعة (أولها «أول ظهور»)."""
    from marsad.claims.core import ClaimError, add_appearance, create_claim

    c = db.get(Campaign, cid)
    if c is None:
        raise HTTPException(404, "غير موجود")
    if c.claim_id and db.get(Claim, c.claim_id):
        return {"id": c.claim_id, "existing": True}
    first = db.get(Item, c.first_item_id) if c.first_item_id else None
    # النص المشترك نفسه (نص أول منشور)، لا عنوان الصفحة العام («خبر عاجل بشأن…»)
    from marsad.claims.core import claim_sentence

    # جملة واحدة قابلة للتحقق (العنوان أو أول جملة)، والباقي يبقى مصدرًا في المادة الأولى
    text = (body.text or "").strip() or claim_sentence(first.title if first else "", (c.text or "") or (first.text if first else ""))
    try:
        cl = create_claim(db, user, text[:4000], item=first, origin="campaign")
    except ClaimError as e:
        raise HTTPException(422, str(e)) from None
    for iid in (c.item_ids or [])[:200]:
        it = db.get(Item, iid)
        if it is not None and it.id != (first.id if first else None):
            add_appearance(db, cl, it, 1.0)
    cl.meta = {**(cl.meta or {}), "campaign_id": c.id}
    c.claim_id, c.status, c.reviewed_by, c.updated_at = cl.id, "reviewed", user.id, utcnow()
    record(db, user, "campaign.claim", "campaign", str(c.id), None, {"claim_id": cl.id})
    db.commit()
    return {"id": cl.id, "existing": False}


# ---------- عودة شائعة ----------

class ReturnIn(BaseModel):
    text: str = ""
    claim_id: int | None = None


@router.post("/rumor-return")
def rumor_return(body: ReturnIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not effective_permissions(user) & CLAIM_PERMS:
        raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
    text, exclude = body.text[:20_000], None
    if body.claim_id is not None:
        c = db.get(Claim, body.claim_id)
        if c is None:
            raise HTTPException(404, "غير موجود")
        text, exclude = c.text, c.id
    return {"matches": core.rumor_returns(db, text, exclude=exclude), "days": core.RETURN_DAYS,
            "note": "تشابه في النص لا يعني أنه الشائعة نفسها: قارن التفاصيل (التاريخ، المكان، الأرقام) قبل إعادة استعمال الحكم."}
