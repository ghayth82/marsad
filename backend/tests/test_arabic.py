"""العدد والمعدود واسم المنطقة الزمنية بالعربية في الخادم (نظير countAr في الواجهة)."""

from marsad.core.arabic import count_ar, date_ar, tz_ar


def test_count_ar_all_ranges():
    c = lambda n: count_ar(n, "source")  # noqa: E731
    assert c(0) == "لا مصادر"
    assert c(1) == "مصدر واحد" and c(2) == "مصدران"
    assert c(3) == "3 مصادر" and c(10) == "10 مصادر"
    assert c(11) == "11 مصدرًا" and c(99) == "99 مصدرًا"
    assert c(100) == "100 مصدر" and c(102) == "102 مصدر" and c(103) == "103 مصادر" and c(111) == "111 مصدرًا"
    assert c(1500) == "1,500 مصدر"
    assert count_ar(1, "item") == "خبر واحد" and count_ar(5, "item") == "5 أخبار" and count_ar(0, "item") == "لا أخبار"
    assert count_ar(7, "day") == "7 أيام" and count_ar(30, "day") == "30 يومًا"
    assert count_ar(3, "claim") == "3 ادّعاءات" and count_ar(1, "verdict") == "حكم واحد"
    assert count_ar(0, "post", zero="لم يُنشر شيء") == "لم يُنشر شيء"
    assert count_ar(None, "item") == ""


def test_tz_and_date():
    from datetime import date

    assert tz_ar("Asia/Amman") == "عمّان" and tz_ar("Africa/Cairo") == "القاهرة"
    assert tz_ar("Pacific/Fiji") == "Pacific/Fiji"  # غير المعروف باسمه
    assert date_ar(date(2026, 12, 8)) == "8/12/2026"


def test_report_texts_use_correct_counting():
    from marsad.reports.core import sources_line, summary_text

    c = {"kind": "morning", "items": 5, "claims": {"new_count": 3, "verdicts": [{}], "returns": []},
         "rising_stories": [{"title": "قصة", "outlets": 1}], "sources": {"error": 0}}
    t = summary_text(c)
    assert "5 مادة" not in t and "الأخبار الجديدة: 5" in t and "3 ادّعاء جديد" not in t and "1 حكم" not in t and "(مصدر واحد)" in t
    line = sources_line({"total": 1, "ok": 0, "error": 0, "new": 1, "paused": 0})
    assert "مصدر واحد" in line and "0 تعمل" not in line and "1 مصادر" not in line
    assert sources_line({"total": 0}) == "لا مصادر مفعّلة بعد."


def test_team_engine_cost_only_for_engine_managers(admin, make_client):
    from tests.conftest import invite_user

    assert "engine_cost_usd" in admin.get("/api/stats").json().get("team", {"engine_cost_usd": 0})
    ed, _ = invite_user(admin, make_client, "ed2@example.com", ["editor"])
    team = ed.get("/api/stats").json().get("team")
    assert team is None or "engine_cost_usd" not in team
    sched = admin.get("/api/reports").json()["schedule"]
    assert sched["tz_label"] == "عمّان"
