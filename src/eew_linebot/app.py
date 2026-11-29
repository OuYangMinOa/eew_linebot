"""LINE webhook（Flask app factory）：地震速報的設定畫面（quake.flex）和米其林空位（michelin.flex）都回 Flex Message。"""

from __future__ import annotations

import logging

from flask import Flask, abort, request
from linebot.v3 import WebhookHandler
from linebot.v3.exceptions import InvalidSignatureError
from linebot.v3.messaging import (
    ApiClient,
    ApiException,
    Configuration,
    MessagingApi,
    ReplyMessageRequest,
    TextMessage,
)
from linebot.v3.webhooks import MessageEvent, PostbackEvent, TextMessageContent

from .bot_logic import handle_text
from .config import Settings
from .michelin import MichelinService
from .michelin import flex as michelin_flex
from .quake import flex as quake_flex
from .subscribers import SubscriberStore

logger = logging.getLogger(__name__)


def _source_id(event: MessageEvent | PostbackEvent) -> str:
    """推播對象：群組/聊天室用群組 id，一對一用 user id。"""
    source = event.source
    return (
        getattr(source, "group_id", None)
        or getattr(source, "room_id", None)
        or source.user_id
    )


def create_app(
    settings: Settings, store: SubscriberStore, michelin: MichelinService | None = None
) -> Flask:
    app = Flask(__name__)
    configuration = Configuration(access_token=settings.channel_access_token)
    handler = WebhookHandler(settings.channel_secret)

    def send(request_body: ReplyMessageRequest) -> None:
        with ApiClient(configuration) as api_client:
            MessagingApi(api_client).reply_message_with_http_info(request_body)

    def reply_text(reply_token: str, text: str) -> None:
        send(ReplyMessageRequest(reply_token=reply_token, messages=[TextMessage(text=text)]))

    def reply_messages(reply_token: str, messages: list[dict], what: str) -> None:
        """回 Flex；被 LINE 擋下來時記下原因，改回 altText 的純文字，使用者才不會沒反應"""
        try:
            send(ReplyMessageRequest.from_dict({"replyToken": reply_token, "messages": messages}))
        except ApiException as exc:
            logger.error("%s reply rejected (%s): %s", what, exc.status, exc.body)
            fallback = messages[0].get("altText") or messages[0].get("text") or "出了點問題，等一下再試"
            try:
                reply_text(reply_token, fallback)
            except ApiException:
                logger.exception("%s fallback reply failed", what)

    def answer_michelin(reply_token: str, source_id: str, text: str) -> bool:
        """米其林的指令：查 ouyang.app、回 Flex Message。不是米其林的指令回傳 False"""
        if michelin is None:
            return False
        try:
            view = michelin.handle(text)
            if view is None:
                return False
            logger.info("michelin %s for %s: %s", view.kind, source_id, text)
            messages = michelin_flex.render(view)
        except Exception:
            # 程式的問題：記下來，回一句話，不要讓使用者沒反應
            logger.exception("michelin failed for %s: %s", source_id, text)
            reply_text(reply_token, "米其林空位查詢出了點問題，等一下再試 🙇")
            return True
        reply_messages(reply_token, messages, "michelin")
        return True

    def answer_quake(reply_token: str, source_id: str, text: str) -> None:
        """地震速報的指令（訂閱、選縣市、看範例…）；與 bot 無關的訊息不回"""
        try:
            screen = handle_text(store, source_id, text, michelin=michelin is not None)
            if screen is None:
                return
            messages = quake_flex.render(screen)
        except Exception:
            logger.exception("quake reply failed for %s: %s", source_id, text)
            reply_text(reply_token, "出了點問題，等一下再試 🙇")
            return
        reply_messages(reply_token, messages, "quake")

    @app.get("/")
    def home():
        return "OK"

    @app.post("/callback")
    def callback():
        signature = request.headers.get("X-Line-Signature", "")
        body = request.get_data(as_text=True)
        try:
            handler.handle(body, signature)
        except InvalidSignatureError:
            logger.warning("invalid signature, check channel secret / access token")
            abort(400)
        return "OK"

    @handler.add(MessageEvent, message=TextMessageContent)
    def handle_message(event: MessageEvent) -> None:
        source_id = _source_id(event)
        text = event.message.text
        logger.info("message from %s: %s", source_id, text)
        if answer_michelin(event.reply_token, source_id, text):
            return
        answer_quake(event.reply_token, source_id, text)

    @handler.add(PostbackEvent)
    def handle_postback(event: PostbackEvent) -> None:
        # 目前只有米其林的日期選擇器會送 postback
        text = michelin_flex.postback_text(event.postback.data or "", event.postback.params)
        if text is not None:
            answer_michelin(event.reply_token, _source_id(event), text)

    return app
