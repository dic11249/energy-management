from fastapi import FastAPI
from pydantic import BaseModel

from app.core.handlers import register_exception_handlers
from app.core.response import ApiResponse, ok

app = FastAPI(title="Energy Management API")
register_exception_handlers(app)


class HealthOut(BaseModel):
    status: str


@app.get("/health", response_model=ApiResponse[HealthOut])
def health():
    """健康檢查。"""
    return ok(HealthOut(status="ok"))
