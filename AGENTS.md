# AGENTS.md

本文件面向在本仓库工作的开发者与 AI 编码助手，说明必须遵守的架构边界、编码约定与验证方式。

## 项目定位

- 这是一个**可复用的智能体（Agent）服务基座模板**，不是具体业务系统。
- 技术栈：Python 3.12+、FastAPI、Pydantic、httpx、PyYAML、python-dotenv。
- 默认离线可运行：未配置 `LLM_*` 时使用 `DemoRuntime`；配置齐全后自动切换 `OpenAICompatRuntime`。
- 所有文档与代码注释使用中文；标识符、文件名使用英文。

## 常用命令

在仓库根目录执行（Windows 示例，其他系统替换为对应的 python 路径）：

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000
```

提交前必须保证 `pytest` 全部通过、`ruff check .` 零告警。

## 架构红线

1. **调用链**：`chat_routes` → `chat_stream.chat_core` → `SupervisorAgent.run` → `ToolExecutor.execute` → `Tool.handler`。
   路由层不直接调用工具或模型；智能体循环不直接调用 `Tool.handler`。
2. **权限在代码里校验**：工具和 Skill 的可用范围以 `ports` 为唯一事实源，不能只靠提示词约束模型。
   业务端越权必须由 `ToolPolicy` / `SkillCatalog` 在执行层拒绝。
3. **工具统一入口**：新增工具只写 `Tool` 定义并在 `bootstrap.py` 注册；超时、参数校验、缓存、预算、异常转回执由 `ToolExecutor` 统一负责，不要在业务 handler 里重复实现。
4. **工具失败不打断流**：工具内部异常由执行器转为结构化失败回执交给模型；只有模型调用失败、取消等才向上抛出。
5. **配置只走 Settings**：业务代码通过 `load_settings()` / `Settings` 读取配置，不散读 `os.environ`；资源路径统一用 `resolve_project_path()`，避免受启动目录影响。
6. **错误只抛 AppError 子类**：内部 `message` 只进日志，对外只返回 `public_message` 与稳定 `code`；不要泄露堆栈、SQL、密钥或上游响应正文。
7. **流式边界**：SSE 开始前的错误返回 JSON + HTTP 状态码；SSE 开始后的错误只能发送 `error` 事件，不能再改状态码。
8. **上下文干净**：`RunContext` / `ToolContext` 只放 `request_id`、`thread_id`、`port`、`user_id`，不携带原始 Token 或模型密钥。
9. **技能与子智能体**：Skill 目录名必须与 frontmatter 的 `name` 一致，`metadata.ports` 必填；`subagents.yaml` 只能引用已注册工具，加载阶段失败优于运行期静默失效。
10. **单进程假设**：容量池、会话锁、会话历史、审计日志都为进程内实现。没有完成迁移前，不要开启多 worker 或多副本。

## 代码风格

- 行宽 120，遵循 `pyproject.toml` 中 ruff 规则（`E/F/I/B/UP`）。
- 使用 `from __future__ import annotations` 与 Python 3.12+ 类型语法（`list[str]`、`X | None`）。
- 枚举对外值使用 `StrEnum`；数据结构优先 `dataclass(frozen=True)`。
- 模块顶部写清楚职责；新增文件、公共类、公共方法必须有简洁中文 docstring。
- 注释解释“为什么”和边界条件，不复述代码字面。
- 不引入未讨论的重型框架或新依赖；确需新增时同步更新 `requirements.txt` 并锁定版本。

## 测试约定

- 测试放在 `src/tests/`，不访问真实网络与真实模型：通过 `create_app(settings)` 注入配置、通过自定义 `ChatRuntime` / `httpx.MockTransport` 模拟模型。
- 新增工具至少覆盖：正常回执、缺参校验、端口越权、预算或超时中的关键项。
- 修改 SSE 行为必须更新 `test_chat_flow.py` 或补充对应事件断言。
- 修改配置加载或校验必须更新 `test_config.py`。

## 提交约定

- 采用 Conventional Commits：`feat:`、`fix:`、`docs:`、`refactor:`、`test:`、`chore:`。
- 提交信息用简短祈使句说明改了什么；正文补充原因与验证命令。
- 不提交 `.venv/`、`.env`、`app.conf`、`__pycache__/` 等本地产物。