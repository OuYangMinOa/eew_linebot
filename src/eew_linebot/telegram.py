"""Telegram bot（長輪詢）：與 LINE 共用 bot_logic 的指令邏輯與訂閱資料。

訂閱者 id 存成 "tg:<chat_id>"，推播由 PushRouter 依前綴分流。
畫面都是 HTML 文字＋Inline Keyboard（地震在 quake.telegram、米其林在 michelin.telegram），點按觸發 callback：
- 地震的設定畫面、米其林換條件都直接編輯原訊息（聊天室不會被選單洗版）
- 舊版選單的「關閉」把原訊息的鍵盤移除

輸入框旁邊的「選單」按鈕列的是 MENU 的指令，跟 LINE 的圖文選單（richmenu）同一組。
"""

from __future__ import annotations

import asyncio
import logging

import aiohttp

from .bot_logic import CLOSE_TEXT, handle_text
from .michelin import MichelinService
from .michelin import telegram as michelin_tg
from .quake import telegram as quake_tg
from .subscribers import SubscriberStore
from .tgkit import TgMessage

logger = logging.getLogger(__name__)

SUBSCRIBER_PREFIX = "tg:"
POLL_TIMEOUT_S = 50
RETRY_DELAY_S = 3

# 「選單」按鈕列出的指令：(指令, 說明, 等於打這段文字, 是不是米其林的)
MENU = (
    ("start", "地震速報：訂閱、選縣市", "help", False),
    ("status", "我的訂閱：什麼時候會通知、取消", "地震 查詢", False),
    ("michelin", "米其林空位：選日期、人數、地區", "米其林", True),
    ("tonight", "今晚還有空位的星級餐廳", "米其林 今晚", True),
    ("weekend", "這週末還有空位的星級餐廳", "米其林 這週末", True),
)
SLASH_COMMANDS = {"help": "help"} | {command: text for command, _, text, _ in MENU}


def menu_commands(michelin: bool) -> list[dict]:
    """setMyCommands 的 commands；沒開米其林就不列米其林的"""
    return [
        {"command": command, "description": description}
        for command, description, _, is_michelin in MENU
        if michelin or not is_michelin
    ]


def from_slash(text: str) -> str:
    """/指令 → 對應的文字指令（群組裡會是 /status@bot名稱、/start 後面可能帶參數）；其他照原樣"""
    words = text[1:].split(maxsplit=1)
    if not text.startswith("/") or not words:
        return text
    return SLASH_COMMANDS.get(words[0].split("@", 1)[0].lower(), text)


def html_params(message: TgMessage) -> dict:
    params: dict = {
        "text": message.text,
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
    }
    if message.keyboard:
        params["reply_markup"] = {"inline_keyboard": message.keyboard}
    return params


class TelegramBot:
    def __init__(
        self, token: str, store: SubscriberStore, michelin: MichelinService | None = None
    ) -> None:
        self._base = f"https://api.telegram.org/bot{token}"
        self.store = store
        self.michelin = michelin
        self._session: aiohttp.ClientSession | None = None
        self._offset = 0

    async def _api(self, method: str, **params):
        """呼叫 Bot API；失敗回傳 None（記 log 不拋出）。"""
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=POLL_TIMEOUT_S + 20)
            self._session = aiohttp.ClientSession(timeout=timeout)
        async with self._session.post(f"{self._base}/{method}", json=params) as resp:
            data = await resp.json()
            if not data.get("ok"):
                logger.error("telegram %s failed: %s", method, data.get("description"))
                return None
            return data.get("result")

    async def send_text(self, chat_id: int | str, text: str) -> int:
        result = await self._api("sendMessage", chat_id=chat_id, text=text)
        return 200 if result is not None else 0

    async def send_message(self, chat_id: int | str, message: TgMessage) -> int:
        result = await self._api("sendMessage", chat_id=chat_id, **html_params(message))
        return 200 if result is not None else 0

    async def _michelin(self, text: str) -> TgMessage | None:
        """米其林的指令：查 ouyang.app（同步的，丟到執行緒）再排成 HTML；不是的話回傳 None"""
        if self.michelin is None:
            return None
        view = await asyncio.to_thread(self.michelin.handle, text)
        if view is None:
            return None
        logger.info("telegram michelin %s: %s", view.kind, text)
        return michelin_tg.render(view)

    def _quake(self, chat_id: int | str, text: str) -> TgMessage | None:
        """地震速報的指令；不是的話回傳 None"""
        screen = handle_text(
            self.store, f"{SUBSCRIBER_PREFIX}{chat_id}", text, michelin=self.michelin is not None
        )
        return quake_tg.render(screen) if screen is not None else None

    async def setup_menu(self) -> None:
        """輸入框旁邊「選單」按鈕裡的指令（每次啟動都設一次，米其林開關有變也會跟著換）"""
        await self._api("setMyCommands", commands=menu_commands(self.michelin is not None))

    async def poll(self) -> None:
        try:
            await self.setup_menu()
        except Exception as exc:
            logger.warning("telegram setMyCommands failed: %s", exc)
        logger.info("telegram long polling started")
        while True:
            try:
                updates = await self._api(
                    "getUpdates",
                    offset=self._offset,
                    timeout=POLL_TIMEOUT_S,
                    allowed_updates=["message", "callback_query"],
                )
                if updates is None:  # API 錯誤（如 token 無效），別無延遲狂打
                    await asyncio.sleep(RETRY_DELAY_S)
                    continue
                for update in updates:
                    self._offset = update["update_id"] + 1
                    try:
                        await self._handle_update(update)
                    except Exception:
                        logger.exception("telegram update failed: %s", update)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("telegram poll error: %s", exc)
                await asyncio.sleep(RETRY_DELAY_S)

    async def _handle_update(self, update: dict) -> None:
        if "message" in update:
            await self._handle_message(update["message"])
        elif "callback_query" in update:
            await self._handle_callback(update["callback_query"])

    async def _handle_message(self, message: dict) -> None:
        text = message.get("text")
        if not text:
            return
        text = from_slash(text)
        chat_id = message["chat"]["id"]
        logger.info("telegram message from %s: %s", chat_id, text)
        reply = await self._michelin(text) or self._quake(chat_id, text)
        if reply is not None:
            await self.send_message(chat_id, reply)

    async def _handle_callback(self, query: dict) -> None:
        await self._api("answerCallbackQuery", callback_query_id=query["id"])
        message = query.get("message")
        data = query.get("data", "")
        if message is None or data == michelin_tg.NOOP:
            return
        chat_id = message["chat"]["id"]
        message_id = message["message_id"]

        if data == CLOSE_TEXT:
            await self._api("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id)
            return

        reply = await self._michelin(data) or self._quake(chat_id, data)
        if reply is None:
            return
        params = html_params(reply)
        edited = await self._api("editMessageText", chat_id=chat_id, message_id=message_id, **params)
        if edited is None:  # 訊息太舊等原因不能編輯時，改發新訊息
            await self._api("sendMessage", chat_id=chat_id, **params)

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()
