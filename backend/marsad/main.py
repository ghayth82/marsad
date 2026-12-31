"""نقطة تشغيل الخادم: uvicorn marsad.main:app"""

from __future__ import annotations

import asyncio
import weakref
import logging
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

from marsad.api import admin, analysis, auth, cases, claims, engines, labs, presence, ratings, reports, social, sources, org, stats, tools
from marsad.api import visual  # أدوات التحقق البصري (المكان والوقت، لقطات الفيديو)
from marsad.core.paths import ensure_storage
from marsad.db import get_db, get_engine, init_engine, migrate
from marsad.rbac.service import seed_builtin_roles

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
MAX_REQUEST_BYTES = 650 * 1024 * 1024  # أكبر طلب: فيديو المختبر (600 ميغابايت) وهامش؛ تحقيقات: 500 ميغابايت للطلب الواحد
TOO_LARGE = "الملفات أكبر من الحد المسموح في طلب واحد. ارفعها على دفعات أصغر."
MAX_JSON_BYTES = 2 * 1024 * 1024  # طلب ليس رفع ملفات (نموذج، JSON): 2 ميغابايت تكفي أطول نص
TOO_LARGE_JSON = "الطلب أكبر من المسموح (2 ميغابايت). إن كان نصًا طويلًا فقسّمه، وإن كان ملفًا فارفعه ملفًا."


class BodyLimit:
    """يرفض الطلب الأكبر من الحد قبل قراءته كله: من Content-Length إن وُجد، وإلا بعدّ ما يصل."""

    def __init__(self, app, limit: int = MAX_REQUEST_BYTES, json_limit: int = MAX_JSON_BYTES):
        self.app, self.limit, self.json_limit = app, limit, json_limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        cl = headers.get(b"content-length", b"")
        ctype = headers.get(b"content-type", b"").split(b";")[0].strip().lower()
        # رفع الملفات وحده يصل إلى الحد الكبير؛ ما عداه (دخول، نموذج، JSON) حدّه صغير: بريد بستين ميغابايت لا يصل
        limit = self.limit if ctype in (b"multipart/form-data", b"application/octet-stream") else self.json_limit
        message = TOO_LARGE if limit == self.limit else TOO_LARGE_JSON
        if cl.isdigit() and int(cl) > limit:
            return await JSONResponse({"detail": message}, status_code=413)(scope, receive, send)
        seen = 0

        async def counted():
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > limit:
                    from fastapi import HTTPException

                    raise HTTPException(413, message)
            return msg

        return await self.app(scope, counted, send)


