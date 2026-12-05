"""電表管理；全部路由限 admin。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from pydantic import AwareDatetime

from app.api.deps import MeterServiceDep, require_admin
from app.core.response import ApiResponse, error_responses, ok
from app.models import Meter, MeterReading
from app.schemas.meter import MeterCreate, MeterOut, MeterReadingOut, MeterStatus, MeterUpdate

router = APIRouter(
    prefix="/meters",
    tags=["meters"],
    dependencies=[Depends(require_admin)],
    responses=error_responses(401, 403),
)


@router.get("", response_model=ApiResponse[list[MeterOut]])
async def list_meters(
    meters: MeterServiceDep,
    q: Annotated[str | None, Query(max_length=50, description="搜尋序號、名稱或房間名稱")] = None,
    status_: Annotated[MeterStatus | None, Query(alias="status", description="依連線狀態篩選")] = None,
    assigned: Annotated[bool | None, Query(description="true：已分配到房間；false：未分配")] = None,
):
    """電表列表，含安裝的房間與最新一筆讀值，依序號排序。"""
    found = await meters.list_meters(keyword=q, status=status_, assigned=assigned)
    latest = await meters.latest_readings(found)
    return ok([_meter_out(m, latest.get(m.id)) for m in found])


@router.get("/{meter_id}", response_model=ApiResponse[MeterOut], responses=error_responses(404))
async def get_meter(meter_id: int, meters: MeterServiceDep):
    """取得單一電表，含最新一筆讀值。"""
    meter = await meters.get_meter(meter_id)
    latest = await meters.latest_readings([meter])
    return ok(_meter_out(meter, latest.get(meter.id)))


@router.get("/{meter_id}/readings", response_model=ApiResponse[list[MeterReadingOut]],
            responses=error_responses(400, 404))
async def list_readings(
    meter_id: int,
    meters: MeterServiceDep,
    since: Annotated[AwareDatetime | None, Query(description="開始時間（含），需帶時區；預設 until 前 30 分鐘")] = None,
    until: Annotated[AwareDatetime | None, Query(description="結束時間（不含），需帶時區；預設現在")] = None,
    limit: Annotated[int, Query(ge=1, le=5000, description="最多回傳幾筆；超過時保留最新的")] = 2000,
):
    """電表的歷史讀值，依時間由舊到新；區間最多 7 天。"""
    found = await meters.list_readings(meter_id, since=since, until=until, limit=limit)
    return ok([MeterReadingOut.model_validate(r) for r in found])


@router.post("", response_model=ApiResponse[MeterOut], status_code=status.HTTP_201_CREATED,
             responses=error_responses(400, 409))
async def create_meter(data: MeterCreate, meters: MeterServiceDep):
    """新增電表，可同時分配到房間；序號不可重複，一間房間只能有一個電表。"""
    return ok(MeterOut.model_validate(await meters.create_meter(data)), "電表已新增")


@router.patch("/{meter_id}", response_model=ApiResponse[MeterOut], responses=error_responses(400, 404, 409))
async def update_meter(meter_id: int, data: MeterUpdate, meters: MeterServiceDep):
    """修改電表或分配房間；只更新有帶的欄位，room_id 傳 null 改為未分配。"""
    return ok(MeterOut.model_validate(await meters.update_meter(meter_id, data)), "電表已更新")


def _meter_out(meter: Meter, latest: MeterReading | None) -> MeterOut:
    out = MeterOut.model_validate(meter)
    out.latest_reading = MeterReadingOut.model_validate(latest) if latest else None
    return out


@router.delete("/{meter_id}", response_model=ApiResponse[None], responses=error_responses(404, 409))
async def delete_meter(meter_id: int, meters: MeterServiceDep):
    """刪除電表；已有用電紀錄的電表不可刪除。"""
    await meters.delete_meter(meter_id)
    return ok(None, "電表已刪除")
