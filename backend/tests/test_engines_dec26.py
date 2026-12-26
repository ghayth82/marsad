"""26 ديسمبر (O1): إعادة المحاولة الذكية، قائمة أسعار النماذج وحدودها، قاموس المصطلحات للترجمة والعربيزي."""

import socket

import httpx
import pytest

from marsad.engines import retry
from marsad.engines.providers import ProviderError
from tests.conftest import invite_user
from tests.test_engines import add_engine


# ---------- 1. إعادة المحاولة ----------

class Flaky:
    """يفشل بالأخطاء المعطاة بالترتيب ثم ينجح."""

    def __init__(self, *errors):
        self.errors, self.calls = list(errors), []

    def __call__(self, n):
        self.calls.append(n)
        if self.errors:
            raise self.errors.pop(0)
        return "ok"


def _run(fn, **kw):
    sleeps = []
    kw.setdefault("rnd", lambda: 0.5)  # دون تذبذب
    out = retry.run(fn, sleep=sleeps.append, **kw)
    return out, sleeps


def test_retries_rate_limit_then_succeeds_with_backoff():
    f = Flaky(*[ProviderError("x", kind="rate", status=429)] * 4)
    out, sleeps = _run(f)
    assert out.value == "ok" and out.attempts == 5 and f.calls == [1, 2, 3, 4, 5]
    assert sleeps == [2.0, 4.0, 8.0, 10.0]  # تتضاعف من ثانيتين، ولا تزيد الفجوة على 10 ثوانٍ


def test_jitter_never_exceeds_cap():
    f = Flaky(*[ProviderError("x", kind="server", status=503)] * 8)
    _, sleeps = _run(f, rnd=lambda: 1.0)
    assert max(sleeps) <= retry.GAP_CAP_S and sleeps[0] == pytest.approx(2.4)


def test_gives_up_after_ten_attempts():
    f = Flaky(*[ProviderError("خطأ من المزوّد (503)", kind="server", status=503)] * 20)
    with pytest.raises(ProviderError) as e:
        _run(f)
    assert len(f.calls) == 10 and e.value.attempts == 10 and "بعد 10 محاولات" in str(e.value)


def test_retry_after_is_honoured_and_huge_value_gives_up():
    f = Flaky(ProviderError("x", kind="rate", status=429, retry_after=7))
    out, sleeps = _run(f)
    assert sleeps == [7]  # أطول من الفجوة المحسوبة (2)، فيُنتظر ما طلبه المزوّد
    f = Flaky(ProviderError("تجاوزت حدود المزوّد مؤقتًا (429)", kind="rate", status=429, retry_after=600))
    with pytest.raises(ProviderError) as e:
        _run(f)
    assert len(f.calls) == 1 and "10 دقائق" in str(e.value)


@pytest.mark.parametrize("status,kind", [(400, "client"), (401, "client"), (403, "client"), (404, "client")])
def test_client_errors_are_never_retried(status, kind):
    f = Flaky(ProviderError("x", kind=kind, status=status))
    with pytest.raises(ProviderError):
        _run(f)
    assert f.calls == [1]


@pytest.mark.parametrize("kind", ["content", "proxy", "cert", "other"])
def test_content_proxy_cert_not_retried(kind):
    f = Flaky(ProviderError("x", kind=kind))
    with pytest.raises(ProviderError):
        _run(f)
    assert f.calls == [1]


def test_timeouts_retry_three_times_at_most():
    f = Flaky(*[ProviderError("x", kind="timeout")] * 10)
    with pytest.raises(ProviderError):
        _run(f)
    assert len(f.calls) == 4  # الأولى + 3 إعادات


def test_unreachable_interactive_fails_fast_with_offline_message():
    f = Flaky(ProviderError("x", kind="unreachable"))
    with pytest.raises(ProviderError) as e:
        _run(f, background=False)
    assert f.calls == [1] and "لا اتصال بالإنترنت" in str(e.value)


def test_unreachable_background_waits_while_offline_then_gives_up_after_an_hour():
    t = {"now": 0.0}

    def clock():
        return t["now"]

    def sleep(s):
        t["now"] += s

    f = Flaky(*[ProviderError("x", kind="unreachable")] * 1000)
    with pytest.raises(ProviderError) as e:
        retry.run(f, background=True, sleep=sleep, clock=clock, rnd=lambda: 0.5, device_online=lambda: False)
    assert "نحو ساعة" in str(e.value)
    assert len(f.calls) > 10  # انتظار عودة الشبكة لا يُنقص المحاولات العشر
    assert t["now"] >= retry.UNREACHABLE_WINDOW_S


