"""鉴权、参数校验、双端 SSE 聊天与端口工具差异测试。"""

from __future__ import annotations

from src.tests.conftest import parse_sse


def test_chat_requires_access_token(client):
    response = client.post("/api/user/chat", json={"message": "你好"})
    assert response.status_code == 401
    payload = response.json()
    assert payload["code"] == "UNAUTHORIZED"
    assert payload["request_id"]
    assert response.headers["X-Request-Id"]


def test_chat_rejects_wrong_token(client):
    response = client.post("/api/user/chat", json={"message": "你好"}, headers={"Access-Token": "wrong"})
    assert response.status_code == 401


def test_chat_validates_payload(client, auth_headers):
    empty = client.post("/api/user/chat", json={"message": ""}, headers=auth_headers)
    assert empty.status_code == 422
    assert empty.json()["code"] == "PARAM_VALIDATION_FAILED"

    extra = client.post("/api/user/chat", json={"message": "你好", "unknown": 1}, headers=auth_headers)
    assert extra.status_code == 422


def test_user_chat_streams_sse(client, auth_headers, app):
    response = client.post(
        "/api/user/chat",
        json={"message": "模板架构包含哪些模块"},
        headers={**auth_headers, "X-Request-Id": "req-demo-1"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["X-Request-Id"] == "req-demo-1"

    events = parse_sse(response.text)
    names = [name for name, _ in events]
    assert names[0] == "meta"
    assert names[-1] == "done"
    assert "delta" in names
    assert "tool" in names

    meta = events[0][1]
    assert meta["request_id"] == "req-demo-1"
    assert meta["port"] == "user"
    assert meta["thread_id"]

    tool_events = [data for name, data in events if name == "tool"]
    assert [event["status"] for event in tool_events] == ["start", "end"]
    assert tool_events[0]["name"] == "knowledge_search"
    assert tool_events[1]["ok"] is True

    answer = "".join(data["text"] for name, data in events if name == "delta")
    assert "演示模式" in answer
    assert "getting-started.md" in answer

    done = events[-1][1]
    assert done["status"] == "completed"
    assert done["thread_id"] == meta["thread_id"]

    audit_events = [record.event for record in app.state.audit_log.list_for_request("req-demo-1")]
    assert "tool.knowledge_search" in audit_events
    assert "chat.completed" in audit_events


def test_thread_history_is_reused(client, auth_headers, app):
    first = client.post(
        "/api/user/chat",
        json={"message": "现在几点", "thread_id": "thread-demo"},
        headers=auth_headers,
    )
    assert first.status_code == 200
    events = parse_sse(first.text)
    assert events[0][1]["thread_id"] == "thread-demo"
    assert any(name == "tool" and data["name"] == "get_current_time" for name, data in events)

    history = app.state.conversation_store.get("thread-demo")
    assert len(history) == 2
    assert history[0] == {"role": "user", "content": "现在几点"}
    assert history[1]["role"] == "assistant"

    second = client.post(
        "/api/user/chat",
        json={"message": "谢谢", "thread_id": "thread-demo"},
        headers=auth_headers,
    )
    assert second.status_code == 200
    assert len(app.state.conversation_store.get("thread-demo")) == 4


def test_admin_port_has_admin_tool_but_user_port_does_not(client, auth_headers):
    message = "帮我统计一下审计记录"
    admin_response = client.post("/api/admin/chat", json={"message": message}, headers=auth_headers)
    assert admin_response.status_code == 200
    admin_events = parse_sse(admin_response.text)
    admin_tool_ends = [
        data for name, data in admin_events if name == "tool" and data.get("status") == "end"
    ]
    assert admin_tool_ends[0]["name"] == "admin_stats"
    assert admin_tool_ends[0]["ok"] is True

    user_response = client.post("/api/user/chat", json={"message": message}, headers=auth_headers)
    assert user_response.status_code == 200
    user_events = parse_sse(user_response.text)
    user_tool_names = {data["name"] for name, data in user_events if name == "tool"}
    assert "admin_stats" not in user_tool_names
    assert "knowledge_search" in user_tool_names