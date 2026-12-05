# Energy Management

出租住宅的用電管理系統：每間房間裝一個智慧電表，電表把讀值透過 MQTT 送出，系統收集後存進資料庫，管理者在後臺管理房間、租客、電表與遷入遷出，之後可依租客入住期間計算用電。

最後更新：2026-12-05

## 架構

```
emulator（模擬 10 台電表）
   │  MQTT，每 5 秒一筆讀值
   ▼
Mosquitto（:1883）
   │  訂閱 energy/meters/+/telemetry、+/status
   ▼
backend：FastAPI（:8000）◀──▶ PostgreSQL 17（:5432）
   │  收集服務隨 backend 啟動，把讀值寫入資料庫
   │  HTTP API（/api 由 Vite 代理）
   ▼
frontend：Vue 3 + Element Plus 後臺（:5173）
```

| 目錄 | 內容 | 技術 |
|---|---|---|
| [`emulator/`](emulator/) | 智慧電表模擬器，模擬住戶用電並發送到 MQTT | Python、uv、paho-mqtt |
| [`backend/`](backend/) | API：登入、房間、使用者、電表、遷入遷出；收集服務（MQTT → PostgreSQL） | Python、uv、FastAPI、SQLAlchemy（asyncpg）、Alembic、paho-mqtt |
| [`frontend/`](frontend/) | 管理者後臺 | Vue 3、TypeScript、Element Plus、Pinia、Vite |
| [`mosquitto/`](mosquitto/) | MQTT broker 設定 | Mosquitto 2 |
| [`docker-compose.yml`](docker-compose.yml) | PostgreSQL 與 Mosquitto | Docker Compose |

這是一個 monorepo，所有子專案共用根目錄的 git，子專案不另外建立 `.git`。

## 功能進度

- [x] 電表模擬器：10 台住戶電表，日夜、平日假日、季節變化與家電事件
- [x] 登入（OAuth2 密碼流程、JWT）與 admin／member 權限
- [x] 房間、使用者、電表管理，電表分配到房間
- [x] 房客遷入、遷出與補登歷史紀錄
- [x] 管理者後臺：上述功能的頁面
- [x] 收集服務：MQTT → PostgreSQL（隨 backend 啟動）
- [x] 電表即時讀值與歷史資料：電表管理頁每 5 秒更新，可查看單一電表的功率曲線
- [x] 首頁儀表板：目前總功率、今日與本月用電、每小時與每日用電圖、各房間本月用電、異常電表
- [x] 用電統計：任意日期區間、每小時／每日／每月，可依房間與租客篩選，含每位租客入住期間的用電
- [x] 租客專區：租客登入後查看自己房間的電表即時資訊、房間資訊、累積用電、本月預估電費（目前每度 5 元）與今日每小時用電

完整待辦與尚未決定的問題見 [backend/docs/roadmap.md](backend/docs/roadmap.md)。

## 快速開始

需要：Docker、[uv](https://docs.astral.sh/uv/)、Node.js（`^22.18.0` 或 `>=24.12.0`）。以下指令都從專案根目錄執行。

### 1. 啟動 PostgreSQL 與 Mosquitto

```powershell
docker compose up -d
```

帳號、密碼與 port 預設值見 [`.env.example`](.env.example)；要修改時複製成 `.env`。

### 2. 建立資料表與管理者帳號

```powershell
cd backend; uv run alembic upgrade head
```

```powershell
cd backend; uv run python -m app.cli create-user --email admin@example.com --name 管理者 --role admin
```

密碼會在終端機中輸入兩次，不會留在指令紀錄裡。backend 的設定（資料庫連線、JWT 金鑰）見 [`backend/.env.example`](backend/.env.example)，開發時用預設值即可。

### 3. 啟動 backend

```powershell
cd backend; uv run fastapi dev app/main.py
```

API 文件：http://localhost:8000/docs

收集服務會隨 backend 一起啟動，訂閱 MQTT 並把讀值寫入資料庫；http://localhost:8000/health 的 `collector` 顯示與 broker 的連線狀態。只有在後臺登記過序號的電表才會寫入。

### 4. 啟動 frontend

```powershell
cd frontend; npm install
```

```powershell
cd frontend; npm run dev
```

打開 http://localhost:5173 ，用步驟 2 建立的管理者帳號登入。開發伺服器會把 `/api/*` 轉給 `http://localhost:8000`；後端在其他位置時，用環境變數 `VITE_API_TARGET` 指定。

### 5. 啟動電表模擬器（選用）

```powershell
cd emulator; uv run emulator
```

請在 `emulator/` 目錄中執行：在根目錄執行會讀到根目錄給 Docker Compose 用的 `.env`，目前會因為不認得其中的設定而啟動失敗。

觀察 MQTT 訊息：

```powershell
docker exec em-mqtt mosquitto_sub -t "energy/meters/#" -v
```

模擬器的電表序號是 `MTR-0001` ~ `MTR-0010`；在後臺「電表管理」用相同序號建立電表後，收集服務才會寫入該電表的讀值。

## 測試

```powershell
cd backend; uv run pytest
```

部分測試會連到本機 PostgreSQL（每個測試結束時回滾，不會留下資料）；資料庫沒有啟動時會自動略過。

```powershell
cd frontend; npm run build
```

前端目前沒有自動化測試，`npm run build` 會先做型別檢查再建置。

## 文件

| 文件 | 內容 |
|---|---|
| [backend/docs/architecture.md](backend/docs/architecture.md) | 系統架構、程式分層、MQTT 資料格式 |
| [backend/docs/database.md](backend/docs/database.md) | 資料表、關聯、權限規則 |
| [backend/docs/api.md](backend/docs/api.md) | API 統一回應格式、HTTP 狀態碼、錯誤處理 |
| [backend/docs/auth.md](backend/docs/auth.md) | 登入、JWT、權限、建立使用者 |
| [backend/docs/roadmap.md](backend/docs/roadmap.md) | 待辦事項與待決定的問題 |
| [emulator/README.md](emulator/README.md) | 模擬器設定、MQTT topic、住戶用電模型 |

## 開發慣例

- 文件、註解與 commit 訊息使用繁體中文；程式識別字與 log 使用英文。
- commit 訊息開頭標註子專案，例如 `(backend) 新增房間管理 API`、`(frontend) 新增房間管理頁面`。
