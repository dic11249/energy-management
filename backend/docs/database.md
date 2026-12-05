# 資料庫設計

最後更新：2026-11-27

房間是出租單位，租客會遷入、退租，新租客再入住。每間房間只裝一個電表，每一筆收到的電力讀值都要保存。

## ER 圖

```mermaid
erDiagram
    users ||--o{ room_occupancies : "遷入遷出"
    rooms ||--o{ room_occupancies : "入住紀錄"
    rooms |o--o| meters : "安裝"
    meters ||--o{ meter_readings : "讀值"

    users {
        bigint id PK
        text email UK
        text password_hash
        text name
        text phone
        text role "admin / member"
        boolean is_active
    }
    rooms {
        bigint id PK
        text name UK
        integer monthly_rent
        text description
    }
    room_occupancies {
        bigint id PK
        bigint room_id FK
        bigint user_id FK
        timestamptz move_in_at
        timestamptz move_out_at "NULL = 入住中"
        text note
    }
    meters {
        bigint id PK
        text serial_no UK "= MQTT meter_id"
        text name
        bigint room_id FK, UK "NULL = 未分配"
        text status
        timestamptz last_seen_at
    }
    meter_readings {
        bigint meter_id PK, FK
        timestamptz ts PK
        real voltage
        real current
        real power
        real power_factor
        real frequency
        numeric energy_total
        timestamptz received_at
    }
```

## 資料表

所有資料表另有 `created_at`、`updated_at`（`timestamptz NOT NULL DEFAULT now()`），`meter_readings` 除外。`updated_at` 由應用程式在更新時寫入。

### users　使用者（租客與管理者）

| 欄位 | 型別 | 說明 |
|---|---|---|
| id | bigint identity PK | |
| email | text NOT NULL | 登入帳號；`lower(email)` 唯一，不分大小寫 |
| password_hash | text NOT NULL | 只存雜湊，不存明碼 |
| name | text NOT NULL | |
| phone | text | 聯絡電話 |
| role | text NOT NULL DEFAULT 'member' | `admin` 或 `member` |
| is_active | boolean NOT NULL DEFAULT true | 停用帳號用；有入住紀錄的使用者不能刪除，改設為 false |

### rooms　房間（出租單位，不屬於任何使用者）

| 欄位 | 型別 | 說明 |
|---|---|---|
| id | bigint identity PK | |
| name | text NOT NULL UNIQUE | 例如「301」 |
| monthly_rent | integer NOT NULL | 每月租金，新台幣元；不可為負數 |
| description | text | |

### room_occupancies　遷入遷出紀錄

| 欄位 | 型別 | 說明 |
|---|---|---|
| id | bigint identity PK | |
| room_id | bigint NOT NULL → rooms.id | |
| user_id | bigint NOT NULL → users.id | |
| move_in_at | timestamptz NOT NULL | 遷入時間 |
| move_out_at | timestamptz | 遷出時間；NULL 表示目前入住中 |
| note | text | 備註，例如退租原因 |

約束：

- `move_out_at` 必須晚於 `move_in_at`。
- **同一房間的入住期間不可重疊**（EXCLUDE 約束，需 `btree_gist` extension）：同一時間只會有一位租客；補登過去的紀錄也會檢查。期間是 `[move_in_at, move_out_at)`，所以前租客遷出的同一刻，新租客就可以遷入。

### meters　電表

| 欄位 | 型別 | 說明 |
|---|---|---|
| id | bigint identity PK | |
| serial_no | text NOT NULL UNIQUE | 對應 MQTT payload 的 `meter_id`，例如 `MTR-0001` |
| name | text | 自訂名稱 |
| room_id | bigint UNIQUE → rooms.id | 目前所在房間；NULL 表示尚未分配。UNIQUE：一間房間只能有一個電表（未分配的電表可以有多個） |
| status | text NOT NULL DEFAULT 'unknown' | `online`、`offline`、`unknown`，由 MQTT status topic 更新 |
| last_seen_at | timestamptz | 最後收到該電表訊息的時間 |

### meter_readings　電力歷史紀錄

