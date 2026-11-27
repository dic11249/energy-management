"""資料表 model；在這裡匯入全部 model，Alembic 才能從 Base.metadata 看到所有資料表。"""

from app.models.base import Base
from app.models.meter import Meter, MeterReading
from app.models.room import Room, RoomOccupancy
from app.models.user import User

__all__ = ["Base", "Meter", "MeterReading", "Room", "RoomOccupancy", "User"]
