# 系統架構

最後更新：2026-12-05

## 資料流

```
emulator（10 台模擬電表）
   │  MQTT publish，每 5 秒
   ▼
Mosquitto（em-mqtt, :1883）
   │  subscribe energy/meters/+/telemetry、+/status（QoS 1，persistent session）
   ▼
backend（FastAPI，非同步）                ◀──▶ PostgreSQL 17（em-postgres, :5432）
   ├─ 收集服務（app/collector/）           ← lifespan 背景工作：寫入 meter_readings、更新電表狀態
   └─ HTTP API                            ← 登入、房間、使用者、電表管理、遷入遷出
   │  HTTP API
   ▼
frontend（Vue 3 + Element Plus）          ← 登入、首頁儀表板、房間、使用者、電表管理（含即時讀值）、遷入遷出、用電統計；租客專區（/portal）；開發時 /api 由 Vite 代理到 :8000
```

## Monorepo 結構

```
energy-management/
├── docker-compose.yml     # PostgreSQL + Mosquitto
├── mosquitto/config/      # broker 設定
├── emulator/              # 智慧電表模擬器（uv 專案，src 結構）
├── frontend/              # 後臺前端（Vue 3 + Element Plus + Pinia，Vite）
└── backend/               # FastAPI（uv 專案，扁平 app/ 結構）
    ├── app/
    │   ├── config.py      # 設定（資料庫、JWT）
    │   ├── db.py          # 非同步 engine、session、get_db 依賴注入
    │   ├── cli.py         # 管理指令（建立使用者）
    │   ├── collector/     # 收集服務：MQTT 訊息解析、paho 與 asyncio 的橋接、批次寫入
    │   ├── api/           # 路由（routes/）與依賴注入（deps.py：組裝 repository／service、登入使用者、admin 檢查）
    │   ├── services/      # 業務規則與交易邊界（commit）
    │   ├── repositories/  # 資料存取（查詢、新增），不含業務規則
    │   ├── core/          # 統一回應格式、例外、exception handler、密碼雜湊與 JWT
    │   ├── models/        # SQLAlchemy model
    │   └── schemas/       # API 請求／回應的 Pydantic 模型
    ├── alembic/           # 資料庫 migration
    ├── tests/             # pytest
    └── docs/              # 本文件
```

## 程式分層（Repository 模式）

```
路由（api/routes）／CLI   只處理 HTTP 或指令的輸入輸出
        ↓
service（services/）      業務規則：驗證、權限以外的規則檢查、決定何時 commit
        ↓
repository（repositories/）資料存取：查詢、新增；不含業務規則
        ↓
SQLAlchemy model（models/）
```

| 層 | 可以做 | 不可以做 |
|---|---|---|
| 路由 | 解析請求、呼叫 service、把結果包成 `ok(...)`；用 `CurrentUser`／`AdminUser` 檢查登入與角色 | 直接寫查詢、寫業務規則 |
| service | 業務規則、丟出 `NotFoundError`／`ConflictError` 等例外、`await db.commit()` | 直接寫 SQL 查詢（交給 repository）、處理 HTTP |
| repository | `select`／`add`／`flush`、用 `selectinload` 預先載入 relationship | `commit`、丟業務例外（找不到就回傳 `None`） |

依賴注入在 `app/api/deps.py` 組裝：`DbSession → UserRepository → AuthService／UserService`，路由只要宣告需要的 service：

```python
@router.post("/token")
async def login(auth: AuthServiceDep, form: ...):
    user = await auth.authenticate(form.username, form.password)
```

**repository 不 commit** 的原因：一個操作常會寫好幾張表（例如遷入要檢查房間、新增入住紀錄），由 service 在最後統一 commit，才能確保全部成功或全部失敗。

**新增功能的步驟**（以房間為例）：

1. `repositories/room.py`：`RoomRepository(BaseRepository[Room])`，加上需要的查詢方法，例如 `get_with_meter()`
2. `services/room.py`：`RoomService`，放業務規則
3. `api/deps.py`：加上 `get_room_repo`、`get_room_service` 與 `RoomServiceDep`
4. `api/routes/rooms.py`：路由呼叫 service，並在 `main.py` 掛上 router
5. 測試：service 可用假的 repository 做單元測試（見 `tests/test_services.py`）；整合測試用 `tests/conftest.py` 的 `client`

`BaseRepository` 只提供 `get`、`add` 兩個共用方法；其他查詢請寫成有業務意義的方法名稱（例如 `get_by_email`），不要做過度通用的查詢介面。

## 收集服務（MQTT → PostgreSQL）

在 backend 的 lifespan 中以 asyncio 背景工作執行，啟動 `fastapi dev`／`fastapi run` 時就會一起啟動。