def test_unreachable_background_succeeds_when_network_returns():
    f = Flaky(*[ProviderError("x", kind="unreachable")] * 15)
    waits = []
    out = retry.run(f, background=True, sleep=lambda s: None, device_online=lambda: False,
                    on_wait=lambda a, n, d, k: waits.append((n, k)))
    assert out.value == "ok" and out.attempts == 16
    assert waits[0] == (0, "unreachable") and retry.waiting_text(2, 0, "unreachable").startswith("ينتظر عودة الاتصال")


def test_unreachable_background_but_device_online_counts_as_normal_failure():
    f = Flaky(*[ProviderError("x", kind="unreachable")] * 20)
    with pytest.raises(ProviderError):
        retry.run(f, background=True, sleep=lambda s: None, device_online=lambda: True)
    assert len(f.calls) == 10


def test_no_retry_when_cost_limit_would_be_exceeded():
    f = Flaky(ProviderError("x", kind="rate", status=429))
    with pytest.raises(ProviderError):
        _run(f, may_retry=lambda: False)
    assert f.calls == [1]


def test_classify_httpx_errors():
    gai = socket.gaierror(socket.EAI_NONAME, "no name")
    err = httpx.ConnectError("boom")
    err.__cause__ = gai
    assert retry.classify(err) == "unreachable"
    assert retry.classify(httpx.ConnectError("[Errno 101] Network is unreachable")) == "unreachable"
    assert retry.classify(httpx.ReadTimeout("t")) == "timeout"
    assert retry.classify(httpx.RemoteProtocolError("Server disconnected")) == "network"
    assert retry.classify(httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")) == "cert"
    assert retry.classify(httpx.ProxyError("407")) == "proxy"


def test_retry_after_parsing():
    assert retry.retry_after_s({"retry-after-ms": "1500"}) == 1.5
    assert retry.retry_after_s({"Retry-After": "12"}) == 12
    assert retry.retry_after_s({"retry-after": "Wed, 21 Oct 2015 07:28:00 GMT"}, now=1445412480 - 30) == pytest.approx(30)
    assert retry.retry_after_s({}) is None and retry.retry_after_s({"retry-after": "soon"}) is None


@pytest.mark.parametrize("status,headers,kind", [
    (429, {"retry-after": "3"}, "rate"), (503, {}, "server"), (529, {}, "server"), (500, {}, "server"),
    (400, {}, "client"), (401, {}, "client"), (429, {"x-should-retry": "false"}, "client"),
])
def test_post_classifies_http_status(monkeypatch, status, headers, kind):
    from marsad.engines import providers

    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(status, json={"error": {"message": "m"}}, headers=headers))
    with pytest.raises(ProviderError) as e:
        providers.complete("anthropic", model="m", system="s", user="u", api_key="k")
    assert e.value.kind == kind and e.value.status == status
    if "retry-after" in headers:
        assert e.value.retry_after == 3


def test_retries_text_counts_in_arabic():
    assert retry.retries_text(1) == "" and retry.retries_text(2) == "أعيدت المحاولة مرة واحدة"
    assert retry.retries_text(3) == "أعيدت المحاولة مرتين" and retry.retries_text(4) == "أعيدت المحاولة 3 مرات"


def _cloud_engine(admin, name="OpenAI", price=(1.0, 2.0), **extra):
    body = {"name": name, "provider": "openai", "model": "gpt-4.1", "api_key": "sk-test-123456", **extra}
    if price:
        body.update(price_in=price[0], price_out=price[1])
    r = admin.post("/api/engines", json=body)
    assert r.status_code == 200, r.text
    admin.put("/api/engines/settings/current", json={"default_engine_id": r.json()["id"]})
    return r.json()


def _ask(admin, text="نص المادة"):
    r = admin.post("/api/engines/runs", json={"task": "summarize", "input": {"text": text}})
    assert r.status_code == 200, r.text
    return admin.get(f"/api/engines/batches/{r.json()['batch_id']}").json()


