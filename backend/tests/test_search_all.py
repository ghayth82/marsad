"""البحث العام: كل الأنواع مجمّعة، وكل نوع حسب صلاحية المستخدم، والتحقيقات لأعضائها فقط."""

from __future__ import annotations

from tests.conftest import invite_user


def _seed_item(title: str) -> int:
    from marsad.db import get_db
    from marsad.models.monitoring import Item, Outlet, Source
    from marsad.text import normalize_ar

    db = next(get_db())
    o = Outlet(name="صحيفة التجربة")
    db.add(o)
    db.flush()
    s = Source(outlet_id=o.id, url="https://example.com/feed", kind="rss", title="صحيفة التجربة")
    db.add(s)
    db.flush()
    i = Item(source_id=s.id, outlet_id=o.id, url="https://example.com/a", title=title, text=title, norm=normalize_ar(title))
    db.add(i)
    db.commit()
    iid = i.id
    db.close()
    return iid


def test_search_all_groups_by_type_and_respects_permissions(admin, make_client):
    iid = _seed_item("ارتفاع أسعار الأدوية في الصيدليات")
    cid = admin.post("/api/claims", json={"text": "أسعار الأدوية ارتفعت خمسين بالمئة هذا الشهر"}).json()["id"]
    case = admin.post("/api/cases", json={"title": "ملف أسعار الأدوية المستوردة"}).json()["id"]

    r = admin.get("/api/search/all", params={"q": "اسعار الادويه"}).json()  # دون همزات وبهاء
    groups = {g["key"]: g for g in r["groups"]}
    assert [x["id"] for x in groups["items"]["items"]] == [iid]
    assert groups["items"]["items"][0]["link"] == f"/live?item={iid}"
    assert groups["claims"]["items"][0]["link"] == f"/claims/{cid}"
    assert groups["cases"]["items"][0] == {**groups["cases"]["items"][0], "id": case, "link": f"/cases/{case}"}
    assert groups["items"]["label"] == "أخبار" and r["total"] >= 3

    # الصحفي يرى الأخبار والادّعاءات، لكن لا يرى تحقيقًا ليس عضوًا فيه
    sara, _ = invite_user(admin, make_client, "sara@example.com", ["journalist"])
    keys = {g["key"] for g in sara.get("/api/search/all", params={"q": "الأدوية"}).json()["groups"]}
    assert {"items", "claims"} <= keys and "cases" not in keys

    # المتدرّب لا يرى شيئًا من الأخبار ولا الادّعاءات
    trainee, _ = invite_user(admin, make_client, "t@example.com", ["trainee"])
    assert trainee.get("/api/search/all", params={"q": "الأدوية"}).json()["groups"] == []

    # لا نتائج، وطلب فارغ
    assert admin.get("/api/search/all", params={"q": "كلمةغيرموجودةأبدًا"}).json() == {"q": "كلمةغيرموجودةأبدًا", "groups": [], "total": 0}
    assert admin.get("/api/search/all").json()["groups"] == []


def test_arabic_prefixes_and_sources_in_global_search(admin):
    """«المدارس» تجد «للمدارس» و«بالمدارس»، والمصادر والجهات تظهر في البحث العام."""
    from marsad.text import search_terms, strip_prefix

    assert strip_prefix("للمدارس") == strip_prefix("المدارس") == strip_prefix("بالمدارس") == strip_prefix("والمدارس") == "مدارس"
    assert strip_prefix("فالمدارس") == strip_prefix("كالمدارس") == "مدارس"
    assert strip_prefix("وزير") == "وزير" and strip_prefix("بيان") == "بيان"  # حرف واحد لا يُحذف من كلمة قصيرة
    assert search_terms("المدارس الحكومية") == ["مدارس", "حكوميه"]
    iid = _seed_item("عطلة للمدارس الحكومية يوم الأحد")
    cid = admin.post("/api/claims", json={"text": "إغلاق بالمدارس الخاصة بسبب الثلوج"}).json()["id"]
    r = admin.get("/api/search/all", params={"q": "المدارس"}).json()
    groups = {g["key"]: g for g in r["groups"]}
    assert iid in [x["id"] for x in groups["items"]["items"]]
    assert cid in [x["id"] for x in groups["claims"]["items"]]
    assert admin.get("/api/claims", params={"q": "والمدارس"}).status_code == 200
    # المصادر والجهات: بالاسم وبالرابط
    r = admin.get("/api/search/all", params={"q": "صحيفة التجربة"}).json()
    src = next(g for g in r["groups"] if g["key"] == "sources")
    assert src["label"] == "مصادر وجهات" and src["items"][0]["title"] == "صحيفة التجربة"
    assert src["items"][0]["sub"] == "مصدر واحد" and src["items"][0]["link"].startswith("/sources?outlet=")
    assert any(g["key"] == "sources" for g in admin.get("/api/search/all", params={"q": "example.com"}).json()["groups"])
