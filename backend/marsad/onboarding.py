"""الإعداد الأول وجاهزية غرفة الأخبار (للمدير).

سبع خطوات اختيارية بعد إنشاء حساب المدير (اسم الجهة ورابطها، نسخة على قرص آخر، حفظ عبارة المرور، زميل يعتمد أو
«أعمل وحدي»، المصادر المقترحة، بلد غرفة الأخبار، السياسة التحريرية)، ثم «فحوص الجاهزية» في صفحة «الإعداد الأول»
(«الإدارة ← الإعداد الأول») بفحوص لكل منها زر يصلحها.
لا شيء يُفعَّل وحده: كل فحص يقول ما ينقص ومكان إصلاحه، والقرار للمدير.
"""

from __future__ import annotations

import os
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

STATE_KEY = "onboarding.state"
PATTERN_KEY = "ui.default_pattern"
PATTERNS = {"a": "أ: غرفة الأخبار الليلية (داكن)", "b": "ب: تحريري فاتح", "c": "ج: مساحة التحقيق"}
ACKS = {"passphrase_saved", "solo", "wizard_done", "wizard_skipped", "policy_seen"}
WORKER_STALE_S = 15 * 60


def state(db: Session) -> dict:
    from marsad.rbac.service import get_setting

    return dict(get_setting(db, STATE_KEY, {}) or {})


def ack(db: Session, user, key: str, value: bool = True) -> dict:
    from marsad.audit import record
    from marsad.rbac.service import set_setting

    if key not in ACKS:
        raise ValueError("خطوة غير معروفة")
    st = state(db)
    before = st.get(key)
    st[key] = bool(value)
    if key == "wizard_done" and value:
        st["wizard_skipped"] = False
    set_setting(db, STATE_KEY, st)
    record(db, user, "onboarding.ack", "setting", STATE_KEY, {key: before}, {key: bool(value)})
    return st


def default_pattern(db: Session) -> str:
    from marsad.rbac.service import get_setting

    p = get_setting(db, PATTERN_KEY, "c") or "c"
    return p if p in PATTERNS else "c"


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except (ValueError, OSError):
        return False


def _same_disk(a: Path, b: Path) -> bool:
    try:
        return os.stat(a).st_dev == os.stat(b).st_dev
    except OSError:
        return True


def _backup_checks(db: Session, root: Path) -> list[dict]:
    from marsad import backups as bk
    from marsad.core.paths import expand_path, ensure_storage

    pkgs = bk.packages(db)
    default_dest = ensure_storage().backups
    off = []
    for p in pkgs:
        dest = expand_path(p["dest"]) if p.get("dest") else default_dest
        if not _inside(dest, root) and not _same_disk(dest, root):
            off.append(p["name"])
    now = datetime.now(timezone.utc)
    tested = False
    for p in pkgs:
        at = p.get("last_test_at")
        if p.get("last_test_ok") and at:
            try:
                tested = tested or now - datetime.fromisoformat(at) <= timedelta(days=30)
            except ValueError:
                pass
    st = state(db)
    daily = next((p for p in pkgs if p.get("id") == bk.DAILY_ID), None)
    seen = bool(st.get("passphrase_saved")) or bool(daily and (daily.get("passphrase_seen") or not daily.get("auto_passphrase")))
    return [
        {"key": "backup_offdisk", "ok": bool(off), "title": "نسخة احتياطية على قرص آخر",
         "detail": f"باقة «{off[0]}» تُحفظ على قرص غير قرص البيانات." if off else
                   "كل النسخ على قرص البيانات نفسه: إن تعطّل القرص ضاعت البيانات ونسخها معًا. اختر مجلدًا على قرص خارجي أو USB.",
         "fix": "/admin/data/backup", "fix_label": "اختر مكان النسخ"},
        {"key": "backup_tested", "ok": tested, "title": "اختبار استرداد خلال 30 يومًا",
         "detail": "جُرّب فتح آخر نسخة بنجاح خلال 30 يومًا." if tested else "لم تُختبر أي نسخة خلال 30 يومًا. «اختبر الاسترداد» يقرأ النسخة دون أن يغيّر شيئًا.",
         "fix": "/admin/data/backup", "fix_label": "اختبر الاسترداد"},
        {"key": "passphrase_saved", "ok": seen, "title": "عبارة مرور النسخ محفوظة خارج الجهاز",
         "detail": "اطّلعت على عبارة المرور وأكدت حفظها." if seen else
                   "النسخة اليومية مشفّرة بعبارة وضعها البرنامج. اعرضها واحفظها خارج الجهاز، وإلا فلن تُفتح النسخ على جهاز آخر بعد عطل هذا الجهاز.",
         "fix": "/admin/data/backup", "fix_label": "اعرض عبارة المرور", "ack": "passphrase_saved"},
    ]


