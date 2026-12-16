"""应用生命周期：启动时装配组件，关闭时释放资源并先撤销就绪标记。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.agent.admission import CapacityPool, ThreadLockManager
from src.agent.bootstrap import build_agent_components
from src.agent.conversation import ConversationStore
from src.infra.logging import configure_logging, get_logger

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = app.state.settings
    app.state.startup_complete = False
    configure_logging(settings.log_level)

    components = await build_agent_components(settings=settings, audit_log=app.state.audit_log)
    app.state.knowledge_base = components.knowledge_base
    app.state.skill_catalog = components.skill_catalog
    app.state.tool_registry = components.registry
    app.state.tool_policy = components.policy
    app.state.supervisor = components.supervisor
    app.state.capacity_pool = CapacityPool(settings.agent_total_concurrency)
    app.state.thread_locks = ThreadLockManager()
    app.state.conversation_store = ConversationStore()
    app.state.startup_complete = True
    logger.info(
        "application ready: runtime=%s skills=%d subagents=%d",
        type(components.runtime).__name__,
        len(components.skill_catalog.all()),
        len(components.subagents),
    )
    try:
        yield
    finally:
        app.state.startup_complete = False
        await components.supervisor.aclose()
        logger.info("application stopped")