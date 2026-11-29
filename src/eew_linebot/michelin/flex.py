"""米其林空位的 LINE 畫面（Flex Message）。

配色跟 ouyang.app 的米其林頁一樣（frontend/src/index.css 的亮色）：紙色底、米其林紅的星等、
綠色是有位、琥珀色是新釋出的時段（多半是有人取消）。Flex 不會跟著 LINE 的深色模式換色，
所以每張卡片都自己帶底色，深色聊天室裡一樣清楚。

- 查某段時間：一則 carousel。第一張是總覽（幾家有位、最早幾點、前幾家），接著每家一張，最後一張列剩下的。
  carousel 裡每張卡片會被撐成一樣高，所以總覽只列幾家，不要比店家卡片高太多。
- 查某一家：近兩週的日曆（點有位的那天看時段）＋每天的時段。
- 每則訊息下面附 Quick Reply：換日期（含日期選擇器）、時段、人數、地區。
- LINE 的限制：carousel 最多 12 張、JSON 最多 50 KB；altText 400 字；Quick Reply 13 個；按鈕文字 20 字。
"""

from __future__ import annotations

import json
from datetime import date, timedelta

from .models import DaySlots, Notice, Outcome, Venue
from .query import MEALS, WEEKDAY_NAMES, Query, day_label, md, next_weekend, weekend
from .service import SITE, View, broaden, conditions_text, detail_query, refinements, single_day, updated_text

INK = "#1C1A17"
TEXT = "#6B645A"
MUTED = "#9A9184"
PAPER = "#FBF8F2"
CANVAS = "#F4F0E8"
RULE = "#E2DACB"
WHITE = "#FFFFFF"
STAR = "#B91C1C"
STAR_SOFT = "#F9DADA"
ACCENT = "#C2410C"
OK = "#2F7D4F"
OK_FILL = "#CFE3D4"
OK_LINE = "#8DB596"
WARN = "#B45309"
WARN_FILL = "#F7E8D6"
FULL_FILL = "#E9E5DD"

KICKER = "米其林星級餐廳・空位"
POSTBACK_PREFIX = "mich|"

MAX_BUBBLES = 12
MAX_CAROUSEL_BYTES = 48_000
MAX_CARDS = 8
COVER_ROWS = 6
MORE_ROWS = 8
CHIPS_PER_ROW = 4
CHIP_ROWS = 3
DAY_LINES = 3
DETAIL_DAY_LINES = 7
DETAIL_CARDS = 4
SPACE = "  "


# ---- 小零件 ----


def _text(text: str, size: str = "sm", color: str = INK, **extra) -> dict:
    node = {"type": "text", "text": text or " ", "size": size, "color": color}
    node.update({k: v for k, v in extra.items() if v is not None})
    return node


def _box(layout: str, contents: list, **extra) -> dict:
    node = {"type": "box", "layout": layout, "contents": contents}
    node.update({k: v for k, v in extra.items() if v is not None})
    return node


def _span(text: str, **extra) -> dict:
    return {"type": "span", "text": text, **extra}


def _say(label: str, query: Query | str) -> dict:
    """按下去等於傳出這段指令文字（按鈕、Quick Reply 一定要有 label）"""
    text = query if isinstance(query, str) else query.command()
    return {"type": "message", "label": label[:20], "text": text}


def _tap(query: Query) -> dict:
    """整塊可以點的地方（日曆的格子、列表的一行）：不用 label，省一點 carousel 的 50 KB"""
    return {"type": "message", "text": query.command()}


def _open(label: str, uri: str) -> dict:
    return {"type": "uri", "label": label[:20], "uri": uri}


def _picker(label: str, query: Query, covered: tuple[date, ...], today: date) -> dict:
    """LINE 內建的日期選擇器；選完會收到 postback，data 是不含日期的指令，日期在 params.date"""
    first, last = (covered[0], covered[-1]) if covered else (today, today + timedelta(days=13))
    initial = min(max(query.start or first, first), last)
    return {
        "type": "datetimepicker",
        "label": label[:20],
        "data": POSTBACK_PREFIX + query.any_day().command(),
        "mode": "date",
        "initial": initial.isoformat(),
        "min": first.isoformat(),
        "max": last.isoformat(),
    }


def _badge(stars: int) -> dict:
    return _box(
        "vertical",
        [_text("★" * stars, "xxs", STAR, weight="bold", align="center")],
        flex=0,
        borderWidth="1px",
        borderColor=STAR,
        cornerRadius="4px",
        paddingStart="5px",
        paddingEnd="5px",
        paddingTop="1px",
        paddingBottom="1px",
    )


def _badge_slot(stars: int) -> dict:
    """列表上的星等：不加框（一則 carousel 裡有十幾行），固定寬度讓店名對齊"""
    stars_text = [_text("★" * stars, "xxs", STAR, weight="bold")] if stars else []
    return _box("vertical", stars_text, width="34px", flex=0, justifyContent="center")


def _pill(text: str, color: str, fill: str) -> dict:
    return _box(
        "vertical",
        [_text(text, "xxs", color, weight="bold")],
        flex=0,
        backgroundColor=fill,
        cornerRadius="10px",
        paddingStart="8px",
        paddingEnd="8px",
        paddingTop="2px",
        paddingBottom="2px",
    )


