from datetime import datetime

from eew_linebot.bot_logic import handle_text
from eew_linebot.quake.alert import TAIPEI
from eew_linebot.quake.screens import (
    CityPicker,
    Closed,
    Home,
    Sample,
    Status,
    Subscribed,
    Subscription,
    Unsubscribed,
)
from eew_linebot.subscribers import SubscriberStore

NOW = datetime(2026, 11, 29, 14, 3, tzinfo=TAIPEI)


def make_store(tmp_path) -> SubscriberStore:
    return SubscriberStore(tmp_path / "subs.txt").load()


def test_irrelevant_message_ignored(tmp_path):
    store = make_store(tmp_path)
    assert handle_text(store, "u1", "早安") is None
    # 米其林的指令由 michelin 套件處理
    assert handle_text(store, "u1", "米其林") is None


def test_help_and_menu(tmp_path):
    store = make_store(tmp_path)
    for text in ("help", "小俠", "地震", " 地震 "):
        assert handle_text(store, "u1", text) == Home(None)
    assert handle_text(store, "u1", "help", michelin=True) == Home(None, michelin=True)


def test_unknown_command_shows_menu_with_notice(tmp_path):
    store = make_store(tmp_path)
    assert handle_text(store, "u1", "地震 胡言亂語") == Home(None, unknown="胡言亂語")


def test_city_flow(tmp_path):
    store = make_store(tmp_path)
    assert handle_text(store, "u1", "地震 台灣") == CityPicker(None)
    # 舊的兩段式選單（先選區域）也是直接選縣市
    assert handle_text(store, "u1", "地震 台灣 北部") == CityPicker(None)

    assert handle_text(store, "u1", "地震 台灣 臺北市") == Subscribed(Subscription(("tw",), "臺北市"), "tw", "new")
    assert store.get("u1").pos == "臺北市"

    moved = handle_text(store, "u1", "地震 台灣 高雄")
    assert moved == Subscribed(Subscription(("tw",), "高雄市"), "tw", "moved", "臺北市")
    assert handle_text(store, "u1", "地震 台灣 高雄").change == "same"
    # 選縣市的畫面知道目前在哪個縣市
    assert handle_text(store, "u1", "地震 台灣").sub.pos == "高雄市"


def test_status_and_cancel(tmp_path):
    store = make_store(tmp_path)
    assert handle_text(store, "u1", "地震 查詢") == Status(None)
    handle_text(store, "u1", "地震 日本")

    assert handle_text(store, "u1", "地震 查詢") == Status(Subscription(("jp",), None))
    assert handle_text(store, "u1", "地震 取消") == Status(Subscription(("jp",), None), choosing=True)

    assert handle_text(store, "u1", "地震 取消 日本") == Unsubscribed(None, "jp", True)
    assert store.get("u1") is None
    assert handle_text(store, "u1", "地震 取消 日本") == Unsubscribed(None, "jp", False)


def test_sample_uses_own_city(tmp_path):
    store = make_store(tmp_path)
    screen = handle_text(store, "u1", "地震 範例", now=NOW)
    assert isinstance(screen, Sample) and screen.alert.mode == "sample"
    # 沒設定縣市的人用臺北市
    assert screen.alert.place.city == "臺北市"

    handle_text(store, "u1", "地震 台灣 花蓮")
    assert handle_text(store, "u1", "地震 範例", now=NOW).alert.place.city == "花蓮縣"


def test_close(tmp_path):
    assert handle_text(make_store(tmp_path), "u1", "地震 關閉") == Closed()
