# Agent Foundation Template（智能体服务基座模板）

一套**可直接运行、可离线演示、易于二次开发**的 Python 智能体后端基座：FastAPI + SSE 流式聊天 + 工具治理 + Markdown Skill + YAML 子智能体 + 本地知识库 RAG。

没有 API Key 也能启动体验（内置离线演示模型 `DemoRuntime`）；在配置里填入 OpenAI 兼容模型后自动切换真实大模型。适合作为新项目的第一版骨架：先跑通聊天与工具闭环，再逐步替换成自己的业务工具、知识库和鉴权。

## 能力清单

- **双端聊天**：`/api/user/chat`（用户端）与 `/api/admin/chat`（管理端），请求头携带 `Access-Token`。
- **SSE 流式输出**：`meta / delta / tool / done / error` 事件，长任务期间发送心跳注释帧防止代理断连。
- **智能体循环**：总控智能体按预算执行“模型调用 → 工具 → 再推理”循环，最终输出回答。
- **工具治理**：注册表 + 端口白名单 + 参数校验 + 异步超时 + 单请求次数/总时长预算 + 同请求缓存，统一在 `ToolExecutor` 收口。
- **Skill 方法库**：`src/SKILL/<name>/SKILL.md` 写业务操作规程，按端口过滤，模型通过 `read_skill` 按需读取全文。
- **子智能体委派**：`src/agent/subagents.yaml` 声明，子智能体只能使用最小工具集，共享主请求预算。
- **本地 RAG 闭环**：文档扫描 → 段落切分 → 向量化 → 内存向量库 → 相似度检索（默认哈希向量用于演示，可替换真实 Embedding）。
- **会话与准入**：同 `thread_id` 串行防交错、全进程并发上限、按 `thread_id` 复用历史。
- **工程化设施**：统一异常与错误码、`X-Request-Id` 透传、结构化访问日志、内存审计日志、敏感信息脱敏、`live/startup/ready` 探针。
- **质量与部署**：31 个离线 pytest 用例、ruff 检查、Dockerfile 与 docker-compose、命令行 SSE 冒烟脚本。

## 快速开始

环境要求：Python 3.12+（模板在 Python 3.14.6 上验证），首次安装依赖需要网络。

**Windows PowerShell**

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000
```

如果 PowerShell 允许激活脚本，也可以先 `.\.venv\Scripts\Activate.ps1`，之后直接用 `pip` 和 `uvicorn`。

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
uvicorn main:app --reload --port 8000
```

启动后：

- Swagger 接口文档：<http://127.0.0.1:8000/docs>
- 健康检查：`http://127.0.0.1:8000/health/ready`

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health/ready
# status checks
# ------ ------
# ready  @{startup=ok; agent=ok; knowledge_index=ok}
```

### 3 分钟体验

另开一个终端，在仓库根目录运行内置的 SSE 冒烟脚本（默认使用离线演示模型，不需要任何密钥）：

```powershell
.\.venv\Scripts\python.exe scripts\smoke_chat.py --message "现在几点了"
.\.venv\Scripts\python.exe scripts\smoke_chat.py --port admin --message "查看运行时审计统计"
```

第一条会看到 `[meta]` → `[tool] get_current_time` → `[done]` → `[answer]`；第二条在管理端调用 `admin_stats`。如果用用户端问“查看运行时审计统计”，用户端没有 `admin_stats` 权限，模型只会拿到用户端可用工具（`knowledge_search` 等），不会越权执行。

也可以直接用 HTTP 客户端观察原始 SSE 流（bash / WSL）：

```bash
curl -N -X POST http://127.0.0.1:8000/api/user/chat \
  -H "Content-Type: application/json" \
  -H "Access-Token: dev-token" \
  -d '{"message":"现在几点了","thread_id":"demo-1"}'
