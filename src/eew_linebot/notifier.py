"""推播：LINE push 訊息（async，共用一個 aiohttp session），以及依訂閱者分流到 LINE／Telegram。"""

from __future__ import annotations

import logging

import aiohttp

from .quake import flex as quake_flex
from .quake import telegram as quake_tg
from .quake.alert import Alert

logger = logging.getLogger(__name__)

LINE_PUSH_URL = "https://api.line.me/v2/bot/message/push"


class LineNotifier:
    def __init__(self, channel_access_token: str) -> None:
        self._headers = {
            "Authorization": f"Bearer {channel_access_token}",
            "Content-Type": "application/json",
        }
        self._session: aiohttp.ClientSession | None = None

    async def _push(self, to: str, messages: list[dict]) -> int:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        body = {"to": to, "messages": messages}
        async with self._session.post(LINE_PUSH_URL, headers=self._headers, json=body) as resp:
            if resp.status != 200:
                logger.error("push to %s failed (%d): %s", to, resp.status, await resp.text())
            return resp.status

    async def push_text(self, to: str, text: str) -> int:
        return await self._push(to, [{"type": "text", "text": text}])

    async def push_alert(self, to: str, alert: Alert) -> int:
        """速報卡片；LINE 擋下 Flex（400，格式有問題）時改送純文字，速報一定要送到"""
        status = await self._push(to, [quake_flex.alert_message(alert)])
        if status == 400:
            status = await self.push_text(to, quake_flex.alert_plain(alert))
        return status

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()


class PushRouter:
    """依訂閱者 id 前綴（tg: 開頭是 Telegram）把推播分流到對應平台。"""

    def __init__(self, line: LineNotifier, telegram=None) -> None:
        self._line = line
        self._telegram = telegram

    def _telegram_chat(self, to: str) -> str | None:
        from .telegram import SUBSCRIBER_PREFIX

        return to[len(SUBSCRIBER_PREFIX):] if to.startswith(SUBSCRIBER_PREFIX) else None

    async def push_text(self, to: str, text: str) -> int:
        chat = self._telegram_chat(to)
        if chat is None:
            return await self._line.push_text(to, text)
        if self._telegram is None:
            logger.warning("telegram 未啟用，無法推播給 %s", to)
            return 0
        return await self._telegram.send_text(chat, text)

    async def push_alert(self, to: str, alert: Alert) -> int:
        chat = self._telegram_chat(to)
        if chat is None:
            return await self._line.push_alert(to, alert)
        if self._telegram is None:
            logger.warning("telegram 未啟用，無法推播給 %s", to)
            return 0
        return await self._telegram.send_message(chat, quake_tg.alert_message(alert))
