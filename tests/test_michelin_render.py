"""米其林空位的 LINE Flex 和 Telegram 畫面：LINE 的格式限制、每個按鈕送出的指令都看得懂。

（格式另外用 LINE 的 validate API 實際驗證過；這裡檢查不用連網就能抓到的部分）
"""

import json
from datetime import date

import pytest
from linebot.v3.messaging import ReplyMessageRequest

from conftest import NOW
from eew_linebot.michelin import flex
from eew_linebot.michelin import telegram as tg
from eew_linebot.michelin.models import DaySlots, Outcome, Venue
from eew_linebot.michelin.query import Query, parse
from eew_linebot.michelin.service import View

COMMANDS = [
    "米其林",
    "米其林 說明",
    "米其林 今晚",
    "米其林 近兩週",
    "米其林 明天 晚餐 4位",
    "米其林 侯布雄",
    "米其林 侯布雄 12/2",
    "米其林 頤宮",
    "米其林 壽司",
    "米其林 12/6 早餐 6位 台中",
    "米其林 3位",
    "米其林 12/25",
    "米其林 鼎泰豐",
    "米其林 必比登",
    "米其林 選日期",
]


def walk(node):
    """Flex 裡所有的 dict（找 action 用）"""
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


def size(node) -> int:
    return len(json.dumps(node, ensure_ascii=False).encode())


@pytest.mark.parametrize("command", COMMANDS)
def test_line_limits(service, command):
    view = service.handle(command)
    messages = flex.render(view)
    assert len(messages) == 1
    message = messages[0]
    assert message["type"] == "flex"
    assert 0 < len(message["altText"]) <= 400
    contents = message["contents"]
    if contents["type"] == "carousel":
        assert 1 <= len(contents["contents"]) <= 12
        assert size(contents) <= 50_000
        bubbles = contents["contents"]
    else:
        bubbles = [contents]
    for bubble in bubbles:
        assert bubble["type"] == "bubble" and size(bubble) <= 30_000
    for node in walk(contents):
        if node.get("type") == "text":
            assert node.get("text", "").strip() or node.get("contents"), node
    quick = message.get("quickReply", {}).get("items", [])
    assert len(quick) <= 13

    today = NOW.date()
    for action in actions(message):
        assert len(action.get("label", "")) <= 20, action
        if action["type"] == "uri":
            assert action["uri"].startswith(("https://", "tel:")), action
        elif action["type"] == "message":
            # 每個按鈕送出的都是看得懂的米其林指令
            assert parse(action["text"], today) is not None, action
        elif action["type"] == "datetimepicker":
            assert action["min"] <= action["initial"] <= action["max"]
            text = flex.postback_text(action["data"], {"date": action["max"]})
            assert parse(text, today).kind == "search"
        else:
            raise AssertionError(action)


@pytest.mark.parametrize("command", COMMANDS)
def test_line_sdk_round_trip(service, command):
    """app.py 用 SDK 的 from_dict 送出；轉過一次不能掉欄位"""
    messages = flex.render(service.handle(command))
    sent = ReplyMessageRequest.from_dict({"replyToken": "t", "messages": messages}).to_dict()["messages"]
    assert sent == messages


def test_tonight_carousel(service):
    message = flex.render(service.handle("米其林 今晚"))[0]
    bubbles = message["contents"]["contents"]
    # 總覽＋每家一張
    assert len(bubbles) == 4
    assert bubbles[0]["header"]["contents"][1]["text"] == "今天 11/29（日）"
    assert [b["header"]["contents"][1]["text"] for b in bubbles[1:]] == ["米香", "俺達的肉屋", "Nibbon"]
    assert message["altText"].startswith("米其林空位｜今天 11/29（日） 晚餐・2 位・全台：3 家有位")
    labels = [item["action"]["label"] for item in message["quickReply"]["items"]]
    assert labels[0] == "📅 選日期" and "今天" not in labels and "明天" in labels


def test_fortnight_has_more_bubble(service):
    bubbles = flex.render(service.handle("米其林 近兩週"))[0]["contents"]["contents"]
    # 總覽＋幾家（放到 50 KB 為止）＋「還有幾家」；25 家有位
    cards = len(bubbles) - 2
    assert 6 <= cards <= flex.MAX_CARDS
    assert bubbles[-1]["body"]["contents"][0]["text"] == f"還有 {25 - cards} 家有位"


