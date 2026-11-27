from pydantic import BaseModel, ConfigDict


class Token(BaseModel):
    """登入成功回傳的 token；格式依 OAuth2 規範，不包統一回應格式（見 docs/auth.md）。"""

    access_token: str
    token_type: str = "bearer"
    expires_in: int  # 有效秒數


class UserOut(BaseModel):
    """回傳給前端的使用者資料；不含密碼雜湊。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str
    phone: str | None
    role: str
    is_active: bool
