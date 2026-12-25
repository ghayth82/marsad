"""بطاقة النتيجة: «رمز التحقق» ضد البطاقات المزوّرة، شعار الجهة (يرفعه المدير)، صورة معاينة المشاركة 1200×630،
النص البديل لكل بطاقة، و«أثر هذا الحكم» على بطاقة الشائعة.
"""

from __future__ import annotations

import hashlib
import secrets

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.models.reach import CardCode
from marsad.reach import core

ALPHA = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # دون 0/O و1/I/L
ALT_MAX = 1000  # حد إكس للنص البديل
LOGO_KEY = "reach.logo"
LOGO_MAX = 512 * 1024
CARD_MAX = 1024 * 1024
SIZES = ("square", "story", "feed", "wide")


class CardError(ValueError):
    pass


def new_code(db: Session) -> str:
    while True:
        raw = "".join(secrets.choice(ALPHA) for _ in range(6))
        code = f"{raw[:3]}-{raw[3:]}"
        if not db.scalar(select(CardCode.id).where(CardCode.code == code)):
            return code


def issue(db: Session, user, c, size: str = "square") -> CardCode:
    from marsad.deskx import public as dpub

    v = dpub.approved(c)
    if v is None:
        raise CardError("رمز التحقق لبطاقات الأحكام المعتمدة فقط.")
    # البطاقة نفسها (الحكم نفسه والمقاس نفسه) تحمل الرمز نفسه، فلا تتضاعف الرموز مع كل تنزيل
    k = db.scalar(select(CardCode).where(CardCode.claim_id == c.id, CardCode.verdict_id == v.id, CardCode.size == (size if size in SIZES else "square")))
    if k is not None:
        return k
    k = CardCode(code=new_code(db), claim_id=c.id, verdict_id=v.id, size=size if size in SIZES else "square", created_by=user.id)
    db.add(k)
    db.flush()
    record(db, user, "card.code", "claim", str(c.id), None, {"code": k.code, "size": k.size})
    return k


def alt_text(db: Session, c) -> str:
    """«بطاقة تحقق من {الجهة}: الحكم {…}. {الحقيقة}. يُتداول: {…}. {التصحيح}» — 1000 حرف على الأكثر."""
    from marsad.observatory import public_out

    b = public_out.build(db, c)
    parts = [f"بطاقة تحقق من {b['org']}: الحكم «{b['label_full'] or b['label']}».", b["truth"], f"يُتداول: «{b['claim_short']}».", b["correction"]]
    if b.get("grade_plain"):
        parts.insert(2, f"قوة الأدلة: {b['grade_plain']}.")
    t = " ".join(x.strip() for x in parts if x and x.strip())
    return public_out.cut(t, ALT_MAX)


# ---------- الشعار ----------

def _sniff_png_jpg(raw: bytes) -> str | None:
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if raw[:3] == b"\xff\xd8\xff":
        return ".jpg"
    return None


def save_logo(db: Session, user, raw: bytes) -> dict:
    """شعار الجهة نفسها فقط (يُرسم في زاوية ثابتة). ممنوع شعار جامعة أو معهد: المدير مسؤول عمّا يرفع."""
    from marsad.core import naming
    from marsad.rbac.service import set_setting

    if not raw or len(raw) > LOGO_MAX:
        raise CardError("الشعار صورة PNG أو JPG حتى 512 كيلوبايت.")
    ext = _sniff_png_jpg(raw)
    if not ext:
        raise CardError("الشعار صورة PNG أو JPG فقط.")
    try:
        from io import BytesIO

        from PIL import Image

        im = Image.open(BytesIO(raw))
        im.verify()
    except Exception as e:  # noqa: BLE001 — صورة تالفة
        raise CardError("تعذّر قراءة صورة الشعار.") from e
    sha = hashlib.sha256(raw).hexdigest()
    rel = naming.save("archive", "الشعار", name=naming.file_name("شعار", "شعار الجهة", sha, None, ext), raw=raw)
    set_setting(db, LOGO_KEY, {"rel": rel, "sha": sha[:16]}, user)
    record(db, user, "card.logo", "setting", LOGO_KEY, None, {"sha": sha[:16]})
    return {"has_logo": True, "sha": sha[:16]}


def remove_logo(db: Session, user) -> None:
    from marsad.rbac.service import set_setting

    set_setting(db, LOGO_KEY, {}, user)
    record(db, user, "card.logo_removed", "setting", LOGO_KEY)


