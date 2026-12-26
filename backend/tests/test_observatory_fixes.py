"""إصلاحات المرصد العام والإرسال (الفريق ف6): عودة الشائعة، النشرة، المراجعة الثنائية، المكان والموضوع، المواسم،
الحملات الضخمة، «كيف تحققنا»، الإرسال إلى المرصد ودفتر المصادر."""

from __future__ import annotations

import random
from datetime import timedelta

from marsad.db import utcnow
from tests.conftest import invite_user


def _db():
    from marsad.db import get_db

    return next(get_db())


def _verdict(c, cid, label="مفبرك", grade="مؤشر قوي"):
    r = c.post(f"/api/claims/{cid}/verdict", json={"label": label, "evidence_grade": grade, "explanation": "شرح كافٍ للحكم المقترح هنا."})
    assert r.status_code == 200, r.text


def _age(cid, days):
    from marsad.models.claims import Verdict

    db = _db()
    for v in db.query(Verdict).filter(Verdict.claim_id == cid, Verdict.status == "approved"):
        v.approved_at = utcnow() - timedelta(days=days)
    db.commit()
    db.close()


def _outlet_items(texts, kind="news", name="موقع"):
    from marsad.models.monitoring import Item, Outlet, Source
    from marsad.text import normalize_ar

    db = _db()
    o = Outlet(name=f"{name}{random.random()}", kind=kind)
    db.add(o)
    db.flush()
    src = Source(outlet_id=o.id, url=f"https://n.example/{random.random()}", kind="rss")
    db.add(src)
    db.flush()
    ids = []
    for t in texts:
        it = Item(source_id=src.id, outlet_id=o.id, url=f"https://n.example/{random.random()}", title=t[:90], text=t, norm=normalize_ar(t),
                  captured_at=utcnow(), published_at=utcnow())
        db.add(it)
        db.flush()
        ids.append(it.id)
    db.commit()
    db.close()
    return ids


def _match(ids):
    from marsad.claims.core import match_item
    from marsad.models.monitoring import Item

    db = _db()
    for i in ids:
        match_item(db, db.get(Item, i))
    db.commit()
    db.close()


RUMOR = "صورة لانهيار جسر عبدون في عمّان صباح اليوم وإغلاق الطريق بالكامل أمام السيارات"


def _approved(admin, ed, text=RUMOR):
    cid = admin.post("/api/claims", json={"text": text}).json()["id"]
    _verdict(admin, cid)
    assert ed.post(f"/api/claims/{cid}/approve", json={}).status_code == 200
    return cid


# ---------- T3#1: النفي ليس عودة، والعودة بعد 30 يومًا، وتنبيه واحد ----------

def test_official_denial_is_not_a_rumor_return(admin, make_client):
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    cid = _approved(admin, ed)
    _age(cid, 40)
    ids = _outlet_items([f"وزارة الأشغال تنفي: {RUMOR} غير صحيح"] * 2, name="صحيفة")
    ids += _outlet_items([f"بيان: {RUMOR}"], kind="official", name="جهة رسمية")
    _match(ids)
    c = admin.get(f"/api/claims/{cid}").json()
    # النفي لا ينشر الشائعة: لا عودة ولا ظهور، بل اقتراح «البيان الرسمي» على البطاقة (24 ديسمبر، J2).
    # مادة الجهة الرسمية التي تكرر الادّعاء نفسه دون نفي ليست نفيًا (25 ديسمبر، K3): ظهور وتنبيه «كرّر قائلها»، لا «عودة شائعة»
    assert c["returns"] == 0 and c["appearances"] == 1
    assert {s["item_id"] for s in c["official_suggestions"]} == set(ids)
    alerts = admin.get("/api/rumors/alerts").json()
    assert len(alerts) == 1 and "كرّر قائلها" in alerts[0]["text"]


def test_fresh_verdict_is_not_a_return_and_one_alert_per_claim(admin, make_client):
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    cid = _approved(admin, ed)
    _match(_outlet_items([f"شاهد {RUMOR}"]))  # حكم اليوم: ظهور لا عودة
    assert admin.get(f"/api/claims/{cid}").json()["returns"] == 0
    _age(cid, 35)
    _match(_outlet_items([f"شاهد {RUMOR} الآن"] * 4, name="قناة"))
    c = admin.get(f"/api/claims/{cid}").json()
    assert c["returns"] == 4
    assert len(admin.get("/api/rumors/alerts").json()) == 1  # تنبيه واحد للادّعاء مهما تكرر


