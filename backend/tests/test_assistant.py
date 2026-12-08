"""«المساعد الذكي» لغير التقنيين: النموذج المقترح حسب ذاكرة الجهاز، الإعداد السريع للخدمة السحابية،
مفتاح التشغيل، إخفاء الكلفة عن غير المدير — وأخطاء الجلب برموز ورسائل مفهومة."""
import httpx
import pytest

from marsad.engines import local
from marsad.engines.info import pick_model, quick_price
from marsad.engines.providers import ProviderError
from tests.conftest import invite_user


# ---------- النموذج المقترح حسب الجهاز ----------

@pytest.fixture
def all_mirrored(monkeypatch):
    monkeypatch.setattr(local, "installed", lambda m: False)
    return [{**m, "mirrored": True} for m in local.catalog()]


@pytest.mark.parametrize("ram,expected", [
    (2, "qwen3.5-2b"), (4, "qwen3.5-2b"), (7.7, "qwen3.5-2b"), (8, "qwen3.5-4b"), (11.9, "qwen3.5-4b"),
    (12, "qwen3.5-9b"), (16, "gemma-4-12b"), (24, "gemma-4-12b"), (32, "gemma-4-26b-a4b"), (128, "gemma-4-26b-a4b"),
])
def test_recommended_model_per_ram_tier(all_mirrored, ram, expected):
    r = local.recommend({"ram_gb": ram, "vram_gb": 0, "disk_free_gb": 500}, all_mirrored)
    assert r["model"] == expected and r["why"] and r["fit"]["level"] in ("fast", "ok", "heavy")


def test_recommended_model_fits_its_own_requirement(all_mirrored):
    """الشريحة لا تقترح نموذجًا يحتاج ذاكرة أكثر مما في الجهاز."""
    by_id = {m["id"]: m for m in all_mirrored}
    for t in local.recommended_tiers():
        if t["min_ram_gb"]:
            assert by_id[t["model"]]["ram_gb"] <= t["min_ram_gb"], t


def test_recommended_steps_down_when_disk_is_short_or_not_mirrored(all_mirrored):
    r = local.recommend({"ram_gb": 32, "disk_free_gb": 8}, all_mirrored)
    assert r["model"] == "qwen3.5-9b"  # 26B (16.9 غ.ب) و12B (7.1+1) لا تكفيهما المساحة
    models = [{**m, "mirrored": m["id"] != "qwen3.5-9b"} for m in all_mirrored]
    assert local.recommend({"ram_gb": 12, "disk_free_gb": 500}, models)["model"] == "qwen3.5-4b"
    assert local.recommend({"ram_gb": 4, "disk_free_gb": 0.5}, all_mirrored) is None


def test_catalog_returns_recommendation(admin):
    c = admin.get("/api/engines/catalog").json()
    assert "recommended" in c
    if c["recommended"]:
        assert c["recommended"]["model"] in {m["id"] for m in c["local"]}


# ---------- الخدمة السحابية بخطوة واحدة ----------

def _ids(*names):
    return [{"id": n, "label": n} for n in names]


def test_pick_model_sensible_defaults():
    assert pick_model("anthropic", _ids("claude-3-5-haiku-20241022", "claude-sonnet-4-20250514",
                                        "claude-sonnet-4-5-20250929", "claude-opus-4-1"))["id"] == "claude-sonnet-4-5-20250929"
    assert pick_model("openai", _ids("gpt-4o", "o4-mini", "gpt-5-mini", "gpt-5-mini-2025-08-07",
                                     "gpt-4o-mini-tts"))["id"] == "gpt-5-mini"
    assert pick_model("gemini", _ids("gemini-2.5-flash-lite", "gemini-2.5-flash", "gemini-2.0-flash-001",
                                     "gemini-2.5-pro", "gemini-2.5-flash-image"))["id"] == "gemini-2.5-flash"
    assert quick_price("anthropic", "claude-haiku-5") == (1.0, 5.0)


