from collections.abc import Collection, Sequence
from datetime import datetime
from itertools import batched
from typing import Any

from sqlalchemy import select, true
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import Meter, MeterReading

# 一個 INSERT 最多幾列：asyncpg 每個陳述式最多 32767 個參數，每列 8 個欄位
_CHUNK_SIZE = 1000


class MeterReadingRepository:
    """電表讀值（時間序列）。資料量大，查詢一律限定電表與時間範圍，走主鍵 (meter_id, ts) 索引。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def bulk_insert(self, rows: Sequence[dict[str, Any]]) -> int:
        """批次寫入讀值，(meter_id, ts) 已存在的略過；回傳實際新增的筆數，不 commit。

        rows 的 key 為 MeterReading 的欄位名稱（received_at 可省略，預設 now()）。
        """
        inserted = 0
        for chunk in batched(rows, _CHUNK_SIZE):
            stmt = (
                insert(MeterReading).values(list(chunk))
                .on_conflict_do_nothing(index_elements=[MeterReading.meter_id, MeterReading.ts])
                .returning(MeterReading.meter_id)
            )
            inserted += len((await self.db.execute(stmt)).all())
        return inserted

    async def latest_by_meter(self, meter_ids: Collection[int]) -> dict[int, MeterReading]:
        """每台電表最新的一筆讀值；沒有讀值的電表不會出現在結果中。

        用 LATERAL 對每台電表各取一筆（主鍵索引反向掃描），讀值再多也只讀 N 列；
        DISTINCT ON 則會掃過全部讀值。
        """
        if not meter_ids:
            return {}
        latest = (
            select(MeterReading).where(MeterReading.meter_id == Meter.id)
            .order_by(MeterReading.ts.desc()).limit(1).lateral()
        )
        reading = aliased(MeterReading, latest)
        stmt = select(reading).select_from(Meter).join(latest, true()).where(Meter.id.in_(meter_ids))
        return {r.meter_id: r for r in await self.db.scalars(stmt)}

    async def list_between(self, meter_id: int, since: datetime, until: datetime,
                           limit: int) -> list[MeterReading]:
        """某電表 [since, until) 的讀值，依時間由舊到新；超過 limit 筆時只保留最新的 limit 筆。"""
        stmt = (
            select(MeterReading)
            .where(MeterReading.meter_id == meter_id, MeterReading.ts >= since, MeterReading.ts < until)
            .order_by(MeterReading.ts.desc()).limit(limit)
        )
        return list(reversed((await self.db.scalars(stmt)).all()))