# ---------- النشرة ----------

def test_bulletin_returns_unverified_cap_and_clean_text(admin, make_client):
    from marsad.models.claims import Claim

    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    old = _approved(admin, ed, "وزارة التربية تقرر تعطيل المدارس الحكومية أسبوعين بسبب انتشار الإنفلونزا")
    _age(old, 45)
    new = admin.post("/api/claims", json={"text": "التربية تقرر تعطيل المدارس الحكومية أسبوعين بسبب الإنفلونزا المنتشرة"}).json()
    assert new["rumor_return"][0]["claim_id"] == old
    # 20 حكمًا هذا الأسبوع، أحدها بروابط ورموز تعبيرية
    for k in range(20):
        _approved(admin, ed, f"ادّعاء رقم {k} عن قرار حكومي جديد 🚨🚨 https://t.me/x/{k} يخص المواطنين")
    unv = admin.post("/api/claims", json={"text": "إغلاق جميع المدارس في الكرك الأسبوع القادم"}).json()["id"]
    db = _db()
    from marsad.models.claims import ClaimItem
    ids = _outlet_items(["إغلاق المدارس في الكرك"] * 3)
    for i in ids:
        db.add(ClaimItem(claim_id=unv, item_id=i, kind="appearance"))
    db.commit()
    db.close()
    b = admin.post("/api/observatory/bulletins", json={}).json()
    secs = {s["key"]: s["body"] for s in b["sections"]}
    assert "تعطيل المدارس" in secs["returns"] and "عادت مرة واحدة" in secs["returns"]
    assert "إغلاق جميع المدارس" not in str(b["sections"]) and b["data"]["unverified_spread"][0]["id"] == unv
    assert secs["verdicts"].count("\n- ") <= 16 and "غيرها في سجل المرصد" in secs["verdicts"]
    assert "http" not in secs["verdicts"] and "🚨" not in secs["verdicts"]
    db = _db()
    assert db.get(Claim, unv) is not None
    db.close()


