"""Repository：只負責資料存取，不含業務規則。

規則：
- 不 commit，只 flush；交易何時 commit 由 service 決定，
  多張表的寫入（例如遷入）才能包在同一個交易裡
- 找不到資料回傳 None，不丟業務例外；要不要回 404 由 service 決定
- 需要 relationship 時，在 repository 方法中用 selectinload 預先載入（非同步不能延遲載入）
"""

from app.repositories.meter import MeterRepository
from app.repositories.meter_reading import MeterReadingRepository
from app.repositories.occupancy import OccupancyRepository
from app.repositories.room import RoomRepository
from app.repositories.user import UserRepository

__all__ = ["MeterReadingRepository", "MeterRepository", "OccupancyRepository", "RoomRepository", "UserRepository"]
