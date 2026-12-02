"""米其林空位的 Telegram 畫面：HTML 文字＋Inline Keyboard。

Telegram 沒有 Flex，改成排版過的文字；換條件的按鈕直接編輯同一則訊息（跟地震選單一樣），
目前的條件打勾、按了不會動。按鈕的 callback_data 就是指令文字，Telegram 限制 64 bytes，超過的按鈕不放。
"""

from __future__ import annotations

from datetime import date, timedelta
from html import escape

from ..tgkit import MAX_CALLBACK_BYTES, TgMessage
from .models import DaySlots, Notice, Outcome, Venue
from .query import WEEKDAY_NAMES, Query, day_label, md, next_weekend, weekend
from .service import (
    SITE,
    View,
    broaden,
    budget_text,
    conditions_text,
    detail_query,
    refinements,
    single_day,
    updated_text,
)

__all__ = ["NOOP", "TgMessage", "render"]

NOOP = "mich:noop"
MAX_VENUES = 10
DETAIL_DAYS = 14


def _button(label: str, query: Query | str) -> dict | None:
    data = query if isinstance(query, str) else query.command()
    if len(data.encode()) > MAX_CALLBACK_BYTES:
        return None
    return {"text": label, "callback_data": data}


def _rows(buttons: list[dict | None], per_row: int) -> list[list[dict]]:
    kept = [b for b in buttons if b]
    return [kept[i : i + per_row] for i in range(0, len(kept), per_row)]


def _stars(venue: Venue) -> str:
    return "★" * venue.stars if venue.stars else "☆"


def _link(label: str, url: str) -> str:
    return f'<a href="{escape(url, quote=True)}">{escape(label)}</a>'


def _short_day(day: date) -> str:
    return f"{md(day)} {WEEKDAY_NAMES[day.weekday()]}"


def _times(slots: DaySlots, fresh: set[str], limit: int = 8) -> str:
    shown = [f"<b>{t}🆕</b>" if t in fresh else t for t in slots.times[:limit]]
    more = f" …共 {slots.total} 個" if slots.total > min(limit, len(slots.times)) else ""
    return " ".join(shown) + more


def _contact(venue: Venue) -> str:
    parts = []
    if venue.link:
        parts.append(_link("去訂位" if venue.booking else "官網", venue.link))
    if venue.map_link:
        parts.append(_link("地圖", venue.map_link))
    if venue.phone:
        parts.append(f"☎ {escape(venue.phone)}")
    return "・".join(parts)


def _updated_line(outcome: Outcome | None, today: date) -> str:
    updated = updated_text(outcome, today)
    line = f"🕑 {updated}・以訂位頁為準" if updated else "以訂位頁為準"
    if outcome is not None and outcome.warning:
        line += f"\n⚠️ {escape(outcome.warning)}"
    return line


def _meta(venue: Venue) -> str:
    """店名後面的小字：地區・料理・每人大約多少"""
    price = f"{venue.price.short()} 起" if venue.price else ""
    meta = "・".join(p for p in (venue.area, venue.cuisine, price) if p)
    return f"　<i>{escape(meta)}</i>" if meta else ""


def _venue_block(venue: Venue, outcome: Outcome, query: Query) -> str:
    lines = [f"<b>{_stars(venue)} {escape(venue.name)}</b>{_meta(venue)}"]
    day = single_day(outcome, query)
    if day is not None:
        slots = venue.days.get(day)
        lines.append(_times(slots, venue.fresh(day), 12) if slots else escape(venue.unavailable.get(day, "沒有空位")))
    else:
        if venue.first:
            first_day, clock = venue.first
            lines.append(f"最早 {day_label(first_day)} {clock}・{len(venue.open_days)} 天有位")
        for listed in sorted(venue.days)[:3]:
            lines.append(f"<code>{_short_day(listed)}</code> {_times(venue.days[listed], venue.fresh(listed), 5)}")
    if contact := _contact(venue):
        lines.append(contact)
    return "\n".join(lines)


def _refine_rows(view: View) -> list[list[dict]]:
    """換條件的按鈕：日期（含選日期）、時段、人數、預算、地區各一排，現在的條件打勾"""
    groups = refinements(view)

    def button(option) -> dict | None:
        if option.current:
            return {"text": f"✓ {option.label}", "callback_data": NOOP}
        return _button(option.label, option.query)

    rows = [[b for b in map(button, groups["date"]) if b]]
    time_row = [_button("📅 選日期", f"{view.query.any_day().command()} 選日期"), *map(button, groups["time"])]
    rows.append([b for b in time_row if b])
    rows.append([b for b in map(button, groups["party"]) if b])
    rows.append([b for b in map(button, groups["budget"]) if b])
    if "area" in groups:
        rows.append([b for b in map(button, groups["area"]) if b])
    return [r for r in rows if r]


