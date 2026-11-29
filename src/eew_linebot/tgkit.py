"""Telegram 畫面的共用零件：米其林空位和地震速報都排成 HTML 文字＋Inline Keyboard。"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape

# callback_data 最多 64 bytes；訊息最多 4096 字
MAX_CALLBACK_BYTES = 64
MAX_TEXT = 4096


@dataclass(frozen=True)
class TgMessage:
    text: str
    keyboard: list[list[dict]]


def button(label: str, data: str) -> dict | None:
    """按了等於傳出 data 這段指令；超過 64 bytes 的放不進去，回傳 None"""
    if len(data.encode()) > MAX_CALLBACK_BYTES:
        return None
    return {"text": label, "callback_data": data}


def url_button(label: str, url: str) -> dict:
    return {"text": label, "url": url}


def rows(buttons: list[dict | None], per_row: int) -> list[list[dict]]:
    kept = [b for b in buttons if b]
    return [kept[i : i + per_row] for i in range(0, len(kept), per_row)]


def link(label: str, url: str) -> str:
    return f'<a href="{escape(url, quote=True)}">{escape(label)}</a>'