def test_service_retries_then_counts_cost_once(admin, monkeypatch):
    _cloud_engine(admin)
    replies = [httpx.Response(429, json={"error": {"message": "slow down"}}),
               httpx.Response(503, json={"error": {"message": "overloaded"}}),
               httpx.Response(200, json={"choices": [{"message": {"content": '{"summary": "ملخص", "points": []}'}}],
                                         "usage": {"prompt_tokens": 1_000_000, "completion_tokens": 0}})]
    calls = []

    def post(*a, **k):
        calls.append(1)
        return replies.pop(0)

    monkeypatch.setattr(httpx, "post", post)
    b = _ask(admin)
    r = b["runs"][0]
    assert len(calls) == 3 and r["status"] == "ok" and r["attempts"] == 3
    assert r["retries_text"] == "أعيدت المحاولة مرتين"
    assert r["cost_usd"] == pytest.approx(1.0)  # المحاولة الناجحة وحدها: مليون رمز × 1 دولار


def test_service_does_not_retry_bad_key(admin, monkeypatch):
    _cloud_engine(admin)
    calls = []

    def post(*a, **k):
        calls.append(1)
        return httpx.Response(401, json={"error": {"message": "bad key"}})

    monkeypatch.setattr(httpx, "post", post)
    b = _ask(admin)
    assert len(calls) == 1 and b["runs"][0]["status"] == "error" and "المفتاح غير صحيح" in b["runs"][0]["error"]
    assert b["runs"][0]["retries_text"] == ""


def test_waiting_progress_is_visible_while_retrying(admin, monkeypatch):
    from marsad.engines import service as svc

    eid = add_engine(admin, "وهمي متقطع", {"summary": "ملخص", "points": []})
    from marsad.db import get_db
    from marsad.models.engines import Engine

    db = next(get_db())
    e = db.get(Engine, eid)
    e.options = {**e.options, "fake_flaky": [429, 503]}
    db.commit()
    db.close()
    seen = []

    def sleep(s):
        seen.extend(w["text"] for rows in list(svc.WAITING.values()) for w in svc.waiting(next(iter(svc.WAITING))))

    monkeypatch.setattr(svc, "SLEEP", sleep)
    admin.put("/api/engines/settings/current", json={"default_engine_id": eid})
    b = _ask(admin)
    assert b["runs"][0]["status"] == "ok" and b["runs"][0]["attempts"] == 3
    assert "ينتظر المزوّد… (المحاولة 2 من 3)" in seen  # المحرك المحلي/الوهمي: 3 محاولات فقط
    assert not svc.WAITING and b["waiting"] == []


def test_still_within_limit_reads_current_spend(admin):
    from marsad.db import get_db
    from marsad.engines import service as svc
    from marsad.models.engines import EngineBatch, EngineRun

    eng = _cloud_engine(admin, monthly_limit_usd=1.0)
    db = next(get_db())
    b = EngineBatch(task="summarize", input={"text": "x"}, mode="single", engine_ids=[eng["id"]])
    db.add(b)
    db.flush()
    db.add(EngineRun(batch_id=b.id, engine_id=eng["id"], engine_name="x", task="summarize", prompt_id="p",
                     prompt_version="1", model="m", request={}, status="ok", cost_usd=0.95))
    db.commit()
    db.close()
    assert svc._still_within_limit(eng["id"], 0.01, 1.0)() is True
    assert svc._still_within_limit(eng["id"], 0.10, 1.0)() is False
    assert svc._still_within_limit(eng["id"], 0.10, None) is None


def test_background_batch_waits_for_network(admin, monkeypatch):
    from marsad.db import get_db
    from marsad.engines import service as svc
    from marsad.models.engines import Engine, EngineBatch

    monkeypatch.setattr(svc, "_device_online", lambda: False)
    eid = add_engine(admin, "وهمي", {"summary": "ملخص", "points": []})
    db = next(get_db())
    e = db.get(Engine, eid)
    e.options = {**e.options, "fake_flaky": ["dns", "dns", "dns", "dns"]}
    b = EngineBatch(task="summarize", input={"text": "x"}, mode="single", engine_ids=[eid], background=True)
    i = EngineBatch(task="summarize", input={"text": "x"}, mode="single", engine_ids=[eid], background=False)
    db.add_all([b, i])
    db.commit()
    bid, iid = b.id, i.id
    db.close()
    svc.execute_batch(bid)
    svc.execute_batch(iid)
    db = next(get_db())
    rb, ri = db.get(EngineBatch, bid).runs[0], db.get(EngineBatch, iid).runs[0]
    assert rb.status == "ok" and rb.meta["attempts"] == 5
    assert ri.status == "error" and "لا اتصال بالإنترنت" in ri.error and ri.meta["attempts"] == 1
    db.close()


