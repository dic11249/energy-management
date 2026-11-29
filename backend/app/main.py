from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from pydantic import BaseModel

from app.api.routes import auth, meters, occupancies, rooms, users
from app.core.handlers import register_exception_handlers
from app.core.openapi import setup_openapi
from app.core.response import ApiResponse, error_responses, ok
from app.db import engine


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """應用程式啟動與關閉；之後的收集服務也在這裡啟動。"""
    yield
    # 關閉時釋放連線池中的資料庫連線
    await engine.dispose()


# 所有路由都可能回 500，全域宣告在文件中
app = FastAPI(title="Energy Management API", lifespan=lifespan, responses=error_responses(500))
register_exception_handlers(app)
setup_openapi(app)

app.include_router(auth.router)
app.include_router(rooms.router)
app.include_router(users.router)
app.include_router(meters.router)
app.include_router(occupancies.router)


class HealthOut(BaseModel):
    status: str


@app.get("/health", response_model=ApiResponse[HealthOut])
async def health():
    """健康檢查。"""
    return ok(HealthOut(status="ok"))
