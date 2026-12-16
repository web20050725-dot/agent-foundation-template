"""FastAPI 应用工厂：组合生命周期、通用 HTTP 行为与业务路由。"""

from __future__ import annotations

from fastapi import FastAPI

from config import Settings, get_settings
from src.api.chat_routes import router as chat_router
from src.api.health import router as health_router
from src.api.http_support import configure_http
from src.api.lifespan import lifespan
from src.infra.audit import AuditLog


def create_app(settings: Settings | None = None) -> FastAPI:
    """创建应用；测试可注入独立 Settings，不必读取本机配置。"""
    resolved = settings or get_settings()
    app = FastAPI(title="Agent Foundation Template", version="0.1.0", lifespan=lifespan)
    app.state.settings = resolved
    app.state.startup_complete = False
    app.state.audit_log = AuditLog()

    configure_http(app)
    app.include_router(health_router)
    app.include_router(chat_router)

    @app.get("/", include_in_schema=False)
    async def root() -> dict[str, str]:
        return {"name": "agent-foundation-template", "docs": "/docs", "health": "/health/ready"}

    return app