def _rule(margin: str = "lg") -> dict:
    return {"type": "separator", "color": RULE, "margin": margin}


def _tile(title: str, sub: str, action: dict, strong: bool = False) -> dict:
    """選單上的方塊按鈕：上面大字、下面小字"""
    return _box(
        "vertical",
        [
            _text(title, "sm", WHITE if strong else INK, weight="bold", align="center"),
            _text(sub, "xxs", STAR_SOFT if strong else MUTED, align="center", margin="xs"),
        ],
        flex=1,
        backgroundColor=STAR if strong else WHITE,
        borderColor=STAR if strong else RULE,
        borderWidth="1px",
        cornerRadius="10px",
        paddingTop="10px",
        paddingBottom="10px",
        action=action,
    )


def _grid(cells: list[dict], per_row: int, spacing: str = "sm", margin: str = "md") -> dict:
    rows = []
    for i in range(0, len(cells), per_row):
        row = cells[i : i + per_row]
        # 最後一排補空的，格子才不會被拉寬
        row += [_box("vertical", [], flex=1) for _ in range(per_row - len(row))]
        rows.append(_box("horizontal", row, spacing=spacing, margin=spacing if rows else None))
    return _box("vertical", rows, margin=margin)


def _red_header(kicker: str, title: str, sub: str = "") -> dict:
    contents = [
        _text(kicker, "xxs", STAR_SOFT, weight="bold"),
        _text(title, "xl", WHITE, weight="bold", wrap=True, margin="sm"),
    ]
    if sub:
        contents.append(_text(sub, "sm", STAR_SOFT, wrap=True, margin="xs"))
    return _box("vertical", contents, backgroundColor=STAR, paddingAll="18px", paddingBottom="16px")


def _bubble(body: dict, header: dict | None = None, footer: dict | None = None) -> dict:
    bubble = {"type": "bubble", "size": "mega", "body": body}
    styles = {"body": {"backgroundColor": PAPER}}
    if header:
        bubble["header"] = header
        styles["header"] = {"backgroundColor": header.get("backgroundColor", PAPER)}
    if footer:
        bubble["footer"] = footer
        styles["footer"] = {"backgroundColor": PAPER, "separator": True, "separatorColor": RULE}
    bubble["styles"] = styles
    return bubble


def _body(contents: list, **extra) -> dict:
    return _box("vertical", contents, paddingAll="18px", **extra)


def _footer(contents: list) -> dict:
    return _box("vertical", contents, paddingAll="12px", paddingTop="10px")


def _link_button(label: str, action: dict) -> dict:
    return {"type": "button", "style": "link", "height": "sm", "color": TEXT, "action": {**action, "label": label}}


def _site_footer(outcome: Outcome | None, label: str = "在網站上看完整空位") -> dict:
    page = (outcome.page if outcome and outcome.page else "") or SITE
    return _footer([_link_button(label, _open(label, page))])


def _flex(alt: str, contents: dict) -> dict:
    alt = alt.replace("\n", " ").strip() or "米其林空位"
    return {"type": "flex", "altText": alt[:400], "contents": contents}


# ---- 文字 ----


def _first_text(venue: Venue, single: bool) -> str:
    if venue.first is None:
        return ""
    day, clock = venue.first
    return f"{clock} 起" if single else f"{md(day)} {clock} 起"


def _foot_note(outcome: Outcome, today: date) -> dict:
    parts = [p for p in (updated_text(outcome, today), "以訂位頁為準") if p]
    return _text("・".join(parts), "xxs", MUTED, wrap=True, margin="lg")


def _stale(outcome: Outcome) -> list[dict]:
    if not outcome.warning:
        return []
    return [
        _box(
            "vertical",
            [_text(f"⚠️ {outcome.warning}", "xs", WARN, wrap=True)],
            backgroundColor=WARN_FILL,
            cornerRadius="8px",
            paddingAll="10px",
            margin="lg",
        )
    ]


# ---- 一家店的卡片 ----


def _venue_header(venue: Venue) -> dict:
    top = []
    if venue.stars:
        top.append(_badge(venue.stars))
    award = venue.award.removeprefix("米其林") or "星級餐廳"
    top.append(_text(award, "xs", STAR if venue.stars else TEXT, weight="bold", flex=1, margin="sm" if venue.stars else None, gravity="center"))
    if venue.new:
        top.append(_pill(f"新釋出 {len(venue.new)}", WARN, WARN_FILL))
    contents = [
        _box("horizontal", top, alignItems="center"),
        _text(venue.name, "xl", INK, weight="bold", wrap=True, maxLines=2, margin="md"),
    ]
    meta = "・".join(p for p in (venue.area, venue.cuisine) if p)
    if meta:
        contents.append(_text(meta, "xs", TEXT, wrap=True, margin="xs"))
    return _box("vertical", contents, backgroundColor=PAPER, paddingAll="18px", paddingBottom="12px")


def _chip(clock: str, new: bool) -> dict:
    if new:
        return _box(
            "horizontal",
            [
                _text(clock, "sm", WARN, weight="bold", flex=0),
                _text("新", "xxs", WARN, weight="bold", flex=0, margin="xs", gravity="center"),
            ],
            flex=1,
            justifyContent="center",
            alignItems="center",
            backgroundColor=WARN_FILL,
            borderColor=WARN,
            borderWidth="1px",
            cornerRadius="xl",
            paddingTop="5px",
            paddingBottom="5px",
        )
    return _box(
        "vertical",
        [_text(clock, "sm", INK, weight="bold", align="center")],
        flex=1,
        backgroundColor=WHITE,
        borderColor=OK_LINE,
        borderWidth="1px",
        cornerRadius="xl",
        paddingTop="5px",
        paddingBottom="5px",
    )


