"""URL 格式化工具

参考 Cherry Studio 的实现，为不同 LLM Provider 格式化 API URL。

不同 Provider 对 URL 格式有不同要求：
- OpenAI: 需要 /v1 后缀
- Anthropic: 不需要 /v1 后缀
- Gemini: 需要 /v1beta 后缀
- OpenAI 兼容服务: 需要 /v1 后缀

这个模块负责归一化用户输入的 URL 到正确格式。
"""

import re
from typing import Optional
from urllib.parse import urlparse, urlunparse


# Provider URL 配置
PROVIDER_URL_CONFIG = {
    # OpenAI 及其兼容服务 - 需要 /v1
    "openai": {
        "default_url": "https://api.openai.com/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "openai-response": {
        "default_url": "https://api.openai.com/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "deepseek": {
        "default_url": "https://api.deepseek.com/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "moonshot": {
        "default_url": "https://api.moonshot.cn/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "zhipu": {
        "default_url": "https://open.bigmodel.cn/api/paas/v4",
        "requires_v1": False,  # 智谱使用 /v4
        "path_suffix": None,
    },
    "yi": {
        "default_url": "https://api.lingyiwanwu.com/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "siliconflow": {
        "default_url": "https://api.siliconflow.cn/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "groq": {
        "default_url": "https://api.groq.com/openai/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "together": {
        "default_url": "https://api.together.xyz/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "fireworks": {
        "default_url": "https://api.fireworks.ai/inference/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "mistral": {
        "default_url": "https://api.mistral.ai/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "ollama": {
        "default_url": "http://localhost:11434/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "newapi": {
        "default_url": None,  # 用户必须提供
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "cohere": {
        "default_url": "https://api.cohere.ai/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "perplexity": {
        "default_url": "https://api.perplexity.ai",
        "requires_v1": False,
        "path_suffix": None,
    },
    "xai": {
        "default_url": "https://api.x.ai/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "sambanova": {
        "default_url": "https://api.sambanova.ai/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "jina": {
        "default_url": "https://api.jina.ai/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "github-models": {
        "default_url": "https://models.inference.ai.azure.com",
        "requires_v1": False,
        "path_suffix": None,
    },
    "baichuan": {
        "default_url": "https://api.baichuan-ai.com/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "minimax": {
        "default_url": "https://api.minimax.chat/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "stepfun": {
        "default_url": "https://api.stepfun.com/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "doubao": {
        "default_url": "https://ark.cn-beijing.volces.com/api/v3",
        "requires_v1": False,  # 豆包使用 /v3
        "path_suffix": None,
    },
    "hunyuan": {
        "default_url": "https://api.hunyuan.cloud.tencent.com/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "spark": {
        "default_url": "https://spark-api-open.xf-yun.com/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },
    "giteeai": {
        "default_url": "https://ai.gitee.com/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },

    # Anthropic - 不需要 /v1
    "anthropic": {
        "default_url": "https://api.anthropic.com",
        "requires_v1": False,
        "path_suffix": None,
    },

    # Google Gemini - 需要 /v1beta
    "gemini": {
        "default_url": "https://generativelanguage.googleapis.com/v1beta",
        "requires_v1": False,
        "path_suffix": "/v1beta",
    },
    "google": {
        "default_url": "https://generativelanguage.googleapis.com/v1beta",
        "requires_v1": False,
        "path_suffix": "/v1beta",
    },

    # Azure OpenAI - 特殊处理
    "azure": {
        "default_url": None,  # 用户必须提供
        "requires_v1": False,
        "path_suffix": None,  # Azure URL 格式完全不同
    },
    "azure-openai": {
        "default_url": None,  # 用户必须提供
        "requires_v1": False,
        "path_suffix": None,  # Azure URL 格式完全不同
    },

    # OpenRouter
    "openrouter": {
        "default_url": "https://openrouter.ai/api/v1",
        "requires_v1": True,
        "path_suffix": "/v1",
    },

    # Custom/fallback - OpenAI compatible
    "custom": {
        "default_url": None,
        "requires_v1": True,
        "path_suffix": "/v1",
    },
}


def normalize_url(url: str) -> str:
    """移除 URL 尾部斜杠和多余空白"""
    if not url:
        return url
    return url.strip().rstrip("/")


def ensure_v1_suffix(url: str) -> str:
    """确保 URL 以 /v1 结尾（OpenAI 兼容服务）"""
    url = normalize_url(url)
    if not url:
        return url

    # 如果已经以 /v1 结尾，不做修改
    if url.endswith("/v1"):
        return url

    # 如果以 /v1/xxx 结尾（如 /v1/chat/completions），提取到 /v1
    if "/v1/" in url:
        idx = url.index("/v1/")
        return url[:idx + 3]

    # 添加 /v1 后缀
    return f"{url}/v1"


def remove_v1_suffix(url: str) -> str:
    """移除 URL 的 /v1 后缀（Anthropic 等不需要的服务）"""
    url = normalize_url(url)
    if not url:
        return url

    if url.endswith("/v1"):
        return url[:-3]
    return url


def ensure_path_suffix(url: str, suffix: str) -> str:
    """确保 URL 以指定后缀结尾"""
    url = normalize_url(url)
    if not url or not suffix:
        return url

    # 移除可能存在的旧后缀
    for old_suffix in ["/v1", "/v1beta", "/v2", "/v3", "/v4"]:
        if url.endswith(old_suffix):
            url = url[:-len(old_suffix)]
            break

    return f"{url}{suffix}"


def format_provider_url(provider_type: str, api_host: Optional[str] = None) -> str:
    """根据 Provider 类型格式化 API URL

    这是主要的 URL 格式化入口函数。

    Args:
        provider_type: Provider 类型（如 openai, anthropic, gemini 等）
        api_host: 用户提供的 API Host，如果为空则使用默认值

    Returns:
        格式化后的 API URL

    Examples:
        >>> format_provider_url("openai")
        'https://api.openai.com/v1'

        >>> format_provider_url("openai", "https://my-proxy.com")
        'https://my-proxy.com/v1'

        >>> format_provider_url("anthropic")
        'https://api.anthropic.com'

        >>> format_provider_url("gemini", "https://custom-gemini.com")
        'https://custom-gemini.com/v1beta'

    Raises:
        ValueError: 未知的 Provider 类型
    """
    provider_type_lower = provider_type.lower()
    config = PROVIDER_URL_CONFIG.get(provider_type_lower)

    # 未知 Provider，抛出错误
    if not config:
        supported = ", ".join(sorted(PROVIDER_URL_CONFIG.keys()))
        raise ValueError(
            f"不支持的 Provider 类型: {provider_type}。"
            f"支持的类型: {supported}"
        )

    # 使用默认 URL 或用户提供的 URL
    base_url = api_host or config.get("default_url")
    if not base_url:
        return api_host or ""

    base_url = normalize_url(base_url)

    # 根据配置处理 URL
    if config.get("requires_v1"):
        return ensure_v1_suffix(base_url)
    elif config.get("path_suffix"):
        return ensure_path_suffix(base_url, config["path_suffix"])
    else:
        return remove_v1_suffix(base_url)


def get_default_url(provider_type: str) -> Optional[str]:
    """获取 Provider 的默认 URL"""
    config = PROVIDER_URL_CONFIG.get(provider_type.lower())
    if config:
        return config.get("default_url")
    return None


def get_provider_config(provider_type: str) -> dict:
    """获取 Provider 的 URL 配置"""
    return PROVIDER_URL_CONFIG.get(provider_type.lower(), {
        "default_url": None,
        "requires_v1": True,
        "path_suffix": "/v1",
    })


# 常用 Provider 检测函数
def is_openai_compatible(provider_type: str) -> bool:
    """检查是否是 OpenAI 兼容的 Provider"""
    openai_compatible = {
        "openai", "openai-response", "deepseek", "moonshot", "yi",
        "siliconflow", "groq", "together", "fireworks", "mistral",
        "ollama", "newapi", "openrouter", "cohere", "perplexity",
        "xai", "sambanova", "jina", "github-models", "baichuan",
        "minimax", "stepfun", "doubao", "hunyuan", "spark", "giteeai",
        "azure", "azure-openai", "custom",
    }
    return provider_type.lower() in openai_compatible


def is_anthropic_provider(provider_type: str) -> bool:
    """检查是否是 Anthropic Provider"""
    return provider_type.lower() in {"anthropic"}


def is_google_provider(provider_type: str) -> bool:
    """检查是否是 Google/Gemini Provider"""
    return provider_type.lower() in {"gemini", "google"}


def is_azure_provider(provider_type: str) -> bool:
    """检查是否是 Azure Provider"""
    return provider_type.lower() in {"azure", "azure-openai"}


# Azure URL 特殊处理
def format_azure_url(
    resource_name: str,
    deployment_id: str,
    api_version: str = "2024-02-15-preview"
) -> str:
    """格式化 Azure OpenAI URL

    Azure OpenAI URL 格式：
    https://{resource-name}.openai.azure.com/openai/deployments/{deployment-id}

    Args:
        resource_name: Azure 资源名称
        deployment_id: 部署 ID
        api_version: API 版本

    Returns:
        格式化的 Azure URL
    """
    base = f"https://{resource_name}.openai.azure.com"
    return f"{base}/openai/deployments/{deployment_id}"


def parse_azure_url(url: str) -> dict:
    """解析 Azure OpenAI URL

    Returns:
        包含 resource_name, deployment_id 的字典
    """
    pattern = r"https://([^.]+)\.openai\.azure\.com/openai/deployments/([^/]+)"
    match = re.match(pattern, url)
    if match:
        return {
            "resource_name": match.group(1),
            "deployment_id": match.group(2),
        }
    return {}


__all__ = [
    "format_provider_url",
    "get_default_url",
    "get_provider_config",
    "normalize_url",
    "ensure_v1_suffix",
    "remove_v1_suffix",
    "ensure_path_suffix",
    "is_openai_compatible",
    "is_anthropic_provider",
    "is_google_provider",
    "is_azure_provider",
    "format_azure_url",
    "parse_azure_url",
    "PROVIDER_URL_CONFIG",
]