```

> Windows PowerShell 里的 `curl` 是 `Invoke-WebRequest` 别名，不便于观察流式输出；请用 `curl.exe` 或 `scripts/smoke_chat.py`。

## 接入真实大模型

编辑 `.env`（或在根目录新建 `app.conf`），填写 OpenAI 兼容接口的三项配置：

```dotenv
LLM_BASE_URL=https://api.example.com/v1
LLM_API_KEY=sk-your-key
LLM_MODEL=your-model-name
```

- 三项**同时配置**才启用 `OpenAICompatRuntime`，启动日志会打印 `runtime=OpenAICompatRuntime`；缺任意一项则回退到 `DemoRuntime`（启动日志 `runtime=DemoRuntime`）。
- `LLM_BASE_URL` 填接口前缀（通常以 `/v1` 结尾），代码会拼接 `/chat/completions`。
- 支持 OpenAI Chat Completions 流式协议与 `tools` 函数调用（含分片 `tool_calls` 拼接）。
- 接入非 OpenAI 协议时，实现 `src/agent/runtime.py` 的 `ChatRuntime`（产出 `TextDelta / ToolCallsReady / StreamFinished`），并在 `create_runtime()` 增加分支。

## 配置说明

加载优先级：**根目录 `app.conf` > 根目录 `.env` > 进程环境变量 > 代码默认值**。若根目录存在 `app.conf`，只读取它而不再读取 `.env`；配置文件中的同名项会覆盖进程环境变量。

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `APP_ENV` | `development` | 运行环境标识 |
| `ACCESS_TOKENS` | `dev-token` | 允许访问的令牌，多个用英文逗号分隔；请求头 `Access-Token` 匹配其一 |
| `LOG_LEVEL` | `INFO` | 日志级别 |
| `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` | 空 | OpenAI 兼容接口配置，三项齐全才启用真实模型 |
| `LLM_TEMPERATURE` | `0.1` | 采样温度，范围 0~2 |
| `LLM_TIMEOUT_SECONDS` | `60` | 模型接口超时（秒） |
| `AGENT_TOTAL_CONCURRENCY` | `4` | 全进程同时处理的聊天请求上限，超出返回 429 |
| `AGENT_MODEL_CALL_LIMIT` | `6` | 单次聊天模型调用轮数上限（子智能体循环同样受限） |
| `AGENT_TOOL_CALL_LIMIT` | `8` | 单次聊天工具调用次数预算（含委派） |
| `REQUEST_TOOL_DEADLINE_SECONDS` | `30` | 单次聊天工具执行总时长预算（秒） |
| `TOOL_TIMEOUT_SECONDS` | `10` | 单个工具执行超时（秒） |
| `CHAT_STREAM_HEARTBEAT_SECONDS` | `15` | SSE 空闲心跳间隔（秒） |
| `KNOWLEDGE_DIR` | `data/knowledge` | 知识库目录，相对路径基于项目根目录 |
| `KNOWLEDGE_TOP_K` | `3` | 每次检索默认返回片段数 |

所有数值配置必须大于 0，启动装配时校验，非法配置会直接启动失败。

## 接口说明

### 健康检查

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/health/live` | 进程存活即可返回 200 `{"status":"ok"}`，不检查外部依赖 |
| GET | `/health/startup` | 启动装配完成返回 200 `{"status":"ready"}`，否则 503 `{"status":"starting"}` |
| GET | `/health/ready` | 就绪检查，返回 `{"status":"ready","checks":{...}}`；任一项失败返回 503 |

所有响应带 `Cache-Control: no-store`；响应头始终回传 `X-Request-Id`（合法请求头 `[A-Za-z0-9_-]{1,64}` 会原样透传，否则服务端生成）。

### 聊天接口

- `POST /api/user/chat`：用户端
- `POST /api/admin/chat`：管理端

请求头：

```
Access-Token: dev-token
Content-Type: application/json
X-Request-Id: 可选，用于链路追踪
```

请求体（`extra` 字段禁止）：

```json
{
  "message": "现在几点了",
  "thread_id": "demo-1"
}
```

- `message`：必填，长度 1~4000。
- `thread_id`：可选，最长 64，仅允许 `[A-Za-z0-9_-]`；不传由服务端生成。同一 `thread_id` 会复用历史消息（进程内保留最近 20 条），同一会话同时只允许一个请求（否则 409）。

响应为 `text/event-stream`（`Cache-Control: no-cache`、`X-Accel-Buffering: no`），帧格式为：

```
event: <事件名>
data: <单行 JSON>

```

| 事件 | data 内容 | 说明 |
| --- | --- | --- |
| `meta` | `{"request_id","thread_id","port"}` | 流开始的第一帧，返回会话编号 |
| `delta` | `{"text"}` | 回答文本增量，按顺序拼接得到完整回答 |
| `tool` | `status=start`：`{"name","status"}`；`status=end`：`{"name","status","ok","cached","elapsed_ms","summary"}` | 工具/子智能体执行进度，`summary` 已脱敏并截断 |
| `done` | `{"status":"completed","thread_id","elapsed_ms"}` | 正常终态，历史已写入会话存储 |
| `error` | `{"code","message"}` | 流内异常终态（流已开始后不能再改 HTTP 状态码） |

以“现在几点了”为例的实际流（节选，ID 与耗时每次不同）：

```
event: meta
data: {"request_id":"a0675d46971f411abf999ca9fbfc22bb","thread_id":"e5642efb2845495883e4ce1762ea3b12","port":"user"}

event: tool
data: {"name":"get_current_time","status":"start"}

event: tool
data: {"name":"get_current_time","status":"end","ok":true,"cached":false,"elapsed_ms":0.1,"summary":"{\"now\": \"2026-12-16T16:04:21+08:00\"}"}

event: done
data: {"status":"completed","thread_id":"e5642efb2845495883e4ce1762ea3b12","elapsed_ms":5.3}
```

