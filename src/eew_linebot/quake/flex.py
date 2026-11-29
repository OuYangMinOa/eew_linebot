"""地震速報的 LINE 畫面（Flex Message），跟米其林空位同一套樣式（零件在 flexkit）。

- 速報：標頭的顏色跟 ouyang.app 地震頁一樣，依最大震度分四級（琥珀、琥珀、橘、玫瑰紅）。
  有設定縣市的人另外看到當地的預估震度和 S 波抵達時間；通知列上看到的是 altText，所以重點都寫在 altText。
- 設定畫面（選單、選縣市、我的訂閱…）用墨色標頭，訂閱成功用綠色，跟速報的顏色分開。
- 設定畫面下面附 Quick Reply：台灣縣市、日本、福建、我的訂閱、看範例。
"""

from __future__ import annotations

from .. import flexkit as fk
from ..flexkit import CANVAS, INK, MUTED, OK, RULE, TEXT, WARN, WHITE, box, rule, text
from ..geo import REGIONS
from ..subscribers import COUNTRY_NAMES
from .alert import QUAKE_PAGE, Alert, intensity_level, intensity_value, summary
from .screens import (
    DISCLAIMER,
    EXAMPLES,
    TW_TIERS,
    CityPicker,
    Closed,
    Home,
    Sample,
    Screen,
    Status,
    Subscribed,
    Subscription,
    Unsubscribed,
    city_label,
    has,
    resubscribe_command,
    rule as rule_text,
)

# 依危險程度（Alert.level）：主色、淡底（當地影響那一塊）、主色上的淡色字
LEVELS = {
    0: ("#A16207", "#F6EEDF", "#F5E6C8"),
    1: ("#A16207", "#F6EEDF", "#F5E6C8"),
    2: ("#C2410C", "#F8E9DF", "#FBD9C8"),
    3: ("#BE123C", "#F8E5E7", "#FAD1DA"),
}
INK_SOFT = "#CFC7B9"
OK_SOFT = "#D3EBDC"
WARN_FILL = "#F7E8D6"
KICKER = "地震速報"
DEFAULT_ALT = "地震速報"
CITIES_PER_ROW = 4

QUICK_REPLIES = [
    ("📍 台灣縣市", "地震 台灣"),
    ("日本", "地震 日本"),
    ("福建", "地震 福建"),
    ("我的訂閱", "地震 查詢"),
    ("看範例", "地震 範例"),
]


# ---- 小零件 ----


def _ink_header(title: str, sub: str = "", kicker: str = KICKER) -> dict:
    return fk.header(kicker, title, sub, color=INK, soft=INK_SOFT)


def _ok_header(title: str, sub: str = "") -> dict:
    return fk.header(KICKER, title, sub, color=OK, soft=OK_SOFT)


def _tile(title: str, sub: str, command: str, strong: bool = False) -> dict:
    return fk.tile(title, sub, fk.say(title, command), strong=strong, color=INK, soft=INK_SOFT)


def _buttons(pairs: list[tuple[str, str]]) -> dict:
    """footer 上一排文字按鈕：（字, 指令）"""
    return fk.footer(
        [box("horizontal", [fk.link_button(label, fk.say(label, command)) for label, command in pairs], spacing="sm")]
    )


def _notice(message: str) -> dict:
    return box(
        "vertical",
        [text(message, "xs", WARN, weight="bold", wrap=True)],
        backgroundColor=WARN_FILL,
        cornerRadius="8px",
        paddingAll="10px",
    )


def _small_button(label: str, command: str, color: str = INK) -> dict:
    return box(
        "vertical",
        [text(label, "xxs", color, weight="bold", align="center")],
        flex=0,
        borderColor=color if color != INK else RULE,
        borderWidth="1px",
        cornerRadius="12px",
        backgroundColor=WHITE,
        paddingStart="10px",
        paddingEnd="10px",
        paddingTop="4px",
        paddingBottom="4px",
        margin="sm",
        justifyContent="center",
        action=fk.say(label, command),
    )


