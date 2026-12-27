"""مقاومة الإساءة وأمن الشركاء (K2، 25 ديسمبر): مجموعة هجمات تعمل مع بقية الفحوص.

- الواجهة البرمجية: الشريك ب لا يرى ما أرسله الشريك أ، ولا ما قيد التحقق.
- موجز الشركاء: الرمز في الرابط مرفوض؛ موجز يدّعي أنه جهة أخرى يظهر باسمه المسجّل، وقلب الأحكام ينتظر المدير.
- نموذج البلاغات: من موقع آخر يُرفض، والطلب الضخم 413 ويُحسب، وقنبلة الضغط تُرفض قبل فكّها.
- الواجهة: «الأمان» و«القفل السريع» و«تغيّرت أحكام الشريك» و«من أي رمز خرج هذا؟» على 1440 و390.
يعمل بعد test_foundation (المدير موجود)."""

from __future__ import annotations

import io
import json
import os
import sys
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("MARSAD_E2E_URL", "http://localhost:8000")
SHOTS = Path(os.environ.get("MARSAD_E2E_SHOTS", "e2e/screenshots"))
INSECURE = os.environ.get("MARSAD_E2E_INSECURE") == "1"
H = {"X-Marsad": "1"}
ADMIN = {"email": "ghayth@example.com", "password": "correct-horse-1", "full_name": "غيث"}


def _feed(label: str, author: str) -> bytes:
    items = [{"@type": "ClaimReview", "identifier": f"k2-{i}", "url": f"https://partner.example/k2/{i}", "datePublished": "2026-12-01",
              "claimReviewed": f"قرار بإغلاق جميع المدارس في المحافظة {w} غدًا بسبب العاصفة الثلجية", "reviewRating": {"alternateName": label},
              "author": {"name": author}} for i, w in enumerate(["الأولى", "الثانية", "الثالثة"])]
    return json.dumps({"@type": "DataFeed", "dataFeedElement": items}, ensure_ascii=False).encode()


