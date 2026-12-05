"""路由共用的依賴注入。

組裝順序：session → repository → service，例如
DbSession → UserRepository → AuthService。路由只需要宣告要用的 service。
"""

from typing import Annotated

from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer

from app.config import settings
from app.core.exceptions import ForbiddenError
from app.db import DbSession
from app.models import User
from app.repositories import (
    MeterReadingRepository,
    MeterRepository,
    OccupancyRepository,
    RoomRepository,
    UserRepository,
)
from app.services import (
    AuthService,
    DashboardService,
    MeterService,
    OccupancyService,
    RoomService,
    TenantService,
    UsageService,
    UserService,
)

# ---------- repository ----------


def get_user_repo(db: DbSession) -> UserRepository:
    return UserRepository(db)


UserRepo = Annotated[UserRepository, Depends(get_user_repo)]


def get_room_repo(db: DbSession) -> RoomRepository:
    return RoomRepository(db)


RoomRepo = Annotated[RoomRepository, Depends(get_room_repo)]


def get_meter_repo(db: DbSession) -> MeterRepository:
    return MeterRepository(db)


MeterRepo = Annotated[MeterRepository, Depends(get_meter_repo)]


def get_occupancy_repo(db: DbSession) -> OccupancyRepository:
    return OccupancyRepository(db)


OccupancyRepo = Annotated[OccupancyRepository, Depends(get_occupancy_repo)]

# ---------- service ----------


def get_auth_service(users: UserRepo) -> AuthService:
    return AuthService(users)


def get_user_service(db: DbSession, users: UserRepo) -> UserService:
    return UserService(db, users)


def get_room_service(db: DbSession, rooms: RoomRepo) -> RoomService:
    return RoomService(db, rooms)


def get_meter_service(db: DbSession, meters: MeterRepo, rooms: RoomRepo) -> MeterService:
    return MeterService(db, meters, rooms, MeterReadingRepository(db))


def get_dashboard_service(db: DbSession, meters: MeterRepo, rooms: RoomRepo) -> DashboardService:
    return DashboardService(rooms, meters, MeterReadingRepository(db), timezone=settings.timezone)


def get_usage_service(db: DbSession, meters: MeterRepo, rooms: RoomRepo,
                      occupancies: OccupancyRepo) -> UsageService:
    return UsageService(rooms, meters, occupancies, MeterReadingRepository(db), timezone=settings.timezone)


def get_tenant_service(db: DbSession, occupancies: OccupancyRepo, rooms: RoomRepo) -> TenantService:
    return TenantService(occupancies, rooms, MeterReadingRepository(db), timezone=settings.timezone,
                         rate=settings.electricity_rate)


def get_occupancy_service(db: DbSession, occupancies: OccupancyRepo, rooms: RoomRepo,
                          users: UserRepo) -> OccupancyService:
    return OccupancyService(db, occupancies, rooms, users)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
UserServiceDep = Annotated[UserService, Depends(get_user_service)]
RoomServiceDep = Annotated[RoomService, Depends(get_room_service)]
MeterServiceDep = Annotated[MeterService, Depends(get_meter_service)]
DashboardServiceDep = Annotated[DashboardService, Depends(get_dashboard_service)]
UsageServiceDep = Annotated[UsageService, Depends(get_usage_service)]
TenantServiceDep = Annotated[TenantService, Depends(get_tenant_service)]
OccupancyServiceDep = Annotated[OccupancyService, Depends(get_occupancy_service)]

# ---------- 登入使用者與權限 ----------

# tokenUrl 是 Swagger「Authorize」按鈕用來登入的路徑。
# auto_error=False：沒帶 token 時不讓 FastAPI 自己丟錯，改由 AuthService 丟出統一格式的 401
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token", auto_error=False)


async def get_current_user(
    auth: AuthServiceDep, token: Annotated[str | None, Depends(oauth2_scheme)]
) -> User:
    """從 Authorization: Bearer <token> 取得目前登入的使用者。"""
    return await auth.get_user_by_token(token)


CurrentUser = Annotated[User, Depends(get_current_user)]


async def require_admin(user: CurrentUser) -> User:
    """只允許 admin；member 會得到 403。"""
    if user.role != "admin":
        raise ForbiddenError("需要管理者權限")
    return user


AdminUser = Annotated[User, Depends(require_admin)]
