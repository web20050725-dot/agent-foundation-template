"""Agent Foundation Template HTTP 应用入口。"""

from src.api.application import create_app

app = create_app()

__all__ = ["app", "create_app"]