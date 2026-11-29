"""LINE 的圖文選單（聊天室最下面、可以收合的那一塊）：一張圖切成 3×2 六格，每格按下去送一個指令。

圖是同一個資料夾的 menu.png（menu.html 截出來的，LINE 的大尺寸 2500×1686）。
六格的順序（左到右、上到下）和標題要跟 menu.html 一樣；這裡改了標題，圖也要重截。
"""

from __future__ import annotations

import hashlib
import json
import struct
from dataclasses import dataclass
from pathlib import Path

from ..flexkit import open_uri, say
from ..quake.alert import QUAKE_PAGE

IMAGE = Path(__file__).resolve().parent / "menu.png"
WIDTH, HEIGHT = 2500, 1686
COLUMNS, ROWS = 3, 2
# LINE 的限制：圖最多 1 MB、聊天室下方那條的文字最多 14 字
MAX_IMAGE_BYTES = 1_000_000
CHAT_BAR = "選單"
# 這個 bot 建的選單都用這個開頭，換新版時才分得出哪些是自己的舊版
NAME_PREFIX = "eew-linebot "


@dataclass(frozen=True)
class Tile:
    title: str  # 圖上的大字
    command: str  # 按下去送出的指令；https:// 開頭的是打開網頁

    @property
    def action(self) -> dict:
        if self.command.startswith("https://"):
            return open_uri(self.title, self.command)
        return say(self.title, self.command)


TILES = (
    Tile("地震速報", "地震"),
    Tile("我的訂閱", "地震 查詢"),
    Tile("即時地圖", QUAKE_PAGE),
    Tile("米其林空位", "米其林"),
    Tile("今晚有位", "米其林 今晚"),
    Tile("這週末", "米其林 這週末"),
)


def _edges(total: int, parts: int) -> list[int]:
    return [round(total * i / parts) for i in range(parts + 1)]


def areas() -> list[dict]:
    """每格可以點的範圍：整張圖切成 3×2，卡片之間的空隙算在旁邊那格"""
    xs, ys = _edges(WIDTH, COLUMNS), _edges(HEIGHT, ROWS)
    result = []
    for index, tile in enumerate(TILES):
        row, column = divmod(index, COLUMNS)
        bounds = {
            "x": xs[column],
            "y": ys[row],
            "width": xs[column + 1] - xs[column],
            "height": ys[row + 1] - ys[row],
        }
        result.append({"bounds": bounds, "action": tile.action})
    return result


def image() -> bytes:
    """要傳給 LINE 的圖；格式、尺寸不對或太大就先報錯，不要等傳上去才被擋"""
    data = IMAGE.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{IMAGE.name} 不是 PNG")
    width, height = struct.unpack(">II", data[16:24])
    if (width, height) != (WIDTH, HEIGHT):
        raise ValueError(f"{IMAGE.name} 是 {width}×{height}，要 {WIDTH}×{HEIGHT}")
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError(f"{IMAGE.name} 有 {len(data):,} bytes，LINE 最多 1 MB")
    return data


def request(png: bytes) -> dict:
    """建圖文選單的 request body。

    name 帶著版面和圖的 hash：同一版再送一次會找到原本那個、不會重建；版面或圖改了才建新的。
    """
    body = {
        "size": {"width": WIDTH, "height": HEIGHT},
        "selected": True,  # 打開聊天室時選單是展開的
        "chatBarText": CHAT_BAR,
        "areas": areas(),
    }
    layout = json.dumps(body, ensure_ascii=False, sort_keys=True).encode()
    digest = hashlib.sha256(layout + png).hexdigest()
    return {**body, "name": NAME_PREFIX + digest[:12]}