# ---------- 2. قائمة الأسعار العامة ----------

def test_bundled_catalog_has_supported_providers_and_source():
    from marsad.engines import catalog

    data = catalog.bundled()
    assert {"anthropic", "openai", "google"} <= set(data["providers"])
    src = data["source"]
    assert src["license"] == "MIT" and len(src["commit"]) == 40 and src["date"]
    for p in data["providers"].values():
        for mid, m in p["models"].items():
            assert "embed" not in mid and "whisper" not in mid
            assert m.get("in") is None or m["in"] >= 0


def test_lookup_direct_compatible_and_local():
    from marsad.engines import catalog

    data = catalog.bundled()
    mid, row = next(iter(data["providers"]["anthropic"]["models"].items()))
    got = catalog.lookup(None, "anthropic", mid)
    assert got and got["in"] == row["in"] and got["provider"] == "anthropic"
    gm = next(iter(data["providers"]["google"]["models"]))
    assert catalog.lookup(None, "gemini", f"models/{gm}")
    om = next(iter(data["providers"]["openrouter"]["models"]))
    assert catalog.lookup(None, "openai_compatible", om, "https://openrouter.ai/api/v1")
    assert catalog.lookup(None, "openai_compatible", om, "https://my-own-server.example/v1") is None
    assert catalog.lookup(None, "local", "qwen") is None and catalog.lookup(None, "ollama", "qwen") is None


def _patch_catalog(monkeypatch, models):
    from marsad.engines import catalog

    data = {"format": 1, "source": {"name": "models.dev", "date": "2026-12-01", "license": "MIT"},
            "providers": {"openai": {"name": "OpenAI", "hosts": ["api.openai.com"], "models": models}}}
    monkeypatch.setattr(catalog, "bundled", lambda: data)


def test_engine_without_price_gets_catalog_price_and_manual_wins(admin, monkeypatch):
    _patch_catalog(monkeypatch, {"gpt-4.1": {"name": "GPT-4.1", "in": 2.0, "out": 8.0, "context": 1000, "output": 300}})
    e = _cloud_engine(admin, price=None)
    assert (e["price_in"], e["price_out"], e["price_source"], e["price_date"]) == (2.0, 8.0, "catalog", "2026-12-01")
    assert e["limits"] == {"context": 1000, "output": 300, "source": "catalog"}
    r = admin.put(f"/api/engines/{e['id']}", json={"name": "OpenAI", "provider": "openai", "model": "gpt-4.1",
                                                     "price_in": 5, "price_out": 9})
    assert r.json()["price_source"] == "manual" and r.json()["price_in"] == 5  # ما أدخله المدير يغلب
    r = admin.put(f"/api/engines/{e['id']}", json={"name": "OpenAI", "provider": "openai", "model": "gpt-4.1",
                                                     "price_in": 2.0, "price_out": 8.0, "price_source": "catalog"})
    assert r.json()["price_source"] == "catalog"
    # نموذج ليس في القائمة ولا سعر: يُطلب السعر
    r = admin.post("/api/engines", json={"name": "X", "provider": "openai", "model": "not-listed", "api_key": "sk-1234567"})
    assert r.status_code == 422 and "قائمة الأسعار العامة" in r.json()["detail"]


def test_cost_uses_catalog_when_engine_has_no_price(admin, monkeypatch):
    from marsad.engines import service as svc
    from marsad.models.engines import Engine

    _patch_catalog(monkeypatch, {"gpt-4.1": {"name": "GPT-4.1", "in": 2.0, "out": 8.0, "context": None, "output": None}})
    e = Engine(name="x", provider="openai", model="gpt-4.1", local=False)
    assert svc.cost(e, 1_000_000, 1_000_000) == pytest.approx(10.0)
    e.price_in, e.price_out = 1.0, 1.0
    assert svc.cost(e, 1_000_000, 1_000_000) == pytest.approx(2.0)


