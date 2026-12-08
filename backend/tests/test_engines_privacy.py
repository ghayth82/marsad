"""كلفة المحركات لمن يديرها، وردّ الوكيل ليس حكمًا على المفتاح."""

import httpx

from tests.conftest import invite_user


def test_journalist_sees_no_costs(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    admin.post("/api/engines", json={"name": "وهمي", "provider": "fake", "model": "fake-model"})
    r = j.get("/api/engines")
    if r.status_code == 200:
        d = r.json()
        assert "default_limit_usd" not in d["settings"]
        assert all("spent_usd" not in e and "monthly_limit_usd" not in e for e in d["engines"])
    assert "default_limit_usd" in admin.get("/api/engines").json()["settings"]


def test_proxy_block_is_not_a_valid_key(admin, monkeypatch):
    from marsad.engines import providers

    def blocked(*a, **k):
        return httpx.Response(403, text="<html>blocked by proxy</html>", headers={"content-type": "text/html"},
                              request=httpx.Request("GET", "https://api.anthropic.com"))

    monkeypatch.setattr(providers.httpx, "get", blocked)
    r = admin.post("/api/engines/quick/cloud", json={"provider": "anthropic", "api_key": "sk-test"})
    assert r.status_code == 422 and "الشبكة أو الوكيل" in r.json()["detail"] and "صحيح" not in r.json()["detail"]

    def proxy_error(*a, **k):
        raise httpx.ProxyError("407 Proxy Authentication Required")

    monkeypatch.setattr(providers.httpx, "get", proxy_error)
    r = admin.post("/api/engines/quick/cloud", json={"provider": "anthropic", "api_key": "sk-test"})
    assert "الشبكة أو الوكيل" in r.json()["detail"]