def _results(view: View) -> TgMessage:
    outcome, query, today = view.outcome, view.query, view.today
    party = outcome.party or query.party
    head = [
        "🍽 <b>米其林星級餐廳空位</b>",
        f"<b>{escape(query.date_label(today))}</b>｜{escape(conditions_text(query, party))}",
    ]
    note = budget_text(outcome)
    if not outcome.venues:
        head.append("😶 <b>沒有空位</b>")
        if outcome.elsewhere:
            others = "、".join(f"{escape(name)}（{n} 個）" for name, n in outcome.elsewhere[:6])
            head.append(f"其他時段有位：{others}")
        if note:
            head.append(f"<i>{escape(note)}</i>")
        head.append(_updated_line(outcome, today))
        wider = [_button(label, q) for label, _, q in broaden(query)]
        return TgMessage("\n".join(head), _rows(wider, 3) + _refine_rows(view))
    head.append(f"✅ {outcome.with_slots} 家有位・共 {outcome.total_slots:,} 個時段")
    if note:
        head.append(f"<i>{escape(note)}</i>")
    head.append(_updated_line(outcome, today))
    blocks = [_venue_block(v, outcome, query) for v in outcome.venues[:MAX_VENUES]]
    text = "\n".join(head) + "\n\n" + "\n\n".join(blocks)
    hidden = outcome.with_slots - min(len(outcome.venues), MAX_VENUES)
    if hidden > 0:
        page = outcome.page or SITE
        text += f"\n\n還有 {hidden} 家有位，{_link('在網站上看全部', page)}"
    venue_buttons = [_button(f"{v.name} 近兩週", detail_query(v, query)) for v in outcome.venues[:4]]
    return TgMessage(_fit(text), _rows(venue_buttons, 2) + _refine_rows(view))


def _detail(view: View) -> TgMessage:
    outcome, query, today = view.outcome, view.query, view.today
    if not outcome.venues:
        return _notice(view, Notice(f"找不到「{query.restaurant}」", "no_match"))
    party = outcome.party or query.party
    blocks = []
    for venue in outcome.venues[:4]:
        lines = [f"<b>{_stars(venue)} {escape(venue.name)}</b>{_meta(venue)}"]
        budget = f"・{escape(query.budget_label())}" if query.budget_label() else ""
        lines.append(f"{escape(query.date_label(today))}・{escape(query.time_label())}・{party} 位{budget}")
        if venue.first:
            first_day, clock = venue.first
            lines.append(f"✅ 最早 <b>{day_label(first_day)} {clock}</b>・{len(venue.open_days)} 天有位")
        else:
            lines.append("😶 這段時間沒有空位")
        days = outcome.dates or outcome.covered
        for day in days[:DETAIL_DAYS]:
            if day in venue.days:
                value = _times(venue.days[day], venue.fresh(day), 12 if len(days) == 1 else 6)
            elif day in venue.more_days:
                value = "有位（點下面的日期看時段）"
            else:
                value = f"<i>{escape(venue.unavailable.get(day, '沒有空位'))}</i>"
            lines.append(f"<code>{_short_day(day)}</code> {value}")
        if venue.note:
            lines.append(f"<i>{escape(venue.note)}</i>")
        if contact := _contact(venue):
            lines.append(contact)
        blocks.append("\n".join(lines))
    text = "\n\n".join(blocks) + "\n\n" + _updated_line(outcome, today)
    if len(outcome.venues) > 4:
        others = "、".join(escape(v.name) for v in outcome.venues[4:])
        text += f"\n還有：{others}"
    keyboard = []
    if len(outcome.venues) == 1 and single_day(outcome, query) is None:
        venue = outcome.venues[0]
        day_buttons = [_button(_short_day(d), detail_query(venue, query).on(d)) for d in venue.open_days[:8]]
        keyboard += _rows(day_buttons, 4)
    elif len(outcome.venues) > 1:
        keyboard += _rows([_button(v.name, detail_query(v, query)) for v in outcome.venues[:6]], 2)
    return TgMessage(_fit(text), keyboard + _refine_rows(view))