def logo_bytes(db: Session) -> tuple[bytes, str] | None:
    from marsad.core.paths import ensure_storage
    from marsad.rbac.service import get_setting

    s = get_setting(db, LOGO_KEY, {}) or {}
    if not s.get("rel"):
        return None
    try:
        from marsad.core.paths import data_file

        p = data_file(s["rel"])
    except (ImportError, AttributeError, TypeError):
        p = ensure_storage().root / s["rel"]
    if not p.exists():
        return None
    raw = p.read_bytes()
    return raw, "image/png" if raw[:4] == b"\x89PNG" else "image/jpeg"


# ---------- صورة المعاينة 1200×630 ----------

def save_og_card(db: Session, user, c, raw: bytes) -> dict:
    """ترسمها الواجهة (المقاس الثالث) حين يُنشر الحكم أو يُصحَّح، فتظهر في معاينة الرابط على واتساب وإكس وفيسبوك."""
    from marsad.core import naming
    from marsad.deskx import public as dpub

    v = dpub.approved(c)
    if v is None:
        raise CardError("لأحكام الشائعات المعتمدة فقط.")
    if not raw or len(raw) > CARD_MAX or raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise CardError("صورة المعاينة PNG حتى 1 ميغابايت.")
    from io import BytesIO

    from PIL import Image

    try:
        with Image.open(BytesIO(raw)) as im:
            if im.size != (1200, 630):
                raise CardError("صورة المعاينة بمقاس 1200×630.")
    except CardError:
        raise
    except Exception as e:  # noqa: BLE001
        raise CardError("تعذّر قراءة الصورة.") from e
    sha = hashlib.sha256(raw).hexdigest()
    rel = naming.save("archive", "معاينة المشاركة", name=naming.file_name("بطاقة معاينة", f"شائعة {c.id}", sha, None, ".png"), raw=raw)
    c.meta = {**(c.meta or {}), "og_card": {"rel": rel, "etag": sha[:16], "verdict_id": v.id}}
    record(db, user, "card.og", "claim", str(c.id), None, {"verdict_id": v.id})
    return {"ok": True, "etag": sha[:16]}


def og_card_file(db: Session, c):
    from marsad.core.paths import ensure_storage
    from marsad.deskx import public as dpub

    oc = (c.meta or {}).get("og_card") or {}
    v = dpub.approved(c)
    if not oc.get("rel") or v is None or oc.get("verdict_id") != v.id:
        return None
    try:
        from marsad.core.paths import data_file

        p = data_file(oc["rel"])
    except (ImportError, AttributeError, TypeError):
        p = ensure_storage().root / oc["rel"]
    return (p, oc.get("etag", "")) if p.exists() else None


# ---------- أثر هذا الحكم ----------

def impact(db: Session, c) -> dict:
    """المشاهدات (دون الروبوتات)، المشاركات بالقناة، نسبة «ساعدني»، البلاغات المطابقة، وعودة الشائعة بعد النشر."""
    from marsad.models.tools import Tip

    t = core.totals(db, "verdict", c.id)
    shares = {core.CHANNELS.get(k[6:], k[6:]): n for k, n in t.items() if k.startswith("share_")}
    via = {core.CHANNELS.get(k[4:], k[4:]): n for k, n in t.items() if k.startswith("via_")}
    where = {core.WHERE.get(k[6:], k[6:]): n for k, n in t.items() if k.startswith("where_")}
    yes, no = t.get("helpful_yes", 0), t.get("helpful_no", 0)
    tips = db.scalar(select(func.count(Tip.id)).where(Tip.claim_id == c.id)) or 0
    returns = 0
    try:
        from marsad.campaigns import judged_before  # noqa: F401 — وجود الوحدة

        returns = int(((c.meta or {}).get("returns") or {}).get("count", 0) if isinstance((c.meta or {}).get("returns"), dict)
                      else len((c.meta or {}).get("returns") or []))
    except Exception:  # noqa: BLE001 — عودة الشائعة اختيارية هنا
        returns = 0
    return {"views": t.get("view", 0), "shares": shares, "via": via, "where": where, "helpful_yes": yes, "helpful_no": no,
            "helpful_ratio": round(yes / (yes + no), 2) if yes + no else None, "tips": int(tips), "returns": returns,
            "note": "أعداد مجمّعة فقط: لا نحفظ من زار ولا من ضغط، ولا نعدّ معاينات الروابط الآلية ولا زملاءك."}
