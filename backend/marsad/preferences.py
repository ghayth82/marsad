"""تفضيلات المستخدم: الافتراضي ← قالب أعلى أدواره ← ما اختاره هو.

تُحفظ في قاعدة البيانات، فتتبع المستخدم إلى أي جهاز.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.models import RoleTemplate, User, UserPreference
from marsad.rbac.service import active_roles

DASHBOARD_CARDS = ["rising_stories", "new_rumors", "alerts", "sources_status", "daily_brief",
                   "my_cases", "pending_approvals", "engine_costs", "training", "my_tasks"]


class AlertPrefs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channels: list[Literal["telegram", "email", "in_app"]] = ["in_app"]
    urgent_only: bool = False
    quiet_hours: tuple[int, int] | None = None  # (من، إلى) بالساعة


class Appearance(BaseModel):
    """مظهر الواجهة لكل مستخدم: الخط والقراءة والألوان والكثافة."""
    model_config = ConfigDict(extra="forbid")
    font: Literal["noto", "naskh", "plex", "readex"] = "noto"
    leading: Literal["normal", "comfy", "wide"] = "comfy"
    read_scale: float = Field(1.0, ge=0.8, le=1.8)  # حجم نص الخبر وحده في القارئ
    read_width: Literal["narrow", "medium", "full"] = "medium"
    accent: Literal["teal", "blue", "indigo", "purple", "graphite"] = "teal"
    contrast: bool = False
    density: Literal["comfortable", "compact"] = "comfortable"
    hints: bool = True  # تلميحات الواجهة: تُخفى وتُظهر متى شاء المستخدم
    easy: bool = False  # «العربية الميسّرة»: تلميحات أقصر، وتُخفى كل كتل «تفاصيل فنية» في البرنامج كله
    big: bool = False  # «واجهة كبيرة وبسيطة»: أزرار 48 بكسل، وتُطوى اللوحات الثانوية (يرافقه خط أكبر وتباين عالٍ)
    blur_graphic: bool = True  # «اعرض الصور القاسية مموّهة دائمًا»: ما عُلّم «محتوى قاسٍ» يُموَّه ويُكتم حتى يُضغط (K5 N16)
    break_minutes: int = Field(0, ge=0, le=240)  # تذكير خاص «خذ استراحة» بعد دقائق مع محتوى قاسٍ (0 = متوقف)


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pattern: Literal["a", "b", "c"] = "c"  # أ: غرفة الأخبار الليلية، ب: تحريري فاتح، ج: مساحة التحقيق
    theme: Literal["light", "dark", "system"] = "system"
    language: Literal["ar", "en"] = "ar"
    font_scale: float = Field(1.0, ge=0.8, le=1.6)
    appearance: Appearance = Field(default_factory=Appearance)
    tour_done: bool = False  # الجولة التعريفية عُرضت أو تُخطّيت
    first_item_read: bool = False  # فتح المستخدم أول خبر في القارئ («ابدأ من هنا»)
    first_check_done: bool = False  # أكمل «أول تحقق في 5 دقائق» (التجربة الموجّهة للطالب)
    guided: bool = False  # «أفضّل الخطوات المرقّمة»: بطاقات الرئيسية تفتح «وضع المهمة»
    notes_read: list[int] = Field(default_factory=list)  # التنبيهات العامة التي قرأها (marsad.notifications)
    dashboard: list[str] = Field(default_factory=lambda: ["my_tasks", "rising_stories", "new_rumors", "alerts",
                                                          "sources_status", "daily_brief"])
    view_as_role: str | None = None  # «عرض الواجهة كـ» دور واحد لمن يحمل أكثر من دور
    follows: dict[str, list[str]] = Field(default_factory=lambda: {"sources": [], "topics": [], "entities": []})
    saved_filters: list[dict] = Field(default_factory=list)
    engines: dict[str, str] = Field(default_factory=dict)  # المهمة ← المحرك المفضّل
    alerts: AlertPrefs = Field(default_factory=AlertPrefs)


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _drop_retired(data: dict) -> dict:
    """يحذف مفاتيح أُلغيت (العرض المبسّط) من تفضيلات محفوظة قديمًا، حتى لا تُرفض."""
    ap = (data or {}).get("appearance")
    if isinstance(ap, dict) and "mode" in ap:
        data = {**data, "appearance": {k: v for k, v in ap.items() if k != "mode"}}
    return data


def validate(data: dict) -> dict:
    data = _drop_retired(data)
    prefs = Preferences.model_validate(data)
    unknown = [c for c in prefs.dashboard if c not in DASHBOARD_CARDS]
    if unknown:
        raise ValueError(f"بطاقات غير معروفة: {', '.join(unknown)}")
    return prefs.model_dump(mode="json")


def role_template(db: Session, user: User) -> dict:
    for role in active_roles(user):
        tpl = db.get(RoleTemplate, role.id)
        if tpl and tpl.data:
            return tpl.data
    return {}


def effective_preferences(db: Session, user: User) -> dict:
    base = Preferences().model_dump(mode="json")
    from marsad.onboarding import default_pattern

    base["pattern"] = default_pattern(db)  # نمط الواجهة الافتراضي يختاره المدير؛ اختيار المستخدم يغلبه
    own = db.get(UserPreference, user.id)
    merged = _merge(_merge(base, role_template(db, user)), own.data if own else {})
    if merged.get("view_as_role") and merged["view_as_role"] not in {r.key for r in active_roles(user)}:
        merged["view_as_role"] = None  # الدور سُحب أو انتهى
    return validate(merged)


_locks: dict[int, threading.Lock] = {}
_locks_guard = threading.Lock()


@contextmanager
def user_lock(db: Session, user_id: int):
    """حفظ تفضيلات المستخدم الواحد واحدًا بعد الآخر. بدونه، تغييران خلال لحظة يقرأ كلاهما التفضيلات قبل حفظ
    الآخر، فيمحو الثاني الأول. يُمسك حتى الإيداع، ويبدأ القراءة من جديد (SQLite يثبّت لقطة من أول قراءة في الطلب)."""
    with _locks_guard:
        lock = _locks.setdefault(user_id, threading.Lock())
    db.rollback()  # لا ننتظر الدور ونحن نمسك قراءة مفتوحة: في SQLite تمنع حفظ صاحب الدور فيتعطل الاثنان
    with lock:
        db.rollback()
        yield


def update_preferences(db: Session, user: User, changes: dict) -> dict:
    own = db.get(UserPreference, user.id, with_for_update=True)  # PostgreSQL: يقفل الصف إن تعددت العمليات
    current = own.data if own else {}
    candidate = _drop_retired(_merge(current, changes))
    validate(_merge(Preferences().model_dump(mode="json"), candidate))  # يرفض القيم الخاطئة
    if own is None:
        db.add(UserPreference(user_id=user.id, data=candidate))
    else:
        own.data = candidate
    db.flush()
    return effective_preferences(db, user)


def reset_preferences(db: Session, user: User) -> dict:
    own = db.get(UserPreference, user.id)
    if own:
        db.delete(own)
        db.flush()
    return effective_preferences(db, user)


def set_role_template(db: Session, actor: User, role_id: int, data: dict) -> dict:
    validate(_merge(Preferences().model_dump(mode="json"), data))
    tpl = db.get(RoleTemplate, role_id)
    before = tpl.data if tpl else None
    if tpl is None:
        db.add(RoleTemplate(role_id=role_id, data=data))
    else:
        tpl.data = data
    record(db, actor, "role.template", "role", str(role_id), before, data)
    db.flush()
    return data
