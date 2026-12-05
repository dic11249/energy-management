"""區間用電的共用計算：儀表板與用電統計都用這裡的規則。

區間用電 = 區間結束時的累積度數 - 開始時的累積度數（度數由 MeterReadingRepository.energy_at 取得）。
度數倒退（電表重設）的區間以 0 計，不會出現負數。
"""

from collections.abc import Collection, Mapping
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

type EnergyMap = Mapping[int, Mapping[datetime, Decimal]]  # {meter_id: {時間點: 累積度數}}
type Granularity = Literal["hour", "day", "month"]


def meter_usage(at: Mapping[datetime, Decimal], start: datetime, end: datetime) -> Decimal:
    """單一電表在 [start, end) 的用電；缺少任一端的度數時為 0。"""
    if start in at and end in at:
        return max(Decimal(0), at[end] - at[start])
    return Decimal(0)


def usage_between(energy: EnergyMap, start: datetime, end: datetime,
                  meter_ids: Collection[int] | None = None) -> Decimal:
    """[start, end) 的用電加總；meter_ids 為 None 時加總全部電表。"""
    return sum(
        (meter_usage(at, start, end) for meter_id, at in energy.items()
         if meter_ids is None or meter_id in meter_ids),
        Decimal(0),
    )


def _floor(t: datetime, granularity: Granularity) -> datetime:
    t = t.replace(minute=0, second=0, microsecond=0)
    if granularity in ("day", "month"):
        t = t.replace(hour=0)
    if granularity == "month":
        t = t.replace(day=1)
    return t


def _next(t: datetime, granularity: Granularity) -> datetime:
    if granularity == "hour":
        return t + timedelta(hours=1)
    if granularity == "day":
        # 用 replace 而不是加 24 小時：有日光節約時間的時區，一天不一定是 24 小時
        return (t.replace(tzinfo=None) + timedelta(days=1)).replace(tzinfo=t.tzinfo)
    return t.replace(year=t.year + t.month // 12, month=t.month % 12 + 1)


def bucket_boundaries(since: datetime, until: datetime, granularity: Granularity, tz: ZoneInfo) -> list[datetime]:
    """把 [since, until) 依時區切成每小時／每日／每月的區間，回傳所有切分點（含頭尾）。

    頭尾不在整點、整天、月初時，第一段與最後一段是不完整的區間。
    """
    since = since.astimezone(tz)
    until = until.astimezone(tz)
    points = [since]
    t = _next(_floor(since, granularity), granularity)
    while t < until:
        points.append(t)
        t = _next(t, granularity)
    points.append(until)
    return points


def count_buckets(since: datetime, until: datetime, granularity: Granularity) -> int:
    """估計區間數量（用來在查詢前擋下太長的區間，不必真的產生切分點）。"""
    seconds = (until - since).total_seconds()
    per_bucket = {"hour": 3600, "day": 86400, "month": 28 * 86400}[granularity]
    return int(seconds // per_bucket) + 2
