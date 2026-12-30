"""LLM Service - 支持 Claude CLI 和 Anthropic SDK 两种模式

集成可靠性基础设施：
- 熔断器保护：防止级联故障
- 智能重试：指数退避 + 抖动
- 超时控制：防止无限等待
- Provider 抽象：支持多 Provider 切换
- 预算管理：context/vision/tool 预算控制
- 审计服务：3 天保留的调用记录
"""
import asyncio
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from enum import Enum
from pathlib import Path
from typing import AsyncGenerator, Optional

from src.config import get_settings
from src.services.resilience import (
    CircuitBreaker,
    CircuitBreakerConfig,
    CircuitBreakerError,
    RetryConfig,
    RetryExhaustedError,
    retry_async,
)

# 导入 Provider 和审计服务
from src.services.llm_provider import (
    ModelTier as ProviderModelTier,
    ProviderCapability,
    BudgetConfig,
    BudgetManager,
    get_provider_manager,
    estimate_tokens,
)
from src.services.llm_audit import get_llm_audit_service
from src.services.model_runtime import ModelLimits, ModelSettingsError, selected_model

# 设置日志
logger = logging.getLogger(__name__)

# 分块配置
CHUNK_SIZE_BYTES = 800 * 1024  # 800KB per chunk (safe margin under 1M)
CHUNK_SIZE_CHARS = 100000  # ~100K chars per text chunk

# 使用 CLI 模式（推荐，自动处理代理和认证）
USE_CLI_MODE = True

# 流式调用刚建立就被对端掐断时的重试次数。本地 newapi 代理在长 prompt 下
# 会直接 reset 连接（httpcore.ReadError），一次失败就等于整轮没有输出 ——
# 上层 agent 会把它当成「模型没干活」，连续几次就误判成空转并终止分析。
STREAM_RETRY_ATTEMPTS = 3
STREAM_RETRY_BACKOFF = (1.0, 3.0)  # 第 1/2 次重试前分别等多久


def _is_transient_stream_error(exc: BaseException) -> bool:
    """连接类瞬时故障？（对端 reset / 读超时 / 连不上）

    按异常链上的类名判断，不 import httpcore/httpx —— 适配器可能是
    anthropic / gemini SDK，各自包着不同的底层异常，类名反倒是共通的。
    """
    transient = {
        "ReadError",
        "WriteError",
        "ConnectError",
        "ConnectTimeout",
        "ReadTimeout",
        "PoolTimeout",
        "RemoteProtocolError",
        "IncompleteRead",
        "ConnectionResetError",
        "ServerDisconnectedError",
    }
    seen = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        if type(cur).__name__ in transient:
            return True
        cur = cur.__cause__ or cur.__context__
    return False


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


