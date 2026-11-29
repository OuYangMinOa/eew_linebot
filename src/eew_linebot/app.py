"""LINE webhook（Flask app factory）：把 bot_logic 的回覆渲染成 Quick Reply，米其林空位渲染成 Flex Message。"""

from __future__ import annotations

import logging

from flask import Flask, abort, request
from linebot.v3 import WebhookHandler
from linebot.v3.exceptions import InvalidSignatureError
from linebot.v3.messaging import (
    ApiClient,
    ApiException,
    Configuration,
    MessageAction,
    MessagingApi,
    QuickReply,
    QuickReplyItem,
    ReplyMessageRequest,
    TextMessage,
)
from linebot.v3.webhooks import MessageEvent, PostbackEvent, TextMessageContent

from .bot_logic import Button, handle_text
from .config import Settings
from .michelin import MichelinService
from .michelin import flex as michelin_flex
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


def _quick_reply(buttons: list[Button]) -> QuickReply:
    return QuickReply(
        items=[
            QuickReplyItem(action=MessageAction(label=label, text=text))
            for label, text in buttons
        ]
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

    def reply(reply_token: str, text: str, buttons: list[Button] | None = None) -> None:
        send(
            ReplyMessageRequest(
                reply_token=reply_token,
                messages=[
                    TextMessage(
                        text=text,
                        quick_reply=_quick_reply(buttons) if buttons else None,
                    )
                ],
            )
        )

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
            reply(reply_token, "米其林空位查詢出了點問題，等一下再試 🙇")
            return True
        try:
            send(ReplyMessageRequest.from_dict({"replyToken": reply_token, "messages": messages}))
        except ApiException as exc:
            # Flex 的格式被 LINE 擋下來時記下原因，改回一句純文字，使用者才不會沒反應
            logger.error("michelin reply rejected (%s): %s", exc.status, exc.body)
            fallback = messages[0].get("altText", "米其林空位查詢失敗，等一下再試")
            try:
                reply(reply_token, fallback)
            except ApiException:
                logger.exception("michelin fallback reply failed")
        return True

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
        result = handle_text(store, source_id, text, michelin=michelin is not None)
        if result is not None:
            reply(event.reply_token, result.text, result.buttons)

    @handler.add(PostbackEvent)
    def handle_postback(event: PostbackEvent) -> None:
        # 目前只有米其林的日期選擇器會送 postback
        text = michelin_flex.postback_text(event.postback.data or "", event.postback.params)
        if text is not None:
            answer_michelin(event.reply_token, _source_id(event), text)

    return app
