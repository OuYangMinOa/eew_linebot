"""地震速報的 LINE Flex 和 Telegram 畫面：LINE 的格式限制、每個按鈕送出的指令都看得懂。

（格式另外用 LINE 的 validate API 實際驗證過；這裡檢查不用連網就能抓到的部分）
"""

import json
from datetime import datetime

import pytest
from linebot.v3.messaging import ReplyMessageRequest

from eew_linebot.bot_logic import handle_text
from eew_linebot.models import EEWData
from eew_linebot.quake import flex
from eew_linebot.quake import telegram as tg
from eew_linebot.quake.alert import QUAKE_PAGE, TAIPEI, build_alert, summary
from eew_linebot.subscribers import SubscriberStore, parse_command

NOW = datetime(2026, 11, 29, 14, 3, 0, tzinfo=TAIPEI)

# 同一個人依序送出，涵蓋每一種畫面（前面的訂閱會影響後面的畫面）
COMMANDS = [
    "地震",
    "地震 亂打",
    "地震 查詢",
    "地震 台灣",
    "地震 台灣 台北",
    "地震 台灣 高雄",
    "地震 台灣 高雄",
    "地震 日本",
    "地震 日本",
    "地震 福建",
    "地震",
    "地震 台灣",
    "地震 查詢",
    "地震 取消",
    "地震 取消 日本",
    "地震 取消 日本",
    "地震 範例",
    "地震 台灣 all",
    "地震 範例",
    "地震 取消 台灣",
    "地震 取消 福建",
    "地震 關閉",
]


def make_eew(**kwargs) -> EEWData:
    defaults = dict(
        event_id="1",
        report_time="2026-11-29 14:02:50",
        origin_time="2026-11-29 14:02:40",
        hypocenter="花蓮縣近海",
        latitude=23.92,
        longitude=121.59,
        magnitude=6.4,
        depth=15,
        max_intensity="5弱",
        serial=3,
    )
    defaults.update(kwargs)
    return EEWData(**defaults)


ALERTS = [
    build_alert(make_eew(), "tw", "臺北市", now=NOW),
    build_alert(make_eew(), "tw", "花蓮縣", now=NOW),
    build_alert(make_eew(max_intensity="4", magnitude=5.2), "tw", "all", now=NOW),
    build_alert(make_eew(max_intensity="2", magnitude=4.1), "tw", "宜蘭縣", now=NOW),
    build_alert(
        make_eew(hypocenter="石川県能登地方", origin_time="2026/11/29 15:02:40", latitude=37.5, longitude=137.2,
                 magnitude=7.6, depth=10, max_intensity="6+", serial=12, is_final=True),
        "jp", "臺北市", now=NOW,
    ),
    build_alert(make_eew(hypocenter="臺灣海峽", latitude=24.2, longitude=118.9, magnitude=5.6, depth=None,
                         max_intensity=None, serial=1), "fj", "金門縣", now=NOW),
    build_alert(make_eew(magnitude=None, depth=None, max_intensity=None, serial=None), "tw", "臺北市", now=NOW),
    build_alert(make_eew(origin_time="不明"), "tw", "臺北市", now=NOW),
]


def screens(tmp_path, michelin=False):
    store = SubscriberStore(tmp_path / "subs.txt").load()
    return [(c, handle_text(store, "u1", c, michelin=michelin, now=NOW)) for c in COMMANDS]


def walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for item in node:
            yield from walk(item)


def actions(message: dict) -> list[dict]:
    found = [n["action"] for n in walk(message["contents"]) if isinstance(n.get("action"), dict)]
    found += [item["action"] for item in message.get("quickReply", {}).get("items", [])]
    return found


def understood(command: str) -> bool:
    """按鈕送出的指令 bot 看得懂（地震的，或米其林的入口）"""
    if command == "米其林":
        return True
    if not command.startswith("地震"):
        return False
    rest = command[2:].strip()
    return not rest or parse_command(rest) is not None


def size(node) -> int:
    return len(json.dumps(node, ensure_ascii=False).encode())


def check_line(message: dict) -> None:
    assert message["type"] == "flex"
    assert 0 < len(message["altText"]) <= 400
    bubble = message["contents"]
    assert bubble["type"] == "bubble" and size(bubble) <= 30_000
    for node in walk(bubble):
        if node.get("type") == "text":
            assert node.get("text", "").strip(), node
    assert len(message.get("quickReply", {}).get("items", [])) <= 13
    for action in actions(message):
        assert len(action.get("label", "")) <= 20, action
        if action["type"] == "uri":
            assert action["uri"].startswith("https://"), action
        else:
            assert action["type"] == "message" and understood(action["text"]), action