def test_bulletin_four_eyes_stale_approve_existing_draft_and_title(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    ed2, _ = invite_user(admin, make_client, "ed2@example.com", ["editor"])
    b = ed.post("/api/observatory/bulletins", json={}).json()
    again = j.post("/api/observatory/bulletins", json={})
    assert again.status_code == 409 and again.json()["existing"]["id"] == b["id"]  # «توجد مسودة لهذا الأسبوع»
    b2 = j.post("/api/observatory/bulletins", json={"force": True}).json()
    assert b2["title"] != b["title"] and "النسخة 2" in b2["title"]
    # منشئها لا يعتمدها، ومحرر آخر يعتمد
    assert ed.post(f"/api/observatory/bulletins/{b['id']}/approve", json={}).status_code == 403
    # الاعتماد على نسخة لم يرها المعتمِد
    seen = b["updated_at"] or ""
    j.put(f"/api/observatory/bulletins/{b['id']}", json={"sections": b["sections"], "base_updated_at": seen})
    assert ed2.post(f"/api/observatory/bulletins/{b['id']}/approve", json={"base_updated_at": seen}).status_code == 409
    cur = ed2.get(f"/api/observatory/bulletins/{b['id']}").json()
    r = ed2.post(f"/api/observatory/bulletins/{b['id']}/approve", json={"base_updated_at": cur["updated_at"]})
    assert r.status_code == 200 and r.json()["status"] == "approved" and "warning" not in r.json()


def test_bulletin_single_approver_gets_warning(admin):
    b = admin.post("/api/observatory/bulletins", json={}).json()
    r = admin.post(f"/api/observatory/bulletins/{b['id']}/approve", json={})
    assert r.status_code == 200 and r.json()["status"] == "approved" and r.json()["warning"]


def test_bulletin_notification_only_for_approvers(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    r_, _ = invite_user(admin, make_client, "r@example.com", ["researcher"])
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    j.post("/api/observatory/bulletins", json={})

    def has(c):
        return any("جاهزة للمراجعة" in n["text"] for n in c.get("/api/me/notifications").json()["items"])

    assert has(ed) and not has(j) and not has(r_)


def test_bulletin_edit_strips_control_and_bidi(admin):
    b = admin.post("/api/observatory/bulletins", json={}).json()
    secs = [{"key": "a", "title": "عنوان\x00 القسم", "body": "نص‮ مقلوب\x07"}]
    r = admin.put(f"/api/observatory/bulletins/{b['id']}", json={"title": "نشرة⁦ الأسبوع", "sections": secs})
    assert r.status_code == 200
    out = r.json()
    assert out["title"] == "نشرة الأسبوع" and out["sections"][0]["title"] == "عنوان القسم" and out["sections"][0]["body"] == "نص مقلوب"


def test_howwe_four_eyes_and_plain_template(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    cid = j.post("/api/claims", json={"text": "فيديو لانهيار مبنى في الزرقاء اليوم"}).json()["id"]
    j.post(f"/api/claims/{cid}/evidence", json={"kind": "official", "title": "تواصلت مع الدفاع المدني فنفى", "grade": "مؤشر قوي"})
    j.post(f"/api/claims/{cid}/evidence", json={"kind": "file", "title": "لقطة من «clip2.mp4» عند 0:01", "grade": ""})
    j.post(f"/api/claims/{cid}/evidence", json={"kind": "link", "title": "The video was first posted in Turkey in 2021 by a news agency",
                                                "url": "https://example.com/a"})
    _verdict(j, cid, "مضلل")
    ed.post(f"/api/claims/{cid}/approve", json={})
    h = j.get(f"/api/claims/{cid}/howwe").json()
    t = h["text"]
    assert "درجة الدليل" not in t and "clip2" not in t and "Turkey" not in t
    assert "تواصلنا مع الدفاع المدني فنفى" in t and "رجعنا إلى مصدر رسمي: تواصل" not in t
    # المراجعة الثنائية: من عدّل الشرح لا يعتمده
    j.put(f"/api/claims/{cid}/howwe", json={"text": "تواصلنا مع الدفاع المدني فنفى ذلك، ووجدنا الفيديو قديمًا."})
    assert j.post(f"/api/claims/{cid}/howwe/approve", json={}).status_code == 403
    cur = ed.get(f"/api/claims/{cid}/howwe").json()
    assert ed.post(f"/api/claims/{cid}/howwe/approve", json={"base_updated_at": "2000-01-01T00:00:00"}).status_code == 409
    r = ed.post(f"/api/claims/{cid}/howwe/approve", json={"base_updated_at": cur["updated_at"]})
    assert r.status_code == 200 and r.json()["status"] == "approved"


# ---------- المكان والموضوع ----------

def test_topic_and_place_false_positives():
    from marsad.observatory.places import suggest

    for t in ("ما صحة الخبر المتداول اليوم", "طالب النائب الحكومة بالرد", "علاوة على ذلك قررت الحكومة",
              "غاز مسيل للدموع في التظاهرة", "زيارة غازي إلى القرية", "رسومات الأطفال في المعرض", "سعرات حرارية عالية"):
        assert suggest(t)["topic"] == "أخرى", t
    assert suggest("حريق كبير في مصنع")["topic"] == "الأمن"
    assert suggest("إضراب عمال النظافة")["topic"] != "أخرى"
    for t in ("المشارع الحكومية متوقفة", "الحصن المنيع للوطن", "أدر ظهرك", "العقبة أمام الحكومة كبيرة", "مسقط عمان تستضيف القمة",
              "زيارة إلى العاصمة السورية"):
        assert suggest(t)["governorate"] == "", t
    assert suggest("انقطاع الكهرباء في سحاب")["governorate"] == "عمّان"
    assert suggest("حادث سير في الأزرق")["governorate"] == "الزرقاء"
    assert suggest("حريق في البقعة")["governorate"] == "البلقاء"
    assert suggest("أمطار غزيرة في العاصمة")["governorate"] == "عمّان"
    assert suggest("القطاع الصحي يعاني")["topic"] == "الصحة"


def test_put_place_accepts_plain_spelling(admin):
    cid = admin.post("/api/claims", json={"text": "خبر عن قرار جديد في مكان ما"}).json()["id"]
    r = admin.put(f"/api/claims/{cid}/place", json={"governorate": "عمان", "topic": "صحة"})
    assert r.status_code == 200 and r.json()["governorate"] == "عمّان" and r.json()["topic"] == "الصحة"
    assert admin.put(f"/api/claims/{cid}/place", json={"governorate": "اربد"}).json()["governorate"] == "إربد"
    assert admin.put(f"/api/claims/{cid}/place", json={"governorate": "دمشق"}).status_code == 422


# ---------- المواسم ----------

def test_seasons_validate_rejects_bad_values(admin):
    ok = {"name": "موسم", "window": {"type": "months", "months": [1]}, "keywords": ["امتحان"]}
    assert admin.post("/api/observatory/seasons", json=ok).status_code == 200
    bad = [
        {**ok, "window": {"type": "months", "months": [13]}},
        {**ok, "window": {"type": "hijri", "months": [13]}},
        {**ok, "window": {"type": "hijri", "days": [[2, 1, 30]]}},  # صفر 29 يومًا
        {**ok, "window": {"type": "hijri", "days": [[9, 10, 5]]}},
        {**ok, "window": {"type": "dates", "ranges": [{"from": "1800-01-01", "to": "1800-01-05"}]}},
        {**ok, "keywords": ["؟؟", "..."]},
    ]
    for b in bad:
        r = admin.post("/api/observatory/seasons", json=b)
        assert r.status_code == 422, (b, r.text)
        assert any("؀" <= ch <= "ۿ" for ch in r.json()["detail"])
    assert admin.post("/api/observatory/seasons", json={**ok, "window": {"type": "hijri", "days": [[12, 8, 30]]}}).status_code == 200


# ---------- الحملات ----------

def test_mass_campaign_500_accounts_detected():
    from marsad.campaigns import Post, detect

    base = "عاجل: قرار رسمي بتعطيل الدوام في جميع الوزارات والمؤسسات العامة غدًا بسبب الأحوال الجوية، انشروا الخبر"
    t0 = utcnow() - timedelta(hours=5)
    posts = [Post(i, f"bot{i}", "x", "social", "", "u", t0 + timedelta(seconds=20 * i), base) for i in range(500)]
    out = detect(posts, window_hours=6, min_accounts=3, similarity=0.6)
    assert out and len(out[0]["accounts"]) >= 490


def test_span_genitive_and_campaign_scan_permission(admin, make_client):
    from marsad.campaigns import span_text
    from marsad.core.arabic import count_ar

    assert span_text(120, True) == "ساعتين" and span_text(120) == "ساعتان" and span_text(2, True) == "دقيقتين"
    assert count_ar(3, "hour", genitive=True) == "3 ساعات"
    r_, _ = invite_user(admin, make_client, "r@example.com", ["researcher"])
    assert r_.post("/api/campaigns/scan").status_code == 403
    assert admin.post("/api/campaigns/scan").status_code == 200


def test_campaign_claim_uses_shared_text_and_export_note(admin):
    from marsad.models.campaigns import Campaign
    from marsad.models.monitoring import Item

    ids = _outlet_items(["خبر عاجل بشأن الدوام"])
    db = _db()
    it = db.get(Item, ids[0])
    it.text = "قرار بتعطيل الدوام الرسمي في كل المدارس يوم الأحد بسبب الثلوج المتوقعة"
    c = Campaign(first_item_id=it.id, text=it.text, item_ids=ids, items=[], accounts=["أ", "ب", "ج"], first_account="أ",
                 first_at=utcnow(), last_at=utcnow(), size=1, similarity=0.9, params={}, detected_at=utcnow(), updated_at=utcnow(),
                 note="")
    db.add(c)
    db.commit()
    camp = c.id
    db.close()
    cl = admin.post(f"/api/campaigns/{camp}/claim", json={}).json()
    claim = admin.get(f"/api/claims/{cl['id']}").json()
    assert claim["text"].startswith("قرار بتعطيل الدوام")
    admin.put(f"/api/campaigns/{camp}/status", json={"status": "reviewed", "note": "حسابات حديثة كلها"})
    t = admin.get("/api/campaigns/export", params={"fmt": "csv"}).text
    assert "ملاحظة الصحفي" in t and "حسابات حديثة كلها" in t and f"رقم {cl['id']}" in t and f"/claims/{cl['id']}" in t


# ---------- T6#2: اللقطات المفتاحية تغطي الفيديو كله مع تغيّرات مشهد كثيرة (تحقق من إصلاح ف4) ----------

def test_keyframes_cover_hour_video_with_many_cuts(tmp_path):
    import shutil
    import subprocess

    import pytest

    from marsad.labs import keyframes

    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg غير مثبت")
    src = tmp_path / "cuts.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "nullsrc=s=32x32:r=2:d=3600,geq=lum='if(mod(N\\,2)\\,235\\,16)':cb=128:cr=128",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(src)], check=True, timeout=240)
    out = keyframes.extract(src, 3600, 0.5)
    ts = [x["t"] for x in out]
    assert len(out) == keyframes.CAP and ts[0] == 0 and ts[-1] >= 3600 * 0.9


# ---------- الإرسال إلى المرصد (T1، T6) ----------

def _share_token(c):
    r = c.post("/api/me/share-tokens", json={"name": "متصفح", "expires_days": 90})
    assert r.status_code == 200, r.text
    return r.json()


def test_share_files_keep_page_url_out_of_image_url_and_download(admin, make_client):
    import io

    from PIL import Image

    t = _share_token(admin)
    ext = make_client()
    hdr = {"Authorization": f"Bearer {t['token']}"}
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), (10, 200, 10)).save(buf, "PNG")
    r = ext.post("/api/share/receive", headers=hdr, data={"kind": "image", "title": "صورة متداولة عن الفيضان في السوق",
                                                         "url": "https://news.example/article/55"},
                 files=[("files", ("a.png", buf.getvalue(), "image/png")), ("files", ("تقرير.pdf", b"%PDF-1.4 x", "application/pdf"))])
    assert r.status_code == 201, r.text
    cid = r.json()["id"]
    ev = admin.get(f"/api/claims/{cid}").json()["evidence"]
    img = next(e for e in ev if e["kind"] == "file" and (e["data"] or {}).get("media_kind") == "image")
    assert img["url"] == "" and img["data"]["page_url"] == "https://news.example/article/55" and img["data"]["image_sha"] == img["sha256"]
    pdf = next(e for e in ev if e["has_file"])
    dl = admin.get(f"/api/claims/{cid}/evidence/{pdf['id']}/file")
    assert dl.status_code == 200 and dl.content.startswith(b"%PDF") and "attachment" in dl.headers["content-disposition"]
    assert dl.headers["x-content-type-options"] == "nosniff"
    assert admin.get(f"/api/claims/{cid + 999}/evidence/{pdf['id']}/file").status_code == 404


def test_share_duplicate_warning_type_validation_and_file_limit(admin, make_client):
    t = _share_token(admin)
    ext = make_client()
    hdr = {"Authorization": f"Bearer {t['token']}"}
    body = {"kind": "selection", "text": "الحكومة ترفع سعر الخبز إلى دينار للرغيف ابتداءً من الغد في كل المحافظات"}
    first = ext.post("/api/share/receive", headers=hdr, json=body).json()
    second = ext.post("/api/share/receive", headers=hdr, json=body).json()
    assert second["similar"] and second["similar"][0]["id"] == first["id"] and "شائعة مشابهة موجودة" in second["message"]
    assert first["similar"] == []
    r = ext.post("/api/share/receive", headers=hdr, json={"kind": "selection", "text": {"x": "نص"}})
    assert r.status_code == 422 and "نصًا" in r.json()["detail"]
    files = [("files", (f"f{k}.txt", b"hello world text", "text/plain")) for k in range(7)]
    r = ext.post("/api/share/receive", headers=hdr, data={"kind": "file", "title": "ملفات كثيرة جدًا للتجربة"}, files=files)
    assert r.status_code == 413 and "5 ملفات" in r.json()["detail"]


def test_revoked_token_has_its_own_message(admin, make_client):
    t = _share_token(admin)
    admin.delete(f"/api/me/share-tokens/{t['id']}")
    r = make_client().get("/api/share/ping", headers={"Authorization": f"Bearer {t['token']}"})
    assert r.status_code == 401 and "ملغى" in r.json()["detail"]
    r = make_client().get("/api/share/ping", headers={"Authorization": "Bearer mrs_nothing"})
    assert "غير صالح" in r.json()["detail"]


def test_whatsapp_chain_junk_removed_original_kept(admin):
    from marsad.claims.parse import parse

    p = parse("عاجل جدا 🚨🚨 وزارة التربية تعلن تعطيل المدارس غدا. انشروها قبل ما تنحذف")
    assert p["clean"] == "وزارة التربية تعلن تعطيل المدارس غدا" and "دعوة لإعادة النشر" in p["removed"]
    assert parse("تحذير من منخفض جوي قوي يضرب المملكة غدًا")["clean"].startswith("تحذير من منخفض")
    c = admin.post("/api/claims", json={"text": "هام جدا!! صرف منحة 100 دينار لكل أسرة، شارك الخبر لكل من تحب ولك الأجر"}).json()
    assert c["text"] == "صرف منحة 100 دينار لكل أسرة"
    from marsad.models.claims import Claim

    db = _db()
    assert "انشر" in db.get(Claim, c["id"]).meta["intake"]["original"] or "شارك" in db.get(Claim, c["id"]).meta["intake"]["original"]
    db.close()


def test_bidi_controls_stripped_from_claim_text(admin):
    c = admin.post("/api/claims", json={"text": "قرار جديد ‮برفع‬ أسعار الخبز في عمّان غدًا"}).json()
    assert "‮" not in c["text"] and "‬" not in c["text"]


def test_head_requests_supported(make_client, tmp_path, monkeypatch):
    from marsad.main import create_app
    from tests.conftest import Client

    d = tmp_path / "dist"
    (d / "assets").mkdir(parents=True)
    (d / "index.html").write_text("<!doctype html><title>x</title>", encoding="utf-8")
    (d / "sw.js").write_text("// sw", encoding="utf-8")
    c = Client(create_app(static_dir=d))
    assert c.head("/").status_code == 200 and c.head("/sw.js").status_code == 200 and c.head("/claims/3").status_code == 200


def test_pending_verdict_notifications_resolved_after_decision(admin, make_client):
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    ed, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    cid = j.post("/api/claims", json={"text": "قرار بإغلاق جسر عبدون أسبوعًا كاملًا للصيانة"}).json()["id"]
    _verdict(j, cid)

    def pending(c):
        return [n for n in c.get("/api/me/notifications").json()["items"]
                if "ينتظر اعتمادك" in n["text"] and f"/claims/{cid}" in (n["text"] + str(n["link"]))]

    assert pending(ed) and not pending(ed)[0]["read"]
    assert ed.post(f"/api/claims/{cid}/approve", json={}).status_code == 200
    left = pending(ed)
    assert left and all(n["read"] for n in left)


def test_radar_shows_surface_words():
    from marsad.claims.core import radar
    from marsad.models.monitoring import Item, Outlet, Source

    db = _db()
    o = Outlet(name="و")
    db.add(o)
    db.flush()
    s = Source(outlet_id=o.id, url="https://r.example", kind="rss")
    db.add(s)
    db.flush()
    now = utcnow()
    for k in range(6):
        db.add(Item(source_id=s.id, outlet_id=o.id, url=f"https://r.example/{k}", title=f"تعطيل دوام المدارس يوم الأحد {k}",
                    text="", captured_at=now - timedelta(minutes=10 * k)))
    db.commit()
    rows = radar(db, now=now)
    db.close()
    labels = {r["label"] for r in rows}
    assert labels and not any(lb in ("ترب دوام", "يوم احدا") for lb in labels)
    assert any("دوام" in lb and " " in lb for lb in labels) or "المدارس" in labels or "دوام" in labels


# ---------- دفتر المصادر وطلبات المعلومات ----------

def test_vcard_quoted_printable_uri_tel_and_round_trip():
    from marsad.desk.contacts import parse_vcard, vcard

    raw = ("BEGIN:VCARD\r\nVERSION:2.1\r\nN;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:=D8=A3=D8=AD=D9=85=D8=AF;=D8=B3=\r\n=D8=A7=D9=85=D9=8A\r\n"
           "TEL;VALUE=uri:tel:+962791234567\r\nEND:VCARD\r\n").encode()
    c = parse_vcard(raw)[0]
    assert c["name"] == "سامي أحمد" and c["methods"] == [{"kind": "phone", "value": "+962791234567"}]
    d = {"name": "منى", "methods": [{"kind": "whatsapp", "value": "+962790000000"}, {"kind": "telegram", "value": "@mona"},
                                   {"kind": "address", "value": "عمّان, الشميساني"}]}
    back = parse_vcard(vcard(d).encode())[0]["methods"]
    assert back == d["methods"]


def test_contacts_csv_huge_cell_is_plain_422(admin):
    big = "الاسم,ملاحظات\nسامي," + "ا" * 200_000 + "\n"
    r = admin.post("/api/contacts/import", files={"file": ("c.csv", big.encode(), "text/csv")})
    assert r.status_code in (200, 422) and r.status_code != 500
    bad = 'الاسم,ملاحظات\nسامي,"' + "ب" * 9_000_000 + "\n"
    r = admin.post("/api/contacts/import", files={"file": ("c.csv", bad.encode(), "text/csv")})
    assert r.status_code in (413, 422) and any("؀" <= ch <= "ۿ" for ch in r.json()["detail"])


def test_foi_attachment_rejects_executables(admin):
    r = admin.post("/api/foi", json={"authority": "وزارة المالية", "subject": "بيانات الموازنة 2026", "submitted_at": utcnow().date().isoformat()})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    up = admin.post(f"/api/foi/{rid}/attachments", files={"file": ("setup.exe", b"MZ\x90\x00" + b"\x00" * 100, "application/octet-stream")})
    assert up.status_code == 422 and "تنفيذي" in up.json()["detail"]


def test_sqlite_locked_is_plain_503(tmp_path, app_env):
    from sqlalchemy.exc import OperationalError

    from marsad.main import create_app
    from tests.conftest import Client

    app = create_app(static_dir=tmp_path / "none")

    @app.get("/api/_locked_probe")
    def probe():
        raise OperationalError("INSERT", {}, Exception("database is locked"))

    r = Client(app, raise_server_exceptions=False).get("/api/_locked_probe")
    assert r.status_code == 503 and "مشغول" in r.json()["detail"]


def test_bulletin_draft_export_only_for_editors(admin, make_client):
    r_, _ = invite_user(admin, make_client, "r@example.com", ["researcher"])
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    b = admin.post("/api/observatory/bulletins", json={}).json()
    for fmt in ("text", "docx", "print"):
        assert r_.get(f"/api/observatory/bulletins/{b['id']}/export", params={"fmt": fmt}).status_code == 403
    assert j.get(f"/api/observatory/bulletins/{b['id']}/export", params={"fmt": "text"}).status_code == 200
    admin.post(f"/api/observatory/bulletins/{b['id']}/approve", json={})
    assert r_.get(f"/api/observatory/bulletins/{b['id']}/export", params={"fmt": "text"}).status_code == 200


def test_share_token_name_cleaned(admin):
    r = admin.post("/api/me/share-tokens", json={"name": "هاتفي\x00‮ المكتب", "expires_days": 30})
    assert r.status_code == 200 and r.json()["name"] == "هاتفي المكتب"


def test_contacts_list_2000_fast(admin):
    import time

    from marsad.desk.contacts import enc
    from marsad.models import User
    from marsad.models.desk import Contact

    db = _db()
    uid = db.query(User).order_by(User.id).first().id
    for i in range(2002):
        db.add(Contact(owner_id=uid, data_enc=enc({"name": f"سامي {i}", "field": "الصحة", "methods": [], "notes": "ملاحظة", "reliability": 3})))
    db.commit()
    db.close()
    admin.get("/api/contacts", params={"limit": 50})
    t = time.time()
    r = admin.get("/api/contacts", params={"limit": 50, "q": "سامي 19"})
    took = time.time() - t
    assert r.status_code == 200 and r.json()["total"] > 100 and len(r.json()["contacts"]) == 50
    assert took < 2.5, took
