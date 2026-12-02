"""米其林空位的每人預算：解析「3000以下」這類寫法、網站回的價位、LINE 和 Telegram 畫面。

fixtures/michelin_budget_results.json 是 ouyang.app 的 michelin_availability 工具（加了預算之後的版本）
真的回過的結果：2026-12-02 23:02 那次爬蟲的資料，在本機跑網站查的，站內連結換成 https://ouyang.app。
每一筆附上當時送出的指令，參數就是 bot 解析那段指令得到的。
"""

import json
from datetime import date, datetime
from pathlib import Path

import pytest

from conftest import FakeClient
from eew_linebot.michelin import flex
from eew_linebot.michelin import telegram as tg
from eew_linebot.michelin.models import Outcome, Price, parse_result
from eew_linebot.michelin.query import TAIPEI, Query, parse
from eew_linebot.michelin.service import LIMIT, MichelinService, budget_text, refinements
from test_michelin_render import actions, walk

FIXTURES = Path(__file__).parent / "fixtures" / "michelin_budget_results.json"
# 資料是 23:02 查的；2026-12-02 是星期三
NOW = datetime(2026, 12, 2, 23, 36, tzinfo=TAIPEI)
TODAY = NOW.date()
RESULTS = json.loads(FIXTURES.read_text(encoding="utf-8"))


@pytest.fixture
def service() -> MichelinService:
    return MichelinService(FakeClient(RESULTS), now=lambda: NOW)


def search(text: str) -> Query:
    command = parse(text, TODAY)
    assert command is not None and command.kind == "search", (text, command)
    return command.query


# ---- 解析 ----


@pytest.mark.parametrize(
    ("text", "low", "high"),
    [
        ("米其林 3000以下", None, 3000),
        ("米其林 三千以內", None, 3000),
        ("米其林 預算3000", None, 3000),
        ("米其林 5k內", None, 5000),
        ("米其林 $3,000以下", None, 3000),
        ("米其林 每人兩千五以下", None, 2500),
        ("米其林 1.5萬以下", None, 15000),
        ("米其林 6000以上", 6000, None),
        ("米其林 6千起跳", 6000, None),
        ("米其林 2000-4000元", 2000, 4000),
        ("米其林 2千到4千", 2000, 4000),
        ("米其林 預算 4000~2000", 2000, 4000),
    ],
)
def test_budget_phrases(text, low, high):
    query = search(text)
    assert (query.min_budget, query.max_budget) == (low, high)
    # 「每人」「預算」這些字不會被當成店名
    assert query.restaurant == ""


def test_budget_with_other_conditions():
    assert search("米其林 明天 晚餐 4位 台北 3000以下") == Query(
        party=4, start=date(2026, 12, 3), meal="dinner", area="台北", max_budget=3000
    )
    assert search("米其林 頤宮 5000以下") == Query(restaurant="頤宮", max_budget=5000)
    # 沒寫單位的「5-12」「18:00-20:00」不是錢
    assert search("米其林 12/5-12/7") == Query(start=date(2026, 12, 5), end=date(2026, 12, 7))
    assert search("米其林 18:00-20:00") == Query(window=("18:00", "20:00"))
    # 太小的不像每人預算，留給店名（會回「找不到」）
    assert search("米其林 50以下").max_budget is None


@pytest.mark.parametrize(
    "query",
    [
        Query(max_budget=3000),
        Query(min_budget=6000),
        Query(min_budget=2000, max_budget=4000, area="台北", party=4),
        Query(start=date(2026, 12, 3), meal="dinner", max_budget=2500, restaurant="態芮"),
    ],
)
def test_budget_command_round_trip(query):
    assert search(query.command()) == query


def test_budget_tool_args_and_labels():
    query = Query(min_budget=2000, max_budget=4000)
    assert query.tool_args(LIMIT) == {"party": 2, "limit": LIMIT, "min_budget": 2000, "max_budget": 4000}
    assert query.budget_label() == "2,000–4,000"
    assert Query(max_budget=3000).budget_label() == "3,000 以下"
    assert Query(min_budget=6000).budget_label() == "6,000 以上"
    assert Query().budget_label() == "" and "max_budget" not in Query().tool_args(LIMIT)


