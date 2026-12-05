from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.collector.messages import CollectorMessage, StatusUpdate, Telemetry
from app.repositories import MeterReadingRepository, MeterRepository


@dataclass
class BatchResult:
    """一批訊息的寫入結果，給收集服務記 log 用。"""

    inserted: int = 0  # 新增的讀值筆數
    duplicates: int = 0  # 已存在而略過的讀值（QoS 1 重送）
    unknown_serials: set[str] = field(default_factory=set)  # 未登記的電表序號


class CollectorService:
    """把 MQTT 收到的電表訊息寫入資料庫，一批訊息一個交易。

    - 未登記的電表（meters 沒有該序號）不寫入，序號放在結果中讓呼叫端記 log
    - 讀值以 (meter_id, ts) 去重：同一批內重複的先去掉，資料庫已有的由 ON CONFLICT 略過
    - last_seen_at：該電表本批最晚的收到時間；retained 的 status 訊息不算
    - status：同一批同一電表以最後一則為準
    """

    def __init__(self, db: AsyncSession, meters: MeterRepository, readings: MeterReadingRepository) -> None:
        self.db = db  # 只用來 commit；資料存取一律透過 repository
        self.meters = meters
        self.readings = readings

    async def save_batch(self, messages: Sequence[CollectorMessage]) -> BatchResult:
        result = BatchResult()
        if not messages:
            return result

        ids = await self.meters.get_ids_by_serials({m.serial_no for m in messages})
        result.unknown_serials = {m.serial_no for m in messages if m.serial_no not in ids}

        rows: dict[tuple[int, datetime], dict] = {}
        seen: dict[int, datetime] = {}
        statuses: dict[int, str] = {}
        for msg in messages:
            meter_id = ids.get(msg.serial_no)
            if meter_id is None:
                continue
            if isinstance(msg, Telemetry):
                # 同一批內重複的讀值保留第一筆
                rows.setdefault((meter_id, msg.ts), {
                    "meter_id": meter_id, "ts": msg.ts, "voltage": msg.voltage, "current": msg.current,
                    "power": msg.power, "power_factor": msg.power_factor, "frequency": msg.frequency,
                    "energy_total": msg.energy_total, "received_at": msg.received_at,
                })
            elif isinstance(msg, StatusUpdate):
                statuses[meter_id] = msg.status
                if msg.retained:
                    continue
            seen[meter_id] = max(seen.get(meter_id, msg.received_at), msg.received_at)

        telemetry_count = sum(isinstance(m, Telemetry) and m.serial_no in ids for m in messages)
        result.inserted = await self.readings.bulk_insert(list(rows.values()))
        result.duplicates = telemetry_count - result.inserted
        await self.meters.touch_last_seen(seen)
        await self.meters.set_statuses(statuses)
        await self.db.commit()
        return result
