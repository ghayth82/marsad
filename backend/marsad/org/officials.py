"""سجل الجهات الرسمية الموثّقة (r2 I2، I3).

«مصدر أولي: الجهة نفسها» قوة كبيرة في البطاقة، فلا يكفي أن يختار من أضاف المصدر نوع «جهة رسمية»:
- حين يصير نوع جهة «رسمية» أو «مؤسسة» من الواجهة، يُفحص موقعها: هل يشبه موقعًا معروفًا وليس هو (تقليد)؟
  وهل ينتهي بنطاق حكومي (gov.jo، mil.jo، gov…) أو هو من المواقع الرسمية المعروفة؟
- الشبيه يُرفض حتى يؤكد المستخدم أنه يعرف ذلك، ويُحفظ حينها «بانتظار التوثيق».
- ما لا يمر بفحص النطاق، أو أضافه من لا يملك صلاحية الاعتماد، يُحفظ «بانتظار التوثيق»: يُرصد كالمعتاد، لكنه
  لا يُعدّ مصدرًا أوليًا ولا موقعًا موثّقًا حتى يوثّقه محرّر («وثّق الجهة»)، ويُسجَّل ذلك في سجل العمليات.
- الجهات الرسمية التي أضيفت قبل هذا (أو من القوائم المضمّنة) تبقى كما هي.
- نوع «نراقبه (مشبوه)» للمواقع التي نتابعها لأنها مشبوهة: لا تدخل المواقع المعروفة ولا الرسمية ولا مقارنات التقييم.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow

PENDING_KEY = "officials.pending"
OFFICIAL_KINDS = ("official", "institution")
SUSPECT = "suspect"
GOV_SUFFIXES = (".gov.jo", ".mil.jo", ".edu.jo", ".gov", ".gov.ps", ".gov.lb", ".gov.sa", ".gov.eg", ".gov.iq", ".int", ".un.org")


class OfficialError(Exception):
    def __init__(self, msg: str, lookalikes: list | None = None):
        super().__init__(msg)
        self.lookalikes = lookalikes or []


def _get(db: Session) -> dict:
    from marsad.rbac.service import get_setting

    return dict(get_setting(db, PENDING_KEY, {}) or {})


def pending_ids(db: Session | None) -> set[int]:
    if db is None:
        return set()
    return {int(k) for k in _get(db)}


def domain_of(website: str) -> str:
    from marsad.deskx.links import host_of, registrable

    w = (website or "").strip()
    if not w:
        return ""
    h = host_of(w if "://" in w else "https://" + w).removeprefix("www.")
    return registrable(h) if h else ""


def domain_check(db: Session, website: str) -> dict:
    """{"ok": هل النطاق حكومي أو معروف، "lookalikes": [...], "why": ...}."""
    from marsad.deskx import links

    w = (website or "").strip()
    if not w:
        return {"ok": True, "lookalikes": [], "why": "بلا موقع (صفحات على المنصات): يوثّقها محرّر"}
    h = links.host_of(w if "://" in w else "https://" + w).removeprefix("www.")
    dom = links.registrable(h) if h else ""
    known = list(links.KNOWN)
    look = links.lookalikes(h, known) if h else []
    ok = bool(h) and (h.endswith(GOV_SUFFIXES) or dom in known or any(h == k or h.endswith("." + k) for k in known)) and not look
    why = "" if ok else ("يشبه موقعًا معروفًا وليس هو" if look else "موقعها لا ينتهي بنطاق حكومي (مثل gov.jo) وليس من المواقع الرسمية المعروفة")
    return {"ok": ok, "lookalikes": look, "why": why, "domain": dom}


def on_set(db: Session, actor, outlet, before_kind: str | None, confirm_lookalike: bool = False) -> dict | None:
    """يُستدعى بعد إنشاء جهة أو تغيير نوعها أو موقعها من الواجهة. يُرجع حالة التوثيق أو None إن لم تكن رسمية."""
    from marsad.rbac.service import effective_permissions

    reg = _get(db)
    key = str(outlet.id)
    if outlet.kind not in OFFICIAL_KINDS:
        if key in reg:
            reg.pop(key)
            _save(db, reg)
        return None
    chk = domain_check(db, outlet.website)
    if chk["lookalikes"] and not confirm_lookalike:
        raise OfficialError("موقع هذه الجهة " + "؛ ".join(x["why"] for x in chk["lookalikes"][:2])
                            + ". إن كنت تعرف ذلك وتريد رصده، أكّد الإضافة (تُحفظ «بانتظار التوثيق»)، أو اختر نوع «نراقبه (مشبوه)».",
                            chk["lookalikes"])
    editor = actor is not None and "verdicts.approve" in effective_permissions(actor)
    already = before_kind in OFFICIAL_KINDS and key not in reg
    if chk["ok"] and (editor or already):
        if key in reg:
            reg.pop(key)
            _save(db, reg)
        return {"verified": True}
    reg[key] = {"at": utcnow().isoformat(timespec="seconds"), "by": getattr(actor, "id", None),
                "why": chk["why"] or "أضافها من لا يملك صلاحية الاعتماد", "lookalikes": chk["lookalikes"][:3]}
    _save(db, reg)
    record(db, actor, "official.pending", "outlet", key, None, {"why": reg[key]["why"]})
    return {"verified": False, "why": reg[key]["why"], "lookalikes": chk["lookalikes"][:3]}


def verify(db: Session, actor, outlet) -> dict:
    reg = _get(db)
    key = str(outlet.id)
    if outlet.kind not in OFFICIAL_KINDS:
        raise OfficialError("هذه الجهة ليست رسمية ولا مؤسسة")
    was = reg.pop(key, None)
    _save(db, reg)
    record(db, actor, "official.verify", "outlet", key, {"pending": was}, {"verified": True, "website": outlet.website})
    from marsad.org import sensitive

    sensitive.alert(db, actor, "official.verify", f"وثّق «{outlet.name}» جهة رسمية (مصدر أولي){' — ' + was['why'] if was else ''}")
    return {"verified": True}


def status(db: Session, outlet) -> dict | None:
    if outlet.kind not in OFFICIAL_KINDS:
        return None
    p = _get(db).get(str(outlet.id))
    return {"verified": p is None, **({"why": p.get("why", ""), "lookalikes": p.get("lookalikes", [])} if p else {})}


def is_verified(db: Session | None, outlet) -> bool:
    """جهة رسمية أو مؤسسة موثّقة (مصدر أولي)."""
    if outlet is None or outlet.kind not in OFFICIAL_KINDS:
        return False
    return outlet.id not in pending_ids(db)


def _save(db: Session, reg: dict) -> None:
    from marsad.audit import quiet_setting

    quiet_setting(db, PENDING_KEY, reg)


def lookalike_warning(db: Session, website: str) -> list[dict]:
    """للإضافة اليدوية والاكتشاف واستيراد القوائم: هل يشبه الموقع موقعًا رسميًا أو معروفًا وليس هو؟"""
    from marsad.deskx import links

    w = (website or "").strip()
    if not w:
        return []
    h = links.host_of(w if "://" in w else "https://" + w).removeprefix("www.")
    return links.lookalikes(h, list(links.KNOWN)) if h else []


def official_url(db: Session, url: str) -> bool:
    """رابط من موقع جهة رسمية موثّقة في البرنامج، أو من نطاق حكومي أو رسمي معروف (لا شبيه)."""
    from sqlalchemy import select

    from marsad.deskx import links
    from marsad.models.monitoring import Outlet

    h = links.host_of(url if "://" in url else "https://" + url).removeprefix("www.")
    if not h:
        return False
    if links.lookalikes(h, list(links.KNOWN)):
        return False
    gov_known = [k for k in links.KNOWN if k.endswith(GOV_SUFFIXES) or k in ("jordan.jo", "royalcourt.jo", "iec.jo", "rhc.jo")]
    if h.endswith(GOV_SUFFIXES) or any(h == k or h.endswith("." + k) for k in gov_known):
        return True
    pend = pending_ids(db)
    for oid, site in db.execute(select(Outlet.id, Outlet.website).where(Outlet.kind.in_(OFFICIAL_KINDS), Outlet.website != "")):
        if oid in pend:
            continue
        d = domain_of(site)
        if d and (h == d or h.endswith("." + d)):
            return True
    return False
