"""LINE Flex Message 的共用零件：米其林空位和地震速報用同一套。

配色是 ouyang.app 的亮色（frontend/src/index.css）：紙色底、墨色字。Flex 不會跟著 LINE 的深色模式換色，
所以每張卡片都自己帶底色，深色聊天室裡一樣清楚。

LINE 的限制：altText 最多 400 字（這裡統一截在 400）、按鈕文字最多 20 字、Quick Reply 最多 13 個。
"""

from __future__ import annotations

INK = "#1C1A17"
TEXT = "#6B645A"
MUTED = "#9A9184"
PAPER = "#FBF8F2"
CANVAS = "#F4F0E8"
RULE = "#E2DACB"
WHITE = "#FFFFFF"
ACCENT = "#C2410C"
OK = "#2F7D4F"
WARN = "#B45309"

MAX_ALT = 400
MAX_LABEL = 20
MAX_QUICK_REPLIES = 13


def text(content: str, size: str = "sm", color: str = INK, **extra) -> dict:
    node = {"type": "text", "text": content or " ", "size": size, "color": color}
    node.update({k: v for k, v in extra.items() if v is not None})
    return node


def box(layout: str, contents: list, **extra) -> dict:
    node = {"type": "box", "layout": layout, "contents": contents}
    node.update({k: v for k, v in extra.items() if v is not None})
    return node


def span(content: str, **extra) -> dict:
    return {"type": "span", "text": content, **extra}


def say(label: str, command: str) -> dict:
    """按下去等於傳出這段指令文字（按鈕、Quick Reply 一定要有 label）"""
    return {"type": "message", "label": label[:MAX_LABEL], "text": command}


def tap(command: str) -> dict:
    """整塊可以點的地方（格子、列表的一行）：不用 label，省一點 carousel 的 50 KB"""
    return {"type": "message", "text": command}


def open_uri(label: str, uri: str) -> dict:
    return {"type": "uri", "label": label[:MAX_LABEL], "uri": uri}


def pill(content: str, color: str, fill: str) -> dict:
    return box(
        "vertical",
        [text(content, "xxs", color, weight="bold")],
        flex=0,
        backgroundColor=fill,
        cornerRadius="10px",
        paddingStart="8px",
        paddingEnd="8px",
        paddingTop="2px",
        paddingBottom="2px",
    )


def rule(margin: str = "lg") -> dict:
    return {"type": "separator", "color": RULE, "margin": margin}


def tile(title: str, sub: str, action: dict, *, strong: bool = False, color: str = INK, soft: str = MUTED) -> dict:
    """選單上的方塊按鈕：上面大字、下面小字；strong 是實心的（color 底、soft 小字）"""
    return box(
        "vertical",
        [
            text(title, "sm", WHITE if strong else INK, weight="bold", align="center"),
            text(sub, "xxs", soft if strong else MUTED, align="center", margin="xs"),
        ],
        flex=1,
        backgroundColor=color if strong else WHITE,
        borderColor=color if strong else RULE,
        borderWidth="1px",
        cornerRadius="10px",
        paddingTop="10px",
        paddingBottom="10px",
        action=action,
    )


def grid(cells: list[dict], per_row: int, spacing: str = "sm", margin: str = "md") -> dict:
    rows = []
    for i in range(0, len(cells), per_row):
        row = cells[i : i + per_row]
        # 最後一排補空的，格子才不會被拉寬
        row += [box("vertical", [], flex=1) for _ in range(per_row - len(row))]
        rows.append(box("horizontal", row, spacing=spacing, margin=spacing if rows else None))
    return box("vertical", rows, margin=margin)


def header(kicker: str, title: str, sub: str = "", *, color: str, soft: str) -> dict:
    """有底色的標頭：小字標籤、大標題、一行說明（soft 是底色上的淡色字）"""
    contents = [
        text(kicker, "xxs", soft, weight="bold"),
        text(title, "xl", WHITE, weight="bold", wrap=True, margin="sm"),
    ]
    if sub:
        contents.append(text(sub, "sm", soft, wrap=True, margin="xs"))
    return box("vertical", contents, backgroundColor=color, paddingAll="18px", paddingBottom="16px")


def bubble(body_box: dict, header_box: dict | None = None, footer_box: dict | None = None) -> dict:
    node = {"type": "bubble", "size": "mega", "body": body_box}
    styles = {"body": {"backgroundColor": PAPER}}
    if header_box:
        node["header"] = header_box
        styles["header"] = {"backgroundColor": header_box.get("backgroundColor", PAPER)}
    if footer_box:
        node["footer"] = footer_box
        styles["footer"] = {"backgroundColor": PAPER, "separator": True, "separatorColor": RULE}
    node["styles"] = styles
    return node


def body(contents: list, **extra) -> dict:
    return box("vertical", contents, paddingAll="18px", **extra)


def footer(contents: list) -> dict:
    return box("vertical", contents, paddingAll="12px", paddingTop="10px")


def link_button(label: str, action: dict) -> dict:
    return {"type": "button", "style": "link", "height": "sm", "color": TEXT, "action": {**action, "label": label}}


def flex(alt: str, contents: dict, default_alt: str) -> dict:
    alt = alt.replace("\n", " ").strip() or default_alt
    return {"type": "flex", "altText": alt[:MAX_ALT], "contents": contents}
