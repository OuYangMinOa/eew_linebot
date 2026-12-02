"""米其林空位：解析指令 → 問 ouyang.app → 整理成要畫的畫面（View）。

LINE（flex.py）和 Telegram（telegram.py）各自把 View 畫出來，指令和查詢的邏輯只有這一份。
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .client import McpError, MichelinClient
from .models import Notice, Outcome, Venue, parse_result
from .query import Command, Query, md, next_weekend, now_taipei, parse, weekend

logger = logging.getLogger(__name__)

# 網站一次最多給 20 家
LIMIT = 20
# 網站上的空位頁（要登入）；工具結果的 page 會給完整網址，沒給時用這個
SITE = "https://ouyang.app/michelin/availability"
# 網站目前查這幾個人數（ouyang.app 的爬蟲設定）
PARTIES = (2, 4, 6)
# 星級餐廳大多在這幾個地方（台南、新竹各一家，用打字的）
AREAS = ("台北", "台中", "高雄")
# 預算的快速選項（每人上限）；其他金額用打字的（「米其林 4000以下」「米其林 6000以上」）
BUDGETS = (3000, 5000)


@dataclass(frozen=True)
class View:
    # menu：入口；results：某段時間哪幾家有位；detail：指定店名，看那幾家每一天；
    # help；notice：查不到、條件不對；pick_date：列出能選的日期（Telegram 用）
    kind: str
    today: date
    query: Query = Query()
    outcome: Outcome | None = None
    notice: Notice | None = None


class MichelinService:
    def __init__(self, client: MichelinClient, now: Callable[[], datetime] = now_taipei) -> None:
        self.client = client
        self._now = now

    def handle(self, text: str) -> View | None:
        """不是米其林的指令回傳 None"""
        today = self._now().date()
        command = parse(text, today)
        if command is None:
            return None
        return self.view(command, today)

    def view(self, command: Command, today: date) -> View:
        query = command.query
        if command.kind == "help":
            return View("help", today)
        if command.kind == "bib":
            return View("notice", today, notice=Notice("空位只有星級餐廳，必比登推薦沒有查訂位 🙇", "bib"))
        if command.kind == "invalid":
            return View("notice", today, notice=Notice(command.message, "invalid"))
        if command.kind == "menu":
            # 入口的統計（近兩週 2 位有幾家）；查不到也照樣給選單
            result = self._ask(query, 1)
            return View("menu", today, query, outcome=result if isinstance(result, Outcome) else None)
        if command.kind == "pick_date":
            result = self._ask(query, 1)
            if isinstance(result, Notice):
                return View("notice", today, query, notice=result)
            return View("pick_date", today, query, outcome=result)

        result = self._ask(query, LIMIT)
        if isinstance(result, Notice):
            return View("notice", today, query, notice=result)
        if query.restaurant:
            return View("detail", today, query, outcome=result.only(query.restaurant))
        return View("results", today, query, outcome=result)

    def _ask(self, query: Query, limit: int) -> Outcome | Notice:
        try:
            tool = self.client.availability(query.tool_args(limit))
        except McpError as exc:
            return Notice(str(exc), "error")
        return parse_result(tool.text, tool.is_error)


# ---- 兩邊畫面共用的文字 ----


def updated_text(outcome: Outcome | None, today: date) -> str:
    """11:02 更新（1 小時前）"""
    if outcome is None or outcome.checked_at is None:
        return ""
    at = outcome.checked_at
    when = f"{at:%H:%M}" if at.date() == today else f"{md(at.date())} {at:%H:%M}"
    hours = outcome.hours_ago
    if hours is None:
        return f"{when} 更新"
    return f"{when} 更新（{'不到 1' if hours < 1 else hours} 小時前）"


def conditions_text(query: Query, party: int) -> str:
    """晚餐・2 位・台北・3 星・3,000 以下"""
    parts = [query.time_label(), f"{party} 位", query.area_label()]
    if query.awards:
        parts.append("、".join(f"{s} 星" for s in query.awards))
    if budget := query.budget_label():
        parts.append(budget)
    return "・".join(parts)


def budget_text(outcome: Outcome) -> str:
    """有給預算時，哪些店沒列出來：「只算每人 3,000 以下的那一餐；11 家超出、4 家查不到價位」"""
    if not outcome.budget:
        return ""
    skipped = []
    if outcome.over_budget:
        skipped.append(f"{outcome.over_budget} 家超出")
    if outcome.no_price:
        skipped.append(f"{outcome.no_price} 家查不到價位")
    text = f"只算{outcome.budget}的那一餐（套餐價，不含服務費）"
    return f"{text}；{'、'.join(skipped)}" if skipped else text


def single_day(outcome: Outcome, query: Query) -> date | None:
    """這次只問一天的話是哪一天"""
    if len(outcome.dates) == 1:
        return outcome.dates[0]
    return query.single_day


def detail_query(venue: Venue, query: Query) -> Query:
    """看這一家：人數、時段、預算照舊，日期不限"""
    return Query(
        party=query.party,
        meal=query.meal,
        window=query.window,
        restaurant=venue.name,
        min_budget=query.min_budget,
        max_budget=query.max_budget,
    )


def broaden(query: Query) -> list[tuple[str, str, Query]]:
    """沒有空位時放寬條件的建議：（按鈕字, 小字, 查詢）"""
    out = []
    if query.min_budget is not None or query.max_budget is not None:
        out.append(("不限價位", "每人多少都行", query.any_budget()))
    if query.meal or query.window:
        out.append(("全天", "不限時段", query.any_time()))
    if query.start is not None:
        out.append(("近兩週", "不限日期", query.any_day()))
    if query.area:
        out.append(("全台", "不限地區", query.but(area="")))
    if query.awards:
        out.append(("不限星等", "一到三星", query.but(awards=())))
    if query.party != 2:
        out.append(("2 位", "人少比較好訂", query.but(party=2)))
    return out[:3]


@dataclass(frozen=True)
class Option:
    label: str
    query: Query
    # 跟現在的條件一樣（Telegram 打勾，LINE 的 Quick Reply 不列）
    current: bool = False


def refinements(view: View) -> dict[str, list[Option]]:
    """換一個條件再查：日期、時段、人數、預算、地區五組，其他條件不變"""
    query, today = view.query, view.today

    def option(label: str, changed: Query) -> Option:
        return Option(label, changed, changed == query)

    saturday, sunday = weekend(today)
    weekend_option = option("週末", query.on(saturday, sunday))
    if saturday == today and sunday == today:
        # 星期日的「週末」就是今天，改給下週末
        weekend_option = option("下週末", query.on(*next_weekend(today)))
    groups = {
        "date": [
            option("今天", query.on(today)),
            option("明天", query.on(today + timedelta(days=1))),
            weekend_option,
            option("近兩週", query.any_day()),
        ],
        "time": [
            option("午餐", query.but(meal="lunch", window=None)),
            option("晚餐", query.but(meal="dinner", window=None)),
            option("全天", query.any_time()),
        ],
        "party": [option(f"{n} 位", query.but(party=n)) for n in PARTIES],
        "budget": [option(f"{n // 1000}千以下", query.under(n)) for n in BUDGETS] + [option("不限價位", query.any_budget())],
    }
    if not query.restaurant:
        groups["area"] = [option("全台", query.but(area=""))] + [option(a, query.but(area=a)) for a in AREAS]
    return groups