流空闲超过 `CHAT_STREAM_HEARTBEAT_SECONDS` 会收到注释帧 `: keep-alive`（不是业务事件，客户端解析时忽略以 `:` 开头的行）。

### 错误响应

流开始前的错误统一返回 JSON：

```json
{"code": "UNAUTHORIZED", "message": "登录凭证无效或已过期。", "request_id": "..."}
```

| 场景 | HTTP 状态 | code |
| --- | --- | --- |
| 缺少或错误的 `Access-Token` | 401 | `UNAUTHORIZED` |
| 请求体字段/格式不合法 | 422 | `PARAM_VALIDATION_FAILED` |
| 并发达到上限 | 429 | `SERVICE_BUSY` |
| 同一 `thread_id` 上一条消息还在处理 | 409 | `SERVICE_BUSY` |
| 启动装配尚未完成 | 503 | `SERVICE_NOT_READY` |
| 未捕获异常 | 500 | `INTERNAL_ERROR` |

流开始后模型/内部错误通过 SSE `error` 事件返回（如 `MODEL_ERROR`、`INTERNAL_ERROR`）；工具失败不会中断流，而是作为结构化失败回执交给模型继续组织回答。

## 项目结构

```
agent-foundation-template/
├── config.py                 # Settings 配置加载、优先级与启动校验
├── main.py                   # FastAPI 入口：app = create_app()
├── .env.example              # 配置示例（复制为 .env 使用，不要提交真实 .env / app.conf）
├── requirements.txt          # 运行依赖（精确锁定）
├── requirements-dev.txt      # 开发依赖（pytest / ruff）
├── pyproject.toml            # ruff 与 pytest 配置
├── AGENTS.md                 # 开发与 AI 协作约定（架构红线/风格/测试/提交）
├── scripts/
│   └── smoke_chat.py         # 对运行中服务发聊天并打印 SSE 的冒烟脚本
├── deploy/
│   ├── Dockerfile            # 单 worker 镜像（非 root 运行 + HEALTHCHECK）
│   └── docker-compose.yml    # 本地/单机部署示例
├── docs/
│   ├── architecture.md       # 架构、请求链路、模块职责与扩展点
│   └── reuse-guide.md        # 从模板创建新项目的步骤与保留/替换清单
├── data/knowledge/           # 本地知识库文档（.md / .txt），示例：getting-started.md、faq.md
└── src/
    ├── api/                  # FastAPI 应用工厂、lifespan、探活、聊天路由、SSE 流、HTTP 中间件
    ├── agent/
    │   ├── supervisor.py     # 总控智能体：提示词装配 + 模型循环 + 工具调用 + 委派
    │   ├── runtime.py        # ChatRuntime 协议、DemoRuntime、OpenAICompatRuntime
    │   ├── bootstrap.py      # 启动装配：知识库/工具/Skill/子智能体/执行器总装
    │   ├── skills.py         # SKILL.md 加载与端口过滤
    │   ├── subagents.py      # subagents.yaml 加载与校验
    │   ├── prompts.yaml      # 总控/端口/委派提示词
    │   ├── subagents.yaml    # 子智能体声明：knowledge_agent、ops_agent
    │   ├── ports.py          # 端口到提示词映射
    │   ├── admission.py      # 进程内并发池与同会话锁
    │   └── conversation.py   # 进程内有界会话历史
    ├── SKILL/                # 业务方法论（Markdown）：general-qa、admin-ops
    ├── tools/
    │   ├── base.py           # Tool / ToolContext 数据结构
    │   ├── registry.py       # 工具注册与 OpenAI schema 生成
    │   ├── policy.py         # 端口白名单策略
    │   ├── execution.py      # 统一执行器：校验/缓存/预算/超时/异常回执
    │   ├── common_tools.py   # 示例工具：knowledge_search、get_current_time、admin_stats
    │   └── skill_tools.py    # read_skill 工具
    ├── rag/
    │   ├── embeddings.py     # Embedding 协议与离线 HashingEmbedding
    │   ├── vector_store.py   # 内存向量库与余弦检索
    │   └── retriever.py      # 文档切分、知识库构建与检索
    ├── infra/                # 异常体系、审计日志、日志与 request_id
    ├── schema/               # API 请求/SSE 模型、RunContext
    ├── utils/                # Access-Token 鉴权、敏感信息脱敏
    └── tests/                # 9 个测试文件，31 个离线用例
```

## 二次开发速查

完整步骤、保留/替换清单与上线检查表见 [`docs/reuse-guide.md`](docs/reuse-guide.md)，请求链路和各模块职责见 [`docs/architecture.md`](docs/architecture.md)。

