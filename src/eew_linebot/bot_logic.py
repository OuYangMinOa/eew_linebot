"""平台無關的對話邏輯：把使用者文字轉成要顯示的畫面（quake.screens）。

LINE（quake.flex 畫成 Flex Message）與 Telegram（quake.telegram 排成 HTML）都吃這一層。
米其林的指令由 michelin 套件處理，這裡只在選單上放入口（michelin 是有沒有開這個功能）。
"""

from __future__ import annotations

from datetime import datetime

from .quake.alert import TAIPEI, sample_alert
from .quake.screens import (
    CityPicker,
    Closed,
    Home,
    Sample,
    Screen,
    Status,
    Subscribed,
    Subscription,
    Unsubscribed,
)
from .subscribers import SubscriberStore, parse_command

HELP_KEYWORDS = {"help", "幫助", "小俠", "歐陽小俠"}
# 舊版選單上的「關閉」按鈕送的指令（Telegram 按了會收起按鈕）
CLOSE_TEXT = "地震 關閉"


def handle_text(
    store: SubscriberStore,
    source_id: str,
    text: str,
    *,
    michelin: bool = False,
    now: datetime | None = None,
) -> Screen | None:
    """處理一則使用者訊息；與本 bot 無關的訊息回傳 None（不回覆）"""
    msg = text.strip().lower()
    sub = store.get(source_id)
    if msg in HELP_KEYWORDS:
        return Home(Subscription.of(sub), michelin)
    if not msg.startswith("地震"):
        return None

    command = msg[2:].strip()
    if not command:
        return Home(Subscription.of(sub), michelin)

    cmd = parse_command(command)
    if cmd is None:
        return Home(Subscription.of(sub), michelin, unknown=command)
    if cmd.action == "close":
        return Closed()
    if cmd.action == "sample":
        return Sample(sample_alert(sub.pos if sub else None, now or datetime.now(TAIPEI)))
    if cmd.action in ("tw_menu", "tw_region"):
        return CityPicker(Subscription.of(sub))
    if cmd.action == "status":
        return Status(Subscription.of(sub))
    if cmd.action == "unsubscribe":
        if cmd.country is None:
            return Status(Subscription.of(sub), choosing=True)
        removed = store.unsubscribe(source_id, cmd.country)
        return Unsubscribed(Subscription.of(store.get(source_id)), cmd.country, removed)
    change = store.subscribe(source_id, cmd.country, cmd.pos)
    return Subscribed(Subscription.of(store.get(source_id)), cmd.country, change.kind, change.old_pos)