def _sub_rows(sub: Subscription) -> list[dict]:
    """目前訂閱：每個地區一行，下面一句什麼時候會通知"""
    rows = []
    for country in sub.countries:
        rows.append(
            box(
                "vertical",
                [
                    text(sub.label(country), "sm", INK, weight="bold"),
                    text(rule_text(country, sub.pos), "xxs", TEXT, wrap=True, margin="xs"),
                ],
                margin="md",
            )
        )
    return rows


# ---- 速報 ----


def _stats(alert: Alert, color: str) -> dict:
    def stat(label: str, value: str, value_color: str = INK) -> dict:
        return box(
            "vertical",
            [
                text(label, "xxs", MUTED, align="center"),
                text(value, "lg", value_color, weight="bold", align="center", margin="xs"),
            ],
            flex=1,
        )

    line = {"type": "separator", "color": RULE}
    return box(
        "horizontal",
        [
            stat("規模", alert.magnitude_text),
            line,
            stat("深度", alert.depth_text),
            line,
            stat(f"最大{alert.source.unit}", alert.intensity or "—", color if alert.intensity else INK),
        ],
        backgroundColor=WHITE,
        cornerRadius="12px",
        paddingTop="12px",
        paddingBottom="12px",
    )


def _place_block(alert: Alert) -> dict:
    """你所在的縣市：預估震度、S 波抵達時間"""
    place = alert.place
    color, tint, _ = LEVELS[alert.level]
    estimate_level = intensity_level(place.estimate)
    estimate_color = INK if estimate_level == 0 else LEVELS[estimate_level][0]
    if place.arrival is not None:
        arrival = alert.clock(place.arrival)
        arrived = place.seconds_left <= 0
        caption = "發送時已經抵達" if arrived else f"發送時還有 {place.seconds_left} 秒"
        caption_color = MUTED if arrived else color
    else:
        arrival, caption, caption_color = "—", "發震時間不明", MUTED
    left = box(
        "vertical",
        [
            text("預估震度", "xxs", TEXT),
            text(place.estimate or "—", "3xl", estimate_color, weight="bold", margin="xs"),
            text("僅供參考", "xxs", MUTED, margin="xs"),
        ],
        flex=1,
    )
    right = box(
        "vertical",
        [
            text("S 波抵達", "xxs", TEXT),
            text(arrival, "xl" if len(arrival) <= 8 else "md", INK, weight="bold", margin="xs"),
            text(caption, "xxs", caption_color, weight="bold", wrap=True, margin="xs"),
        ],
        flex=1,
        justifyContent="space-between",
    )
    return box(
        "vertical",
        [
            box(
                "horizontal",
                [
                    text(f"📍 {place.city}", "sm", INK, weight="bold", flex=0),
                    text(f"距震源約 {round(place.distance_km)} km", "xs", TEXT, align="end", gravity="center"),
                ],
            ),
            box("horizontal", [left, right], margin="md", spacing="md"),
        ],
        backgroundColor=tint,
        borderColor=color,
        borderWidth="1px",
        cornerRadius="12px",
        paddingAll="14px",
        margin="md",
    )