**新增一个工具**：返回 `Tool` 并在 `src/agent/bootstrap.py` 注册即可，超时、参数校验、缓存、预算、端口权限自动生效。

```python
from src.infra.exceptions import BusinessError, ErrorCode
from src.schema.api_schema import PortType
from src.tools.base import Tool, ToolContext


async def query_order(arguments: dict, context: ToolContext) -> str:
    order_id = str(arguments.get("order_id", "")).strip()
    if not order_id:
        raise BusinessError(ErrorCode.PARAM_VALIDATION_FAILED, "order_id 不能为空")
    return f'{{"order_id": "{order_id}", "status": "已发货"}}'


def build_order_tools() -> list[Tool]:
    return [
        Tool(
            name="query_order",
            description="按订单号查询订单状态。",
            parameters={
                "type": "object",
                "properties": {"order_id": {"type": "string", "description": "订单号"}},
                "required": ["order_id"],
                "additionalProperties": False,
            },
            handler=query_order,
            ports=frozenset({PortType.USER, PortType.ADMIN}),
        )
    ]
```

**新增一个 Skill**：创建 `src/SKILL/<name>/SKILL.md`，目录名与 `name` 一致，`metadata.ports` 取 `both` / `user` / `admin`：

```markdown
---
name: refund-guide
description: 退款问题处理流程：先核验订单，再说明规则，最后给出办理步骤。
metadata:
  ports: "user"
  version: "0.1.0"
  progress_message: "正在核对退款规则。"
---

# 退款处理
1. ...
```

**新增一个子智能体**：在 `src/agent/subagents.yaml` 加条目，`tools` 只能引用已注册工具，`ports` 控制可委派端：

```yaml
- name: order_agent
  enabled: true
  description: 查询订单状态并整理结论。
  ports: [user, admin]
  tools: [query_order]
  system_prompt: |
    你是订单查询专员，只根据 query_order 返回结果回答，不编造数据。
```

**替换知识库向量**：实现 `Embedding` 协议（`dim` + `async embed(texts)`）并在 `bootstrap.py` 替换 `HashingEmbedding()`；演示哈希向量只匹配字面词，生产必须换成语义向量模型。**替换鉴权**：改写 `src/utils/auth.py` 的 `get_identity()`，保持返回 `Identity(user_id=...)`。**替换持久化**：保持 `ConversationStore` / `AuditLog` 接口不变，内部换成 Redis / MySQL。

## 测试与代码检查

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
```

测试完全离线，不访问真实模型或外部网络，覆盖健康探针、配置优先级与校验、双端聊天 SSE 流程、会话复用、鉴权、工具校验/预算/超时/缓存、端口隔离、Skill 加载、知识库检索、OpenAI 兼容流式解析与子智能体委派。

## 部署

**Docker Compose（推荐本地/单机）**

```powershell
$env:ACCESS_TOKENS = "replace-with-a-strong-token"
docker compose -f deploy/docker-compose.yml up --build -d
docker compose -f deploy/docker-compose.yml logs -f app
```

也可以把变量写进 `deploy/.env`（不要提交），compose 会自动读取。默认把仓库的 `data/` 以只读方式挂载到容器 `/app/data`，替换知识文档后重启容器即可重建索引。

**直接构建镜像**

```powershell
docker build -f deploy/Dockerfile -t agent-foundation-template .
docker run --rm -p 8000:8000 -e ACCESS_TOKENS=replace-me agent-foundation-template
```

**生产注意事项**

- 模板的并发池、会话锁、会话历史、审计日志、向量索引都在**进程内**。迁移到 Redis / MySQL / 独立向量库之前，必须保持 `uvicorn --workers 1` 和单副本；否则并发上限、同会话串行和历史共享都会失效。
- `ACCESS_TOKENS=dev-token` 只是本地演示凭证，生产必须替换为强随机值并接入真实账号/JWT 鉴权。
- `HashingEmbedding` 只用于离线演示，真实 RAG 请替换为 bge-m3 等语义向量实现。
- SSE 经过 Nginx 等反向代理时关闭响应缓冲并放宽读超时（例如 `proxy_buffering off;`、`proxy_read_timeout 300s;`）；应用响应已设置 `X-Accel-Buffering: no`。
- 不提交 `.env`、`app.conf` 或任何真实密钥；部署前确认 `pytest` 与 `ruff` 全绿。

## 模板边界

这套基座刻意保持轻量，不包含：数据库持久化、真实账号体系、多租户、前端页面、分布式限流/锁、持久化向量库、业务示例以外的工具与知识。`admin_stats`、`knowledge_search`、`general-qa`、`admin-ops` 等都是演示用占位，创建新项目时按 [`docs/reuse-guide.md`](docs/reuse-guide.md) 替换。