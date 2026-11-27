"""調整 Swagger / OpenAPI 文件，讓錯誤回應格式與實際回應一致。

FastAPI 會自動在每個有請求資料的路由加上 422 回應，格式為內建的 HTTPValidationError；
但實際的 422 已由 validation_exception_handler 改成 ErrorResponse。
這裡在產生文件後，把所有 422 改指向 ErrorResponse，並移除用不到的內建 schema。
"""

from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

from app.core.response import ERROR_DESCRIPTIONS

ERROR_SCHEMA_REF = "#/components/schemas/ErrorResponse"
FASTAPI_VALIDATION_SCHEMAS = ("HTTPValidationError", "ValidationError")


def _build_schema(app: FastAPI) -> dict[str, Any]:
    schema = get_openapi(
        title=app.title,
        version=app.version,
        openapi_version=app.openapi_version,
        description=app.description,
        routes=app.routes,
    )

    for path_item in schema.get("paths", {}).values():
        for operation in path_item.values():
            responses = operation.get("responses", {})
            if "422" in responses:
                responses["422"] = {
                    "description": ERROR_DESCRIPTIONS[422],
                    "content": {"application/json": {"schema": {"$ref": ERROR_SCHEMA_REF}}},
                }

    schemas = schema.get("components", {}).get("schemas", {})
    for name in FASTAPI_VALIDATION_SCHEMAS:
        schemas.pop(name, None)
    return schema


def setup_openapi(app: FastAPI) -> None:
    """替換 app.openapi；文件只在第一次請求時產生並快取。

    ErrorResponse 必須至少被一個 response 宣告引用才會出現在 components 中，
    app/main.py 在 FastAPI(responses=error_responses(500)) 全域宣告了 500，確保它一定存在。
    """

    def custom_openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            app.openapi_schema = _build_schema(app)
        return app.openapi_schema

    app.openapi = custom_openapi  # type: ignore[method-assign]