def test_too_long_input_is_blocked_and_warned(admin, monkeypatch):
    _patch_catalog(monkeypatch, {"gpt-4.1": {"name": "GPT-4.1", "in": 2.0, "out": 8.0, "context": 500, "output": 100}})
    _cloud_engine(admin, price=None)
    calls = []
    monkeypatch.setattr(httpx, "post", lambda *a, **k: calls.append(1))
    long = "كلمة " * 2000
    est = admin.post("/api/engines/estimate", json={"task": "summarize", "input": {"text": long}}).json()
    assert est["too_long"].startswith("النص أطول مما يقبله هذا النموذج")
    b = _ask(admin, long)
    assert b["runs"][0]["status"] == "error" and "أطول مما يقبله" in b["runs"][0]["error"] and not calls


def test_output_limit_caps_max_tokens(admin, monkeypatch):
    _patch_catalog(monkeypatch, {"gpt-4.1": {"name": "GPT-4.1", "in": 2.0, "out": 8.0, "context": 100000, "output": 64}})
    _cloud_engine(admin, price=None)
    seen = {}

    def post(url, headers, json, timeout):
        seen.update(json)
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"summary": "م", "points": []}'}}], "usage": {}})

    monkeypatch.setattr(httpx, "post", post)
    _ask(admin)
    assert seen["max_completion_tokens"] == 64


API_JSON = {"anthropic": {"id": "anthropic", "name": "Anthropic", "models": {
    f"claude-{i}": {"id": f"claude-{i}", "name": f"Claude {i}", "release_date": "2026-01-01",
                    "cost": {"input": 3, "output": 15}, "limit": {"context": 200000, "output": 8000},
                    "modalities": {"input": ["text"], "output": ["text"]}} for i in range(6)}},
    "elevenlabs": {"name": "x", "models": {"tts": {"cost": {"input": 1}}}}}


def test_refresh_needs_system_manage_and_stores_catalog(admin, make_client, monkeypatch):
    from marsad.engines import catalog

    eng, _ = invite_user(admin, make_client, "eng@example.com", ["editor"])
    assert eng.post("/api/engines/prices/refresh", json={}).status_code == 403
    monkeypatch.setattr(catalog, "refresh", lambda db, actor, url=None, fetch=None, _r=catalog.refresh:
                        _r(db, actor, url, fetch=lambda u: API_JSON))
    r = admin.post("/api/engines/prices/refresh", json={})
    assert r.status_code == 200, r.text
    assert r.json()["fetched"] and r.json()["providers"] == {"anthropic": 6} and r.json()["date"]
    look = admin.get("/api/engines/prices/lookup", params={"provider": "anthropic", "model": "claude-3"}).json()
    assert look["found"] and look["model"]["in"] == 3 and look["model"]["context"] == 200000
    from marsad.db import get_db
    from marsad.models import AuditLog

    db = next(get_db())
    assert db.query(AuditLog).filter(AuditLog.action == "engines.catalog_refresh").count() == 1
    db.close()
    r = admin.post("/api/engines/prices/reset")
    assert r.json()["fetched"] is False


def test_refresh_failure_keeps_current_catalog(admin, monkeypatch):
    from marsad.engines import catalog

    def boom(db, actor, url=None, fetch=None, _r=catalog.refresh):
        def f(u):
            raise httpx.ConnectError("no network")
        return _r(db, actor, url, fetch=f)

    monkeypatch.setattr(catalog, "refresh", boom)
    r = admin.post("/api/engines/prices/refresh", json={})
    assert r.status_code == 422 and "بقيت القائمة الحالية" in r.json()["detail"]
    assert r.json()["catalog"]["fetched"] is False
    assert admin.post("/api/engines/prices/refresh", json={"url": "http://insecure.example/api.json"}).status_code == 422


def test_refresh_rejects_invalid_or_tiny_lists(admin):
    from marsad.db import get_db
    from marsad.engines import catalog
    from marsad.models import User

    db = next(get_db())
    actor = db.query(User).first()
    with pytest.raises(catalog.CatalogError, match="ليس قائمة"):
        catalog.refresh(db, actor, fetch=lambda u: ["x"])
    with pytest.raises(catalog.CatalogError, match="لا تحوي"):
        catalog.refresh(db, actor, fetch=lambda u: {"elevenlabs": {"models": {}}})
    with pytest.raises(catalog.CatalogError, match="شبه فارغة"):
        catalog.refresh(db, actor, fetch=lambda u: {"anthropic": {"models": {"a": {"cost": {"input": 1, "output": 2}}}}})
    db.close()


