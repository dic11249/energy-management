# Smart Meter Emulator

模擬多台智慧電表，定期把用電讀值發送到 MQTT broker。

## 執行

先在上層目錄啟動 broker：`docker compose up -d`

```powershell
cd emulator
uv run emulator
```

設定可用環境變數或 `.env` 覆寫（見 `.env.example`）。

觀察訊息：

```powershell
docker exec em-mqtt mosquitto_sub -t "energy/meters/#" -v
```

## Topics

| Topic | 內容 | QoS | Retain |
|---|---|---|---|
| `energy/meters/{meter_id}/telemetry` | JSON 讀值 | 1 | 否 |
| `energy/meters/{meter_id}/status` | `online` / `offline`（斷線由 Last Will 發出 `offline`） | 1 | 是 |

`meter_id`：`MTR-0001` ~ `MTR-0010`

## Telemetry payload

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
| `voltage` | V | 220 ± 3% |
| `current` | A | `power*1000 / (voltage*power_factor)` |
| `power` | kW | 有功功率（見下方住戶用電模型） |
| `power_factor` | — | 0.85–0.99 |
| `frequency` | Hz | 60 ± 0.05 |
| `energy_total` | kWh | 累積用電，只增不減 |

## 住戶用電模型

`power` = 待機用電 + 日常活動用電 + 家電事件

| 組成 | 說明 |
|---|---|
| 待機用電 | 常開設備 0.05–0.15 kW，加上冰箱壓縮機循環（0.12 kW，開 15 分 / 關 25 分） |
| 日常活動 | 平日曲線（早晚尖峰、白天外出）/ 假日曲線（白天在家，用電 ×1.15）× 季節係數（7–8 月 ×1.7）× 緩慢漂移的雜訊 |
| 家電事件 | 依時段隨機啟動：電鍋、微波爐、吹風機、快煮壺、洗衣機；部分住戶有電熱水器（30%）、洗碗機（15%） |

每戶的目標用電為春秋季平日 7–16 度/天，模擬結果約為：

| 月份 | 每戶每月 | 凌晨（03 時） | 晚上（20 時） | 尖峰 |
|---|---|---|---|---|
| 11 月 | 240–490 度 | 0.2–0.3 kW | 0.6–1.5 kW | 3–5 kW |
| 7 月 | 340–760 度 | 0.2–0.4 kW | 0.8–2.4 kW | 3–5.5 kW |

每台電表以 `meter_id` 作隨機種子，住戶特性（目標用電、擁有的家電、起始度數）每次執行都相同。

## 累積度數存檔

每次發送後會把各電表的 `energy_total` 寫入 `state/meters.json`（位置可用 `STATE_FILE` 調整），下次啟動時從存檔的數字接續，重啟後度數不會倒退。

- 停機期間不會補計用電，重啟後直接從停機前的度數繼續。
- 存檔裡沒有的電表（例如調大 `METER_COUNT` 新增的）使用隨機起始度數。
- 想讓所有電表回到起始度數：停止模擬器後刪除 `state/meters.json`。
