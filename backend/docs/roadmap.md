# 後續規劃

最後更新：2026-11-27

## 已完成

- [x] Docker Compose：PostgreSQL 17 + Mosquitto 2
- [x] emulator：10 台住戶電表發送讀值到 MQTT，累積度數存檔接續
- [x] backend：FastAPI 專案初始化（目前只有範例路由）
- [x] backend：資料表設計、SQLAlchemy model 與 Alembic migration（SQLAlchemy 2.1 + psycopg 3）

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

- [ ] 資料庫 session 與 FastAPI 相依注入（連線設定 `app/config.py` 已完成）
- [x] 統一回應格式與 exception handler（見 [api.md](api.md)）
- [x] 健康檢查端點 `/health`
- [ ] 登入與權限（admin 可管理；member 唯讀，只能看目前入住中的房間）
- [ ] 使用者、房間、電表管理（admin）
- [ ] 遷入遷出辦理（admin）
- [ ] 電表列表與狀態
- [ ] 單一電表的即時讀值與歷史資料
- [ ] 區間用電統計（每小時、每日、每月、每位租客入住期間）
- [x] 移除範例路由（`/`、`/items/{item_id}`）
- [ ] Swagger 文件中的錯誤回應改為統一格式（目前 422 仍顯示 FastAPI 預設格式）

### 4. 其他

- [ ] 測試：emulator；backend 目前只有回應格式與 exception handler 的測試（pytest）
- [ ] Mosquitto 帳號密碼與 TLS（部署前；目前開發用允許匿名連線）
- [ ] 前端

## 待決定

| 問題 | 選項 | 備註 |
|---|---|---|
| 收集服務放在哪裡 | (a) backend 內的背景工作 (b) 獨立的 `collector/` 服務 | (a) 部署簡單；(b) API 重啟不會中斷收集，職責分離 |
| 讀值的儲存方式 | (a) 一般 PostgreSQL 資料表 (b) TimescaleDB | 10 台 × 每 5 秒約每天 17 萬筆，一般資料表加索引應足夠；電表數量變多時再評估 |
| API 使用同步或非同步 session | (a) 同步 `Session` (b) `AsyncSession` | 目前驅動 psycopg 3 兩種都支援，Alembic 使用同步連線 |
| 讀值保留多久 | 原始資料保留期限與彙總策略 | |
