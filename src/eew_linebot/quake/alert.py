"""一則地震速報要告訴訂閱者的事：哪裡、多大，還有對他所在的縣市會怎樣。

算法跟 ouyang.app 的地震頁一樣（frontend/src/weather/data.ts 的 eewAtCity、estimateIntensity、intensityLevel）：
- 距離算到震源（含深度，沒給深度當 10 km），S 波每秒走 3.5 km
- 預估震度用台灣常用的衰減式 PGA = 1.657·e^(1.533·M)·r^(-1.607) 再換成震度，只是估計，地盤不同會差很多
- 顏色分四級：震度 3 以下、3、4、5 弱以上；中國的烈度大約減 2 對到震度
- 日本的「5-」「5+」寫成「5弱」「5強」
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from ..geo import CITY_COORDS, haversine_km
from ..models import EEWData

TAIPEI = timezone(timedelta(hours=8))
S_WAVE_KMS = 3.5
DEFAULT_DEPTH_KM = 10
# 震源離縣市超過這麼遠就不算當地的影響（日本的地震對台灣的縣市沒有意義）
PLACE_MAX_KM = 600
# 網站上的地震頁：有速報時是震央和 P／S 波的即時地圖
QUAKE_PAGE = "https://ouyang.app/weather/quake"

TIME_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S")


@dataclass(frozen=True)
class Source:
    code: str
    name: str
    agency: str
    # 這個來源怎麼稱呼這種通知
    kind: str
    # 台灣、日本是震度（0～7），中國是烈度（1～12）
    unit: str
    # 發震時間是哪個時區（換成台灣時間顯示）
    utc_offset: int


SOURCES = {
    "tw": Source("tw", "台灣", "中央氣象署", "地震速報", "震度", 8),
    "jp": Source("jp", "日本", "日本氣象廳", "緊急地震速報", "震度", 9),
    "fj": Source("fj", "福建", "福建地震局", "地震預警", "烈度", 8),
    "sc": Source("sc", "四川", "四川地震局", "地震預警", "烈度", 8),
}


def normalize_intensity(value: object) -> str | None:
    """「5-」→「5弱」、「4級」→「4」，數字的保留一位小數；不明的回傳 None"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return f"{value:.0f}" if float(value).is_integer() else f"{value:.1f}"
    raw = str(value).strip().removesuffix("級")
    if raw in ("", "-", "不明"):
        return None
    return raw.replace("-", "弱").replace("+", "強")


def intensity_value(intensity: str | None) -> float:
    """「5弱」→ 5、「5強」→ 5.5，用來比大小"""
    found = re.match(r"\d+(?:\.\d+)?", intensity or "")
    if found is None:
        return 0
    return float(found.group()) + (0.5 if intensity.endswith("強") else 0)


def intensity_level(intensity: str | None, unit: str = "震度") -> int:
    """危險程度 0～3，決定顏色"""
    if not intensity or not intensity[:1].isdigit():
        return 0
    value = intensity_value(intensity) - (2 if unit == "烈度" else 0)
    if value >= 5:
        return 3
    if value >= 4:
        return 2
    if value >= 3:
        return 1
    return 0


_PGA_LIMITS = [
    (0.8, "0"),
    (2.5, "1"),
    (8, "2"),
    (25, "3"),
    (80, "4"),
    (140, "5弱"),
    (250, "5強"),
    (440, "6弱"),
    (800, "6強"),
]


def estimate_intensity(magnitude: float, distance_km: float) -> str:
    """粗估某地的震度（PGA 衰減式），只是估計"""
    pga = 1.657 * math.exp(1.533 * magnitude) * max(distance_km, 1) ** -1.607
    return next((label for limit, label in _PGA_LIMITS if pga < limit), "7")


def origin_datetime(origin_time: str, source: Source) -> datetime | None:
    """發震時間換成台灣時間"""
    zone = timezone(timedelta(hours=source.utc_offset))
    for fmt in TIME_FORMATS:
        try:
            return datetime.strptime(origin_time.strip(), fmt).replace(tzinfo=zone).astimezone(TAIPEI)
        except ValueError:
            continue
    return None


@dataclass(frozen=True)
class Place:
    """這筆速報對訂閱者所在縣市的影響"""

    city: str
    # 到震源的距離（含深度）
    distance_km: float
    # S 波預計抵達的時間（台灣時間）；不知道發震時間時是 None
    arrival: datetime | None
    # 發送當下距離 S 波抵達還有幾秒，0 以下是已經抵達
    seconds_left: int | None
    estimate: str | None


