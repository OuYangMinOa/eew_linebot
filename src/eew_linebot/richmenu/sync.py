"""把圖文選單送上 LINE（deploy 會跑 `eew-linebot-richmenu`）。

    eew-linebot-richmenu            設成所有人的預設選單，這個 bot 建的舊版刪掉
    eew-linebot-richmenu --me       只掛在 .env 的 DEVELOP 帳號上，先自己看看
    eew-linebot-richmenu --check    只用 LINE 的 validate API 檢查格式，不改任何東西
    eew-linebot-richmenu --remove   拿掉：刪掉這個 bot 建的所有圖文選單

同一版（版面和圖都沒改）再跑一次不會重建，只會確認它是預設的。
"""

from __future__ import annotations

import argparse
import logging
import sys
from typing import Protocol

from linebot.v3.messaging import (
    ApiClient,
    ApiException,
    Configuration,
    MessagingApi,
    MessagingApiBlob,
    RichMenuRequest,
)

from ..config import Settings
from . import layout

logger = logging.getLogger(__name__)


class RichMenuApi(Protocol):
    def list(self) -> list[tuple[str, str]]: ...  # [(id, name)]
    def validate(self, body: dict) -> None: ...
    def create(self, body: dict) -> str: ...
    def upload(self, rich_menu_id: str, png: bytes) -> None: ...
    def set_default(self, rich_menu_id: str) -> None: ...
    def link(self, user_id: str, rich_menu_id: str) -> None: ...
    def delete(self, rich_menu_id: str) -> None: ...


class LineRichMenuApi:
    """LINE Messaging API 的圖文選單（line-bot-sdk）"""

    def __init__(self, access_token: str) -> None:
        self._configuration = Configuration(access_token=access_token)

    def _call(self, call):
        with ApiClient(self._configuration) as client:
            return call(MessagingApi(client))

    def list(self) -> list[tuple[str, str]]:
        menus = self._call(lambda api: api.get_rich_menu_list()).richmenus
        return [(menu.rich_menu_id, menu.name) for menu in menus]

    def validate(self, body: dict) -> None:
        self._call(lambda api: api.validate_rich_menu_object(RichMenuRequest.from_dict(body)))

    def create(self, body: dict) -> str:
        return self._call(lambda api: api.create_rich_menu(RichMenuRequest.from_dict(body))).rich_menu_id

    def upload(self, rich_menu_id: str, png: bytes) -> None:
        with ApiClient(self._configuration) as client:
            MessagingApiBlob(client).set_rich_menu_image(
                rich_menu_id, png, _headers={"Content-Type": "image/png"}
            )

    def set_default(self, rich_menu_id: str) -> None:
        self._call(lambda api: api.set_default_rich_menu(rich_menu_id))

    def link(self, user_id: str, rich_menu_id: str) -> None:
        self._call(lambda api: api.link_rich_menu_id_to_user(user_id, rich_menu_id))

    def delete(self, rich_menu_id: str) -> None:
        self._call(lambda api: api.delete_rich_menu(rich_menu_id))


def _ours(api: RichMenuApi) -> list[tuple[str, str]]:
    return [(menu_id, name) for menu_id, name in api.list() if name.startswith(layout.NAME_PREFIX)]


def _create(api: RichMenuApi, body: dict, png: bytes) -> str:
    menu_id = api.create(body)
    try:
        api.upload(menu_id, png)
    except Exception:
        # 沒有圖的選單掛不上去，留著只會擋到下一次
        api.delete(menu_id)
        raise
    return menu_id


def apply(api: RichMenuApi, png: bytes, user_id: str | None = None) -> str:
    """把這一版的圖文選單設成所有人的預設（給 user_id 的話只掛給那個人），回傳選單 id。

    已經有同一版就沿用；設成預設之後，這個 bot 建的舊版都刪掉（舊版掛在誰身上也會一起拿掉）。
    """
    body = layout.request(png)
    menus = _ours(api)

    def attach(menu_id: str) -> None:
        if user_id:
            api.link(user_id, menu_id)
        else:
            api.set_default(menu_id)

    menu_id = next((menu_id for menu_id, name in menus if name == body["name"]), None)
    if menu_id is not None:
        try:
            attach(menu_id)
        except ApiException as exc:
            if exc.status != 400:
                raise
            # 上次建到一半（圖沒傳成功）的選單掛不上去：刪掉重建
            logger.warning("rich menu %s can't be attached (%s), recreating", menu_id, exc.body)
            api.delete(menu_id)
            menu_id = None
    if menu_id is None:
        menu_id = _create(api, body, png)
        attach(menu_id)

    if not user_id:
        for old, name in menus:
            if name != body["name"]:
                api.delete(old)
    return menu_id


def remove(api: RichMenuApi) -> int:
    """刪掉這個 bot 建的所有圖文選單，回傳刪了幾個"""
    menus = _ours(api)
    for menu_id, _ in menus:
        api.delete(menu_id)
    return len(menus)


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(
        prog="eew-linebot-richmenu",
        description="把圖文選單送上 LINE（同一版再跑一次不會重建）",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--me", action="store_true", help="只掛在 .env 的 DEVELOP 帳號上，先自己看看")
    mode.add_argument("--check", action="store_true", help="只用 LINE 的 validate API 檢查，不改任何東西")
    mode.add_argument("--remove", action="store_true", help="刪掉這個 bot 建的所有圖文選單")
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    if args.me and not settings.develop_user_id:
        parser.error(".env 沒有設 DEVELOP")
    api = LineRichMenuApi(settings.channel_access_token)
    try:
        if args.remove:
            print(f"刪掉 {remove(api)} 個圖文選單")
            return
        png = layout.image()
        body = layout.request(png)
        name = body["name"]
        if args.check:
            api.validate(body)
            print(f"{name}：格式沒問題（沒有改任何東西）")
            return
        menu_id = apply(api, png, settings.develop_user_id if args.me else None)
    except ApiException as exc:
        sys.exit(f"LINE 回 {exc.status}：{exc.body}")
    who = "DEVELOP 帳號" if args.me else "所有人"
    print(f"{name}（{menu_id}）：已經是{who}的圖文選單")


if __name__ == "__main__":
    main()
