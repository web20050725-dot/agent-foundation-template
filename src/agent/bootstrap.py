"""启动装配：按配置依次构建知识库、工具、Skill、子智能体与总控智能体。

与 FastAPI lifespan 解耦，方便在测试或命令行脚本里独立构建同一套组件。
"""

from __future__ import annotations

from dataclasses import dataclass

from config import PROJECT_ROOT, Settings, resolve_project_path
from src.agent.prompts import load_prompts
from src.agent.runtime import ChatRuntime, create_runtime
from src.agent.skills import SkillCatalog
from src.agent.subagents import SubagentDef, load_subagents
from src.agent.supervisor import SupervisorAgent
from src.infra.audit import AuditLog
from src.rag.embeddings import HashingEmbedding
from src.rag.retriever import KnowledgeBase
from src.rag.vector_store import InMemoryVectorStore
from src.tools.common_tools import build_common_tools
from src.tools.execution import ToolExecutor
from src.tools.policy import ToolPolicy
from src.tools.registry import ToolRegistry
from src.tools.skill_tools import build_read_skill_tool

SKILL_ROOT = PROJECT_ROOT / "src" / "SKILL"
PROMPTS_PATH = PROJECT_ROOT / "src" / "agent" / "prompts.yaml"
SUBAGENTS_PATH = PROJECT_ROOT / "src" / "agent" / "subagents.yaml"


@dataclass
class AgentComponents:
    settings: Settings
    audit_log: AuditLog
    knowledge_base: KnowledgeBase
    skill_catalog: SkillCatalog
    registry: ToolRegistry
    policy: ToolPolicy
    subagents: tuple[SubagentDef, ...]
    executor: ToolExecutor
    runtime: ChatRuntime
    supervisor: SupervisorAgent


async def build_agent_components(
    *,
    settings: Settings,
    audit_log: AuditLog | None = None,
    runtime: ChatRuntime | None = None,
    skill_root=SKILL_ROOT,
    prompts_path=PROMPTS_PATH,
    subagents_path=SUBAGENTS_PATH,
) -> AgentComponents:
    """构建一套可用的智能体组件；任何配置或资源错误都会在启动阶段暴露。"""
    resolved_audit = audit_log if audit_log is not None else AuditLog()

    knowledge_base = KnowledgeBase(
        embedding=HashingEmbedding(),
        store=InMemoryVectorStore(),
        root=resolve_project_path(settings.knowledge_dir),
        default_top_k=settings.knowledge_top_k,
    )
    await knowledge_base.build()

    skill_catalog = SkillCatalog.load(skill_root)
    registry = ToolRegistry()
    for tool in [
        *build_common_tools(knowledge_base=knowledge_base, audit_log=resolved_audit),
        build_read_skill_tool(skill_catalog),
    ]:
        registry.register(tool)
    policy = ToolPolicy(registry)
    subagents = load_subagents(subagents_path, registry)
    prompts = load_prompts(prompts_path)
    resolved_runtime = runtime if runtime is not None else create_runtime(settings)
    executor = ToolExecutor(
        policy,
        timeout_seconds=settings.tool_timeout_seconds,
        max_calls_per_request=settings.agent_tool_call_limit,
        max_elapsed_seconds=settings.request_tool_deadline_seconds,
    )
    supervisor = SupervisorAgent(
        settings=settings,
        runtime=resolved_runtime,
        policy=policy,
        executor=executor,
        prompts=prompts,
        skills=skill_catalog,
        subagents=subagents,
        audit_log=resolved_audit,
    )
    return AgentComponents(
        settings=settings,
        audit_log=resolved_audit,
        knowledge_base=knowledge_base,
        skill_catalog=skill_catalog,
        registry=registry,
        policy=policy,
        subagents=subagents,
        executor=executor,
        runtime=resolved_runtime,
        supervisor=supervisor,
    )