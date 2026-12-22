"""Offline checks of the shared weather utility contract (utils.weather_utils) used by h_weather.

``resolve_location`` / ``parse_day_request`` are pure-local (admin divisions JSON, no network),
so they can be verified offline.
"""

from __future__ import annotations

from utils import weather_utils as w


def test_shared_admin_mapping_baoan_to_shenzhen():
    r = w.resolve_location("宝安区明天天气怎么样？")
    assert r["status"] == "ok"
    assert r["city"] == "深圳市"
    assert r["district"] == "宝安区"
    assert r["district_level"] is True
    assert r["geocode_query"] == "深圳"


def test_shared_city_normalization_strips_suffix():
    r = w.resolve_location("深圳未来三天天气如何？")
    assert r["status"] == "ok"
    assert r["city"] == "深圳市"
    assert r["geocode_query"] == "深圳"
    assert w.strip_city_suffix("深圳市") == "深圳"


def test_shared_missing_city_and_unknown_place():
    r = w.resolve_location("今天天气怎么样？")
    assert r["status"] == "clarify" and r["reason"] == "missing_city"
    assert r["message"] == "请问你想查询哪个城市或区的天气？"

    r = w.resolve_location("火星的天气怎么样？")
    assert r["status"] == "none"
    assert "未能识别" in r["message"]


def test_shared_day_parsing_future_three_days_starts_tomorrow():
    assert w.parse_day_request("明天")["offsets"] == [1]
    assert w.parse_day_request("后天")["offsets"] == [2]
    assert w.parse_day_request("大后天")["offsets"] == [3]
    assert w.parse_day_request("未来三天")["offsets"] == [1, 2, 3]
    assert w.parse_day_request("未来3天")["offsets"] == [1, 2, 3]
    assert w.parse_day_request("未来7天")["status"] == "too_far"
    assert w.parse_day_request("十天后")["status"] == "too_far"
    assert w.parse_day_request("周一天气")["status"] == "unsupported"
    # default is today
    assert w.parse_day_request("深圳天气")["offsets"] == [0]


def test_shared_ambiguous_district_should_clarify():
    # CR-B-1 fixed in contract v1.5.1 (shared weather_utils): duplicate district without
    # a city must ask back with candidate cities instead of resolving to 朝阳市.
    r = w.resolve_location("朝阳区明天天气怎么样？")
    assert r["status"] == "clarify"
    assert r["reason"] == "ambiguous_district"
    assert set(r["candidates"]) >= {"北京市", "长春市"}
    assert "请问你想查询哪个城市的天气？" in r["message"]
    assert "北京市" in r["message"] and "长春市" in r["message"]


def test_shared_ambiguous_district_with_city_resolves():
    # With an explicit city the district resolves correctly.
    r2 = w.resolve_location("北京市朝阳区明天天气")
    assert r2["status"] == "ok" and r2["city"] == "北京市" and r2["district"] == "朝阳区"
    r3 = w.resolve_location("长春市朝阳区明天天气")
    assert r3["status"] == "ok" and r3["city"] == "长春市" and r3["district"] == "朝阳区"
