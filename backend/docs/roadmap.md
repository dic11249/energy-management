# 後續規劃

最後更新：2026-12-05

## 已完成

- [x] Docker Compose：PostgreSQL 17 + Mosquitto 2
- [x] emulator：10 台住戶電表發送讀值到 MQTT，累積度數存檔接續
- [x] backend：FastAPI 專案初始化
- [x] backend：資料表設計、SQLAlchemy model 與 Alembic migration（SQLAlchemy 2.1 + asyncpg）
- [x] backend：統一回應格式、exception handler、Swagger 錯誤格式（見 [api.md](api.md)）
- [x] backend：非同步資料庫連線依賴注入、OAuth2 密碼登入與 JWT（見 [auth.md](auth.md)）
- [x] backend：Repository 模式分層（路由 → service → repository，見 [architecture.md](architecture.md#程式分層repository-模式)）
- [x] frontend：Vue 3 + Element Plus 後臺，登入頁、首頁
- [x] 房間管理（admin）：`/rooms` CRUD API 與前端頁面
- [x] 使用者管理（admin）：`/users` API 與前端頁面
- [x] 電表管理（admin）：`/meters` API 與前端頁面，含分配到房間
- [x] 遷入遷出 API（admin）：`/occupancies`
- [x] 收集服務：MQTT → PostgreSQL，在 backend lifespan 中執行（見 [architecture.md](architecture.md#收集服務mqtt--postgresql)）

## 待辦

### 1. 收集服務（MQTT → PostgreSQL）

- [x] 決定放在哪裡：backend 的 lifespan 背景工作（見下方「已決定」）
- [x] 訂閱 `energy/meters/+/telemetry` 與 `energy/meters/+/status`
- [x] 寫入資料庫，處理重複訊息（QoS 1 可能重送）
- [x] broker 斷線時自動重連；persistent session 補收停機期間的訊息
- [ ] 電表長時間沒有訊息時自動標為 offline（目前只依 status topic；broker 本身掛掉時不會有 Last Will）
- [ ] 部署時如果需要多個 API worker，把收集服務拆成獨立行程

### 2. 資料庫設計（見 [database.md](database.md)）

- [x] 使用者、房間、電表資料表
- [x] 遷入遷出紀錄表
- [x] 讀值資料表（時間序列）與索引
- [ ] 是否需要彙總表（每小時／每日用電）
- [ ] 讀值表的分割（partition）與保留期限
- [x] SQLAlchemy model 與 Alembic 初始 migration

### 3. backend API

- [x] 統一回應格式與 exception handler（見 [api.md](api.md)）
- [x] 健康檢查端點 `/health`
- [x] 資料庫 session 與 FastAPI 依賴注入（非同步）
- [x] 登入（`/auth/token`）、目前使用者（`/auth/me`）、admin 權限檢查
- [x] 建立使用者指令（`python -m app.cli create-user`）
- [x] member 只能查看目前入住中房間的資料：`GET /me/room`（房間、電表與最新讀值、入住後累積用電、本月至今用電與電費、本月預估用電與電費、今天每小時用電；遷出後回傳全部 null）
- [ ] 使用者修改自己的密碼
- [ ] 是否需要 refresh token（目前 token 60 分鐘後需重新登入）
- [x] 房間管理（admin）：`GET/POST /rooms`、`GET/PATCH/DELETE /rooms/{id}`；列表含電表與目前租客，可搜尋名稱與說明；有入住紀錄的房間不可刪除
- [x] 使用者管理（admin）：`GET/POST /users`、`GET/PATCH/DELETE /users/{id}`、`PUT /users/{id}/password`；可依關鍵字、角色、啟用狀態篩選，列表含目前入住房間；不能停用、降級或刪除自己；有入住紀錄的使用者不可刪除，改為停用
- [x] 電表管理（admin）：`GET/POST /meters`、`GET/PATCH/DELETE /meters/{id}`；可依關鍵字（序號、名稱、房間）、狀態、是否分配篩選；新增或修改時分配房間（`room_id` 傳 null 為未分配），房間已有電表 409；序號只允許英數字、`-`、`_`（會用在 MQTT topic）；已有讀值的電表不可刪除；`status`、`last_seen_at` 由收集服務更新，API 不可修改；列表與單一電表回應含 `latest_reading`（最新一筆讀值，用 LATERAL 每台各取一筆）
- [ ] 重設密碼後讓舊 token 失效（目前已發出的 token 到期前仍有效；停用帳號則立即失效）
- [ ] 房間列表分頁（目前房間數少，一次回傳全部）
- [x] 遷入遷出辦理（admin）：`GET /occupancies`（依房間、租客、是否入住中篩選）、`GET /occupancies/{id}`、`POST /occupancies`（遷入；帶 `move_out_at` 為補登歷史紀錄）、`POST /occupancies/{id}/move-out`（可同時停用帳號）。只有啟用中的 member 可遷入；房間同時一位租客、租客同時一間房間；期間不可重疊；時間不可晚於現在
- [x] 遷入遷出前端頁面（房間管理頁可直接查看該房間的入住紀錄）
- [ ] 修正或刪除登錯的遷入遷出紀錄（目前只能新增與遷出）
- [x] 電表列表與狀態，含最新一筆讀值
- [x] 單一電表的即時讀值與歷史資料：`GET /meters/{id}/readings?since=&until=&limit=`（`[since, until)`，預設最近 30 分鐘，區間最多 7 天，最多 5000 筆，超過時保留最新的）
- [x] 前端電表管理：列表每 5 秒自動更新（功率、電壓／電流、累積度數、相對時間，超過 30 秒沒有新讀值標示「延遲」）；「即時」抽屜顯示最新讀值與 30 分鐘／1 小時／6 小時功率曲線，每 5 秒只抓新增的讀值
- [ ] 即時更新改用 WebSocket／SSE 推送（目前輪詢；電表或同時開啟的頁面變多時再評估）
- [x] 首頁儀表板（admin）：`GET /dashboard`，房間／租客／電表數量、目前總功率（在線且 60 秒內有讀值）、今日／昨日／本月／上月用電、最近 24 小時每小時與本月每日用電、各房間本月用電、需要注意的電表（離線、讀值延遲、尚無讀值）。區間用電 = 區間結束與開始時的累積度數相減，度數倒退的區間以 0 計；日、月以 `TIMEZONE`（預設 Asia/Taipei）切分
- [x] 區間用電統計（admin）：`GET /usage?since=&until=&granularity=hour|day|month&room_id=`（總用電、依時間切分、各電表用電與占比；一次最多切 1000 段），`GET /usage/occupancies?since=&until=&room_id=&user_id=`（與區間重疊的入住紀錄，只算重疊期間）。計算規則與儀表板共用（`app/services/energy.py`）
- [x] 前端用電統計頁（`/usage`）：日期區間（含今天、最近 7 天、本月、上月等捷徑）、每小時／每日／每月、房間多選、租客篩選；篩選條件同步到網址
- [x] 租客專區電費：單價由 `ELECTRICITY_RATE` 設定（預設每度 5 元，統一費率，不分級距與夏月）；本月從月初或遷入（較晚者）算起，預估 = 本月至今用電 ×（整月時間 ÷ 已經過時間），經過不到 1 小時不推估
- [ ] 電費級距、夏月與非夏月費率；租客的月帳單紀錄
- [ ] 用電統計匯出 CSV
- [ ] 電表搬移紀錄：目前讀值歸屬看電表「目前」所在的房間，搬移後舊讀值會算進新房間
- [x] 移除範例路由（`/`、`/items/{item_id}`）
- [x] Swagger 文件中的錯誤回應改為統一格式

### 4. 其他

- [ ] 測試：emulator 尚無測試；backend 已有回應格式、Swagger、登入的測試（pytest）
- [ ] Mosquitto 帳號密碼與 TLS（部署前；目前開發用允許匿名連線）
- [ ] 部署前設定隨機的 `JWT_SECRET_KEY`
- [x] 前端：登入、首頁、房間、使用者、電表管理、遷入遷出（`frontend/`）
- [x] 前端：首頁儀表板（統計卡片、每小時與每日用電長條圖、各房間本月用電、需要注意的電表），每 15 秒更新
- [x] 前端：租客專區（`/portal/login`、`/portal`）：租客專用登入頁；登入後顯示電表資訊、房間資訊、資料統計（累積用電、本月預估電費）三張同高卡片，下方再一張今日每小時用電長條圖（24 小時，尚未到的時段留白），每 10 秒更新，手機版面優先。member 只能進入租客專區，admin 只能進入後臺

## 已決定

| 問題 | 決定 | 原因 |
|---|---|---|
| API 使用同步或非同步 | 非同步：`AsyncSession`，路由為 `async def` | 之後預計加入 LLM 分析用電資料，LLM 呼叫耗時長，非同步在等待時不占執行緒。代價是不能延遲載入 relationship、CPU 密集工作需放到執行緒池（見 [auth.md](auth.md)） |
| 程式分層 | Repository 模式：路由 → service → repository | 業務規則集中在 service，之後的遷入遷出、用電統計、LLM 分析不會散落在路由；service 可用假的 repository 單元測試。repository 不 commit，交易由 service 決定 |
| 收集服務放在哪裡 | backend 的 lifespan 中以 asyncio 背景工作執行，MQTT client 用 paho-mqtt | 部署簡單，直接沿用 backend 的 model、repository 與設定。代價是只能有一個行程執行收集服務（其他 worker 設 `COLLECTOR_ENABLED=false`），API 重啟期間的訊息靠 persistent session 補收。aiomqtt 不支援 Windows 的 ProactorEventLoop，所以用 paho 的背景執行緒 |
| 非同步資料庫驅動 | asyncpg（Alembic 也使用） | psycopg 3 的非同步模式不支援 Windows 預設的 ProactorEventLoop；asyncpg 沒有這個限制，且是 FastAPI 最常見的搭配 |

## 待決定

| 問題 | 選項 | 備註 |
|---|---|---|
| 讀值的儲存方式 | (a) 一般 PostgreSQL 資料表 (b) TimescaleDB | 10 台 × 每 5 秒約每天 17 萬筆，一般資料表加索引應足夠；電表數量變多時再評估 |
| 讀值保留多久 | 原始資料保留期限與彙總策略 | |