| 檔案 | 內容 |
|---|---|
| `app/collector/messages.py` | 解析 topic 與 payload；格式錯誤（壞 JSON、缺欄位、`ts` 沒有時區、topic 與 payload 序號不一致）記 log 後丟棄 |
| `app/collector/mqtt.py` | paho-mqtt 在背景執行緒連線與重連，收到的訊息用 `call_soon_threadsafe` 交給 asyncio |
| `app/collector/runner.py` | `Collector`：分批、寫入、失敗重試、寫入成功後 ack、關閉流程 |
| `app/services/collector.py` | `CollectorService.save_batch()`：對應電表、去重、寫入讀值、更新狀態，一批一個交易 |

流程：

1. 訂閱 `energy/meters/+/telemetry` 與 `energy/meters/+/status`（QoS 1）。
2. 收到第一則訊息後，再收集到 500 則、閒置 0.05 秒或滿 1 秒為止，整批寫入（`COLLECTOR_BATCH_SIZE`、`COLLECTOR_FLUSH_INTERVAL`）。
3. 用序號查 `meters`，**未登記的電表不寫入**，每個序號 10 分鐘最多記一次 warning；在後臺新增電表後，下一批就會開始寫入。
4. 讀值 `INSERT ... ON CONFLICT (meter_id, ts) DO NOTHING`；更新 `last_seen_at`（只往後更新，不改 `updated_at`）與 `status`（狀態有變才更新）。
5. commit 成功後才 ack。資料庫暫時無法連線時以 1 → 30 秒的間隔重試同一批；資料庫拒絕的資料（例如數值超出範圍）改逐筆寫入並丟棄有問題的那筆。

**不漏資料**：固定的 `client_id`（`em-collector`）+ `clean_session=False`，backend 停機或重新載入期間 broker 會保留訊息，重新連線後補送；尚未 ack 的訊息也會重送，由主鍵去重。broker 最多替離線的 session 保留 200000 則（`mosquitto/config/mosquitto.conf` 的 `max_queued_messages`，10 台電表約一天）。

**為什麼用 paho-mqtt 而不是 aiomqtt**：aiomqtt 需要 event loop 的 `add_reader`，Windows 預設的 ProactorEventLoop 不支援。

**限制：只能有一個行程執行收集服務**。同一個 `client_id` 同時連線時 broker 會踢掉舊連線，兩個行程會互相踢來踢去。用多個 worker（`fastapi run --workers N`）或多台機器部署時，只讓一個行程設定 `COLLECTOR_ENABLED=true`，其他設為 false；或改成獨立的 collector 行程。

`/health` 的 `collector` 欄位顯示與 broker 的連線狀態：`connected`、`disconnected`、`disabled`（這個行程沒有開啟收集服務）。

## 基礎服務

由根目錄的 `docker-compose.yml` 啟動：`docker compose up -d`

| 服務 | 容器 | Image | 主機 port | 備註 |
|---|---|---|---|---|
| PostgreSQL | em-postgres | postgres:17-alpine | 5432 | 預設帳號／密碼／資料庫皆為 `energy`，可用根目錄 `.env` 調整 |
| Mosquitto | em-mqtt | eclipse-mosquitto:2 | 1883（MQTT）、9001（WebSocket） | 開發用，允許匿名連線 |

連線字串：`postgresql://energy:energy@localhost:5432/energy`

## MQTT 資料格式（由 emulator 發送）

完整說明見 [emulator/README.md](../../emulator/README.md)。

| Topic | 內容 | QoS | Retain |
|---|---|---|---|
| `energy/meters/{meter_id}/telemetry` | JSON 讀值，每 5 秒一筆 | 1 | 否 |
| `energy/meters/{meter_id}/status` | `online` / `offline`（異常斷線由 Last Will 發出） | 1 | 是 |

`meter_id`：`MTR-0001` ~ `MTR-0010`

```json
{
  "meter_id": "MTR-0001",
  "ts": "2026-11-27T18:00:05+08:00",
  "voltage": 220.4,
  "current": 12.31,
  "power": 2.65,
  "power_factor": 0.95,
  "frequency": 60.01,
  "energy_total": 12345.678
}
```

| 欄位 | 單位 | 說明 |
|---|---|---|
| `ts` | ISO 8601 | 量測時間，含時區（+08:00） |
| `voltage` | V | 電壓 |
| `current` | A | 電流 |
| `power` | kW | 有功功率（瞬時） |
| `power_factor` | — | 功率因數 |
| `frequency` | Hz | 市電頻率 |
| `energy_total` | kWh | 累積用電度數，只增不減；兩筆相減即為區間用電 |

收集端需要注意：

- `energy_total` 重啟後會接續，但模擬器停機期間不會補計，所以時間序列中可能出現沒有資料的空檔。
- 刪除模擬器的 `state/meters.json` 會讓度數回到起始值，此時會出現倒退，計算區間用電時要能辨識並略過。
- broker 斷線期間模擬器不產生讀值，不會事後補送。
