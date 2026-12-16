"""示例工具：本地知识库检索、当前时间、管理端审计统计。

新项目从这里开始替换：保留 Tool 数据结构和端口声明，换成自己的业务工具即可。
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from src.infra.audit import AuditLog
from src.infra.exceptions import BusinessError, ErrorCode
from src.rag.retriever import KnowledgeBase
from src.schema.api_schema import PortType
from src.tools.base import Tool, ToolContext

_NO_ARG_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {},
    "additionalProperties": False,
}


def build_common_tools(*, knowledge_base: KnowledgeBase, audit_log: AuditLog) -> list[Tool]:
    """构造示例工具集。"""

    async def knowledge_search(arguments: dict[str, Any], context: ToolContext) -> str:
        query = str(arguments.get("query", "")).strip()
        if not query:
            raise BusinessError(ErrorCode.PARAM_VALIDATION_FAILED, "query 不能为空")
        top_k_raw = arguments.get("top_k")
        top_k: int | None = None
        if top_k_raw is not None:
            try:
                top_k = int(top_k_raw)
            except (TypeError, ValueError) as exc:
                raise BusinessError(ErrorCode.PARAM_VALIDATION_FAILED, "top_k 必须是整数") from exc
            if top_k < 1 or top_k > 20:
                raise BusinessError(ErrorCode.PARAM_VALIDATION_FAILED, "top_k 必须在 1 到 20 之间")
        hits = await knowledge_base.search(query, top_k=top_k)
        if not hits:
            return json.dumps({"query": query, "results": [], "message": "未检索到相关资料。"}, ensure_ascii=False)
        results = [
            {
                "rank": index,
                "source": hit.source,
                "score": round(hit.score, 4),
                "text": hit.text,
            }
            for index, hit in enumerate(hits, start=1)
        ]
        return json.dumps({"query": query, "results": results}, ensure_ascii=False)

    async def get_current_time(arguments: dict[str, Any], context: ToolContext) -> str:
        del arguments, context
        return json.dumps(
            {"now": datetime.now().astimezone().isoformat(timespec="seconds")},
            ensure_ascii=False,
        )

    async def admin_stats(arguments: dict[str, Any], context: ToolContext) -> str:
        del arguments, context
        recent = [
            {"event": record.event, "port": record.port, "created_at": record.created_at}
            for record in audit_log.recent(5)
        ]
        return json.dumps({"audit_records": len(audit_log), "recent_events": recent}, ensure_ascii=False)

    return [
        Tool(
            name="knowledge_search",
            description="检索本地知识库，返回若干带来源文件名、相似度分数的资料片段（JSON）。",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "要检索的问题或关键词。"},
                    "top_k": {"type": "integer", "description": "返回片段数量，默认使用服务端配置。"},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
            handler=knowledge_search,
            ports=frozenset(PortType),
        ),
        Tool(
            name="get_current_time",
            description="获取当前本地时间（ISO 8601 字符串）。",
            parameters=_NO_ARG_SCHEMA,
            handler=get_current_time,
            ports=frozenset(PortType),
        ),
        Tool(
            name="admin_stats",
            description="查看运行时审计统计信息（仅管理端可用）。",
            parameters=_NO_ARG_SCHEMA,
            handler=admin_stats,
            ports=frozenset({PortType.ADMIN}),
        ),
    ]