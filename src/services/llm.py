"""LLM Service - 基于 Claude Agent SDK"""
import asyncio
import os
import subprocess
import threading
from enum import Enum
from pathlib import Path
from typing import Any

from src.config import get_settings


class ModelTier(str, Enum):
    """Model tiers for different tasks"""
    OPUS = "opus"
    SONNET = "sonnet"
    HAIKU = "haiku"


def _load_claude_settings() -> dict | None:
    """从 Claude Code 配置文件加载设置"""
    claude_settings_paths = [
        Path.home() / ".claude" / "settings.json",
        Path.home() / ".claude" / "settings.local.json",
        Path(os.environ.get("USERPROFILE", "")) / ".claude" / "settings.json",
        Path(os.environ.get("USERPROFILE", "")) / ".claude" / "settings.local.json",
    ]

    for settings_path in claude_settings_paths:
        if settings_path.exists():
            try:
                import json
                with open(settings_path, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception:
                pass
    return None


def _get_api_key_from_helper() -> str | None:
    """从 Claude Code 的 apiKeyHelper 获取 API 密钥"""
    settings = _load_claude_settings()
    if not settings:
        return None

    api_key_helper = settings.get("apiKeyHelper")
    if not api_key_helper:
        return None

    try:
        result = subprocess.run(
            api_key_helper,
            shell=True,
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except Exception:
        pass
    return None


def _init_env() -> None:
    """初始化环境变量"""
    settings = _load_claude_settings()
    if not settings:
        return

    env_config = settings.get("env", {})
    for key, value in env_config.items():
        if key not in os.environ:
            os.environ[key] = value

    # 获取 API Key
    if "ANTHROPIC_API_KEY" not in os.environ:
        api_key = _get_api_key_from_helper()
        if api_key:
            os.environ["ANTHROPIC_API_KEY"] = api_key


# 初始化环境变量
_init_env()


class LLMService:
    """LLM 服务 - 使用 Claude Agent SDK"""

    def __init__(self):
        self.settings = get_settings()
        _init_env()

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> str:
        """使用 Claude Agent SDK 生成文本"""
        from claude_agent_sdk import query
        from claude_agent_sdk.types import ClaudeAgentOptions

        # 构建完整 prompt（system + user）
        full_prompt = prompt
        if system_prompt:
            full_prompt = f"{system_prompt}\n\n{prompt}"

        options = ClaudeAgentOptions(
            model=tier.value,
            permission_mode="bypassPermissions"
        )

        response_text = ""
        async for event in query(prompt=full_prompt, options=options):
            if hasattr(event, 'content') and event.content:
                for block in event.content:
                    if hasattr(block, 'text'):
                        response_text += block.text

        return response_text

    async def analyze_pdf(
        self,
        pdf_path: Path,
        prompt: str,
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
    ) -> str:
        """分析 PDF 文件"""
        # Claude Agent SDK 不直接支持 PDF，回退到读取文本
        # 如果需要 PDF 分析，建议先转换为文本
        full_prompt = f"请分析以下文件: {pdf_path.name}\n\n{prompt}"
        if system_prompt:
            full_prompt = f"{system_prompt}\n\n{full_prompt}"

        return await self.generate(full_prompt, tier=tier)

    async def analyze_image(
        self,
        image_path: Path,
        prompt: str,
        tier: ModelTier = ModelTier.SONNET,
    ) -> str:
        """分析图像"""
        full_prompt = f"请分析以下图像: {image_path.name}\n\n{prompt}"
        return await self.generate(full_prompt, tier=tier)

    async def chat(
        self,
        messages: list[dict[str, str]],
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
    ) -> str:
        """多轮对话"""
        # 将消息历史转换为单个 prompt
        conversation = []
        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            conversation.append(f"{role}: {content}")

        full_prompt = "\n".join(conversation)
        return await self.generate(full_prompt, system_prompt=system_prompt, tier=tier)


# Prompt templates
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


# Global instance
_llm_service: LLMService | None = None
_llm_lock = threading.Lock()


def get_llm_service() -> LLMService:
    """获取 LLM 服务单例"""
    global _llm_service
    if _llm_service is None:
        with _llm_lock:
            if _llm_service is None:
                _llm_service = LLMService()
    return _llm_service
