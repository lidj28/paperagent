"""Sensitive Data Log Filter

Phase 3 可靠性增强：日志敏感信息过滤器。

自动过滤日志中的敏感信息：
1. API 密钥
2. 密码
3. 令牌
4. 个人信息
"""
import logging
import re
from typing import Any, Optional
from functools import lru_cache


# =============================================================================
# 敏感数据模式定义
# =============================================================================

SENSITIVE_PATTERNS = [
    # API Keys (降低最小长度以捕获更多模式)
    (r'(?i)(api[_-]?key|apikey)\s*[=:]\s*["\']?([a-zA-Z0-9_\-]{8,})["\']?', r'\1=***REDACTED***'),
    (r'(?i)(anthropic[_-]?api[_-]?key)\s*[=:]\s*["\']?([a-zA-Z0-9_\-]+)["\']?', r'\1=***REDACTED***'),
    (r'(?i)(openai[_-]?api[_-]?key)\s*[=:]\s*["\']?([a-zA-Z0-9_\-]+)["\']?', r'\1=***REDACTED***'),
    # sk- 前缀的 API keys
    (r'(?i)(sk-[a-zA-Z0-9_\-]{10,})', r'***REDACTED***'),

    # Tokens
    (r'(?i)(token|access_token|auth_token|bearer)\s*[=:]\s*["\']?([a-zA-Z0-9_\-\.]+)["\']?', r'\1=***REDACTED***'),
    (r'(?i)(Bearer\s+)([a-zA-Z0-9_\-\.]+)', r'\1***REDACTED***'),

    # Passwords
    (r'(?i)(password|passwd|pwd)\s*[=:]\s*["\']?([^\s"\']+)["\']?', r'\1=***REDACTED***'),

    # Secrets
    (r'(?i)(secret|secret_key|private_key)\s*[=:]\s*["\']?([a-zA-Z0-9_\-]+)["\']?', r'\1=***REDACTED***'),

    # Connection strings
    (r'(?i)(postgres|mysql|mongodb|redis)://([^:]+):([^@]+)@', r'\1://\2:***@'),

    # Email addresses (partial redaction)
    (r'([a-zA-Z0-9_.+-]+)@([a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)', r'***@\2'),

    # Credit card numbers (basic pattern)
    (r'\b(\d{4})[- ]?(\d{4})[- ]?(\d{4})[- ]?(\d{4})\b', r'\1-****-****-\4'),

    # IP addresses in sensitive context
    (r'(?i)(user[_-]?ip|client[_-]?ip)\s*[=:]\s*(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})', r'\1=***.***.***.***'),
]

# 编译正则表达式以提高性能
COMPILED_PATTERNS = [(re.compile(pattern), replacement) for pattern, replacement in SENSITIVE_PATTERNS]

# 敏感字段名（用于字典过滤）
SENSITIVE_FIELD_NAMES = {
    'password', 'passwd', 'pwd',
    'api_key', 'apikey', 'api-key',
    'token', 'access_token', 'auth_token', 'bearer_token',
    'secret', 'secret_key', 'private_key',
    'authorization', 'auth',
    'credential', 'credentials',
    'anthropic_api_key', 'openai_api_key',
}


# =============================================================================
# 过滤函数
# =============================================================================

def redact_sensitive(text: str) -> str:
    """过滤文本中的敏感信息

    Args:
        text: 原始文本

    Returns:
        过滤后的文本
    """
    if not text or not isinstance(text, str):
        return text

    result = text
    for pattern, replacement in COMPILED_PATTERNS:
        result = pattern.sub(replacement, result)

    return result


def redact_dict(data: dict, depth: int = 0, max_depth: int = 10) -> dict:
    """递归过滤字典中的敏感信息

    Args:
        data: 原始字典
        depth: 当前递归深度
        max_depth: 最大递归深度

    Returns:
        过滤后的字典
    """
    if depth > max_depth:
        return data

    result = {}
    for key, value in data.items():
        key_lower = key.lower().replace('-', '_')

        # 检查是否为敏感字段
        if key_lower in SENSITIVE_FIELD_NAMES:
            result[key] = '***REDACTED***'
        elif isinstance(value, dict):
            result[key] = redact_dict(value, depth + 1, max_depth)
        elif isinstance(value, list):
            result[key] = [
                redact_dict(item, depth + 1, max_depth) if isinstance(item, dict)
                else redact_sensitive(str(item)) if isinstance(item, str)
                else item
                for item in value
            ]
        elif isinstance(value, str):
            result[key] = redact_sensitive(value)
        else:
            result[key] = value

    return result


# =============================================================================
# 日志过滤器
# =============================================================================

class SensitiveDataFilter(logging.Filter):
    """日志敏感数据过滤器

    Usage:
        import logging
        from src.services.log_filter import SensitiveDataFilter

        # 添加到 handler
        handler = logging.StreamHandler()
        handler.addFilter(SensitiveDataFilter())

        # 或添加到 logger
        logger = logging.getLogger()
        logger.addFilter(SensitiveDataFilter())
    """

    def filter(self, record: logging.LogRecord) -> bool:
        """过滤日志记录中的敏感信息"""
        # 过滤消息
        if record.msg and isinstance(record.msg, str):
            record.msg = redact_sensitive(record.msg)

        # 过滤参数
        if record.args:
            if isinstance(record.args, dict):
                record.args = redact_dict(record.args)
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    redact_sensitive(arg) if isinstance(arg, str)
                    else redact_dict(arg) if isinstance(arg, dict)
                    else arg
                    for arg in record.args
                )

        return True


class SensitiveDataFormatter(logging.Formatter):
    """带敏感数据过滤的日志格式化器

    Usage:
        handler = logging.StreamHandler()
        handler.setFormatter(SensitiveDataFormatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        ))
    """

    def format(self, record: logging.LogRecord) -> str:
        # 先用父类格式化
        formatted = super().format(record)
        # 再过滤敏感信息
        return redact_sensitive(formatted)


# =============================================================================
# 便捷配置函数
# =============================================================================

def configure_secure_logging(
    level: int = logging.INFO,
    format_str: Optional[str] = None,
) -> None:
    """配置安全的日志系统

    Args:
        level: 日志级别
        format_str: 日志格式字符串
    """
    if format_str is None:
        format_str = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'

    # 获取根日志器
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # 移除现有的 handlers
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    # 添加带过滤的 handler
    handler = logging.StreamHandler()
    handler.setLevel(level)
    handler.setFormatter(SensitiveDataFormatter(format_str))
    handler.addFilter(SensitiveDataFilter())

    root_logger.addHandler(handler)


def add_filter_to_logger(logger: logging.Logger) -> None:
    """为指定 logger 添加敏感数据过滤器

    Args:
        logger: 要添加过滤器的 logger
    """
    # 添加到 logger 本身
    logger.addFilter(SensitiveDataFilter())

    # 添加到所有 handler
    for handler in logger.handlers:
        handler.addFilter(SensitiveDataFilter())
        if hasattr(handler, 'formatter') and handler.formatter:
            # 包装现有格式化器
            original_format = handler.formatter.format

            def secure_format(record: logging.LogRecord) -> str:
                return redact_sensitive(original_format(record))

            handler.formatter.format = secure_format


# =============================================================================
# 导出
# =============================================================================

__all__ = [
    'redact_sensitive',
    'redact_dict',
    'SensitiveDataFilter',
    'SensitiveDataFormatter',
    'configure_secure_logging',
    'add_filter_to_logger',
    'SENSITIVE_FIELD_NAMES',
]
