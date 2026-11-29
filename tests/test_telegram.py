import asyncio
from datetime import datetime

from eew_linebot.bot_logic import CLOSE_TEXT
from eew_linebot.models import EEWData
from eew_linebot.notifier import PushRouter
from eew_linebot.quake.alert import TAIPEI, build_alert
from eew_linebot.subscribers import SubscriberStore
from eew_linebot.telegram import TelegramBot


class StubTelegramBot(TelegramBot):
    """把 Bot API 呼叫記下來，不真的打網路。"""

    def __init__(self, store):
        super().__init__("dummy-token", store)
        self.calls = []

    async def _api(self, method, **params):
        self.calls.append((method, params))
        return {}

    def methods(self):
        return [method for method, _ in self.calls]


def make_bot(tmp_path) -> StubTelegramBot:
    return StubTelegramBot(SubscriberStore(tmp_path / "subs.txt").load())


def make_alert():
    eew = EEWData(
        event_id="1",
        report_time="2026-11-29 14:02:50",
        origin_time="2026-11-29 14:02:40",
        hypocenter="花蓮縣近海",
        latitude=23.92,
        longitude=121.59,
        magnitude=6.4,
        depth=15,
        max_intensity="5弱",
    )
    return build_alert(eew, "tw", "臺北市", now=datetime(2026, 11, 29, 14, 3, tzinfo=TAIPEI))


def test_message_subscribes_with_tg_prefix(tmp_path):
    bot = make_bot(tmp_path)
    update = {
        "update_id": 1,
        "message": {"chat": {"id": 12345}, "text": "地震 台灣 台北"},
    }
    asyncio.run(bot._handle_update(update))

    assert bot.store.get("tg:12345").pos == "臺北市"
    method, params = bot.calls[-1]
    assert method == "sendMessage"
    assert params["chat_id"] == 12345
    assert params["parse_mode"] == "HTML"
    assert "訂閱好了" in params["text"] and "臺北市" in params["text"]
    assert params["reply_markup"]["inline_keyboard"]


def test_slash_commands_show_menu(tmp_path):
    bot = make_bot(tmp_path)
    update = {"update_id": 1, "message": {"chat": {"id": 1}, "text": "/start"}}
    asyncio.run(bot._handle_update(update))
    assert "地震速報" in bot.calls[-1][1]["text"]


def test_callback_navigates_by_editing_message(tmp_path):
    bot = make_bot(tmp_path)
    update = {
        "update_id": 1,
        "callback_query": {
            "id": "cb1",
            "data": "地震 台灣",
            "message": {"chat": {"id": 1}, "message_id": 99},
        },
    }
    asyncio.run(bot._handle_update(update))
    assert bot.methods() == ["answerCallbackQuery", "editMessageText"]
    _, params = bot.calls[-1]
    assert params["message_id"] == 99 and params["parse_mode"] == "HTML"
    assert "你在哪個縣市" in params["text"]


def test_callback_close_removes_keyboard(tmp_path):
    bot = make_bot(tmp_path)
    update = {
        "update_id": 1,
        "callback_query": {
            "id": "cb1",
            "data": CLOSE_TEXT,
            "message": {"chat": {"id": 1}, "message_id": 99},
        },
    }
    asyncio.run(bot._handle_update(update))
    assert bot.methods() == ["answerCallbackQuery", "editMessageReplyMarkup"]


def test_push_router_routes_by_prefix(tmp_path):
    sent = []

    class FakeLine:
        async def push_text(self, to, text):
            sent.append(("line", to))
            return 200

    bot = make_bot(tmp_path)
    router = PushRouter(FakeLine(), bot)

    asyncio.run(router.push_text("U1234", "hi"))
    asyncio.run(router.push_text("tg:5678", "hi"))

    assert sent == [("line", "U1234")]
    assert bot.calls[-1][0] == "sendMessage"
    assert bot.calls[-1][1]["chat_id"] == "5678"


def test_push_router_alerts(tmp_path):
    sent = []

    class FakeLine:
        async def push_alert(self, to, alert):
            sent.append((to, alert))
            return 200

    bot = make_bot(tmp_path)
    router = PushRouter(FakeLine(), bot)
    alert = make_alert()

    assert asyncio.run(router.push_alert("U1234", alert)) == 200
    assert asyncio.run(router.push_alert("tg:5678", alert)) == 200

    assert sent == [("U1234", alert)]
    method, params = bot.calls[-1]
    assert method == "sendMessage" and params["chat_id"] == "5678"
    assert params["parse_mode"] == "HTML"
    assert "花蓮縣近海" in params["text"] and "臺北市" in params["text"]


