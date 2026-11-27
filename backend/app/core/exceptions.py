"""應用程式自訂例外。

在 service / 路由中直接 raise，例如：

    raise NotFoundError("找不到房間")

exception handler 會把它轉成統一格式的錯誤回應與對應的 HTTP 狀態碼。
"""

from app.core.response import ErrorDetail


class AppException(Exception):
    """所有自訂例外的基底；子類別決定 HTTP 狀態碼與預設訊息。"""

    status_code: int = 400
    message: str = "請求有誤"
    headers: dict[str, str] | None = None  # 額外的回應 header

    def __init__(
        self,
        message: str | None = None,
        *,
        errors: list[ErrorDetail] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.message = message or self.message
        self.errors = errors
        self.headers = headers or self.headers
        super().__init__(self.message)


class BadRequestError(AppException):
    status_code = 400
    message = "請求有誤"


class UnauthorizedError(AppException):
    """未登入或登入資訊無效。"""

    status_code = 401
    message = "請先登入"
    # OAuth2 規定 401 要附上驗證方式
    headers = {"WWW-Authenticate": "Bearer"}


class ForbiddenError(AppException):
    """已登入但沒有權限，例如 member 嘗試修改資料。"""

    status_code = 403
    message = "沒有權限執行此操作"


class NotFoundError(AppException):
    status_code = 404
    message = "找不到資源"


class ConflictError(AppException):
    """與現有資料衝突，例如 email 重複、房間已有租客。"""

    status_code = 409
    message = "資料衝突"