def _meal_of(clock: str) -> str:
    for meal in ("breakfast", "lunch", "dinner"):
        if MEALS[meal][1] <= clock <= MEALS[meal][2]:
            return MEALS[meal][0]
    return ""


def _chips(slots: DaySlots, fresh: set[str], link: str, by_meal: bool) -> list[dict]:
    """那天的時段排成一格一格；全天的話分早、午、晚三段"""
    shown = slots.times[: CHIPS_PER_ROW * CHIP_ROWS]
    groups: list[tuple[str, list[str]]] = []
    for clock in shown:
        meal = _meal_of(clock) if by_meal else ""
        if groups and groups[-1][0] == meal:
            groups[-1][1].append(clock)
        else:
            groups.append((meal, [clock]))
    if len(groups) == 1:
        groups = [("", groups[0][1])]
    contents = []
    for meal, times in groups:
        if meal:
            contents.append(_text(meal, "xxs", MUTED, weight="bold", margin="md"))
        contents.append(_grid([_chip(t, t in fresh) for t in times], CHIPS_PER_ROW, margin="sm" if meal else "md"))
    grid = _box("vertical", contents, action=_open("去訂位", link) if link else None)
    out = [grid]
    hidden = slots.total - len(shown)
    if hidden > 0:
        out.append(_text(f"還有 {hidden} 個時段，到訂位頁看", "xxs", MUTED, margin="sm"))
    return out


def _times_text(slots: DaySlots, fresh: set[str]) -> dict:
    """一天一行：4 個以內全列，多的列前 3 個再寫共幾個；新釋出的用琥珀色。

    一家店的卡片裡會有好幾行，carousel 有 50 KB 的上限，所以 span 盡量精簡：
    顏色跟外面的 text 一樣的不寫，間隔併進前一個 span，有 contents 就不放 text。
    """
    listed = slots.times if slots.total <= 4 else slots.times[:3]
    spans = []
    for i, clock in enumerate(listed):
        label = clock if i == len(listed) - 1 else clock + SPACE
        spans.append(_span(label, color=WARN, weight="bold") if clock in fresh else _span(label))
    if slots.total > len(listed):
        spans.append(_span(f"{SPACE}…{slots.total} 個", color=MUTED, size="xs"))
    hidden_new = sorted(t for t in fresh if t not in listed)
    if hidden_new:
        spans.append(_span(f"{SPACE}新 {hidden_new[0]}", color=WARN, weight="bold", size="xs"))
    return {"type": "text", "contents": spans, "size": "sm", "color": INK, "wrap": True, "flex": 7}


def _date_tag(day: date) -> dict:
    """12/5 六（週末紅字）；跟時段那行 2:7 分寬度，每行的日期才會對齊"""
    weekday = WEEKDAY_NAMES[day.weekday()]
    return {
        "type": "text",
        "contents": [
            _span(md(day), weight="bold"),
            _span(f" {weekday}", color=STAR if day.weekday() >= 5 else MUTED),
        ],
        "size": "xs",
        "color": INK,
        "flex": 2,
    }


def _day_line(day: date, slots: DaySlots, fresh: set[str], action: dict | None) -> dict:
    return _box("horizontal", [_date_tag(day), _times_text(slots, fresh)], margin="md", spacing="sm", action=action)


def _source_line(venue: Venue) -> list[dict]:
    lines = []
    if venue.note:
        lines.append(_text(venue.note, "xxs", MUTED, wrap=True, margin="lg"))
    if venue.source == "要問店家":
        lines.append(_text("沒有線上訂位資料，時段要問店家", "xxs", MUTED, margin="sm" if lines else "lg"))
    elif venue.source:
        lines.append(_text(f"訂位系統：{venue.source}", "xxs", MUTED, margin="sm" if lines else "lg"))
    return lines


def _venue_footer(venue: Venue, query: Query, *, detail: bool) -> dict:
    contents = []
    if venue.link:
        label = "去訂位" if venue.booking else "看官網"
        contents.append({"type": "button", "style": "primary", "color": ACCENT, "height": "sm", "action": _open(label, venue.link)})
    links = []
    if not detail:
        links.append(_link_button("近兩週", _say("近兩週", detail_query(venue, query))))
    if venue.map_link:
        links.append(_link_button("地圖", _open("地圖", venue.map_link)))
    if tel := venue.tel():
        links.append(_link_button("打電話", _open("打電話", tel)))
    if links:
        contents.append(_box("horizontal", links, spacing="sm", margin="sm" if contents else None))
    if not contents:
        contents.append(_text("沒有線上訂位，請直接聯絡店家", "xs", MUTED, align="center"))
    return _footer(contents)


