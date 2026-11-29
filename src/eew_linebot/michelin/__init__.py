"""米其林星級餐廳空位查詢（資料來自 ouyang.app 的 MCP 伺服器）。

- query.py：「米其林 明天 晚餐 4位」⇄ Query
- client.py：呼叫 ouyang.app/mcp 的 michelin_availability 工具
- models.py：工具結果 → Outcome（有結果）或 Notice（查不到、條件不對）
- service.py：指令 → View（要畫的畫面）
- flex.py：LINE 的 Flex Message；telegram.py：Telegram 的 HTML＋按鈕
"""

from .client import MichelinClient
from .query import PREFIX
from .service import MichelinService, View

__all__ = ["PREFIX", "MichelinClient", "MichelinService", "View"]
