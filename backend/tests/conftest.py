"""اختبارات الخادم تعمل على SQLite افتراضيًا، وعلى PostgreSQL حين يُضبط
MARSAD_TEST_DATABASE_URL (كما في GitHub Actions)."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _no_internet(monkeypatch):
    """الاختبارات لا تصل إلى الإنترنت أبدًا: مصدر وهمي مثل «https://4.example/feed» من نوع تيليغرام
    كان يُفحص أحيانًا في GitHub (حيث الشبكة مفتوحة) فيجلب قناة حقيقية وتُسجَّل منها شائعات، فتختلف الأعداد.
    المسموح: هذا الجهاز وحده (مواقع الاختبار وقاعدة PostgreSQL وMeilisearch)."""
    import socket

    real = socket.getaddrinfo
    local = {"localhost", "127.0.0.1", "::1", "0.0.0.0", None, ""}

    def guarded(host, *a, **k):
        h = host.decode() if isinstance(host, bytes) else host
        if h in local or (isinstance(h, str) and (h.endswith(".localhost") or h.startswith("127."))):
            return real(host, *a, **k)
        raise socket.gaierror(socket.EAI_NONAME, f"no internet in tests: {h}")

    monkeypatch.setattr(socket, "getaddrinfo", guarded)
    # وسيط محلي (127.0.0.1) في متغيرات البيئة يمرّر الطلب إلى الإنترنت من حول هذا المنع: يُزال في الاختبارات
    for k in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "https_proxy", "http_proxy", "all_proxy"):
        monkeypatch.delenv(k, raising=False)


@pytest.fixture(autouse=True)
def _engine_retry_no_sleep(monkeypatch):
    """إعادة المحاولة مع المزوّدين (engines/retry) لا تنام في الاختبارات، والجهاز «متصل» دون فحص شبكة حقيقي."""
    monkeypatch.setattr("marsad.engines.service.SLEEP", lambda s: None)
    monkeypatch.setattr("marsad.engines.service._device_online", lambda: True)


@pytest.fixture(autouse=True)
def _private_fetch(monkeypatch):
    """مواقع الاختبار تعمل على 127.0.0.1؛ منع العناوين الداخلية يُختبر صراحةً في test_fetch_safety.py."""
    monkeypatch.setenv("MARSAD_ALLOW_PRIVATE_FETCH", "1")


@pytest.fixture(autouse=True)
def _prepublish_gate(request, monkeypatch):
    """فرض قائمة «قبل النشر» في الخادم يُختبر صراحةً (علامة prepublish_gate)؛ بقية الاختبارات تعتمد مباشرة."""
    if request.node.get_closest_marker("prepublish_gate") is None:
        monkeypatch.setattr("marsad.desk.prepublish.SERVER_GATE", False)


@pytest.fixture(autouse=True)
def _tip_guard(request, monkeypatch):
    """رمز نموذج البلاغات العام (3 ثوانٍ على الأقل بين فتح الصفحة والإرسال) يُختبر صراحةً (علامة tip_guard)؛
    بقية الاختبارات ترسل مباشرة. حالة «موجة البلاغات» تبدأ نظيفة في كل اختبار."""
    from marsad.deskx import abuse

    abuse.reset()
    if request.node.get_closest_marker("tip_guard") is None:
        monkeypatch.setattr(abuse, "check", lambda *a, **k: None)


@pytest.fixture(autouse=True)
def _totp_clock(request, monkeypatch):
    """كل رمز يُقبل مرة واحدة (auth/totp_store): كل رمز يولّده اختبار بـ TOTP.now() يأخذ خطوة زمنية جديدة،
    والخادم يرى الساعة نفسها، فلا يُرفض رمز صحيح لأنه في الثلاثين ثانية نفسها. اختبار إعادة الاستعمال صريح."""
    if request.node.get_closest_marker("real_totp_clock") is not None:
        return
    import time as _time

    import pyotp

    clock = {"t": _time.time()}

    def now(self):
        clock["t"] += 30
        return self.at(clock["t"])

    monkeypatch.setattr(pyotp.TOTP, "now", now)
    monkeypatch.setattr("marsad.auth.totp_store._clock", lambda: clock["t"])


@pytest.fixture
def app_env(tmp_path, monkeypatch):
    monkeypatch.setenv("MARSAD_HOME", str(tmp_path / "app"))
    monkeypatch.delenv("MARSAD_DATA_DIR", raising=False)
    monkeypatch.delenv("MARSAD_BACKUP_DIR", raising=False)
    url = os.environ.get("MARSAD_TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.db'}"
    monkeypatch.setenv("MARSAD_DATABASE_URL", url)
    from marsad.auth import throttle
    from marsad.config import get_settings

    get_settings.cache_clear()
    from marsad.analytics import cache as stats_cache

    stats_cache.clear()  # نتائج الإحصاءات المحفوظة في الذاكرة لا تنتقل من اختبار إلى آخر
    throttle.reset()  # إبطاء الدخول في ذاكرة الخادم: كل اختبار يبدأ بلا محاولات سابقة
    if url.startswith("postgresql"):
        from sqlalchemy import create_engine, text

        eng = create_engine(url)
        with eng.begin() as conn:  # قاعدة نظيفة تمامًا، بما فيها جدول إصدار الترحيلات
            # جلسة تركها اختبار فشل قبل أن يغلقها («idle in transaction») تحجب الحذف إلى الأبد فيعلق CI كله: تُنهى أولًا
            conn.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                              "WHERE datname = current_database() AND pid <> pg_backend_pid()"))
            conn.execute(text("SET lock_timeout = '60s'"))
            conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        eng.dispose()
    yield
    get_settings.cache_clear()


class Client(TestClient):
    """عميل يضيف ترويسة الواجهة تلقائيًا (حماية CSRF)."""

    def request(self, method, url, **kw):
        headers = dict(kw.pop("headers", None) or {})
        headers.setdefault("X-Marsad", "1")
        return super().request(method, url, headers=headers, **kw)


@pytest.fixture
def make_client(app_env):
    from marsad.main import create_app

    app = create_app()
    clients = []

    def _make():
        c = Client(app)
        c.__enter__()
        clients.append(c)
        return c

    yield _make
    for c in clients:
        c.__exit__(None, None, None)


ADMIN = {"email": "ghayth@example.com", "full_name": "غيث", "password": "correct-horse-1"}


@pytest.fixture
def admin(make_client):
    c = make_client()
    r = c.post("/api/setup", json=ADMIN)
    assert r.status_code == 200, r.text
    return c


def invite_user(admin_client, make_client, email, roles, password="user-password-1"):
    r = admin_client.post("/api/admin/users", json={"email": email, "full_name": email.split("@")[0],
                                                    "roles": [{"key": k} for k in roles]})
    assert r.status_code == 200, r.text
    c = make_client()
    r2 = c.post("/api/invite/accept", json={"token": r.json()["invite_token"], "password": password})
    assert r2.status_code == 200, r2.text
    return c, r.json()["user"]["id"]
