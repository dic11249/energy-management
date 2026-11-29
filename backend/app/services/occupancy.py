from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.models import RoomOccupancy
from app.repositories import OccupancyRepository, RoomRepository, UserRepository
from app.schemas.occupancy import MoveIn, MoveOut

# 容許前端時鐘比伺服器快一點，「現在」送出的時間不會被誤判為未來
CLOCK_SKEW = timedelta(minutes=5)


def _fmt(dt: datetime) -> str:
    return dt.astimezone().strftime("%Y-%m-%d %H:%M")


class OccupancyService:
    """遷入遷出（admin）。

    規則：
    - 只有啟用中的租客（member）可以遷入
    - 同一房間同時只有一位租客；同一位租客同時只住一間房間
    - 同一房間的入住期間不可重疊（補登歷史紀錄也檢查；資料庫的 EXCLUDE 約束是最後一道防線）
    - 時間不可晚於現在；遷出時間必須晚於遷入時間
    """

    def __init__(self, db: AsyncSession, occupancies: OccupancyRepository,
                 rooms: RoomRepository, users: UserRepository) -> None:
        self.db = db  # 只用來 commit；資料存取一律透過 repository
        self.occupancies = occupancies
        self.rooms = rooms
        self.users = users

    async def list_occupancies(self, *, room_id: int | None = None, user_id: int | None = None,
                               current: bool | None = None) -> Sequence[RoomOccupancy]:
        return await self.occupancies.list_with_details(room_id=room_id, user_id=user_id, current=current)

    async def get_occupancy(self, occupancy_id: int) -> RoomOccupancy:
        """取得紀錄；不存在 404。"""
        occ = await self.occupancies.get_with_details(occupancy_id)
        if occ is None:
            raise NotFoundError("找不到遷入遷出紀錄")
        return occ

    @staticmethod
    def _check_not_future(dt: datetime, label: str) -> None:
        if dt > datetime.now(UTC) + CLOCK_SKEW:
            raise BadRequestError(f"{label}不可晚於現在")

    async def move_in(self, data: MoveIn) -> RoomOccupancy:
        """辦理遷入；不帶 move_out_at 為目前入住，帶的話為補登歷史紀錄。

        房間或租客不存在、時間不合理、對象不是啟用中的租客 400；
        房間已有租客、租客已入住其他房間、與既有紀錄期間重疊 409。
        """
        move_in_at = data.move_in_at or datetime.now(UTC)
        move_out_at = data.move_out_at
        self._check_not_future(move_in_at, "遷入時間")
        if move_out_at is not None:
            self._check_not_future(move_out_at, "遷出時間")
            if move_out_at <= move_in_at:
                raise BadRequestError("遷出時間必須晚於遷入時間")

        room = await self.rooms.get(data.room_id)
        if room is None:
            raise BadRequestError("房間不存在")
        user = await self.users.get(data.user_id)
        if user is None:
            raise BadRequestError("使用者不存在")
        if user.role != "member":
            raise BadRequestError("只有租客（member）可以辦理遷入")

        if move_out_at is None:
            # 目前入住：帳號必須啟用，且房間空著、租客沒有住在其他房間
            if not user.is_active:
                raise BadRequestError(f"{user.name} 的帳號已停用，請先啟用")
            current = await self.occupancies.get_current_by_room(room.id)
            if current is not None:
                raise ConflictError(f"房間 {room.name} 目前已有租客 {current.user.name}，請先辦理遷出")
            elsewhere = await self.occupancies.get_current_by_user(user.id)
            if elsewhere is not None:
                raise ConflictError(f"{user.name} 目前已入住房間 {elsewhere.room.name}，請先辦理遷出")

        overlap = await self.occupancies.find_overlap(room.id, move_in_at, move_out_at)
        if overlap is not None:
            period = f"{_fmt(overlap.move_in_at)} ~ {_fmt(overlap.move_out_at) if overlap.move_out_at else '現在'}"
            raise ConflictError(f"房間 {room.name} 在 {period} 已有租客 {overlap.user.name}，期間不可重疊")

        occ = await self.occupancies.add(RoomOccupancy(
            room_id=room.id, user_id=user.id, move_in_at=move_in_at, move_out_at=move_out_at,
            note=data.note or None,
        ))
        await self.db.commit()
        return await self.get_occupancy(occ.id)

    async def move_out(self, occupancy_id: int, data: MoveOut) -> RoomOccupancy:
        """辦理遷出；不存在 404，已遷出 409，時間不合理 400。可同時停用租客帳號。"""
        occ = await self.get_occupancy(occupancy_id)
        if occ.move_out_at is not None:
            raise ConflictError(f"此紀錄已於 {_fmt(occ.move_out_at)} 遷出")

        move_out_at = data.move_out_at or datetime.now(UTC)
        self._check_not_future(move_out_at, "遷出時間")
        if move_out_at <= occ.move_in_at:
            raise BadRequestError(f"遷出時間必須晚於遷入時間（{_fmt(occ.move_in_at)}）")

        occ.move_out_at = move_out_at
        if data.note:
            occ.note = data.note
        if data.deactivate_user:
            occ.user.is_active = False
        await self.db.commit()
        return await self.get_occupancy(occupancy_id)