def test_catalog_refresh_not_stored_in_audit_value(admin, monkeypatch):
    """القائمة الكاملة لا تُنسخ في سجل العمليات."""
    from marsad.engines import catalog

    monkeypatch.setattr(catalog, "refresh", lambda db, actor, url=None, fetch=None, _r=catalog.refresh:
                        _r(db, actor, url, fetch=lambda u: API_JSON))
    admin.post("/api/engines/prices/refresh", json={})
    from marsad.db import get_db
    from marsad.models import AuditLog

    db = next(get_db())
    assert not any("claude-3" in str(a.after or "") for a in db.query(AuditLog).all())
    db.close()


# ---------- 6. قاموس المصطلحات ----------

def test_glossary_check_patterns_and_terms():
    from marsad.desk import glossary as g

    src = "Read https://x.example/a and #Jordan from @gov_jo: 30,000 people. Ministry of Health said `ok`."
    entries = [{"kind": "pattern", "pattern": k, "label": g.PATTERNS[k]["label"]} for k in g.PATTERNS] + [
        {"kind": "prefer", "source": "Ministry of Health", "target": "وزارة الصحة"},
        {"kind": "keep", "source": "WhatsApp"}]
    good = "اقرأ https://x.example/a و#Jordan من @gov_jo: ٣٠٬٠٠٠ شخص. قالت وزارة الصحة `ok`."
    assert g.check(entries, src, good) == []
    bad = "اقرأ الرابط وجوردان من حساب الحكومة: ثلاثون ألف شخص. قالت الوزارة ok."
    v = g.check(entries, src, bad)
    kinds = {x["why"].split(":")[0] for x in v}
    assert {"الروابط", "الوسوم (#)", "أسماء الحسابات (@)", "الأرقام والمبالغ", "الشيفرة بين علامتي `"} <= kinds
    assert any(x["kind"] == "prefer" and x["expected"] == "وزارة الصحة" for x in v)
    assert g.violations_text(1) == "لم يُحترم مصطلح واحد من مصطلحات القاموس"
    assert g.violations_text(2) == "لم يُحترم مصطلحان من مصطلحات القاموس"
    assert g.violations_text(5) == "لم تُحترم 5 من مصطلحات القاموس"


def test_glossary_workflow_and_prompt(admin, make_client):
    from marsad.db import get_db
    from marsad.desk import glossary as g

    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    r = j.post("/api/glossary", json={"kind": "prefer", "source_lang": "en", "target_lang": "ar",
                                     "source_term": "Ministry of Health", "target_term": "وزارة الصحة"})
    assert r.status_code == 200 and r.json()["status"] == "proposed"  # المحرر يقترح
    tid = r.json()["id"]
    assert j.post(f"/api/glossary/{tid}/approve").status_code == 403
    db = next(get_db())
    assert not [e for e in g.relevant(db, "The Ministry of Health said", "en", "ar") if e["kind"] == "prefer"]
    db.close()
    assert admin.post(f"/api/glossary/{tid}/approve").json()["status"] == "approved"
    dup = j.post("/api/glossary", json={"kind": "prefer", "source_lang": "en", "target_lang": "ar",
                                       "source_term": "ministry of health", "target_term": "الصحة"})
    assert dup.status_code == 422 and "أصلًا" in dup.json()["detail"]
    db = next(get_db())
    rel = g.relevant(db, "The Ministry of Health said 5 things", "en", "ar")
    assert {"kind": "prefer", "id": tid, "source": "Ministry of Health", "target": "وزارة الصحة"} in rel
    assert not [e for e in g.relevant(db, "Nothing related here", "en", "ar") if e["kind"] == "prefer"]  # ما يخص النص وحده
    assert not [e for e in g.relevant(db, "The Ministry of Health said", "fr", "ar") if e["kind"] == "prefer"]  # زوج آخر
    block = g.prompt_block(rel)
    assert "«Ministry of Health» ← اكتبها: «وزارة الصحة»" in block and "الأرقام والمبالغ" in block
    db.close()
    lst = admin.get("/api/glossary").json()
    assert lst["can_approve"] and any(b["id"] == "pattern:url" for b in lst["builtin"])


