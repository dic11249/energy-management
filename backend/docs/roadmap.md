# 後續規劃

最後更新：2026-11-27

## 已完成

- [x] Docker Compose：PostgreSQL 17 + Mosquitto 2
- [x] emulator：10 台住戶電表發送讀值到 MQTT，累積度數存檔接續
- [x] backend：FastAPI 專案初始化（目前只有範例路由）

## 待辦

### 1. 收集服務（MQTT → PostgreSQL）

- [ ] 決定放在哪裡（見下方「待決定」）
- [ ] 訂閱 `energy/meters/+/telemetry` 與 `energy/meters/+/status`
- [ ] 寫入資料庫，處理重複訊息（QoS 1 可能重送）
- [ ] broker 斷線時自動重連

### 2. 資料庫設計

- [ ] 電表資料表（meter_id、名稱、地址、狀態、最後上線時間等）
- [ ] 讀值資料表（時間序列）與索引
- [ ] 是否需要彙總表（每小時／每日用電）
- [ ] migration 工具

### 3. backend API

- [ ] 連線設定（讀 `.env`）與資料庫連線
- [ ] 健康檢查端點
- [ ] 電表列表與狀態
- [ ] 單一電表的即時讀值與歷史資料
- [ ] 區間用電統計（每小時、每日、每月）
- [ ] 移除範例路由（`/`、`/items/{item_id}`）

### 4. 其他

- [ ] 測試（emulator、backend）
- [ ] Mosquitto 帳號密碼與 TLS（部署前；目前開發用允許匿名連線）
- [ ] 前端

## 待決定

| 問題 | 選項 | 備註 |
|---|---|---|
| 收集服務放在哪裡 | (a) backend 內的背景工作 (b) 獨立的 `collector/` 服務 | (a) 部署簡單；(b) API 重啟不會中斷收集，職責分離 |
| 讀值的儲存方式 | (a) 一般 PostgreSQL 資料表 (b) TimescaleDB | 10 台 × 每 5 秒約每天 17 萬筆，一般資料表加索引應足夠；電表數量變多時再評估 |
| 資料庫存取方式 | (a) SQLAlchemy (b) SQLModel (c) asyncpg 直接寫 SQL | |
| migration 工具 | (a) Alembic (b) 其他 | |
| 讀值保留多久 | 原始資料保留期限與彙總策略 | |
