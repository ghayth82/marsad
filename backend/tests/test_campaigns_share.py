"""الحملات المنسّقة (MinHash وLSH) و«عودة إشاعة» و«أرسل إلى المرصد» (الرموز الشخصية ونقطة الاستقبال)."""

from __future__ import annotations

import io
import random
import time
from datetime import timedelta

from marsad.db import utcnow
from tests.conftest import invite_user

NOW = utcnow()
BASE = "عاجل: انقطاع الكهرباء عن العاصمة كلها لمدة ثلاثة أيام بسبب عطل كبير في المحطة الرئيسية، شاركوا الخبر قبل حذفه"


def _seed(db, posts, kind="social"):
    from marsad.models.monitoring import Item, Outlet, Source

    o = Outlet(name="حسابات تواصل")
    db.add(o)
    db.flush()
    src = Source(outlet_id=o.id, url=f"https://x.com/{kind}{random.random()}", kind=kind, meta={"platform": "x"})
    db.add(src)
    db.flush()
    ids = []
    for k, (author, text, when) in enumerate(posts):
        it = Item(source_id=src.id, outlet_id=o.id, url=f"https://x.com/{author}/status/{k}{random.random()}", title=text[:90], text=text,
                  author=author, published_at=when, captured_at=when + timedelta(minutes=1))
        db.add(it)
        db.flush()
        ids.append(it.id)
    db.commit()
    return ids


# ---------- الكشف (دون قاعدة) ----------

def test_shingles_and_estimate_track_jaccard():
    from marsad.campaigns import estimate, jaccard, minhash, shingles

    a = BASE
    b = "عاجل - انقطاع الكهرباء عن العاصمه كلها لمدة ثلاثة أيام بسبب عطل كبير في المحطة الرئيسية!! شاركوا الخبر قبل حذفه"
    c = "الحكومة تعلن خطة جديدة لدعم المزارعين في وادي الأردن خلال الموسم القادم بقروض ميسّرة"
    assert jaccard(a, b) > 0.8 and jaccard(a, c) < 0.05
    assert abs(estimate(minhash(shingles(a)), minhash(shingles(b))) - jaccard(a, b)) < 0.2
    assert shingles("شاهد الفيديو") == set()  # قصير جدًا: لا يُعدّ نسخًا


def test_detect_clusters_by_window_and_accounts():
    from marsad.campaigns import Post, detect

    t0 = NOW - timedelta(hours=10)
    posts = [Post(i, f"acct{i}", "x", "social", BASE[:80], f"https://x/{i}", t0 + timedelta(minutes=20 * i), BASE + " " + "!" * i) for i in range(5)]
    posts.append(Post(50, "acct0", "x", "social", "", "u", t0 + timedelta(minutes=5), BASE))  # الحساب نفسه مرة ثانية
    posts.append(Post(60, "late", "x", "social", "", "u", t0 + timedelta(hours=30), BASE))  # خارج النافذة
    ordinary = ["أمطار متوقعة في شمال المملكة اليوم مع انخفاض درجات الحرارة ورياح نشطة",  # أخبار مختلفة فعلًا (لا شبه نسخ)
                "افتتاح معرض الكتاب السنوي في العاصمة بمشاركة دور نشر عربية وأجنبية كثيرة",
                "فوز المنتخب الوطني لكرة السلة في مباراة ودية أقيمت مساء أمس على أرضه",
                "ارتفاع أعداد زوار البتراء خلال الشهر الماضي مقارنة بالعام السابق بحسب الوزارة",
                "بدء التسجيل في برنامج تدريب الشباب على المهارات الرقمية للعام المقبل في المحافظات"]
    posts += [Post(100 + i, f"n{i}", "x", "social", "", "u", t0 + timedelta(minutes=i), ordinary[i]) for i in range(5)]
    out = detect(posts, window_hours=6, min_accounts=3, similarity=0.6)
    assert len(out) == 1
    c = out[0]
    assert c["first_item_id"] == 0 and c["first_account"] == "acct0"
    assert set(c["accounts"]) == {f"acct{i}" for i in range(5)} and 60 not in c["item_ids"]
    assert detect(posts, window_hours=6, min_accounts=6) == []  # الحد الأدنى للحسابات
    assert len(detect(posts, window_hours=0.5, min_accounts=2)) >= 1 and not detect(posts, window_hours=0.2, min_accounts=3)


