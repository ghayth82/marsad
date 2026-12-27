"""فحوص انحدار لتجربة الاستخدام (24 ديسمبر): طبقة «المطابقة بالمعنى» في الحملات، وصفحة قبول الدعوة، وتسمية «الشائعة»."""

from datetime import datetime, timedelta, timezone

from marsad import campaigns, semantic
from marsad.campaigns import Post
from marsad.core.arabic import count_ar

T0 = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)
# ثلاث صياغات للفكرة نفسها بلا كلمات مشتركة تكفي «شبه النسخ» الحرفي
TEXTS = ["الحكومة قررت رفع ثمن رغيف الخبز ابتداء من صباح الغد في عمان والزرقاء",
         "اعتبارا من بكرة الخبز رح يصير اغلى بكثير على المواطنين بكل المحافظات",
         "خبر عاجل زيادة تسعيرة المخابز رسميا يوم الاحد القادم حسب مصادر مطلعة"]


def _posts():
    return [Post(i + 1, f"acct{i}", "x", "social", "", f"https://x/{i}", T0 + timedelta(minutes=10 * i), t) for i, t in enumerate(TEXTS)]


def test_detect_stays_pure_without_db():
    assert campaigns.detect(_posts(), 6, 3) == []


def test_semantic_layer_groups_same_idea_when_feature_on(monkeypatch):
    calls = []

    def fake(db, texts, threshold=None):
        calls.append(len(texts))
        return [(0, 1, 0.91), (1, 2, 0.88)]

    monkeypatch.setattr(semantic, "near_duplicate_pairs", fake)
    found = campaigns.detect(_posts(), 6, 3, db=object())
    assert calls and len(found) == 1
    c = found[0]
    assert c["tier"] == "near" and sorted(c["accounts"]) == ["acct0", "acct1", "acct2"]


def test_semantic_layer_off_returns_nothing(monkeypatch):
    monkeypatch.setattr(semantic, "near_duplicate_pairs", lambda db, texts, threshold=None: [])
    assert campaigns.detect(_posts(), 6, 3, db=object()) == []


def test_semantic_pairs_respect_window_and_same_account(monkeypatch):
    ps = _posts()
    ps[2] = Post(3, "acct0", "x", "social", "", "u", T0 + timedelta(minutes=20), TEXTS[2])  # الحساب نفسه
    monkeypatch.setattr(semantic, "near_duplicate_pairs", lambda db, texts, threshold=None: [(0, 1, 0.9), (1, 2, 0.9)])
    assert campaigns.detect(ps, 6, 3, db=object()) == []  # حسابان فقط


def test_semantic_failure_never_breaks_scan(monkeypatch):
    def boom(db, texts, threshold=None):
        raise RuntimeError("model missing")

    monkeypatch.setattr(semantic, "near_duplicate_pairs", boom)
    assert campaigns.detect(_posts(), 6, 3, db=object()) == []


def test_rumor_word_forms():
    assert count_ar(1, "claim") == "شائعة واحدة" and count_ar(2, "claim") == "شائعتان"
    assert count_ar(3, "claim") == "3 شائعات" and count_ar(11, "claim") == "11 شائعة"


def test_invite_info_tells_only_if_learner(admin, make_client):
    r = admin.post("/api/admin/users", json={"email": "st@example.com", "full_name": "st", "roles": [{"key": "trainee"}]})
    assert r.status_code == 200, r.text
    c = make_client()
    assert c.post("/api/invite/info", json={"token": r.json()["invite_token"]}).json()["learner"] is True  # ومعه الاسم الذي كتبه المدير (r2 P3-2)
    r2 = admin.post("/api/admin/users", json={"email": "jr@example.com", "full_name": "jr", "roles": [{"key": "journalist"}]})
    assert c.post("/api/invite/info", json={"token": r2.json()["invite_token"]}).json()["learner"] is False
    assert c.post("/api/invite/info", json={"token": "nope"}).json() == {"learner": False}
