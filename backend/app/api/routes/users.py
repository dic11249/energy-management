"""使用者管理；全部路由限 admin。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import AdminUser, UserServiceDep, require_admin
from app.core.response import ApiResponse, error_responses, ok
from app.schemas.user import PasswordReset, Role, UserCreate, UserDetailOut, UserUpdate

router = APIRouter(
    prefix="/users",
    tags=["users"],
    dependencies=[Depends(require_admin)],
    responses=error_responses(401, 403),
)


@router.get("", response_model=ApiResponse[list[UserDetailOut]])
async def list_users(
    users: UserServiceDep,
    q: Annotated[str | None, Query(max_length=100, description="搜尋姓名、Email 或電話")] = None,
    role: Annotated[Role | None, Query(description="依角色篩選")] = None,
    is_active: Annotated[bool | None, Query(description="依啟用狀態篩選")] = None,
):
    """使用者列表，含目前入住房間，依建立順序排列。"""
    found = await users.list_users(keyword=q, role=role, is_active=is_active)
    return ok([UserDetailOut.from_user(u) for u in found])


@router.get("/{user_id}", response_model=ApiResponse[UserDetailOut], responses=error_responses(404))
async def get_user(user_id: int, users: UserServiceDep):
    """取得單一使用者。"""
    return ok(UserDetailOut.from_user(await users.get_user(user_id)))


@router.post("", response_model=ApiResponse[UserDetailOut], status_code=status.HTTP_201_CREATED,
             responses=error_responses(400, 409))
async def create_user(data: UserCreate, users: UserServiceDep):
    """新增使用者；Email 不分大小寫不可重複，密碼至少 8 個字元。"""
    user = await users.create_user(**data.model_dump())
    return ok(UserDetailOut.from_user(await users.get_user(user.id)), "使用者已新增")


@router.patch("/{user_id}", response_model=ApiResponse[UserDetailOut],
              responses=error_responses(400, 404, 409))
async def update_user(user_id: int, data: UserUpdate, users: UserServiceDep, actor: AdminUser):
    """修改使用者；只更新有帶的欄位。不能停用自己或變更自己的角色。"""
    return ok(UserDetailOut.from_user(await users.update_user(actor, user_id, data)), "使用者已更新")


@router.put("/{user_id}/password", response_model=ApiResponse[None], responses=error_responses(400, 404))
async def reset_password(user_id: int, data: PasswordReset, users: UserServiceDep):
    """重設使用者密碼。"""
    await users.reset_password(user_id, data.password)
    return ok(None, "密碼已重設")


@router.delete("/{user_id}", response_model=ApiResponse[None], responses=error_responses(400, 404, 409))
async def delete_user(user_id: int, users: UserServiceDep, actor: AdminUser):
    """刪除使用者；不能刪除自己，有入住紀錄（含已遷出）的使用者不可刪除，請改為停用。"""
    await users.delete_user(actor, user_id)
    return ok(None, "使用者已刪除")
