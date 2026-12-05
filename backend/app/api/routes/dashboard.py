"""首頁儀表板；限 admin。"""

from fastapi import APIRouter, Depends

from app.api.deps import DashboardServiceDep, require_admin
from app.core.response import ApiResponse, error_responses, ok
from app.schemas.dashboard import DashboardOut

router = APIRouter(
    prefix="/dashboard",
    tags=["dashboard"],
    dependencies=[Depends(require_admin)],
    responses=error_responses(401, 403),
)


@router.get("", response_model=ApiResponse[DashboardOut])
async def get_dashboard(dashboard: DashboardServiceDep):
    """房間、電表、租客數量，目前總功率，今日／昨日／本月／上月用電，最近 24 小時與本月每日用電，
    各房間本月用電，以及需要注意的電表。"""
    return ok(await dashboard.get_dashboard())
