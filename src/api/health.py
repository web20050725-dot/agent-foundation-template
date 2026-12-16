"""运行探活接口：live / startup / ready。

- live：事件循环能响应即可，不检查外部依赖；
- startup：启动装配（知识库、工具、智能体）全部完成；
- ready：当前可以接业务流量；失败时 checks 指明具体组件。
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter(prefix="/health", tags=["运行探活"])
_NO_STORE = {"Cache-Control": "no-store"}


@router.get("/live")
async def live() -> JSONResponse:
    return JSONResponse({"status": "ok"}, headers=_NO_STORE)


@router.get("/startup")
async def startup(request: Request) -> JSONResponse:
    if getattr(request.app.state, "startup_complete", False):
        return JSONResponse({"status": "ready"}, headers=_NO_STORE)
    return JSONResponse({"status": "starting"}, status_code=503, headers=_NO_STORE)


@router.get("/ready")
async def ready(request: Request) -> JSONResponse:
    state = request.app.state
    checks: dict[str, str] = {
        "startup": "ok" if getattr(state, "startup_complete", False) else "failed",
        "agent": "ok" if getattr(state, "supervisor", None) is not None else "failed",
    }
    knowledge_base = getattr(state, "knowledge_base", None)
    checks["knowledge_index"] = "ok" if knowledge_base is not None and knowledge_base.is_ready else "failed"
    healthy = all(value == "ok" for value in checks.values())
    return JSONResponse(
        {"status": "ready" if healthy else "not_ready", "checks": checks},
        status_code=200 if healthy else 503,
        headers=_NO_STORE,
    )