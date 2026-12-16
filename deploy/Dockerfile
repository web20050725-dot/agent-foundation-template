# syntax=docker/dockerfile:1
# 构建上下文为仓库根目录：docker build -f deploy/Dockerfile -t agent-foundation-template .
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY config.py main.py ./
COPY src ./src
COPY data ./data

# 使用非 root 用户运行；如需写入本地文件，请挂载可写卷并调整权限。
RUN useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=2).status == 200 else 1)"]

# 模板的并发限制、会话、审计都保存在进程内，必须保持单 worker。
# 需要横向扩展时，先把这些状态迁移到 Redis / MySQL，再增加副本与 worker。
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]