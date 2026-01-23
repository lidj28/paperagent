"""XSS Protection Utilities

Phase 4 质量保障：XSS 防护工具。

提供：
1. HTML 转义
2. 输入清理
3. 安全的 HTML 渲染
4. URL 验证
"""
import re
import html
from typing import Optional, Union
from urllib.parse import urlparse, urljoin


# =============================================================================
# HTML 转义
# =============================================================================

def escape_html(text: str) -> str:
    """转义 HTML 特殊字符

    将 <, >, &, ', " 转换为对应的 HTML 实体。

    Args:
        text: 原始文本

    Returns:
        转义后的文本
    """
    if not isinstance(text, str):
        text = str(text)
    return html.escape(text, quote=True)


def unescape_html(text: str) -> str:
    """反转义 HTML 实体

    Args:
        text: 包含 HTML 实体的文本

    Returns:
        反转义后的文本
    """
    if not isinstance(text, str):
        text = str(text)
    return html.unescape(text)


# =============================================================================
# 输入清理
# =============================================================================

# 危险的 HTML 标签
DANGEROUS_TAGS = {
    'script', 'iframe', 'object', 'embed', 'applet',
    'meta', 'link', 'style', 'base', 'form',
}

# 危险的 HTML 属性
DANGEROUS_ATTRS = {
    'onload', 'onerror', 'onclick', 'onmouseover', 'onmouseout',
    'onkeydown', 'onkeyup', 'onkeypress', 'onfocus', 'onblur',
    'onsubmit', 'onreset', 'onchange', 'oninput', 'onscroll',
    'ondrag', 'ondrop', 'oncontextmenu', 'onwheel',
    'formaction', 'action', 'srcdoc', 'xlink:href',
}

# 允许的 URL 协议
ALLOWED_PROTOCOLS = {'http', 'https', 'mailto', 'tel', 'ftp'}


def strip_tags(text: str) -> str:
    """移除所有 HTML 标签

    Args:
        text: 可能包含 HTML 的文本

    Returns:
        纯文本
    """
    if not isinstance(text, str):
        text = str(text)
    # 移除所有标签
    clean = re.sub(r'<[^>]+>', '', text)
    return clean.strip()


def sanitize_html(
    text: str,
    allowed_tags: Optional[set[str]] = None,
    allowed_attrs: Optional[set[str]] = None,
) -> str:
    """清理 HTML，移除危险标签和属性

    Args:
        text: 原始 HTML 文本
        allowed_tags: 允许的标签集合，默认只允许安全的格式化标签
        allowed_attrs: 允许的属性集合

    Returns:
        清理后的 HTML
    """
    if not isinstance(text, str):
        text = str(text)

    if allowed_tags is None:
        allowed_tags = {
            'p', 'br', 'strong', 'b', 'em', 'i', 'u',
            'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
            'ul', 'ol', 'li', 'blockquote', 'code', 'pre',
            'a', 'img', 'span', 'div', 'table', 'tr', 'td', 'th',
        }

    if allowed_attrs is None:
        allowed_attrs = {
            'href', 'src', 'alt', 'title', 'class', 'id',
            'width', 'height', 'target', 'rel',
        }

    # 移除危险标签及其内容
    for tag in DANGEROUS_TAGS:
        # 移除完整标签
        text = re.sub(
            rf'<{tag}[^>]*>.*?</{tag}>',
            '',
            text,
            flags=re.IGNORECASE | re.DOTALL
        )
        # 移除自闭合标签
        text = re.sub(
            rf'<{tag}[^>]*/?>',
            '',
            text,
            flags=re.IGNORECASE
        )

    # 移除危险属性
    for attr in DANGEROUS_ATTRS:
        text = re.sub(
            rf'\s+{attr}\s*=\s*["\'][^"\']*["\']',
            '',
            text,
            flags=re.IGNORECASE
        )
        # 无引号的属性值
        text = re.sub(
            rf'\s+{attr}\s*=\s*[^\s>]+',
            '',
            text,
            flags=re.IGNORECASE
        )

    # 移除 javascript: 协议
    text = re.sub(
        r'(href|src)\s*=\s*["\']?\s*javascript:[^"\'>\s]*',
        r'\1=""',
        text,
        flags=re.IGNORECASE
    )

    # 移除 data: 协议（可能用于 XSS）
    text = re.sub(
        r'(src)\s*=\s*["\']?\s*data:[^"\'>\s]*',
        r'\1=""',
        text,
        flags=re.IGNORECASE
    )

    # 移除不在允许列表中的标签（保留内容）
    def replace_tag(match: re.Match) -> str:
        tag_content = match.group(0)
        tag_name = re.match(r'</?([a-zA-Z0-9]+)', tag_content)
        if tag_name and tag_name.group(1).lower() in allowed_tags:
            return tag_content
        return ''

    text = re.sub(r'</?[a-zA-Z0-9]+[^>]*/?>', replace_tag, text)

    return text.strip()


def sanitize_input(text: str, max_length: Optional[int] = None) -> str:
    """清理用户输入

    移除 HTML 标签，转义特殊字符，限制长度。

    Args:
        text: 用户输入
        max_length: 最大长度限制

    Returns:
        清理后的输入
    """
    if not isinstance(text, str):
        text = str(text)

    # 移除所有 HTML 标签
    text = strip_tags(text)

    # 移除控制字符（保留换行和制表符）
    text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)

    # 标准化空白字符
    text = re.sub(r'\s+', ' ', text)
    text = text.strip()

    # 限制长度
    if max_length and len(text) > max_length:
        text = text[:max_length]

    return text


