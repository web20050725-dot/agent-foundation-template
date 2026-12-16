"""健康探针测试。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from src.api.application import create_app


def test_health_probes_after_startup(client):
    live = client.get("/health/live")
    assert live.status_code == 200
    assert live.json() == {"status": "ok"}
    assert live.headers["cache-control"] == "no-store"

    startup = client.get("/health/startup")
    assert startup.status_code == 200
    assert startup.json() == {"status": "ready"}

    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json() == {
        "status": "ready",
        "checks": {"startup": "ok", "agent": "ok", "knowledge_index": "ok"},
    }


def test_ready_and_startup_fail_before_lifespan(settings):
    # 不使用上下文管理器时不会执行 lifespan，模拟“尚未完成启动装配”。
    app = create_app(settings)
    client = TestClient(app)
    startup = client.get("/health/startup")
    assert startup.status_code == 503
    assert startup.json() == {"status": "starting"}

    ready = client.get("/health/ready")
    assert ready.status_code == 503
    payload = ready.json()
    assert payload["status"] == "not_ready"
    assert payload["checks"]["startup"] == "failed"
    assert payload["checks"]["agent"] == "failed"
    assert payload["checks"]["knowledge_index"] == "failed"

    live = client.get("/health/live")
    assert live.status_code == 200