@pytest.mark.parametrize("michelin", [False, True])
def test_line_screens(tmp_path, michelin):
    for command, screen in screens(tmp_path, michelin):
        messages = flex.render(screen)
        assert len(messages) == 1, command
        if command == "地震 關閉":
            assert messages == [{"type": "text", "text": "👌"}]
            continue
        check_line(messages[0])
        assert messages[0]["quickReply"]["items"], command
        # app.py 用 SDK 的 from_dict 送出；轉過一次不能掉欄位
        sent = ReplyMessageRequest.from_dict({"replyToken": "t", "messages": messages}).to_dict()["messages"]
        assert sent == messages, command


@pytest.mark.parametrize("alert", ALERTS)
def test_line_alerts(alert):
    message = flex.alert_message(alert)
    check_line(message)
    # 推播不帶 Quick Reply；通知列上看到的就是 altText
    assert "quickReply" not in message
    assert message["altText"] == summary(alert)


def test_alert_color_follows_intensity():
    def color(intensity):
        alert = build_alert(make_eew(max_intensity=intensity), "tw", "臺北市", now=NOW)
        return flex.alert_message(alert)["contents"]["header"]["backgroundColor"]

    assert color("5弱") == "#BE123C"
    assert color("4") == "#C2410C"
    assert color("3") == color("2") == color(None) == "#A16207"


def test_alert_place_block():
    def dump(pos):
        return json.dumps(flex.alert_message(build_alert(make_eew(), "tw", pos, now=NOW)), ensure_ascii=False)

    taipei = dump("臺北市")
    assert "📍 臺北市" in taipei and "14:03:17" in taipei and "發送時還有 17 秒" in taipei
    assert "趴下" not in taipei
    hualien = dump("花蓮縣")
    assert "發送時已經抵達" in hualien and "趴下、掩護、穩住" in hualien
    nationwide = dump("all")
    assert "📍" not in nationwide and "設定所在縣市" in nationwide


def test_alert_plain_fallback():
    alert = ALERTS[0]
    text = flex.alert_plain(alert)
    assert text.splitlines()[0] == summary(alert)
    assert QUAKE_PAGE in text and len(text) <= 5000


def test_city_picker_marks_current_city(tmp_path):
    store = SubscriberStore(tmp_path / "subs.txt").load()
    handle_text(store, "u1", "地震 台灣 高雄")
    message = flex.render(handle_text(store, "u1", "地震 台灣"))[0]
    chips = [
        n for n in walk(message["contents"])
        if isinstance(n.get("action"), dict) and n["action"].get("text", "").startswith("地震 台灣 ")
    ]
    # 22 個縣市＋全國
    assert len(chips) == 23
    assert [c["action"]["text"] for c in chips if c.get("backgroundColor") == flex.INK] == ["地震 台灣 高雄市"]


def test_home_shows_michelin_only_when_enabled(tmp_path):
    def home(michelin):
        store = SubscriberStore(tmp_path / f"subs-{michelin}.txt").load()
        return json.dumps(flex.render(handle_text(store, "u1", "地震", michelin=michelin))[0], ensure_ascii=False)

    assert "米其林" not in home(False)
    assert '"text": "米其林"' in home(True)


@pytest.mark.parametrize("michelin", [False, True])
def test_telegram_screens(tmp_path, michelin):
    for command, screen in screens(tmp_path, michelin):
        message = tg.render(screen)
        assert 0 < len(message.text) <= 4096, command
        for row in message.keyboard:
            assert 1 <= len(row) <= 8
            for button in row:
                if "url" in button:
                    assert button["url"].startswith("https://")
                    continue
                data = button["callback_data"]
                assert len(data.encode()) <= 64 and understood(data), button


def test_telegram_alert():
    message = tg.alert_message(ALERTS[0])
    assert "🔴 <b>地震速報</b>｜中央氣象署・第 3 報" in message.text
    assert "S 波約 <b>14:03:17</b> 抵達（發送時還有 17 秒）" in message.text
    assert message.keyboard[0][0] == {"text": "即時地圖", "url": QUAKE_PAGE}


def test_telegram_escapes_html():
    alert = build_alert(make_eew(hypocenter="<b>X & Y</b>"), "tw", None, now=NOW)
    text = tg.alert_message(alert).text
    assert "&lt;b&gt;X &amp; Y&lt;/b&gt;" in text and "<b>X" not in text
