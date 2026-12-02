# EEW LINE Bot

LINE + Telegram 地震速報 bot：監聽 [wolfx](https://wolfx.jp) 的 EEW WebSocket（台灣 / 日本 / 福建 / 四川），
依訂閱者所在縣市與震度門檻過濾後推播警報。也能查台灣米其林星級餐廳的訂位空位（見[米其林空位](#米其林空位)）。

Telegram 為選用功能：`.env` 有設 `TELEGRAM_BOT_TOKEN` 就會啟動（long polling，不需公開網址），
沒設就只跑 LINE。兩邊指令、選單按鈕、訂閱資料完全共用。

## Setup

需要 [uv](https://docs.astral.sh/uv/)。

1. 安裝相依套件

    ```shell
    uv sync
    ```

2. 設定憑證

    複製 `.env.example` 為 `.env`，填入 LINE channel 憑證（`CHANNEL_SECRET`、`CHANNEL_ACCESS_TOKEN`）。

    LINE 的 Webhook URL 是 `https://ouyang.app/linebot/callback`。bot 和網站在同一台主機，
    網站（ouyang_web）的 Traefik 用 :443 的憑證收下來，再轉到 bot 的 `:9031/callback`
    （設定在 ouyang_web 的 `deploy/traefik/compose.yaml`），所以主機的 9031 不用對外開。
    LINE 規定 webhook 要 HTTPS，不能直接連 `http://IP:9031`。

3. 執行

    ```shell
    uv run eew-linebot
    ```

## 使用方式（LINE / Telegram 對話）

- `地震` / `help` / `幫助` — 選單：目前的訂閱、各地區的按鈕、打字範例
- `地震 台灣` — 選縣市：一次列出全部縣市（依北中南東、離島分組），目前的縣市會標出來
- `地震 台灣 台北` — 訂閱台灣警報，所在地台北（縣市內近震必推，遠震依規模/震度過濾）
- `地震 台灣 all` — 訂閱台灣全國警報
- `地震 日本` / `地震 福建` / `地震 四川` — 訂閱其他地區
- `地震 查詢` — 我的訂閱：每個地區什麼時候會通知，可以直接取消、改縣市
- `地震 取消 日本` — 取消訂閱
- `地震 範例` — 看一則速報長什麼樣子（標明是範例）

畫面跟米其林空位同一套樣式（`src/eew_linebot/flexkit.py`）：LINE 是 Flex Message 加 Quick Reply，
Telegram 是 HTML 文字加 Inline Keyboard，點按鈕就能訂閱／查詢／取消，不用手打指令。Telegram 另支援 `/start`、`/help` 開選單。

速報卡片的顏色跟 ouyang.app 地震頁一樣依最大震度分四級（3 以下、3、4、5 弱以上）。有設定縣市的人另外看到
當地的預估震度和 S 波抵達時間，算法也跟網站一樣（`src/eew_linebot/quake/alert.py`）：距離算到震源，S 波每秒 3.5 km，
預估震度用 PGA 衰減式粗估。通知列上看到的是 altText，所以重點（規模、最大震度、你那裡的預估震度和抵達時間）都寫在 altText。
LINE 擋下卡片時（格式有問題）會改送純文字，速報一定送得到。

## 圖文選單

LINE 聊天室最下面可以收合的選單（點「選單」打開／收起），六格：地震速報、我的訂閱、即時地圖（網站地震頁）、
米其林空位、今晚有位、這週末。程式在 `src/eew_linebot/richmenu/`：`layout.py` 決定每格送什麼指令，
圖是 `menu.html` 截出來的 `menu.png`（2500×1686，1 MB 以內）。改了 `menu.html` 要重截，例如
`npx playwright screenshot --viewport-size "2500, 1686" --wait-for-timeout 3000 file:///<完整路徑>/menu.html menu.png`。

deploy 會跑 `eew-linebot-richmenu` 把選單設成所有人的預設：選單名字帶著版面和圖的 hash，沒改就什麼都不動，
改了就建新的、刪掉舊版。手動用：`--me` 只掛在 `DEVELOP` 帳號上先看、`--check` 只用 LINE 的 validate API 檢查、
`--remove` 拿掉。Telegram 對應的是輸入框旁邊的「選單」按鈕（`/start`、`/status`、`/michelin`、`/tonight`、`/weekend`），啟動時設定。

注意：Telegram bot 預設開啟 privacy mode，在「群組」裡收不到一般文字訊息，
要用文字指令請到 @BotFather 的 `/setprivacy` 關閉；按鈕點擊不受此限制。

## 米其林空位

查台灣米其林星級餐廳近兩週還能訂的時段，資料是 [ouyang.app](https://ouyang.app/michelin/availability) 的「星級餐廳空位」：
家裡電腦上的爬蟲每 3 小時看一次 inline、TableCheck、SevenRooms 的公開訂位頁，人數查 2、4、6 位。
bot 透過 ouyang.app 的 MCP 伺服器（`POST /mcp` 的 `michelin_availability` 工具）查，篩選和排序都在網站那邊，
所以跟網站、AI 助手看到的一樣。只能查，不能訂位。

- `米其林` — 選單：今晚、明天午餐／晚餐、這週末、下週末、選日期（LINE 的日期選擇器）
- `米其林 明天 晚餐 4位 台北` — 條件順序隨意、可以不打空格：
  日期（今天、明晚、週六、下週末、12/5、12/5-12/7、5號）、時段（午餐、晚餐、早餐、7點左右、18:00-20:00、8點以後）、
  人數（4位、兩人）、地區（台北、台中、大安區）、星等（三星）、每人預算（3000以下、三千以內、5k內、預算3000、6000以上、2000-4000元）
- 預算是每人套餐價（不含服務費），金額是 ouyang.app 從店家菜單、官網整理的；只留那一餐價位在預算裡的時段
  （態芮午餐 5,880、晚餐 8,880，「6000以下」只剩中午的），查不到價位的店不列。每家店名下面都寫價位
- `米其林 頤宮` — 一家店近兩週的日曆（點有位的那天看每個時段），店名可以只打一部分
- `米其林 說明` — 範例

LINE 回的是 Flex Message：查一段時間是一組可以左右滑的卡片（第一張是總覽，接著每家一張：星等、價位、時段、去訂位、地圖、打電話），
下面的 Quick Reply 可以換日期、時段、人數、預算（3千以下、5千以下、不限價位）、地區。Telegram 是排版過的文字加按鈕，換條件會直接改同一則訊息。
配色跟 ouyang.app 的米其林頁一樣。

設定：到 [ouyang.app/mcp](https://ouyang.app/mcp) 建一把金鑰，放在 `.env` 的 `OUYANG_MCP_KEY`；沒設就不開這個功能
（說明裡也不會出現）。部署時也可以把金鑰設成 repo 的 GitHub secret `OUYANG_MCP_KEY`，deploy 會寫進伺服器的 `.env`。
一把金鑰一分鐘最多查 30 次，同樣的條件 2 分鐘內再問會用上次的結果。

程式在 `src/eew_linebot/michelin/`：`query.py`（指令 ⇄ 條件）、`client.py`（呼叫 MCP）、`models.py`（整理結果）、
`service.py`（指令 → 要畫的畫面）、`flex.py`（LINE）、`telegram.py`（Telegram）。

## 開發

```shell
uv run pytest
```

訂閱資料存在 `data/eew_listv3.txt`（每行 `id_縣市_國家...`，與舊版格式相容）。

米其林的測試用 `tests/fixtures/michelin_tool_results.json`（ouyang.app 真的回過的工具結果），不會連網；
預算的另外放在 `michelin_budget_results.json`（加了預算之後的版本，每筆附上送出的指令）。
