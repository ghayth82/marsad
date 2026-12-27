"""«الإدارة» الجديدة (E5): الصفحة الأولى «يحتاج انتباهك»، و«المزايا».

«يحتاج انتباهك» تقرأ فقط (لا تكتب شيئًا): عمر آخر نسخة، خطوات الإعداد الباقية، ما ينتظر الاعتماد، مقترحات القاموس،
التحديث المتاح، ومشكلات صحة النظام. كل بطاقة بصلاحيتها: المحرّر يرى ما يخصه وحده.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad import features
from marsad.api.deps import current_user
from marsad.core.arabic import count_ar
from marsad.db import get_db
from marsad.models import User
from marsad.rbac.service import effective_permissions

router = APIRouter(prefix="/api/admin", tags=["admin"])
ADMIN_ANY = {"users.manage", "system.manage", "audit.view", "api.manage", "verdicts.approve", "engines.manage"}
FEATURE_MANAGERS = {"users.manage", "system.manage"}


def _admin_any(user: User = Depends(current_user)) -> User:
    if not ADMIN_ANY & effective_permissions(user):
        raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
    return user


def _feature_manager(user: User = Depends(current_user)) -> User:
    if not FEATURE_MANAGERS & effective_permissions(user):
        raise HTTPException(403, "تشغيل المزايا وإطفاؤها للمدير وحده.")
    return user


def _age_hours(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        d = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return None
    d = d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - d).total_seconds() / 3600


def _ago_text(h: float) -> str:
    if h < 1:
        return "منذ أقل من ساعة"
    if h < 48:
        return "منذ " + count_ar(int(h), "hour", genitive=True)
    return "منذ " + count_ar(int(h // 24), "day", genitive=True)


def _backup_card(db: Session) -> dict:
    from marsad import backups

    runs = [p for p in backups.packages(db) if p.get("last_status") == "ok" and p.get("last_run_at")]
    ages = [a for a in (_age_hours(p.get("last_run_at")) for p in runs) if a is not None]
    if not ages:
        return {"key": "backup", "level": "err", "title": "النسخ الاحتياطي", "text": "لم تُؤخذ أي نسخة احتياطية بعد.",
                "to": "/admin/data/backup", "action": "انسخ الآن"}
    age = min(ages)
    level = "ok" if age <= 30 else "warn" if age <= 72 else "err"
    return {"key": "backup", "level": level, "title": "النسخ الاحتياطي", "text": f"آخر نسخة ناجحة {_ago_text(age)}.",
            "to": "/admin/data/backup", "action": "النسخ الاحتياطي"}


def _setup_card(db: Session) -> dict:
    from marsad import onboarding as ob

    r = ob.readiness(db)
    left = [s for s in r["steps"] if not s["done"]]
    missing = [c for c in r["checks"] if not c["ok"]]
    if not left and not missing:
        return {"key": "setup", "level": "ok", "title": "الإعداد الأول", "text": "الخطوات السبع والفحوص كلها جاهزة.",
                "to": "/admin/setup", "action": "الإعداد الأول"}
    return {"key": "setup", "level": "warn", "title": "الإعداد الأول",
            "text": f"خطوات الإعداد: {r['steps_done']} من {len(r['steps'])} · فحوص الجاهزية: {r['done']} من {r['total']}.",
            "to": "/admin/setup", "action": "أكمل الإعداد", "count": len(left) + len(missing)}


def _approvals_card(db: Session) -> dict | None:
    from marsad.models.claims import Verdict

    n = db.scalar(select(func.count()).select_from(Verdict).where(Verdict.status == "proposed")) or 0
    return {"key": "approvals", "level": "warn" if n else "ok", "title": "أحكام تنتظر الاعتماد",
            "text": f"تنتظر محرّرًا يعتمدها: {count_ar(n, 'verdict')}." if n else "لا شيء ينتظر.",
            "count": n, "to": "/claims/desk", "action": "مكتب الاعتماد"}


def _second_card(db: Session) -> dict | None:
    from marsad.org import sensitive

    n = len(sensitive.pending(db))
    if not n:
        return None
    return {"key": "second", "level": "warn", "title": "طلبات تنتظر موافقة ثانية", "text": f"عددها {n}: عملية حساسة لا تُنفَّذ قبل موافقة شخص ثانٍ.", "count": n,
            "to": "/admin/security/second", "action": "افتح الطلبات"}


def _glossary_card(db: Session) -> dict | None:
    from marsad.models.glossary import GlossaryTerm

    n = db.scalar(select(func.count()).select_from(GlossaryTerm).where(GlossaryTerm.status == "proposed")) or 0
    if not n:
        return None
    return {"key": "glossary", "level": "warn", "title": "مقترحات قاموس الترجمة", "text": f"اقترحها الصحفيون وتنتظر الاعتماد: {count_ar(n, ('مصطلح', 'مصطلحان', 'مصطلحات', 'مصطلحًا', False))}.",
            "count": n, "to": "/admin/assistant/glossary", "action": "راجع المقترحات"}


def _update_card(db: Session) -> dict | None:
    from marsad.ops import updates

    st = updates.status(db)
    ch = st["channel"]
    if ch.get("available"):
        v = (ch.get("latest") or {}).get("version", "")
        return {"key": "update", "level": "warn", "title": "تحديث متاح", "text": f"الإصدار {v} متاح، وأنت على {st['version']['version']}.",
                "to": "/admin/system/updates", "action": "التحديث"}
    if ch.get("error"):
        return {"key": "update", "level": "warn", "title": "التحديثات", "text": "تعذّر فحص قناة الإصدارات: " + str(ch["error"])[:160],
                "to": "/admin/system/updates", "action": "التحديث"}
    return None


def _health_warnings(db: Session) -> list[dict]:
    """تنبيهات «صحة النظام» نفسها، دون ما يكتب في القاعدة (سجل نمو القاعدة): هذه الصفحة تقرأ فقط."""
    import shutil

    from marsad import backups, health
    from marsad.config import get_settings
    from marsad.core.paths import ensure_storage
    from marsad.models import SystemSetting
    from marsad.tasks import HEARTBEAT_KEY

    hb = db.get(SystemSetting, HEARTBEAT_KEY)
    age = _age_hours(hb.value if hb else None)
    p = ensure_storage()
    disks = []
    for label, where in (("مجلد البيانات", p.root), ("مجلد النسخ الاحتياطي", p.backups)):
        try:
            u = shutil.disk_usage(where)
            disks.append({"label": label, "free": u.free, "total": u.total})
        except OSError:
            disks.append({"label": label, "free": None, "total": None})
    base = {"worker_age_s": None if age is None else int(age * 3600), "mode": get_settings().mode, "memory": health.memory(),
            "queues": health.queues(db), "stuck": health.stuck(db), "backups": backups.health(db), "disks": disks}
    out = health.warnings(base)
    try:
        from marsad.deskx import abuse

        out += abuse.health(db).get("warnings", [])
    except Exception:  # noqa: BLE001 — تنبيه إضافي
        db.rollback()
    return out


def _health_card(db: Session) -> dict:
    try:
        w = _health_warnings(db)
    except Exception:  # noqa: BLE001 — صفحة ملخّص: لا تفشل كلها لأن فحصًا واحدًا تعذّر
        db.rollback()
        return {"key": "health", "level": "warn", "title": "صحة النظام", "text": "تعذّر فحص صحة النظام الآن.",
                "to": "/admin/system/health", "action": "صحة النظام"}
    if not w:
        return {"key": "health", "level": "ok", "title": "صحة النظام", "text": "لا مشكلات.", "to": "/admin/system/health",
                "action": "صحة النظام"}
    worst = "err" if any(x.get("level") == "err" for x in w) else "warn"
    return {"key": "health", "level": worst, "title": "صحة النظام", "text": w[0]["text"], "count": len(w),
            "more": [x["text"] for x in w[1:4]], "to": "/admin/system/health", "action": "افتح صحة النظام"}


def _newsroom_cards(db: Session) -> list[dict]:
    """تنبيهات «غرفة الأخبار» القديمة (شائعات حساب موقوف، فجوة المناوبة، أهداف لم تتحقق) انتقلت إلى هنا."""
    out: list[dict] = []
    try:
        from marsad.newsroom import offboard, sample, shifts

        n = len(offboard.orphaned(db))
        if n:
            out.append({"key": "orphaned", "level": "warn", "title": "شائعات مُسندة لحساب موقوف", "text": f"عددها {n}. انقلها إلى زميل.",
                        "count": n, "to": "/tools/workflow", "action": "لوحة سير العمل"})
        gap = shifts.coverage_gap(db)
        if gap:
            out.append({"key": "shift_gap", "level": "warn", "title": "فجوة في المناوبة", "text": gap["text"],
                        "to": "/admin/team/shifts", "action": "جدول المناوبة"})
        if sample.state(db).get("active"):
            out.append({"key": "sample", "level": "warn", "title": "المساحة التجريبية محمّلة", "text": "لا شيء فيها حقيقي. أزلها قبل العمل الحقيقي.",
                        "to": "/admin/data/sample", "action": "البيانات التجريبية"})
    except Exception:  # noqa: BLE001 — تنبيه إضافي: لا تفشل الصفحة لأجله
        db.rollback()
    try:
        from marsad.newsroom.impact import missed_twice

        missed = missed_twice(db)
        if missed:
            out.append({"key": "targets", "level": "warn", "title": "أهداف لم تتحقق شهرين متتاليين", "text": "، ".join(missed),
                        "to": "/admin/public/impact", "action": "الأثر والأهداف"})
    except Exception:  # noqa: BLE001 — تنبيه إضافي: لا تفشل الصفحة لأجله
        db.rollback()
    return out


@router.get("/attention")
def attention(user: User = Depends(_admin_any), db: Session = Depends(get_db)):
    perms = effective_permissions(user)
    admin = bool({"users.manage", "system.manage"} & perms)
    cards: list[dict] = []

    def add(fn, *a):
        try:
            c = fn(*a)
        except Exception:  # noqa: BLE001 — بطاقة واحدة لا تُسقط الصفحة
            db.rollback()
            return
        if c:
            cards.append(c)

    if admin:
        add(_setup_card, db)
    if "system.manage" in perms:
        add(_backup_card, db)
        add(_health_card, db)
        add(_update_card, db)
    if "verdicts.approve" in perms:
        add(_approvals_card, db)
    if {"users.manage", "system.manage", "verdicts.approve"} & perms:
        add(_second_card, db)
    if {"system.manage", "verdicts.approve"} & perms:
        add(_glossary_card, db)
    if admin:
        for c in _newsroom_cards(db):
            cards.append(c)
    order = {"err": 0, "warn": 1, "ok": 2}
    cards.sort(key=lambda c: order.get(c["level"], 3))
    off = features.disabled(db)
    return {"cards": cards, "features_off": [{"key": k, "name": features.BY_KEY[k].name} for k in off],
            "can_features": admin}


@router.get("/features")
def list_features(_: User = Depends(_admin_any), db: Session = Depends(get_db)):
    return {"features": features.catalog(db)}


class FeatureIn(BaseModel):
    enabled: bool


@router.put("/features/{key}")
def put_feature(key: str, body: FeatureIn, user: User = Depends(_feature_manager), db: Session = Depends(get_db)):
    if key not in features.BY_KEY:
        raise HTTPException(404, "لا توجد ميزة بهذا الاسم")
    off = features.set_enabled(db, key, body.enabled, user)
    db.commit()
    f = features.BY_KEY[key]
    return {"key": key, "enabled": body.enabled, "disabled": off,
            "message": (f"عادت «{f.name}» كما كانت، ببياناتها." if body.enabled
                        else f"أُطفئت «{f.name}». اختفت من القائمة، وبياناتها محفوظة؛ تعيدها من هنا متى شئت.")}
