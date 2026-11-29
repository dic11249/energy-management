"""房間管理；全部路由限 admin。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import RoomServiceDep, require_admin
from app.core.response import ApiResponse, error_responses, ok
from app.schemas.room import RoomCreate, RoomOut, RoomUpdate

router = APIRouter(
    prefix="/rooms",
    tags=["rooms"],
    dependencies=[Depends(require_admin)],
    responses=error_responses(401, 403),
)


@router.get("", response_model=ApiResponse[list[RoomOut]])
async def list_rooms(
    rooms: RoomServiceDep,
    q: Annotated[str | None, Query(max_length=50, description="搜尋房間名稱或說明")] = None,
):
    """房間列表，含電表與目前租客，依名稱排序。"""
    return ok([RoomOut.from_room(r) for r in await rooms.list_rooms(q)])


@router.get("/{room_id}", response_model=ApiResponse[RoomOut], responses=error_responses(404))
async def get_room(room_id: int, rooms: RoomServiceDep):
    """取得單一房間。"""
    return ok(RoomOut.from_room(await rooms.get_room(room_id)))


@router.post("", response_model=ApiResponse[RoomOut], status_code=status.HTTP_201_CREATED,
             responses=error_responses(409))
async def create_room(data: RoomCreate, rooms: RoomServiceDep):
    """新增房間；名稱不可重複。"""
    return ok(RoomOut.from_room(await rooms.create_room(data)), "房間已新增")


@router.patch("/{room_id}", response_model=ApiResponse[RoomOut], responses=error_responses(404, 409))
async def update_room(room_id: int, data: RoomUpdate, rooms: RoomServiceDep):
    """修改房間；只更新有帶的欄位。"""
    return ok(RoomOut.from_room(await rooms.update_room(room_id, data)), "房間已更新")


@router.delete("/{room_id}", response_model=ApiResponse[None], responses=error_responses(404, 409))
async def delete_room(room_id: int, rooms: RoomServiceDep):
    """刪除房間；有入住紀錄（含已遷出）的房間不可刪除，安裝的電表會變成未分配。"""
    await rooms.delete_room(room_id)
    return ok(None, "房間已刪除")
