"""LLM Service - Claude API wrapper"""
import base64
import json
import os
import subprocess
from enum import Enum
from pathlib import Path
from typing import Any

import anthropic

from src.config import get_settings


class ModelTier(str, Enum):
    """Model tiers for different tasks"""
    OPUS = "opus"       # 最高质量，复杂分析
    SONNET = "sonnet"   # 标准任务
    HAIKU = "haiku"     # 轻量任务


def _get_api_key_from_helper() -> str | None:
    """从 Claude Code 的 apiKeyHelper 获取 API 密钥"""
    # 尝试读取用户目录下的 Claude Code 配置
    claude_settings_paths = [
        Path.home() / ".claude" / "settings.json",
        Path(os.environ.get("USERPROFILE", "")) / ".claude" / "settings.json",
    ]

    for settings_path in claude_settings_paths:
        if settings_path.exists():
            try:
                with open(settings_path, 'r', encoding='utf-8') as f:
                    settings = json.load(f)

                # 获取 apiKeyHelper 命令
                api_key_helper = settings.get("apiKeyHelper")
                if api_key_helper:
                    # 执行命令获取 API 密钥
                    result = subprocess.run(
                        api_key_helper,
                        shell=True,
                        capture_output=True,
                        text=True,
                        timeout=10
                    )
                    if result.returncode == 0 and result.stdout.strip():
                        return result.stdout.strip()

                # 获取环境变量配置
                env_config = settings.get("env", {})
                if "ANTHROPIC_BASE_URL" in env_config:
                    os.environ.setdefault("ANTHROPIC_BASE_URL", env_config["ANTHROPIC_BASE_URL"])

            except Exception as e:
                print(f"Warning: Failed to read Claude settings from {settings_path}: {e}")

    return None


class LLMService:
    """
    LLM服务 - Claude API封装

    支持：
    - 文本生成
    - PDF分析（原生支持）
    - 图像分析
    - 多轮对话
    """

    def __init__(self):
        self.settings = get_settings()

        # 构建客户端参数，支持环境变量配置
        client_kwargs = {}

        # API Key: 优先使用配置 -> 环境变量 -> apiKeyHelper
        api_key = self.settings.llm.api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            api_key = _get_api_key_from_helper()

        if api_key:
            client_kwargs["api_key"] = api_key

        # Base URL: 从环境变量读取 (支持本地代理)
        base_url = os.environ.get("ANTHROPIC_BASE_URL")
        if base_url:
            client_kwargs["base_url"] = base_url

        self.client = anthropic.Anthropic(**client_kwargs)

    def _get_model(self, tier: ModelTier) -> str:
        """Get model name by tier"""
        if tier == ModelTier.OPUS:
            return self.settings.llm.opus_model
        elif tier == ModelTier.HAIKU:
            return self.settings.llm.haiku_model
        return self.settings.llm.model

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> str:
        """Generate text response"""
        model = self._get_model(tier)

        kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens or self.settings.llm.max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }

        if system_prompt:
            kwargs["system"] = system_prompt

        if temperature is not None:
            kwargs["temperature"] = temperature

        response = self.client.messages.create(**kwargs)
        return response.content[0].text

    async def analyze_pdf(
        self,
        pdf_path: Path,
        prompt: str,
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
    ) -> str:
        """Analyze PDF using Claude's native PDF support"""
        pdf_data = pdf_path.read_bytes()
        pdf_base64 = base64.standard_b64encode(pdf_data).decode("utf-8")

        content = [
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": pdf_base64,
                },
            },
            {"type": "text", "text": prompt},
        ]

        kwargs: dict[str, Any] = {
            "model": self._get_model(tier),
            "max_tokens": self.settings.llm.max_tokens,
            "messages": [{"role": "user", "content": content}],
        }

        if system_prompt:
            kwargs["system"] = system_prompt

        response = self.client.messages.create(**kwargs)
        return response.content[0].text

    async def analyze_image(
        self,
        image_path: Path,
        prompt: str,
        tier: ModelTier = ModelTier.SONNET,
    ) -> str:
        """Analyze image using Claude's vision capability"""
        image_data = image_path.read_bytes()
        image_base64 = base64.standard_b64encode(image_data).decode("utf-8")

        # Determine media type
        suffix = image_path.suffix.lower()
        media_type = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".gif": "image/gif",
            ".webp": "image/webp",
        }.get(suffix, "image/png")

        content = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": media_type,
                    "data": image_base64,
                },
            },
            {"type": "text", "text": prompt},
        ]

        response = self.client.messages.create(
            model=self._get_model(tier),
            max_tokens=self.settings.llm.max_tokens,
            messages=[{"role": "user", "content": content}],
        )
        return response.content[0].text

    async def chat(
        self,
        messages: list[dict[str, str]],
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
    ) -> str:
        """Multi-turn conversation"""
        kwargs: dict[str, Any] = {
            "model": self._get_model(tier),
            "max_tokens": self.settings.llm.max_tokens,
            "messages": messages,
        }

        if system_prompt:
            kwargs["system"] = system_prompt

        response = self.client.messages.create(**kwargs)
        return response.content[0].text


# Prompt templates for paper analysis
ANALYSIS_PROMPTS = {
    "quick_summary": """请快速总结这篇论文的核心内容（200字以内）：
1. 解决什么问题
2. 用什么方法
3. 取得什么效果
4. 主要创新点""",

    "detailed_analysis": """请对这篇论文进行详细分析：

## 1. 概述
- 一句话总结
- 研究领域

## 2. 问题与动机
- 要解决什么问题？
- 现有方法的不足？

## 3. 方法
- 核心方法是什么？
- 关键创新点（列举3-5点）

## 4. 实验
- 数据集
- 基线方法
- 主要结果

## 5. 评价
- 优点
- 不足
- 推荐级别：必读/推荐/可选/跳过""",

    "critical_review": """请以审稿人视角批判性评估这篇论文：

1. 假设是否合理？
2. 实验设计是否严谨？
   - 基线选择公平吗？
   - 有统计显著性测试吗？
3. 结论是否过度声称？
4. 可复现性如何？
5. 主要weakness是什么？

请给出置信度评分（0-1）""",

    "figure_analysis": """请分析这张论文图表：

1. 图表类型（架构图/结果图/对比图等）
2. 主要展示什么内容？
3. 关键发现是什么？
4. 图表质量评价""",
}


# Global LLM service instance
_llm_service: LLMService | None = None


def get_llm_service() -> LLMService:
    """Get or create LLM service instance"""
    global _llm_service
    if _llm_service is None:
        _llm_service = LLMService()
    return _llm_service