def test_push_router_telegram_disabled(tmp_path):
    class FakeLine:
        async def push_text(self, to, text):
            raise AssertionError("should not reach LINE")

        async def push_alert(self, to, alert):
            raise AssertionError("should not reach LINE")

    router = PushRouter(FakeLine(), telegram=None)
    assert asyncio.run(router.push_text("tg:5678", "hi")) == 0
    assert asyncio.run(router.push_alert("tg:5678", make_alert())) == 0


# ---- 米其林空位 ----


def make_michelin_bot(tmp_path, service) -> StubTelegramBot:
    bot = make_bot(tmp_path)
    bot.michelin = service
    return bot


def test_michelin_message_sends_html(tmp_path, service):
    bot = make_michelin_bot(tmp_path, service)
    update = {"update_id": 1, "message": {"chat": {"id": 7}, "text": "米其林 今晚"}}
    asyncio.run(bot._handle_update(update))
    method, params = bot.calls[-1]
    assert method == "sendMessage" and params["chat_id"] == 7
    assert params["parse_mode"] == "HTML"
    assert params["link_preview_options"] == {"is_disabled": True}
    assert "米香" in params["text"] and "3 家有位" in params["text"]
    assert params["reply_markup"]["inline_keyboard"]


def test_michelin_callback_edits_message(tmp_path, service):
    bot = make_michelin_bot(tmp_path, service)
    update = {
        "update_id": 1,
        "callback_query": {
            "id": "cb1",
            "data": "米其林 11/30 晚餐 4位",
            "message": {"chat": {"id": 7}, "message_id": 42},
        },
    }
    asyncio.run(bot._handle_update(update))
    assert bot.methods() == ["answerCallbackQuery", "editMessageText"]
    params = bot.calls[-1][1]
    assert params["message_id"] == 42 and params["parse_mode"] == "HTML"
    assert "明天 11/30（一）" in params["text"]


def test_michelin_current_choice_does_nothing(tmp_path, service):
    from eew_linebot.michelin.telegram import NOOP

    bot = make_michelin_bot(tmp_path, service)
    update = {
        "update_id": 1,
        "callback_query": {"id": "cb1", "data": NOOP, "message": {"chat": {"id": 7}, "message_id": 42}},
    }
    asyncio.run(bot._handle_update(update))
    assert bot.methods() == ["answerCallbackQuery"]


def test_help_mentions_michelin_only_when_enabled(tmp_path, service):
    plain = make_bot(tmp_path)
    asyncio.run(plain._handle_update({"update_id": 1, "message": {"chat": {"id": 1}, "text": "help"}}))
    assert "米其林" not in plain.calls[-1][1]["text"]
    # 沒開的時候「米其林」不回
    asyncio.run(plain._handle_update({"update_id": 2, "message": {"chat": {"id": 1}, "text": "米其林"}}))
    assert len(plain.calls) == 1

    bot = make_michelin_bot(tmp_path, service)
    asyncio.run(bot._handle_update({"update_id": 1, "message": {"chat": {"id": 1}, "text": "help"}}))
    assert "米其林" in bot.calls[-1][1]["text"]


# ---- 輸入框旁邊的「選單」按鈕（跟 LINE 的圖文選單同一組） ----

import re  # noqa: E402

import pytest  # noqa: E402

from eew_linebot.telegram import from_slash  # noqa: E402


def test_menu_button_lists_michelin_only_when_enabled(tmp_path, service):
    plain = make_bot(tmp_path)
    asyncio.run(plain.setup_menu())
    method, params = plain.calls[-1]
    assert method == "setMyCommands"
    assert [c["command"] for c in params["commands"]] == ["start", "status"]

    bot = make_michelin_bot(tmp_path, service)
    asyncio.run(bot.setup_menu())
    commands = bot.calls[-1][1]["commands"]
    assert [c["command"] for c in commands] == ["start", "status", "michelin", "tonight", "weekend"]
    for command in commands:
        assert re.fullmatch(r"[a-z0-9_]{1,32}", command["command"])
        assert 1 <= len(command["description"]) <= 256


@pytest.mark.parametrize(
    "text, expected",
    [
        ("/start", "help"),
        ("/start from-link", "help"),
        ("/HELP", "help"),
        ("/status@eew_bot", "地震 查詢"),
        ("/weekend", "米其林 這週末"),
        ("/nope", "/nope"),
        ("/", "/"),
        ("地震 台灣", "地震 台灣"),
    ],
)
def test_from_slash(text, expected):
    assert from_slash(text) == expected


def test_menu_commands_answer(tmp_path, service):
    bot = make_michelin_bot(tmp_path, service)
    asyncio.run(bot._handle_update({"update_id": 1, "message": {"chat": {"id": 1}, "text": "/status"}}))
    assert "<b>我的訂閱</b>" in bot.calls[-1][1]["text"]
    asyncio.run(bot._handle_update({"update_id": 2, "message": {"chat": {"id": 1}, "text": "/tonight"}}))
    assert "3 家有位" in bot.calls[-1][1]["text"]