@dataclass(frozen=True)
class Alert:
    eew: EEWData
    source: Source
    # 發震時間（台灣時間）
    origin: datetime | None
    # 最大震度／烈度，統一寫法
    intensity: str | None
    level: int
    place: Place | None
    built_at: datetime
    # live：真的速報；sample：使用者點的範例；test：開機時發給開發者的測試
    mode: str = "live"

    @property
    def magnitude_text(self) -> str:
        return f"{self.eew.magnitude:.1f}" if self.eew.magnitude is not None else "—"

    @property
    def depth_text(self) -> str:
        return f"{self.eew.depth:g} km" if self.eew.depth is not None else "—"

    @property
    def serial_text(self) -> str:
        """第 3 報（最終）"""
        if not self.eew.serial:
            return "最終報" if self.eew.is_final else ""
        return f"第 {self.eew.serial} 報" + ("（最終）" if self.eew.is_final else "")

    @property
    def badge(self) -> str:
        if self.mode == "sample":
            return "範例"
        if self.mode == "test":
            return "測試"
        if self.eew.is_cancel:
            return "取消"
        return self.source.kind

    @property
    def local_time_note(self) -> str:
        """不是台灣時區的來源，時間後面註明是台灣時間"""
        return "（台灣時間）" if self.source.utc_offset != 8 else ""

    def clock(self, moment: datetime) -> str:
        """同一天只寫時間，跨日了加上日期"""
        if moment.date() == self.built_at.date():
            return f"{moment:%H:%M:%S}"
        return f"{moment.month}/{moment.day} {moment:%H:%M:%S}"


def _place(eew: EEWData, pos: str | None, origin: datetime | None, now: datetime) -> Place | None:
    if pos not in CITY_COORDS or eew.latitude is None or eew.longitude is None:
        return None
    lat, lon = CITY_COORDS[pos]
    surface = haversine_km(eew.latitude, eew.longitude, lat, lon)
    distance = math.hypot(surface, eew.depth if eew.depth is not None else DEFAULT_DEPTH_KM)
    if distance > PLACE_MAX_KM:
        return None
    arrival = origin + timedelta(seconds=distance / S_WAVE_KMS) if origin else None
    left = math.floor((arrival - now).total_seconds()) if arrival else None
    estimate = estimate_intensity(eew.magnitude, distance) if eew.magnitude is not None else None
    return Place(pos, distance, arrival, left, estimate)


def build_alert(
    eew: EEWData, region: str, pos: str | None = None, *, now: datetime | None = None, mode: str = "live"
) -> Alert:
    """pos 是訂閱者在台灣的所在縣市（全國或沒設定就不算當地的影響）"""
    source = SOURCES.get(region, SOURCES["tw"])
    now = now or datetime.now(TAIPEI)
    origin = origin_datetime(eew.origin_time, source)
    intensity = normalize_intensity(eew.max_intensity)
    level = intensity_level(intensity, source.unit)
    return Alert(eew, source, origin, intensity, level, _place(eew, pos, origin, now), now, mode)


def sample_eew(now: datetime) -> EEWData:
    """範例和開機測試用的地震：花蓮近海 M6.4，5 秒前發生"""
    origin = (now - timedelta(seconds=5)).astimezone(TAIPEI)
    return EEWData(
        event_id="sample",
        report_time=now.astimezone(TAIPEI).strftime(TIME_FORMATS[0]),
        origin_time=origin.strftime(TIME_FORMATS[0]),
        hypocenter="花蓮縣近海",
        latitude=23.92,
        longitude=121.59,
        magnitude=6.4,
        depth=15,
        max_intensity="5弱",
        serial=3,
    )


# 範例速報用的縣市（沒有設定台灣所在地的人）
SAMPLE_CITY = "臺北市"


def sample_alert(pos: str | None, now: datetime, mode: str = "sample") -> Alert:
    """看範例、開機測試：用訂閱者的縣市算當地的影響，沒設定的用臺北市"""
    city = pos if pos in CITY_COORDS else SAMPLE_CITY
    return build_alert(sample_eew(now), "tw", city, now=now, mode=mode)


def summary(alert: Alert) -> str:
    """一行說完：通知的預覽（LINE 的 altText）和純文字版的第一行"""
    eew = alert.eew
    prefix = {"sample": "【範例】", "test": "【測試】"}.get(alert.mode, "")
    if eew.is_cancel and alert.mode == "live":
        prefix = "【取消】"
    line = f"{prefix}{alert.source.kind}｜{eew.hypocenter or '震央不明'} 規模{alert.magnitude_text}"
    if alert.intensity:
        line += f"・最大{alert.source.unit}{alert.intensity}"
    place = alert.place
    if place is not None:
        line += f"｜{place.city}"
        if place.estimate is not None:
            line += f" 預估震度{place.estimate}"
        if place.arrival is not None:
            line += f"，S 波約 {alert.clock(place.arrival)} 抵達"
        return line
    if alert.origin is not None:
        line += f"・{alert.clock(alert.origin)} 發生{alert.local_time_note}"
    return line
