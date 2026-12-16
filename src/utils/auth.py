"""请求头凭证解析。

模板沿用 Access-Token 请求头的约定，但只做轻量的共享令牌校验；
新项目应替换为自家账号体系或 JWT/网关签名校验。
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass

from fastapi import Request

from src.infra.exceptions import BusinessError, ErrorCode

ACCESS_TOKEN_HEADER = "Access-Token"


@dataclass(frozen=True)
class Identity:
    """通过认证的调用方身份；不要把原始 Token 放进上下文或日志。"""

    user_id: str


async def get_identity(request: Request) -> Identity:
    """FastAPI 依赖：从 Access-Token 请求头解析调用方身份。"""
    token = (request.headers.get(ACCESS_TOKEN_HEADER) or "").strip()
    if not token:
        raise BusinessError(
            ErrorCode.UNAUTHORIZED,
            "缺少 Access-Token 请求头。",
            http_status=401,
            public_message="请先登录后再访问。",
        )
    settings = request.app.state.settings
    matched = any(hmac.compare_digest(token, allowed) for allowed in settings.access_tokens)
    if not matched:
        raise BusinessError(
            ErrorCode.UNAUTHORIZED,
            "Access-Token 无效。",
            http_status=401,
            public_message="登录凭证无效或已过期。",
        )
    # 演示环境用令牌摘要生成稳定用户编号；生产应由账号服务返回真实 user_id。
    user_id = "user-" + hashlib.sha256(token.encode("utf-8")).hexdigest()[:8]
    return Identity(user_id=user_id)