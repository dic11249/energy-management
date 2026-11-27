from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Base


class BaseRepository[ModelT: Base]:
    """各 repository 共用的基本操作；其他查詢請在子類別寫成有業務意義的方法。"""

    model: type[ModelT]

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get(self, id_: int) -> ModelT | None:
        """以主鍵取得一筆；不存在時回傳 None。"""
        return await self.db.get(self.model, id_)

    async def add(self, obj: ModelT) -> ModelT:
        """新增一筆並 flush（取得 id 與資料庫預設值），不 commit。"""
        self.db.add(obj)
        await self.db.flush()
        return obj
