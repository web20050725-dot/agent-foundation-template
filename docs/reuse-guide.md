# 复用指南：用模板创建新项目

本文按“复制模板 → 替换业务 → 验证上线”的顺序说明如何把这套基座变成你自己的新项目。

## 1. 复制并初始化仓库

将整个 `agent-foundation-template` 目录复制一份，改名为新项目目录（不要复制 `.venv/`、`__pycache__/`、`.pytest_cache/`、`.ruff_cache/`）：

```powershell
# 在模板仓上级目录执行示例
Copy-Item .\agent-foundation-template .\my-agent -Recurse
Set-Location .\my-agent
Remove-Item .\.venv, .\.pytest_cache, .\.ruff_cache -Recurse -Force -ErrorAction SilentlyContinue
git init
git add .
git commit -m "chore: bootstrap from agent-foundation-template"
```

```bash
# macOS / Linux
cp -R agent-foundation-template my-agent
cd my-agent
rm -rf .venv .pytest_cache .ruff_cache
git init && git add . && git commit -m "chore: bootstrap from agent-foundation-template"
```

然后创建虚拟环境并跑通基线：

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
```

测试与检查全绿后再开始改业务代码，保证起点可控。

## 2. 保留 / 替换 / 删除清单

| 类别 | 内容 | 建议 |
| --- | --- | --- |
| 直接保留 | `config.py`、`main.py` 入口、`src/api/application.py`、`lifespan.py`、`health.py`、`http_support.py`、`sse.py`、`chat_routes.py`、`chat_stream.py` | 保留主干；只按需扩展路由与请求字段 |
| 直接保留 | `src/tools/base.py`、`registry.py`、`policy.py`、`execution.py` | 安全边界核心，不要绕过 |
| 直接保留 | `src/infra/exceptions.py`、`logging.py`、`src/utils/redaction.py`、`src/agent/admission.py`、`conversation.py` | 先保留；生产替换内部实现，保持接口 |
| 直接保留 | `src/agent/runtime.py`、`supervisor.py`、`bootstrap.py`、`src/api/sse.py` | 主干流程；换模型只加 `ChatRuntime` 实现 |
| 按业务改写 | `src/agent/prompts.yaml`、`src/agent/subagents.yaml` | 换成你的角色设定与子智能体 |
| 按业务改写 | `src/tools/common_tools.py`（或新建 `src/tools/<domain>_tools.py`） | 删除 `admin_stats` 等示例工具，换成业务工具 |
| 按业务改写 | `src/SKILL/general-qa/`、`src/SKILL/admin-ops/` | 替换为你的业务方法论 Skill |
| 按业务改写 | `data/knowledge/*.md` | 清空示例文档，放入自己的知识资料 |
| 按业务改写 | `src/utils/auth.py`、`src/api/application.py` 的标题/版本/根路径名称 | 换成真实账号/JWT；改应用名 |
| 按业务改写 | `src/rag/embeddings.py`、`vector_store.py` | 演示版 `HashingEmbedding` 无真实语义，生产必须替换 |
| 按业务改写 | `src/tests/test_*.py`、`README.md`、`AGENTS.md`、`docs/` | 更新为新项目的契约与说明 |
| 部署文件 | `deploy/Dockerfile`、`deploy/docker-compose.yml` | 核对镜像版本、端口、环境变量后再用 |

> 保留 `src/` 这个包名能减少改动量；如果一定要改名，全局替换 import 并回归测试。

## 3. 最小改造步骤

### 3.1 改应用标识与配置

1. `src/api/application.py`：修改 `FastAPI(title=..., version=...)` 和根路由返回的 `name`。
2. `.env.example`：改成新项目的配置说明；`.env` 不提交。
3. `ACCESS_TOKENS`：开发默认 `dev-token`，任何共享环境都要换成强随机值（多个令牌用英文逗号分隔）。
4. 需要自定义配置项时：在 `Settings` 增加字段 → `load_settings()` 读取 → `_validate_settings()` 校验 → `.env.example` 补示例 → `test_config.py` 补测试。

### 3.2 接入真实模型

在 `.env` 或 `app.conf` 填入 OpenAI 兼容接口（`LLM_BASE_URL` 写完整前缀，代码会拼接 `/chat/completions`）：

```dotenv
LLM_BASE_URL=https://api.example.com/v1
LLM_API_KEY=sk-xxxx
LLM_MODEL=your-model-name
```

三项齐全后启动日志会显示 `runtime=OpenAICompatRuntime`；缺任意一项则回退 `DemoRuntime`。新供应商协议不兼容时，实现 `ChatRuntime` 并在 `src/agent/runtime.py` 的 `create_runtime()` 中增加分支；用现有 `test_openai_runtime.py` 的 `httpx.MockTransport` 方式补测试。

### 3.3 替换知识库（RAG）

1. 清空/替换 `data/knowledge/` 下的 `.md`、`.txt` 文件（默认递归加载，`KNOWLEDGE_DIR` 可改）。
2. 演示用 `HashingEmbedding` 只匹配字面词，不能理解同义改写。生产请实现 `Embedding` 协议（`dim` + `async embed(texts) -> list[list[float]]`），例如接入 bge-m3 / Embedding API，并在 `bootstrap.py` 注入：

```python
knowledge_base = KnowledgeBase(
    embedding=MyEmbedding(),          # 替换 HashingEmbedding()
    store=InMemoryVectorStore(),      # 数据量大时替换为持久化向量库实现
    root=resolve_project_path(settings.knowledge_dir),
    default_top_k=settings.knowledge_top_k,
)
```

保持 `Embedding` / `VectorStore` 的协议方法不变，`KnowledgeBase` 与 `knowledge_search` 工具无需改动。

### 3.4 写业务工具

1. 在 `src/tools/common_tools.py` 或新建 `src/tools/<domain>_tools.py` 中定义 `Tool`。
2. 必须显式声明 `ports`（哪些端可以调用）。
3. 在 `src/agent/bootstrap.py` 的工具列表里注册。
4. 子智能体要使用时，在 `src/agent/subagents.yaml` 的 `tools` 中引用。
5. 在 `src/tests/` 补充正常、缺参、越权、预算/超时等测试。

示例（订单查询工具）：

```python
from src.infra.exceptions import BusinessError, ErrorCode
from src.schema.api_schema import PortType
from src.tools.base import Tool, ToolContext


async def query_order(arguments: dict, context: ToolContext) -> str:
    order_id = str(arguments.get("order_id", "")).strip()
    if not order_id:
        raise BusinessError(ErrorCode.PARAM_VALIDATION_FAILED, "order_id 不能为空")
    # 这里替换为你的数据库/内部服务查询
    return f'{{"order_id": "{order_id}", "status": "已发货"}}'


def build_order_tools() -> list[Tool]:
    return [
        Tool(
            name="query_order",
            description="按订单号查询订单状态，返回 JSON。",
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

在 `bootstrap.py` 中把 `*build_order_tools(),` 加入注册列表即可，超时、缓存、预算、权限会自动生效。

### 3.5 写业务方法论 Skill

在 `src/SKILL/<name>/SKILL.md` 创建文件，目录名必须与 `name` 一致：

```markdown
---
name: refund-guide
description: 退款问题处理流程：先核验订单，再说明规则，最后给出办理步骤。
metadata:
  ports: "user"        # 可选值：both / user / admin
  version: "0.1.0"
  progress_message: "正在核对退款规则。"
---

# 退款处理

1. ……
2. ……
```

启动时会严格校验 frontmatter，缺少字段、名称不一致或 `ports` 非法都会直接启动失败。Skill 是给模型看的操作规程，不是可执行代码插件。

### 3.6 配置子智能体

编辑 `src/agent/subagents.yaml`：`tools` 只能引用已注册工具；`ports` 控制哪些端可以委派；`system_prompt` 写清职责与输出边界。子智能体共享主请求的工具调用次数与总时长预算，且不能再委派其他子智能体。

### 3.7 替换鉴权

模板的 `Access-Token` 只是共享令牌演示。接入真实账号体系时修改 `src/utils/auth.py` 的 `get_identity()`：校验 JWT/Session/网关签名，返回包含真实 `user_id` 的 `Identity`。路由与下游只依赖 `Identity.user_id`，无需改动。

### 3.8 扩展端口（可选）

例如新增 `manager` 端：`PortType` 加枚举值 → `prompts.yaml` 加端口提示词（`src/agent/ports.py` 映射）→ 新增 `/api/manager/chat` 路由 → 调整工具/Skill/子智能体的 `ports` 声明 → 补端口隔离测试。

## 4. 上线前检查清单

- [ ] `pytest -q` 全绿，`ruff check .` 零告警
- [ ] `ACCESS_TOKENS` 已替换，`.env` / `app.conf` 未被提交
- [ ] 真实模型配置齐全且 `LLM_BASE_URL` 不带多余路径
- [ ] 示例工具、示例 Skill、示例知识文档已替换或删除
- [ ] Embedding 已替换为具备语义能力的实现（若用于真实问答）
- [ ] 会话/并发/审计/向量库的持久化方案已确定；未迁移前保持单 worker 单副本
- [ ] 反向代理关闭响应缓冲（SSE 要求），并确认读超时大于最长回答时间
- [ ] 已用 `scripts/smoke_chat.py` 或 curl 验证 user/admin 两端的实际 SSE 输出

## 5. 常见坑

- **配置优先级**：根目录存在 `app.conf` 时只读它，不再读 `.env`；两者都会覆盖同名进程环境变量。改了 `.env` 不生效时先看有没有 `app.conf`。
- **Windows 大小写不敏感**：`src/SKILL` 与 `src/skills.py` 不冲突；新项目不要再建一个 `src/skills/` 目录，避免和 `SKILL` 混淆。
- **SSE 被代理缓冲**：Nginx 需要 `proxy_buffering off;`、`proxy_read_timeout` 调大；响应已带 `X-Accel-Buffering: no`。
- **Worker 数**：状态在进程内，`--workers 2` 或多副本会导致并发上限失效、同会话锁失效、历史不共享。迁移到 Redis/MySQL 后再扩。
- **工具失败语义**：工具失败不会让请求报错退出，而是把失败回执交给模型继续回答；只有模型调用失败或请求前准入失败才是 HTTP/流级错误。
- **不要把密钥交给模型或日志**：`RunContext`、`ToolContext` 不携带 Token；工具回执摘要已经过脱敏，但新增工具仍应避免在返回内容里放敏感信息。