def _day_card_body(venue: Venue, day: date, query: Query) -> list[dict]:
    """查某一天：那天的時段排成一格一格"""
    slots = venue.days.get(day)
    all_day = query.time_label() == "全天"
    title = day_label(day) if all_day else f"{day_label(day)} {query.time_label()}"
    if slots is None:
        reason = venue.unavailable.get(day) or "沒有空位"
        if reason.startswith("選的時段沒有"):
            reason = f"{query.time_label()}沒有，{reason.removeprefix('選的時段沒有，')}"
        return [
            _text(title, "sm", INK, weight="bold"),
            _text(reason, "lg", TEXT, weight="bold", margin="md", wrap=True),
            _text("點下面的「近兩週」看其他天", "xs", MUTED, margin="sm"),
        ]
    head = _box(
        "horizontal",
        [
            _text(title, "sm", INK, weight="bold", flex=1),
            _text(f"{slots.total} 個時段", "xs", OK, weight="bold", flex=0, gravity="center"),
        ],
    )
    return [head, *_chips(slots, venue.fresh(day), venue.link, by_meal=all_day)]


def _days_card_body(venue: Venue, query: Query) -> list[dict]:
    """查一段日子：最早的時段＋前幾天的時段，其他天寫日期"""
    body = []
    if venue.first:
        day, clock = venue.first
        days = len(venue.open_days)
        body.append(_text("最早", "xxs", MUTED))
        body.append(_text(f"{day_label(day)} {clock}", "lg", OK, weight="bold", margin="xs"))
        body.append(_text(f"{days} 天有位・共 {venue.slots} 個時段", "xs", TEXT, margin="xs"))
    listed = sorted(venue.days)[:DAY_LINES]
    if listed:
        body.append(_rule("lg"))
    for day in listed:
        action = _tap(detail_query(venue, query).on(day))
        body.append(_day_line(day, venue.days[day], venue.fresh(day), action))
    rest = [d for d in venue.open_days if d not in listed]
    if rest:
        dates = "、".join(md(d) for d in rest[:6]) + ("…" if len(rest) > 6 else "")
        body.append(_text(f"還有 {len(rest)} 天有位：{dates}", "xxs", MUTED, wrap=True, margin="md"))
    return body


def _venue_card(venue: Venue, outcome: Outcome, query: Query) -> dict:
    day = single_day(outcome, query)
    body = _day_card_body(venue, day, query) if day else _days_card_body(venue, query)
    return _bubble(
        _card_body([*body, *_source_line(venue)]),
        header=_venue_header(venue),
        footer=_venue_footer(venue, query, detail=False),
    )


def _card_body(contents: list) -> dict:
    """店家卡片的 body：接在店名下面，上緣不用再留那麼多"""
    return _box("vertical", contents, paddingAll="18px", paddingTop="4px")


# ---- 日曆（查某一家） ----


def _cell_state(venue: Venue, day: date) -> str:
    if day in venue.days or day in venue.more_days:
        return "open"
    reason = venue.unavailable.get(day, "")
    if reason.startswith("選的時段沒有"):
        return "other"
    if reason == "額滿":
        return "full"
    if reason in ("", "沒有資料"):
        return "none"
    return "off"


_CELL_STYLE = {
    "open": ({"backgroundColor": OK_FILL}, INK),
    "pick": ({"backgroundColor": WHITE, "borderColor": RULE, "borderWidth": "1px"}, INK),
    "other": ({"borderColor": OK_LINE, "borderWidth": "1px"}, INK),
    "full": ({"backgroundColor": FULL_FILL}, TEXT),
    "off": ({}, MUTED),
    "none": ({"borderColor": RULE, "borderWidth": "1px"}, MUTED),
}
# 圖例：(狀態, 字, 色塊)
_LEGEND = [
    ("open", "有位", {"backgroundColor": OK_FILL}),
    ("new", "新釋出", {"backgroundColor": WARN, "cornerRadius": "5px"}),
    ("other", "其他時段有", {"borderColor": OK_LINE, "borderWidth": "1px"}),
    ("full", "額滿", {"backgroundColor": FULL_FILL}),
    ("off", "公休、不開放", None),
    ("none", "沒資料", {"borderColor": RULE, "borderWidth": "1px"}),
]
# 那天沒位子的原因，摘要用短一點的說法
_SHORT_REASONS = {
    "沒有這個人數的時段": "沒有這個人數",
    "沒開放線上訂位": "沒開放訂位",
    "訂位頁不能選這天": "不能選",
    "沒有可選的時間": "沒有時間",
    "沒有資料": "沒資料",
}


def _cell(day: date, state: str, fresh: bool = False, action: dict | None = None, picked: bool = False) -> dict:
    if state == "blank":
        return _box("vertical", [], flex=1, height="30px")
    style, color = _CELL_STYLE[state]
    contents = [
        _text(
            str(day.day),
            "xs",
            color,
            weight="bold" if state in ("open", "pick") else None,
            align="center",
            decoration="line-through" if state == "off" else None,
        )
    ]
    if fresh:
        contents.append(
            _box("vertical", [], position="absolute", offsetTop="3px", offsetEnd="3px", width="6px", height="6px", cornerRadius="3px", backgroundColor=WARN)
        )
    extra = dict(style)
    if picked:
        extra.update(borderColor=ACCENT, borderWidth="2px")
    return _box("vertical", contents, flex=1, height="30px", cornerRadius="6px", justifyContent="center", action=action, **extra)