def test_detail_calendar(service):
    message = flex.render(service.handle("米其林 侯布雄"))[0]
    text = json.dumps(message, ensure_ascii=False)
    assert "最早 12/1（二） 18:00" in text
    # 有位的日子點了看那天：送出「米其林 侯布雄 12/1 2位」
    sent = [a["text"] for a in actions(message) if a["type"] == "message"]
    assert "米其林 侯布雄 12/1 2位" in sent
    # 沒開放訂位的日子有刪除線
    assert any(n.get("decoration") == "line-through" for n in walk(message["contents"]))


def test_size_guard_drops_cards():
    """20 家、每家每天 12 個時段：carousel 太大時少放幾張店家卡片，總覽還是第一張"""
    days = tuple(date(2026, 11, 29 + i) if i < 2 else date(2026, 12, i - 1) for i in range(14))
    times = tuple(f"{h:02d}:{m:02d}" for h in (11, 12, 18, 19, 20, 21) for m in (0, 30))
    venues = tuple(
        Venue(
            name=f"很長很長的餐廳名字第 {i} 家",
            stars=1,
            award="米其林一星",
            area="台北市大安區",
            cuisine="時尚法國菜",
            booking=f"https://inline.app/booking/{'x' * 80}{i}",
            map_link=f"https://ouyang.app/michelin?r=r{i}",
            phone="02-1234-5678",
            source="inline",
            note="預約需驗證電子郵件",
            slots=12,
            first=(days[0], "11:00"),
            days={days[0]: DaySlots(times, 16)},
            new=frozenset({(days[0], "18:30")}),
        )
        for i in range(20)
    )
    outcome = Outcome(2, days, (days[0],), "全天", venues, with_slots=30, total_slots=400)
    message = flex.render(View("results", NOW.date(), Query(start=days[0]), outcome))[0]
    carousel = message["contents"]
    assert size(carousel) <= flex.MAX_CAROUSEL_BYTES
    bubbles = carousel["contents"]
    assert len(bubbles) <= 12
    # 第一張還是總覽（紅色標頭），最後一張列出沒放卡片的那幾家
    assert bubbles[0]["header"]["backgroundColor"] == flex.STAR
    cards = len(bubbles) - 2
    assert 1 <= cards < flex.MAX_CARDS
    assert bubbles[-1]["body"]["contents"][0]["text"] == f"還有 {30 - cards} 家有位"


def test_postback_text():
    assert flex.postback_text("mich|米其林 晚餐 2位", {"date": "2026-12-05"}) == "米其林 晚餐 2位 12/5"
    assert flex.postback_text("mich|米其林 2位", None) == "米其林 2位"
    assert flex.postback_text("other", {"date": "2026-12-05"}) is None


@pytest.mark.parametrize("command", COMMANDS)
def test_telegram_limits(service, command):
    message = tg.render(service.handle(command))
    assert 0 < len(message.text) <= 4096
    for row in message.keyboard:
        assert 1 <= len(row) <= 8
        for button in row:
            data = button["callback_data"]
            assert len(data.encode()) <= 64
            assert data == tg.NOOP or parse(data, NOW.date()) is not None, button


def test_telegram_marks_current_choice(service):
    message = tg.render(service.handle("米其林 明天 晚餐 4位"))
    buttons = {b["text"]: b["callback_data"] for row in message.keyboard for b in row}
    assert buttons["✓ 晚餐"] == tg.NOOP and buttons["✓ 4 位"] == tg.NOOP
    assert buttons["午餐"] == "米其林 11/30 午餐 4位"


def test_telegram_escapes_html():
    venue = Venue(name="<b>Bad & Co</b>", stars=1, slots=1, first=(date(2026, 11, 29), "18:00"),
                  days={date(2026, 11, 29): DaySlots(("18:00",), 1)})
    outcome = Outcome(2, (date(2026, 11, 29),), (date(2026, 11, 29),), "全天", (venue,), with_slots=1, total_slots=1)
    text = tg.render(View("results", NOW.date(), Query(start=date(2026, 11, 29)), outcome)).text
    assert "&lt;b&gt;Bad &amp; Co&lt;/b&gt;" in text and "<b>Bad" not in text
