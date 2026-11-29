"""地震速報的對話畫面：bot_logic 決定要顯示哪一個，quake.flex（LINE）和 quake.telegram 各自畫出來。

通知條件的白話說明也在這裡，兩邊共用；條件本身在 Subscriber.wants_alert，改了那邊這裡也要改。
"""

from __future__ import annotations

from dataclasses import dataclass

from ..subscribers import COUNTRY_NAMES, Subscriber
from .alert import Alert

# 選單上可以點的地區（四川用打字的：預設沒有監聽四川，見 config.DEFAULT_REGIONS）
MENU_COUNTRIES = ("tw", "jp", "fj")


@dataclass(frozen=True)
class Subscription:
    """畫面用的訂閱快照：之後 store 再改，已經做好的畫面也不會變"""

    countries: tuple[str, ...]
    pos: str | None

    @classmethod
    def of(cls, sub: Subscriber | None) -> Subscription | None:
        if sub is None or not sub.countries:
            return None
        return cls(tuple(sub.countries), sub.pos)

    @property
    def city(self) -> str:
        """台灣的所在地：縣市名或「全國」"""
        return city_label(self.pos)

    def label(self, country: str) -> str:
        """台灣・臺北市、日本"""
        return f"台灣・{self.city}" if country == "tw" else COUNTRY_NAMES[country]

    def summary(self) -> str:
        return "、".join(self.label(c) for c in self.countries)


def city_label(pos: str | None) -> str:
    return "全國" if pos in (None, "all") else pos


def has(sub: Subscription | None, country: str) -> bool:
    return sub is not None and country in sub.countries


def rule(country: str, pos: str | None = None) -> str:
    """什麼時候會通知，一句話"""
    if country == "tw":
        if pos in (None, "all"):
            return "台灣發布的速報都通知"
        return "震央 60 公里內都通知，越遠要越大才通知"
    return {
        "jp": "最大震度 5 弱以上才通知",
        "fj": "規模大於 5 才通知",
        "sc": "四川發布的預警都通知",
    }[country]


# 台灣有設定縣市時的門檻：震央到縣市的距離 → 條件（最大震度是這筆速報預估的最大值）
TW_TIERS = [
    ("60 公里內", "都通知"),
    ("60～100 公里", "規模 4.8 以上且最大震度 3，或最大震度 4 以上"),
    ("100～180 公里", "規模 5 以上且最大震度 4，或最大震度 5 以上"),
    ("更遠", "規模 6 以上且最大震度 4，或最大震度 5 以上"),
]

DISCLAIMER = "各地發布速報的標準不一樣，推薦台灣和福建。速報是預估，不一定準。"

# 選單上的打字範例：（指令, 說明）
EXAMPLES = [
    ("地震 台灣 台北", "訂閱台灣，所在地臺北市"),
    ("地震 日本", "訂閱日本"),
    ("地震 取消 日本", "取消訂閱"),
]


def resubscribe_command(country: str) -> str:
    """重新訂閱：台灣要先選縣市"""
    return "地震 台灣" if country == "tw" else f"地震 {COUNTRY_NAMES[country]}"


@dataclass(frozen=True)
class Home:
    """「地震」、說明；看不懂的指令也回這個，unknown 是使用者打的字"""

    sub: Subscription | None
    michelin: bool = False
    unknown: str = ""


@dataclass(frozen=True)
class CityPicker:
    """「地震 台灣」：選台灣的所在縣市"""

    sub: Subscription | None


@dataclass(frozen=True)
class Subscribed:
    """訂閱、改縣市、已經訂閱了（change 是 Change.kind）"""

    sub: Subscription
    country: str
    change: str
    old_pos: str | None = None


@dataclass(frozen=True)
class Status:
    """我的訂閱；只打「地震 取消」時 choosing 是 True（問要取消哪一個）"""

    sub: Subscription | None
    choosing: bool = False


@dataclass(frozen=True)
class Unsubscribed:
    sub: Subscription | None
    country: str
    # False 是本來就沒有訂閱
    removed: bool


@dataclass(frozen=True)
class Sample:
    """看範例：一則標明是範例的速報"""

    alert: Alert


@dataclass(frozen=True)
class Closed:
    """「地震 關閉」：舊版的選單按鈕，收起來就好"""


Screen = Home | CityPicker | Subscribed | Status | Unsubscribed | Sample | Closed
