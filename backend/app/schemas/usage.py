from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Granularity = Literal["hour", "day", "month"]


class UsageBucket(BaseModel):
    start: datetime
    end: datetime
    kwh: float


class MeterUsage(BaseModel):
    """單一電表在查詢區間的用電；房間是電表目前所在的房間。"""

    meter_id: int
    meter_serial_no: str
    room_id: int | None = Field(description="電表目前所在的房間；未分配為 null")
    room_name: str | None
    tenant_name: str | None = Field(description="房間目前的租客")
    kwh: float
    share: float = Field(description="占總用電的比例，0 ~ 1")


class UsageOut(BaseModel):
    since: datetime
    until: datetime = Field(description="實際計算的結束時間；晚於現在時改為現在")
    granularity: Granularity
    timezone: str = Field(description="每日、每月切分所用的時區")
    total_kwh: float
    meter_count: int = Field(description="納入計算的電表數")
    series: list[UsageBucket] = Field(description="依 granularity 切分的用電；頭尾可能是不完整的區間")
    meters: list[MeterUsage] = Field(description="各電表的用電，由多到少")


class OccupancyUsage(BaseModel):
    """一筆入住紀錄在查詢區間內的用電。"""

    occupancy_id: int
    room_id: int
    room_name: str
    user_id: int
    tenant_name: str
    move_in_at: datetime
    move_out_at: datetime | None = Field(description="null 表示仍入住中")
    start: datetime = Field(description="計算起點：遷入時間與查詢開始時間較晚者")
    end: datetime = Field(description="計算終點：遷出時間、查詢結束時間與現在三者最早者")
    meter_serial_no: str | None = Field(description="房間目前的電表；沒有電表時為 null")
    kwh: float | None = Field(description="期間用電；房間沒有電表時為 null")