def test_near_copy_tier_catches_two_word_edits_and_dialect():
    """«شبه نسخ»: تغيير كلمتين أو صياغة بالعامية يُلحق بمجموعة النسخ («حسابات متقاربة»)، أو يكوّن مجموعة وحده."""
    from marsad.campaigns import Post, detect

    t0 = NOW - timedelta(hours=3)
    base = "عاجل الحكومة تقرر رفع أسعار الخبز في جميع المحافظات اعتبارا من يوم الأحد القادم شاركوا الخبر قبل حذفه"
    texts = [base, base + " !!", "#عاجل " + base, base.replace("جميع المحافظات", "كل المحافظات").replace("الأحد", "السبت"),
             "الحكومة قررت ترفع سعر الخبز بكل المحافظات من الأحد الجاي انشروا قبل ما ينحذف"]
    posts = [Post(i + 1, f"acc{i}", "o", "social", "", "u", t0 + timedelta(minutes=7 * i), t) for i, t in enumerate(texts)]
    out = detect(posts, 6, 3, 0.6)
    assert len(out) == 1 and set(out[0]["item_ids"]) == {1, 2, 3, 4, 5}
    assert "acc4" in out[0]["near_accounts"] and any(x.get("near") for x in out[0]["items"])
    para = ["الحكومة قررت ترفع سعر الخبز بكل المحافظات من الأحد الجاي انشروا قبل ما ينحذف",
            "عاجل الحكومة تقرر رفع أسعار الخبز في جميع المحافظات من الأحد القادم",
            "خبر عاجل: قرار حكومي برفع سعر الخبز في المحافظات كلها اعتبارا من الأحد القادم"]
    out = detect([Post(20 + i, f"b{i}", "o", "social", "", "u", t0 + timedelta(minutes=5 * i), t) for i, t in enumerate(para)], 6, 3, 0.6)
    assert len(out) == 1 and out[0]["tier"] == "near"


def test_detect_scales_to_100k_posts():
    """100 ألف منشور (معظمها مختلف) في ثوانٍ: LSH لا يقارن كل منشورين."""
    from marsad.campaigns import Post, detect

    rnd = random.Random(1)
    vocab = [f"كلمة{i}" for i in range(5000)]
    t0 = NOW - timedelta(hours=40)
    posts = [Post(i, f"a{i % 9000}", "o", "social", "", "u", t0 + timedelta(seconds=i), " ".join(rnd.choices(vocab, k=25))) for i in range(100_000)]
    for k in range(4):
        posts.append(Post(200_000 + k, f"camp{k}", "o", "social", "", "u", t0 + timedelta(minutes=k), BASE))
    start = time.time()
    out = detect(posts)
    took = time.time() - start
    assert any({f"camp{k}" for k in range(4)} <= set(c["accounts"]) for c in out)
    assert took < 90, took


# ---------- عبر الواجهة ----------