def _bomb() -> bytes:
    from PIL import Image

    b = io.BytesIO()
    Image.new("L", (9000, 3000)).save(b, "PNG")
    return b.getvalue()


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(ignore_https_errors=INSECURE, viewport={"width": 1440, "height": 900})
        rq = ctx.request
        if rq.get(f"{BASE}/api/setup").json()["needs_setup"]:
            assert rq.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
        else:
            assert rq.post(f"{BASE}/api/auth/login", data=ADMIN, headers=H).ok

        # ---- الشريك ب لا يرى ما أرسله الشريك أ
        a = rq.post(f"{BASE}/api/api-access/tokens", data={"name": "شريك أ (فحص)", "scopes": ["claims.write", "claims.read"]}, headers=H).json()["token"]
        b = rq.post(f"{BASE}/api/api-access/tokens", data={"name": "شريك ب (فحص)", "scopes": ["claims.read"]}, headers=H).json()["token"]
        mark = "رسالة خاصة من الشريك أ للفحص عن انقطاع الماء في الحي الغربي"
        assert rq.post(f"{BASE}/api/v1/claims", data={"text": mark}, headers={"Authorization": f"Bearer {a}"}).status == 201
        seen_b = rq.get(f"{BASE}/api/v1/claims?limit=500", headers={"Authorization": f"Bearer {b}"}).json()["claims"]
        assert mark not in json.dumps(seen_b, ensure_ascii=False), "الشريك ب رأى ما أرسله أ"
        assert all(c["verdict"] for c in seen_b), "الشريك ب رأى شائعة قيد التحقق"
        seen_a = rq.get(f"{BASE}/api/v1/claims?limit=500", headers={"Authorization": f"Bearer {a}"}).json()["claims"]
        assert mark in json.dumps(seen_a, ensure_ascii=False)

        # ---- موجز الشركاء: الرمز في الرابط مرفوض، والاسم المسجّل يغلب، وقلب الأحكام ينتظر
        rq.put(f"{BASE}/api/federation/outgoing", data={"enabled": True, "partner": "مرصد الفحص"}, headers=H)
        # رمز لكل شريك باسمه (يظهر مرة واحدة)؛ الموجز قد يكون مفعّلًا من فحص سابق فلا يعيد PUT رمزًا
        r = rq.post(f"{BASE}/api/federation/outgoing/tokens", data={"name": "مرصد الفحص"}, headers=H).json()
        assert rq.get(f"{BASE}/api/federation/feed?token={r['token']}").status == 400
        assert rq.get(f"{BASE}/api/federation/feed", headers={"Authorization": f"Bearer {r['token']}"}).ok
        f = rq.post(f"{BASE}/api/federation/feeds", data={"name": "شريك الفحص"}, headers=H).json()
        for label in ("مفبرك", "صحيح"):
            rq.post(f"{BASE}/api/federation/feeds/{f['id']}/import", multipart={"file": {"name": "f.json", "mimeType": "application/json",
                                                                                         "buffer": _feed(label, "وكالة رسمية كبرى")}}, headers=H)
        ov = rq.get(f"{BASE}/api/federation", headers=H).json()
        assert len([x for x in ov["pending"] if x["partner"] == "شريك الفحص"]) == 3
        m = rq.post(f"{BASE}/api/labs/seen-before", form={"text": "قرار بإغلاق جميع المدارس في المحافظة الأولى غدًا بسبب العاصفة الثلجية"},
                    headers=H).json()["matches"]
        pm = [x for x in m if x.get("kind") == "partner"]
        assert pm and pm[0]["partner"] == "شريك الفحص" and pm[0]["verdict"] == "مفبرك" and "وكالة رسمية كبرى" in pm[0]["banner"]

        # ---- نموذج البلاغات العام
        rq.put(f"{BASE}/api/admin/public-pages", data={"tip_form": True}, headers=H)
        pub = browser.new_context(ignore_https_errors=INSECURE).request
        r = pub.post(f"{BASE}/public/tip", form={"text": "بلاغ من موقع آخر"}, headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"},
                     max_redirects=0)
        assert r.status == 403, r.status
        # الخادم يرفض الجسم الكبير قبل قراءته: إما 413، أو يُقطع الاتصال والعميل ما زال يرسل (كلاهما رفض)
        try:
            r = pub.post(f"{BASE}/public/tip", multipart={"text": "صورة ضخمة", "image": {"name": "a.png", "mimeType": "image/png",
                                                                                          "buffer": b"x" * (10 * 1024 * 1024)}})
            assert r.status == 413, r.status
        except Exception as e:  # noqa: BLE001
            assert "ECONNRESET" in str(e) or "EPIPE" in str(e), e
        html = pub.get(f"{BASE}/public/tip").text()
        import re

        tok = re.search(r'name="form_token" value="([^"]+)"', html).group(1)
        time.sleep(3.2)
        pub2 = browser.new_context(ignore_https_errors=INSECURE).request
        r = pub2.post(f"{BASE}/public/tip", multipart={"text": "صورة بأبعاد ضخمة", "form_token": tok,
                                                      "image": {"name": "b.png", "mimeType": "image/png", "buffer": _bomb()}})
        assert r.status == 422 and "كبيرة جدًا بالبكسل" in r.text(), r.status

        # ---- الواجهة
        page = ctx.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"{BASE}/admin/security/second")
        expect(page.get_by_role("heading", name="الموافقة الثانية")).to_be_visible()
        expect(page.get_by_role("heading", name="من رأى ماذا (آخر 7 أيام)")).to_be_visible()
        page.get_by_role("button", name="تحقق من سلامة السجل").click()
        expect(page.get_by_text("السجل سليم", exact=False)).to_be_visible()
        page.screenshot(path=SHOTS / "800-security-1440.png", full_page=True)
        page.goto(f"{BASE}/admin/connect/partners")
        expect(page.get_by_role("heading", name="تغيّرت أحكام الشريك")).to_be_visible()
        expect(page.get_by_text("آخر سحب:", exact=False).first).to_be_visible()
        page.screenshot(path=SHOTS / "801-partners-changes-1440.png", full_page=True)
        page.get_by_role("button", name="ارفضه").first.click()
        page.goto(f"{BASE}/admin/connect/api")
        expect(page.get_by_role("heading", name="من أي رمز خرج هذا؟")).to_be_visible()
        expect(page.get_by_text("قراءة الشائعات قيد التحقق (لم يُعتمد حكمها بعد)")).to_be_visible()
        page.goto(f"{BASE}/me#sessions")
        expect(page.get_by_role("heading", name="القفل السريع (للسفر أو تحت الضغط)")).to_be_visible()
        page.get_by_role("button", name="جهّز رمز الرجوع").click()
        expect(page.get_by_text("رمز الرجوع (يظهر مرة واحدة)", exact=False)).to_be_visible()
        page.locator("[data-quick-lock]").screenshot(path=SHOTS / "802-quick-lock-1440.png")

        mob = browser.new_context(ignore_https_errors=INSECURE, viewport={"width": 390, "height": 844}, storage_state=ctx.storage_state())
        mp = mob.new_page()
        mp.on("pageerror", lambda e: errors.append(str(e)))
        mp.goto(f"{BASE}/admin/security/second")
        expect(mp.get_by_role("heading", name="طلبات تنتظر موافقة ثانية")).to_be_visible()
        mp.screenshot(path=SHOTS / "803-security-390.png", full_page=True)
        mp.goto(f"{BASE}/me#sessions")
        expect(mp.get_by_role("heading", name="القفل السريع (للسفر أو تحت الضغط)")).to_be_visible()
        mp.locator("[data-quick-lock]").screenshot(path=SHOTS / "804-quick-lock-390.png")
        assert not errors, errors
        rq.put(f"{BASE}/api/admin/public-pages", data={"tip_form": False}, headers=H)
        rq.put(f"{BASE}/api/federation/outgoing", data={"enabled": False}, headers=H)
        browser.close()
    print("abuse e2e: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