def readiness(db: Session) -> dict:
    """فحوص «جاهزية غرفة الأخبار». كل فحص: key, ok, title, detail, fix (مسار الإصلاح)."""
    from marsad import tasks
    from marsad.auth import service as auth
    from marsad.claims import standards
    from marsad.core.branding import clean_org
    from marsad.core.paths import ensure_storage
    from marsad.models import SystemSetting, User
    from marsad.models.monitoring import Source
    from marsad.rbac.service import approvers, effective_permissions, get_setting

    p = ensure_storage()
    root = p.root
    st = state(db)
    checks: list[dict] = []

    author = get_setting(db, standards.AUTHOR_KEY, {}) or {}
    name = clean_org(author.get("name") or "") or clean_org(get_setting(db, "org.name", "") or "")
    checks.append({"key": "newsroom", "ok": bool(name), "title": "اسم غرفة الأخبار",
                   "detail": f"يظهر «{name}» على البطاقات والردود والتقارير." if name else
                             "لم يُكتب اسم الجهة، فتُوقَّع المخارج العامة باسم محايد. اكتب اسم غرفة الأخبار ورابط موقعها.",
                   "fix": "/admin/setup", "fix_label": "اكتب الاسم"})
    checks += _backup_checks(db, root)

    n_appr = len(approvers(db, "verdicts.approve"))
    solo = bool(st.get("solo"))
    checks.append({"key": "approvers", "ok": n_appr >= 2 or solo, "title": "شخصان على الأقل يعتمدان الأحكام",
                   "detail": (f"{n_appr} يملكون الاعتماد." if n_appr >= 2 else
                              "اخترت «أعمل وحدي»: تعتمد عملك بنفسك، ويُكتب «اعتماد ذاتي» على الحكم." if solo else
                              "شخص واحد يعتمد الأحكام، فيعتمد عمله بنفسه. ادعُ محرّرًا ثانيًا، أو اختر «أعمل وحدي» ليُكتب «اعتماد ذاتي» على الحكم."),
                   "fix": "/admin/team/users", "fix_label": "ادعُ محرّرًا", "ack": "solo" if n_appr < 2 else None})

    req = set(get_setting(db, auth.REQUIRE_2FA_KEY, []) or [])
    staff = [u for u in db.scalars(select(User).where(User.is_active.is_(True)))
             if {"users.manage", "system.manage", "verdicts.approve"} & effective_permissions(u)]
    missing = [u for u in staff if not u.totp_enabled]
    ok2 = not missing or {"admin", "editor"} <= req
    checks.append({"key": "two_step", "ok": ok2, "title": "التحقق بخطوتين للمدير والمحرّرين",
                   "detail": "مفعّل أو إلزامي لهم." if ok2 else f"{len(missing)} من المدير والمحرّرين دون تحقق بخطوتين.",
                   "fix": "/admin/security/login", "fix_label": "اجعله إلزاميًا"})

    page = get_setting(db, "transparency.page", {}) or {}
    filled = [k for k, v in page.items() if isinstance(v, str) and v.strip()] if isinstance(page, dict) else []
    okt = len(filled) >= 3
    checks.append({"key": "transparency", "ok": okt, "title": "صفحة الشفافية",
                   "detail": "مكتوبة." if okt else "منهجيتكم وسياسة التصحيح والتواصل لم تُكتب بعد.",
                   "fix": "/admin/public/transparency", "fix_label": "اكتب صفحة الشفافية"})

    hb = db.get(SystemSetting, tasks.HEARTBEAT_KEY)
    age = None
    if hb and hb.value:
        try:
            age = int((datetime.now(timezone.utc) - datetime.fromisoformat(hb.value)).total_seconds())
        except (ValueError, TypeError):
            age = None
    okw = age is not None and age < WORKER_STALE_S
    checks.append({"key": "worker", "ok": okw, "title": "العامل في الخلفية يعمل",
                   "detail": "يعمل: الرصد والنسخ اليومية تجري في موعدها." if okw else
                             ("لم يعمل بعد: لا تُجلب أخبار ولا تُؤخذ نسخ يومية. شغّل البرنامج كاملًا (لا الواجهة وحدها)." if age is None
                              else "توقف منذ أكثر من ربع ساعة: الرصد والنسخ اليومية متوقفة. أعد تشغيل البرنامج."),
                   "fix": "/admin/system/health", "fix_label": "صحة النظام"})

    try:
        u = shutil.disk_usage(root)
        free = u.free / u.total if u.total else 1.0
    except OSError:
        free = 1.0
    checks.append({"key": "disk", "ok": free >= 0.10, "title": "مساحة القرص أكثر من 10٪",
                   "detail": f"المتاح {round(free * 100)}٪." if free >= 0.10 else f"المتاح {round(free * 100)}٪ فقط. انقل البيانات أو أفرغ مساحة.",
                   "fix": "/admin/data/storage", "fix_label": "مكان التخزين"})

    n_src = db.scalar(select(func.count()).select_from(Source)) or 0
    checks.append({"key": "sources", "ok": n_src > 0, "title": "مصادر للرصد",
                   "detail": f"{n_src} مصدرًا." if n_src else "لا مصادر بعد، فلا يُرصد شيء. أضف القائمة المقترحة بضغطة.",
                   "fix": "/sources", "fix_label": "أضف المصادر"})

    from marsad.newsroom.impact import missed_twice

    missed = missed_twice(db)  # يظهر فقط حين لم يتحقق هدف شهرين متتاليين (K5 N12)
    if missed:
        checks.append({"key": "targets", "ok": False, "title": "الأهداف تتحقق",
                       "detail": "لم تتحقق شهرين متتاليين: " + "، ".join(missed) + ".",
                       "fix": "/admin/public/impact", "fix_label": "الأثر والأهداف"})

    done = sum(1 for c in checks if c["ok"])
    wizard_open = not st.get("wizard_done") and not st.get("wizard_skipped")
    steps = setup_steps(db, checks, st)
    return {"checks": checks, "done": done, "total": len(checks), "wizard_open": wizard_open, "state": st,
            "steps": steps, "steps_done": sum(1 for x in steps if x["done"])}