def _calendar(days: tuple[date, ...], cell) -> dict:
    """星期日開頭的日曆；cell(day) 回傳那天的格子，查詢範圍外的是空白"""
    head = [_text(c, "xxs", STAR if c in "日六" else MUTED, align="center", flex=1) for c in "日一二三四五六"]
    rows = [_box("horizontal", head, spacing="xs")]
    first, last = days[0], days[-1]
    start = first - timedelta(days=(first.weekday() + 1) % 7)
    end = last + timedelta(days=(5 - last.weekday()) % 7)
    inside = set(days)
    week: list[dict] = []
    current = start
    while current <= end:
        week.append(cell(current) if current in inside else _cell(current, "blank"))
        if len(week) == 7:
            rows.append(_box("horizontal", week, spacing="xs", margin="xs"))
            week = []
        current += timedelta(days=1)
    return _box("vertical", rows, margin="lg")


def _legend(states: set[str]) -> dict:
    """只列日曆上有出現的狀態"""

    def item(label: str, swatch: dict | None) -> dict:
        sample = (
            _box("vertical", [], **{"width": "10px", "height": "10px", "cornerRadius": "3px", **swatch})
            if swatch
            else _text("8", "xxs", MUTED, flex=0, decoration="line-through")
        )
        return _box("horizontal", [sample, _text(label, "xxs", MUTED, margin="xs", flex=0)], flex=0, alignItems="center")

    items = [item(label, swatch) for state, label, swatch in _LEGEND if state in states]
    return _box("horizontal", items, spacing="lg", margin="md")


def _detail_card(venue: Venue, outcome: Outcome, query: Query, today: date) -> dict:
    day = single_day(outcome, query)
    if day is not None:
        return _bubble(
            _card_body([*_day_card_body(venue, day, query), *_source_line(venue)]),
            header=_venue_header(venue),
            footer=_venue_footer(venue, query, detail=False),
        )
    party = outcome.party or query.party
    days = outcome.dates or outcome.covered
    states = {_cell_state(venue, d) for d in days}
    body = [_text(f"{query.date_label(today)}・{query.time_label()}・{party} 位", "xs", TEXT)]
    if venue.first:
        first_day, clock = venue.first
        body.append(_text(f"最早 {day_label(first_day)} {clock}", "lg", OK, weight="bold", margin="sm"))
        body.append(_text(f"{len(venue.open_days)} 天有位・共 {venue.slots} 個時段", "xs", TEXT, margin="xs"))
    elif states <= {"none"}:
        # 一天都沒讀到：日曆全是空的，不畫了
        body.append(_text("沒讀到訂位資料", "lg", INK, weight="bold", margin="sm"))
        body.append(_text("訂位頁沒給這家的日期，可以直接到訂位頁看或打電話問", "xs", TEXT, wrap=True, margin="xs"))
        return _bubble(
            _card_body([*body, *_source_line(venue)]),
            header=_venue_header(venue),
            footer=_venue_footer(venue, query, detail=True),
        )
    else:
        counts: dict[str, int] = {}
        for reason in venue.unavailable.values():
            key = "其他時段有" if reason.startswith("選的時段沒有") else _SHORT_REASONS.get(reason, reason)
            counts[key] = counts.get(key, 0) + 1
        body.append(_text("這段時間沒有空位", "lg", INK, weight="bold", margin="sm"))
        if counts:
            summary = "・".join(f"{k} {n} 天" for k, n in sorted(counts.items(), key=lambda kv: -kv[1])[:3])
            body.append(_text(summary, "xs", TEXT, wrap=True, margin="xs"))

    if days:
        fresh_days = {d for d, _ in venue.new}
        if fresh_days:
            states.add("new")

        def cell(day: date) -> dict:
            state = _cell_state(venue, day)
            target = detail_query(venue, query) if state == "open" else detail_query(venue, query.any_time())
            action = _tap(target.on(day)) if state in ("open", "other") else None
            return _cell(day, state, fresh=day in fresh_days, action=action)

        body.append(_calendar(days, cell))
        body.append(_legend(states))
    listed = sorted(venue.days)[:DETAIL_DAY_LINES]
    if listed:
        body.append(_rule("lg"))
        for day in listed:
            body.append(_day_line(day, venue.days[day], venue.fresh(day), _tap(detail_query(venue, query).on(day))))
    rest = [d for d in venue.open_days if d not in listed]
    if rest:
        body.append(_text(f"{'、'.join(md(d) for d in rest)} 也有位", "xxs", MUTED, wrap=True, margin="md"))
    if venue.open_days:
        body.append(_text("點日期看那天的每個時段", "xxs", ACCENT, margin="md"))
    return _bubble(
        _card_body([*body, *_source_line(venue)]),
        header=_venue_header(venue),
        footer=_venue_footer(venue, query, detail=True),
    )


# ---- 總覽、更多 ----


def _stat(value: str, label: str, color: str = INK) -> dict:
    return _box(
        "vertical",
        [
            _text(value, "xl", color, weight="bold", align="center", adjustMode="shrink-to-fit"),
            _text(label, "xxs", TEXT, align="center", margin="xs"),
        ],
        flex=1,
    )


