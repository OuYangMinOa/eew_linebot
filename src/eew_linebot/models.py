"""EEW 資料模型。推播的畫面在 quake 套件（LINE 的 Flex、Telegram 的 HTML）。"""

from __future__ import annotations

import math
from dataclasses import dataclass

Intensity = int | float | str | None


def parse_intensity(value: Intensity) -> int | None:
    """各地區 API 的最大震度可能是數字或字串（如 "4弱"、"5-"），統一轉成整數級數。"""
    if isinstance(value, (int, float)):
        return math.floor(value)
    if isinstance(value, str) and value[:1].isdigit():
        return int(value[0])
    return None


@dataclass
class EEWData:
    event_id: str
    report_time: str
    origin_time: str
    hypocenter: str
    latitude: float | None
    longitude: float | None
    magnitude: float | None
    depth: float | None
    max_intensity: Intensity
    # 第幾報；最終報、取消報、訓練報（日本才有後面幾個）
    serial: int | None = None
    is_final: bool = False
    is_cancel: bool = False
    is_training: bool = False
