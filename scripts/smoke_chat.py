"""命令行冒烟脚本：对运行中的服务发起一次聊天请求并解析 SSE 事件。

用法（在模板仓根目录执行）：
    .\\.venv\\Scripts\\python.exe scripts\\smoke_chat.py --message "现在几点了"
    .\\.venv\\Scripts\\python.exe scripts\\smoke_chat.py --port admin --message "查看运行时审计统计"
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from typing import Any

import httpx


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="向 /api/<port>/chat 发起 SSE 聊天并打印事件")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="服务地址")
    parser.add_argument("--port", choices=("user", "admin"), default="user", help="业务端")
    parser.add_argument("--message", default="这个模板支持哪些能力？", help="用户消息")
    parser.add_argument("--token", default="dev-token", help="Access-Token 请求头")
    parser.add_argument("--thread-id", default=None, help="会话编号，可选")
    parser.add_argument("--timeout", type=float, default=120.0, help="读取超时（秒）")
    return parser


async def run(args: argparse.Namespace) -> int:
    url = f"{args.base_url.rstrip('/')}/api/{args.port}/chat"
    body: dict[str, Any] = {"message": args.message}
    if args.thread_id:
        body["thread_id"] = args.thread_id
    headers = {"Access-Token": args.token, "Accept": "text/event-stream"}
    timeout = httpx.Timeout(args.timeout, connect=5.0)

    event_name = "message"
    data_lines: list[str] = []
    answer_parts: list[str] = []
    failed = False
    completed = False

    def flush() -> None:
        nonlocal event_name, data_lines, failed, completed
        if not data_lines:
            event_name = "message"
            return
        raw = "\n".join(data_lines)
        try:
            payload: Any = json.loads(raw)
        except json.JSONDecodeError:
            payload = raw
        if event_name == "delta" and isinstance(payload, dict):
            answer_parts.append(str(payload.get("text", "")))
        elif event_name == "error":
            failed = True
            print(f"[error] {json.dumps(payload, ensure_ascii=False)}")
        elif event_name == "done":
            completed = True
            print(f"[done] {json.dumps(payload, ensure_ascii=False)}")
        else:
            print(f"[{event_name}] {json.dumps(payload, ensure_ascii=False)}")
        event_name = "message"
        data_lines = []

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream("POST", url, headers=headers, json=body) as response:
                if response.status_code >= 400:
                    await response.aread()
                    print(f"HTTP {response.status_code}: {response.text}")
                    return 1
                async for line in response.aiter_lines():
                    if line == "":
                        flush()
                        continue
                    if line.startswith(":"):
                        continue
                    if line.startswith("event:"):
                        event_name = line[len("event:"):].strip()
                    elif line.startswith("data:"):
                        data_lines.append(line[len("data:"):].strip())
                flush()
    except httpx.HTTPError as exc:
        print(f"请求失败：{exc}")
        print(f"请确认服务已启动：{url}")
        return 1

    if answer_parts:
        print(f"[answer] {''.join(answer_parts)}")
    if failed:
        return 1
    if not completed:
        print("流提前结束：未收到 done 事件。")
        return 1
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())