def _alert_bubble(alert: Alert) -> dict:
    color, _, soft = LEVELS[alert.level]
    eew = alert.eew
    top = [
        box(
            "vertical",
            [text(alert.badge, "xxs", color, weight="bold")],
            flex=0,
            backgroundColor=WHITE,
            cornerRadius="10px",
            paddingStart="8px",
            paddingEnd="8px",
            paddingTop="2px",
            paddingBottom="2px",
        ),
        text(alert.source.agency, "xxs", soft, weight="bold", flex=1, gravity="center", margin="md"),
    ]
    if alert.serial_text:
        top.append(text(alert.serial_text, "xxs", soft, flex=0, gravity="center", align="end"))
    when = f"{alert.clock(alert.origin)} 發生{alert.local_time_note}" if alert.origin else "發震時間不明"
    header = box(
        "vertical",
        [
            box("horizontal", top),
            text(eew.hypocenter or "震央不明", "xl", WHITE, weight="bold", wrap=True, margin="md"),
            text(when, "sm", soft, margin="xs"),
        ],
        backgroundColor=color,
        paddingAll="18px",
        paddingBottom="16px",
    )

    contents = [_stats(alert, color)]
    if alert.place is not None:
        contents.append(_place_block(alert))
        if intensity_value(alert.place.estimate) >= 4:
            contents.append(
                box(
                    "vertical",
                    [text("趴下、掩護、穩住，遠離窗戶和懸掛物", "sm", color, weight="bold", wrap=True)],
                    backgroundColor=WHITE,
                    borderColor=color,
                    borderWidth="1px",
                    cornerRadius="10px",
                    paddingAll="10px",
                    margin="md",
                )
            )
    elif alert.source.code == "tw":
        contents.append(
            box(
                "vertical",
                [text("設定所在縣市，就會顯示當地的預估震度和 S 波抵達時間 ›", "xxs", TEXT, wrap=True)],
                backgroundColor=CANVAS,
                cornerRadius="8px",
                paddingAll="10px",
                margin="md",
                action=fk.tap("地震 台灣"),
            )
        )
    if alert.mode == "sample":
        contents.append(text("這是範例，不是真的地震。真的速報發布後，幾秒內就會送到。", "xxs", MUTED, wrap=True, margin="lg"))
    elif alert.mode == "test":
        contents.append(text("開機測試：收到這則代表推播正常。", "xxs", MUTED, wrap=True, margin="lg"))

    footer = fk.footer(
        [
            box(
                "horizontal",
                [
                    fk.link_button("即時地圖", fk.open_uri("即時地圖", QUAKE_PAGE)),
                    fk.link_button("我的訂閱", fk.say("我的訂閱", "地震 查詢")),
                ],
                spacing="sm",
            )
        ]
    )
    return fk.bubble(fk.body(contents), header, footer)


def alert_message(alert: Alert) -> dict:
    return fk.flex(summary(alert), _alert_bubble(alert), DEFAULT_ALT)


def alert_plain(alert: Alert) -> str:
    """LINE 擋下 Flex 時改送的純文字（速報一定要送到）"""
    lines = [
        summary(alert),
        f"規模 {alert.magnitude_text}・深度 {alert.depth_text}・最大{alert.source.unit} {alert.intensity or '—'}",
    ]
    if alert.origin is not None:
        lines.append(f"發生時間 {alert.clock(alert.origin)}{alert.local_time_note}")
    place = alert.place
    if place is not None:
        lines.append(f"{place.city}：距震源約 {round(place.distance_km)} km，預估震度 {place.estimate or '—'}（僅供參考）")
    lines.append(f"即時地圖 {QUAKE_PAGE}")
    return "\n".join(lines)


# ---- 設定畫面 ----


def _example(command: str, note: str) -> dict:
    return box(
        "horizontal",
        [
            text(command, "xs", INK, weight="bold", flex=0),
            text(note, "xxs", MUTED, align="end", gravity="center", wrap=True, margin="md"),
        ],
        backgroundColor=CANVAS,
        cornerRadius="6px",
        paddingAll="8px",
        margin="sm",
        action=fk.say(command, command),
    )


def _home(screen: Home) -> dict:
    sub = screen.sub
    if sub is not None:
        header = _ink_header("正在幫你盯著地震", sub.summary())
        alt = f"地震速報：正在幫你盯著 {sub.summary()}"
    else:
        header = _ink_header("地震來了，馬上告訴你", "台灣、日本、福建的地震速報，發布後幾秒內推播")
        alt = "地震速報：選要通知哪裡的地震"
    contents = []
    if screen.unknown:
        contents.append(_notice(f"看不懂「{screen.unknown}」，用下面的按鈕，或照最下面的範例打字"))
        alt = f"看不懂「{screen.unknown}」：地震速報的用法"
    tiles = [
        _tile("台灣", f"✓ {sub.city}" if has(sub, "tw") else "選縣市", "地震 台灣", has(sub, "tw")),
        _tile("日本", "✓ 已訂閱" if has(sub, "jp") else "震度 5 弱以上", "地震 日本", has(sub, "jp")),
        _tile("福建", "✓ 已訂閱" if has(sub, "fj") else "規模大於 5", "地震 福建", has(sub, "fj")),
        _tile("我的訂閱", "看設定、取消", "地震 查詢"),
        _tile("看範例", "速報長這樣", "地震 範例"),
    ]
    if screen.michelin:
        tiles.append(_tile("米其林空位", "星級餐廳訂位", "米其林"))
    contents += [
        text("要通知哪裡的地震？", "sm", INK, weight="bold", margin="lg" if contents else None),
        fk.grid(tiles, 3),
        rule("xl"),
        text("也可以直接打字", "xs", INK, weight="bold", margin="lg"),
        *[_example(command, note) for command, note in EXAMPLES],
        text(DISCLAIMER, "xxs", MUTED, wrap=True, margin="md"),
    ]
    footer = fk.footer([fk.link_button("網站上的地震頁", fk.open_uri("網站上的地震頁", QUAKE_PAGE))])
    return fk.flex(alt, fk.bubble(fk.body(contents), header, footer), DEFAULT_ALT)


