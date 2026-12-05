"""區間用電統計；限 admin。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime

from app.api.deps import UsageServiceDep, require_admin
from app.core.response import ApiResponse, error_responses, ok
from app.schemas.usage import Granularity, OccupancyUsage, UsageOut

router = APIRouter(
    prefix="/usage",
    tags=["usage"],
    dependencies=[Depends(require_admin)],
    responses=error_responses(401, 403),
)

Since = Annotated[AwareDatetime, Query(description="開始時間（含），需帶時區")]
Until = Annotated[AwareDatetime, Query(description="結束時間（不含），需帶時區；晚於現在時以現在計算")]
RoomIds = Annotated[list[int] | None, Query(alias="room_id", description="只算這些房間，可重複帶多個")]


@router.get("", response_model=ApiResponse[UsageOut], responses=error_responses(400))
async def get_usage(
    usage: UsageServiceDep,
    since: Since,
    until: Until,
    granularity: Annotated[Granularity, Query(description="依每小時、每日或每月切分")] = "day",
    room_ids: RoomIds = None,
):
    """區間用電：總用電、依時間切分的用電、各電表用電。

    區間用電 = 結束與開始時累積度數相減；度數倒退（電表重設）的區間以 0 計。
    不帶 room_id 時包含所有電表（含未分配到房間的）。
    """
    return ok(await usage.get_usage(since, until, granularity=granularity, room_ids=room_ids))


@router.get("/occupancies", response_model=ApiResponse[list[OccupancyUsage]], responses=error_responses(400))
async def get_occupancy_usage(
    usage: UsageServiceDep,
    since: Since,
    until: Until,
    room_ids: RoomIds = None,
    user_id: Annotated[int | None, Query(description="只列這位租客")] = None,
):
    """每位租客的入住期間用電：與查詢區間重疊的入住紀錄，計算重疊期間內房間電表的用電。"""
    return ok(await usage.get_occupancy_usage(since, until, room_ids=room_ids, user_id=user_id))
