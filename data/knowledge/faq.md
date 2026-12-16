# 常见问题

## 如何切换成真实大模型？

在 `.env` 或 `app.conf` 中配置 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL` 三项后重启服务。启动装配会检测到三项齐全，自动从离线演示模型切换为 OpenAI 兼容流式接口。

## 如何新增一个工具？

在 `src/tools/` 中定义异步处理函数，构造 `Tool` 对象并声明 name、description、JSON Schema、handler 和 ports，然后在 `src/agent/bootstrap.py` 中注册到 `ToolRegistry`。如果希望子智能体也能调用，还要在 `src/agent/subagents.yaml` 的 tools 列表中加入工具名。

## 如何新增一个业务方法 Skill？

在 `src/SKILL/` 下新建目录并放入 `SKILL.md`，frontmatter 必须包含 name、description 与 metadata.ports（both、user 或 admin）。启动时会严格校验，不合法会直接失败。

## 为什么只允许单 Worker 启动？

模板的会话历史、并发计数、同会话锁和审计日志都在进程内保存，多 Worker 会导致状态不一致。需要水平扩展时，应先把这些状态迁移到 Redis 或数据库。