def _city_chip(city: str, picked: bool) -> dict:
    return box(
        "vertical",
        [text(city, "sm", WHITE if picked else INK, weight="bold" if picked else None, align="center")],
        flex=1,
        backgroundColor=INK if picked else WHITE,
        borderColor=INK if picked else RULE,
        borderWidth="1px",
        cornerRadius="8px",
        paddingTop="8px",
        paddingBottom="8px",
        action=fk.tap(f"地震 台灣 {city}"),
    )


def _city_picker(screen: CityPicker) -> dict:
    current = screen.sub.pos if has(screen.sub, "tw") else None
    contents = []
    for region, cities in REGIONS.items():
        contents.append(text(region, "xxs", MUTED, weight="bold", margin="lg" if contents else None))
        contents.append(fk.grid([_city_chip(c, c == current) for c in cities], CITIES_PER_ROW, margin="sm"))
    nationwide = current == "all"
    contents += [
        rule("xl"),
        box(
            "horizontal",
            [
                text("全國", "sm", WHITE if nationwide else INK, weight="bold", flex=0),
                text("台灣發布的速報都通知", "xxs", INK_SOFT if nationwide else MUTED, align="end", gravity="center"),
            ],
            backgroundColor=INK if nationwide else WHITE,
            borderColor=INK if nationwide else RULE,
            borderWidth="1px",
            cornerRadius="8px",
            paddingAll="10px",
            margin="lg",
            action=fk.tap("地震 台灣 all"),
        ),
    ]
    header = _ink_header("你在哪個縣市？", "附近的地震都會通知，遠的要夠大才通知", kicker="地震速報・台灣")
    footer = _buttons([("我的訂閱", "地震 查詢"), ("看範例", "地震 範例")])
    return fk.flex("地震速報：選你在台灣的縣市", fk.bubble(fk.body(contents), header, footer), DEFAULT_ALT)


def _tiers() -> dict:
    rows = [
        box(
            "horizontal",
            [
                # 距離那一欄固定寬度，右邊的條件才會對齊
                box("vertical", [text(distance, "xxs", INK, weight="bold")], width="84px", flex=0),
                text(condition, "xxs", TEXT, wrap=True, flex=1),
            ],
            margin="sm" if i else None,
        )
        for i, (distance, condition) in enumerate(TW_TIERS)
    ]
    return box("vertical", rows, backgroundColor=WHITE, cornerRadius="8px", paddingAll="10px", margin="md")


def _subscribed(screen: Subscribed) -> dict:
    sub, country = screen.sub, screen.country
    name = sub.label(country)
    if screen.change == "new":
        header, alt = _ok_header("訂閱好了", name), f"地震速報：訂閱好了（{name}）"
    elif screen.change == "moved":
        moved = f"{city_label(screen.old_pos)} → {sub.city}"
        header, alt = _ok_header("所在地改好了", moved), f"地震速報：所在地改好了（{moved}）"
    else:
        header, alt = _ink_header("已經在訂閱了", name), f"地震速報：已經在訂閱{name}了"
    contents = [
        text("什麼時候會通知", "sm", INK, weight="bold"),
        text(rule_text(country, sub.pos), "xs", TEXT, wrap=True, margin="sm"),
    ]
    if country == "tw" and sub.pos not in (None, "all"):
        contents.append(_tiers())
    contents += [
        rule("lg"),
        text("目前訂閱", "sm", INK, weight="bold", margin="lg"),
        *_sub_rows(sub),
        text("速報是預估，不一定準。", "xxs", MUTED, margin="lg"),
    ]
    pairs = [("看範例", "地震 範例"), ("我的訂閱", "地震 查詢")]
    if country == "tw":
        pairs.insert(0, ("改縣市", "地震 台灣"))
    elif screen.change == "same":
        label = COUNTRY_NAMES[country]
        pairs.insert(0, (f"取消{label}", f"地震 取消 {label}"))
    return fk.flex(alt, fk.bubble(fk.body(contents), header, _buttons(pairs)), DEFAULT_ALT)