def _get_claude_path() -> str:
    """获取 Claude CLI 的完整路径

    在 Windows 上，subprocess 可能无法直接找到 PATH 中的命令，
    需要使用完整路径或 .cmd 扩展名。
    """
    # 尝试使用 shutil.which 查找
    claude_path = shutil.which("claude")
    if claude_path:
        return claude_path

    # Windows 特殊处理：尝试 .cmd 扩展名
    if sys.platform == "win32":
        claude_cmd = shutil.which("claude.cmd")
        if claude_cmd:
            return claude_cmd

        # 常见安装位置
        npm_path = Path(os.environ.get("APPDATA", "")) / "npm" / "claude.cmd"
        if npm_path.exists():
            return str(npm_path)

    # 回退到默认命令名（可能会失败）
    return "claude"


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
    """LLM 服务 - 支持 CLI 和 SDK 两种模式

    集成可靠性机制：
    - 熔断器：5次连续失败后熔断，60秒后尝试恢复
    - 重试：指数退避重试，最多3次
    - 超时：单次调用120秒超时
    - Provider 抽象：支持 Anthropic SDK / CLI 切换
    - 预算管理：token/image/tool 预算控制
    - 审计服务：记录所有调用，3天保留
    """

    # 熔断器配置
    CIRCUIT_CONFIG = CircuitBreakerConfig(
        failure_threshold=10,     # 10次失败后熔断（批量分析时upstream偶尔400）
        recovery_timeout=30.0,    # 30秒后尝试恢复（降低等待时间）
        success_threshold=2,      # 2次成功后关闭熔断
        half_open_max_calls=3,    # 半开状态最多3次测试
    )

    # 重试配置
    RETRY_CONFIG = RetryConfig(
        max_attempts=3,
        initial_delay=2.0,
        max_delay=30.0,
        exponential_base=2.0,
        jitter=True,
    )

    # 超时配置
    CALL_TIMEOUT = 120.0  # 单次调用超时（秒）
    STREAM_TIMEOUT = 60   # 流式响应无数据超时（秒）

    def __init__(self, budget_config: Optional[BudgetConfig] = None):
        self.settings = get_settings()
        self.use_cli = USE_CLI_MODE
        _init_env()

        # 初始化熔断器
        self._circuit_breaker = CircuitBreaker(
            "llm_service",
            self.CIRCUIT_CONFIG,
            on_state_change=self._on_circuit_state_change,
        )

        # 初始化 Provider 管理器和审计服务
        self._provider_manager = get_provider_manager()
        self._audit_service = get_llm_audit_service()

        # 初始化预算管理器
        self._budget_manager = BudgetManager(budget_config or BudgetConfig.standard())

        # 统计信息
        self._stats = {
            "total_calls": 0,
            "successful_calls": 0,
            "failed_calls": 0,
            "circuit_open_count": 0,
        }

    def set_budget(self, config: BudgetConfig) -> None:
        """设置预算配置"""
        self._budget_manager = BudgetManager(config)

    def reset_budget(self) -> None:
        """重置预算使用统计"""
        self._budget_manager.reset()

    def get_budget_status(self) -> dict:
        """获取预算使用状态"""
        return self._budget_manager.to_dict()

    def _on_circuit_state_change(self, old_state, new_state) -> None:
        """熔断器状态变化回调"""
        from src.services.resilience import CircuitState
        logger.warning(f"LLM服务熔断器状态变化: {old_state.value} → {new_state.value}")
        if new_state == CircuitState.OPEN:
            self._stats["circuit_open_count"] += 1
            logger.error("LLM服务已熔断！将在60秒后尝试恢复。")

    def get_circuit_stats(self) -> dict:
        """获取熔断器统计信息"""
        return {
            **self._stats,
            "circuit_breaker": self._circuit_breaker.get_stats(),
        }

    def reset_circuit_breaker(self) -> None:
        """重置熔断器状态"""
        self._circuit_breaker.reset()
        logger.info("LLM服务熔断器已重置")

    # 默认模型映射（仅在用户未配置 provider 时使用）
    _DEFAULT_MODEL_MAP = {
        ModelTier.OPUS: "claude-sonnet-4-6",
        ModelTier.SONNET: "claude-sonnet-4-6",
        ModelTier.HAIKU: "claude-haiku-4-5-20251001",
    }

    def _get_model_name(self, tier: ModelTier) -> str:
        """Get model name from tier — 优先使用用户配置的活跃模型"""
        try:
            resolved = self._resolve_provider_config()
            if resolved and resolved.get("model_id"):
                return resolved["model_id"]
        except Exception:
            pass
        return self._DEFAULT_MODEL_MAP.get(tier, "claude-sonnet-4-6")

    def _resolve_provider_config(
        self,
        provider_id: str | None = None,
        model_id: str | None = None,
    ) -> dict | None:
        """从数据库解析 provider 配置

        优先级：
        1. 显式传入的 provider_id + model_id
        2. 数据库中的 active model 设置
        3. 旧数据库中已保存的 Anthropic 备用密钥，最后才由调用方使用环境默认值

        Returns:
            {"provider_id": ..., "model_id": ..., "provider_type": ...,
             "api_host": ..., "api_key": ...} 或 None
        """
        try:
            from src.services.database import get_database
            db = get_database()
        except Exception:
            return None

        actual_provider_id = provider_id
        actual_model_id = model_id

        # 如果没有显式指定，尝试从 active model 获取
        if not actual_provider_id:
            active_model = db.get_active_model()
            if active_model:
                actual_provider_id = active_model.get("providerId")
                if not actual_model_id:
                    actual_model_id = active_model.get("modelId")

        if not actual_provider_id:
            prefs = db.general_settings()
            if prefs.get("api_key"):
                return {
                    "provider_id": None, "provider_type": "anthropic", "endpoint_type": None,
                    "model_id": model_id or prefs.get("llm_model"),
                    "api_host": "https://api.anthropic.com", "api_key": prefs["api_key"],
                }
            return None

        # 查找 provider 配置
        provider_config = db.get_llm_provider(actual_provider_id)
        if not provider_config or not provider_config.get("enabled"):
            return None

        # 从 provider 的 models 列表中查找对应模型的 endpointType
        models = provider_config.get("models") or []

        # 如果还没有 model_id，使用 provider 的第一个模型
        if not actual_model_id:
            if models:
                actual_model_id = models[0].get("id") or models[0].get("name")

        if not actual_model_id:
            return None

        model = selected_model(provider_config, actual_model_id)

        return {
            "provider_id": actual_provider_id,
            "model_id": actual_model_id,
            "provider_type": provider_config.get("type"),   # 原始 provider type
            "endpoint_type": model.get("endpointType"),
            "limits": ModelLimits.from_model(model),
            "api_host": provider_config.get("apiHost"),
            "api_key": provider_config.get("apiKey"),
        }

    @staticmethod
    def _effective_provider_type(
        provider_type: str,
        endpoint_type: str | None,
        api_host: str | None,
    ) -> str:
        """根据主机判断实际使用的 adapter 类型

        对齐 PDF Reader 的 _should_use_responses_api() 逻辑:
        - 只有直连 openai.com 时才使用 Responses API
        - 第三方代理统一用 Chat Completions（代理内部自动转换）
        """
        if endpoint_type and endpoint_type.lower() in {"openai", "anthropic", "gemini", "ollama"}:
            return endpoint_type.lower()
        if not endpoint_type or endpoint_type.lower() not in (
            "openai-response",
            "openai-responses",
        ):
            return provider_type or ""

        # endpointType 指定了 openai-response，检查是否直连 OpenAI
        if not api_host:
            return endpoint_type  # 无自定义主机 → 默认 OpenAI

        from src.services.llm_adapters.url_utils import is_openai_host

        if is_openai_host(api_host):
            return endpoint_type  # 官方 OpenAI → Responses API

        # 第三方代理 → 降级为 Chat Completions
        return provider_type or "openai"

    async def _call_cli(
        self,
        prompt: str,
        system_prompt: str | None = None,
        max_tokens: int | None = None,
        max_retries: int = 3,
    ) -> str:
        """通过 Claude CLI 调用（自动处理代理和认证）- 流式输出，支持断流重试

        集成可靠性机制：
        - 熔断器保护：防止级联故障
        - 智能重试：指数退避 + 抖动
        """
        self._stats["total_calls"] += 1

        async def _execute_call():
            """实际执行调用（被熔断器保护）"""
            return await self._call_cli_once(prompt, system_prompt, max_tokens, 1)

        try:
            # 通过熔断器执行，带重试
            result = await retry_async(
                lambda: self._circuit_breaker.execute(_execute_call),
                self.RETRY_CONFIG,
            )
            self._stats["successful_calls"] += 1
            return result

        except CircuitBreakerError as e:
            self._stats["failed_calls"] += 1
            logger.error(f"LLM服务熔断中，拒绝请求: {e}")
            raise RuntimeError(f"LLM服务暂时不可用（熔断中），请稍后重试") from e

        except RetryExhaustedError as e:
            self._stats["failed_calls"] += 1
            logger.error(f"LLM调用重试耗尽: {e.last_error}")
            raise RuntimeError(f"LLM调用失败，已重试{e.attempts}次: {e.last_error}") from e

        except Exception as e:
            self._stats["failed_calls"] += 1
            logger.error(f"LLM调用异常: {e}")
            raise

    async def _call_cli_once(
        self,
        prompt: str,
        system_prompt: str | None = None,
        max_tokens: int | None = None,
        attempt: int = 1,
    ) -> str:
        """单次 CLI 调用"""
        # 构建命令 - 使用流式输出
        # 注意: --output-format stream-json 配合 -p 需要 --verbose
        claude_path = _get_claude_path()
        cmd = [claude_path, "-p", "--verbose", "--output-format", "stream-json"]

        if system_prompt:
            cmd.extend(["--append-system-prompt", system_prompt])

        if max_tokens:
            cmd.extend(["--max-tokens", str(max_tokens)])

        cmd.extend(["--tools", ""])

        start_time = time.time()
        loop = asyncio.get_event_loop()

        # 流式读取超时设置（秒）
        STREAM_TIMEOUT = 60  # 60秒无数据视为断流

        def run_streaming():
            process = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding='utf-8',
                cwd=tempfile.gettempdir(),
            )

            # 发送 prompt
            process.stdin.write(prompt)
            process.stdin.close()

            full_response = []
            char_count = 0
            last_update = 0
            last_data_time = time.time()

            retry_info = f" (重试{attempt})" if attempt > 1 else ""
            print(f"    [LLM] 等待响应...{retry_info}", end="", flush=True)

            # 设置非阻塞读取

            while True:
                # 检查进程是否结束
                poll_result = process.poll()
                if poll_result is not None:
                    # 进程已结束，读取剩余输出
                    remaining = process.stdout.read()
                    if remaining:
                        for line in remaining.strip().split('\n'):
                            if line.strip():
                                try:
                                    data = json.loads(line.strip())
                                    if data.get("type") == "result":
                                        result_text = data.get("result", "")
                                        if result_text:
                                            return result_text, 0, ""
                                except:
                                    pass
                    break

                # 尝试读取一行（带超时检测）
                line = process.stdout.readline()

                if line:
                    last_data_time = time.time()
                    line = line.strip()
                    if not line:
                        continue

                    try:
                        data = json.loads(line)
                        msg_type = data.get("type")

                        if msg_type == "assistant":
                            text = data.get("message", {}).get("content", [])
                            for block in text:
                                if block.get("type") == "text":
                                    chunk = block.get("text", "")
                                    full_response.append(chunk)
                                    char_count += len(chunk)
                                    if char_count - last_update >= 100:
                                        elapsed = time.time() - start_time
                                        print(f"\r    [LLM] 响应中... {char_count} 字符 ({elapsed:.0f}s)     ", end="", flush=True)
                                        last_update = char_count

                        elif msg_type == "result":
                            result_text = data.get("result", "")
                            if result_text:
                                return result_text, 0, ""

                    except json.JSONDecodeError:
                        continue
                else:
                    # 没有数据，检查是否超时
                    if time.time() - last_data_time > STREAM_TIMEOUT:
                        process.kill()
                        raise TimeoutError(f"流式响应超时 ({STREAM_TIMEOUT}s 无数据)")
                    time.sleep(0.1)  # 短暂等待

            # 如果没有通过 result 返回，使用收集的响应
            if full_response:
                return "".join(full_response), process.returncode, process.stderr.read()

            stderr = process.stderr.read()
            return "", process.returncode, stderr

        result_text, returncode, stderr = await loop.run_in_executor(None, run_streaming)

        elapsed = time.time() - start_time
        print(f"\r    [LLM] 完成 ({elapsed:.1f}s, {len(result_text)} 字符)                    ")

        if returncode != 0 and not result_text:
            error_msg = stderr or "Unknown error"
            print(f"    [LLM] 错误: {error_msg[:100]}")
            raise RuntimeError(f"Claude CLI error: {error_msg}")

        return result_text.strip()

    async def _call_cli_with_file(
        self,
        file_path: Path,
        prompt: str,
        system_prompt: str | None = None,
    ) -> str:
        """通过 Claude CLI 分析文件"""
        # claude 支持直接读取文件
        full_prompt = f"请分析以下文件：{file_path}\n\n{prompt}"

        claude_path = _get_claude_path()
        cmd = [
            claude_path, "-p", full_prompt,
            "--output-format", "text",
            "--allowed-tools", "Read",  # 只允许读取文件
        ]

        if system_prompt:
            cmd.extend(["--append-system-prompt", system_prompt])

        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            lambda: subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=600,  # 10分钟超时（PDF可能较大）
                encoding='utf-8',
                cwd=str(file_path.parent),  # 设置工作目录以便读取文件
            )
        )

        if result.returncode != 0:
            error_msg = result.stderr or "Unknown error"
            raise RuntimeError(f"Claude CLI error: {error_msg}")

        return result.stdout.strip()

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
        max_tokens: int | None = None,
        temperature: float | None = None,
        job_id: str | None = None,
        paper_id: str | None = None,
        provider_id: str | None = None,
        model_id: str | None = None,
    ) -> str:
        """生成文本 - 自动选择 CLI 或 SDK 模式

        CLI模式已集成熔断器，SDK模式也添加熔断器保护。
        集成审计服务和预算管理。

        Args:
            provider_id: LLM提供商ID（如果提供则覆盖默认）
            model_id: 模型ID（如果提供则覆盖tier选择）
        """
        # 解析 provider 配置
        resolved = self._resolve_provider_config(provider_id, model_id)
        if provider_id and not resolved:
            raise ModelSettingsError("模型服务不存在或已停用，请重新选择")
        limits = (resolved or {}).get("limits", ModelLimits())
        max_tokens = limits.limit(max_tokens, system_prompt, prompt)
        actual_model = model_id or (resolved or {}).get("model_id")
        actual_provider_type = self._effective_provider_type(
            (resolved or {}).get("provider_type", ""),
            (resolved or {}).get("endpoint_type"),
            (resolved or {}).get("api_host"),
        ) if resolved else None
        actual_api_host = (resolved or {}).get("api_host")
        actual_api_key = (resolved or {}).get("api_key")

        if not actual_model:
            actual_model = self._get_model_name(tier)

        # 预算检查
        estimated_tokens = estimate_tokens(prompt)
        if not self._budget_manager.check_context_budget(estimated_tokens):
            warnings = self._budget_manager.get_warnings()
            logger.warning(f"Context budget warning: {warnings}")

        # 开始审计
        provider_tier = ProviderModelTier(tier.value)
        provider_name = actual_provider_type or ("cli" if self.use_cli else "anthropic")
        audit_context = self._audit_service.start_call(
            provider=provider_name,
            model=actual_model,
            tier=provider_tier,
            capability=ProviderCapability.TEXT,
            job_id=job_id,
            paper_id=paper_id,
        )
        audit_context.prompt_tokens = estimated_tokens

        try:
            # 如果有非 Anthropic provider 配置，使用 adapter
            use_adapter = actual_provider_type and not self._is_anthropic_provider(actual_provider_type, actual_api_key)
            if use_adapter:
                result = await self._generate_with_adapter(
                    prompt=prompt,
                    system_prompt=system_prompt,
                    max_tokens=max_tokens,
                    model_id=actual_model,
                    provider_type=actual_provider_type,
                    api_host=actual_api_host,
                    api_key=actual_api_key,
                )
            elif self.use_cli and not resolved:
                result = await self._call_cli(prompt, system_prompt, max_tokens)
            else:
                result = await self._generate_sdk(
                    prompt, system_prompt, tier, max_tokens, temperature,
                    model_id=actual_model,
                    api_host=actual_api_host,
                    api_key=actual_api_key,
                )

            # 记录 token 使用
            output_tokens = estimate_tokens(result)
            audit_context.output_tokens = output_tokens
            self._budget_manager.record_input_tokens(estimated_tokens)
            self._budget_manager.record_output_tokens(output_tokens)

            # 结束审计
            self._audit_service.end_call(audit_context, success=True)

            return result

        except Exception as e:
            self._audit_service.end_call(audit_context, success=False, error=str(e))
            raise

    async def _generate_sdk(
        self,
        prompt: str,
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
        max_tokens: int | None = None,
        temperature: float | None = None,
        model_id: str | None = None,
        api_host: str | None = None,
        api_key: str | None = None,
    ) -> str:
        """SDK 模式生成（带熔断器保护）"""
        self._stats["total_calls"] += 1

        async def _sdk_call():
            import anthropic

            # 检查是否需要分块
            if len(prompt) > CHUNK_SIZE_CHARS:
                return await self._generate_chunked(
                    prompt, system_prompt, tier, max_tokens,
                    api_host=api_host, api_key=api_key,
                )

            # 构建 client 参数
            client_kwargs = {}
            if api_host:
                client_kwargs["base_url"] = api_host
            if api_key:
                client_kwargs["api_key"] = api_key
            client = anthropic.Anthropic(**client_kwargs)
            model = model_id if model_id else self._get_model_name(tier)

            response = client.messages.create(
                model=model,
                max_tokens=max_tokens or 8192,
                system=system_prompt or self.settings.llm.default_system_prompt,
                messages=[{"role": "user", "content": prompt}],
            )

            return response.content[0].text if response.content else ""

        try:
            result = await retry_async(
                lambda: self._circuit_breaker.execute(_sdk_call),
                self.RETRY_CONFIG,
            )
            self._stats["successful_calls"] += 1
            return result

        except CircuitBreakerError as e:
            self._stats["failed_calls"] += 1
            logger.error(f"LLM服务熔断中，拒绝请求: {e}")
            raise RuntimeError(f"LLM服务暂时不可用（熔断中），请稍后重试") from e

        except RetryExhaustedError as e:
            self._stats["failed_calls"] += 1
            logger.error(f"LLM调用重试耗尽: {e.last_error}")
            raise RuntimeError(f"LLM调用失败，已重试{e.attempts}次: {e.last_error}") from e

        except Exception as e:
            self._stats["failed_calls"] += 1
            logger.error(f"LLM调用异常: {e}")
            raise

    async def _generate_with_adapter(
        self,
        prompt: str,
        system_prompt: str | None,
        max_tokens: int | None,
        model_id: str,
        provider_type: str,
        api_host: str | None,
        api_key: str | None,
    ) -> str:
        """使用 adapter 进行流式收集生成（兼容仅支持 streaming 的代理）

        对齐 PDF Chat 的做法：始终使用 stream() + 收集，避免部分代理
        不支持非流式请求导致 400 错误。
        """
        from src.services.llm_adapters import (
            CompletionRequest,
            Message,
            MessageRole,
            create_adapter_for_provider,
        )

        adapter = create_adapter_for_provider(
            provider_type=provider_type,
            api_key=api_key or "",
            api_host=api_host,
            default_model=model_id,
        )

        try:
            messages = [Message(role=MessageRole.USER, content=prompt)]
            if system_prompt:
                messages.insert(0, Message(role=MessageRole.SYSTEM, content=system_prompt))

            request = CompletionRequest(
                messages=messages,
                max_tokens=max_tokens or 8192,
                model=model_id,
            )
            # 使用流式收集（对齐 PDF Chat，兼容仅支持 streaming 的代理）
            collected = []
            async for chunk in adapter.stream(request):
                if chunk.text:
                    collected.append(chunk.text)
            return "".join(collected)
        finally:
            await adapter.close()

    async def _generate_chunked(
        self,
        prompt: str,
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
        max_tokens: int | None = None,
        api_host: str | None = None,
        api_key: str | None = None,
    ) -> str:
        """分块处理长文本"""
        import anthropic

        # 分割文本
        chunks = self._split_text(prompt, CHUNK_SIZE_CHARS)

        client_kwargs = {}
        if api_host:
            client_kwargs["base_url"] = api_host
        if api_key:
            client_kwargs["api_key"] = api_key

        if len(chunks) == 1:
            # 单块直接处理
            client = anthropic.Anthropic(**client_kwargs)
            model = self._get_model_name(tier)
            response = client.messages.create(
                model=model,
                max_tokens=max_tokens or 8192,
                system=system_prompt or self.settings.llm.default_system_prompt,
                messages=[{"role": "user", "content": prompt}],
            )
            return response.content[0].text if response.content else ""

        # 多块处理
        chunk_results = []
        for i, chunk in enumerate(chunks):
            chunk_prompt = f"[第 {i+1}/{len(chunks)} 部分]\n\n{chunk}\n\n请分析以上内容。"

            client = anthropic.Anthropic(**client_kwargs)
            model = self._get_model_name(tier)
            response = client.messages.create(
                model=model,
                max_tokens=max_tokens or 8192,
                system=system_prompt or self.settings.llm.default_system_prompt,
                messages=[{"role": "user", "content": chunk_prompt}],
            )
            result = response.content[0].text if response.content else ""
            chunk_results.append(f"## 第 {i+1} 部分分析\n\n{result}")

        # 合并并生成综合分析
        combined = "\n\n---\n\n".join(chunk_results)
        summary_prompt = f"""以下是对长文本分块分析的结果：

{combined}

请综合以上分析，给出完整的总结。"""

        client = anthropic.Anthropic(**client_kwargs)
        model = self._get_model_name(tier)
        response = client.messages.create(
            model=model,
            max_tokens=max_tokens or 8192,
            system=system_prompt or self.settings.llm.default_system_prompt,
            messages=[{"role": "user", "content": summary_prompt}],
        )
        return response.content[0].text if response.content else ""

    def _split_text(self, text: str, chunk_size: int) -> list[str]:
        """智能分割文本，尽量在段落边界分割"""
        if len(text) <= chunk_size:
            return [text]

        chunks = []
        current_pos = 0

        while current_pos < len(text):
            end_pos = min(current_pos + chunk_size, len(text))

            if end_pos < len(text):
                # 尝试在段落边界分割
                split_pos = text.rfind('\n\n', current_pos, end_pos)
                if split_pos == -1 or split_pos <= current_pos:
                    # 尝试在句子边界分割
                    split_pos = text.rfind('。', current_pos, end_pos)
                    if split_pos == -1 or split_pos <= current_pos:
                        split_pos = text.rfind('. ', current_pos, end_pos)
                if split_pos != -1 and split_pos > current_pos:
                    end_pos = split_pos + 1

            chunks.append(text[current_pos:end_pos].strip())
            current_pos = end_pos

        return [c for c in chunks if c]  # 过滤空块

    async def analyze_pdf(
        self,
        pdf_path: Path,
        prompt: str,
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
        provider_id: str | None = None,
        model_id: str | None = None,
    ) -> str:
        """分析 PDF 文件 — 统一走 provider 解析 + adapter 基础设施

        路由优先级:
        1. 非 Anthropic provider → adapter（与 PDF reader 相同的基础设施）
        2. CLI 模式 → _call_cli_with_file
        3. Anthropic SDK → _analyze_pdf_direct（传入 resolved 的 api_host/api_key）
        """
        if not pdf_path.exists():
            return f"Error: PDF file not found: {pdf_path}"

        # 解析 provider 配置（与 generate() 一致）
        resolved = self._resolve_provider_config(provider_id=provider_id, model_id=model_id)
        if provider_id and not resolved:
            raise ModelSettingsError("模型服务不存在或已停用，请重新选择")
        actual_provider_type = self._effective_provider_type(
            (resolved or {}).get("provider_type", ""),
            (resolved or {}).get("endpoint_type"),
            (resolved or {}).get("api_host"),
        ) if resolved else None
        actual_api_host = (resolved or {}).get("api_host")
        actual_api_key = (resolved or {}).get("api_key")
        actual_model = (resolved or {}).get("model_id") or self._DEFAULT_MODEL_MAP.get(tier, "claude-sonnet-4-6")

        use_adapter = actual_provider_type and not self._is_anthropic_provider(actual_provider_type, actual_api_key)

        if use_adapter:
            # 非 Anthropic provider → 走 adapter 基础设施
            return await self._analyze_pdf_with_adapter(
                pdf_path, prompt, system_prompt, actual_model,
                actual_provider_type, actual_api_host, actual_api_key,
            )

        if self.use_cli and not resolved:
            # CLI 模式：直接让 Claude 读取文件
            return await self._call_cli_with_file(pdf_path, prompt, system_prompt)

        # Anthropic SDK 模式（传入 resolved 的 api_host/api_key）

        pdf_content = pdf_path.read_bytes()
        pdf_size = len(pdf_content)

        if pdf_size < CHUNK_SIZE_BYTES:
            return await self._analyze_pdf_direct(
                pdf_content, prompt, system_prompt, tier,
                api_host=actual_api_host, api_key=actual_api_key,
            )

        return await self._analyze_pdf_chunked(
            pdf_path, prompt, system_prompt, tier,
            api_host=actual_api_host, api_key=actual_api_key,
        )

    async def _analyze_pdf_with_adapter(
        self,
        pdf_path: Path,
        prompt: str,
        system_prompt: str | None,
        model_id: str,
        provider_type: str,
        api_host: str | None,
        api_key: str | None,
    ) -> str:
        """使用 adapter 基础设施分析 PDF（与 PDF reader 共享 adapter 路径）

        优先尝试 adapter 原生 file content（部分 provider 支持），
        不支持时自动回退到文本提取 + 纯文本生成。
        """
        import base64
        from src.services.llm_adapters import (
            CompletionRequest,
            Message,
            MessageContent,
            MessageRole,
            create_adapter_for_provider,
        )

        adapter = create_adapter_for_provider(
            provider_type=provider_type,
            api_key=api_key or "",
            api_host=api_host,
            default_model=model_id,
        )

        try:
            pdf_b64 = base64.standard_b64encode(pdf_path.read_bytes()).decode("utf-8")

            user_msg = Message(
                role=MessageRole.USER,
                content=[
                    MessageContent(
                        type="file",
                        file_data=pdf_b64,
                        file_name=pdf_path.name,
                        mime_type="application/pdf",
                    ),
                    MessageContent(type="text", text=prompt),
                ],
            )
            messages = [user_msg]
            if system_prompt:
                messages.insert(0, Message(role=MessageRole.SYSTEM, content=system_prompt))

            request = CompletionRequest(
                messages=messages,
                max_tokens=8192,
                model=model_id,
            )

            try:
                response = await adapter.complete(request)
                if response.text:
                    return response.text
            except Exception as e:
                logger.warning(f"Adapter PDF file content failed ({e}), falling back to text extraction")
        finally:
            await adapter.close()

        # 回退：提取 PDF 文本后走纯文本 adapter
        return await self._analyze_pdf_text_fallback(
            pdf_path, prompt, system_prompt,
            model_id, provider_type, api_host, api_key,
        )

    @staticmethod
    def _extract_pdf_text(pdf_path: str | Path) -> str:
        """提取 PDF 纯文本（pdfplumber 优先，PyMuPDF 降级）

        每页之间插入 '--- Page N ---' 标记，供 LLM 引用具体页码。
        """
        pdf_text = ""
        try:
            import pdfplumber
            doc = pdfplumber.open(str(pdf_path))
            for i, page in enumerate(doc.pages):
                t = page.extract_text()
                if t:
                    pdf_text += f"\n--- Page {i + 1} ---\n{t}\n"
            doc.close()
        except Exception:
            pass

        if not pdf_text.strip():
            try:
                import fitz
                with fitz.open(str(pdf_path)) as doc:
                    for i, page in enumerate(doc):
                        t = page.get_text()
                        if t:
                            pdf_text += f"\n--- Page {i + 1} ---\n{t}\n"
            except Exception:
                pass

        return pdf_text.strip()

    async def _analyze_pdf_text_fallback(
        self,
        pdf_path: Path,
        prompt: str,
        system_prompt: str | None,
        model_id: str,
        provider_type: str,
        api_host: str | None,
        api_key: str | None,
    ) -> str:
        """提取 PDF 文本后走 adapter 纯文本生成（与 pdf_chat.py 使用相同的 pdfplumber）"""
        pdf_text = self._extract_pdf_text(pdf_path)

        if not pdf_text:
            return "Error: PDF contains no extractable text"

        # 截断过长文本
        max_chars = 60000
        if len(pdf_text) > max_chars:
            pdf_text = pdf_text[:max_chars] + "\n\n[... truncated ...]"

        combined_prompt = f"## PDF Full Text\n\n{pdf_text}\n\n---\n\n{prompt}"

        return await self._generate_with_adapter(
            prompt=combined_prompt,
            system_prompt=system_prompt,
            max_tokens=8192,
            model_id=model_id,
            provider_type=provider_type,
            api_host=api_host,
            api_key=api_key,
        )

    async def _analyze_pdf_direct(
        self,
        pdf_content: bytes,
        prompt: str,
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
        api_host: str | None = None,
        api_key: str | None = None,
    ) -> str:
        """直接分析 PDF（不分块）— Anthropic SDK 路径"""
        import base64
        import anthropic

        pdf_base64 = base64.standard_b64encode(pdf_content).decode("utf-8")

        client_kwargs = {}
        if api_host:
            client_kwargs["base_url"] = api_host
        if api_key:
            client_kwargs["api_key"] = api_key
        client = anthropic.Anthropic(**client_kwargs)
        model = self._get_model_name(tier)

        messages = [
            {
                "role": "user",
                "content": [
                    {
                        "type": "document",
                        "source": {
                            "type": "base64",
                            "media_type": "application/pdf",
                            "data": pdf_base64,
                        },
                    },
                    {
                        "type": "text",
                        "text": prompt,
                    }
                ],
            }
        ]

        response = client.messages.create(
            model=model,
            max_tokens=32768,
            system=system_prompt or self.settings.llm.default_system_prompt,
            messages=messages,
        )

        return response.content[0].text if response.content else ""

    async def _analyze_pdf_chunked(
        self,
        pdf_path: Path,
        prompt: str,
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
        api_host: str | None = None,
        api_key: str | None = None,
    ) -> str:
        """分块分析大 PDF 文件"""
        import fitz  # PyMuPDF

        # Phase 1 修复：使用上下文管理器防止资源泄漏
        with fitz.open(pdf_path) as doc:
            total_pages = len(doc)

            # 按页分组，每组不超过 CHUNK_SIZE
            chunks = []
            current_chunk_pages = []
            current_chunk_size = 0

            for page_num in range(total_pages):
                page = doc[page_num]
                # 估算页面大小（文本+图像）
                page_text = page.get_text()
                page_size = len(page_text.encode('utf-8')) + 50000  # 额外预留图像空间

                if current_chunk_size + page_size > CHUNK_SIZE_BYTES and current_chunk_pages:
                    chunks.append(current_chunk_pages)
                    current_chunk_pages = []
                    current_chunk_size = 0

                current_chunk_pages.append(page_num)
                current_chunk_size += page_size

            if current_chunk_pages:
                chunks.append(current_chunk_pages)

        # 分块处理
        chunk_results = []
        for i, page_nums in enumerate(chunks):
            chunk_pdf = self._extract_pdf_pages(pdf_path, page_nums)
            chunk_prompt = f"[第 {i+1}/{len(chunks)} 部分，页码 {page_nums[0]+1}-{page_nums[-1]+1}]\n\n{prompt}"

            result = await self._analyze_pdf_direct(
                chunk_pdf, chunk_prompt, system_prompt, tier,
                api_host=api_host, api_key=api_key,
            )
            chunk_results.append(f"## 第 {i+1} 部分（页 {page_nums[0]+1}-{page_nums[-1]+1}）\n\n{result}")

        # 合并结果
        if len(chunk_results) == 1:
            return chunk_results[0]

        combined = "\n\n---\n\n".join(chunk_results)

        # 生成综合摘要
        summary_prompt = f"""以下是对一篇论文分块分析的结果，请综合这些分析，给出完整的总结：

{combined}

请基于以上分块分析，给出完整、连贯的论文分析。"""

        return await self.generate(summary_prompt, system_prompt, tier)

    def _extract_pdf_pages(self, pdf_path: Path, page_nums: list[int]) -> bytes:
        """提取 PDF 指定页面"""
        import fitz
        import io

        # Phase 1 修复：使用上下文管理器防止资源泄漏
        with fitz.open(pdf_path) as src_doc:
            with fitz.open() as new_doc:
                for page_num in page_nums:
                    new_doc.insert_pdf(src_doc, from_page=page_num, to_page=page_num)

                output = io.BytesIO()
                new_doc.save(output)
                return output.getvalue()

    async def chat(
        self,
        messages: list[dict[str, str]],
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
    ) -> str:
        """多轮对话"""
        if self.use_cli:
            # CLI 模式：将消息历史拼接为单个 prompt
            conversation = []
            for msg in messages:
                role = msg.get("role", "user")
                content = msg.get("content", "")
                if role == "user":
                    conversation.append(f"User: {content}")
                else:
                    conversation.append(f"Assistant: {content}")

            prompt = "\n\n".join(conversation) + "\n\nAssistant:"
            return await self._call_cli(prompt, system_prompt)

        # SDK 模式
        import anthropic

        client = anthropic.Anthropic()
        model = self._get_model_name(tier)

        # 转换消息格式
        api_messages = []
        for msg in messages:
            role = msg.get("role", "user")
            if role not in ["user", "assistant"]:
                role = "user"
            api_messages.append({
                "role": role,
                "content": msg.get("content", "")
            })

        response = client.messages.create(
            model=model,
            max_tokens=8192,
            system=system_prompt or self.settings.llm.default_system_prompt,
            messages=api_messages,
        )

        return response.content[0].text if response.content else ""

    async def generate_with_tools(
        self,
        prompt: str,
        tools: list[dict],
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
        max_tokens: int | None = None,
        max_tool_rounds: int = 5,
        job_id: str | None = None,
        paper_id: str | None = None,
        provider_id: str | None = None,
        model_id: str | None = None,
        pdf_path: str | None = None,
    ) -> tuple[str, list[dict]]:
        """带工具调用的生成 — 支持用户配置的多 Provider

        Args:
            prompt: 用户提示
            tools: 工具定义列表（Claude API格式）
            system_prompt: 系统提示
            tier: 模型层级
            max_tokens: 最大token数
            max_tool_rounds: 最大工具调用轮数
            job_id: 任务ID（用于审计）
            paper_id: 论文ID（用于审计）
            provider_id: LLM提供商ID（覆盖默认）
            model_id: 模型ID（覆盖tier选择）
            pdf_path: PDF文件路径 — 直接传给 LLM（无需文本提取）

        Returns:
            (final_response, tool_calls_history)
        """
        import anthropic
        from src.services.tools import get_tool_executor

        # 解析 provider 配置
        resolved = self._resolve_provider_config(provider_id, model_id)
        if provider_id and not resolved:
            raise ModelSettingsError("模型服务不存在或已停用，请重新选择")
        limits = (resolved or {}).get("limits", ModelLimits())
        actual_model = (resolved or {}).get("model_id") if not model_id else model_id
        actual_provider_type = self._effective_provider_type(
            (resolved or {}).get("provider_type", ""),
            (resolved or {}).get("endpoint_type"),
            (resolved or {}).get("api_host"),
        ) if resolved else None
        actual_api_host = (resolved or {}).get("api_host")
        actual_api_key = (resolved or {}).get("api_key")

        if not actual_model:
            actual_model = self._DEFAULT_MODEL_MAP.get(tier, "claude-sonnet-4-6")

        # 预算检查
        estimated_tokens = estimate_tokens(prompt)
        if not self._budget_manager.check_context_budget(estimated_tokens):
            logger.warning(f"Context budget warning: {self._budget_manager.get_warnings()}")

        # 开始审计
        provider_tier = ProviderModelTier(tier.value)
        provider_name = actual_provider_type or ("cli" if self.use_cli else "anthropic")
        audit_context = self._audit_service.start_call(
            provider=provider_name,
            model=actual_model,
            tier=provider_tier,
            capability=ProviderCapability.TOOLS,
            job_id=job_id,
            paper_id=paper_id,
        )
        audit_context.prompt_tokens = estimated_tokens

        try:
            # 判断是否使用 Anthropic SDK（原生 tool_use）或 adapter
            use_anthropic_native = self._is_anthropic_provider(actual_provider_type, actual_api_key)

            if use_anthropic_native:
                # Anthropic 原生 tool_use — 支持自定义 api_host
                client_kwargs = {}
                if actual_api_host and actual_provider_type in ("anthropic", None):
                    client_kwargs["base_url"] = actual_api_host
                if actual_api_key:
                    client_kwargs["api_key"] = actual_api_key
                client = anthropic.Anthropic(**client_kwargs)
            else:
                # OpenAI 兼容或其他 provider — 走 adapter
                return await self._generate_with_tools_adapter(
                    prompt=prompt,
                    tools=tools,
                    system_prompt=system_prompt,
                    max_tokens=max_tokens,
                    max_tool_rounds=max_tool_rounds,
                    model_id=actual_model,
                    provider_type=actual_provider_type,
                    api_host=actual_api_host,
                    api_key=actual_api_key,
                    audit_context=audit_context,
                    estimated_tokens=estimated_tokens,
                    pdf_path=pdf_path,
                    limits=limits,
                )

            tool_executor = get_tool_executor()

            # 构建首条消息 — 若有 PDF 则附加为 document 内容块
            if pdf_path:
                import base64
                from pathlib import Path
                pdf_file = Path(pdf_path)
                if pdf_file.exists():
                    pdf_b64 = base64.standard_b64encode(pdf_file.read_bytes()).decode("utf-8")
                    messages = [{"role": "user", "content": [
                        {
                            "type": "document",
                            "source": {
                                "type": "base64",
                                "media_type": "application/pdf",
                                "data": pdf_b64,
                            },
                        },
                        {"type": "text", "text": prompt},
                    ]}]
                else:
                    logger.warning(f"PDF not found: {pdf_path}, falling back to text-only")
                    messages = [{"role": "user", "content": prompt}]
            else:
                messages = [{"role": "user", "content": prompt}]

            tool_calls_history = []
            start_time = time.time()

            for round_num in range(max_tool_rounds):
                # 检查工具预算
                elapsed = time.time() - start_time
                if not self._budget_manager.check_tool_budget(round_num + 1, elapsed):
                    logger.warning(f"Tool budget warning: {self._budget_manager.get_warnings()}")
                    break

                response = client.messages.create(
                    model=actual_model,
                    max_tokens=limits.limit(max_tokens or 8192, system_prompt or self.settings.llm.default_system_prompt, messages, tools),
                    system=system_prompt or self.settings.llm.default_system_prompt,
                    tools=tools,
                    messages=messages,
                )

                # 检查是否有工具调用
                tool_use_blocks = [
                    block for block in response.content
                    if block.type == "tool_use"
                ]

                if not tool_use_blocks:
                    # 没有工具调用，返回最终响应
                    text_blocks = [
                        block.text for block in response.content
                        if block.type == "text"
                    ]
                    result = "".join(text_blocks)

                    # 记录 token 使用和审计
                    output_tokens = estimate_tokens(result)
                    audit_context.output_tokens = output_tokens
                    audit_context.tool_calls = tool_calls_history
                    self._budget_manager.record_input_tokens(estimated_tokens)
                    self._budget_manager.record_output_tokens(output_tokens)
                    self._audit_service.end_call(audit_context, success=True)

                    return result, tool_calls_history

                # 执行工具调用
                tool_calls = [
                    {"id": block.id, "name": block.name, "input": block.input}
                    for block in tool_use_blocks
                ]
                tool_calls_history.extend(tool_calls)

                # 记录工具调用
                logger.info(f"Tool calls (round {round_num + 1}): {[c['name'] for c in tool_calls]}")

                # 记录工具调用到审计
                for tc in tool_calls:
                    self._audit_service.record_tool_call(
                        request_id=audit_context.request_id,
                        tool_name=tc["name"],
                        tool_input=tc["input"],
                    )

                # 记录工具轮次
                round_duration = time.time() - start_time
                self._budget_manager.record_tool_round(round_duration)

                # 执行工具并获取结果
                tool_results = await tool_executor.execute_tool_calls(tool_calls)

                # 构建下一轮消息
                messages.append({"role": "assistant", "content": response.content})
                messages.append({"role": "user", "content": tool_results})

            # 达到最大轮数，返回最后的响应
            text_blocks = [
                block.text for block in response.content
                if block.type == "text"
            ]
            result = "".join(text_blocks)

            # 记录审计
            output_tokens = estimate_tokens(result)
            audit_context.output_tokens = output_tokens
            audit_context.tool_calls = tool_calls_history
            self._audit_service.end_call(audit_context, success=True)

            return result, tool_calls_history

        except Exception as e:
            self._audit_service.end_call(audit_context, success=False, error=str(e))
            raise

    def _is_anthropic_provider(self, provider_type: str | None, api_key: str | None) -> bool:
        """判断是否为 Anthropic 兼容的 provider（使用原生 Messages API）"""
        if not provider_type or provider_type.lower() == "anthropic":
            return True
        # 没有 api_key 且没有 provider_type → 使用环境变量的 Anthropic
        if not provider_type and not api_key:
            return True
        return False

    async def _generate_with_tools_adapter(
        self,
        prompt: str,
        tools: list[dict],
        system_prompt: str | None,
        max_tokens: int | None,
        max_tool_rounds: int,
        model_id: str,
        provider_type: str,
        api_host: str | None,
        api_key: str | None,
        audit_context,
        estimated_tokens: int,
        pdf_path: str | None = None,
        limits: ModelLimits = ModelLimits(),
    ) -> tuple[str, list[dict]]:
        """使用 OpenAI 兼容 adapter 进行带工具的生成

        将 Claude 工具格式转为 OpenAI function calling 格式。
        """
        from src.services.llm_adapters import (
            CompletionRequest,
            Message,
            MessageContent,
            MessageRole,
            ToolDefinition,
            create_adapter_for_provider,
        )
        from src.services.tools import get_tool_executor

        adapter = create_adapter_for_provider(
            provider_type=provider_type,
            api_key=api_key or "",
            api_host=api_host,
            default_model=model_id,
        )

        tool_executor = get_tool_executor()

        # 转换 Claude 工具格式 → OpenAI function calling 格式
        openai_tools = []
        for tool in tools:
            openai_tools.append(ToolDefinition(
                name=tool["name"],
                description=tool.get("description", ""),
                parameters=tool.get("input_schema", {}),
            ))

        # 构建首条消息 — PDF 提取文本后附加到 prompt（代理通常不支持 file 内容块）
        if pdf_path:
            from pathlib import Path
            pdf_file = Path(pdf_path)
            if pdf_file.exists():
                pdf_text = self._extract_pdf_text(str(pdf_file))
                if pdf_text:
                    # 截断过长文本，保留最重要的前 80000 字符
                    if len(pdf_text) > 80000:
                        pdf_text = pdf_text[:80000] + "\n\n[... truncated ...]"
                    combined_prompt = (
                        f"Below is the full text of the paper:\n\n"
                        f"{pdf_text}\n\n---\n\n{prompt}"
                    )
                    user_msg = Message(role=MessageRole.USER, content=combined_prompt)
                else:
                    logger.warning(f"PDF text extraction failed: {pdf_path}, using prompt only")
                    user_msg = Message(role=MessageRole.USER, content=prompt)
            else:
                logger.warning(f"PDF not found: {pdf_path}, falling back to text-only")
                user_msg = Message(role=MessageRole.USER, content=prompt)
        else:
            user_msg = Message(role=MessageRole.USER, content=prompt)

        messages = [user_msg]
        if system_prompt:
            messages.insert(0, Message(role=MessageRole.SYSTEM, content=system_prompt))

        tool_calls_history = []

        async def _stream_collect(req):
            """流式收集完整响应（对齐 PDF Chat，兼容仅支持 streaming 的代理）"""
            from src.services.llm_adapters import CompletionResponse, UsageInfo
            collected_text = []
            collected_thinking = []
            final_tool_calls = None
            final_usage = None
            final_finish = "stop"
            async for chunk in adapter.stream(req):
                if chunk.text:
                    collected_text.append(chunk.text)
                if chunk.thinking:
                    collected_thinking.append(chunk.thinking)
                if chunk.tool_calls:
                    final_tool_calls = chunk.tool_calls
                if chunk.usage:
                    final_usage = chunk.usage
                if chunk.finish_reason:
                    final_finish = chunk.finish_reason
            return CompletionResponse(
                text="".join(collected_text),
                usage=final_usage or UsageInfo(input_tokens=0, output_tokens=0, total_tokens=0),
                tool_calls=final_tool_calls or [],
                finish_reason=final_finish,
                model=req.model or "",
                thinking_content="".join(collected_thinking),
            )

        try:
            for round_num in range(max_tool_rounds):
                request = CompletionRequest(
                    messages=messages,
                    max_tokens=limits.limit(max_tokens or 8192, messages, openai_tools),
                    tools=openai_tools if openai_tools else None,
                    model=model_id,
                )
                response = await _stream_collect(request)

                # 检查是否有工具调用
                if not response.tool_calls:
                    result = response.text or ""

                    output_tokens = estimate_tokens(result)
                    audit_context.output_tokens = output_tokens
                    audit_context.tool_calls = tool_calls_history
                    self._budget_manager.record_input_tokens(estimated_tokens)
                    self._budget_manager.record_output_tokens(output_tokens)
                    self._audit_service.end_call(audit_context, success=True)

                    return result, tool_calls_history

                # 执行工具调用
                tool_calls = [
                    {"id": tc.id, "name": tc.name, "input": tc.arguments}
                    for tc in response.tool_calls
                ]
                tool_calls_history.extend(tool_calls)
                logger.info(f"Tool calls via adapter (round {round_num + 1}): {[c['name'] for c in tool_calls]}")

                # 执行工具
                tool_results_raw = await tool_executor.execute_tool_calls(tool_calls)

                # 将工具结果加入消息 — 使用正确的 MessageContent 类型
                # Assistant 消息需要包含 tool_use 内容块
                assistant_content = []
                if response.text:
                    assistant_content.append(MessageContent(type="text", text=response.text))
                for tc in response.tool_calls:
                    assistant_content.append(MessageContent(
                        type="tool_use",
                        tool_call_id=tc.id,
                        tool_name=tc.name,
                        tool_input=tc.arguments,
                    ))
                messages.append(Message(
                    role=MessageRole.ASSISTANT,
                    content=assistant_content if assistant_content else (response.text or ""),
                ))

                # Tool 结果消息使用 TOOL 角色 + tool_result 类型
                for i, tr in enumerate(tool_results_raw):
                    content_str = tr.get("content", "") if isinstance(tr, dict) else str(tr)
                    tool_id = tool_calls[i]["id"] if i < len(tool_calls) else f"call_{i}"
                    messages.append(Message(
                        role=MessageRole.TOOL,
                        content=[MessageContent(
                            type="tool_result",
                            tool_call_id=tool_id,
                            tool_result=content_str,
                        )],
                    ))

            # 达到最大轮数
            result = response.text or ""
            output_tokens = estimate_tokens(result)
            audit_context.output_tokens = output_tokens
            audit_context.tool_calls = tool_calls_history
            self._audit_service.end_call(audit_context, success=True)

            return result, tool_calls_history

        finally:
            await adapter.close()


    async def generate_stream(
        self,
        prompt: str,
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
        max_tokens: int | None = None,
        job_id: str | None = None,
        paper_id: str | None = None,
        provider_id: str | None = None,
        model_id: str | None = None,
        provider_type: str | None = None,
        api_host: str | None = None,
        api_key: str | None = None,
        disable_thinking: bool = False,
        temperature: float | None = None,
        stream_output: bool = True,
    ) -> AsyncGenerator[str, None]:
        """流式生成文本 - 支持多种 LLM 提供商

        Args:
            prompt: 用户提示
            system_prompt: 系统提示
            tier: 模型层级
            max_tokens: 最大token数
            job_id: 任务ID（用于审计）
            paper_id: 论文ID（用于审计）
            provider_id: LLM提供商ID（用于从数据库查找提供方配置）
            model_id: 模型ID（如果提供则覆盖tier选择）
            provider_type: Provider类型（openai/anthropic/gemini等，直接指定）
            api_host: API Host URL（直接指定）
            api_key: API Key（直接指定）

        Yields:
            文本块
        """
        # 调试日志
        logger.info(
            f"[LLM Stream] 收到请求: provider_type={provider_type}, "
            f"api_host={api_host}, api_key={'*' * 4 if api_key else None}, "
            f"model_id={model_id}, provider_id={provider_id}"
        )

        # 预算检查
        estimated_tokens = estimate_tokens(prompt)
        if not self._budget_manager.check_context_budget(estimated_tokens):
            warnings = self._budget_manager.get_warnings()
            logger.warning(f"Context budget warning: {warnings}")

        # 确定实际使用的 provider 配置
        actual_provider_type = provider_type
        actual_api_host = api_host
        actual_api_key = api_key
        actual_model = model_id

        if not provider_type and (provider_id or not (api_host or api_key)):
            resolved = self._resolve_provider_config(provider_id=provider_id, model_id=model_id)
            if provider_id and not resolved:
                raise ModelSettingsError("模型服务不存在或已停用，请重新选择")
            if resolved:
                actual_api_host = resolved["api_host"] or api_host
                actual_api_key = resolved["api_key"] or api_key
                actual_model = resolved["model_id"] or self._get_model_name(tier)
                actual_provider_type = self._effective_provider_type(
                    resolved["provider_type"], resolved.get("endpoint_type"), actual_api_host,
                )
                max_tokens = resolved.get("limits", ModelLimits()).limit(max_tokens, system_prompt, prompt)

        # 开始审计
        provider_tier = ProviderModelTier(tier.value)
        provider_name = actual_provider_type or ("cli" if self.use_cli else "anthropic")
        audit_context = self._audit_service.start_call(
            provider=provider_name,
            model=actual_model or self._get_model_name(tier),
            tier=provider_tier,
            capability=ProviderCapability.TEXT,
            job_id=job_id,
            paper_id=paper_id,
        )
        audit_context.prompt_tokens = estimated_tokens

        self._stats["total_calls"] += 1

        try:
            full_response = ""

            # 如果有自定义 provider 配置，使用 llm_adapters
            # Ollama 不需要 API key，所以特殊处理
            use_adapter = bool(
                actual_provider_type
                and (actual_api_key or actual_provider_type.lower() == "ollama")
            )
            logger.info(
                f"[LLM Stream] use_adapter={use_adapter}, "
                f"actual_provider_type={actual_provider_type}"
            )

            if use_adapter:
                async for chunk in self._stream_with_adapter(
                    prompt=prompt,
                    system_prompt=system_prompt,
                    max_tokens=max_tokens,
                    model_id=actual_model,
                    provider_type=actual_provider_type,
                    api_host=actual_api_host,
                    api_key=actual_api_key,
                    disable_thinking=disable_thinking,
                    temperature=temperature,
                    stream_output=stream_output,
                ):
                    full_response += chunk
                    yield chunk
            else:
                # 检查是否有默认 Anthropic API Key
                anthropic_key = os.environ.get("ANTHROPIC_API_KEY")
                if not anthropic_key:
                    raise RuntimeError(
                        "未配置 LLM 提供商。请在设置中添加并选择一个 LLM 提供商，"
                        "或设置 ANTHROPIC_API_KEY 环境变量。"
                    )

                # 回退到默认 Anthropic SDK
                import anthropic
                client = anthropic.AsyncAnthropic()
                model = actual_model or self._get_model_name(tier)

                async with client.messages.stream(
                    model=model,
                    max_tokens=max_tokens or 8192,
                    system=system_prompt or self.settings.llm.default_system_prompt,
                    messages=[{"role": "user", "content": prompt}],
                ) as stream:
                    async for text in stream.text_stream:
                        full_response += text
                        yield text

            # 记录 token 使用
            output_tokens = estimate_tokens(full_response)
            audit_context.output_tokens = output_tokens
            self._budget_manager.record_input_tokens(estimated_tokens)
            self._budget_manager.record_output_tokens(output_tokens)

            # 结束审计
            self._audit_service.end_call(audit_context, success=True)
            self._stats["successful_calls"] += 1

        except Exception as e:
            self._stats["failed_calls"] += 1
            self._audit_service.end_call(audit_context, success=False, error=str(e))
            logger.error(f"Stream generation error: {e}")
            raise

    async def _stream_with_adapter(
        self,
        prompt: str,
        system_prompt: str | None,
        max_tokens: int | None,
        model_id: str | None,
        provider_type: str,
        api_host: str | None,
        api_key: str,
        disable_thinking: bool = False,
        temperature: float | None = None,
        stream_output: bool = True,
    ) -> AsyncGenerator[str, None]:
        """使用 llm_adapters 进行流式生成

        支持 OpenAI、Anthropic、Gemini 等多种提供商。
        URL 会根据 provider 类型自动格式化。
        """
        from src.services.llm_adapters import (
            CompletionRequest,
            Message,
            MessageRole,
            create_adapter_for_provider,
            AdapterError,
            AuthenticationError,
            RateLimitError,
            ConnectionError as AdapterConnectionError,
            format_provider_url,
        )

        # 调试: 显示 URL 格式化结果
        formatted_url = format_provider_url(provider_type, api_host) if api_host else None
        logger.info(
            f"[LLM Adapter] 创建适配器: provider_type={provider_type}, "
            f"api_host={api_host} -> formatted={formatted_url}, model={model_id}"
        )

        adapter = None
        try:
            # 使用新的工厂函数，自动处理 URL 格式化和适配器选择
            adapter = create_adapter_for_provider(
                provider_type=provider_type,
                api_key=api_key,
                api_host=api_host,
                default_model=model_id,
            )
        except ValueError as e:
            # 不支持的 provider 类型
            logger.error(f"创建 adapter 失败: {e}")
            raise RuntimeError(f"不支持的 LLM 提供商类型: {provider_type}") from e

        try:
            # 构建消息
            messages = []
            if system_prompt:
                messages.append(Message(role=MessageRole.SYSTEM, content=system_prompt))
            messages.append(Message(role=MessageRole.USER, content=prompt))

            # 创建请求
            request = CompletionRequest(
                messages=messages,
                model=model_id,
                max_tokens=max_tokens or 8192,
                temperature=temperature,
                stream=stream_output,
                extra={"thinking": {"type": "disabled"}} if disable_thinking else {},
            )

            # 流式生成
            #
            # 只在「一个字都还没吐出来」时重试：已经流出去的内容收不回来，
            # 重试会让调用方拿到重复的前半段。掐在开头的那种失败（本地代理
            # 对长 prompt 直接 reset）恰好都落在这个可重试的窗口里。
            for attempt in range(STREAM_RETRY_ATTEMPTS):
                emitted = False
                try:
                    if not stream_output:
                        result = await adapter.complete(request)
                        if result.text:
                            yield result.text
                        return
                    async for chunk in adapter.stream(request):
                        if chunk.text:
                            emitted = True
                            yield chunk.text
                    break
                except Exception as e:
                    last = attempt == STREAM_RETRY_ATTEMPTS - 1
                    # 部分兼容网关拒绝 thinking 参数。仅在开始输出前明确被拒时去掉一次。
                    if (not emitted and not last and "thinking" in request.extra
                            and isinstance(e, AdapterError) and e.status_code in (400, 422)
                            and "thinking" in str(e).lower()):
                        request.extra.pop("thinking")
                        continue
                    if emitted or last or not _is_transient_stream_error(e):
                        raise
                    delay = STREAM_RETRY_BACKOFF[min(attempt, len(STREAM_RETRY_BACKOFF) - 1)]
                    logger.warning(
                        f"LLM 流在建立阶段被掐断（{type(e).__name__}），"
                        f"{delay}s 后重试 {attempt + 2}/{STREAM_RETRY_ATTEMPTS}"
                    )
                    await asyncio.sleep(delay)

        except AuthenticationError as e:
            logger.error(f"LLM 认证失败 (provider={provider_type}): {e}")
            raise RuntimeError(f"LLM API 认证失败，请检查 API Key 是否正确") from e
        except RateLimitError as e:
            logger.error(f"LLM 速率限制 (provider={provider_type}): {e}")
            raise RuntimeError(f"LLM API 请求过于频繁，请稍后重试") from e
        except AdapterConnectionError as e:
            logger.error(f"LLM 连接失败 (provider={provider_type}, host={api_host}): {e}")
            raise RuntimeError(f"无法连接到 LLM API，请检查网络和 API 地址") from e
        except AdapterError as e:
            logger.error(f"LLM 调用失败 (provider={provider_type}): {e}")
            raise RuntimeError(f"LLM API 调用失败: {e}") from e
        except Exception as e:
            logger.error(f"LLM 流式生成异常 (provider={provider_type}): {e}")
            raise
        finally:
            if adapter:
                await adapter.close()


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