每收到一筆 MQTT telemetry 就寫入一列。欄位對應 [architecture.md](architecture.md#mqtt-資料格式由-emulator-發送) 的 payload。

| 欄位 | 型別 | 說明 |
|---|---|---|
| meter_id | bigint NOT NULL → meters.id | |
| ts | timestamptz NOT NULL | 量測時間（payload 的 `ts`） |
| voltage | real NOT NULL | V |
| current | real NOT NULL | A |
| power | real NOT NULL | kW |
| power_factor | real NOT NULL | |
| frequency | real NOT NULL | Hz |
| energy_total | numeric(14,3) NOT NULL | 累積度數 kWh |
| received_at | timestamptz NOT NULL DEFAULT now() | 寫入時間，可用來觀察收集延遲 |

主鍵為 `(meter_id, ts)`：

- **去重**：MQTT QoS 1 可能重送同一則訊息，收集服務用 `INSERT ... ON CONFLICT DO NOTHING` 寫入，同一電表同一時間只會留一筆。
- **查詢**：主鍵索引直接支援「某電表、某段時間」的查詢。
- 不另設流水號 id：資料量大（10 台 × 每 5 秒 ≈ 每天 17 萬筆、每年約 6,300 萬筆），複合主鍵比較省空間。
- 量測值用 `real`（4 bytes）精度已足夠；`energy_total` 要相減算用電，所以用 `numeric` 保持精確。

收集服務寫入時（實作見 `app/services/collector.py`，流程見 [architecture.md](architecture.md#收集服務mqtt--postgresql)）：

- 用 payload 的 `meter_id` 對應 `meters.serial_no` 找到電表；未登記的電表讀值不寫入，只記 log。
- 同時更新 `meters.last_seen_at`：只往後更新，且不更新 `updated_at`（每 5 秒一次，不算資料異動）。
- status topic 更新 `meters.status`，狀態有改變時才寫入（並更新 `updated_at`）。

## 關聯與刪除行為

| 關聯 | 類型 | 刪除行為 |
|---|---|---|
| users → room_occupancies | 1 對多 | RESTRICT：有入住紀錄的使用者不可刪除，改用 `is_active = false` |
| rooms → room_occupancies | 1 對多 | RESTRICT：有入住紀錄的房間不可刪除 |
| rooms → meters | 1 對 0..1 | SET NULL：刪除房間時電表保留，變成未分配 |
| meters → meter_readings | 1 對多 | RESTRICT：有讀值的電表不可刪除 |

使用者和房間之間沒有直接的外鍵，只透過 `room_occupancies` 連結，所以**刪除或停用使用者永遠不會影響房間**。

## 權限

| 角色 | 可以做的事 |
|---|---|
| admin | 管理所有使用者、房間、電表；辦理遷入遷出；把電表分配到房間 |
| member | **唯讀**：只能查看自己**目前入住中**（`move_out_at IS NULL`）的房間、房間的電表，以及該電表的所有用電資料（包含前租客期間）。遷出後就看不到。不能新增、修改、刪除房間、電表與遷入遷出紀錄 |

member 修改自己的個人資料與密碼，之後設計 API 時另外處理。

## 常見操作

**遷入**：新增一筆 `room_occupancies`，`move_out_at` 留空。房間已有人入住時會被 EXCLUDE 約束擋下。

**遷出**：把該筆紀錄的 `move_out_at` 設為遷出時間；需要的話把使用者的 `is_active` 設為 false。

**房間目前的租客**：

```sql
SELECT u.*
FROM room_occupancies o
JOIN users u ON u.id = o.user_id
WHERE o.room_id = :room_id AND o.move_out_at IS NULL;
```

**member 可查看的房間**：

```sql
SELECT r.*
FROM rooms r
JOIN room_occupancies o ON o.room_id = r.id AND o.move_out_at IS NULL
WHERE o.user_id = :user_id;
```

**每位租客入住期間的用電**：房間電表在入住期間內最後一筆減第一筆的 `energy_total`。

```sql
SELECT u.name, o.move_in_at, o.move_out_at,
       max(r.energy_total) - min(r.energy_total) AS kwh_used
FROM room_occupancies o
JOIN users u          ON u.id = o.user_id
JOIN meters m         ON m.room_id = o.room_id
JOIN meter_readings r ON r.meter_id = m.id
                     AND r.ts >= o.move_in_at
                     AND (o.move_out_at IS NULL OR r.ts < o.move_out_at)
WHERE o.room_id = :room_id
GROUP BY o.id, u.name, o.move_in_at, o.move_out_at
ORDER BY o.move_in_at;
```

## 設計備註與限制

- 主鍵使用 `bigint GENERATED ALWAYS AS IDENTITY`；時間一律用 `timestamptz`。
- `role`、`status` 用 `text` 加 CHECK，而不是 PostgreSQL enum：之後新增值只要修改 CHECK，migration 較單純。
- **租金只有目前的金額**：調整 `rooms.monthly_rent` 後，過去租客當時的租金不會保留。如果需要，可以在 `room_occupancies` 加 `monthly_rent`，遷入時從房間複製一份。
- **一位租客可以同時租多間房**：沒有限制。如果要限制，加上 `(user_id) WHERE move_out_at IS NULL` 的 unique index。
- **讀值歸屬看電表目前所在的房間**：不保留電表搬移紀錄，所以電表搬到別的房間後，舊讀值也會被算進新房間。如果之後會搬移電表，再考慮在讀值寫入時一併記錄當下的 `room_id`。
- **入住期間用電是近似值**：用期間內第一筆和最後一筆讀值相減，會少算遷入前最後一筆到期間內第一筆之間的用量。每 5 秒一筆，差距可以忽略。
- **度數倒退會算錯**：如果電表的 `energy_total` 被重設（例如模擬器刪除存檔），`max - min` 會算錯。之後需要時，改成逐筆相減並略過負值。
- **讀值資料量會持續成長**：之後可以依月份分割（partition）或改用 TimescaleDB，並決定原始資料的保留期限與每小時／每日彙總表（見 [roadmap.md](roadmap.md)）。

## Model 與 migration

資料表以 SQLAlchemy model 定義，用 Alembic 管理 schema 變更。

| 位置 | 內容 |
|---|---|
| `app/models/` | SQLAlchemy model：`User`、`Room`、`RoomOccupancy`、`Meter`、`MeterReading` |
| `app/config.py` | 資料庫連線 `DATABASE_URL`，可用 `backend/.env` 覆寫（見 `.env.example`） |
| `alembic/versions/` | migration 檔；第一個是 `create initial tables` |

常用指令（在 `backend/` 執行）：

```powershell
uv run alembic upgrade head                            # 套用所有 migration
uv run alembic revision --autogenerate -m "說明"       # 修改 model 後產生新的 migration
uv run alembic check                                   # 檢查 model 與資料庫是否一致
uv run alembic downgrade -1                            # 退回上一版
```

注意事項：

- **約束命名**：`app/models/base.py` 設定了與 PostgreSQL 預設一致的命名規則（例如 `users_pkey`、`meters_serial_no_key`），之後修改或刪除約束時才找得到。
- **autogenerate 不會產生的部分要手動補**：例如 extension（初始 migration 已手動加入 `CREATE EXTENSION btree_gist`）。產生 migration 後一定要打開檢查。
- **`alembic.ini` 只能用英文**：Alembic 在 Windows 上會用系統編碼（cp950）讀這個檔案，中文註解會造成解析錯誤。
- **`updated_at`**：透過 ORM 更新資料時會自動設為 `now()`；直接寫 SQL 更新時要自己設定。

## 參考 DDL

設計階段整理的 SQL，已在本機 PostgreSQL 17 上驗證。實際的 schema 以 Alembic migration 為準；兩者唯一的差別是 `room_occupancies` 的 CHECK 約束在 migration 中命名為 `room_occupancies_move_out_after_move_in_check`。

```sql
-- 需要 btree_gist：讓 EXCLUDE 約束能同時比較 room_id（=）與時間區間（&&）
CREATE EXTENSION IF NOT EXISTS btree_gist;

-- 使用者（租客與管理者）
CREATE TABLE users (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email         text        NOT NULL,
    password_hash text        NOT NULL,
    name          text        NOT NULL,
    phone         text,
    role          text        NOT NULL DEFAULT 'member' CHECK (role IN ('admin', 'member')),
    is_active     boolean     NOT NULL DEFAULT true,
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now()
);
-- email 不分大小寫不可重複
CREATE UNIQUE INDEX users_email_lower_key ON users (lower(email));

-- 房間（出租單位，由 admin 管理）
CREATE TABLE rooms (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name         text        NOT NULL UNIQUE,
    monthly_rent integer     NOT NULL CHECK (monthly_rent >= 0),
    description  text,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);

-- 遷入遷出紀錄
CREATE TABLE room_occupancies (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    room_id     bigint      NOT NULL REFERENCES rooms (id) ON DELETE RESTRICT,
    user_id     bigint      NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    move_in_at  timestamptz NOT NULL,
    move_out_at timestamptz,  -- NULL = 目前入住中
    note        text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    CHECK (move_out_at IS NULL OR move_out_at > move_in_at),
    -- 同一房間的入住期間不可重疊（同時只有一位租客）；move_out_at 為 NULL 視為一直延續
    CONSTRAINT room_occupancies_no_overlap
        EXCLUDE USING gist (room_id WITH =, tstzrange(move_in_at, move_out_at) WITH &&)
);
CREATE INDEX room_occupancies_user_id_idx ON room_occupancies (user_id);
CREATE INDEX room_occupancies_current_idx ON room_occupancies (room_id) WHERE move_out_at IS NULL;

-- 電表
CREATE TABLE meters (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    serial_no    text        NOT NULL UNIQUE,  -- 對應 MQTT payload 的 meter_id
    name         text,
    -- NULL = 尚未分配；UNIQUE：一間房間只有一個電表（多個 NULL 不衝突）
    room_id      bigint      UNIQUE REFERENCES rooms (id) ON DELETE SET NULL,
    status       text        NOT NULL DEFAULT 'unknown'
                             CHECK (status IN ('online', 'offline', 'unknown')),
    last_seen_at timestamptz,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);

-- 電力歷史紀錄（每筆 MQTT telemetry 一列）
CREATE TABLE meter_readings (
    meter_id     bigint        NOT NULL REFERENCES meters (id) ON DELETE RESTRICT,
    ts           timestamptz   NOT NULL,
    voltage      real          NOT NULL,
    current      real          NOT NULL,
    power        real          NOT NULL,
    power_factor real          NOT NULL,
    frequency    real          NOT NULL,
    energy_total numeric(14,3) NOT NULL,
    received_at  timestamptz   NOT NULL DEFAULT now(),
    PRIMARY KEY (meter_id, ts)
);
```
