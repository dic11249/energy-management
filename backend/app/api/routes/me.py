"""登入使用者自己的資料（租客專區）。"""

from fastapi import APIRouter

from app.api.deps import CurrentUser, TenantServiceDep
from app.core.response import ApiResponse, error_responses, ok
from app.schemas.tenant import TenantRoomOut

router = APIRouter(prefix="/me", tags=["me"], responses=error_responses(401, 403))


@router.get("/room", response_model=ApiResponse[TenantRoomOut])
async def get_my_room(user: CurrentUser, tenant: TenantServiceDep):
    """目前入住的房間、房間的電表與最新讀值，以及入住後的累積用電、本月用電與本月預估電費。

    沒有入住中的房間時 room 為 null；遷出後就看不到原本房間的資料。
    """
    return ok(await tenant.get_my_room(user))
