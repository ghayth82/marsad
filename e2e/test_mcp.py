"""O3: «أدوات الذكاء الاصطناعي (MCP)» من الواجهة — المدير يفعّل القراءة، ينشئ رمزًا يظهر مرة واحدة مع إعداد جاهز،
«جرّب الآن» يعرض الأدوات، ثم أداة خارجية تجري المصافحة (initialize ← tools/list ← tools/call) بالرمز على ‎/api/mcp."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}
SWITCH = "اسمح لأدوات الذكاء الاصطناعي بالقراءة من مرصد (MCP)"


def rpc(req, tok, method, params=None, mid=1):
    body = {"jsonrpc": "2.0", "id": mid, "method": method, **({"params": params} if params is not None else {})}
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    return req.post(f"{BASE}/api/mcp", data=json.dumps(body), headers=h)


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(ignore_https_errors=INSECURE, viewport={"width": 1440, "height": 900})
        if ctx.request.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert ctx.request.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert ctx.request.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"{BASE}/admin/connect/mcp")  # صفحة MCP وحدها (E5)
        sec = page.locator("[data-mcp]")
        expect(sec.get_by_role("heading", name="أدوات الذكاء الاصطناعي (MCP)")).to_be_visible()
        sw = sec.get_by_label(SWITCH)
        if sw.is_checked():  # قاعدة غير فارغة من تشغيل سابق
            sw.click()
            expect(sw).not_to_be_checked()
        # مطفأ: الأداة الخارجية تُرفض
        anon = p.request.new_context(ignore_https_errors=INSECURE)
        assert rpc(anon, "mrs_none", "tools/list").status == 403
        sw.click()  # يسأل أولًا (نافذة التأكيد)، ثم يتأشّر
        page.locator("[data-confirm]").get_by_role("button", name="اسمح").click()
        expect(sw).to_be_checked()
        sec.get_by_label("اسم الرمز").fill("Claude عند غيث (فحص)")
        sec.get_by_role("button", name="أنشئ رمز MCP").click()
        fresh = sec.locator("[data-mcp-fresh]")
        expect(fresh).to_be_visible()
        tok = fresh.locator("code.blk").inner_text().strip()
        assert tok.startswith("mrs_"), tok
        sec.get_by_role("tab", name="opencode").click()
        cfg = json.loads(sec.locator("[data-mcp-config]").inner_text())
        assert cfg["mcp"]["marsad"]["headers"]["Authorization"] == "Bearer {env:MARSAD_MCP_TOKEN}" and cfg["mcp"]["marsad"]["url"].endswith("/api/mcp")
        sec.get_by_role("tab", name="Claude Desktop").click()
        assert "mcp-remote" in sec.locator("[data-mcp-config]").inner_text()
        sec.get_by_role("button", name="جرّب الآن").click()
        tried = sec.locator("[data-mcp-try]")
        expect(tried.get_by_text("check_claim")).to_be_visible()
        expect(tried.get_by_text("5 أدوات", exact=False)).to_be_visible()
        sec.screenshot(path=SHOTS / "260-mcp.png")
        # الأداة الخارجية: المصافحة كاملة بالرمز
        init = rpc(anon, tok, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "e2e", "version": "1"}})
        assert init.ok and init.json()["result"]["serverInfo"]["name"] == "marsad", init.text()
        names = {t["name"] for t in rpc(anon, tok, "tools/list", mid=2).json()["result"]["tools"]}
        assert names == {"search_verdicts", "check_claim", "get_verdict", "recent_verdicts", "list_prebunks"}, names
        res = rpc(anon, tok, "tools/call", {"name": "recent_verdicts", "arguments": {"days": 30}}, mid=3).json()["result"]
        assert not res["isError"] and res["content"][0]["type"] == "text"
        assert rpc(anon, None, "tools/list").status == 401
        sec.get_by_role("button", name="نسختُه").click()
        expect(fresh).to_have_count(0)
        # الهاتف: البطاقة تُقرأ دون تمرير أفقي
        m = browser.new_context(ignore_https_errors=INSECURE, viewport={"width": 390, "height": 844},
                                storage_state=ctx.storage_state())
        mp = m.new_page()
        mp.goto(f"{BASE}/admin/connect/mcp")
        expect(mp.locator("[data-mcp]").get_by_label(SWITCH)).to_be_checked()
        wide = mp.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2")
        mp.locator("[data-mcp]").screenshot(path=SHOTS / "261-mcp-390.png")
        assert not wide, "تمرير أفقي في الهاتف"
        # سحب الرمز يوقفه فورًا، والسجل فيه الاستعلام
        row = sec.locator("[data-mcp-token]").filter(has_text="Claude عند غيث (فحص)").first
        row.get_by_role("button", name="سحب").click()
        page.locator("[data-confirm]").get_by_role("button", name="اسحب الرمز").click()
        expect(row.get_by_text("مسحوب")).to_be_visible()
        assert rpc(anon, tok, "tools/list").status == 401
        audit = ctx.request.get(f"{BASE}/api/admin/audit", params={"action": "mcp"}).json()
        assert any(a["action"] == "mcp.call" for a in audit)
        sw.click()  # الإطفاء دون سؤال
        expect(sw).not_to_be_checked()
        assert not errors, errors
        browser.close()
    print("e2e MCP: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
