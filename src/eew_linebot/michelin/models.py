"""michelin_availability 工具的結果 → 好畫的資料。

工具的結果有兩種：有符合條件時是 JSON（每家的時段、獎項、訂位網址…），
查不了或沒有符合的店時是一句話（例如「只查了 2 位、4 位、6 位的空位」）。
那句話是寫給 AI 看的，這裡挑常見的幾種改成給人看的說法。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta

from .query import TAIPEI, day_label, fold, money

_CLOCK = re.compile(r"\d{2}:\d{2}")
_TOTAL = re.compile(r"共\s*(\d+)\s*個")
_STARS = {"米其林三星": 3, "米其林二星": 2, "米其林一星": 1}


@dataclass(frozen=True)
class DaySlots:
    times: tuple[str, ...]
    # 那天共有幾個時段（網站一天最多列 12 個，多的只給總數）
    total: int


@dataclass(frozen=True)
class Price:
    """每人大約多少錢（新台幣，套餐的起價，不含服務費）；網站從店家菜單、官網整理的"""

    lunch: int | None = None
    dinner: int | None = None
    note: str = ""
    # 整理的年月 YYYY-MM
    as_of: str = ""

    def short(self) -> str:
        """「午 5,880・晚 8,880」「每人 4,750」「晚 5,980」"""
        lunch, dinner = self.lunch, self.dinner
        if lunch is not None and dinner is not None:
            return f"每人 {money(dinner)}" if lunch == dinner else f"午 {money(lunch)}・晚 {money(dinner)}"
        if dinner is not None:
            return f"晚 {money(dinner)}"
        if lunch is not None:
            return f"午 {money(lunch)}"
        return ""


def _price(raw) -> Price | None:
    if not isinstance(raw, dict):
        return None

    def amount(key: str) -> int | None:
        value = raw.get(key)
        return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None

    price = Price(amount("lunch"), amount("dinner"), str(raw.get("note") or ""), str(raw.get("as_of") or ""))
    return price if price.short() else None


@dataclass(frozen=True)
class Venue:
    name: str
    stars: int = 0
    award: str = ""
    area: str = ""
    cuisine: str = ""
    booking: str = ""
    # 要問店家的（source 是 manual）給的是官網
    website: str = ""
    phone: str = ""
    map_link: str = ""
    source: str = ""
    note: str = ""
    slots: int = 0
    first: tuple[date, str] | None = None
    # 有列出時段的日子
    days: dict[date, DaySlots] = field(default_factory=dict)
    # 也有位、但沒列出時段的日子（網站一家最多列 7 天）
    more_days: tuple[date, ...] = ()
    new: frozenset[tuple[date, str]] = frozenset()
    # 有給店名時：沒位子的日子 → 原因（額滿、公休…）
    unavailable: dict[date, str] = field(default_factory=dict)
    # 網站查不到價位的店是 None
    price: Price | None = None

    @property
    def open_days(self) -> list[date]:
        return sorted([*self.days, *self.more_days])

    @property
    def link(self) -> str:
        return self.booking or self.website

    def fresh(self, day: date) -> set[str]:
        return {t for d, t in self.new if d == day}

    def tel(self) -> str | None:
        """02-2181-9950#3261 → tel:0221819950（分機撥不進去，只留總機）"""
        main = re.split(r"[#轉]", self.phone)[0]
        digits = re.sub(r"[^\d+]", "", main)
        return f"tel:{digits}" if digits else None


@dataclass(frozen=True)
class Outcome:
    party: int
    # 資料查了哪幾天（還沒過去的）；dates 是這次問的那幾天
    covered: tuple[date, ...]
    dates: tuple[date, ...]
    time_label: str
    venues: tuple[Venue, ...]
    with_slots: int = 0
    total_slots: int = 0
    checked_at: datetime | None = None
    hours_ago: int | None = None
    warning: str = ""
    # 選的時段沒有、同樣幾天其他時段有的店：(店名, 幾個)
    elsewhere: tuple[tuple[str, int], ...] = ()
    no_slots: int | None = None
    no_data: int | None = None
    page: str = ""
    # 有給預算時：網站寫的預算（「每人 3,000 以下」）、價位不在範圍裡的店、沒有價位資料的店
    budget: str = ""
    over_budget: int | None = None
    no_price: int | None = None

    @property
    def new_count(self) -> int:
        return sum(len(v.new) for v in self.venues)

    def only(self, name: str) -> Outcome:
        """店名完全一樣的那幾家（「A」這種短店名會比對到一堆）；沒有完全一樣的就全部留著"""
        exact = tuple(v for v in self.venues if fold(v.name) == fold(name))
        return replace(self, venues=exact) if exact else self


@dataclass(frozen=True)
class Notice:
    """查不到東西時要說的話"""

    text: str
    # party：沒查這個人數；range：日期不在範圍裡；no_match：沒有這家店；empty：沒有符合條件的店；
    # stale：資料太舊；rate：查太多次；error：其他
    kind: str = "error"
    parties: tuple[int, ...] = ()
    covered: tuple[date, date] | None = None


def _date(text: str) -> date | None:
    try:
        return date.fromisoformat(text.strip())
    except (ValueError, AttributeError):
        return None


def _span(text: str) -> tuple[date, ...]:
    """2026-11-29～2026-12-12 → 每一天"""
    parts = [d for d in (_date(p) for p in str(text).split("～")) if d is not None]
    if not parts:
        return ()
    first, last = parts[0], parts[-1]
    days = []
    while first <= last and len(days) < 62:
        days.append(first)
        first += timedelta(days=1)
    return tuple(days)