def test_scan_api_creates_campaign_notifies_and_merges(admin):
    from marsad.db import get_db

    db = next(get_db())
    t0 = NOW - timedelta(hours=3)
    _seed(db, [(f"acct{k}", BASE + "." * k, t0 + timedelta(minutes=10 * k)) for k in range(4)])
    db.close()
    r = admin.post("/api/campaigns/scan").json()
    assert r["new"] == 1 and r["settings"]["window_hours"] == 6
    lst = admin.get("/api/campaigns").json()
    assert len(lst["campaigns"]) == 1 and "لا حكم" in lst["note"] and lst["last_scan"]
    c = lst["campaigns"][0]
    assert c["accounts_count"] == 4 and c["first_account"] == "acct0" and c["status"] == "new"
    full = admin.get(f"/api/campaigns/{c['id']}").json()
    assert len(full["items"]) == 4 and sum(p["items"] for p in full["timeline"]) == 4
    notes = admin.get("/api/me/notifications").json()
    items = notes["items"] if isinstance(notes, dict) else notes
    assert any("حملة منسّقة محتملة" in n["text"] for n in items)
    # المجموعة نفسها بمنشور جديد: تُحدَّث ولا تتكرر
    db = next(get_db())
    _seed(db, [("acct9", BASE + "؟", t0 + timedelta(minutes=50))])
    db.close()
    r2 = admin.post("/api/campaigns/scan").json()
    assert r2["new"] == 0 and r2["updated"] == 1
    assert admin.get(f"/api/campaigns/{c['id']}").json()["accounts_count"] == 5
    # قرار الصحفي وفتح ادّعاء من الحملة
    assert admin.put(f"/api/campaigns/{c['id']}/status", json={"status": "bogus"}).status_code == 422
    assert admin.put(f"/api/campaigns/{c['id']}/status", json={"status": "dismissed", "note": "وكالة أنباء"}).json()["status_ar"] == "ليست حملة"
    cl = admin.post(f"/api/campaigns/{c['id']}/claim", json={}).json()
    from marsad.models.claims import ClaimItem
    from sqlalchemy import func, select

    db = next(get_db())
    assert db.scalar(select(func.count()).select_from(ClaimItem).where(ClaimItem.claim_id == cl["id"])) == 5
    db.close()
    assert admin.post(f"/api/campaigns/{c['id']}/claim", json={}).json() == {"id": cl["id"], "existing": True}
    assert admin.get("/api/campaigns?status=reviewed").json()["campaigns"][0]["claim_id"] == cl["id"]
    # التصدير
    x = admin.get("/api/campaigns/export?fmt=csv")
    assert x.status_code == 200 and "النص المشترك" in x.content.decode("utf-8-sig")


