"""遷入遷出；全部路由限 admin。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import OccupancyServiceDep, require_admin
from app.core.response import ApiResponse, error_responses, ok
from app.schemas.occupancy import MoveIn, MoveOut, OccupancyOut

router = APIRouter(
    prefix="/occupancies",
    tags=["occupancies"],
    dependencies=[Depends(require_admin)],
    responses=error_responses(401, 403),
)


@router.get("", response_model=ApiResponse[list[OccupancyOut]])
async def list_occupancies(
    occupancies: OccupancyServiceDep,
    room_id: Annotated[int | None, Query(description="只列這間房間的紀錄")] = None,
    user_id: Annotated[int | None, Query(description="只列這位租客的紀錄")] = None,
    current: Annotated[bool | None, Query(description="true：入住中；false：已遷出")] = None,
):
    """遷入遷出紀錄，最新遷入的在前。"""
    found = await occupancies.list_occupancies(room_id=room_id, user_id=user_id, current=current)
    return ok([OccupancyOut.model_validate(o) for o in found])


@router.get("/{occupancy_id}", response_model=ApiResponse[OccupancyOut], responses=error_responses(404))
async def get_occupancy(occupancy_id: int, occupancies: OccupancyServiceDep):
    """取得單一紀錄。"""
    return ok(OccupancyOut.model_validate(await occupancies.get_occupancy(occupancy_id)))


@router.post("", response_model=ApiResponse[OccupancyOut], status_code=status.HTTP_201_CREATED,
             responses=error_responses(400, 409))
async def move_in(data: MoveIn, occupancies: OccupancyServiceDep):
    """辦理遷入。

    不帶 `move_out_at` 為目前入住：房間必須空著、租客沒有住在其他房間、帳號必須啟用。
    帶 `move_out_at` 為補登已遷出的歷史紀錄：只檢查期間不與該房間其他紀錄重疊。
    """
    occ = await occupancies.move_in(data)
    message = "已補登入住紀錄" if occ.move_out_at else "已辦理遷入"
    return ok(OccupancyOut.model_validate(occ), message)


@router.post("/{occupancy_id}/move-out", response_model=ApiResponse[OccupancyOut],
             responses=error_responses(400, 404, 409))
async def move_out(occupancy_id: int, data: MoveOut, occupancies: OccupancyServiceDep):
    """辦理遷出；可同時停用租客帳號。"""
    return ok(OccupancyOut.model_validate(await occupancies.move_out(occupancy_id, data)), "已辦理遷出")
