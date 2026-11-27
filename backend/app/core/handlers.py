"""全域 exception handler：把各種例外轉成統一格式的錯誤回應（見 app.core.response）。"""

import logging
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.exceptions import AppException
from app.core.response import ErrorDetail, error_body

log = logging.getLogger(__name__)

# 違反唯一／排除約束時，依約束名稱回傳較易懂的訊息；約束名稱來自 migration（見 docs/database.md）
CONSTRAINT_MESSAGES = {
    "users_email_lower_key": "此 Email 已被使用",
    "rooms_name_key": "房間名稱已存在",
    "meters_serial_no_key": "電表序號已存在",
    "meters_room_id_key": "此房間已有電表",
    "room_occupancies_no_overlap": "此房間在該期間已有租客",
    "meter_readings_pkey": "此筆讀值已存在",
}

# Starlette 內建 HTTPException（例如路由不存在）的中文預設訊息
HTTP_STATUS_MESSAGES = {
    400: "請求有誤",
    401: "請先登入",
    403: "沒有權限執行此操作",
    404: "找不到資源",
    405: "不支援此 HTTP 方法",
    409: "資料衝突",
}

# PostgreSQL SQLSTATE（https://www.postgresql.org/docs/current/errcodes-appendix.html）
UNIQUE_VIOLATION = "23505"
EXCLUSION_VIOLATION = "23P01"
FOREIGN_KEY_VIOLATION = "23503"
CHECK_VIOLATION = "23514"
NOT_NULL_VIOLATION = "23502"


def _json(status_code: int, message: str, errors: list[ErrorDetail] | None = None,
          headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse(status_code=status_code, content=error_body(message, errors), headers=headers)


async def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
    """自訂例外：狀態碼、訊息與 header 由例外本身決定。"""
    return _json(exc.status_code, exc.message, exc.errors, headers=exc.headers)


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """框架丟出的 HTTPException，例如路由不存在（404）、方法不允許（405）。"""
    if exc.status_code >= 500:
        default_message = "伺服器發生錯誤"
    else:
        default_message = HTTP_STATUS_MESSAGES.get(exc.status_code, "請求有誤")
    # 框架預設的 detail 是英文狀態說明（例如 "Not Found"），改用中文預設訊息；自訂的 detail 則保留
    try:
        is_default = exc.detail == HTTPStatus(exc.status_code).phrase
    except ValueError:  # 非標準狀態碼
        is_default = False
    message = default_message if is_default else str(exc.detail)
    return _json(exc.status_code, message, headers=getattr(exc, "headers", None))


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """請求資料驗證失敗（FastAPI 預設 422）：列出每個欄位的錯誤。"""
    errors = [
        ErrorDetail(field=".".join(str(p) for p in err["loc"]), message=err["msg"])
        for err in exc.errors()
    ]
    return _json(422, "請求資料格式錯誤", errors)


def _pg_error_info(exc: IntegrityError) -> tuple[str | None, str | None, str]:
    """從 IntegrityError 取出 (SQLSTATE, 約束名稱, 錯誤細節)。

    asyncpg 經 SQLAlchemy 包裝後：sqlstate 在 exc.orig 上，
    約束名稱與細節在原始的 asyncpg 例外（exc.orig.__cause__）上。
    """
    orig = exc.orig
    source = getattr(orig, "__cause__", None) or orig
    sqlstate = getattr(orig, "sqlstate", None) or getattr(source, "sqlstate", None)
    constraint = getattr(source, "constraint_name", None)
    detail = getattr(source, "detail", None) or ""
    return sqlstate, constraint, detail


async def integrity_error_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    """資料庫約束違反：依 SQLSTATE 與約束名稱轉成 4xx，不把資料庫錯誤原文回給使用者。"""
    sqlstate, constraint, detail = _pg_error_info(exc)
    errors = [ErrorDetail(field=constraint, message="違反資料庫約束")] if constraint else None

    if sqlstate in (UNIQUE_VIOLATION, EXCLUSION_VIOLATION):
        message = CONSTRAINT_MESSAGES.get(constraint, "資料已存在或與現有資料衝突")
        return _json(409, message, errors)
    if sqlstate == FOREIGN_KEY_VIOLATION:
        # 刪除時被參照（RESTRICT）與新增時參照不存在的資料，都是這個代碼，用錯誤細節區分
        if "is still referenced" in detail:
            return _json(409, "仍有關聯資料，無法刪除", errors)
        return _json(400, "關聯的資料不存在", errors)
    if sqlstate in (CHECK_VIOLATION, NOT_NULL_VIOLATION):
        return _json(400, "資料不符合規則", errors)

    log.warning("Unhandled integrity error: %s", exc.orig)
    return _json(409, "資料衝突", errors)


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """未預期的錯誤：記錄完整 traceback，但只回傳通用訊息，避免洩漏內部資訊。"""
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    return _json(500, "伺服器發生錯誤")


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppException, app_exception_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(IntegrityError, integrity_error_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