def test_campaign_settings_and_permissions(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.get("/api/campaigns").status_code == 200
    assert j.put("/api/campaigns/settings", json={"window_hours": 2, "min_accounts": 4, "similarity": 0.7, "lookback_hours": 24}).status_code == 403
    s = admin.put("/api/campaigns/settings", json={"window_hours": 2, "min_accounts": 4, "similarity": 0.7, "lookback_hours": 24}).json()
    assert s == {"window_hours": 2, "min_accounts": 4, "similarity": 0.7, "lookback_hours": 24}
    assert admin.put("/api/campaigns/settings", json={"window_hours": 0}).status_code == 422
    assert admin.get("/api/campaigns").json()["settings"]["min_accounts"] == 4
    assert admin.get("/api/campaigns/999").status_code == 404
    assert make_client().get("/api/campaigns").status_code == 401


def _judged(db, text, days_ago, label="مفبرك"):
    from marsad.models.claims import Claim, Verdict
    from marsad.text import normalize_ar

    c = Claim(text=text, norm=normalize_ar(text), status="verdict", created_at=NOW - timedelta(days=days_ago + 2))
    db.add(c)
    db.flush()
    db.add(Verdict(claim_id=c.id, label=label, evidence_grade="مؤشر قوي", explanation="لا يوجد قرار بذلك، والوزارة نفت.", status="approved",
                   approved_at=NOW - timedelta(days=days_ago)))
    db.commit()
    return c.id


def test_rumor_return_banner_and_notification(admin):
    from marsad.campaigns import scan_returns
    from marsad.db import get_db

    db = next(get_db())
    old = _judged(db, "وزارة التربية تقرر تعطيل المدارس الحكومية أسبوعين بسبب انتشار الإنفلونزا", 45)
    recent = _judged(db, "وزارة الصحة تعلن إغلاق المستشفيات الخاصة في عمّان يوم الأحد المقبل", 5)
    db.close()
    r = admin.post("/api/campaigns/rumor-return", json={"text": "عاجل: التربية تقرر تعطيل المدارس الحكومية لمدة أسبوعين بسبب انتشار الانفلونزا"}).json()
    assert [m["claim_id"] for m in r["matches"]] == [old] and r["matches"][0]["label"] == "مفبرك" and r["matches"][0]["age_days"] >= 45
    # حكم عمره أقل من 30 يومًا: ليس «عودة»
    assert admin.post("/api/campaigns/rumor-return", json={"text": "وزارة الصحة تعلن إغلاق المستشفيات الخاصة في عمّان يوم الأحد"}).json()["matches"] == []
    assert recent
    assert admin.post("/api/campaigns/rumor-return", json={"text": "خبر لا علاقة له بالموضوع عن مباراة كرة القدم مساء أمس"}).json()["matches"] == []
    made = admin.post("/api/claims", json={"text": "التربية تقرر تعطيل المدارس الحكومية أسبوعين بسبب الإنفلونزا المنتشرة"}).json()
    new = made["id"]
    assert made["rumor_return"][0]["claim_id"] == old  # يُفحص عند التسجيل، لا عند الفحص القادم
    assert admin.post("/api/campaigns/rumor-return", json={"claim_id": new}).json()["matches"][0]["claim_id"] == old
    db = next(get_db())
    assert scan_returns(db) == 0  # كل ادّعاء يُفحص مرة واحدة (فُحص عند تسجيله)
    db.close()
    notes = admin.get("/api/me/notifications").json()
    items = notes["items"] if isinstance(notes, dict) else notes
    assert any("عادت شائعة" in n["text"] and f"/claims/{new}" in (n["text"] + str(n.get("link"))) for n in items)


def test_rumor_return_permission(admin, make_client):
    r, _ = invite_user(admin, make_client, "r@example.com", ["researcher"])
    assert r.post("/api/campaigns/rumor-return", json={"text": "نص للتجربة طويل بما يكفي"}).status_code == 200  # monitor.view
    t, _ = invite_user(admin, make_client, "t@example.com", ["trainee"])
    assert t.post("/api/campaigns/rumor-return", json={"text": "نص للتجربة طويل بما يكفي"}).status_code == 403
    assert t.get("/api/campaigns").status_code == 403
    assert make_client().post("/api/campaigns/rumor-return", json={"text": "x"}).status_code == 401


# ---------- «أرسل إلى المرصد» ----------

def _token(c, name="متصفح المكتب", days=90):
    r = c.post("/api/me/share-tokens", json={"name": name, "expires_days": days})
    assert r.status_code == 200, r.text
    return r.json()


def test_personal_token_lifecycle(admin, make_client):
    t = _token(admin)
    assert t["token"].startswith("mrs_") and t["scopes"] == ["share.send"] and t["active"] and "لن يظهر" in t["note"]
    lst = admin.get("/api/me/share-tokens").json()
    assert lst["allowed"] and [x["id"] for x in lst["tokens"]] == [t["id"]] and "token" not in lst["tokens"][0]
    # مخزّن مُجزّأ فقط
    from marsad.db import get_db
    from marsad.models.org import ApiToken

    db = next(get_db())
    row = db.get(ApiToken, t["id"])
    assert row.token_hash != t["token"] and t["token"] not in row.token_hash
    db.close()
    assert admin.post("/api/me/share-tokens", json={"name": "", "expires_days": 90}).status_code == 422
    assert admin.post("/api/me/share-tokens", json={"name": "س", "expires_days": 1000}).status_code == 422
    # مستخدم آخر لا يرى رمز غيره ولا يلغيه
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert j.get("/api/me/share-tokens").json()["tokens"] == []
    assert j.delete(f"/api/me/share-tokens/{t['id']}").status_code == 404
    hdr = {"Authorization": f"Bearer {t['token']}"}
    assert make_client().get("/api/share/ping", headers=hdr).json()["ok"]
    assert admin.delete(f"/api/me/share-tokens/{t['id']}").json()["revoked"]
    assert make_client().get("/api/share/ping", headers=hdr).status_code == 401


def test_personal_token_scope_is_share_only(admin, make_client):
    t = _token(admin)
    c = make_client()
    hdr = {"Authorization": f"Bearer {t['token']}"}
    assert c.get("/api/v1/claims", headers=hdr).status_code == 403  # ليس رمز الواجهة البرمجية العامة
    assert c.post("/api/v1/claims", json={"text": "نص طويل بما يكفي للادعاء"}, headers=hdr).status_code == 403
    assert c.get("/api/claims", headers=hdr).status_code == 401  # ولا يفتح جلسة
    # رمز الواجهة العامة لا يرسل إلى المرصد
    org = admin.post("/api/api-access/tokens", json={"name": "نظام", "scopes": ["claims.write"]}).json()
    assert c.post("/api/share/receive", json={"text": "نص طويل بما يكفي"}, headers={"Authorization": f"Bearer {org['token']}"}).status_code == 403


def test_no_share_token_without_claim_permission(admin, make_client):
    v, _ = invite_user(admin, make_client, "v@example.com", ["researcher"])
    r = v.post("/api/me/share-tokens", json={"name": "هاتفي", "expires_days": 30})
    assert r.status_code == 403 and "إنشاء ادّعاء" in r.json()["detail"]


def test_receive_selection_page_and_file(admin, make_client, monkeypatch):
    t = _token(admin)
    ext = make_client()
    hdr = {"Authorization": f"Bearer {t['token']}", "X-Marsad": ""}
    # نص محدد من صفحة: ادّعاء جديد والأصل محفوظ
    r = ext.post("/api/share/receive", headers=hdr, json={"kind": "selection", "text": "الحكومة ترفع سعر الخبز إلى دينار للرغيف ابتداءً من الغد",
                                                          "url": "https://news.example/a?x=1", "title": "خبر عن الخبز"})
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    c = admin.get(f"/api/claims/{cid}").json()
    assert "سعر الخبز" in c["text"] and any(e["url"] == "https://news.example/a?x=1" for e in c["evidence"])
    from marsad.db import get_db
    from marsad.models.claims import Claim

    db = next(get_db())
    row = db.get(Claim, cid)
    assert row.origin == "share" and row.meta["shared"]["kind"] == "selection" and row.meta["shared"]["title"] == "خبر عن الخبز"
    assert row.created_by is not None and row.meta.get("return_checked")
    db.close()
    # صفحة بلا نص: عنوانها يكفي
    r = ext.post("/api/share/receive", headers=hdr, json={"kind": "page", "title": "فيديو", "url": "https://news.example/v"})
    assert r.status_code == 201 and "أُرسلت للتحقق" in r.json()["text"]
    # صورة مرفوعة (multipart): تصل إلى المختبر دليلًا
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 10, 10)).save(buf, "PNG")
    r = ext.post("/api/share/receive", headers=hdr, data={"kind": "image", "title": "صورة متداولة عن الحريق في السوق"},
                 files={"files": ("fire.png", buf.getvalue(), "image/png")})
    assert r.status_code == 201, r.text
    ev = admin.get(f"/api/claims/{r.json()['id']}").json()["evidence"]
    assert any(e["kind"] == "file" and e["sha256"] for e in ev)
    # صورة من رابط: تُجلب عبر الجالب الآمن، وإن تعذّر يبقى رابطها دليلًا
    from marsad import share

    monkeypatch.setattr(share, "_fetch_image", lambda url: None)
    r = ext.post("/api/share/receive", headers=hdr, json={"kind": "image", "image_url": "https://img.example/a.jpg", "url": "https://news.example/p"})
    ev = admin.get(f"/api/claims/{r.json()['id']}").json()["evidence"]
    assert any(e["url"] == "https://img.example/a.jpg" for e in ev)
    # أخطاء مفهومة
    assert ext.post("/api/share/receive", headers=hdr, json={}).status_code == 422
    assert ext.post("/api/share/receive", headers=hdr, data={"kind": "file"}, files={"files": ("x.exe", b"MZ\x90\x00" + b"\x00" * 100, "application/octet-stream")}).status_code == 422
    assert ext.post("/api/share/receive", headers=hdr, content=b"[1,2]", ).status_code == 422
    assert ext.post("/api/share/receive", json={"text": "بلا رمز"}).status_code in (401, 403)
    audit = admin.get("/api/admin/audit?action=share.receive").json()
    assert audit