def _venue_row(venue: Venue, query: Query, single: bool) -> dict:
    if venue.first:
        right = [
            _text(_first_text(venue, single), "xs", OK, weight="bold", flex=0, gravity="center", margin="sm"),
            _text(f"{venue.slots} 個" if single else f"{len(venue.open_days)} 天", "xxs", MUTED, flex=0, gravity="center", margin="sm"),
        ]
    else:
        right = [_text("沒有空位", "xs", MUTED, flex=0, gravity="center", margin="sm")]
    return _box(
        "horizontal",
        [_badge_slot(venue.stars), _text(venue.name, "sm", INK, weight="bold", flex=1, gravity="center"), *right],
        margin="md",
        action=_tap(detail_query(venue, query)),
    )


def _cover(outcome: Outcome, query: Query, today: date, cards: int) -> dict:
    single = single_day(outcome, query) is not None
    party = outcome.party or query.party
    header = _red_header(KICKER, query.date_label(today), conditions_text(query, party))
    earliest = min((v.first for v in outcome.venues if v.first), default=None)
    third = (
        _stat(str(outcome.new_count), "個新釋出", WARN)
        if outcome.new_count
        else _stat((earliest[1] if single else md(earliest[0])) if earliest else "—", "最早")
    )
    body = [
        _box(
            "horizontal",
            [_stat(str(outcome.with_slots), "家有位", OK), _stat(f"{outcome.total_slots:,}", "個時段"), third],
            backgroundColor=WHITE,
            cornerRadius="12px",
            paddingTop="12px",
            paddingBottom="12px",
        ),
        *_stale(outcome),
    ]
    rows = [_venue_row(v, query, single) for v in outcome.venues[:COVER_ROWS]]
    if rows:
        body.append(_text("最早有位的幾家", "xxs", MUTED, weight="bold", margin="lg"))
        body.extend(rows)
    if cards:
        body.append(_text("往左滑看每一家的時段 →", "xs", ACCENT, weight="bold", margin="lg"))
    body.append(_foot_note(outcome, today))
    return _bubble(_body(body), header=header, footer=_site_footer(outcome))


def _more(outcome: Outcome, query: Query, rest: list[Venue], title: str = "") -> dict:
    single = single_day(outcome, query) is not None
    total = len(rest) if title else max(outcome.with_slots - (len(outcome.venues) - len(rest)), len(rest))
    body = [
        _text(title or f"還有 {total} 家有位", "lg", INK, weight="bold", wrap=True),
        _text("點店名看那一家的近兩週", "xs", TEXT, margin="xs"),
        *[_venue_row(v, query, single) for v in rest[:MORE_ROWS]],
    ]
    hidden = total - min(len(rest), MORE_ROWS)
    if hidden > 0:
        body.append(_text(f"…還有 {hidden} 家，到網站上看", "xs", MUTED, margin="md"))
    return _bubble(_body(body), footer=_site_footer(outcome))


def _nothing(view: View) -> dict:
    """這段時間沒有一家有位"""
    query, outcome, today = view.query, view.outcome, view.today
    party = outcome.party or query.party
    header = _red_header(KICKER, query.date_label(today), conditions_text(query, party))
    body = [_text("沒有空位", "xl", INK, weight="bold")]
    counts = []
    if outcome.no_slots:
        counts.append(f"{outcome.no_slots} 家沒有 {party} 位的時段")
    if outcome.no_data:
        counts.append(f"{outcome.no_data} 家沒讀到訂位資料")
    if counts:
        body.append(_text("、".join(counts), "xs", TEXT, wrap=True, margin="sm"))
    body.extend(_stale(outcome))
    if outcome.elsewhere:
        body.append(_text("同樣這幾天、其他時段有位：", "xs", INK, weight="bold", margin="xl"))
        for name, slots in outcome.elsewhere[:6]:
            target = Query(party=query.party, start=query.start, end=query.end, restaurant=name)
            body.append(
                _box(
                    "horizontal",
                    [_text(name, "sm", INK, weight="bold", flex=1), _text(f"{slots} 個", "xs", OK, weight="bold", flex=0)],
                    margin="md",
                    action=_tap(target),
                )
            )
    tiles = broaden(query)
    if tiles:
        body.append(_text("換個條件試試", "xs", INK, weight="bold", margin="xl"))
        body.append(_grid([_tile(label, sub, _say(label, q)) for label, sub, q in tiles], 3))
    body.append(_foot_note(outcome, today))
    return _bubble(_body(body), header=header, footer=_site_footer(outcome))


def _results(view: View) -> dict:
    outcome, query, today = view.outcome, view.query, view.today
    party = outcome.party or query.party
    head = f"米其林空位｜{query.date_label(today)} {conditions_text(query, party)}"
    if not outcome.venues:
        return _flex(f"{head}：沒有空位", _nothing(view))
    venues = list(outcome.venues)
    cards = venues[:MAX_CARDS]
    while True:
        rest = venues[len(cards) :]
        bubbles = [_cover(outcome, query, today, len(cards))]
        bubbles += [_venue_card(v, outcome, query) for v in cards]
        if rest or outcome.with_slots > len(venues):
            bubbles.append(_more(outcome, query, rest))
        carousel = {"type": "carousel", "contents": bubbles[:MAX_BUBBLES]}
        if len(json.dumps(carousel, ensure_ascii=False).encode()) <= MAX_CAROUSEL_BYTES or not cards:
            break
        cards = cards[:-1]
    first = outcome.venues[0]
    alt = f"{head}：{outcome.with_slots} 家有位，最早 {first.name} {_first_text(first, single_day(outcome, query) is not None)}"
    return _flex(alt, carousel)


