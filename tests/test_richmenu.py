"""圖文選單：圖和可以點的範圍對得上、每個按鈕 bot 都看得懂、送上 LINE 的流程（假的 API，不連網）。

（格式另外用 LINE 的 validate API 實際驗證過：eew-linebot-richmenu --check）
"""

import re
from datetime import date

import pytest
from linebot.v3.messaging import ApiException, RichMenuRequest

from eew_linebot.bot_logic import handle_text
from eew_linebot.michelin.query import parse as parse_michelin
from eew_linebot.richmenu import layout
from eew_linebot.richmenu.sync import apply, remove
from eew_linebot.subscribers import SubscriberStore

PNG = layout.image()


def test_image_is_what_line_accepts():
    # image() 自己會檢查 PNG、2500×1686、1 MB 以內
    assert len(PNG) <= layout.MAX_IMAGE_BYTES
    assert layout.WIDTH / layout.HEIGHT >= 1.45


def test_tiles_match_the_image_source():
    """menu.html 上的大字和順序跟 TILES 一樣（改了一邊忘了改另一邊會在這裡抓到）"""
    html = (layout.IMAGE.parent / "menu.html").read_text(encoding="utf-8")
    titles = re.findall(r'<div class="title">(.+?)</div>', html)
    assert titles == [tile.title for tile in layout.TILES]


def test_areas_cover_the_whole_image_without_overlap():
    areas = layout.areas()
    assert len(areas) == len(layout.TILES) == layout.COLUMNS * layout.ROWS <= 20
    covered = 0
    for area in areas:
        b = area["bounds"]
        assert b["x"] >= 0 and b["y"] >= 0
        assert b["x"] + b["width"] <= layout.WIDTH and b["y"] + b["height"] <= layout.HEIGHT
        covered += b["width"] * b["height"]
    assert covered == layout.WIDTH * layout.HEIGHT
    # 每一格右邊、下面接著下一格
    xs = sorted({a["bounds"]["x"] for a in areas})
    assert xs == [0, 833, 1667]
    assert sorted({a["bounds"]["y"] for a in areas}) == [0, 843]


def test_every_button_is_understood(tmp_path):
    store = SubscriberStore(tmp_path / "subs.txt").load()
    today = date(2026, 11, 29)
    for tile in layout.TILES:
        action = tile.action
        assert 0 < len(action["label"]) <= 20
        if action["type"] == "uri":
            assert action["uri"].startswith("https://ouyang.app/")
        elif action["text"].startswith("米其林"):
            command = parse_michelin(action["text"], today)
            assert command is not None and command.kind in ("menu", "search"), action
        else:
            assert handle_text(store, "u1", action["text"], michelin=True) is not None, action


def test_request_survives_the_sdk():
    body = layout.request(PNG)
    assert len(body["chatBarText"]) <= 14 and len(body["name"]) <= 300
    # sync.py 用 RichMenuRequest.from_dict 送出；轉過一次不能掉欄位
    assert RichMenuRequest.from_dict(body).to_dict() == body


def test_name_changes_only_with_the_menu():
    assert layout.request(PNG)["name"] == layout.request(PNG)["name"]
    assert layout.request(PNG)["name"] != layout.request(PNG + b"x")["name"]
    assert layout.request(PNG)["name"].startswith(layout.NAME_PREFIX)


# ---- 送上 LINE ----


class FakeApi:
    def __init__(self, menus=(), images=None):
        self.menus = dict(menus)  # id → name
        self.images = set(self.menus) if images is None else set(images)
        self.default = None
        self.links = {}
        self.calls = []
        self.fail_upload = False

    def list(self):
        return list(self.menus.items())

    def validate(self, body):
        self.calls.append("validate")

    def create(self, body):
        menu_id = f"richmenu-{len(self.calls)}"
        self.calls.append("create")
        self.menus[menu_id] = body["name"]
        return menu_id

    def upload(self, menu_id, png):
        self.calls.append("upload")
        if self.fail_upload:
            raise ApiException(status=500, reason="Internal Server Error")
        self.images.add(menu_id)

    def _check(self, menu_id):
        if menu_id not in self.menus:
            raise ApiException(status=404, reason="Not Found")
        if menu_id not in self.images:
            raise ApiException(status=400, reason="Bad Request")

    def set_default(self, menu_id):
        self.calls.append("set_default")
        self._check(menu_id)
        self.default = menu_id

    def link(self, user_id, menu_id):
        self.calls.append("link")
        self._check(menu_id)
        self.links[user_id] = menu_id

    def delete(self, menu_id):
        self.calls.append("delete")
        if menu_id not in self.menus:
            raise ApiException(status=404, reason="Not Found")
        del self.menus[menu_id]
        if self.default == menu_id:
            self.default = None
        self.links = {u: m for u, m in self.links.items() if m != menu_id}


NAME = layout.request(PNG)["name"]


def test_first_run_creates_and_sets_default():
    api = FakeApi({"from-oa-manager": "別的選單"})
    menu_id = apply(api, PNG)
    assert api.calls == ["create", "upload", "set_default"]
    assert api.default == menu_id and api.menus[menu_id] == NAME
    # 不是這個 bot 建的不動
    assert "from-oa-manager" in api.menus


def test_same_version_is_reused():
    api = FakeApi({"current": NAME})
    assert apply(api, PNG) == "current"
    assert api.calls == ["set_default"]


def test_new_version_replaces_old_ones():
    api = FakeApi({"old": layout.NAME_PREFIX + "000000000000", "other": "別的選單"})
    api.default = "old"
    api.links["U-dev"] = "old"
    menu_id = apply(api, PNG)
    assert api.default == menu_id
    assert set(api.menus) == {menu_id, "other"}
    # 舊版掛在個人身上的也一起拿掉（回到預設）
    assert api.links == {}


def test_preview_links_only_one_user():
    api = FakeApi({"old": layout.NAME_PREFIX + "000000000000"})
    api.default = "old"
    menu_id = apply(api, PNG, user_id="U-dev")
    assert api.links == {"U-dev": menu_id}
    # 其他人還是舊的預設
    assert api.default == "old" and "old" in api.menus


def test_failed_upload_leaves_nothing_behind():
    api = FakeApi()
    api.fail_upload = True
    with pytest.raises(ApiException):
        apply(api, PNG)
    assert api.menus == {} and api.default is None


def test_half_built_menu_is_rebuilt():
    """上次建到一半（沒有圖）的同一版掛不上去：刪掉重建"""
    api = FakeApi({"broken": NAME}, images=())
    menu_id = apply(api, PNG)
    assert menu_id != "broken" and "broken" not in api.menus
    assert api.default == menu_id and menu_id in api.images


def test_remove_deletes_only_ours():
    api = FakeApi({"a": NAME, "b": layout.NAME_PREFIX + "000000000000", "other": "別的選單"})
    assert remove(api) == 2
    assert set(api.menus) == {"other"}
