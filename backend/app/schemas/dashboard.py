from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class EnergySummary(BaseModel):
    """全部電表的用電度數（kWh）。"""

    today: float
    yesterday: float
    this_month: float = Field(description="本月 1 日 0 時到現在")
    last_month: float = Field(description="上個月整月")


class HourlyUsage(BaseModel):
    start: datetime = Field(description="該小時的開始時間；最後一筆是目前這個小時（尚未結束）")
    kwh: float


class DailyUsage(BaseModel):
    date: date
    kwh: float


class RoomUsage(BaseModel):
    room_id: int
    room_name: str
    tenant_name: str | None = Field(description="目前租客；空房為 null")
    meter_serial_no: str
    meter_status: Literal["online", "offline", "unknown"]
    power_kw: float | None = Field(description="目前功率；電表離線或讀值過舊時為 null")
    this_month_kwh: float


class MeterAlert(BaseModel):
    """已分配到房間、但需要注意的電表。"""

    meter_id: int
    serial_no: str
    room_name: str
    reason: Literal["offline", "stale", "no_data"] = Field(
        description="offline：離線；stale：在線但超過 60 秒沒有新讀值；no_data：從未收到讀值")
    last_seen_at: datetime | None


class DashboardOut(BaseModel):
    generated_at: datetime
    timezone: str = Field(description="今日、本月與每小時、每日切分所用的時區")
    rooms_total: int
    rooms_occupied: int
    tenants_active: int = Field(description="目前入住中的租客人數")
    meters_total: int
    meters_online: int
    meters_offline: int
    meters_unassigned: int
    power_kw: float = Field(description="目前總功率：在線且 60 秒內有讀值的電表加總")
    energy: EnergySummary
    hourly: list[HourlyUsage] = Field(description="最近 24 小時，每小時用電")
    daily: list[DailyUsage] = Field(description="本月每日用電，到今天為止")
    room_usage: list[RoomUsage] = Field(description="有安裝電表的房間，依本月用電由多到少")
    alerts: list[MeterAlert]