def _detail(view: View) -> dict:
    outcome, query, today = view.outcome, view.query, view.today
    venues = list(outcome.venues)
    if not venues:
        return _notice_message(view, Notice(f"找不到「{query.restaurant}」", "no_match"))
    cards = [_detail_card(v, outcome, query, today) for v in venues[:DETAIL_CARDS]]
    if len(venues) > DETAIL_CARDS:
        rest = venues[DETAIL_CARDS:]
        cards.append(_more(outcome, query.but(restaurant=""), rest, f"還有 {len(rest)} 家符合「{query.restaurant}」"))
    first = venues[0]
    when = f"最早 {day_label(first.first[0])} {first.first[1]}" if first.first else "這段時間沒有空位"
    alt = f"{first.name}｜{query.date_label(today)} {outcome.party or query.party} 位：{when}"
    contents = cards[0] if len(cards) == 1 else {"type": "carousel", "contents": cards}
    return _flex(alt, contents)


# ---- 選單、說明、提示 ----


def _menu(view: View) -> dict:
    today, outcome = view.today, view.outcome
    tonight = Query(start=today, meal="dinner")
    tomorrow = today + timedelta(days=1)
    this_weekend, next_one = weekend(today), next_weekend(today)

    def span(days: tuple[date, date]) -> str:
        return day_label(days[0]) if days[0] == days[1] else f"{md(days[0])}–{md(days[1])}"

    tiles = [
        _tile("今晚", day_label(today), _say("今晚", tonight), strong=True),
        _tile("明天午餐", day_label(tomorrow), _say("明天午餐", Query(start=tomorrow, meal="lunch"))),
        _tile("明天晚餐", day_label(tomorrow), _say("明天晚餐", Query(start=tomorrow, meal="dinner"))),
        _tile("這週末", span(this_weekend), _say("這週末", Query().on(*this_weekend))),
        _tile("下週末", span(next_one), _say("下週末", Query().on(*next_one))),
        _tile("📅 選日期", "近兩週任一天", _picker("選日期", Query(), outcome.covered if outcome else (), today)),
    ]
    body = []
    if outcome is not None:
        stats = _box(
            "horizontal",
            [
                _text(str(outcome.with_slots), "3xl", OK, weight="bold", flex=0, gravity="center"),
                _box(
                    "vertical",
                    [
                        _text("家還有空位", "sm", INK, weight="bold"),
                        _text(f"近兩週・2 位・共 {outcome.total_slots:,} 個時段", "xxs", TEXT, wrap=True, margin="xs"),
                        _text(updated_text(outcome, today), "xxs", MUTED, wrap=True),
                    ],
                    flex=1,
                    margin="lg",
                    justifyContent="center",
                ),
            ],
            backgroundColor=WHITE,
            cornerRadius="12px",
            paddingAll="12px",
            paddingStart="16px",
        )
        body += [stats, *_stale(outcome)]
    body += [
        _text("想什麼時候吃？", "sm", INK, weight="bold", margin="lg" if body else None),
        _grid(tiles, 3),
        _rule("xl"),
        _text("也可以直接打字，順序隨意", "xs", INK, weight="bold", margin="lg"),
    ]
    saturday = next_one[0] if this_weekend[0] == today else this_weekend[0]
    examples = [f"米其林 {md(saturday)} 晚餐 4位", "米其林 週六 7點左右 台中"]
    if outcome is not None and outcome.venues:
        examples.append(f"米其林 {outcome.venues[0].name}")
    else:
        examples.append("米其林 頤宮")
    for example in examples:
        body.append(
            _box(
                "vertical",
                [_text(example, "xs", INK)],
                backgroundColor=CANVAS,
                cornerRadius="6px",
                paddingAll="8px",
                margin="sm",
                action=_say(example[:20], example),
            )
        )
    body.append(_text("人數查 2、4、6 位，時間都是台灣時間", "xxs", MUTED, margin="md"))
    header = _red_header(KICKER, "今天想吃哪一家？", "近兩週的訂位空檔，每 3 小時更新")
    footer = _footer(
        [
            _box(
                "horizontal",
                [_link_button("怎麼查", _say("怎麼查", "米其林 說明")), _link_button("網站", _open("網站", (outcome.page if outcome and outcome.page else "") or SITE))],
                spacing="sm",
            )
        ]
    )
    return _flex("米其林星級餐廳空位：選日期和時段", _bubble(_body(body), header=header, footer=footer))


HELP_EXAMPLES = [
    ("米其林 今晚", "今天晚餐、2 位"),
    ("米其林 明天 午餐 4位", "午餐 10–16 點，晚餐 16 點以後"),
    ("米其林 週六 7點左右", "18:00–20:00 的時段"),
    ("米其林 12/5-12/7 台中", "一段日子、只看台中"),
    ("米其林 下週末 三星", "只看三星"),
    ("米其林 頤宮", "一家店近兩週的日曆"),
]


