# Agent Foundation Template 快速上手

本模板是一套可复用的 AI 智能体后端基座，核心由五部分组成：接入层（FastAPI + SSE）、智能体编排层、工具与权限层、知识与 Skill 层、工程化门禁。

## 模块一览

- `src/api/`：应用工厂、生命周期、健康探针、聊天路由与 SSE 流式传输。
- `src/agent/`：总控智能体、子智能体配置、提示词模板、模型运行时、会话与准入控制。
- `src/tools/`：工具注册表、端口权限策略、统一执行器（超时、缓存、预算）与示例工具。
- `src/SKILL/`：业务方法库，每个目录一份 `SKILL.md`，通过 frontmatter 声明适用业务端。
- `src/rag/`：切分、向量化、向量存储与检索；默认使用离线哈希向量，生产替换为 bge-m3 与 Milvus。
- `src/infra/` 与 `src/utils/`：异常体系、日志、审计、脱敏与 Access-Token 鉴权。

## 一次聊天请求怎么走

1. 客户端携带 Access-Token 请求头调用 `/api/user/chat` 或 `/api/admin/chat`。
2. 路由完成鉴权后进入 `chat_core`：在线容量准入、同会话串行锁、读取会话历史。
3. 总控智能体装配系统提示词（含当前业务端的 Skill 目录和子智能体目录），调用模型运行时。
4. 模型需要资料时返回工具调用：执行器校验端口白名单、参数、超时与预算后执行工具。
5. 复杂任务可调用 `delegate_task` 委派给子智能体；子智能体只能使用 YAML 中声明的最小工具集。
6. 回答以 SSE 事件流返回：`meta`、`tool`、`delta`、`done`，异常时为 `error`；长任务期间发送心跳注释帧保活。

## 测试与验证

运行 `python -m pytest src/tests` 执行离线回归测试；模板默认使用演示模型，不需要联网或模型密钥。配置 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL` 后自动切换为 OpenAI 兼容的真实大模型。