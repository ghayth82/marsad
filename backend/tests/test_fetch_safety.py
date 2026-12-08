"""الجلب لا يفتح العناوين الداخلية (SSRF)، ولا يتبع إعادة توجيه إليها، ويتوقف عند الحد."""

from __future__ import annotations

import socket

import httpx
import pytest


@pytest.fixture
def strict(monkeypatch):
    monkeypatch.delenv("MARSAD_ALLOW_PRIVATE_FETCH", raising=False)
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(k, raising=False)
    from marsad.monitor import fetch

    monkeypatch.setattr(fetch, "HOST_DELAY", 0)
    return fetch


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:8000/api/setup", "http://localhost/", "http://169.254.169.254/latest/meta-data/",
    "http://10.0.0.5/", "http://192.168.1.1/", "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://0.0.0.0/",
    "http://224.0.0.1/", "http://100.64.0.1/", "http://foo.localhost/",
])
def test_internal_addresses_blocked(strict, url):
    with pytest.raises(strict.FetchError) as ei:
        strict.get(url, check_robots=False)
    assert ei.value.code == "blocked_address" and not ei.value.can_force
    assert "داخلي" in ei.value.message


def test_hostname_resolving_to_private_blocked(strict, monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.1.2.3", 80))])
    with pytest.raises(strict.FetchError) as ei:
        strict.get("http://intranet.example.com/", check_robots=False)
    assert ei.value.code == "blocked_address"


def test_redirect_to_internal_blocked_and_public_ok(strict, monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))])
    seen = []

    def handler(request):
        seen.append(str(request.url))
        if request.url.path == "/go":
            return httpx.Response(302, headers={"location": "http://127.0.0.1:8000/secret"})
        if request.url.path == "/hop":
            return httpx.Response(301, headers={"location": "/final"})
        return httpx.Response(200, text="<title>ok</title>", headers={"content-type": "text/html"})

    monkeypatch.setattr(strict, "TRANSPORT", httpx.MockTransport(handler))
    with pytest.raises(strict.FetchError) as ei:
        strict.get("http://public.example.com/go", check_robots=False)
    assert ei.value.code == "blocked_address" and not any("127.0.0.1" in u for u in seen)
    r = strict.get("http://public.example.com/hop", check_robots=False)
    assert r.status_code == 200 and str(r.url).endswith("/final") and b"ok" in r.content


def test_size_cap_and_scheme(strict, monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))])
    monkeypatch.setattr(strict, "TRANSPORT", httpx.MockTransport(lambda r: httpx.Response(200, content=b"x" * 5000)))
    with pytest.raises(strict.FetchError) as ei:
        strict.get("http://public.example.com/big", check_robots=False, max_bytes=1000)
    assert ei.value.code == "too_large"
    with pytest.raises(strict.FetchError):
        strict.get("file:///etc/passwd", check_robots=False)


def test_override_allows_private(monkeypatch):
    from marsad.monitor import fetch

    monkeypatch.setenv("MARSAD_ALLOW_PRIVATE_FETCH", "1")
    fetch.check_address("http://127.0.0.1/")  # لا خطأ


def test_intake_title_and_labs_refuse_internal(admin, monkeypatch):
    monkeypatch.delenv("MARSAD_ALLOW_PRIVATE_FETCH", raising=False)
    r = admin.get("/api/intake/title", params={"url": "http://127.0.0.1:8000/api/setup"})
    assert r.status_code == 200 and r.json()["title"] == "" and r.json()["error"] == "blocked_address"
    r = admin.post("/api/labs/media", data={"url": "http://169.254.169.254/latest/meta-data/x.jpg"})
    assert r.status_code == 422 and "داخلي" in r.json()["detail"]


def test_arabic_digits_in_host():
    from marsad.monitor.discover import canonical_url, clean_url

    assert clean_url("https://news٩٩٩.com:٨٠٨٠/x") == "https://news999.com:8080/x"
    assert clean_url("news۱۲.jo/a") == "https://news12.jo/a"
    assert canonical_url("news٩.com") == canonical_url("news9.com")
