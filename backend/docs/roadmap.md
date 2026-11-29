# 後續規劃

最後更新：2026-11-29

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

## 待辦

### 1. 收集服務（MQTT → PostgreSQL）

- [ ] 決定放在哪裡（見下方「待決定」）
- [ ] 訂閱 `energy/meters/+/telemetry` 與 `energy/meters/+/status`
- [ ] 寫入資料庫，處理重複訊息（QoS 1 可能重送）
- [ ] broker 斷線時自動重連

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
- [ ] member 只能查看目前入住中房間的資料
- [ ] 使用者修改自己的密碼
- [ ] 是否需要 refresh token（目前 token 60 分鐘後需重新登入）
- [x] 房間管理（admin）：`GET/POST /rooms`、`GET/PATCH/DELETE /rooms/{id}`；列表含電表與目前租客，可搜尋名稱與說明；有入住紀錄的房間不可刪除
- [x] 使用者管理（admin）：`GET/POST /users`、`GET/PATCH/DELETE /users/{id}`、`PUT /users/{id}/password`；可依關鍵字、角色、啟用狀態篩選，列表含目前入住房間；不能停用、降級或刪除自己；有入住紀錄的使用者不可刪除，改為停用
- [x] 電表管理（admin）：`GET/POST /meters`、`GET/PATCH/DELETE /meters/{id}`；可依關鍵字（序號、名稱、房間）、狀態、是否分配篩選；新增或修改時分配房間（`room_id` 傳 null 為未分配），房間已有電表 409；序號只允許英數字、`-`、`_`（會用在 MQTT topic）；已有讀值的電表不可刪除；`status`、`last_seen_at` 由收集服務更新，API 不可修改
- [ ] 重設密碼後讓舊 token 失效（目前已發出的 token 到期前仍有效；停用帳號則立即失效）
- [ ] 房間列表分頁（目前房間數少，一次回傳全部）
- [x] 遷入遷出辦理（admin）：`GET /occupancies`（依房間、租客、是否入住中篩選）、`GET /occupancies/{id}`、`POST /occupancies`（遷入；帶 `move_out_at` 為補登歷史紀錄）、`POST /occupancies/{id}/move-out`（可同時停用帳號）。只有啟用中的 member 可遷入；房間同時一位租客、租客同時一間房間；期間不可重疊；時間不可晚於現在
- [x] 遷入遷出前端頁面（房間管理頁可直接查看該房間的入住紀錄）
- [ ] 修正或刪除登錯的遷入遷出紀錄（目前只能新增與遷出）
- [x] 電表列表與狀態（狀態待收集服務上線後更新）
- [ ] 單一電表的即時讀值與歷史資料
- [ ] 區間用電統計（每小時、每日、每月、每位租客入住期間）
- [x] 移除範例路由（`/`、`/items/{item_id}`）
- [x] Swagger 文件中的錯誤回應改為統一格式

### 4. 其他

- [ ] 測試：emulator 尚無測試；backend 已有回應格式、Swagger、登入的測試（pytest）
- [ ] Mosquitto 帳號密碼與 TLS（部署前；目前開發用允許匿名連線）
- [ ] 部署前設定隨機的 `JWT_SECRET_KEY`
- [x] 前端：登入、首頁、房間、使用者、電表管理、遷入遷出（`frontend/`）
- [ ] 前端：首頁統計卡片接上 API

## 已決定

| 問題 | 決定 | 原因 |
|---|---|---|
| API 使用同步或非同步 | 非同步：`AsyncSession`，路由為 `async def` | 之後預計加入 LLM 分析用電資料，LLM 呼叫耗時長，非同步在等待時不占執行緒。代價是不能延遲載入 relationship、CPU 密集工作需放到執行緒池（見 [auth.md](auth.md)） |
| 程式分層 | Repository 模式：路由 → service → repository | 業務規則集中在 service，之後的遷入遷出、用電統計、LLM 分析不會散落在路由；service 可用假的 repository 單元測試。repository 不 commit，交易由 service 決定 |
| 非同步資料庫驅動 | asyncpg（Alembic 也使用） | psycopg 3 的非同步模式不支援 Windows 預設的 ProactorEventLoop；asyncpg 沒有這個限制，且是 FastAPI 最常見的搭配 |

## 待決定

| 問題 | 選項 | 備註 |
|---|---|---|
| 收集服務放在哪裡 | (a) backend 的 lifespan 中以 asyncio 背景工作執行（可用 `aiomqtt`） (b) 獨立的 `collector/` 服務 | (a) 部署簡單，但只能開 1 個 worker（或改用 MQTT 共享訂閱）；(b) API 重啟不會中斷收集，職責分離 |
| 讀值的儲存方式 | (a) 一般 PostgreSQL 資料表 (b) TimescaleDB | 10 台 × 每 5 秒約每天 17 萬筆，一般資料表加索引應足夠；電表數量變多時再評估 |
| 讀值保留多久 | 原始資料保留期限與彙總策略 | |