class RetryWhenBusy:
    """SQLite وحده (التطوير والفحص الآلي): معاملة قرأت ثم أرادت أن تكتب بعد أن كتب غيرها تفشل فورًا («database is locked»)
    دون انتظار. لذلك تمر طلبات الكتابة في SQLite واحدًا بعد واحد (القراءة تبقى متزامنة)، ويُعاد الطلب نفسه حتى ثلاث مرات
    إن اصطدم بكتابة في الخلفية (فحص مصدر)، بدل أن يرى المستخدم «البرنامج مشغول». الطلبات الكبيرة لا تُعاد.
    PostgreSQL (الجهاز والخادم) لا يمر بشيء من هذا."""

    MAX_BODY = 50 * 1024 * 1024
    _turns: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock]" = weakref.WeakKeyDictionary()
    # قراءات تكتب أول مرة تُفتح (اقتراح المكان والموضوع، مسودة «كيف تحققنا»): تُعامل معاملة الكتابة
    WRITING_READS = ("/place", "/howwe")

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not _sqlite():
            return await self.app(scope, receive, send)
        safe = scope.get("method") in SAFE_METHODS
        if safe and not scope.get("path", "").endswith(self.WRITING_READS):
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        cl = headers.get(b"content-length", b"0" if safe else b"")
        if not cl.isdigit() or int(cl) > self.MAX_BODY:
            return await self.app(scope, receive, send)
        chunks = []
        while True:
            msg = await receive()
            chunks.append(msg)
            if msg["type"] != "http.request" or not msg.get("more_body"):
                break
        # قفل لكل حلقة أحداث (الخادم حلقة واحدة؛ عملاء الفحص الآلي لكل منهم حلقته)
        loop = asyncio.get_running_loop()
        turn = RetryWhenBusy._turns.get(loop)
        if turn is None:
            turn = RetryWhenBusy._turns[loop] = asyncio.Lock()
        for attempt in range(4):
            replay = iter(list(chunks))

            async def again():
                try:
                    return next(replay)
                except StopIteration:
                    return await receive()

            state = {"busy": False, "passed": False, "held": True}

            async def relay(msg):
                # الرد يُمرَّر فور بدئه (لا يُحبس)، والدور يُترك حين يكتمل الرد: المهام الخلفية بعده لا تحجز غيرها
                if msg["type"] == "http.response.start":
                    state["busy"] = (attempt < 3 and msg["status"] == 503
                                     and any(k == b"x-marsad-busy" for k, _ in msg.get("headers", [])))
                    state["passed"] = not state["busy"]
                if msg["type"] == "http.response.body" and not msg.get("more_body") and state["held"]:
                    state["held"] = False
                    turn.release()
                if state["passed"]:
                    await send(msg)

            await turn.acquire()
            try:
                await self.app(scope, again, relay)
            finally:
                if state["held"]:
                    state["held"] = False
                    turn.release()
            if not state["busy"]:
                return
            await asyncio.sleep(0.2 * (attempt + 1))

def _sqlite() -> bool:
    from marsad.db import get_engine

    try:
        return get_engine().dialect.name == "sqlite"
    except Exception:  # noqa: BLE001
        return False


def _big_int(request: Request, exc: Exception):
    """رقم أكبر مما تحفظه قاعدة البيانات في المسار (/api/claims/99999999999999999999): لا يوجد شيء بهذا الرقم (404).
    غير ذلك (تاريخ مثل start=0001-01-01 يفيض عند التحويل، أو رقم ضخم في الاستعلام): 422 برسالة تقول ما الخطأ."""
    import re as _re

    if any(seg.isdigit() and len(seg) > 15 for seg in request.url.path.split("/")):
        return JSONResponse({"detail": "غير موجود"}, status_code=404)
    q = str(request.url.query or "")
    if _re.search(r"\d{1,4}-\d{1,2}-\d{1,2}", q) or any(w in str(exc).lower() for w in ("date", "year", "time")):
        return JSONResponse({"detail": "تاريخ خارج النطاق. اختر تاريخًا بين سنة 1900 وسنة 2100."}, status_code=422)
    return JSONResponse({"detail": "رقم خارج النطاق المقبول."}, status_code=422)


def _bootstrap() -> None:
    from marsad.tasks import ensure_queue_schema

    ensure_storage()
    from marsad.engines.procs import reap_stale; reap_stale()  # noqa: E702 — llama-server بقي من تشغيل سابق (Q5)
    migrate()
    ensure_queue_schema(get_engine())
    db = next(get_db())
    try:
        seed_builtin_roles(db)
        from marsad.quality import load_extra_dialect

        load_extra_dialect(db)  # كلمات العامية التي أضافها المدير (K3)
        from marsad.auth.setup_code import announce
        from marsad.models import User as _U

        announce(db.query(_U.id).first() is None)  # الخادم قبل الإعداد: رمز الإعداد في السجل
        from marsad.backups import ensure_daily

        ensure_daily(db)  # النسخة اليومية باقة قابلة للتعديل
        from marsad.agents.builtin import ensure_builtin

        ensure_builtin(db)  # أمثلة «وكلاء التحقق» متوقفة حتى يشغّلها المدير (O2)
        db.commit()
        _recover_interrupted(db)
        _schedule_data_upgrades(db)
        from marsad.api.cases import recover_stuck_documents

        try:
            recover_stuck_documents()
        except Exception:  # noqa: BLE001 — لا يمنع البدء
            logging.getLogger(__name__).exception("recover stuck case documents")
        from marsad import search

        search.rebuild_if_needed()
    finally:
        db.close()
    from marsad.ops import startup

    startup.ready()  # غلاف ويندوز: انتهى البدء (ops/startup)


