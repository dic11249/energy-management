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


def ok[T](data: T = None, message: str = "OK") -> ApiResponse[T]:
    """成功回應；路由回傳這個物件，並以 response_model=ApiResponse[資料型別] 宣告文件格式。"""
    return ApiResponse(data=data, message=message)


def error_body(message: str, errors: list[ErrorDetail] | None = None) -> dict[str, Any]:
    """錯誤回應的 JSON 內容（exception handler 使用）。"""
    return ApiResponse[None](success=False, message=message, errors=errors).model_dump(mode="json")