STEPS = (("newsroom", "اسم غرفة الأخبار"), ("backup", "نسخة على قرص آخر"), ("passphrase", "عبارة مرور النسخ"),
         ("approvers", "من يعتمد الأحكام"), ("sources", "المصادر المقترحة"), ("country", "بلد غرفة الأخبار"),
         ("policy", "سياستكم التحريرية (اختياري)"))


def setup_steps(db: Session, checks: list[dict], st: dict) -> list[dict]:
    """خطوات «الإعداد الأول» السبع (r1 #14): عدد واحد في الشريط والصفحة والدليل. الفحوص العشرة شيء آخر («فحوص الجاهزية»)."""
    from marsad.rbac.service import get_setting

    ok = {c["key"]: c["ok"] for c in checks}
    done = {"newsroom": ok.get("newsroom", False), "backup": ok.get("backup_offdisk", False),
            "passphrase": ok.get("passphrase_saved", False), "approvers": ok.get("approvers", False),
            "sources": ok.get("sources", False), "country": bool(get_setting(db, "newsroom.country", None)),
            "policy": bool(st.get("policy_seen"))}
    return [{"key": k, "title": t, "done": bool(done[k])} for k, t in STEPS]


def set_newsroom(db: Session, user, name: str, url: str) -> dict:
    from marsad.audit import record
    from marsad.claims import standards
    from marsad.core.branding import clean_org, is_blocked
    from marsad.rbac.service import get_setting, set_setting

    name = (name or "").strip()[:200]
    url = (url or "").strip()[:500]
    if name and is_blocked(name):
        raise ValueError("لا يُستعمل هذا الاسم على مخارج البرنامج. اكتب اسم غرفة أخباركم.")
    if url and not url.startswith(("https://", "http://")):
        raise ValueError("الرابط يبدأ بـ https://")
    old = get_setting(db, standards.AUTHOR_KEY, {}) or {}
    set_setting(db, "org.name", clean_org(name), user)
    set_setting(db, standards.AUTHOR_KEY, {**old, "name": clean_org(name), "url": url or old.get("url", "")}, user)
    record(db, user, "onboarding.newsroom", "setting", "org.name", None, {"name": bool(name), "url": bool(url)})
    return {"name": clean_org(name), "url": url}
