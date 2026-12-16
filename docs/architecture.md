# 架构说明

本文说明模板的分层、一次聊天请求的完整链路、各模块职责以及二次开发时的扩展点。面向想快速看懂项目的开发者。

## 1. 总体分层

```
┌─────────────────────────────────────────────────────────────┐
│ 接入层  FastAPI 路由（src/api）                              │
│   health 探活 · chat 双端路由 · 请求号/日志/统一异常响应     │
├─────────────────────────────────────────────────────────────┤
│ 智能体层（src/agent）                                        │
│   SupervisorAgent 总控循环 · ChatRuntime 模型协议            │
│   SkillCatalog 方法库 · 子智能体委派 · 准入与会话管理        │
├──────────────────────────────┬──────────────────────────────┤
│ 能力层（src/tools）           │ 知识层（src/rag）             │
│   Tool 注册表 · 端口白名单    │   文档切分 · Embedding · 向量库│
│   统一执行器（超时/预算/缓存） │   知识库构建与检索             │
├──────────────────────────────┴──────────────────────────────┤
│ 支撑层（src/schema · src/infra · src/utils · config.py）     │
│   请求/上下文模型 · 异常体系 · 审计 · 日志 · 鉴权 · 脱敏      │
└─────────────────────────────────────────────────────────────┘
静态资源：src/SKILL/*/SKILL.md（业务方法） · src/agent/*.yaml（提示词/子智能体） · data/knowledge（知识文档）
```

依赖方向自上而下，业务能力通过注册表与配置注入，不在路由或总控智能体里硬编码具体业务。

## 2. 一次聊天请求的链路

```
POST /api/user/chat  (Access-Token, {message, thread_id?})
        │
        ▼
[路由] chat_routes.py ── Depends(get_identity) 校验共享令牌，得到 Identity
        │
        ▼
[准入] chat_core (chat_stream.py)
        ├─ 未完成启动装配 → 503 SERVICE_NOT_READY（JSON）
        ├─ CapacityPool.acquire() 全进程并发上限 → 429 SERVICE_BUSY
        ├─ ThreadLockManager.acquire(thread_id) 同会话串行 → 409 SERVICE_BUSY
        └─ ConversationStore.get(thread_id) 取历史
        │
        ▼
[执行] SupervisorAgent.run(message, context, history)
        ├─ 组装系统提示词：角色 + 端口说明 + Skill 目录 + 可委派子智能体
        ├─ 按端口筛选工具（ToolPolicy）并转为 OpenAI tools 格式
        └─ 模型循环（最多 AGENT_MODEL_CALL_LIMIT 次）
               ├─ 文本增量 → 事件 delta（实时转发 SSE）
               ├─ 需要调工具 → 逐个交给 ToolExecutor.execute()
               │     权限 → 参数必填/多余字段 → 同请求缓存 → 次数/总时长预算
               │     → 异步执行（超时）→ 成功回执或结构化失败回执
               ├─ 需要委派 → 校验子智能体在当前端口可用，用子集工具跑子循环
               │     子智能体共享本请求的工具次数与总时长预算，不可再委派
               └─ 本轮无工具调用 → 结束循环
        │
        ▼
[输出] chat_stream.py
        ├─ 首个事件 meta(request_id, thread_id, port)
        ├─ 逐条转发 delta / tool 事件，等待超时则发 `: keep-alive` 注释帧
        ├─ 完成：写入 ConversationStore + 审计，发送 done
        ├─ 失败：发送 error 事件（流开始后不能再改状态码）
        └─ 结束：取消生产者任务，释放会话锁与并发名额（客户端断连也会释放）
```

非流式错误（未就绪、繁忙、会话占用、参数校验、鉴权失败）返回统一 JSON：

```json
{"code": "SERVICE_BUSY", "message": "当前请求较多，请稍后再试。", "request_id": "..."}
```

## 3. 模块职责速查

