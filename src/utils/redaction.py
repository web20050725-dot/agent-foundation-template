"""敏感信息脱敏。

日志、工具回执摘要和异常提示在输出前统一经过这里，避免密钥或手机号泄露。
"""

from __future__ import annotations

import re

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"sk-[A-Za-z0-9_-]{6,}"), "sk-***"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._-]+"), r"\1***"),
    (re.compile(r"(?i)(access-token\s*[:=]\s*)\S+"), r"\1***"),
    (re.compile(r"(?<!\d)((?:\+?86[- ]?)?1[3-9]\d)\d{4}(\d{4})(?!\d)"), r"\1****\2"),
)


def redact_sensitive(text: str) -> str:
    """把文本中的密钥、Bearer Token、手机号替换为掩码。"""
    result = text
    for pattern, replacement in _SECRET_PATTERNS:
        result = pattern.sub(replacement, result)
    return result