def _help(view: View) -> dict:
    body = [_text("打「米其林」再加上條件，順序隨意：日期、時段、人數、地區、星等或店名。", "sm", INK, wrap=True)]
    for command, note in HELP_EXAMPLES:
        body.append(
            _box(
                "vertical",
                [_text(command, "sm", INK, weight="bold"), _text(note, "xxs", TEXT, margin="xs")],
                backgroundColor=WHITE,
                borderColor=RULE,
                borderWidth="1px",
                cornerRadius="8px",
                paddingAll="10px",
                margin="md",
                action=_say(command[:20], command),
            )
        )
    body.append(
        _text(
            "資料是 ouyang.app 每 3 小時看一次各家的公開訂位頁（inline、TableCheck、SevenRooms），"
            "只有星級餐廳、人數查 2、4、6 位。能不能訂以訂位頁為準，這裡不能幫忙訂位。",
            "xxs",
            MUTED,
            wrap=True,
            margin="lg",
        )
    )
    header = _red_header(KICKER, "怎麼查空位")
    footer = _footer([{"type": "button", "style": "primary", "color": ACCENT, "height": "sm", "action": _say("開始查", "米其林")}])
    return _flex("米其林空位怎麼查", _bubble(_body(body), header=header, footer=footer))


def _notice_message(view: View, notice: Notice) -> dict:
    query, today = view.query, view.today
    tiles: list[dict] = []
    if notice.kind == "party" and notice.parties:
        tiles = [_tile(f"{n} 位", "改查這個人數", _say(f"{n} 位", query.but(party=n))) for n in notice.parties[:3]]
    elif notice.kind == "range":
        covered = notice.covered or ()
        tiles = [
            _tile("📅 選日期", "查得到的日子", _picker("選日期", query, tuple(d for d in covered if d), today)),
            _tile("近兩週", "不限日期", _say("近兩週", query.any_day())),
        ]
    elif notice.kind == "no_match":
        tiles = [_tile("全部店家", "不指定店名", _say("全部店家", query.but(restaurant=""))), _tile("怎麼查", "看範例", _say("怎麼查", "米其林 說明"))]
    elif notice.kind == "empty":
        tiles = [_tile("全台", "不限地區、星等", _say("全台", query.but(area="", awards=())))]
    elif notice.kind == "bib":
        tiles = [_tile("星級餐廳", "看近兩週", _say("星級餐廳", Query()))]
    elif notice.kind == "invalid":
        tiles = [_tile("怎麼查", "看範例", _say("怎麼查", "米其林 說明")), _tile("選單", "從頭開始", _say("選單", "米其林"))]
    else:
        tiles = [_tile("再查一次", "重新整理", _say("再查一次", query.command()))]
    body = [
        _text("🍽", "3xl", align="center"),
        _text(notice.text, "md", INK, weight="bold", wrap=True, align="center", margin="md"),
    ]
    if tiles:
        body.append(_grid(tiles, min(3, len(tiles)), margin="xl"))
    return _flex(notice.text, _bubble(_body(body)))


def _pick_date(view: View) -> dict:
    """打「米其林 選日期」：列出查得到的日子（LINE 平常用日期選擇器，這個是打字的人用的）"""
    query, outcome, today = view.query, view.outcome, view.today
    days = outcome.covered if outcome and outcome.covered else tuple(today + timedelta(days=i) for i in range(14))

    def cell(day: date) -> dict:
        return _cell(day, "pick", action=_tap(query.on(day)), picked=day == today)

    header = _red_header(KICKER, "選一天", conditions_text(query, query.party))
    body = [_calendar(days, cell), _text("框起來的是今天", "xxs", MUTED, margin="md")]
    return _flex("米其林空位：選一天", _bubble(_body(body), header=header))


# ---- Quick Reply ----


def _quick_reply(view: View) -> dict | None:
    if view.kind not in ("results", "detail", "notice", "menu"):
        return None
    if view.kind == "notice" and (view.notice is None or view.notice.kind in ("bib", "invalid", "no_match")):
        return None
    covered = view.outcome.covered if view.outcome else ()
    items = [{"type": "action", "action": _picker("📅 選日期", view.query, covered, view.today)}]
    groups = refinements(view)
    order = ["date", "time", "party", "area"]
    if view.kind == "menu":
        # 選單上已經有日期了，Quick Reply 給人數和地區
        order = ["party", "area"]
    for name in order:
        for option in groups.get(name, []):
            if not option.current:
                items.append({"type": "action", "action": _say(option.label, option.query)})
    return {"items": items[:13]}


def render(view: View) -> list[dict]:
    """View → LINE 的 messages（都是一則 Flex Message，最後附 Quick Reply）"""
    if view.kind == "menu":
        message = _menu(view)
    elif view.kind == "help":
        message = _help(view)
    elif view.kind == "results":
        message = _results(view)
    elif view.kind == "detail":
        message = _detail(view)
    elif view.kind == "pick_date":
        message = _pick_date(view)
    else:
        message = _notice_message(view, view.notice or Notice("查詢失敗，等一下再試"))
    if quick := _quick_reply(view):
        message["quickReply"] = quick
    return [message]


def postback_text(data: str, params: dict | None) -> str | None:
    """日期選擇器的 postback → 要處理的指令文字；不是這裡發出的 postback 回傳 None"""
    if not data.startswith(POSTBACK_PREFIX):
        return None
    command = data[len(POSTBACK_PREFIX) :]
    picked = (params or {}).get("date")
    if picked:
        try:
            command = f"{command} {md(date.fromisoformat(picked))}"
        except ValueError:
            pass
    return command