# =============================================================================
# URL 验证
# =============================================================================

def is_safe_url(url: str, allowed_hosts: Optional[set[str]] = None) -> bool:
    """检查 URL 是否安全

    Args:
        url: 要检查的 URL
        allowed_hosts: 允许的主机名集合，None 表示允许所有

    Returns:
        True 如果 URL 安全
    """
    if not url or not isinstance(url, str):
        return False

    try:
        parsed = urlparse(url.strip())

        # 检查协议
        if parsed.scheme and parsed.scheme.lower() not in ALLOWED_PROTOCOLS:
            return False

        # 检查危险的协议伪装
        if url.lower().startswith('javascript:'):
            return False
        if url.lower().startswith('data:'):
            return False
        if url.lower().startswith('vbscript:'):
            return False

        # 检查主机名
        if allowed_hosts and parsed.netloc:
            host = parsed.netloc.lower()
            # 移除端口号
            if ':' in host:
                host = host.split(':')[0]
            if host not in allowed_hosts:
                return False

        return True

    except Exception:
        return False


def sanitize_url(url: str) -> str:
    """清理 URL

    Args:
        url: 原始 URL

    Returns:
        清理后的 URL，如果不安全则返回空字符串
    """
    if not is_safe_url(url):
        return ""

    # 移除空白字符
    url = url.strip()

    # 确保使用安全协议
    if not urlparse(url).scheme:
        url = f"https://{url}"

    return url


def make_absolute_url(base_url: str, relative_url: str) -> str:
    """将相对 URL 转换为绝对 URL

    Args:
        base_url: 基础 URL
        relative_url: 相对 URL

    Returns:
        绝对 URL
    """
    if not base_url or not relative_url:
        return relative_url

    return urljoin(base_url, relative_url)


# =============================================================================
# JSON 安全输出
# =============================================================================

def safe_json_string(text: str) -> str:
    """将字符串转换为可安全嵌入 JSON 的格式

    转义特殊字符，防止 JSON 注入。

    Args:
        text: 原始字符串

    Returns:
        安全的 JSON 字符串
    """
    if not isinstance(text, str):
        text = str(text)

    # 转义 JSON 特殊字符
    text = text.replace('\\', '\\\\')
    text = text.replace('"', '\\"')
    text = text.replace('\n', '\\n')
    text = text.replace('\r', '\\r')
    text = text.replace('\t', '\\t')

    # 转义 HTML/XML 特殊字符
    text = text.replace('<', '\\u003c')
    text = text.replace('>', '\\u003e')
    text = text.replace('&', '\\u0026')

    return text


def sanitize_dict(
    data: dict,
    escape_values: bool = True,
    max_depth: int = 10,
    _depth: int = 0,
) -> dict:
    """递归清理字典中的字符串值

    Args:
        data: 原始字典
        escape_values: 是否转义 HTML
        max_depth: 最大递归深度
        _depth: 当前深度（内部使用）

    Returns:
        清理后的字典
    """
    if _depth > max_depth:
        return data

    result = {}
    for key, value in data.items():
        # 清理键
        if isinstance(key, str):
            key = sanitize_input(key)

        # 清理值
        if isinstance(value, str):
            if escape_values:
                value = escape_html(value)
            else:
                value = sanitize_input(value)
        elif isinstance(value, dict):
            value = sanitize_dict(value, escape_values, max_depth, _depth + 1)
        elif isinstance(value, list):
            value = [
                sanitize_dict(item, escape_values, max_depth, _depth + 1)
                if isinstance(item, dict)
                else escape_html(item) if isinstance(item, str) and escape_values
                else sanitize_input(item) if isinstance(item, str)
                else item
                for item in value
            ]

        result[key] = value

    return result


# =============================================================================
# Content Security Policy 辅助
# =============================================================================

def generate_csp_header(
    default_src: str = "'self'",
    script_src: Optional[str] = None,
    style_src: Optional[str] = None,
    img_src: Optional[str] = None,
    connect_src: Optional[str] = None,
    font_src: Optional[str] = None,
    frame_src: Optional[str] = "'none'",
    report_uri: Optional[str] = None,
) -> str:
    """生成 Content-Security-Policy 头

    Args:
        default_src: 默认资源来源
        script_src: 脚本来源
        style_src: 样式来源
        img_src: 图片来源
        connect_src: 连接来源（XHR, WebSocket）
        font_src: 字体来源
        frame_src: iframe 来源
        report_uri: 违规报告 URL

    Returns:
        CSP 头值
    """
    directives = [f"default-src {default_src}"]

    if script_src:
        directives.append(f"script-src {script_src}")
    if style_src:
        directives.append(f"style-src {style_src}")
    if img_src:
        directives.append(f"img-src {img_src}")
    if connect_src:
        directives.append(f"connect-src {connect_src}")
    if font_src:
        directives.append(f"font-src {font_src}")
    if frame_src:
        directives.append(f"frame-src {frame_src}")
    if report_uri:
        directives.append(f"report-uri {report_uri}")

    return "; ".join(directives)


# =============================================================================
# 导出
# =============================================================================

__all__ = [
    # HTML 转义
    "escape_html",
    "unescape_html",
    # 输入清理
    "strip_tags",
    "sanitize_html",
    "sanitize_input",
    # URL 验证
    "is_safe_url",
    "sanitize_url",
    "make_absolute_url",
    # JSON 安全
    "safe_json_string",
    "sanitize_dict",
    # CSP
    "generate_csp_header",
]
