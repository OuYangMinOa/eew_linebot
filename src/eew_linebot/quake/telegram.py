"""地震速報的 Telegram 畫面：HTML 文字＋Inline Keyboard，內容跟 LINE 的卡片一樣。

設定畫面的按鈕直接編輯同一則訊息；按鈕的 callback_data 就是指令文字（最多 64 bytes）。
"""

from __future__ import annotations

from html import escape

from ..geo import REGIONS
from ..subscribers import COUNTRY_NAMES
from ..tgkit import MAX_TEXT, TgMessage, button, rows, url_button
from .alert import QUAKE_PAGE, Alert, intensity_value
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
    rule,
)

# 依危險程度（Alert.level）
LEVEL_DOTS = {0: "🟡", 1: "🟡", 2: "🟠", 3: "🔴"}
CITIES_PER_ROW = 4


def alert_message(alert: Alert) -> TgMessage:
    eew = alert.eew
    lines = []
    if alert.mode == "sample":
        lines.append("🧪 <b>範例</b>・不是真的地震")
    elif alert.mode == "test":
        lines.append("🧪 <b>開機測試</b>・收到這則代表推播正常")
    head = f"{LEVEL_DOTS[alert.level]} <b>{escape(alert.badge)}</b>｜{escape(alert.source.agency)}"
    if alert.serial_text:
        head += f"・{alert.serial_text}"
    lines += [head, f"<b>{escape(eew.hypocenter or '震央不明')}</b>"]
    facts = f"規模 <b>{alert.magnitude_text}</b>・深度 {alert.depth_text}"
    if alert.intensity:
        facts += f"・最大{alert.source.unit} <b>{escape(alert.intensity)}</b>"
    lines.append(facts)
    if alert.origin is not None:
        lines.append(f"🕑 {alert.clock(alert.origin)} 發生{alert.local_time_note}")
    place = alert.place
    if place is not None:
        lines += ["", f"📍 <b>{escape(place.city)}</b>・距震源約 {round(place.distance_km)} km"]
        if place.estimate is not None:
            lines.append(f"預估震度 <b>{place.estimate}</b>（僅供參考）")
        if place.arrival is not None:
            left = "發送時已經抵達" if place.seconds_left <= 0 else f"發送時還有 {place.seconds_left} 秒"
            lines.append(f"S 波約 <b>{alert.clock(place.arrival)}</b> 抵達（{left}）")
        if intensity_value(place.estimate) >= 4:
            lines.append("⚠️ <b>趴下、掩護、穩住</b>，遠離窗戶和懸掛物")
    elif alert.source.code == "tw":
        lines += ["", "<i>設定所在縣市，就會顯示當地的預估震度和 S 波抵達時間</i>"]
    keyboard = [[url_button("即時地圖", QUAKE_PAGE), button("我的訂閱", "地震 查詢")]]
    return TgMessage("\n".join(lines), keyboard)


def _sub_lines(sub: Subscription) -> list[str]:
    return [f"• <b>{escape(sub.label(c))}</b>：{rule(c, sub.pos)}" for c in sub.countries]


def _home(screen: Home) -> TgMessage:
    sub = screen.sub
    lines = ["🌏 <b>地震速報</b>"]
    if screen.unknown:
        lines.append(f"⚠️ 看不懂「{escape(screen.unknown)}」，用下面的按鈕，或照範例打字")
    if sub is not None:
        lines += ["正在幫你盯著：", *_sub_lines(sub)]
    else:
        lines.append("地震來了，馬上告訴你：台灣、日本、福建的地震速報，發布後幾秒內推播。")
    lines += ["", "也可以直接打字："]
    lines += [f"<code>{command}</code>　{note}" for command, note in EXAMPLES]
    if screen.michelin:
        lines += ["", "🍽 也能查米其林星級餐廳的訂位空位：<code>米其林</code>"]
    lines += ["", f"<i>{DISCLAIMER}</i>"]
    menu = [
        button(f"台灣 ✓ {sub.city}" if has(sub, "tw") else "台灣", "地震 台灣"),
        button("日本 ✓" if has(sub, "jp") else "日本", "地震 日本"),
        button("福建 ✓" if has(sub, "fj") else "福建", "地震 福建"),
        button("我的訂閱", "地震 查詢"),
        button("看範例", "地震 範例"),
    ]
    keyboard = rows(menu[:3], 3) + rows(menu[3:], 2)
    if screen.michelin:
        keyboard.append([button("🍽 米其林空位", "米其林")])
    keyboard.append([url_button("網站上的地震頁", QUAKE_PAGE)])
    return TgMessage("\n".join(lines), keyboard)