def test_quick_cloud_tests_key_picks_model_and_becomes_default(admin, monkeypatch):
    import marsad.api.engines as api

    calls = []
    monkeypatch.setattr(api, "list_models", lambda p, api_key, base_url="": _ids("claude-haiku-4-5", "claude-sonnet-4-5"))
    monkeypatch.setattr(api, "complete", lambda p, **kw: calls.append((p, kw["model"], kw["api_key"])))
    r = admin.post("/api/engines/quick/cloud", json={"provider": "anthropic", "api_key": " sk-ant-secret-987654 "})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["model"] == "claude-sonnet-4-5" and calls == [("anthropic", "claude-sonnet-4-5", "sk-ant-secret-987654")]
    e = out["engine"]
    assert e["has_key"] and e["key_hint"] == "…7654" and "secret" not in r.text
    assert e["price_in"] == 3.0 and e["monthly_limit_usd"] is None and e["effective_limit_usd"] == 20.0  # الحد الافتراضي بصمت
    st = admin.get("/api/engines").json()["settings"]
    assert st["default_engine_id"] == e["id"] and st["mode"] == "single" and st["enabled"]
    # مرة ثانية بمفتاح آخر: يُحدَّث المحرك نفسه ولا يتكرر
    r2 = admin.post("/api/engines/quick/cloud", json={"provider": "anthropic", "api_key": "sk-ant-other-111122"})
    assert r2.json()["engine"]["id"] == e["id"]
    assert len([x for x in admin.get("/api/engines").json()["engines"] if x["provider"] == "anthropic"]) == 1


def test_quick_cloud_bad_key_plain_message(admin, monkeypatch):
    import marsad.api.engines as api

    def bad(*a, **k):
        raise ProviderError("المفتاح غير صحيح (401): invalid x-api-key")

    monkeypatch.setattr(api, "list_models", bad)
    r = admin.post("/api/engines/quick/cloud", json={"provider": "gemini", "api_key": "nope"})
    assert r.status_code == 422
    assert r.json()["detail"].startswith("المفتاح غير صحيح. انسخه كاملًا") and "invalid x-api-key" in r.json()["details"]
    assert admin.get("/api/engines").json()["engines"] == []  # لا شيء يُحفظ
    assert admin.post("/api/engines/quick/cloud", json={"provider": "ollama", "api_key": "x"}).status_code == 422


def test_quick_cloud_is_for_managers_only(admin, make_client):
    j, _ = invite_user(admin, make_client, "j2@example.com", ["journalist"])
    assert j.post("/api/engines/quick/cloud", json={"provider": "openai", "api_key": "k"}).status_code == 403
    assert j.put("/api/engines/assistant/switch", json={"enabled": False}).status_code == 403


# ---------- المفتاح والكلفة ----------

def test_switch_off_stops_runs_with_plain_message(admin):
    eid = admin.post("/api/engines", json={"name": "وهمي", "provider": "fake", "model": "m",
                                           "options": {"fake_output": {"summary": "س", "points": []}}}).json()["id"]
    admin.put("/api/engines/settings/current", json={"default_engine_id": eid})
    assert admin.put("/api/engines/assistant/switch", json={"enabled": False}).json()["enabled"] is False
    r = admin.post("/api/engines/runs", json={"task": "summarize", "input": {"text": "نص"}})
    assert r.status_code == 422 and "متوقف" in r.json()["detail"]
    admin.put("/api/engines/assistant/switch", json={"enabled": True})
    assert admin.post("/api/engines/runs", json={"task": "summarize", "input": {"text": "نص"}}).status_code == 200


def test_cost_hidden_from_journalist(admin, make_client):
    eid = admin.post("/api/engines", json={"name": "مدفوع", "provider": "fake", "model": "m", "price_in": 1, "price_out": 1,
                                           "options": {"fake_output": {"summary": "س", "points": []}}}).json()["id"]
    admin.put("/api/engines/settings/current", json={"default_engine_id": eid})
    j, _ = invite_user(admin, make_client, "j3@example.com", ["journalist"])
    bid = j.post("/api/engines/runs", json={"task": "summarize", "input": {"text": "نص"}}).json()["batch_id"]
    jb = j.get(f"/api/engines/batches/{bid}").json()
    assert jb["total_cost_usd"] is None and all(r["cost_usd"] is None for r in jb["runs"])
    assert admin.get(f"/api/engines/batches/{bid}").json()["total_cost_usd"] is not None