def _menu(view: View) -> TgMessage:
    today, outcome = view.today, view.outcome
    lines = ["🍽 <b>米其林星級餐廳空位</b>"]
    if outcome is not None:
        lines.append(f"近兩週還有 <b>{outcome.with_slots}</b> 家有位（2 位・共 {outcome.total_slots:,} 個時段）")
        lines.append(_updated_line(outcome, today))
    lines += [
        "",
        "想什麼時候吃？點下面的按鈕，或直接打字（順序隨意）：",
        "<code>米其林 明天 晚餐 4位</code>",
        "<code>米其林 週六 7點左右 台中</code>",
        "<code>米其林 今晚 3000以下</code>",
        f"<code>米其林 {escape(outcome.venues[0].name) if outcome and outcome.venues else '頤宮'}</code>",
    ]
    tomorrow = today + timedelta(days=1)
    this_weekend, next_one = weekend(today), next_weekend(today)
    buttons = [
        _button("🌙 今晚", Query(start=today, meal="dinner")),
        _button("明天午餐", Query(start=tomorrow, meal="lunch")),
        _button("明天晚餐", Query(start=tomorrow, meal="dinner")),
        _button("這週末", Query().on(*this_weekend)),
        _button("下週末", Query().on(*next_one)),
        _button("📅 選日期", "米其林 選日期"),
        _button("4 位", Query(party=4)),
        _button("6 位", Query(party=6)),
        _button("❓ 怎麼查", "米其林 說明"),
    ]
    return TgMessage("\n".join(lines), _rows(buttons, 3))


HELP_LINES = [
    ("米其林 今晚", "今天晚餐、2 位"),
    ("米其林 明天 午餐 4位", "午餐 10–16 點，晚餐 16 點以後"),
    ("米其林 週六 7點左右", "18:00–20:00 的時段"),
    ("米其林 12/5-12/7 台中", "一段日子、只看台中"),
    ("米其林 下週末 三星", "只看三星"),
    ("米其林 今晚 3000以下", "每人預算（套餐價，不含服務費）"),
    ("米其林 頤宮", "一家店近兩週每一天"),
]


def _help(view: View) -> TgMessage:
    lines = ["🍽 <b>米其林空位怎麼查</b>", "打「米其林」再加上條件，順序隨意：日期、時段、人數、預算、地區、星等或店名。", ""]
    lines += [f"<code>{escape(c)}</code>　{escape(n)}" for c, n in HELP_LINES]
    lines += [
        "",
        "<i>資料是 ouyang.app 每 3 小時看一次各家的公開訂位頁（inline、TableCheck、SevenRooms），"
        "只有星級餐廳、人數查 2、4、6 位。能不能訂以訂位頁為準，這裡不能幫忙訂位。</i>",
    ]
    return TgMessage("\n".join(lines), [[_button("開始查", "米其林")]])


def _notice(view: View, notice: Notice) -> TgMessage:
    query = view.query
    buttons: list[dict | None] = []
    if notice.kind == "party" and notice.parties:
        buttons = [_button(f"{n} 位", query.but(party=n)) for n in notice.parties[:3]]
    elif notice.kind == "range":
        buttons = [_button("📅 選日期", f"{query.any_day().command()} 選日期"), _button("近兩週", query.any_day())]
    elif notice.kind == "no_match":
        buttons = [_button("全部店家", query.but(restaurant="")), _button("怎麼查", "米其林 說明")]
    elif notice.kind == "empty":
        buttons = [_button("全台", query.but(area="", awards=()))]
    elif notice.kind == "budget":
        buttons = [_button("不限價位", query.any_budget())]
        if query.max_budget is not None and query.max_budget < 5000:
            buttons.append(_button("5千以下", query.under(5000)))
    elif notice.kind == "bib":
        buttons = [_button("星級餐廳", Query())]
    elif notice.kind == "invalid":
        buttons = [_button("怎麼查", "米其林 說明"), _button("選單", "米其林")]
    else:
        buttons = [_button("🔄 再查一次", query.command())]
    return TgMessage(f"🍽 {escape(notice.text)}", _rows(buttons, 3))


def _pick_date(view: View) -> TgMessage:
    query, outcome, today = view.query, view.outcome, view.today
    days = outcome.covered if outcome and outcome.covered else tuple(today + timedelta(days=i) for i in range(14))
    buttons = [_button(("📍" if d == today else "") + _short_day(d), query.on(d)) for d in days]
    text = f"📅 <b>選一天</b>｜{escape(conditions_text(query, query.party))}"
    return TgMessage(text, _rows(buttons, 4) + [[b for b in [_button("← 返回", query)] if b]])


def _fit(text: str) -> str:
    """Telegram 一則最多 4096 字；超過就從後面整段拿掉"""
    if len(text) <= 4000:
        return text
    blocks = text.split("\n\n")
    while len("\n\n".join(blocks)) > 3900 and len(blocks) > 1:
        blocks.pop(-1)
    return "\n\n".join(blocks) + "\n\n…（太長了，其他的到網站上看）"


def render(view: View) -> TgMessage:
    if view.kind == "menu":
        return _menu(view)
    if view.kind == "help":
        return _help(view)
    if view.kind == "results":
        return _results(view)
    if view.kind == "detail":
        return _detail(view)
    if view.kind == "pick_date":
        return _pick_date(view)
    message = _notice(view, view.notice or Notice("查詢失敗，等一下再試"))
    if view.notice and view.notice.kind not in ("bib", "invalid", "no_match"):
        message = TgMessage(message.text, message.keyboard + _refine_rows(view))
    return message
