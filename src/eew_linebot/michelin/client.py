"""呼叫 ouyang.app 的 MCP 伺服器（POST /mcp）查米其林空位。

空位是 ouyang.app 家裡電腦上的爬蟲每 3 小時上傳一次的；篩選、排序都在網站那邊（michelin_availability 工具），
這裡只送條件、拿結果。金鑰在 ouyang.app/mcp 建立，放 OUYANG_MCP_KEY。

- 用舊版協定（2025-11-25）直接 tools/call：伺服器不記 session，不用先 initialize。
- 同一組條件 2 分鐘內再問就用上次的結果：爬蟲 3 小時才更新一次，按鈕點來點去不用每次都打網站
  （網站一把金鑰一分鐘最多 30 次）。
- 同步的（urllib）：LINE 的 webhook 在 hypercorn 的執行緒裡跑；Telegram 那邊用 asyncio.to_thread 呼叫。
"""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

logger = logging.getLogger(__name__)

DEFAULT_URL = "https://ouyang.app/mcp"
PROTOCOL_VERSION = "2025-11-25"
TOOL = "michelin_availability"
TIMEOUT_S = 8
CACHE_TTL_S = 120
CACHE_SIZE = 64


class McpError(Exception):
    """連不上、金鑰不對這類問題；訊息是給使用者看的"""


@dataclass(frozen=True)
class ToolText:
    text: str
    is_error: bool


class MichelinClient:
    def __init__(self, key: str, url: str = DEFAULT_URL, timeout: float = TIMEOUT_S) -> None:
        self._key = key
        self.url = url
        self._timeout = timeout
        self._cache: dict[str, tuple[float, ToolText]] = {}
        self._lock = threading.Lock()
        self._next_id = 0

    def availability(self, args: dict) -> ToolText:
        cache_key = json.dumps(args, sort_keys=True, ensure_ascii=False)
        now = time.monotonic()
        with self._lock:
            hit = self._cache.get(cache_key)
            if hit and hit[0] > now:
                return hit[1]
            self._next_id += 1
            request_id = self._next_id
        result = self._call(args, request_id)
        # 查太多次被擋的不要記住，等一下再問就會重查
        if not (result.is_error and result.text.startswith("查太多次")):
            with self._lock:
                if len(self._cache) >= CACHE_SIZE:
                    self._cache = {k: v for k, v in self._cache.items() if v[0] > now}
                    if len(self._cache) >= CACHE_SIZE:
                        self._cache.clear()
                self._cache[cache_key] = (now + CACHE_TTL_S, result)
        return result

    def _call(self, args: dict, request_id: int) -> ToolText:
        body = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": "tools/call",
            "params": {"name": TOOL, "arguments": args},
        }
        request = urllib.request.Request(
            self.url,
            data=json.dumps(body).encode(),
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": f"Bearer {self._key}",
                "MCP-Protocol-Version": PROTOCOL_VERSION,
                "User-Agent": "eew-linebot/1.0",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                data = json.load(response)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            logger.error("michelin mcp HTTP %s: %s", exc.code, detail)
            if exc.code == 401:
                raise McpError("米其林空位的金鑰失效了，請管理員到 ouyang.app/mcp 換一把") from exc
            raise McpError(f"ouyang.app 暫時查不到（HTTP {exc.code}），等一下再試") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            logger.error("michelin mcp unreachable: %s", exc)
            raise McpError("連不上 ouyang.app，等一下再試") from exc
        except ValueError as exc:
            logger.error("michelin mcp returned non-JSON: %s", exc)
            raise McpError("ouyang.app 回了看不懂的資料，等一下再試") from exc

        if "error" in data:
            message = data["error"].get("message", "")
            logger.error("michelin mcp error: %s", message)
            raise McpError(f"ouyang.app 查詢失敗：{message}")
        result = data.get("result") or {}
        text = "".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")
        return ToolText(text, bool(result.get("isError")))