def _recover_interrupted(db) -> None:
    """ما انقطع بإعادة التشغيل: نسخ ومهام «تعمل» إلى الأبد تصير «فشلت» بسبب واضح، وتُحذف بقاياها."""
    from marsad import backups
    from marsad.core import jobs

    try:
        backups.recover_stale(db)
        jobs.recover(db)
    except Exception:  # noqa: BLE001 — لا يمنع البدء
        db.rollback()
        logging.getLogger(__name__).exception("recover interrupted runs")


def _schedule_data_upgrades(db) -> None:
    """ترقيات بيانات تُجرى مرة واحدة بعد تحسين البرنامج (مثل إعادة استخراج الكيانات)، في الخلفية."""
    import threading

    from sqlalchemy import select

    from marsad.analysis.core import ENTITIES_REV, reprocess_if_needed
    from marsad.models.monitoring import Item
    from marsad.monitor.pubtime import PUBTIME_REV, refresh_from_archive
    from marsad.rbac.service import get_setting, set_setting
    from marsad.storage_upgrade import STORAGE_REV, pending, reorganize

    need_ent = int(get_setting(db, "entities_rev", 1) or 1) < ENTITIES_REV
    need_pub = int(get_setting(db, "pubtime_rev", 1) or 1) < PUBTIME_REV
    need_store = int(get_setting(db, "storage_rev", 1) or 1) < STORAGE_REV
    if need_store and not pending(db):  # لا ملفات بالترتيب القديم (تثبيت جديد)
        set_setting(db, "storage_rev", STORAGE_REV)
        db.commit()
        need_store = False
    if not (need_ent or need_pub or need_store):
        return
    if db.scalar(select(Item.id).limit(1)) is None:  # قاعدة بلا مواد مرصودة: لا شيء يُعاد
        set_setting(db, "entities_rev", ENTITIES_REV)
        set_setting(db, "pubtime_rev", PUBTIME_REV)
        db.commit()
        need_ent = need_pub = False
        if not need_store:
            return

    def run() -> None:
        log = logging.getLogger(__name__)
        s = next(get_db())
        try:
            if need_store:  # أولًا: ترتيب الملفات بأسمائها ومجلداتها الجديدة (ما بعده يقرأ منها)
                log.info("ترتيب الملفات المحفوظة: %s", reorganize(s))
                set_setting(s, "storage_rev", STORAGE_REV)
                s.commit()
            if need_pub:
                log.info("وقت النشر من الأرشيف: %s", refresh_from_archive(s))
                set_setting(s, "pubtime_rev", PUBTIME_REV)
                s.commit()
            if need_ent:
                reprocess_if_needed(s)
        except Exception:
            log.exception("فشلت ترقية البيانات")
        finally:
            s.close()

    threading.Thread(target=run, name="data-upgrade", daemon=True).start()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_engine()
    _bootstrap()
    worker = None
    if os.environ.get("MARSAD_EMBEDDED_WORKER") == "1":
        # نسخة الجهاز: العامل داخل عملية الخادم نفسها
        from marsad.worker import run

        worker = asyncio.create_task(run(install_signal_handlers=False))
    yield
    if worker:
        worker.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await worker