def test_receive_flags_rumor_return(admin, make_client):
    from marsad.db import get_db

    db = next(get_db())
    _judged(db, "وزارة التربية تقرر تعطيل المدارس الحكومية أسبوعين بسبب انتشار الإنفلونزا", 60)
    db.close()
    t = _token(admin)
    r = make_client().post("/api/share/receive", headers={"Authorization": f"Bearer {t['token']}"},
                           json={"kind": "selection", "text": "التربية تقرر تعطيل المدارس الحكومية لمدة أسبوعين بسبب انتشار الانفلونزا"})
    assert r.status_code == 201 and r.json()["rumor_return"] and "حُكم عليه" in r.json()["message"]


def test_cors_only_for_extension_origin(admin, make_client):
    c = make_client()
    ok = c.options("/api/share/receive", headers={"Origin": "chrome-extension://abcdefghijklmnopabcdefghijklmnop",
                                                  "Access-Control-Request-Method": "POST"})
    assert ok.status_code == 204 and ok.headers["access-control-allow-origin"] == "chrome-extension://abcdefghijklmnopabcdefghijklmnop"
    assert "access-control-allow-credentials" not in ok.headers
    bad = c.options("/api/share/receive", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert bad.status_code == 403 and "access-control-allow-origin" not in bad.headers
    t = _token(admin)
    r = c.get("/api/share/ping", headers={"Authorization": f"Bearer {t['token']}", "Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers
    other = c.get("/api/claims", headers={"Origin": "chrome-extension://abcdefghijklmnopabcdefghijklmnop"})
    assert "access-control-allow-origin" not in other.headers  # بقية الواجهة بلا CORS


def test_pwa_files_served():
    from pathlib import Path

    pub = Path(__file__).parents[2] / "frontend" / "public"
    import json

    m = json.loads((pub / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert m["dir"] == "rtl" and m["lang"] == "ar" and m["share_target"]["method"] == "POST"
    assert m["share_target"]["enctype"] == "multipart/form-data" and m["display"] == "standalone"
    assert all((pub / i["src"].lstrip("/")).is_file() for i in m["icons"])
    sw = (pub / "sw.js").read_text(encoding="utf-8")
    assert "/api/" in sw and "share-target" in sw


def test_share_target_fallback_and_manifest_type(make_client):
    c = make_client()
    r = c.post("/share-target", data={"title": "x"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/share?nosw=1"
    import mimetypes

    assert mimetypes.guess_type("x.webmanifest")[0] == "application/manifest+json"


def test_extension_package_is_current():
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).parents[2]
    r = subprocess.run([sys.executable, str(root / "scripts" / "build_extension.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    import json
    import zipfile

    z = zipfile.ZipFile(root / "frontend" / "public" / "downloads" / "marsad-extension.zip")
    m = json.loads(z.read("manifest.json"))
    assert m["manifest_version"] == 3 and "contextMenus" in m["permissions"] and "<all_urls>" not in json.dumps(m.get("host_permissions", []))
    for name in ("popup.html", "options.html", "background.js", "common.js", "icons/icon-128.png"):
        assert name in z.namelist()
    assert 'dir="rtl"' in z.read("popup.html").decode() and 'dir="rtl"' in z.read("options.html").decode()
