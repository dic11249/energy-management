from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.dashboard import HourlyUsage
from app.schemas.meter import MeterReadingOut, MeterStatus


class TenantRoom(BaseModel):
    id: int
    name: str
    monthly_rent: int
    description: str | None


class TenantMeter(BaseModel):
    serial_no: str
    status: MeterStatus
    last_seen_at: datetime | None
    latest_reading: MeterReadingOut | None


class TenantUsage(BaseModel):
    """租客自己的用電；只計算入住後的部分。"""

    total_kwh: float = Field(description="遷入至今的累積用電")
    rate: float = Field(description="電費單價（元／度）")
    month_start: datetime = Field(description="本月計算起點：本月 1 日 0 時，或遷入時間（較晚者）")
    month_end: datetime = Field(description="下個月 1 日 0 時")
    this_month_kwh: float = Field(description="本月至今用電")
    this_month_cost: float = Field(description="本月至今電費 = 本月至今用電 × 單價")
    projected_month_kwh: float | None = Field(
        description="依目前用電速度推估整月用電；本月經過不到 1 小時時為 null")
    projected_month_cost: float | None = Field(description="本月預估電費 = 推估整月用電 × 單價")
    today_hourly: list[HourlyUsage] = Field(
        description="今天 0 時起每小時用電，到目前這個小時為止（最後一筆尚未結束）；遷入前的時段為 0")


class TenantRoomOut(BaseModel):
    """租客目前入住的房間；沒有入住中的房間時 room 為 null，其他欄位也都是 null。"""

    room: TenantRoom | None
    move_in_at: datetime | None
    meter: TenantMeter | None = Field(description="房間的電表；房間沒有電表時為 null")
    usage: TenantUsage | None = Field(description="用電統計；房間沒有電表時為 null")
