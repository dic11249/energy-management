# 系統架構

最後更新：2026-11-27

## 資料流

```
emulator（10 台模擬電表）
   │  MQTT publish，每 5 秒
   ▼
Mosquitto（em-mqtt, :1883）
   │  subscribe energy/meters/#        ← 尚未實作
   ▼
收集服務（collector）                    ← 尚未實作，位置待定（見 roadmap）
   │  寫入
   ▼
PostgreSQL 17（em-postgres, :5432）
   │  查詢
   ▼
backend（FastAPI，非同步）                ← 登入已完成，尚無業務 API
   │  HTTP API
   ▼
前端 / 使用者                             ← 尚未規劃
```

## Monorepo 結構

```
energy-management/
├── docker-compose.yml     # PostgreSQL + Mosquitto
├── mosquitto/config/      # broker 設定
├── emulator/              # 智慧電表模擬器（uv 專案，src 結構）
└── backend/               # FastAPI（uv 專案，扁平 app/ 結構）
    ├── app/
    │   ├── config.py      # 設定（資料庫、JWT）
    │   ├── db.py          # 非同步 engine、session、get_db 依賴注入
    │   ├── cli.py         # 管理指令（建立使用者）
    │   ├── api/           # 路由（routes/）與共用依賴（deps.py：登入使用者、admin 檢查）
    │   ├── core/          # 統一回應格式、例外、exception handler、密碼雜湊與 JWT
    │   ├── models/        # SQLAlchemy model
    │   └── schemas/       # API 請求／回應的 Pydantic 模型
    ├── alembic/           # 資料庫 migration
    ├── tests/             # pytest
    └── docs/              # 本文件
```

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
