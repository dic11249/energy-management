from fastapi import FastAPI
from pydantic import BaseModel

from app.core.handlers import register_exception_handlers
from app.core.openapi import setup_openapi
from app.core.response import ApiResponse, error_responses, ok

# 所有路由都可能回 500，全域宣告在文件中
app = FastAPI(title="Energy Management API", responses=error_responses(500))
register_exception_handlers(app)
setup_openapi(app)


class HealthOut(BaseModel):
    status: str


@app.get("/health", response_model=ApiResponse[HealthOut])
def health():
    """健康檢查。"""
    return ok(HealthOut(status="ok"))
