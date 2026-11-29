"""米其林空位測試共用的東西：不打網路的假 client、固定的「現在」。

fixtures/michelin_tool_results.json 是 ouyang.app 的 michelin_availability 工具真的回過的結果
（2026-11-29 11:02 那次爬蟲的資料，站內連結換成 https://ouyang.app），查詢參數對到哪一筆就回哪一筆。
"""

import json
from datetime import datetime
from pathlib import Path

import pytest

from eew_linebot.michelin.client import ToolText
from eew_linebot.michelin.query import TAIPEI
from eew_linebot.michelin.service import MichelinService

FIXTURES = Path(__file__).parent / "fixtures" / "michelin_tool_results.json"
# 2026-11-29 是星期日；資料是 11:02 查的
NOW = datetime(2026, 11, 29, 12, 50, tzinfo=TAIPEI)


def _key(args: dict) -> str:
    return json.dumps(args, sort_keys=True, ensure_ascii=False)


class FakeClient:
    def __init__(self, results: dict) -> None:
        self.results = {_key(r["args"]): r for r in results.values()}
        self.calls: list[dict] = []

    def availability(self, args: dict) -> ToolText:
        self.calls.append(args)
        found = self.results.get(_key(args))
        if found is None:
            raise AssertionError(f"沒有這組參數的 fixture：{args}")
        return ToolText(found["text"], found["is_error"])


@pytest.fixture(scope="session")
def tool_results() -> dict:
    return json.loads(FIXTURES.read_text(encoding="utf-8"))


@pytest.fixture
def fake_client(tool_results) -> FakeClient:
    return FakeClient(tool_results)


@pytest.fixture
def service(fake_client) -> MichelinService:
    return MichelinService(fake_client, now=lambda: NOW)
