from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from typing import Literal

from fastapi import FastAPI, Request
from pydantic import BaseModel

from app.api.routes import auth, dashboard, me, meters, occupancies, rooms, usage, users
from app.collector.runner import Collector
from app.config import settings
from app.core.handlers import register_exception_handlers
from app.core.openapi import setup_openapi
from app.core.response import ApiResponse, error_responses, ok
from app.db import engine


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """應用程式啟動與關閉：收集服務隨 API 啟動（COLLECTOR_ENABLED=false 時不啟動）。"""
    collector = Collector(settings) if settings.collector_enabled else None
    app.state.collector = collector
    if collector is not None:
        await collector.start()
    try:
        yield
    finally:
        # 先停收集服務（把收到的讀值寫完），再釋放連線池中的資料庫連線
        if collector is not None:
            await collector.stop()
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
app.include_router(dashboard.router)
app.include_router(usage.router)
app.include_router(me.router)


class HealthOut(BaseModel):
    status: str
    # 收集服務與 MQTT broker 的連線狀態；disabled 表示這個行程沒有開啟收集服務
    collector: Literal["connected", "disconnected", "disabled"]


@app.get("/health", response_model=ApiResponse[HealthOut])
async def health(request: Request):
    """健康檢查。"""
    collector: Collector | None = getattr(request.app.state, "collector", None)
    if collector is None:
        state = "disabled"
    else:
        state = "connected" if collector.connected else "disconnected"
    return ok(HealthOut(status="ok", collector=state))