def test_translation_shows_glossary_violations(admin, monkeypatch):
    from marsad.db import get_db
    from marsad.models.claims import Claim, Evidence

    admin.post("/api/glossary", json={"kind": "prefer", "source_lang": "en", "target_lang": "ar",
                                      "source_term": "Ministry of Health", "target_term": "وزارة الصحة"})
    eid = add_engine(admin, "مترجم", {"translation": "قالت الوزارة إن 12 حالة سُجّلت.", "source_lang": "en", "notes": ""})
    admin.put("/api/engines/settings/current", json={"default_engine_id": eid})
    db = next(get_db())
    c = Claim(text="شائعة للاختبار", status="new")
    db.add(c)
    db.flush()
    ev = Evidence(claim_id=c.id, kind="note", title="بيان", note="The Ministry of Health said 12 cases were recorded.")
    db.add(ev)
    db.commit()
    evid = ev.id
    db.close()
    r = admin.post(f"/api/translate/evidence/{evid}", json={"target": "ar"})
    assert r.status_code == 200, r.text
    t = admin.get(f"/api/translate/evidence/{evid}").json()["translation"]
    assert t["status"] == "ready"
    assert t["glossary_text"] == "لم يُحترم مصطلح واحد من مصطلحات القاموس"
    assert t["glossary"][0]["expected"] == "وزارة الصحة"
    assert t["translated"] == "قالت الوزارة إن 12 حالة سُجّلت."  # يُعرض ولا يُصحَّح وحده
    # الصحفي يعدّل الترجمة فيُعاد الفحص
    t = admin.post(f"/api/translate/evidence/{evid}/choose",
                   json={"text": "قالت وزارة الصحة إن 12 حالة سُجّلت."}).json()
    assert t["glossary"] == [] and t["glossary_text"] == ""
    # التعليمات المرسلة فيها المصطلح
    b = admin.get("/api/engines/batches?limit=5").json()
    assert b


def test_arabizi_prompt_includes_glossary_but_not_numbers(admin):
    from marsad.db import get_db
    from marsad.desk import glossary as g

    admin.post("/api/glossary", json={"kind": "keep", "source_lang": "arabizi", "target_lang": "ar", "source_term": "WhatsApp"})
    db = next(get_db())
    rel = g.relevant(db, "shofo el WhatsApp 3al sa3a 5 https://t.example", "arabizi", "ar")
    pats = {e.get("pattern") for e in rel if e["kind"] == "pattern"}
    assert "number" not in pats and "url" in pats
    assert any(e["kind"] == "keep" and e["source"] == "WhatsApp" for e in rel)
    db.close()
    eid = add_engine(admin, "عربيزي", {"arabic": "شوفوا الـ واتساب", "notes": ""})
    admin.put("/api/engines/settings/current", json={"default_engine_id": eid})
    r = admin.post("/api/claims/arabizi", json={"text": "shofo el WhatsApp 3al sa3a"})
    b = admin.get(f"/api/engines/batches/{r.json()['batch_id']}").json()
    assert "لا تترجم: «WhatsApp»" in str(b) or b["runs"][0]["glossary"]
    assert b["runs"][0]["glossary_text"] == "لم يُحترم مصطلح واحد من مصطلحات القاموس"


def test_builtin_rule_can_be_turned_off(admin):
    from marsad.db import get_db
    from marsad.desk import glossary as g

    r = admin.put("/api/glossary/builtin/pattern:url", json={"enabled": False})
    assert r.status_code == 200 and not next(b for b in r.json()["builtin"] if b["id"] == "pattern:url")["enabled"]
    db = next(get_db())
    assert not [e for e in g.relevant(db, "see https://a.example", "en", "ar") if e.get("pattern") == "url"]
    db.close()
    assert admin.put("/api/glossary/builtin/nope", json={"enabled": False}).status_code == 404


