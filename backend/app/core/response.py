"""統一的 API 回應格式。

所有回應（成功與錯誤）都使用同一個外層結構：

    {
      "success": true,
      "message": "OK",
      "data": {...},
      "errors": null
    }

- success：是否成功，前端判斷一律看這個欄位；錯誤類型看 HTTP 狀態碼
- message：給人看的說明
- data：成功時的資料；錯誤時為 null
- errors：錯誤細節（例如每個欄位的驗證錯誤）；成功時為 null
"""

from typing import Any

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    """單一錯誤細節；field 為出錯的欄位位置，例如 "body.email"。"""

    field: str | None = None
    message: str


class ApiResponse[T](BaseModel):
    success: bool = True
    message: str = "OK"
    data: T | None = None
    errors: list[ErrorDetail] | None = None


# 也作為 Swagger 文件中的錯誤回應格式（見 error_responses 與 app.core.openapi）；
# docstring 會顯示在 Swagger 上，所以只寫給 API 使用者看的說明
class ErrorResponse(BaseModel):
    """錯誤回應；與成功回應同結構，success 固定為 false、data 固定為 null。"""

    success: bool = False
    message: str
    data: None = None
    errors: list[ErrorDetail] | None = None


def ok[T](data: T = None, message: str = "OK") -> ApiResponse[T]:
    """成功回應；路由回傳這個物件，並以 response_model=ApiResponse[資料型別] 宣告文件格式。"""
    return ApiResponse(data=data, message=message)


def error_body(message: str, errors: list[ErrorDetail] | None = None) -> dict[str, Any]:
    """錯誤回應的 JSON 內容（exception handler 使用）。"""
    return ErrorResponse(message=message, errors=errors).model_dump(mode="json")


# 各狀態碼在 Swagger 文件中的說明
ERROR_DESCRIPTIONS = {
    400: "請求有誤",
    401: "未登入或登入資訊無效",
    403: "沒有權限執行此操作",
    404: "找不到資源",
    409: "與現有資料衝突",
    422: "請求資料格式錯誤",
    500: "伺服器發生錯誤",
}


def error_responses(*status_codes: int) -> dict[int | str, dict[str, Any]]:
    """產生 Swagger 文件用的錯誤回應宣告，格式為 ErrorResponse。

    用在 APIRouter 或路由的 responses 參數，例如：

        router = APIRouter(prefix="/rooms", responses=error_responses(401, 403, 404, 409))
    """
    return {
        code: {"model": ErrorResponse, "description": ERROR_DESCRIPTIONS.get(code, "錯誤")}
        for code in status_codes
    }