| 模块 | 关键文件 | 职责 | 二次开发时 |
| --- | --- | --- | --- |
| 入口 | `main.py`、`config.py` | 应用入口；配置加载与校验（`app.conf` > `.env` > 进程环境变量 > 默认值） | 保留，按需加配置项 |
| 应用装配 | `src/api/application.py`、`lifespan.py` | 应用工厂；启动时调用 `build_agent_components` 装配并挂到 `app.state`，关闭时释放模型客户端 | 保留 |
| HTTP 基础设施 | `src/api/http_support.py`、`sse.py` | `X-Request-Id` 透传、访问日志、统一异常响应、SSE 格式化 | 保留 |
| 健康检查 | `src/api/health.py` | `/health/live`、`/health/startup`、`/health/ready`（检查启动、智能体、知识索引） | 保留，可加依赖检查 |
| 聊天入口 | `src/api/chat_routes.py`、`chat_stream.py` | 双端路由、鉴权依赖、准入、SSE 流与心跳、会话落库 | 按需扩展端口或请求字段 |
| 启动装配 | `src/agent/bootstrap.py` | 依次构建知识库、Skill 目录、工具注册表、策略、子智能体、运行时、执行器、总控智能体 | **新增工具/组件在这里接入** |
| 总控智能体 | `src/agent/supervisor.py` | 提示词装配、模型循环、工具调用、子智能体委派 | 保留为主流程 |
| 模型运行时 | `src/agent/runtime.py` | `ChatRuntime` 协议；`DemoRuntime`（离线）与 `OpenAICompatRuntime`（流式工具调用分片拼接） | 换供应商时实现协议 |
| 提示词与子智能体 | `src/agent/prompts.yaml`、`prompts.py`、`subagents.yaml`、`subagents.py` | YAML 化提示词与子智能体声明；启动时校验工具引用与端口 | 改业务提示词、加子智能体 |
| Skill 方法库 | `src/agent/skills.py`、`src/SKILL/*/SKILL.md` | 加载 Markdown 操作规程，按端口过滤，通过 `read_skill` 工具提供给模型 | 加业务操作方法 |
| 工具层 | `src/tools/base.py`、`registry.py`、`policy.py`、`execution.py` | 工具数据结构、注册与命名校验、端口白名单、统一执行器 | 加业务工具 |
| 示例工具 | `src/tools/common_tools.py`、`skill_tools.py` | 知识检索、当前时间、管理端统计、读取 Skill | 替换成业务工具 |
| 知识库 | `src/rag/embeddings.py`、`vector_store.py`、`retriever.py` | 文档切分（`chunk_text`）、向量化（`Embedding` 协议）、内存向量库、`KnowledgeBase` | 替换 Embedding / 向量库 |
| 会话与准入 | `src/agent/admission.py`、`conversation.py` | 进程内并发池、同会话锁、有界会话历史 | 生产替换为 Redis/MySQL |
| 支撑设施 | `src/infra/*`、`src/utils/*`、`src/schema/*` | 异常与错误码、审计环形缓冲、日志与 request_id、共享令牌鉴权、脱敏、请求模型 | 替换鉴权与审计实现 |

## 4. 关键设计说明

### 4.1 模型运行时协议

智能体只依赖 `ChatRuntime.stream(messages, tools)` 产出的三类事件：

- `TextDelta`：回答文本增量；
- `ToolCallsReady`：本轮需要执行的工具调用（含 `id`、`name`、解析后的 `arguments`）；
- `StreamFinished`：本轮结束原因。

`OpenAICompatRuntime` 请求 `{LLM_BASE_URL}/chat/completions`，兼容 OpenAI Chat Completions 流式协议，会把分片的 `tool_calls` 按 `index` 拼成完整参数。新增其他协议（如 Anthropic Messages、通义千问原生接口）只需再实现一个 `ChatRuntime`，在 `create_runtime()` 选择即可。

### 4.2 工具执行器边界

`ToolExecutor.execute()` 依次执行：

1. `ToolPolicy.get_allowed()`：工具不存在（`TOOL_NOT_FOUND`）或端口无权（`FORBIDDEN`）直接返回失败回执；
2. 参数校验：必填字段缺失、`additionalProperties: false` 时出现未定义字段 → `PARAM_VALIDATION_FAILED`；
3. 同请求缓存：同工具 + 同参数（排序后的 JSON）命中缓存直接返回，`cached=True`；
4. 预算检查：单请求工具调用次数上限（`AGENT_TOOL_CALL_LIMIT`）与总时长上限（`REQUEST_TOOL_DEADLINE_SECONDS`）；
5. 执行：`asyncio.wait_for` 超时（`TOOL_TIMEOUT_SECONDS`），`AppError` 转失败回执，未预期异常记日志并转 `INTERNAL_ERROR` 回执；
6. 返回 `ToolExecutionRecord`，以统一 JSON 形式作为 `role=tool` 消息交还模型。

