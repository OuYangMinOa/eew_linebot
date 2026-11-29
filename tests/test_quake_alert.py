"""速報內容：震度的寫法、顏色分級、預估震度、S 波抵達時間（跟 ouyang.app 地震頁同一套算法）"""

from datetime import datetime

import pytest

from eew_linebot.models import EEWData
from eew_linebot.quake.alert import (
    SOURCES,
    TAIPEI,
    build_alert,
    estimate_intensity,
    intensity_level,
    intensity_value,
    normalize_intensity,
    origin_datetime,
    sample_alert,
    summary,
)

NOW = datetime(2026, 11, 29, 14, 3, 0, tzinfo=TAIPEI)


def make_eew(**kwargs) -> EEWData:
    defaults = dict(
        event_id="1",
        report_time="2026-11-29 14:02:50",
        origin_time="2026-11-29 14:02:40",
        hypocenter="花蓮縣近海",
        latitude=23.92,
        longitude=121.59,
        magnitude=6.4,
        depth=15,
        max_intensity="5弱",
        serial=3,
    )
    defaults.update(kwargs)
    return EEWData(**defaults)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("5-", "5弱"),
        ("5+", "5強"),
        ("4級", "4"),
        ("4弱", "4弱"),
        (4, "4"),
        (4.0, "4"),
        (5.5, "5.5"),
        ("", None),
        ("-", None),
        ("不明", None),
        (None, None),
    ],
)
def test_normalize_intensity(raw, expected):
    assert normalize_intensity(raw) == expected


def test_intensity_value_and_level():
    assert intensity_value("5弱") == 5 and intensity_value("5強") == 5.5 and intensity_value(None) == 0
    assert [intensity_level(i) for i in ("2", "3", "4", "5弱", "7")] == [0, 1, 2, 3, 3]
    assert intensity_level(None) == 0 and intensity_level("不明") == 0
    # 中國的烈度大約減 2 對到震度
    assert intensity_level("6", "烈度") == 2 and intensity_level("7", "烈度") == 3


def test_estimate_intensity_table():
    # PGA = 1.657·e^(1.533·M)·r^(-1.607) 落在哪一格（和網站的 estimateIntensity 一樣）
    assert estimate_intensity(6.4, 131) == "3"
    assert estimate_intensity(6.4, 34) == "5弱"
    assert estimate_intensity(3.0, 300) == "0"
    assert estimate_intensity(8.0, 1) == "7"


def test_origin_time_in_taiwan_time():
    # 日本的發震時間是日本時間
    assert origin_datetime("2026/11/29 15:02:40", SOURCES["jp"]) == datetime(2026, 11, 29, 14, 2, 40, tzinfo=TAIPEI)
    assert origin_datetime("2026-11-29 14:02:40", SOURCES["tw"]) == datetime(2026, 11, 29, 14, 2, 40, tzinfo=TAIPEI)
    assert origin_datetime("不明", SOURCES["tw"]) is None


def test_place_for_city():
    alert = build_alert(make_eew(), "tw", "臺北市", now=NOW)
    place = alert.place
    assert place.city == "臺北市" and 125 < place.distance_km < 135
    # S 波每秒 3.5 km：14:02:40 發生，約 131 km → 37 秒後
    assert alert.clock(place.arrival) == "14:03:17"
    assert place.seconds_left == 17
    assert place.estimate == "3"
    assert alert.level == 3


def test_place_already_arrived():
    place = build_alert(make_eew(), "tw", "花蓮縣", now=NOW).place
    assert place.seconds_left < 0 and place.estimate == "5弱"


def test_no_place_for_nationwide_or_far_away():
    assert build_alert(make_eew(), "tw", "all", now=NOW).place is None
    assert build_alert(make_eew(), "tw", None, now=NOW).place is None
    japan = build_alert(
        make_eew(latitude=37.5, longitude=137.2, origin_time="2026/11/29 15:02:40"), "jp", "臺北市", now=NOW
    )
    assert japan.place is None
    assert japan.local_time_note == "（台灣時間）"
    assert japan.clock(japan.origin) == "14:02:40"


def test_summary_front_loads_what_matters():
    taipei = build_alert(make_eew(), "tw", "臺北市", now=NOW)
    assert summary(taipei) == "地震速報｜花蓮縣近海 規模6.4・最大震度5弱｜臺北市 預估震度3，S 波約 14:03:17 抵達"
    nationwide = build_alert(make_eew(), "tw", "all", now=NOW)
    assert summary(nationwide) == "地震速報｜花蓮縣近海 規模6.4・最大震度5弱・14:02:40 發生"
    fujian = build_alert(make_eew(max_intensity=None, depth=None, hypocenter="臺灣海峽"), "fj", None, now=NOW)
    assert summary(fujian) == "地震預警｜臺灣海峽 規模6.4・14:02:40 發生"


def test_sample_and_test_are_labelled():
    sample = sample_alert(None, NOW)
    assert sample.mode == "sample" and sample.badge == "範例" and sample.place.city == "臺北市"
    assert summary(sample).startswith("【範例】地震速報｜花蓮縣近海")
    # 範例的 S 波還沒到，看得到倒數
    assert sample.place.seconds_left > 0
    assert sample_alert("all", NOW, mode="test").badge == "測試"
    assert sample_alert("臺東縣", NOW).place.city == "臺東縣"


def test_serial_and_badges():
    japan = build_alert(make_eew(serial=12, is_final=True), "jp", None, now=NOW)
    assert japan.serial_text == "第 12 報（最終）" and japan.badge == "緊急地震速報"
    assert build_alert(make_eew(serial=None), "tw", None, now=NOW).serial_text == ""
    cancel = build_alert(make_eew(is_cancel=True), "jp", None, now=NOW)
    assert cancel.badge == "取消" and summary(cancel).startswith("【取消】緊急地震速報")


def test_missing_numbers():
    alert = build_alert(make_eew(magnitude=None, depth=None, max_intensity=None), "fj", "金門縣", now=NOW)
    assert alert.magnitude_text == "—" and alert.depth_text == "—" and alert.intensity is None
    assert alert.place.estimate is None