def _city_picker(screen: CityPicker) -> TgMessage:
    current = screen.sub.pos if has(screen.sub, "tw") else None
    lines = [
        "📍 <b>你在哪個縣市？</b>",
        "附近的地震都會通知，遠的要夠大才通知。",
        "",
        "按鈕依北部、中部、南部、東部、離島排列。",
    ]
    keyboard = []
    for cities in REGIONS.values():
        keyboard += rows(
            [button(f"✓ {c}" if c == current else c, f"地震 台灣 {c}") for c in cities], CITIES_PER_ROW
        )
    keyboard.append(
        [button("✓ 全國" if current == "all" else "全國（都通知）", "地震 台灣 all"), button("← 選單", "地震")]
    )
    return TgMessage("\n".join(lines), keyboard)


def _subscribed(screen: Subscribed) -> TgMessage:
    sub, country = screen.sub, screen.country
    name = escape(sub.label(country))
    if screen.change == "new":
        head = f"✅ <b>訂閱好了</b>：{name}"
    elif screen.change == "moved":
        head = f"✅ <b>所在地改好了</b>：{escape(city_label(screen.old_pos))} → {escape(sub.city)}"
    else:
        head = f"👌 <b>已經在訂閱{name}了</b>"
    lines = [head, "", "<b>什麼時候會通知</b>", rule(country, sub.pos)]
    if country == "tw" and sub.pos not in (None, "all"):
        lines += [f"• {distance}：{condition}" for distance, condition in TW_TIERS]
    lines += ["", "<b>目前訂閱</b>", *_sub_lines(sub), "", "<i>速報是預估，不一定準。</i>"]
    actions = [button("看範例", "地震 範例"), button("我的訂閱", "地震 查詢")]
    if country == "tw":
        actions.insert(0, button("改縣市", "地震 台灣"))
    elif screen.change == "same":
        label = COUNTRY_NAMES[country]
        actions.insert(0, button(f"取消{label}", f"地震 取消 {label}"))
    return TgMessage("\n".join(lines), rows(actions, 3))


def _status(screen: Status) -> TgMessage:
    sub = screen.sub
    if sub is None:
        lines = ["<b>我的訂閱</b>", "還沒有訂閱任何地區。想收到哪裡的地震速報？"]
        keyboard = rows([button("台灣", "地震 台灣"), button("日本", "地震 日本"), button("福建", "地震 福建")], 3)
    else:
        lines = ["<b>要取消哪一個？</b>" if screen.choosing else "<b>我的訂閱</b>", *_sub_lines(sub)]
        keyboard = []
        for country in sub.countries:
            name = COUNTRY_NAMES[country]
            row = [button(f"取消{name}", f"地震 取消 {name}")]
            if country == "tw":
                row.append(button("改縣市", "地震 台灣"))
            keyboard.append(row)
    keyboard += rows([button("看範例", "地震 範例"), button("← 選單", "地震")], 2)
    return TgMessage("\n".join(lines), keyboard)


def _unsubscribed(screen: Unsubscribed) -> TgMessage:
    name = COUNTRY_NAMES[screen.country]
    rest = screen.sub
    lines = [f"👋 <b>不再通知{name}的地震</b>" if screen.removed else f"<b>你沒有訂閱{name}</b>"]
    if rest is not None:
        lines += ["", "還在訂閱：", *_sub_lines(rest)]
    else:
        lines.append("目前沒有訂閱任何地區，想再收到的話點下面重新訂閱。")
    keyboard = rows([button(f"重新訂閱{name}", resubscribe_command(screen.country)), button("我的訂閱", "地震 查詢")], 2)
    return TgMessage("\n".join(lines), keyboard)


def render(screen: Screen) -> TgMessage:
    if isinstance(screen, Closed):
        return TgMessage("👌", [])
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
    # 放不進 64 bytes 的按鈕是 None，拿掉；空的一排也拿掉
    keyboard = [[b for b in row if b] for row in message.keyboard]
    return TgMessage(message.text[:MAX_TEXT], [row for row in keyboard if row])