# ---------- أخطاء الجلب ----------

@pytest.mark.parametrize("exc,code", [
    (httpx.ProxyError("407 Proxy Authentication Required"), "proxy"),
    (httpx.ConnectTimeout("timed out"), "timeout"),
    (httpx.ReadTimeout("read timed out"), "timeout"),
    (httpx.ConnectError("[Errno -2] Name or service not known"), "dns"),
    (httpx.ConnectError("[Errno 11001] getaddrinfo failed"), "dns"),
    (httpx.ConnectError("[Errno 111] Connection refused"), "refused"),
    (httpx.ConnectError("[WinError 10061] No connection could be made"), "refused"),
])
def test_fetch_network_errors_get_codes(monkeypatch, exc, code):
    from marsad.monitor import fetch

    def boom(self, url, headers=None):
        raise exc

    monkeypatch.setattr(httpx.Client, "get", boom)
    with pytest.raises(fetch.FetchError) as ei:
        fetch.get("https://example.invalid/x", check_robots=False)
    e = ei.value
    assert e.code == code and str(e) == e.message == fetch.MESSAGES[code]
    assert exc.__class__.__name__ in e.details  # النص التقني محفوظ خلف «تفاصيل»
    assert "Error" not in e.message and "Errno" not in e.message


@pytest.mark.parametrize("status,code,force", [(403, "http_403", True), (404, "http_404", False), (503, "http_5xx", True),
                                               (500, "http_5xx", True), (400, "http_4xx", False)])
def test_fetch_http_errors_get_codes(monkeypatch, status, code, force):
    from marsad.monitor import fetch

    monkeypatch.setattr(httpx.Client, "get", lambda self, url, headers=None: httpx.Response(status, request=httpx.Request("GET", url)))
    with pytest.raises(fetch.FetchError) as ei:
        fetch.get("https://example.invalid/y", check_robots=False)
    assert ei.value.code == code and ei.value.status == status and ei.value.can_force is force
    assert str(status) in ei.value.details and ei.value.message.startswith(fetch.MESSAGES[code])


def test_fetch_robots_too_large_not_html_and_compat(monkeypatch):
    from marsad.monitor import fetch
    from marsad.monitor.discover import explain_error

    monkeypatch.setattr(fetch, "allowed", lambda url: False)
    with pytest.raises(fetch.FetchError) as ei:
        fetch.get("https://example.invalid/z")
    assert ei.value.code == "robots" and explain_error(ei.value)["code"] == "robots"
    monkeypatch.setattr(httpx.Client, "get", lambda self, url, headers=None: httpx.Response(
        200, content=b"x" * (fetch.MAX_BYTES + 1), request=httpx.Request("GET", url)))
    with pytest.raises(fetch.FetchError) as ei:
        fetch.get("https://example.invalid/big", check_robots=False)
    assert ei.value.code == "too_large" and explain_error(ei.value)["code"] == "too_big"
    with pytest.raises(fetch.FetchError) as ei:
        fetch.require_html(httpx.Response(200, headers={"content-type": "image/jpeg"}))
    assert ei.value.code == "not_html"
    assert fetch.require_html(httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}))
    # الاستعمال القديم ما زال يعمل
    old = fetch.FetchError("الخلاصة غير صالحة")
    assert old.code == "error" and str(old) == "الخلاصة غير صالحة" and old.details == "الخلاصة غير صالحة"
    assert fetch.FetchError("x", 404).code == "http_404"
    # خريطة الفريق ب1 (discover.explain_error) تبقى صحيحة مع الرسائل الجديدة
    for code, want in [("proxy", "proxy"), ("timeout", "timeout"), ("dns", "dns"), ("http_5xx", "server")]:
        status = 503 if code == "http_5xx" else None
        assert explain_error(fetch.FetchError.of(code, "t", status))["code"] == want