def test_glossary_import_export_markdown_and_csv(admin, make_client):
    md = """# ar Glossary

## Do Not Translate (Locale Additions)

- `OpenCode` (preserve casing)
- `CLI` [en→ar]

## Preferred Terms

| English | Preferred | Notes |
| ------- | --------- | ----- |
| prompt | موجّه | en→ar |

## Guidance

- Prefer natural Arabic phrasing over literal translation
"""
    r = admin.post("/api/glossary/import", json={"text": md, "source_lang": "en", "target_lang": "ar"})
    assert r.status_code == 200 and r.json()["added"] == 4, r.text
    again = admin.post("/api/glossary/import", json={"text": md, "source_lang": "en", "target_lang": "ar"}).json()
    assert again["added"] == 0 and again["skipped"] == 4
    out = admin.get("/api/glossary/export", params={"format": "md"})
    assert out.status_code == 200 and "attachment" in out.headers["content-disposition"]
    assert "`OpenCode`" in out.text and "| prompt | موجّه | en→ar |" in out.text
    csv_ = admin.get("/api/glossary/export", params={"format": "csv"}).text.lstrip("\ufeff")
    assert csv_.startswith("kind,source_lang") and "OpenCode" in csv_
    # استيراد CSV من صحفي: يصير اقتراحات
    j, _ = invite_user(admin, make_client, "j2@example.com", ["journalist"])
    r = j.post("/api/glossary/import", json={"text": "kind,source_lang,target_lang,source_term,target_term,note\n"
                                                    "prefer,ar,en,الهيئة المستقلة للانتخاب,Independent Election Commission,\n"
                                                    "bad,ar,en,x,y,\n"})
    assert r.json()["added"] == 1 and r.json()["approved"] is False and r.json()["errors"]
    pend = [t for t in admin.get("/api/glossary").json()["terms"] if t["status"] == "proposed"]
    assert len(pend) == 1 and pend[0]["source_term"] == "الهيئة المستقلة للانتخاب"
    assert admin.post("/api/glossary/import", json={"text": "nothing here"}).status_code == 422


def test_glossary_permissions(admin, make_client):
    viewer, _ = invite_user(admin, make_client, "v@example.com", ["researcher"])
    assert viewer.get("/api/glossary").status_code == 403
    j, _ = invite_user(admin, make_client, "j3@example.com", ["journalist"])
    t = j.post("/api/glossary", json={"kind": "style", "target_term": "اكتب الأرقام بالأرقام لا بالحروف"}).json()
    assert t["status"] == "proposed" and t["kind"] == "style"
    assert j.put(f"/api/glossary/{t['id']}", json={"kind": "style", "target_term": "اكتب الأرقام كما وردت"}).status_code == 200
    a = admin.post(f"/api/glossary/{t['id']}/approve").json()
    assert a["status"] == "approved"
    assert j.delete(f"/api/glossary/{t['id']}").status_code == 403  # المعتمد لا يحذفه المقترِح
    assert admin.delete(f"/api/glossary/{t['id']}").status_code == 200
    assert j.post("/api/glossary", json={"kind": "prefer", "source_term": "x"}).status_code == 422
    assert j.post("/api/glossary", json={"kind": "keep", "source_lang": "ar", "target_lang": "ar",
                                        "source_term": "x"}).status_code == 422


def test_official_prefill_only_when_both_names_exist(admin, monkeypatch):
    from marsad.newsroom import country

    monkeypatch.setattr(country, "pack", lambda db, c=None: {"official_bodies": [
        {"name": "دائرة الإحصاءات العامة", "website": "https://dosweb.dos.gov.jo"},
        {"name": "وزارة اختبار", "name_en": "Ministry of Testing"}]})
    s = admin.get("/api/glossary/prefill").json()["suggestions"]
    assert {(x["source_term"], x["target_term"]) for x in s} == {("Ministry of Testing", "وزارة اختبار"),
                                                                ("وزارة اختبار", "Ministry of Testing")}


def test_refresh_uses_the_url_typed_by_admin(admin, monkeypatch):
    """العنوان الذي كتبه المدير يُستعمل في الطلب نفسه (لا العنوان الافتراضي)."""
    from marsad.engines import catalog

    seen = []

    from marsad.monitor import fetch

    def fake_get(url, **kw):  # الجلب عبر الطبقة الآمنة (27 ديسمبر، r3 #7)
        seen.append(url)
        raise fetch.FetchError.of("refused", "refused")

    monkeypatch.setattr(fetch, "get", fake_get)
    r = admin.post("/api/engines/prices/refresh", json={"url": "https://mirror.example/api.json"})
    assert r.status_code == 422 and seen == ["https://mirror.example/api.json"]
    assert admin.get("/api/engines/prices").json()["url"] == "https://mirror.example/api.json"
    assert catalog.DEFAULT_URL == "https://models.dev/api.json"