def create_app(static_dir: Path | None = None) -> FastAPI:
    # توثيق الواجهة البرمجية الداخلية مغلق إلا لمن يطلبه صراحةً (MARSAD_API_DOCS=1)؛ الواجهة العامة: /api/api-access/openapi.json
    docs = os.environ.get("MARSAD_API_DOCS") == "1"
    app = FastAPI(title="مرصد التحقق", lifespan=lifespan, docs_url="/api/docs" if docs else None,
                  openapi_url="/api/openapi.json" if docs else None, redoc_url=None)
    app.add_middleware(RetryWhenBusy)
    from marsad.features import FeatureGate; app.add_middleware(FeatureGate)  # noqa: E702 — «الإدارة ← المزايا»: الخادم يرفض الميزة المطفأة (E5)
    app.add_middleware(BodyLimit)
    from marsad.deskx.abuse import PublicBodyLimit; app.add_middleware(PublicBodyLimit)  # noqa: E702 — الصفحات العامة: 9 ميغابايت وتُحسب المحاولة (K2)
    from marsad.deskx.abuse import install_log_filter; install_log_filter()  # noqa: E702 — سجل الوصول دون عناوين ولا صفحات عامة (K2)
    from marsad.core.idempotency import Idempotency

    app.add_middleware(Idempotency)  # ضغطتان على زر واحد = طلب واحد (ترويسة Idempotency-Key من الواجهة)
    from marsad.core.security_mw import HostAllowlist, SecurityHeaders, Timing

    app.add_middleware(Timing)  # أبطأ الطلبات لصفحة «صحة النظام» (في الذاكرة)
    if os.environ.get("MARSAD_MODE") != "server":  # الخادم: Caddy يضغط؛ الجهاز والشبكة المحلية: ردود /api/ مضغوطة (Q5)
        from marsad.core.security_mw import ApiGZip; app.add_middleware(ApiGZip)  # noqa: E702
    app.add_middleware(SecurityHeaders)
    app.add_middleware(HostAllowlist)  # الأخير يعمل أولًا: اسم مضيف غريب لا يصل إلى شيء
    app.add_exception_handler(OverflowError, _big_int)

    from sqlalchemy.exc import DataError

    async def _data_error(request: Request, exc: DataError):
        low = str(getattr(exc, "orig", exc)).lower()
        if "out of range" in low or "too large" in low or "overflow" in low:
            return _big_int(request, exc)
        return JSONResponse({"detail": "قيمة غير مقبولة في الطلب."}, status_code=422)

    app.add_exception_handler(DataError, _data_error)

    from sqlalchemy.exc import StatementError

    async def _statement_error(request: Request, exc: StatementError):
        """قيمة فاضت عند تحويلها للقاعدة (تاريخ مثل 0001-01-01 بعد فرق التوقيت): 422 أو 404 لا خطأ داخلي."""
        if isinstance(getattr(exc, "orig", None), OverflowError):
            return _big_int(request, exc.orig)
        raise exc

    app.add_exception_handler(StatementError, _statement_error)

    from sqlalchemy.exc import OperationalError

    async def _busy(request: Request, exc: OperationalError):
        # SQLite: كتابة أخرى (فحص مصدر في الخلفية مثلًا) تحجز القاعدة: رسالة واضحة لا «خطأ داخلي»
        if "locked" in str(getattr(exc, "orig", exc)).lower():
            return JSONResponse({"detail": "البرنامج مشغول بحفظ بيانات أخرى الآن. أعد المحاولة بعد ثوانٍ."}, status_code=503,
                                headers={"Retry-After": "3", "X-Marsad-Busy": "1"})
        raise exc

    app.add_exception_handler(OperationalError, _busy)

    from fastapi.exception_handlers import request_validation_exception_handler
    from fastapi.exceptions import RequestValidationError

    async def _validation(request: Request, exc: RequestValidationError):
        # رسائلنا العربية في المدقّقات تصل نصًا تعرضه الواجهة كما هو؛ غيرها بالشكل المعتاد (قائمة)
        for e in exc.errors():
            msg = str(e.get("msg", "")).removeprefix("Value error, ")
            if e.get("type") == "value_error" and any("\u0600" <= ch <= "\u06ff" for ch in msg):
                return JSONResponse({"detail": msg}, status_code=422)
        return await request_validation_exception_handler(request, exc)

    app.add_exception_handler(RequestValidationError, _validation)

    @app.middleware("http")
    async def csrf_guard(request: Request, call_next):
        # كل طلب يغيّر شيئًا يجب أن يأتي من واجهتنا (ترويسة لا يرسلها نموذج من موقع آخر)
        bearer = request.url.path.startswith(("/api/v1/", "/api/share/")) and (request.headers.get("authorization") or "").lower().startswith("bearer ")
        bearer = bearer or request.url.path == "/api/mcp"  # MCP برمز Bearer وحده ولا يقرأ ملف تعريف الدخول: لا خطر CSRF
        if request.url.path.startswith("/api/") and request.method not in SAFE_METHODS \
                and request.headers.get("x-marsad") != "1" and not bearer:
            return JSONResponse({"detail": "طلب مرفوض"}, status_code=403)
        return await call_next(request)

    @app.get("/api/health")
    def health():
        from marsad.models import SystemSetting
        from marsad.tasks import HEARTBEAT_KEY

        from marsad.version import version

        db = next(get_db())
        try:
            row = db.get(SystemSetting, HEARTBEAT_KEY)
            return {"ok": True, "worker_heartbeat": row.value if row else None, "version": version()}
        finally:
            db.close()

    app.include_router(auth.router)
    app.include_router(admin.router)
    from marsad.api import reliability as reliability_api; app.include_router(reliability_api.router)  # noqa: E702 — الموثوقية (J3)
    app.include_router(engines.router)
    app.include_router(sources.router)
    app.include_router(analysis.router)
    app.include_router(claims.router)
    from marsad.api import card_ui; app.include_router(card_ui.router)  # noqa: E702 — «ما سيُنشر» قبل الاعتماد (Q3)
    app.include_router(labs.router)
    app.include_router(visual.router)
    app.include_router(ratings.router)
    app.include_router(cases.router)
    app.include_router(social.router)
    app.include_router(reports.router)
    app.include_router(presence.router)
    app.include_router(stats.router)
    app.include_router(tools.router)
    app.include_router(org.router)
    app.include_router(org.v1)
    app.include_router(org.public)
    from marsad.api import exports as exports_api; app.include_router(exports_api.router)  # noqa: E702
    from marsad.api import storage_info; app.include_router(storage_info.router)  # noqa: E702
    from marsad.api import search_all

    app.include_router(search_all.router)
    from marsad.api import intake as intake_api; app.include_router(intake_api.router)  # noqa: E702
    from marsad.api import jobs as jobs_api; app.include_router(jobs_api.router)  # noqa: E702 — مهام الاستيراد في الخلفية
    from marsad.api import classroom as classroom_api; app.include_router(classroom_api.router); app.include_router(classroom_api.public)  # noqa: E702
    from marsad.api import lesson_editor; app.include_router(lesson_editor.router)  # noqa: E702 — محرّر الدروس والمحذوفات
    from marsad.api import campaigns as campaigns_api; app.include_router(campaigns_api.router)  # noqa: E702
    from marsad.api import share as share_api; app.include_router(share_api.router); share_api.install(app)  # noqa: E702
    from marsad.api import observatory as observatory_api; app.include_router(observatory_api.router); app.include_router(observatory_api.public)  # noqa: E702
    from marsad.api import contacts as contacts_api, foi as foi_api, prepublish as prepublish_api, translate as translate_api  # noqa: E401
    for r_ in (contacts_api.router, foi_api.router, prepublish_api.router, translate_api.router): app.include_router(r_)  # noqa: E701
    from marsad.api import capabilities as cap_api; app.include_router(cap_api.router); app.include_router(cap_api.public)  # noqa: E702 — قدرات 24 ديسمبر
    from marsad.api import onboarding as onboarding_api; app.include_router(onboarding_api.router)  # noqa: E702 — الإعداد الأول والجاهزية (J4)
    from marsad.api import deskx as deskx_api; app.include_router(deskx_api.router); app.include_router(deskx_api.public)  # noqa: E702 — أدوات المكتب (J5)
    from marsad.api import privacy as privacy_api; app.include_router(privacy_api.router)  # noqa: E702 — الخصوصية (J1)
    from marsad.api import editorial as editorial_api; app.include_router(editorial_api.router)  # noqa: E702 — الملاحظات الداخلية والاعتراضات (J2)
    from marsad.api import ops as ops_api; app.include_router(ops_api.router)  # noqa: E702 — الميدان والأجهزة المتواضعة والتحديث (K4)
    from marsad.api import reach as reach_api; app.include_router(reach_api.router); app.include_router(reach_api.public); reach_api.install(app)  # noqa: E702 — الوصول والتفاعل (K6)
    from marsad.api import security as security_api; app.include_router(security_api.router)  # noqa: E702 — الأمان والموافقة الثانية والقفل السريع (K2)
    from marsad.api import newsroom as newsroom_api; app.include_router(newsroom_api.router)  # noqa: E702 — إدارة غرفة الأخبار (K5)
    from marsad.api import quality as quality_api; app.include_router(quality_api.router)  # noqa: E702 — جودة التحليل العربي (K3)
    from marsad.api import agents as agents_api; app.include_router(agents_api.router); agents_api.install(app)  # noqa: E702 — ما يُسمح للمساعد ووكلاء التحقق وخططه (O2)
    from marsad.api import mcp as mcp_api; app.include_router(mcp_api.router)  # noqa: E702 — خادم MCP للقراءة فقط (O3)
    from marsad.api import admin_home; app.include_router(admin_home.router)  # noqa: E702 — «يحتاج انتباهك» و«المزايا» (E5)
    from marsad.api import glossary as glossary_api; app.include_router(glossary_api.router)  # noqa: E702 — قاموس المصطلحات (O1)
    from marsad.api import claims_editorial; app.include_router(claims_editorial.router)  # noqa: E702 — المكررة والدمج والنفي وسجل النشر (Q2)

    if static_dir is None:
        from marsad.core.paths import app_home

        # بالترتيب: ما يمرّره المُثبِّت، ثم الواجهة بجانب الكود (التطوير والخادم)، ثم بجانب مجلد البرنامج
        candidates = [os.environ.get("MARSAD_STATIC_DIR"),
                      Path(__file__).resolve().parents[2] / "frontend" / "dist",
                      app_home() / "frontend" / "dist"]
        static_dir = next((Path(c) for c in candidates if c and Path(c).is_dir()), Path(candidates[1]))
    if static_dir.is_dir():
        from marsad.core.static import Assets

        # ملفات البناء بأسماء فيها بصمتها: «لا تتغيّر أبدًا» (تُحفظ سنة)، ومضغوطة مسبقًا (‎.gz) لمن يقبلها (K4)
        app.mount("/assets", Assets(directory=static_dir / "assets"), name="assets")

        @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)  # HEAD لفاحصي التوفر وعامل الخدمة
        def spa(path: str):
            if path == "api" or path.startswith("api/"):  # مسار واجهة برمجية غير موجود: 404 لا صفحة الواجهة
                return JSONResponse({"detail": "غير موجود"}, status_code=404)
            root = static_dir.resolve()
            f = (root / path).resolve()
            ok = path and f.is_file() and f.is_relative_to(root)
            # الصفحة نفسها تُسأل عنها كل مرة (تحمل أسماء ملفات البناء الحالي)؛ الملفات الثابتة في /assets تُحفظ سنة
            return FileResponse(f if ok else root / "index.html", headers=None if ok else {"cache-control": "no-cache"})

    return app


app = create_app()
