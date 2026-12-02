"""米其林空位的查詢指令：「米其林 明天 晚餐 4位 台北 3000以下」這類文字 ⇄ Query。

使用者可以隨便打（有沒有空格、全形半形、「今晚」「下週六」「7點左右」「三千以內」都行），
按鈕送出的指令則由 Query.command() 產生，解析回去要是同一個 Query。
日期、時間都是台灣時間；午餐、晚餐跟 ouyang.app 的空位頁一樣從 16:00 切開。
預算是每人多少錢（新台幣，套餐價、不含服務費），網站只留那一餐價位在範圍裡的時段。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone

PREFIX = "米其林"
TAIPEI = timezone(timedelta(hours=8), "Asia/Taipei")
DEFAULT_PARTY = 2
MAX_PARTY = 30
# date.weekday()：星期一是 0
WEEKDAY_NAMES = "一二三四五六日"

# 代號 → (名稱, 起, 迄)。早餐只有一兩家，網站上算在「全部時段」裡，這裡另外給個名字
MEALS: dict[str, tuple[str, str, str]] = {
    "breakfast": ("早餐", "00:00", "09:59"),
    "lunch": ("午餐", "10:00", "15:59"),
    "dinner": ("晚餐", "16:00", "23:59"),
}
STAR_WORDS = {3: "三星", 2: "二星", 1: "一星"}
HELP_WORDS = {"說明", "幫助", "help", "怎麼用", "教學", "指令", "?"}
# 預算合理的範圍（每人）：太小的多半是別的數字被當成錢
MIN_BUDGET, MAX_BUDGET = 100, 200_000


def money(amount: int) -> str:
    """3000 → 3,000"""
    return f"{amount:,}"


def now_taipei() -> datetime:
    return datetime.now(TAIPEI)


def md(day: date) -> str:
    """12/5"""
    return f"{day.month}/{day.day}"


def day_label(day: date) -> str:
    """12/5（六）"""
    return f"{day.month}/{day.day}（{WEEKDAY_NAMES[day.weekday()]}）"


def relative_name(day: date, today: date) -> str:
    return {0: "今天", 1: "明天", 2: "後天"}.get((day - today).days, "")


def fold(text: str) -> str:
    """比對店名用，跟網站的 michelin::fold 一樣：小寫、臺 → 台"""
    return unicodedata.normalize("NFKC", text).strip().lower().replace("臺", "台")


@dataclass(frozen=True)
class Query:
    party: int = DEFAULT_PARTY
    # 只看這段日子（含頭尾）；start 是 None 表示查得到的每一天（今天起兩週）
    start: date | None = None
    end: date | None = None
    # breakfast / lunch / dinner；window 是自訂的時段（HH:MM），有給就不看 meal
    meal: str | None = None
    window: tuple[str, str] | None = None
    restaurant: str = ""
    area: str = ""
    awards: tuple[int, ...] = ()
    # 每人預算（新台幣）；None 是那頭不限
    min_budget: int | None = None
    max_budget: int | None = None

    def but(self, **changes) -> Query:
        return replace(self, **changes)

    def any_budget(self) -> Query:
        return self.but(min_budget=None, max_budget=None)

    def under(self, amount: int) -> Query:
        return self.but(min_budget=None, max_budget=amount)

    def budget_label(self) -> str:
        """「3,000 以下」「6,000 以上」「2,000–4,000」；不限是空字串"""
        low, high = self.min_budget, self.max_budget
        if low is not None and high is not None:
            return f"{money(low)}–{money(high)}"
        if high is not None:
            return f"{money(high)} 以下"
        if low is not None:
            return f"{money(low)} 以上"
        return ""

    @property
    def single_day(self) -> date | None:
        if self.start is not None and (self.end is None or self.end == self.start):
            return self.start
        return None

    @property
    def last_day(self) -> date | None:
        return self.end or self.start

    def any_time(self) -> Query:
        return self.but(meal=None, window=None)

    def any_day(self) -> Query:
        return self.but(start=None, end=None)

    def on(self, start: date, end: date | None = None) -> Query:
        return self.but(start=start, end=None if end in (None, start) else end)

    def time_label(self) -> str:
        if self.window:
            return f"{self.window[0]}–{self.window[1]}"
        if self.meal:
            return MEALS[self.meal][0]
        return "全天"

    def date_label(self, today: date) -> str:
        if self.start is None:
            return "近兩週"
        if (one := self.single_day) is not None:
            relative = relative_name(one, today)
            return f"{relative} {day_label(one)}" if relative else day_label(one)
        return f"{day_label(self.start)}～{day_label(self.last_day)}"

    def area_label(self) -> str:
        return self.area or "全台"

    def command(self) -> str:
        """按鈕要送出的指令文字；店名放最前面，比較像人打的"""
        parts = [PREFIX]
        if self.restaurant:
            parts.append(self.restaurant)
        if self.start is not None:
            end = self.last_day
            parts.append(md(self.start) if end == self.start else f"{md(self.start)}-{md(end)}")
        if self.window:
            parts.append(f"{self.window[0]}-{self.window[1]}")
        elif self.meal:
            parts.append(MEALS[self.meal][0])
        parts.append(f"{self.party}位")
        if self.area:
            parts.append(self.area)
        parts.extend(STAR_WORDS[s] for s in sorted(self.awards, reverse=True))
        low, high = self.min_budget, self.max_budget
        if low is not None and high is not None:
            parts.append(f"{low}-{high}元")
        elif high is not None:
            parts.append(f"{high}元以下")
        elif low is not None:
            parts.append(f"{low}元以上")
        return " ".join(parts)

    def tool_args(self, limit: int) -> dict:
        """ouyang.app MCP 工具 michelin_availability 的參數"""
        args: dict = {"party": self.party, "limit": limit}
        if self.start is not None:
            args["date"] = self.start.isoformat()
            if self.last_day != self.start:
                args["date_to"] = self.last_day.isoformat()
        if self.window:
            args["time_from"], args["time_to"] = self.window
        elif self.meal == "breakfast":
            args["time_from"], args["time_to"] = MEALS["breakfast"][1:]
        elif self.meal:
            args["meal"] = self.meal
        if self.restaurant:
            args["restaurant"] = self.restaurant
        if self.area:
            args["area"] = self.area
        if self.awards:
            args["awards"] = [str(s) for s in sorted(self.awards, reverse=True)]
        if self.min_budget is not None:
            args["min_budget"] = self.min_budget
        if self.max_budget is not None:
            args["max_budget"] = self.max_budget
        return args


@dataclass(frozen=True)
class Command:
    # menu：只打「米其林」；help；search；pick_date：列出日期讓人選（Telegram 沒有日期選擇器）；
    # bib：問必比登（沒有空位資料）；invalid：條件不合理，message 寫原因
    kind: str
    query: Query = Query()
    message: str = ""


# ---- 解析 ----

_SEP = r"\s*(?:-|~|〜|–|—|到|至)\s*"
_DAY_END = r"\s*[日號号]?"
_ISO = re.compile(r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)")
_MD_RANGE = re.compile(
    r"(?<![\d:])(\d{1,2})\s*[/月]\s*(\d{1,2})" + _DAY_END + _SEP
    + r"(?:(\d{1,2})\s*[/月]\s*)?(\d{1,2})" + _DAY_END + r"(?![\d:點点時])"
)
_MD = re.compile(r"(?<![\d:])(\d{1,2})\s*[/月]\s*(\d{1,2})" + _DAY_END + r"(?![\d:])")

_WEEK = r"(?:週|周|禮拜|星期)"
_DAY_CHAR = r"([一二三四五六日天])"
_WEEKDAY_INDEX = {c: i for i, c in enumerate(WEEKDAY_NAMES)} | {"天": 6}

_PERIOD = r"(早上|上午|中午|下午|傍晚|晚上)?\s*"
# 一定要有「:」或「點」才算時間，不然會跟人數、日期搞混
_CLOCK = r"(\d{1,2})(?::(\d{2})|\s*[點点時](?:\s*(半)|\s*(\d{1,2})\s*分)?)"
_TIME_RANGE = re.compile(_PERIOD + _CLOCK + _SEP + _PERIOD + _CLOCK)
_BARE_RANGE = re.compile(r"(?<![\d:/])(\d{1,2})" + _SEP + _PERIOD + _CLOCK)
_TIME_EDGE = re.compile(_PERIOD + _CLOCK + r"\s*(以後|之後|後|以前|之前|前)(?!後)")
_TIME_ONE = re.compile(_PERIOD + _CLOCK + r"\s*(?:左右|前後|附近)?")

_MEAL_WORDS = re.compile(
    r"(早餐|早上)|(午餐|中午|午間|午飯|午市|lunch)|(晚餐|晚上|晚間|晚飯|晚市|宵夜|dinner)|(全天|整天|全日|不限時段|全部時段|所有時段)",
    re.I,
)
_CN_NUMBERS = {"一": 1, "二": 2, "兩": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
_PARTY = re.compile(r"(\d{1,3}|十[一二]|[一二兩两三四五六七八九十])\s*(?:位|個人|个人|人|名|pax\b|p\b)", re.I)
_PARTY_WORDS = re.compile(r"雙人|单人|單人")
_STARS = re.compile(r"([一二兩两三123])\s*(?:顆|颗)?\s*星級?")
_BIB = re.compile(r"必比登|bib", re.I)
_PICK_DATE = re.compile(r"選日期|选日期")
# 不限日期的說法（按鈕上的「近兩週」）
_ANY_DAY = re.compile(r"近兩週|近两周|兩週內|這兩週|最近|近期|全部日期|不限日期")
_ALL_AREA = re.compile(r"全台灣|全臺灣|全台|全臺|全國|全部地區|不限地區")
_CITY = re.compile(
    r"(台北|臺北|新北|基隆|桃園|新竹|苗栗|台中|臺中|彰化|南投|雲林|嘉義|台南|臺南|高雄|屏東|宜蘭|花蓮|台東|臺東|澎湖|金門|馬祖|連江)(?:市|縣)?"
)
_DISTRICT = re.compile(r"[\u4e00-\u9fff]{1,3}區|竹北市?")
# 整段都是這些字的就丟掉：「有沒有位子」「空位」「嗎」
_FILLER = re.compile(
    r"(?:有沒有|還有|沒有|有位|有|空位|訂位|位子|位置|座位|位|空檔|時段|查詢|查一下|查|哪家|哪間|哪些|哪裡|可以|可|訂|嗎|呢|吧|嘛|啊|的|喔|哦|請問|幫我|想要|想|要|去|吃|"
    r"每人|每位|人均|均消|預算|價位|價格|[?!,、。.~])+"
)
_DAY_OF_MONTH = re.compile(r"(?<![\d/月])(\d{1,2})\s*[日號号](?!\d)")
_FILLER_EDGE = re.compile(
    r"^(?:請問|幫我查|幫我|查一下|查|想吃|想訂|想去|我想)+|(?:有沒有位子?|還有位子?嗎?|有位子?嗎?|有空位嗎?|的空位|空位|訂位|嗎|呢|吧|[?!])+$"
)

# 預算（每人）：「3000以下」「三千以內」「5k內」「預算3000」「6000以上」「2000-4000元」「$3,000以下」
_AMOUNT = r"((?<![\d:/.,])\d[\d,]*(?:\.\d+)?\s*(?:千|k|萬|万)?|[一二兩两三四五六七八九十]\s*(?:千|萬|万)\s*[一二兩两三四五六七八九]?)"
_MONEY = r"(?:NT\$|\$)?\s*" + _AMOUNT + r"\s*(元|塊|块)?"
_BUDGET_RANGE = re.compile(r"(預算|budget)?\s*" + _MONEY + _SEP + _MONEY, re.I)
_BUDGET_UNDER = re.compile(r"(?:預算|budget)?\s*" + _MONEY + r"\s*(?:以下|以內|以内|之內|之内|內|内|有找)", re.I)
_BUDGET_OVER = re.compile(_MONEY + r"\s*(?:以上|起跳)", re.I)
_BUDGET_PLAIN = re.compile(r"(?:預算|budget)\s*" + _MONEY, re.I)
_CN_AMOUNT = re.compile(r"([一二兩两三四五六七八九十])\s*(千|萬|万)\s*([一二兩两三四五六七八九])?")
_NUM_AMOUNT = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(千|k|萬|万)?", re.I)
_UNITS = {"千": 1000, "k": 1000, "萬": 10_000, "万": 10_000}


def _closest(month: int, day: int, today: date) -> date:
    """只有月日：選離今天最近的那一年（12 月底打 1/3 是明年）"""
    candidates = []
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            candidates.append(date(year, month, day))
        except ValueError:
            pass
    if not candidates:
        raise ValueError(f"{month}/{day}")
    return min(candidates, key=lambda d: (abs((d - today).days), d < today))


def _next_weekday(today: date, index: int) -> date:
    return today + timedelta(days=(index - today.weekday()) % 7)


def next_monday(today: date) -> date:
    return today + timedelta(days=7 - today.weekday())


def weekend(today: date) -> tuple[date, date]:
    """這個週末：今天是星期日就只剩今天"""
    if today.weekday() == 6:
        return today, today
    saturday = _next_weekday(today, 5)
    return saturday, saturday + timedelta(days=1)


def next_weekend(today: date) -> tuple[date, date]:
    """下週末：下個星期一開始的那一週的六、日"""
    monday = next_monday(today)
    return monday + timedelta(days=5), monday + timedelta(days=6)


def _clock(period: str | None, hour: str, minute: str | None, half: str | None, minute2: str | None) -> str | None:
    h = int(hour)
    m = int(minute or minute2 or (30 if half else 0))
    if period in ("下午", "傍晚", "晚上") and h < 12:
        h += 12
    elif period == "中午" and h < 6:
        h += 12
    elif period is None and len(hour) == 1 and h >= 1:
        # 「7點」「7:30」沒說早上，訂餐廳多半是晚上；寫成 07:30 的照字面（按鈕送出的就是這種）
        h += 12
    if h > 23 or m > 59:
        return None
    return f"{h:02d}:{m:02d}"


def _shift(clock: str, minutes: int) -> str:
    total = max(0, min(23 * 60 + 59, int(clock[:2]) * 60 + int(clock[3:]) + minutes))
    return f"{total // 60:02d}:{total % 60:02d}"


class _Scanner:
    """從文字裡一段一段拿出認得的條件，拿掉的地方換成空白，剩下的就是店名"""

    def __init__(self, text: str) -> None:
        self.text = f" {text} "

    def take(self, pattern: re.Pattern) -> re.Match | None:
        return self.take_where(pattern, lambda _: True)

    def take_where(self, pattern: re.Pattern, keep) -> re.Match | None:
        """第一個 keep(match) 成立的"""
        for match in pattern.finditer(self.text):
            if keep(match):
                self.text = f"{self.text[: match.start()]} {self.text[match.end() :]}"
                return match
        return None


def _money_value(text: str) -> int | None:
    """「3000」「3,000」「3千」「3.5k」「三千」「兩千五」「1萬」→ 元；不像每人預算的回傳 None"""
    text = text.strip()
    if m := _CN_AMOUNT.fullmatch(text):
        unit = _UNITS[m[2]]
        value = _CN_NUMBERS[m[1]] * unit + (_CN_NUMBERS[m[3]] * unit // 10 if m[3] else 0)
    elif m := _NUM_AMOUNT.fullmatch(text):
        try:
            number = float(m[1].replace(",", ""))
        except ValueError:
            return None
        value = round(number * _UNITS.get((m[2] or "").lower(), 1))
    else:
        return None
    return value if MIN_BUDGET <= value <= MAX_BUDGET else None


def _take_budget(scan: _Scanner) -> tuple[int | None, int | None] | None:
    """(下限, 上限)；沒寫預算是 None"""

    def marked_range(m: re.Match) -> bool:
        # 「5-12」這種沒寫單位的不算錢（可能是日期、時間的一部分）
        marked = m[1] or m[3] or m[5] or "$" in m[0] or re.search(r"[千k萬万]", f"{m[2]}{m[4]}", re.I)
        return bool(marked) and _money_value(m[2]) is not None and _money_value(m[4]) is not None

    if m := scan.take_where(_BUDGET_RANGE, marked_range):
        low, high = sorted((_money_value(m[2]), _money_value(m[4])))
        return low, high
    for pattern, upper in ((_BUDGET_UNDER, True), (_BUDGET_OVER, False), (_BUDGET_PLAIN, True)):
        if m := scan.take_where(pattern, lambda m: _money_value(m[1]) is not None):
            amount = _money_value(m[1])
            return (None, amount) if upper else (amount, None)
    return None


def parse(text: str, today: date) -> Command | None:
    """解析一則訊息；不是「米其林」開頭的回傳 None"""
    raw = unicodedata.normalize("NFKC", text).strip()
    if not raw.startswith(PREFIX):
        return None
    rest = raw[len(PREFIX) :].strip()
    if rest.lower() in HELP_WORDS:
        return Command("help")
    scan = _Scanner(rest)
    fields: dict = {}
    found = False

    pick_date = scan.take(_PICK_DATE) is not None
    if scan.take(_BIB):
        return Command("bib")

    # 預算：先拿掉，「3000」才不會被當成別的數字
    if budget := _take_budget(scan):
        low, high = budget
        if low is not None:
            fields["min_budget"] = low
        if high is not None:
            fields["max_budget"] = high

    # 日期
    try:
        if m := scan.take(_ISO):
            fields["start"] = date(int(m[1]), int(m[2]), int(m[3]))
        elif m := scan.take(_MD_RANGE):
            start = _closest(int(m[1]), int(m[2]), today)
            end = _closest(int(m[3] or m[1]), int(m[4]), start)
            fields["start"], fields["end"] = (start, end) if end >= start else (end, start)
        elif m := scan.take(_MD):
            fields["start"] = _closest(int(m[1]), int(m[2]), today)
    except ValueError:
        return Command("invalid", message="看不懂這個日期，可以寫成「12/5」或「12月5日」")
    if "start" not in fields:
        relative = [
            (r"大後天", lambda: (today + timedelta(days=3),) * 2, None),
            (r"後天|后天", lambda: (today + timedelta(days=2),) * 2, None),
            (r"明晚", lambda: (today + timedelta(days=1),) * 2, "dinner"),
            (r"今晚", lambda: (today,) * 2, "dinner"),
            (r"明天|明日", lambda: (today + timedelta(days=1),) * 2, None),
            (r"今天|今日", lambda: (today,) * 2, None),
            (r"下(?:個)?" + _WEEK + "末", lambda: next_weekend(today), None),
            (r"(?:這個|這|本)?(?:週|周)末|(?:週|周|禮拜)六日", lambda: weekend(today), None),
        ]
        for pattern, days, meal in relative:
            if scan.take(re.compile(pattern)):
                fields["start"], fields["end"] = days()
                if meal:
                    fields["meal"] = meal
                break
        else:
            if m := scan.take(re.compile(r"下(?:個)?" + _WEEK + _DAY_CHAR)):
                fields["start"] = next_monday(today) + timedelta(days=_WEEKDAY_INDEX[m[1]])
            elif m := scan.take(re.compile(r"(?:這個|這|本)?" + _WEEK + _DAY_CHAR)):
                fields["start"] = _next_weekday(today, _WEEKDAY_INDEX[m[1]])
            elif scan.take(re.compile(r"下(?:個)?" + _WEEK)):
                monday = next_monday(today)
                fields["start"], fields["end"] = monday, monday + timedelta(days=6)
            elif scan.take(re.compile(r"(?:這個|這|本)" + _WEEK)):
                fields["start"], fields["end"] = today, today + timedelta(days=6 - today.weekday())
            elif m := scan.take(_DAY_OF_MONTH):
                # 只寫「5號」：這個月的，過了就是下個月的
                day, month, year = int(m[1]), today.month, today.year
                if day < today.day:
                    month, year = (1, year + 1) if month == 12 else (month + 1, year)
                try:
                    fields["start"] = date(year, month, day)
                except ValueError:
                    return Command("invalid", message="看不懂這個日期，可以寫成「12/5」或「12月5日」")
    if "start" not in fields and scan.take(_ANY_DAY):
        found = True
    if fields.get("end") == fields.get("start"):
        fields.pop("end", None)

    # 時間：先看有沒有寫幾點，再看午餐、晚餐
    if m := scan.take(_TIME_RANGE):
        a, b = _clock(m[1], m[2], m[3], m[4], m[5]), _clock(m[6], m[7], m[8], m[9], m[10])
        if a and b:
            fields["window"] = (a, b) if a <= b else (b, a)
    elif m := scan.take(_BARE_RANGE):
        b = _clock(m[2], m[3], m[4], m[5], m[6])
        a = _clock(m[2], m[1], None, None, None)
        if a and b:
            fields["window"] = (a, b) if a <= b else (b, a)
    elif m := scan.take(_TIME_EDGE):
        at = _clock(m[1], m[2], m[3], m[4], m[5])
        if at:
            fields["window"] = (at, "23:59") if m[6].endswith("後") else ("00:00", at)
    elif m := scan.take(_TIME_ONE):
        at = _clock(m[1], m[2], m[3], m[4], m[5])
        if at:
            # 「7 點」：前後一小時
            fields["window"] = (_shift(at, -60), _shift(at, 60))
    if m := scan.take(_MEAL_WORDS):
        if "window" not in fields:
            fields["meal"] = next(
                (meal for meal, group in zip(("breakfast", "lunch", "dinner", None), m.groups()) if group),
                None,
            )
            if fields["meal"] is None:
                del fields["meal"]
        found = True

    # 人數
    if m := scan.take(_PARTY):
        value = m[1]
        if value.isdigit():
            party = int(value)
        elif value.startswith("十") and len(value) == 2:
            party = 10 + _CN_NUMBERS[value[1]]
        else:
            party = _CN_NUMBERS[value]
        if not 1 <= party <= MAX_PARTY:
            return Command("invalid", message=f"人數要是 1～{MAX_PARTY} 位")
        fields["party"] = party
    elif m := scan.take(_PARTY_WORDS):
        fields["party"] = 2 if m[0] == "雙人" else 1

    # 星等（可以好幾個）
    stars = set()
    while m := scan.take(_STARS):
        stars.add({"一": 1, "二": 2, "兩": 2, "两": 2, "三": 3}.get(m[1]) or int(m[1]))
    if stars:
        fields["awards"] = tuple(sorted(stars, reverse=True))

    # 地區：縣市先拿，剩下的字裡「XX區」也算
    if scan.take(_ALL_AREA):
        found = True
    elif m := scan.take(_CITY):
        fields["area"] = m[1].replace("臺", "台")
    names = []
    for token in scan.text.split():
        if _DISTRICT.fullmatch(token):
            fields["area"] = token
        elif not _FILLER.fullmatch(token):
            token = _FILLER_EDGE.sub("", token)
            if token:
                names.append(token)
    if names:
        fields["restaurant"] = " ".join(names)
    if "window" in fields:
        # 「今晚 7點」：寫了幾點就以幾點為準
        fields.pop("meal", None)

    query = Query(**fields)
    if pick_date:
        return Command("pick_date", query.any_day())
    if not fields and not found:
        return Command("menu")
    return Command("search", query)