默认 `max_retries=0`（不自动重试），可在构造 `ToolExecutor` 时按工具幂等性显式开启。

### 4.3 双端隔离（user / admin）

- 路由：`/api/user/chat` 与 `/api/admin/chat` 共用 `chat_core`，通过 `PortType` 区分。
- 工具：`Tool.ports` 声明可用端，`ToolPolicy` 既生成给模型的工具列表，也在执行时再次校验。
- Skill：`metadata.ports` 取 `both` / `user` / `admin`，`SkillCatalog` 同时过滤目录和 `read_skill` 返回内容。
- 子智能体：`subagents.yaml` 的 `ports` 决定当前端能否委派；委派时子智能体工具同时受 `subagent.tools` 与当前端口白名单双重过滤。

### 4.4 知识库流程

`KnowledgeBase.build()`（启动装配阶段）→ 递归扫描 `KNOWLEDGE_DIR` 下 `.md` / `.txt` → `chunk_text()` 按段落聚合并对超长段落做固定窗口重叠切分 → `Embedding.embed()` → 写入 `VectorStore` → 标记 ready。检索由 `knowledge_search` 工具触发，返回带 `source`、`score`、`text` 的 JSON。

模板的 `HashingEmbedding` 只做词/字面片段哈希，用于离线演示与单测，不具备真实语义理解；`InMemoryVectorStore` 为暴力余弦相似度检索。

### 4.5 错误、日志与审计

- 异常继承：`AppError` → `BusinessError`（4xx，不可重试）、`InfrastructureError`（5xx，可重试）、`PolicyDeniedError`（403）。
- 全局处理器：`AppError` 返回 `{code, message(public), request_id}`；请求参数校验失败统一 422；未捕获异常记日志并返回 500 INTERNAL_ERROR。
- 日志：每条日志带 `[request_id]`，`X-Request-Id` 符合 `[A-Za-z0-9_-]{1,64}` 时透传，否则生成 uuid。
- 审计：`AuditLog` 为有界内存环形缓冲（默认 500 条），记录工具调用、完成/失败/取消事件，供管理端 `admin_stats` 使用。
- 脱敏：工具摘要与失败信息返回给模型/SSE 前经 `redact_sensitive()` 处理。

## 5. 进程内状态与生产演进

| 进程内组件 | 当前实现 | 多实例/生产迁移方向 |
| --- | --- | --- |
| `CapacityPool` | 内存计数 | Redis 原子计数器 / 网关限流 |
| `ThreadLockManager` | 内存 set | Redis 分布式锁（带 TTL 与续期） |
| `ConversationStore` | `OrderedDict`，默认 1000 线程 × 20 条消息 | Redis 短期检查点 + MySQL 长期会话 |
| `AuditLog` | `deque(maxlen=500)` | MySQL / 日志平台 / 消息队列 |
| 向量库 | 启动时内存构建 | 独立向量库（Milvus/pgvector 等）或持久化索引 |
| 鉴权 | 共享令牌，用户号由令牌摘要派生 | 账号体系 / JWT / 网关签名校验 |

未完成上述迁移前，只支持**单进程单 worker**。Docker 命令与 compose 都已按单 worker 配置。

## 6. 扩展点一览

| 想做的事 | 修改位置 |
| --- | --- |
| 新增业务工具 | 写 `Tool` 并在 `bootstrap.py` 注册；如需子智能体使用，在 `subagents.yaml` 引用 |
| 新增业务方法论 | 在 `src/SKILL/<name>/SKILL.md` 按 frontmatter 规范添加 |
| 新增子智能体 | `src/agent/subagents.yaml` 增加条目（工具必须已注册） |
| 调整角色/端口提示词 | `src/agent/prompts.yaml` |
| 换模型/供应商 | 实现 `ChatRuntime` 或在 `create_runtime()` 扩展分支 |
| 换 Embedding / 向量库 | 实现 `Embedding` / `VectorStore` 协议，在 `bootstrap.py` 注入 |
| 加业务端口 | `PortType` 增加枚举值，补充 prompts、路由、过滤逻辑与测试 |
| 替换鉴权 | 修改 `src/utils/auth.py` 的 `get_identity`，保持返回 `Identity` |
| 持久化会话/审计 | 保持 `ConversationStore` / `AuditLog` 对外方法不变，替换内部实现 |