def _status_row(sub: Subscription, country: str, first: bool) -> dict:
    name = COUNTRY_NAMES[country]
    actions = [_small_button("取消", f"地震 取消 {name}", WARN)]
    if country == "tw":
        actions.insert(0, _small_button("改縣市", "地震 台灣"))
    return box(
        "vertical",
        [
            box("horizontal", [text(sub.label(country), "sm", INK, weight="bold", flex=1, gravity="center"), *actions]),
            text(rule_text(country, sub.pos), "xxs", TEXT, wrap=True, margin="sm"),
        ],
        margin=None if first else "lg",
    )


def _status(screen: Status) -> dict:
    sub = screen.sub
    if sub is None:
        header = _ink_header("我的訂閱", "還沒有訂閱任何地區")
        contents = [
            text("想收到哪裡的地震速報？", "sm", INK, weight="bold"),
            fk.grid(
                [
                    _tile("台灣", "選縣市", "地震 台灣"),
                    _tile("日本", "震度 5 弱以上", "地震 日本"),
                    _tile("福建", "規模大於 5", "地震 福建"),
                ],
                3,
            ),
        ]
        alt = "還沒有訂閱地震速報"
    else:
        header = _ink_header("要取消哪一個？" if screen.choosing else "我的訂閱", sub.summary())
        contents = []
        for i, country in enumerate(sub.countries):
            if i:
                contents.append(rule("lg"))
            contents.append(_status_row(sub, country, first=i == 0))
        alt = f"我的地震速報訂閱：{sub.summary()}"
    footer = _buttons([("看範例", "地震 範例"), ("選單", "地震")])
    return fk.flex(alt, fk.bubble(fk.body(contents), header, footer), DEFAULT_ALT)


def _unsubscribed(screen: Unsubscribed) -> dict:
    name = COUNTRY_NAMES[screen.country]
    rest = screen.sub
    if screen.removed:
        header = _ink_header(f"不再通知{name}的地震", rest.summary() if rest else "目前沒有訂閱任何地區")
        alt = f"地震速報：不再通知{name}"
    else:
        header = _ink_header(f"你沒有訂閱{name}", rest.summary() if rest else "目前沒有訂閱任何地區")
        alt = f"地震速報：你沒有訂閱{name}"
    if rest is not None:
        contents = [text("還在訂閱", "sm", INK, weight="bold"), *_sub_rows(rest)]
    else:
        contents = [text("想再收到的話，點下面的按鈕重新訂閱。", "sm", TEXT, wrap=True)]
    footer = _buttons([(f"重新訂閱{name}", resubscribe_command(screen.country)), ("我的訂閱", "地震 查詢")])
    return fk.flex(alt, fk.bubble(fk.body(contents), header, footer), DEFAULT_ALT)


def _quick_reply() -> dict:
    return {"items": [{"type": "action", "action": fk.say(label, command)} for label, command in QUICK_REPLIES]}


def render(screen: Screen) -> list[dict]:
    """要回覆的 LINE 訊息（一則）"""
    if isinstance(screen, Closed):
        return [{"type": "text", "text": "👌"}]
    if isinstance(screen, Sample):
        message = alert_message(screen.alert)
    elif isinstance(screen, Home):
        message = _home(screen)
    elif isinstance(screen, CityPicker):
        message = _city_picker(screen)
    elif isinstance(screen, Subscribed):
        message = _subscribed(screen)
    elif isinstance(screen, Status):
        message = _status(screen)
    elif isinstance(screen, Unsubscribed):
        message = _unsubscribed(screen)
    else:
        raise TypeError(f"unknown screen: {screen!r}")
    message["quickReply"] = _quick_reply()
    return [message]
