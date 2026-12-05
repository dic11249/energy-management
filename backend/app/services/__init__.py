"""Service：業務規則與交易邊界。

- 透過 repository 存取資料，不直接寫查詢
- 違反業務規則時丟出 app.core.exceptions 的例外（NotFoundError、ConflictError 等）
- 決定何時 commit
"""

from app.services.auth import AuthService
from app.services.collector import BatchResult, CollectorService
from app.services.dashboard import DashboardService
from app.services.meter import MeterService
from app.services.occupancy import OccupancyService
from app.services.room import RoomService
from app.services.tenant import TenantService
from app.services.usage import UsageService
from app.services.user import UserService

__all__ = ["AuthService", "BatchResult", "CollectorService", "DashboardService", "MeterService", "OccupancyService", "RoomService", "TenantService", "UsageService", "UserService"]
