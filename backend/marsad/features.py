"""«الإدارة ← المزايا» (E5): يطفئ المدير ما لا تستعمله غرفة أخباره.

المطفأ يختفي من القائمة ومن المسارات، ويرفضه الخادم نفسه (لا الواجهة وحدها). لا يُحذف شيء:
البيانات تبقى في مكانها، وإعادة التشغيل تعيدها كما كانت. لا «حزم جاهزة» (قرار غيث): كل ميزة بمفتاحها.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

SETTING_KEY = "features.disabled"


@dataclass(frozen=True)
class Feature:
    key: str
    name: str
    what: str            # جملة واحدة: ما الذي يختفي
    api: tuple[str, ...] = ()        # أنماط مسارات الخادم (من أول المسار)
    ui: tuple[str, ...] = ()         # مسارات الواجهة (القائمة والروابط)
    admin: tuple[str, ...] = ()      # صفحات «الإدارة» التي تخصها
    keep: tuple[str, ...] = field(default_factory=tuple)  # مسارات تبقى رغم الإطفاء (يستعملها جزء آخر)


FEATURES: tuple[Feature, ...] = (
    Feature("investigations", "التحقيقات", "«تحقيقاتي» و«بناء القصة» و«جهات الاتصال» و«طلبات المعلومات».",
            api=(r"/api/cases(/|$)", r"/api/cases-info", r"/api/drafts", r"/api/contacts", r"/api/me/vault", r"/api/foi"),
            ui=("/cases", "/story-builder", "/contacts", "/foi")),
    Feature("training", "التدريب والصفوف", "الدروس والصفوف والتمارين والشهادات، وحسابات المتدرّبين لا ترى شيئًا.",
            api=(r"/api/classroom", r"/api/training", r"/certificate/verify"), ui=("/training", "/first-check"),
            admin=("team/training",)),
    Feature("public_pages", "الصفحات العامة", "كل صفحة تُفتح دون دخول: صفحة الحكم وبطاقته، البحث العام، البلاغات، التصحيحات المنشورة.",
            api=(r"/public/",), admin=()),
    Feature("observatory", "المرصد العام والنشرات", "خريطة الشائعات والنشرة الأسبوعية والمواسم، ونسختها العامة.",
            api=(r"/api/observatory", r"/public/bulletins"), ui=("/observatory",)),
    Feature("campaigns", "الحملات المنسّقة", "شاشة «الحملات المنسّقة» ومؤشراتها. «عودة شائعة» تبقى تعمل.",
            api=(r"/api/campaigns(/|$|\?)", r"/api/newsroom/campaigns"), ui=("/campaigns",), keep=(r"/api/campaigns/rumor-return",)),
    Feature("crisis", "حدث جارٍ", "مساحة «حدث جارٍ» وصفحتها المباشرة.", api=(r"/api/crisis",), ui=("/crisis",)),
    Feature("election", "مكتب الانتخابات", "«مكتب الانتخابات» ومواسمه ومناظراته.", api=(r"/api/election",), ui=("/election",)),
    Feature("field", "الميدان", "«التقط من الميدان» ورفع ما التُقط دون اتصال.", api=(r"/api/field",), ui=("/field",)),
    Feature("live_session", "الجلسة المباشرة", "تفريغ مؤتمر أو مقابلة مباشرة وتسجيل ادّعاءاتها.", api=(r"/api/live-sessions",),
            ui=("/live-session",)),
    Feature("prebunk", "التنبيه المسبق", "«تنبيه مسبق» قبل انتشار شائعة متوقعة.", api=(r"/api/reach/prebunks",), ui=("/prebunk",)),
    Feature("audio_sources", "البث الصوتي", "متابعة الإذاعات والبودكاست وتفريغها.", api=(r"/api/reach/audio-sources",),
            ui=("/audio-sources",)),
    Feature("ratings", "تقييم المواقع", "مؤشرات المواقع الإخبارية الداخلية (لا تُنشر أصلًا).", api=(r"/api/ratings",), ui=("/ratings",)),
    Feature("agents", "وكلاء التحقق وخطة التحقق", "«اقترح خطة تحقق» على بطاقة الشائعة و«وكلاء التحقق» في الإدارة.",
            api=(r"/api/agents", r"/api/claims/\d+/plans"), admin=("assistant/agents",)),
    Feature("partners", "المراصد الشريكة والموجز", "استقبال أحكام المراصد الشريكة وموجز أحكامكم لهم.",
            api=(r"/api/federation",), admin=("connect/partners",)),
    Feature("partner_api", "ربط برامج أخرى", "رموز الوصول وإشعارات Webhook وواجهة الشركاء البرمجية.",
            api=(r"/api/v1/", r"/api/api-access"), admin=("connect/api",)),
    Feature("mcp", "أدوات الذكاء الاصطناعي (MCP)", "سؤال المرصد من Claude أو opencode وأمثالهما.",
            api=(r"/api/mcp", r"/api/admin/mcp"), admin=("connect/mcp",)),
    Feature("desks_grants", "المكاتب والمشاريع والمنح", "تقسيم الفريق إلى مكاتب، ومشاريع الممولين ووسم الشائعات بها.",
            api=(r"/api/newsroom/desks", r"/api/newsroom/projects"), admin=("team/desks", "connect/projects")),
    Feature("coalition", "التحالف", "تبادل الأحكام مع غرف أخبار متحالفة بملف.", api=(r"/api/newsroom/coalition",),
            admin=("connect/coalition",)),
)
BY_KEY = {f.key: f for f in FEATURES}
_PATTERNS = [(f.key, re.compile("^" + p)) for f in FEATURES for p in f.api]
_KEEP = [re.compile("^" + p) for f in FEATURES for p in f.keep]
ALWAYS = ("/api/admin/features", "/api/admin/attention")


def disabled(db: Session) -> list[str]:
    from marsad.rbac.service import get_setting

    v = get_setting(db, SETTING_KEY, []) or []
    return sorted(k for k in v if k in BY_KEY)


def is_off(db: Session, key: str) -> bool:
    return key in disabled(db)


def set_enabled(db: Session, key: str, enabled: bool, actor=None) -> list[str]:
    """يشغّل ميزة أو يطفئها. لا يحذف شيئًا. يُسجَّل في سجل العمليات باسم الميزة."""
    from marsad.audit import record
    from marsad.models import SystemSetting

    if key not in BY_KEY:
        raise KeyError(key)
    off = set(disabled(db))
    before = sorted(off)
    (off.discard if enabled else off.add)(key)
    row = db.get(SystemSetting, SETTING_KEY)
    if row is None:
        db.add(SystemSetting(key=SETTING_KEY, value=sorted(off)))
    else:
        row.value = sorted(off)
    record(db, actor, "feature.enable" if enabled else "feature.disable", "feature", key,
           {"disabled": before}, {"disabled": sorted(off), "name": BY_KEY[key].name})
    return sorted(off)


def feature_for_path(path: str) -> str | None:
    """أي ميزة يخص هذا المسار (أو لا شيء). المسارات الدائمة لا تُحجب أبدًا."""
    if path.startswith(ALWAYS) or any(k.match(path) for k in _KEEP):
        return None
    for key, rx in _PATTERNS:
        if rx.match(path):
            return key
    return None


def off_message(key: str) -> str:
    return f"«{BY_KEY[key].name}» مطفأة في هذا البرنامج. يعيد المدير تشغيلها من «الإدارة ← المزايا»، وبياناتها محفوظة كما هي."


def catalog(db: Session) -> list[dict]:
    off = set(disabled(db))
    return [{"key": f.key, "name": f.name, "what": f.what, "enabled": f.key not in off, "ui": list(f.ui),
             "admin": list(f.admin)} for f in FEATURES]


class FeatureGate:
    """الخادم يرفض مسارات الميزة المطفأة (404 برسالة تقول أين تُعاد). لا يقرأ القاعدة إلا لمسار يخص ميزة."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        key = feature_for_path(scope.get("path", ""))
        if key is None:
            return await self.app(scope, receive, send)
        from starlette.concurrency import run_in_threadpool

        if not await run_in_threadpool(_off_now, key):
            return await self.app(scope, receive, send)
        import json

        public = scope.get("path", "").startswith(("/public/", "/certificate/"))
        if public:
            body = "<!doctype html><meta charset=utf-8><html dir=rtl lang=ar><title>غير متاحة</title><p>هذه الصفحة غير متاحة الآن.</p>".encode()
            ctype = b"text/html; charset=utf-8"
        else:
            body = json.dumps({"detail": off_message(key), "feature_off": key}, ensure_ascii=False).encode()
            ctype = b"application/json"
        await send({"type": "http.response.start", "status": 404,
                    "headers": [(b"content-type", ctype), (b"content-length", str(len(body)).encode()),
                                (b"x-marsad-feature-off", key.encode())]})
        await send({"type": "http.response.body", "body": body})


def _off_now(key: str) -> bool:
    from marsad.db import get_db

    gen = get_db()
    db = next(gen)
    try:
        return is_off(db, key)
    except Exception:  # noqa: BLE001 — قاعدة لم تُرحَّل بعد (أول تشغيل): لا شيء مطفأ
        return False
    finally:
        gen.close()


def access_extra(db: Session) -> dict:
    """ما يُضاف إلى «access» في /api/auth/me: المزايا المطفأة ومساراتها، فتختفي من القائمة والمسارات والإدارة."""
    try:
        off = disabled(db)
    except Exception:  # noqa: BLE001 — قاعدة لم تُرحَّل بعد: لا شيء مطفأ
        db.rollback()
        off = []
    hidden: list[str] = []
    for k in off:
        f = BY_KEY[k]
        hidden += list(f.ui) + [f"/admin/{a}" for a in f.admin]
    return {"features_off": off, "features_hidden": hidden}