# ---- 網站回的結果 ----


def outcome(name: str) -> Outcome:
    result = parse_result(RESULTS[name]["text"], RESULTS[name]["is_error"])
    assert isinstance(result, Outcome), result
    return result


def test_prices_and_budget_counts():
    under = outcome("under_5000")
    assert under.budget == "每人 5,000 以下"
    assert under.over_budget > 0 and under.no_price == 4
    assert all(v.price is not None for v in under.venues)
    # 每一家列出的店，至少有一餐在預算裡
    for venue in under.venues:
        cheapest = min(p for p in (venue.price.lunch, venue.price.dinner) if p is not None)
        assert cheapest <= 5000, venue
    assert budget_text(under).startswith("只算每人 5,000 以下的那一餐")
    tairroir = outcome("tairroir_under_6000").venues[0]
    assert tairroir.price == Price(5880, 8880, "", "2026-12")
    assert tairroir.price.short() == "午 5,880・晚 8,880"
    assert Price(4750, 4750).short() == "每人 4,750" and Price(None, 5980).short() == "晚 5,980"


def test_budget_notice():
    notice = parse_result(RESULTS["under_500"]["text"], RESULTS["under_500"]["is_error"])
    assert notice.kind == "budget"
    assert notice.text == "沒有每人 500 以下的星級餐廳（57 家超出、4 家查不到價位），放寬預算再查"


# ---- 畫面 ----


@pytest.mark.parametrize("name", list(RESULTS))
def test_line_screens_with_budget(service, name):
    command = RESULTS[name]["command"]
    view = service.handle(command)
    message = flex.render(view)[0]
    assert len(message["altText"]) <= 400
    assert len(message.get("quickReply", {}).get("items", [])) <= 13
    for action in actions(message):
        assert len(action.get("label", "")) <= 20, action
        if action["type"] == "message":
            assert parse(action["text"], TODAY) is not None, action
    texts = [n.get("text", "") for n in walk(message["contents"]) if n.get("type") == "text"]
    if view.kind in ("results", "detail") and view.outcome and view.outcome.venues:
        # 店家卡片寫每人大約多少
        assert any(t.startswith("💰 ") for t in texts), name


def test_quick_reply_offers_budgets(service):
    view = service.handle("米其林 明天 晚餐 3000以下")
    labels = [item["action"]["label"] for item in flex.render(view)[0]["quickReply"]["items"]]
    # 現在是 3 千以下，可以換 5 千或不限
    assert "5千以下" in labels and "不限價位" in labels and "3千以下" not in labels
    groups = refinements(view)
    assert [o.label for o in groups["budget"] if o.current] == ["3千以下"]


def test_over_budget_days_in_calendar(service):
    """態芮晚餐 8,880：只看晚餐、6,000 以下時，有時段但超出預算的那天標成「超出預算」，點了看那天不限預算"""
    view = service.handle("米其林 態芮 晚餐 6000以下")
    message = flex.render(view)[0]
    texts = [n.get("text", "") for n in walk(message["contents"]) if n.get("type") == "text"]
    assert "超出預算" in texts
    taps = [a["text"] for a in actions(message) if a["type"] == "message"]
    assert any(t.startswith("米其林 態芮 12/4 晚餐") and "元" not in t for t in taps), taps


def test_budget_notice_screen(service):
    view = service.handle("米其林 500以下")
    assert view.kind == "notice" and view.notice.kind == "budget"
    labels = [a.get("label") for a in actions(flex.render(view)[0])]
    assert "不限價位" in labels and "5千以下" in labels


def test_telegram_shows_prices_and_budget_row(service):
    message = tg.render(service.handle("米其林 5000以下"))
    assert "只算每人 5,000 以下的那一餐" in message.text
    assert "起</i>" in message.text  # 店名後面的小字有價位
    buttons = [b for row in message.keyboard for b in row]
    assert {"✓ 5千以下", "3千以下", "不限價位"} <= {b["text"] for b in buttons}
    for button in buttons:
        assert len(button["callback_data"].encode()) <= 64
        assert button["callback_data"] == tg.NOOP or parse(button["callback_data"], TODAY) is not None
