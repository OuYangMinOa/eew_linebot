from datetime import date

import pytest

from eew_linebot.michelin.query import Query, parse, weekend

SUNDAY = date(2026, 11, 29)


def search(text: str, today: date = SUNDAY) -> Query:
    command = parse(text, today)
    assert command is not None and command.kind == "search", (text, command)
    return command.query


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("米其林 明天 晚餐 4位 台北", Query(party=4, start=date(2026, 11, 30), meal="dinner", area="台北")),
        ("米其林明天晚餐兩位", Query(start=date(2026, 11, 30), meal="dinner")),
        ("米其林 今晚", Query(start=SUNDAY, meal="dinner")),
        ("米其林 12月5日 中午 6人", Query(party=6, start=date(2026, 12, 5), meal="lunch")),
        ("米其林 12/5-12/7", Query(start=date(2026, 12, 5), end=date(2026, 12, 7))),
        ("米其林 12/5~7 晚上7點", Query(start=date(2026, 12, 5), end=date(2026, 12, 7), window=("18:00", "20:00"))),
        ("米其林 週六 7點左右", Query(start=date(2026, 12, 5), window=("18:00", "20:00"))),
        ("米其林 下週末 台中", Query(start=date(2026, 12, 5), end=date(2026, 12, 6), area="台中")),
        ("米其林 週末 三星 二星", Query(start=SUNDAY, awards=(3, 2))),
        ("米其林 8點以後", Query(window=("20:00", "23:59"))),
        ("米其林 晚上8點前", Query(window=("00:00", "20:00"))),
        ("米其林 7-9點", Query(window=("19:00", "21:00"))),
        ("米其林 07:00-09:30", Query(window=("07:00", "09:30"))),
        ("米其林 早餐", Query(meal="breakfast")),
        ("米其林 全天 6位", Query(party=6)),
        ("米其林 近兩週 4位", Query(party=4)),
        ("米其林 2026-12-05", Query(start=date(2026, 12, 5))),
        ("米其林 5號", Query(start=date(2026, 12, 5))),
        ("米其林 大安區 明天", Query(start=date(2026, 11, 30), area="大安區")),
        ("米其林 台北中山區", Query(area="中山區")),
        ("米其林 頤宮", Query(restaurant="頤宮")),
        ("米其林 頤宮有位嗎", Query(restaurant="頤宮")),
        ("米其林 明天晚餐有沒有位子", Query(start=date(2026, 11, 30), meal="dinner")),
        ("米其林 欣葉 鐘菜 2位", Query(restaurant="欣葉 鐘菜")),
        ("米其林 俺達的肉屋 明晚", Query(start=date(2026, 11, 30), meal="dinner", restaurant="俺達的肉屋")),
        ("米其林 Restaurant 12 2位", Query(restaurant="Restaurant 12")),
        ("米其林 富錦樹台菜香檳 (松山) 12/5", Query(start=date(2026, 12, 5), restaurant="富錦樹台菜香檳 (松山)")),
        # 全形字
        ("米其林　１２／５　４位", Query(party=4, start=date(2026, 12, 5))),
    ],
)
def test_parse(text, expected):
    assert search(text) == expected


def test_kinds():
    assert parse("早安", SUNDAY) is None
    assert parse("地震 台灣", SUNDAY) is None
    assert parse("米其林", SUNDAY).kind == "menu"
    assert parse("米其林空位", SUNDAY).kind == "menu"
    assert parse("米其林 說明", SUNDAY).kind == "help"
    assert parse("米其林 必比登", SUNDAY).kind == "bib"
    picked = parse("米其林 選日期 12/5 晚餐", SUNDAY)
    assert picked.kind == "pick_date" and picked.query == Query(meal="dinner")
    assert "1～30" in parse("米其林 40位", SUNDAY).message
    assert parse("米其林 2/30", SUNDAY).kind == "invalid"


def test_dates_near_new_year():
    assert search("米其林 1/3", date(2026, 12, 29)).start == date(2027, 1, 3)
    assert search("米其林 12/30-1/2", date(2026, 12, 29)) == Query(start=date(2026, 12, 30), end=date(2027, 1, 2))


def test_weekdays_and_weekends():
    wednesday = date(2026, 12, 2)
    assert weekend(wednesday) == (date(2026, 12, 5), date(2026, 12, 6))
    assert weekend(date(2026, 12, 5)) == (date(2026, 12, 5), date(2026, 12, 6))
    # 星期日的「週末」只剩今天
    assert weekend(SUNDAY) == (SUNDAY, SUNDAY)
    assert search("米其林 週六", wednesday).start == date(2026, 12, 5)
    assert search("米其林 下週六", wednesday).start == date(2026, 12, 12)
    assert search("米其林 下週", wednesday) == Query(start=date(2026, 12, 7), end=date(2026, 12, 13))


@pytest.mark.parametrize(
    "query",
    [
        Query(),
        Query(party=6, start=date(2026, 12, 5), meal="lunch", area="台中", awards=(3, 1)),
        Query(start=date(2026, 12, 5), end=date(2026, 12, 6), window=("18:00", "20:00")),
        Query(window=("07:00", "08:30"), restaurant="渥達尼斯磨坊"),
        Query(meal="breakfast", restaurant="La Vie by Thomas Bühner"),
        Query(start=date(2026, 12, 2), restaurant="A"),
        Query(restaurant="Circum-", meal="dinner"),
        Query(restaurant="富錦樹台菜香檳 (松山)", area="大安區"),
    ],
)
def test_command_round_trip(query):
    """按鈕送出的指令解析回來要是同一個查詢"""
    command = query.command()
    assert command.startswith("米其林")
    assert parse(command, SUNDAY).query == query


def test_tool_args():
    assert Query().tool_args(20) == {"party": 2, "limit": 20}
    full = Query(party=4, start=date(2026, 12, 5), end=date(2026, 12, 6), meal="dinner", restaurant="頤宮", area="台北", awards=(3, 2))
    assert full.tool_args(10) == {
        "party": 4,
        "limit": 10,
        "date": "2026-12-05",
        "date_to": "2026-12-06",
        "meal": "dinner",
        "restaurant": "頤宮",
        "area": "台北",
        "awards": ["3", "2"],
    }
    # 早餐沒有對應的 meal，用起訖時間
    assert Query(meal="breakfast").tool_args(1)["time_from"] == "00:00"
    assert Query(meal="lunch", window=("18:00", "19:00")).tool_args(1) == {"party": 2, "limit": 1, "time_from": "18:00", "time_to": "19:00"}


def test_labels():
    assert Query().date_label(SUNDAY) == "近兩週"
    assert Query(start=SUNDAY).date_label(SUNDAY) == "今天 11/29（日）"
    assert Query(start=date(2026, 12, 5), end=date(2026, 12, 6)).date_label(SUNDAY) == "12/5（六）～12/6（日）"
    assert Query(window=("18:00", "20:00")).time_label() == "18:00–20:00"
    assert Query(meal="lunch").time_label() == "午餐"
