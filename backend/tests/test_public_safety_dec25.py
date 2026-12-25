"""الصفحات العامة وخصوصية ما يُنشر (25 ديسمبر، الجولة الثالثة — K1): r5 B1–B13، وr2 B1/B7/B9/B10/B11، وr3 B1/B2."""

from __future__ import annotations

import pytest

from tests.conftest import invite_user
from tests.test_tools import approve


def _claim(c, text="صورة لفيضان في وسط عمّان اليوم", **kw):
    r = c.post("/api/claims", json={"text": text, **kw})
    assert r.status_code == 200, r.text
    return r.json()["id"]


# ---------- r3 B2: الملك والشوارع والمستشفيات والجامعات لا تصير «مواطن» ----------

@pytest.mark.parametrize("text", [
    "قال الملك عبدالله الثاني إن الأردن بخير",
    "نقل المصاب إلى مستشفى الأمير حمزة",
    "أغلق شارع وصفي التل بسبب الأمطار",
    "طلاب جامعة الحسين بن طلال في معان",
    "نور الشمس قوي اليوم",
    "عادل الجو اليوم",
    "مدرسة خالد بن الوليد مغلقة",
    "قال ولي العهد الأمير الحسين إن المشروع يبدأ",
])
def test_public_names_and_places_are_not_private_people(text):
    from marsad.observatory import privacy, public_out

    assert privacy.scan(text) == []
    assert "مواطن" not in public_out.clean(None, None, text)


def test_private_people_still_flagged():
    from marsad.observatory import privacy

    assert [f["text"] for f in privacy.scan("قال المواطن أحمد سليم الخطيب إن الجسر انهار")] == ["أحمد سليم الخطيب"]
    assert [f["text"] for f in privacy.scan("وصل سامي العمري إلى دوار الداخلية")] == ["سامي العمري"]
    assert privacy.scan("اتصل بنا الشاب محمد العمري من مستشفى البشير")


# ---------- r3 B1: فحص الخصوصية لشائعة دون حكم ----------

def test_privacy_panel_without_verdict(admin):
    cid = _claim(admin, "قال المواطن سامي العمري إن المدارس مغلقة غدًا")
    r = admin.get(f"/api/claims/{cid}/privacy")
    assert r.status_code == 200, r.text
    assert r.json()["suspects"]