def _slots(text: str) -> DaySlots:
    times = tuple(_CLOCK.findall(text))
    total = _TOTAL.search(text)
    return DaySlots(times, int(total[1]) if total else len(times))


def _stamp(text: str) -> tuple[date, str] | None:
    """「2026-12-04 18:00」"""
    day, _, clock = str(text).partition(" ")
    parsed = _date(day)
    return (parsed, clock) if parsed and _CLOCK.fullmatch(clock) else None


def _venue(raw: dict) -> Venue:
    days = {}
    for key, value in (raw.get("times") or {}).items():
        if (day := _date(key)) is not None:
            days[day] = _slots(str(value))
    unavailable = {}
    for key, value in (raw.get("unavailable") or {}).items():
        if (day := _date(key)) is not None:
            unavailable[day] = str(value)
    new = frozenset(s for s in (_stamp(t) for t in raw.get("new") or []) if s is not None)
    return Venue(
        name=str(raw.get("name", "")),
        stars=_STARS.get(raw.get("award", ""), 0),
        award=str(raw.get("award", "")),
        area=str(raw.get("area", "")),
        cuisine=str(raw.get("cuisine", "")),
        booking=_safe_url(raw.get("booking")),
        website=_safe_url(raw.get("website")),
        phone=str(raw.get("phone", "")),
        map_link=_safe_url(raw.get("map_link")),
        source=str(raw.get("source", "")),
        note=str(raw.get("note", "")),
        slots=int(raw.get("slots") or 0),
        first=_stamp(raw["first"]) if raw.get("first") else None,
        days=days,
        more_days=tuple(d for d in (_date(t) for t in raw.get("more_days") or []) if d is not None),
        new=new,
        unavailable=unavailable,
        price=_price(raw.get("price")),
    )


def _safe_url(value) -> str:
    """LINE 的按鈕只收 http(s)；網站那邊也擋過一次"""
    url = str(value or "").strip()
    return url if re.match(r"https?://", url) and len(url) <= 1000 and not re.search(r"\s", url) else ""


def parse_result(text: str, is_error: bool) -> Outcome | Notice:
    if not is_error:
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if isinstance(data, dict):
            return _outcome(data)
    return _notice(text)


def _outcome(data: dict) -> Outcome:
    checked_at = None
    if data.get("checked_at"):
        try:
            checked_at = datetime.strptime(data["checked_at"], "%Y-%m-%d %H:%M").replace(tzinfo=TAIPEI)
        except ValueError:
            pass
    return Outcome(
        party=int(data.get("party") or 0),
        covered=_span(data.get("days_covered", "")),
        dates=_span(data.get("dates", "")),
        time_label=str(data.get("time", "")),
        venues=tuple(_venue(r) for r in data.get("restaurants") or [] if isinstance(r, dict)),
        with_slots=int(data.get("restaurants_with_slots") or 0),
        total_slots=int(data.get("total_slots") or 0),
        checked_at=checked_at,
        hours_ago=data.get("hours_ago"),
        warning=str(data.get("warning", "")),
        elsewhere=tuple(
            (str(e.get("name", "")), int(e.get("other_slots") or 0)) for e in data.get("only_other_times") or []
        ),
        no_slots=data.get("no_slots"),
        no_data=data.get("no_data"),
        page=_safe_url(data.get("page")),
        budget=str(data.get("budget", "")),
        over_budget=data.get("over_budget"),
        no_price=data.get("no_price"),
    )


def _notice(text: str) -> Notice:
    text = text.strip()
    if m := re.search(r"只查了 (.+?)的空位，沒有 (\d+) 位", text):
        parties = tuple(int(n) for n in re.findall(r"(\d+) 位", m[1]))
        listed = "、".join(str(n) for n in parties)
        return Notice(f"沒有查 {m[2]} 位的空位，目前只查 {listed} 位", "party", parties=parties)
    if m := re.search(r"空位只查到 (\d{4}-\d{2}-\d{2})～(\d{4}-\d{2}-\d{2})", text):
        first, last = _date(m[1]), _date(m[2])
        return Notice(f"空位只查到 {day_label(first)}～{day_label(last)}，換一天看看", "range", covered=(first, last))
    if m := re.search(r"空位資料裡沒有「(.+?)」", text):
        return Notice(f"找不到「{m[1]}」：只有星級餐廳有查空位，店名可以只打一部分", "no_match")
    if text.startswith("空位資料裡沒有符合的店"):
        return Notice("這個地區或星等沒有星級餐廳，放寬條件再查一次", "empty")
    if m := re.search(r"價位都不在(每人 .+?)裡（(\d+) 家超出預算、(\d+) 家沒有價位資料）", text):
        detail = "、".join(
            part for part in (f"{m[2]} 家超出" if m[2] != "0" else "", f"{m[3]} 家查不到價位" if m[3] != "0" else "") if part
        )
        return Notice(f"沒有{m[1]}的星級餐廳（{detail}），放寬預算再查", "budget")
    if "都過了" in text or text.startswith("還沒有空位資料"):
        return Notice("空位資料太舊了：ouyang.app 的爬蟲可能沒在跑，晚點再試", "stale")
    if text.startswith("查太多次"):
        return Notice("大家查得太兇了，等一分鐘再試 🙏", "rate")
    # 寫給 AI 的後半句（「；可以改查…」）不給人看
    return Notice(text.split("；")[0] or "查詢失敗，等一下再試", "error")
