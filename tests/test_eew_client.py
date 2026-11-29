"""wolfx 的 JSON 轉成 EEWData（範例跟 ouyang.app 後端 weather/quake.rs 的測試一樣）"""

from eew_linebot.eew_client import EEWClient

CWA = {
    "ID": 1150123,
    "ReportTime": "2026-10-30 12:00:30",
    "ReportNum": 3,
    "OriginTime": "2026-10-30 12:00:05",
    "HypoCenter": "花蓮縣近海",
    "Latitude": 23.92,
    "Longitude": 121.59,
    "Magunitude": 5.6,
    "Depth": 40,
    "MaxIntensity": "5弱",
}
JMA = {
    "EventID": "20261031014545",
    "Serial": 5,
    "AnnouncedTime": "2026/10/31 01:46:23",
    "OriginTime": "2026/10/31 01:45:45",
    "Hypocenter": "石川県能登地方",
    "Latitude": 37.5,
    "Longitude": 137.2,
    "Magunitude": 3.7,
    "Magnitude": 3.7,
    "Depth": 10,
    "MaxIntensity": "5-",
    "isFinal": True,
}


def test_cwa_report_number():
    eew = EEWClient(settings=None)._parse(CWA, "tw")
    assert eew.event_id == "1150123" and eew.serial == 3
    assert eew.max_intensity == "5弱" and not eew.is_final


def test_jma_serial_and_flags():
    eew = EEWClient(settings=None)._parse(JMA, "jp")
    assert eew.serial == 5 and eew.is_final and not eew.is_cancel
    assert eew.max_intensity == "5-"
