"""聊天生成层 — PDF 聊天与助手聊天共享的 LLM 生成管线

从 PDFChatService 原样抽取（纯代码搬家，行为零变化）：
流式生成 / 原生工具调用 / XML Prompt Tool Use（含损坏标签宽松恢复）/
thinking 透传 / 多模态 / reasoning 参数按提供商适配 / MCP 工具装配。

宿主类要求：提供 self.llm（LLMService，Anthropic SDK 回退路径使用）。
"""
import asyncio
import json
import logging
import re
import uuid
from dataclasses import dataclass, replace
from typing import AsyncGenerator, Optional

from src.services.llm import LLMService, ModelTier
from src.services.llm_adapters.url_utils import is_openai_compatible, is_openai_host
from src.services.model_runtime import ModelLimits, ModelSettingsError, selected_model
from src.services.round_control import DEFAULT_TOOL_RESULT_SUFFIX, RoundControl

logger = logging.getLogger(__name__)

# 段落分隔符：注入指令块时与既有对话内容之间留空行
_NL2 = "\n\n"

# LLM 调用失败时插进流里的标记。上层（分析 harness）靠它把「基础设施挂了」
# 和「模型自己选择不动手」区分开 —— 两者都表现为这一轮没有工具调用，
# 但前者该重试，后者才该催促、才该计入空转
LLM_FAILURE_MARKER = "[错误: LLM 调用失败"

# =============================================================================
# Thinking / Reasoning helpers (align with Cherry Studio)
# =============================================================================

_OPENAI_REASONING_MODEL = re.compile(r"^(?:openai/)?(?:o[134]|gpt-[56])(?:[.-]|$)", re.I)
_REASONING_MODEL_PATTERNS = [
    _OPENAI_REASONING_MODEL,
    # Claude
    r"claude-3[.-]7-sonnet", r"claude-sonnet-4", r"claude-opus-4", r"claude-haiku-4",
    # Gemini
    r"gemini.*thinking", r"gemini-2\.5", r"gemini-3",
    # Qwen
    r"qwen.*thinking", r"qwq", r"qvq", r"qwen3", r"qwen-plus", r"qwen-turbo",
    # DeepSeek
    r"deepseek-v3", r"deepseek-chat", r"deepseek.*reasoner",
    # Doubao
    r"doubao.*thinking", r"doubao-seed",
    # Others
    r"hunyuan.*t1", r"hunyuan-a13b",
    r"glm-z1", r"glm-4\.[567]",
    r"grok-[34]", r"mimo-v2", r"kimi-k2",
    r"reasoning", r"reasoner", r"think",
]


def _is_reasoning_model(model_id: Optional[str]) -> bool:
    if not model_id:
        # Unknown model: allow reasoning params rather than silently dropping
        return True
    model_lower = model_id.lower()
    return any(re.search(pattern, model_lower) for pattern in _REASONING_MODEL_PATTERNS)


def _normalize_reasoning_effort(effort: Optional[str]) -> Optional[str]:
    if not effort:
        return None
    effort_raw = effort.lower()
    if effort_raw in {"off", "none"}:
        return None
    if effort_raw in {"low", "medium", "high"}:
        return effort_raw
    if effort_raw in {"very_high", "xhigh"}:
        return "high"
    if effort_raw in {"auto", "default"}:
        return "medium"
    return "medium"


def _build_chat_completions_reasoning_params(
    provider_type: Optional[str],
    model_id: Optional[str],
    reasoning_effort: Optional[str],
) -> dict:
    """Map the UI effort setting to the provider's Chat Completions request body."""
    effort = _normalize_reasoning_effort(reasoning_effort)
    if not effort:
        return {}
    if not _is_reasoning_model(model_id):
        return {}

    pt = (provider_type or "").lower()

    # OpenRouter uses reasoning: { effort }
    if pt == "openrouter":
        return {"reasoning": {"effort": effort}}

    # This is the HTTP body, not the camelCase setting used by the frontend.
    if pt in {"openai-chat", "openai-compatible", "openai-responses"} or is_openai_compatible(pt):
        if _OPENAI_REASONING_MODEL.match(model_id or ""):
            return {"reasoning_effort": effort}
        return {"reasoningEffort": effort}

    return {}


def _should_use_responses_api(provider_type: Optional[str], api_host: Optional[str]) -> bool:
    """Prefer Responses API only for official OpenAI hosts."""
    pt = (provider_type or "").lower()
    if pt not in {"openai-response", "openai-responses"}:
        return False
    return is_openai_host(api_host)


# =============================================================================
# 工具调用"只宣告不执行"兜底
# =============================================================================

# 模型有时只回一句"让我搜索一下…/正在抓取页面确认…"却不发起工具调用。工具循环
# 见到"本轮无工具调用"就把这半句话当最终回答收尾，用户视角就是回答断流。
_TOOL_ANNOUNCE_RE = re.compile(
    r"(让我|我来|我先|我将|我会|正在|马上|稍等|接下来)[^。！？\n]{0,24}?"
    r"(搜索|检索|查询|查一下|查证|抓取|获取|访问|打开|核实|确认)"
    r"|(let me|i'?ll|i am going to|i will|going to)\s+"
    r"(search|look up|fetch|retrieve|check|browse|verify|confirm)",
    re.IGNORECASE,
)

# 宣告句通常很短；超过这个长度多半已经是实质回答，不再重试以免打断正常输出
_TOOL_ANNOUNCE_MAX_CHARS = 120

_TOOL_NUDGE_PROMPT = (
    "[SYSTEM] 你上一条回复只是宣告将要调用工具，但并没有真正发起调用。现在二选一，"
    "不要再宣告：① 立即发起工具调用；② 若信息已足够，直接给出完整的最终回答。"
)


def _looks_like_tool_announcement(text: Optional[str]) -> bool:
    """判断一段回复是否只是"我要去搜索/抓取"的宣告而非实质回答"""
    t = (text or "").strip()
    if not t or len(t) > _TOOL_ANNOUNCE_MAX_CHARS:
        return False
    return bool(_TOOL_ANNOUNCE_RE.search(t))


def _tool_result_suffix(control: Optional[RoundControl]) -> str:
    """工具结果后要追加的话，交给 control 决定（默认仍是原来那句）"""
    if control is not None:
        try:
            return control.tool_result_suffix()
        except AttributeError:
            # 外部传进来的老式 control 可能没有这个方法
            pass
    return DEFAULT_TOOL_RESULT_SUFFIX


def _blocked_domain_notice(result_str: str) -> Optional[str]:
    """联网工具因域名策略被拦截时，生成一条用户可见的提示（不静默）"""
    if not result_str or "blocked_domain" not in result_str:
        return None
    try:
        payload = json.loads(result_str)
    except (TypeError, ValueError):
        return None
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or not data.get("blocked_domain"):
        return None
    reason = data.get("reason") or "域名被拦截"
    return f"⚠️ 已拦截联网访问：{data.get('url') or data['blocked_domain']} —— {reason}"


@dataclass(frozen=True)
class GenerationOptions:
    """Per-request parameters. Never mutate a shared LLM service for one assistant."""
    max_tokens: int = 4096
    temperature: Optional[float] = None
    stream: bool = True
    limits: ModelLimits = ModelLimits()

    @classmethod
    def from_settings(cls, settings: dict):
        return cls(
            max_tokens=int(settings.get("maxTokens") or 4096),
            temperature=settings.get("temperature"),
            stream=settings.get("streamOutput", True),
        )


async def _completion_chunks(adapter, request):
    """Keep tool calls and usage on the final chunk for both provider protocols."""
    if request.stream:
        async for chunk in adapter.stream(request):
            yield chunk
    else:
        from src.services.llm_adapters import StreamChunk
        response = await adapter.complete(request)
        yield StreamChunk(
            text=response.text, thinking=response.thinking_content, is_final=True,
            tool_calls=response.tool_calls, usage=response.usage,
        )


class ChatGenerationMixin:
    """共享生成管线（要求宿主提供 self.llm）"""

    def _strip_tool_result_leaks(
        self,
        text: str,
        tool_results: list[tuple[str, str]],
    ) -> str:
        """移除 LLM 输出中泄漏的工具结果（JSON/工具回显）"""
        if not text or not tool_results:
            return text

        cleaned = text

        # 移除意外输出的 XML 工具结果块
        cleaned = re.sub(r"<tool_use_result>.*?</tool_use_result>", "", cleaned, flags=re.S | re.I)
        cleaned = re.sub(r"<tool_use>.*?</tool_use>", "", cleaned, flags=re.S | re.I)

        for tool_name, result_str in tool_results:
            if not result_str:
                continue
            compact = result_str.strip()
            if len(compact) < 60 and not (compact.startswith("{") or compact.startswith("[")):
                continue

            # 先移除带工具名前缀的回显
            cleaned = cleaned.replace(f"{tool_name} {result_str}", "")
            # 再移除纯结果回显
            cleaned = cleaned.replace(result_str, "")

        # 处理 "exec { ... }" / "search { ... }" 嵌在同一行的回显
        cleaned = re.sub(
            r"(?:^|\s)(exec|search)\s+\{[^\n]*\}\s*",
            " ",
            cleaned,
            flags=re.I,
        )

        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        return cleaned.strip()

    def _resolve_effective_provider_type(
        self,
        provider_type: Optional[str],
        api_host: Optional[str],
        model_id: Optional[str],
    ) -> str:
        """Resolve provider type for adapters (handles OpenAI o-series routing).

        对齐 LLMService._effective_provider_type() 逻辑:
        - openai-response 只在直连 openai.com 时使用
        - 第三方代理统一用 Chat Completions（代理内部自动转换）
        """
        if not provider_type:
            return ""

        pt = provider_type.lower()
        model_lower = (model_id or "").lower()
        is_direct_openai = is_openai_host(api_host)

        effective = pt

        # 自动检测 o-series 模型 → 直连 OpenAI 时升级为 openai-response
        if pt == "openai" and re.match(r"^o\d", model_lower) and is_direct_openai:
            effective = "openai-response"
            logger.info(
                f"[PDF Chat] Detected OpenAI reasoning model {model_id} (direct), "
                "switching to openai-response adapter"
            )

        # 所有 openai-response（无论显式还是自动检测）在代理场景下一律降级
        if effective in ("openai-response", "openai-responses") and not is_direct_openai:
            logger.info(
                f"[PDF Chat] openai-response adapter not compatible with proxy {api_host}, "
                "downgrading to openai-chat"
            )
            effective = "openai"

        return effective

    async def _generate_response(
        self,
        prompt: str,
        provider_id: Optional[str] = None,
        model_id: Optional[str] = None,
        provider_type: Optional[str] = None,
        api_host: Optional[str] = None,
        api_key: Optional[str] = None,
        image_urls: Optional[list[dict]] = None,
        system_prompt: Optional[str] = None,
        user_prompt: Optional[str] = None,
        disable_thinking: bool = False,
    ) -> AsyncGenerator[str, None]:
        """生成LLM响应（真正的流式输出）

        使用 LLM 服务的流式生成 API，实现真正的流式输出。
        当有图片附件时，使用适配器构建多模态消息（参考 Cherry Studio 的消息分离方式）。

        Args:
            prompt: 完整提示词（当 system_prompt/user_prompt 不可用时使用）
            provider_id: LLM提供商ID (如果为None则使用默认)
            model_id: 模型ID (如果为None则使用默认)
            provider_type: Provider类型 (openai/anthropic/gemini等)
            api_host: API Host URL
            api_key: API Key
            image_urls: 图片附件的 data URL 列表
            system_prompt: 系统提示词（独立消息，优先于 prompt 中的混合）
            user_prompt: 用户消息文本（优先于 prompt 中的混合）
        """
        has_adapter = bool(provider_type and (api_key or provider_type.lower() == "ollama"))

        # 有图片但没有适配器时，记录警告（图片将无法传递给 LLM）
        if image_urls and not has_adapter:
            logger.warning(
                f"[PDF Chat] 有 {len(image_urls)} 张图片但无法构建适配器 "
                f"(provider_type={provider_type}, has_key={bool(api_key)})，图片将被忽略"
            )

        # 有图片时，使用 httpx 直接发请求（绕过 SDK，复刻 Cherry Studio）
        if image_urls and has_adapter:
            import httpx
            import json as _json
            from src.services.llm_adapters import format_provider_url

            prefer_responses = _should_use_responses_api(provider_type, api_host)
            text_content = user_prompt or prompt

            # 格式化 URL
            base_url = format_provider_url(provider_type, api_host) if api_host else api_host
            if base_url and not base_url.rstrip("/").endswith("/v1"):
                base_url = base_url.rstrip("/") + "/v1"
            if base_url and not base_url.startswith(("http://", "https://")):
                base_url = f"https://{base_url}"

            req_headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key or 'sk-placeholder'}",
                "HTTP-Referer": "https://cherry-ai.com",
                "X-Title": "Cherry Studio",
            }

            logger.info(
                f"[PDF Chat] _generate_response 多模态(httpx): prefer_responses={prefer_responses}, "
                f"text_len={len(text_content)}, images={len(image_urls)}, model={model_id}"
            )

            responded = False

            if prefer_responses:
                try:
                    url = f"{base_url}/responses"
                    input_messages = []
                    if system_prompt:
                        input_messages.append({
                            "role": "developer",
                            "content": [{"type": "input_text", "text": system_prompt}]
                        })
                    content_parts = [{"type": "input_text", "text": text_content}]
                    for img in image_urls:
                        content_parts.append({"type": "input_image", "detail": "auto", "image_url": img["url"]})
                    input_messages.append({"role": "user", "content": content_parts})
                    body = {"model": model_id, "input": input_messages, "stream": True}

                    async with httpx.AsyncClient(timeout=120.0) as hc:
                        async with hc.stream("POST", url, headers=req_headers,
                                              content=_json.dumps(body, ensure_ascii=False).encode("utf-8")) as resp:
                            if resp.status_code != 200:
                                error_body = await resp.aread()
                                raise Exception(f"Responses API {resp.status_code}: {error_body.decode('utf-8', errors='replace')[:300]}")
                            async for line in resp.aiter_lines():
                                if not line or not line.startswith("data: "):
                                    continue
                                data_str = line[6:]
                                if data_str.strip() == "[DONE]":
                                    break
                                try:
                                    event = _json.loads(data_str)
                                except _json.JSONDecodeError:
                                    continue
                                if event.get("type") == "response.output_text.delta":
                                    delta = event.get("delta", "")
                                    if delta:
                                        responded = True
                                        yield delta
                                elif event.get("type") == "response.completed":
                                    break
                    if responded:
                        return
                    logger.warning("[PDF Chat] Responses API 空响应，回退到 Chat Completions")
                except Exception as e:
                    logger.warning(f"[PDF Chat] Responses API 失败 ({e})，回退到 Chat Completions")

            # Chat Completions fallback
            try:
                url = f"{base_url}/chat/completions"
                sdk_messages = []
                if system_prompt:
                    sdk_messages.append({"role": "system", "content": system_prompt})
                content_parts = [{"type": "text", "text": text_content}]
                for img in image_urls:
                    content_parts.append({"type": "image_url", "image_url": {"url": img["url"]}})
                sdk_messages.append({"role": "user", "content": content_parts})
                body = {"model": model_id, "messages": sdk_messages, "stream": True, "max_tokens": 4096}

                async with httpx.AsyncClient(timeout=120.0) as hc:
                    async with hc.stream("POST", url, headers=req_headers,
                                          content=_json.dumps(body, ensure_ascii=False).encode("utf-8")) as resp:
                        if resp.status_code != 200:
                            error_body = await resp.aread()
                            raise Exception(f"Chat Completions {resp.status_code}: {error_body.decode('utf-8', errors='replace')[:300]}")
                        async for line in resp.aiter_lines():
                            if not line or not line.startswith("data: "):
                                continue
                            data_str = line[6:]
                            if data_str.strip() == "[DONE]":
                                break
                            try:
                                chunk = _json.loads(data_str)
                            except _json.JSONDecodeError:
                                continue
                            choices = chunk.get("choices", [])
                            if choices:
                                content = choices[0].get("delta", {}).get("content")
                                if content:
                                    yield content
                return
            except Exception as e:
                logger.error(f"[PDF Chat] Chat Completions 多模态也失败: {e}", exc_info=True)
                yield f"\n[图片处理失败: {str(e)[:200]}，回退到纯文本模式]\n"

        try:
            # 使用 LLM 服务的流式生成
            async for chunk in self.llm.generate_stream(
                prompt=prompt,
                tier=ModelTier.SONNET,  # fallback tier
                provider_id=provider_id,
                model_id=model_id,
                provider_type=provider_type,
                api_host=api_host,
                api_key=api_key,
                disable_thinking=disable_thinking,
            ):
                yield chunk
        except Exception as e:
            # 如果有直接 provider 配置，不回退（避免触发 circuit breaker）
            if provider_type and api_key:
                import logging
                logging.error(f"LLM 流式生成失败 (provider={provider_type}): {e}", exc_info=True)
                # 不少异常（超时、连接中断）的 str() 是空串，直接内插等于给出
                # 「[错误: LLM 调用失败 - ]」这种什么也没说的提示，排查时毫无线索
                detail = str(e).strip() or e.__class__.__name__
                yield f"\n\n{LLM_FAILURE_MARKER} - {detail}]"
                return

            # 如果流式生成失败，回退到同步生成 + 模拟流式
            import logging
            logging.warning(f"流式生成失败，回退到模拟流式: {e}")

            # 获取完整响应
            response = await self.llm.generate(
                prompt=prompt,
                tier=ModelTier.SONNET,
                provider_id=provider_id,
                model_id=model_id,
            )

            # 按句子分割，模拟流式输出
            sentences = re.split(r'([。！？\.\!\?])', response)

            buffer = ""
            for i, part in enumerate(sentences):
                buffer += part
                # 当遇到句子结束符时，输出整个句子
                if part in '。！？.!?':
                    yield buffer
                    buffer = ""
                    # 添加短暂延迟模拟打字效果
                    await asyncio.sleep(0.02)

            # 输出剩余内容
            if buffer:
                yield buffer

    def _check_provider_tools_support(
        self,
        provider_type: Optional[str],
        api_host: Optional[str],
    ) -> bool:
        """检查提供商是否支持原生工具调用（function calling）

        只有官方 API 端点才使用原生工具调用，所有第三方/兼容 API 都使用
        Prompt Tool Use (XML注入) 以确保一致的 Hub 体验。

        Returns:
            True 如果应该使用原生工具调用，False 使用 Prompt Tool Use
        """
        # 只有官方 API 端点使用原生工具调用
        # 所有第三方/兼容 API 使用 Prompt Tool Use (更一致的体验)
        NATIVE_TOOLS_HOSTS = [
            'api.openai.com',      # OpenAI 官方
            'api.anthropic.com',   # Anthropic 官方
            'generativelanguage.googleapis.com',  # Google Gemini 官方
        ]

        if api_host:
            host_lower = api_host.lower()
            for native_host in NATIVE_TOOLS_HOSTS:
                if native_host in host_lower:
                    return True

        # 所有其他提供商（包括 DeepSeek、OpenRouter、兼容 API 等）
        # 都使用 Prompt Tool Use 模式
        return False

    async def _get_mcp_tools(
        self,
        mcp_mode: str,
        mcp_servers: Optional[list[str]] = None,
    ) -> tuple[list[dict], Optional[str]]:
        """获取 MCP 工具定义

        Args:
            mcp_mode: 'auto' 或 'manual'
            mcp_servers: manual 模式下选中的服务器列表

        Returns:
            (工具定义列表, Auto模式下的系统提示 或 None)
        """
        try:
            from src.services.mcp.manager import get_mcp_manager, initialize_mcp_manager
            manager = get_mcp_manager()

            # 确保 MCP 管理器已初始化（避免启动事件未触发的情况）
            if not manager.is_initialized:
                try:
                    await initialize_mcp_manager()
                    manager = get_mcp_manager()
                except Exception as e:
                    import logging
                    logging.error(f"MCP 管理器初始化失败: {e}")
                    return [], None

            if mcp_mode == 'auto':
                # Auto 模式：返回 Hub 工具 (search, exec) + Hub 系统提示
                # 按需启动所有启用的服务器（Hub 需要它们来聚合工具）
                servers = manager.list_servers()
                for server in servers:
                    if server.get("enabled") and not server.get("running"):
                        try:
                            await manager.start_server(server["name"])
                        except Exception as e:
                            import logging
                            logging.warning(f"MCP Server 启动失败: {server.get('name')}: {e}")

                # 获取 Hub Server
                hub = manager.get_hub_server()

                # 获取 Hub 工具定义和系统提示
                from src.services.mcp.hub.prompts import get_hub_system_prompt
                tools_for_prompt = await hub.get_tools_for_prompt()
                hub_system_prompt = get_hub_system_prompt(tools_for_prompt)
                return hub.get_hub_tools_schema(), hub_system_prompt

            elif mcp_mode == 'manual' and mcp_servers:
                # Manual 模式：只返回选中服务器的工具（不需要 Hub 提示）
                for server_name in mcp_servers:
                    status = manager.get_server_status(server_name)
                    if status and not status.get("running"):
                        try:
                            await manager.start_server(server_name)
                        except Exception as e:
                            import logging
                            logging.warning(f"MCP Server 启动失败: {server_name}: {e}")

                # 返回选中服务器的工具
                from src.services.mcp.naming import to_camel_case, MCP_PREFIX, MCP_DELIMITER
                all_tools = manager.get_claude_tools_schema()
                # 工具名格式: mcp__{serverCamel}__{toolCamel}
                selected_prefixes = [f"{MCP_PREFIX}{to_camel_case(s)}{MCP_DELIMITER}" for s in mcp_servers]
                tools = [
                    t for t in all_tools
                    if any(t.get("name", "").startswith(p) for p in selected_prefixes)
                ]
                return tools, None

            return [], None
        except Exception as e:
            import logging
            logging.error(f"获取 MCP 工具失败: {e}")
            return [], None

    async def _assistant_response(
        self, prompt, provider_type, api_host, api_key, model_id, options,
        system_prompt=None, user_prompt=None, reasoning_effort=None, image_urls=None,
    ):
        """One plain or XML round. Keep the existing text budget, audit and retry path."""
        from src.services.llm_adapters import (
            CompletionRequest, Message, MessageContent, MessageRole, create_adapter_for_provider,
        )
        provider = self._resolve_effective_provider_type(provider_type, api_host, model_id)
        thinking = reasoning_effort and reasoning_effort != "off"
        max_tokens = options.limits.limit(options.max_tokens, system_prompt, user_prompt or prompt)
        if not thinking and not image_urls and api_key:
            async for text in self.llm.generate_stream(
                prompt=user_prompt or prompt, system_prompt=system_prompt, model_id=model_id,
                provider_type=provider, api_host=api_host, api_key=api_key,
                max_tokens=max_tokens, temperature=options.temperature, stream_output=options.stream,
            ):
                yield {"type": "chunk", "content": text}
            return

        messages = []
        if system_prompt:
            messages.append(Message(role=MessageRole.SYSTEM, content=system_prompt))
        content = user_prompt or prompt
        if image_urls:
            content = [MessageContent(type="text", text=content)] + [
                MessageContent(type="image_url", image_url=image["url"]) for image in image_urls
            ]
        messages.append(Message(role=MessageRole.USER, content=content))
        request = CompletionRequest(
            messages=messages, model=model_id, max_tokens=max_tokens,
            temperature=options.temperature, stream=options.stream,
            extra=self._build_reasoning_params(
                reasoning_effort, provider, model_id, max_tokens,
            ) if thinking else {},
        )
        adapter = create_adapter_for_provider(
            provider_type=provider, api_key=api_key or "", api_host=api_host, default_model=model_id,
        )
        started = False
        try:
            async for chunk in _completion_chunks(adapter, request):
                if chunk.thinking:
                    if not started:
                        started = True
                        yield {"type": "thinking_start"}
                    if chunk.thinking != "__reasoning_start__":
                        yield {"type": "thinking_delta", "content": chunk.thinking}
                if chunk.text:
                    if started:
                        started = False
                        yield {"type": "thinking_complete"}
                    yield {"type": "chunk", "content": chunk.text}
            if started:
                yield {"type": "thinking_complete"}
        finally:
            await adapter.close()

    async def _generate_response_with_tools(
        self,
        prompt: str,
        provider_id: Optional[str] = None,
        model_id: Optional[str] = None,
        provider_type: Optional[str] = None,
        api_host: Optional[str] = None,
        api_key: Optional[str] = None,
        mcp_tools: list[dict] = None,
        mcp_mode: Optional[str] = None,
        system_prompt: Optional[str] = None,
        user_prompt: Optional[str] = None,
        reasoning_effort: Optional[str] = None,
        image_urls: Optional[list[dict]] = None,
        kb_tool_ids: Optional[list[str]] = None,
        max_tool_rounds: int = 5,
        control: Optional["RoundControl"] = None,
        disable_thinking: bool = False,
        generation: Optional[GenerationOptions] = None,
    ) -> AsyncGenerator[dict, None]:
        """生成 LLM 响应（支持工具调用）

        支持所有具有 tool calling 能力的 LLM 提供商（OpenAI、Anthropic、Gemini 等）。

        Args:
            prompt: 提示词
            provider_id: LLM提供商ID
            model_id: 模型ID
            provider_type: Provider类型 (openai/anthropic/gemini等)
            api_host: API Host URL
            api_key: API Key
            mcp_tools: MCP 工具定义列表 (Claude API 格式)
            max_tool_rounds: 工具循环轮数上限（聊天默认 5；论文分析 harness 传更大值）
            control: 每轮循环的控制钩子（阶段推进/插话/暂停/终止），见 round_control.py

        Yields:
            事件字典：
            - {"type": "chunk", "content": "..."}
            - {"type": "tool_call", "tool": "...", "args": {...}}
            - {"type": "tool_result", "tool": "...", "result": "..."}
        """
        import logging
        logger = logging.getLogger(__name__)

        capabilities = {}
        if provider_id and model_id and getattr(self, "db", None) is not None:
            model = selected_model(self.db.get_llm_provider(provider_id), model_id)
            provider_type = LLMService._effective_provider_type(provider_type, model.get("endpointType"), api_host)
            capabilities = model.get("capabilities") or {}
            if capabilities.get("reasoning") is False:
                reasoning_effort = None
            if image_urls and capabilities.get("vision") is False:
                raise ModelSettingsError("此模型已关闭视觉能力，请移除图片或选择视觉模型")
            limits = ModelLimits.from_model(model)
            if limits.context or limits.output:
                generation = replace(generation or GenerationOptions(), limits=limits)

        if generation and (provider_type or "").lower() == "anthropic":
            if reasoning_effort and reasoning_effort != "off":
                if generation.max_tokens <= 1024:
                    raise ValueError("Anthropic 思考模式需要最大回复大于 1024 tokens，请调高上限或关闭思考。")
                generation = replace(generation, temperature=None)
            elif generation.temperature is not None and generation.temperature > 1:
                raise ValueError("Anthropic 温度需要在 0 到 1 之间，请调整助手设置。")

        # 日志里只能包含布尔值。Python 的 or 可能直接返回传入的密钥。
        use_adapter = bool(provider_type and (api_key or provider_type.lower() == "ollama" or generation))
        # 如果没有工具，回退到普通流式生成
        if not mcp_tools:
            if generation and provider_type:
                async for event in self._assistant_response(
                    prompt, provider_type, api_host, api_key, model_id, generation,
                    system_prompt, user_prompt, reasoning_effort, image_urls,
                ):
                    yield event
                return
            logger.info("[PDF Chat] 没有MCP工具，使用普通流式生成")
            # If reasoning is enabled and we have adapter config, use adapter streaming for thinking
            if reasoning_effort and reasoning_effort != 'off' and use_adapter:
                async for event in self._stream_with_thinking(
                    prompt, model_id, provider_type, api_host, api_key,
                    system_prompt, user_prompt, reasoning_effort,
                    image_urls=image_urls,
                ):
                    yield event
            elif image_urls and use_adapter:
                # 有图片附件时使用适配器构建多模态消息（参考 Cherry Studio）
                # 必须分离 system/user 消息，不能把所有内容塞进一个 text
                async for event in self._stream_multimodal(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt or prompt,
                    model_id=model_id,
                    provider_type=provider_type,
                    api_host=api_host,
                    api_key=api_key,
                    image_urls=image_urls,
                ):
                    yield event
            else:
                async for chunk in self._generate_response(
                    prompt, provider_id, model_id, provider_type, api_host, api_key,
                    image_urls=image_urls,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    disable_thinking=disable_thinking,
                ):
                    yield {"type": "chunk", "content": chunk}
            return

        # 检查提供商是否支持工具调用
        # 某些国内 API 不支持 OpenAI 的 function calling 接口
        tools_supported = (capabilities.get("functionCall") is not False
                           and self._check_provider_tools_support(provider_type, api_host))
        if not tools_supported:
            logger.warning(f"[PDF Chat] 提供商不支持原生工具调用，使用 Prompt Tool Use: provider={provider_type}, host={api_host}")
            # 工具模式切换属于内部实现细节，只记日志不打扰用户
            # 使用 Prompt Tool Use 回退
            async for event in self._generate_response_with_prompt_tool_use(
                prompt,
                provider_id,
                model_id,
                provider_type,
                api_host,
                api_key,
                mcp_tools,
                mcp_mode,
                kb_tool_ids=kb_tool_ids,
                image_urls=image_urls,
                reasoning_effort=reasoning_effort,
                max_tool_rounds=max_tool_rounds,
                control=control,
                generation=generation,
            ):
                yield event
            return

        logger.info(
            f"[PDF Chat] 工具调用判断: use_adapter={use_adapter}, "
            f"provider_type={provider_type}, has_api_key={bool(api_key)}, "
            f"mcp_tools_count={len(mcp_tools)}"
        )

        if use_adapter:
            # 使用 LLM 适配器进行带工具的生成
            async for event in self._generate_with_adapter_tools(
                prompt=prompt,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                provider_id=provider_id,
                model_id=model_id,
                provider_type=provider_type,
                api_host=api_host,
                api_key=api_key,
                mcp_tools=mcp_tools,
                mcp_mode=mcp_mode,
                reasoning_effort=reasoning_effort,
                image_urls=image_urls,
                kb_tool_ids=kb_tool_ids,
                max_tool_rounds=max_tool_rounds,
                control=control,
                generation=generation,
            ):
                yield event
        else:
            # 回退到默认的 Anthropic SDK（通过 self.llm.generate_with_tools）
            # 注意: Anthropic SDK 不支持多模态图片，当有图片时使用 Prompt Tool Use 代替
            if image_urls:
                logger.info("[PDF Chat] Anthropic SDK 不支持图片，回退到 Prompt Tool Use 模式")
                async for event in self._generate_response_with_prompt_tool_use(
                    prompt,
                    provider_id,
                    model_id,
                    provider_type or "",
                    api_host,
                    api_key,
                    mcp_tools,
                    mcp_mode,
                    kb_tool_ids=kb_tool_ids,
                    image_urls=image_urls,
                    reasoning_effort=reasoning_effort,
                    max_tool_rounds=max_tool_rounds,
                    control=control,
                ):
                    yield event
                return

            try:
                result, tool_calls_history = await self.llm.generate_with_tools(
                    prompt=prompt,
                    tools=mcp_tools,
                    tier=ModelTier.SONNET,
                    max_tool_rounds=max_tool_rounds,
                )

                # Yield tool call info for display
                for tool_call in tool_calls_history:
                    # Generate call_id if not present
                    call_id = tool_call.get("id") or f"call_{uuid.uuid4().hex[:16]}"
                    yield {
                        "type": "tool_call",
                        "tool": tool_call.get("name"),
                        "args": tool_call.get("input", {}),
                        "call_id": call_id,
                    }

                # 输出最终结果（模拟流式）
                sentences = re.split(r'([。！？\.\!\?])', result)
                buffer = ""
                for part in sentences:
                    buffer += part
                    if part in '。！？.!?':
                        yield {"type": "chunk", "content": buffer}
                        buffer = ""
                        await asyncio.sleep(0.02)
                if buffer:
                    yield {"type": "chunk", "content": buffer}

            except Exception as e:
                logger.error(f"Anthropic SDK 工具调用失败: {e}")
                # 回退到普通生成
                async for chunk in self._generate_response(
                    prompt, provider_id, model_id, provider_type, api_host, api_key,
                    image_urls=image_urls,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                ):
                    yield {"type": "chunk", "content": chunk}

    async def _generate_with_adapter_tools(
        self,
        prompt: str,
        provider_id: Optional[str],
        model_id: Optional[str],
        provider_type: str,
        api_host: Optional[str],
        api_key: str,
        mcp_tools: list[dict],
        mcp_mode: Optional[str] = None,
        max_tool_rounds: int = 5,
        system_prompt: Optional[str] = None,
        user_prompt: Optional[str] = None,
        reasoning_effort: Optional[str] = None,
        image_urls: Optional[list[dict]] = None,
        kb_tool_ids: Optional[list[str]] = None,
        control: Optional[RoundControl] = None,
        generation: Optional[GenerationOptions] = None,
    ) -> AsyncGenerator[dict, None]:
        """使用 LLM 适配器进行带工具的生成

        支持 OpenAI、Anthropic、Gemini 等所有具有 tool calling 能力的提供商。

        Args:
            prompt: 提示词
            model_id: 模型ID
            provider_type: Provider 类型
            api_host: API Host URL
            api_key: API Key
            mcp_tools: Claude API 格式的工具定义列表
            max_tool_rounds: 最大工具调用轮数
            kb_tool_ids: 知识库相关工具 ID 列表
        """
        import logging
        logger = logging.getLogger(__name__)

        from src.services.llm_adapters import (
            create_adapter_for_provider,
            CompletionRequest,
            CompletionResponse,
            Message,
            MessageRole,
            MessageContent,
            UsageInfo,
        )

        logger.info(
            f"[PDF Chat] 使用适配器进行工具调用: provider_type={provider_type}, "
            f"model={model_id}, tools_count={len(mcp_tools)}"
        )

        # 转换工具定义格式：Claude API -> ToolDefinition
        tools = self._convert_claude_tools_to_adapter(mcp_tools)

        # 获取 MCP manager 用于执行工具
        from src.services.mcp.manager import get_mcp_manager
        from src.services.mcp.pipeline import ToolExecutionPipeline
        mcp_manager = get_mcp_manager()

        # Create unified pipeline for tool execution (Cherry alignment)
        hub_server = mcp_manager.get_hub_server() if hasattr(mcp_manager, 'get_hub_server') else None
        pipeline = ToolExecutionPipeline(
            mcp_manager=mcp_manager,
            hub_server=hub_server,
            max_depth=max_tool_rounds,
            kb_tool_ids=kb_tool_ids or [],
            allowed_tools={tool["name"] for tool in mcp_tools},
        )

        # 设置 Hub 审批回调（用于 Auto 模式下的工具审批）
        hub_approval_queue: asyncio.Queue = asyncio.Queue()
        if hub_server:
            def on_hub_approval_needed(request_id: str, server_name: str, tool_name: str, args: dict):
                """Hub 工具需要审批时的回调"""
                logger.info(f"[PDF Chat] Hub approval needed: {server_name}/{tool_name} (request_id={request_id})")
                hub_approval_queue.put_nowait({
                    "type": "pending_approval",
                    "tool": f"mcp__{server_name}__{tool_name}",
                    "call_id": f"hub_{request_id[:16]}",
                    "request_id": request_id,
                    "args": args,
                })
            hub_server.set_approval_callback(on_hub_approval_needed, timeout=60)

        adapter = None
        effective_provider_type = self._resolve_effective_provider_type(
            provider_type, api_host, model_id
        )
        options = generation or GenerationOptions()
        has_yielded_content = False
        try:
            # 创建适配器（用户选择 openai-response 或检测到 o 系列模型则使用 /responses 端点）
            adapter = create_adapter_for_provider(
                provider_type=effective_provider_type,
                api_key=api_key or "",
                api_host=api_host,
                default_model=model_id,
            )

            # 构建初始消息
            messages = []
            if system_prompt:
                messages.append(Message(role=MessageRole.SYSTEM, content=system_prompt))

            # 构建用户消息（支持多模态：文本 + 图片）
            user_text = user_prompt or prompt
            if image_urls:
                # 多模态消息：文本 + 图片
                content_parts = [MessageContent(type="text", text=user_text)]
                for img in image_urls:
                    content_parts.append(MessageContent(
                        type="image_url",
                        image_url=img["url"],
                    ))
                messages.append(Message(role=MessageRole.USER, content=content_parts))
                logger.info(f"[PDF Chat] 构建多模态消息: text + {len(image_urls)} 张图片")
            else:
                messages.append(Message(role=MessageRole.USER, content=user_text))

            # 工具调用循环
            nudged = False  # "只宣告不调用"纠正指令只补发一次
            for round_num in range(max_tool_rounds):
                # 轮次边界的控制点：阶段推进 / 插话 / 暂停 / 终止（control=None 时无行为）
                if control is not None:
                    directive = await control.before_round(round_num)
                    if directive.abort:
                        if directive.reason:
                            yield {"type": "notice", "content": directive.reason}
                        break
                    if directive.inject:
                        messages.append(Message(role=MessageRole.USER, content=directive.inject))

                if not pipeline.check_depth():
                    logger.warning(f"[PDF Chat] Tool recursion depth limit reached: {pipeline.current_depth}/{pipeline.max_depth}")
                    break
                pipeline.increment_depth()
                logger.info(f"[PDF Chat] 工具调用轮次 {round_num + 1}/{max_tool_rounds}")

                # 调用 LLM
                round_limit = options.limits.limit(options.max_tokens, messages, tools)
                extra_params = {}
                if reasoning_effort and reasoning_effort != 'off':
                    extra_params = self._build_reasoning_params(
                        reasoning_effort, effective_provider_type, model_id, round_limit
                    )
                request = CompletionRequest(
                    messages=messages,
                    model=model_id,
                    tools=tools,
                    tool_choice="auto",
                    max_tokens=round_limit,
                    temperature=options.temperature,
                    stream=options.stream,
                    extra=extra_params,
                )

                # 使用流式调用以实时展示思考过程（而非 complete 一次性返回）
                thinking_started_round = False
                text_parts = []
                final_tool_calls = None
                final_usage = None

                async for chunk in _completion_chunks(adapter, request):
                    # 流式思考内容 → 实时推送前端
                    if chunk.thinking:
                        if chunk.thinking == "__reasoning_start__":
                            # 代理返回 reasoning 输出项但无 summary 文本
                            if not thinking_started_round:
                                thinking_started_round = True
                                yield {"type": "thinking_start"}
                                has_yielded_content = True
                        else:
                            # 实际思考文本（含 batch summary 回退文本）
                            if not thinking_started_round:
                                thinking_started_round = True
                                yield {"type": "thinking_start"}
                                has_yielded_content = True
                            yield {"type": "thinking_delta", "content": chunk.thinking}
                    # 流式文本 — Cherry Studio 模式：文本到达时关闭思考
                    if chunk.text:
                        if thinking_started_round:
                            yield {"type": "thinking_complete"}
                            thinking_started_round = False
                        text_parts.append(chunk.text)
                    # 最终 chunk 携带工具调用和 usage
                    if chunk.is_final:
                        final_tool_calls = chunk.tool_calls
                        final_usage = chunk.usage

                # 安全关闭
                if thinking_started_round:
                    yield {"type": "thinking_complete"}

                # 构造等效 response 对象以复用后续逻辑
                response = CompletionResponse(
                    text="".join(text_parts),
                    usage=final_usage or UsageInfo(input_tokens=0, output_tokens=0, total_tokens=0),
                    tool_calls=final_tool_calls or [],
                    finish_reason="completed",
                    model=model_id or "",
                    thinking_content="",
                )

                logger.info(
                    f"[PDF Chat] LLM响应: text_length={len(response.text or '')}, "
                    f"tool_calls_count={len(response.tool_calls) if response.tool_calls else 0}, "
                    f"finish_reason={getattr(response, 'finish_reason', 'N/A')}"
                )
                if response.tool_calls:
                    logger.info(f"[PDF Chat] 工具调用列表: {[tc.name for tc in response.tool_calls]}")

                # 检查是否有工具调用
                if response.tool_calls:
                    # 处理所有工具调用
                    tool_results = []
                    for tc in response.tool_calls:
                        # Use adapter's tool call id or generate one
                        call_id = tc.id or f"call_{uuid.uuid4().hex[:16]}"
                        logger.info(f"[PDF Chat] 调用工具: {tc.name} (call_id={call_id}) args={tc.arguments}")

                        # 发送工具调用事件
                        yield {
                            "type": "tool_call",
                            "tool": tc.name,
                            "args": tc.arguments,
                            "call_id": call_id,
                        }
                        has_yielded_content = True

                        # 使用统一 Pipeline 执行工具（带 Hub 审批事件轮询）
                        is_hub_tool = tc.name in ("search", "exec")
                        if is_hub_tool and hub_server:
                            # Hub 工具需要轮询审批队列
                            exec_task = asyncio.create_task(
                                pipeline.execute_tool(tc.name, tc.arguments, call_id)
                            )
                            while not exec_task.done():
                                # 检查队列中的审批事件
                                try:
                                    approval_event = hub_approval_queue.get_nowait()
                                    logger.info(f"[PDF Chat] Yielding Hub approval event: {approval_event}")
                                    yield approval_event
                                except asyncio.QueueEmpty:
                                    pass
                                # 短暂等待让任务继续执行
                                await asyncio.sleep(0.1)
                            result = await exec_task
                        else:
                            result = await pipeline.execute_tool(tc.name, tc.arguments, call_id)

                        # 检查是否需要审批（Manual 模式的工具）
                        if result.pending_approval and result.approval_request_id:
                            logger.info(f"[PDF Chat] 工具需要审批: {tc.name} (request_id={result.approval_request_id})")

                            # 发送审批请求事件到前端
                            yield {
                                "type": "pending_approval",
                                "tool": tc.name,
                                "call_id": call_id,
                                "request_id": result.approval_request_id,
                                "args": tc.arguments,
                                # 权限键（内置工具可能带 :network 后缀）。前端
                                # 「始终允许」要写回的是这一对，而不是 tool 名。
                                "server_name": result.approval_server,
                                "permission_tool": result.approval_tool,
                            }

                            # 等待审批结果
                            from src.services.mcp.permissions import get_permission_manager
                            permission_manager = get_permission_manager()
                            approved = await permission_manager.wait_for_approval(
                                result.approval_request_id, timeout=60
                            )

                            if approved:
                                logger.info(f"[PDF Chat] 工具已批准，继续执行: {tc.name}")
                                # 执行已批准的工具
                                result = await pipeline.execute_approved_tool(tc.name, tc.arguments, call_id)
                                result_str = result.result
                            else:
                                # 审批被拒绝或超时
                                logger.info(f"[PDF Chat] 工具审批被拒绝或超时: {tc.name}")
                                result_str = f"Tool {tc.name} was rejected or approval timed out"
                        else:
                            result_str = result.result

                        # 发送工具结果事件 (with matching call_id)
                        tool_result_event = {
                            "type": "tool_result",
                            "tool": tc.name,
                            "result": pipeline.truncate_result(result_str),
                            "call_id": call_id,
                            "is_error": result.is_error,
                        }
                        logger.info(f"[PDF Chat] Yielding tool_result event: call_id={call_id}, tool={tc.name}")
                        yield tool_result_event

                        blocked_notice = _blocked_domain_notice(result_str)
                        if blocked_notice:
                            yield {"type": "notice", "content": blocked_notice}

                        tool_results.append({
                            "id": tc.id,
                            "name": tc.name,
                            "result": result_str,
                        })

                    # 添加助手消息（包含工具调用）
                    assistant_content = []
                    for tc in response.tool_calls:
                        assistant_content.append(MessageContent(
                            type="tool_use",
                            tool_call_id=tc.id,
                            tool_name=tc.name,
                            tool_input=tc.arguments,
                        ))
                    messages.append(Message(role=MessageRole.ASSISTANT, content=assistant_content))

                    # 添加工具结果
                    for tr in tool_results:
                        messages.append(Message(
                            role=MessageRole.TOOL,
                            content=[MessageContent(
                                type="tool_result",
                                tool_call_id=tr["id"],
                                tool_name=tr["name"],
                                tool_result=tr["result"],
                            )],
                            name=tr["name"],
                        ))

                    # 中间轮次的文本（LLM 的 reasoning/commentary）不发送给用户
                    # 只有最终轮次（无工具调用）的文本才发送
                    if response.text:
                        logger.debug(f"[PDF Chat] 中间轮次文本（不发送）: {response.text[:200]}...")

                else:
                    # 只宣告要调用工具却没真正调用：补一次纠正指令重试，
                    # 否则这半句话会被当成最终回答（用户视角=断流）
                    if (
                        not nudged
                        and round_num + 1 < max_tool_rounds
                        and _looks_like_tool_announcement(response.text)
                    ):
                        nudged = True
                        logger.warning(
                            f"[PDF Chat] 模型仅宣告工具调用未实际发起，补发纠正指令重试: {(response.text or '')[:50]!r}"
                        )
                        messages.append(Message(role=MessageRole.ASSISTANT, content=response.text or ""))
                        messages.append(Message(role=MessageRole.USER, content=_TOOL_NUDGE_PROMPT))
                        continue

                    # 没有工具调用，输出最终响应
                    if response.text:
                        cleaned_text = self._strip_tool_result_leaks(response.text, pipeline.results_history)
                        if cleaned_text != response.text:
                            logger.warning(f"[PDF Chat] _strip_tool_result_leaks removed content (fallback cleanup triggered)")
                        if not options.stream:
                            yield {"type": "chunk", "content": cleaned_text}
                            break
                        # 模拟流式输出
                        sentences = re.split(r'([。！？\.\!\?])', cleaned_text)
                        buffer = ""
                        for part in sentences:
                            buffer += part
                            if part in '。！？.!?':
                                yield {"type": "chunk", "content": buffer}
                                buffer = ""
                                await asyncio.sleep(0.02)
                        if buffer:
                            yield {"type": "chunk", "content": buffer}

                    # 空转轮的控制点：harness 可据此把模型叫回去继续干活
                    if control is not None and round_num + 1 < max_tool_rounds:
                        idle = await control.on_idle_round(round_num, response.text or "")
                        if idle.inject:
                            messages.append(Message(role=MessageRole.ASSISTANT, content=response.text or ""))
                            messages.append(Message(role=MessageRole.USER, content=idle.inject))
                            continue
                    break

        except ModelSettingsError:
            raise
        except Exception as e:
            import traceback
            logger.error(f"[PDF Chat] 适配器工具调用失败: {e}\n{traceback.format_exc()}")

            # 如果已经向前端发送了内容（工具调用/文本），不要回退重新生成（会导致重复内容）
            if has_yielded_content:
                logger.warning("[PDF Chat] 跳过回退：已有内容发送到前端，回退会导致重复")
                yield {"type": "chunk", "content": f"\n\n[工具调用出错: {str(e)[:100]}]"}
                return

            # 回退过程对用户透明：只记日志，不发 notice
            logger.warning(f"[PDF Chat] 原生工具调用失败，回退到 XML 工具模式: {e}")
            # 尝试使用 Prompt Tool Use 回退
            try:
                async for event in self._generate_response_with_prompt_tool_use(
                    prompt,
                    provider_id,
                    model_id,
                    provider_type,
                    api_host,
                    api_key,
                    mcp_tools,
                    mcp_mode,
                    kb_tool_ids=kb_tool_ids,
                    image_urls=image_urls,
                    reasoning_effort=reasoning_effort,
                    generation=generation,
                ):
                    yield event
            except Exception as fallback_error:
                if generation:
                    raise
                logger.error(f"[PDF Chat] Prompt Tool Use 也失败，回退到无工具模式: {fallback_error}")
                yield {"type": "notice", "content": f"工具调用完全失败，回退到普通对话: {str(fallback_error)[:100]}"}
                async for chunk in self._generate_response(
                    prompt, None, model_id, provider_type, api_host, api_key,
                    image_urls=image_urls,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                ):
                    yield {"type": "chunk", "content": chunk}
        finally:
            if adapter:
                await adapter.close()

    def _build_reasoning_params(
        self,
        reasoning_effort: str,
        provider_type: Optional[str],
        model_id: Optional[str],
        max_tokens: int = 4096,
    ) -> dict:
        """构建推理/思维链参数（传入 CompletionRequest.extra）

        根据提供商类型返回不同格式的推理参数。

        Args:
            reasoning_effort: low/medium/high
            provider_type: 适配器类型
            model_id: 模型ID

        Returns:
            extra params dict for CompletionRequest
        """
        pt = (provider_type or "").lower()
        model_lower = (model_id or "").lower()

        # Normalize effort
        effort_raw = (reasoning_effort or "").lower()
        if effort_raw in {"low", "medium", "high"}:
            effort = effort_raw
        elif effort_raw in {"very_high", "xhigh"}:
            effort = "high"
        elif effort_raw in {"auto"}:
            effort = "medium"
        else:
            effort = "medium"

        def wrap_newapi_params(params: dict) -> dict:
            if not params or pt != "newapi":
                return params
            if "extra_body" in params:
                return params
            # Keep native OpenAI reasoning fields at top-level
            if set(params.keys()) <= {"reasoning_effort", "reasoning", "reasoningEffort"}:
                return params
            return {"extra_body": params}

        # Effort targets. Anthropic counts thinking against the output limit.
        budget_map = {"low": 1024, "medium": 4096, "high": 8192}
        budget = budget_map.get(effort, 4096)

        # Provider-specific handling first
        if pt == "openai-response":
            return wrap_newapi_params({
                "reasoning": {"effort": effort, "summary": "detailed"},
            })

        if pt in ("openrouter",):
            return wrap_newapi_params({"reasoning": {"effort": effort}})

        if pt in ("gemini", "google"):
            return wrap_newapi_params({
                "generationConfig": {
                    "thinkingConfig": {
                        "includeThoughts": True,
                        "thinkingBudget": budget,
                    }
                }
            })

        if pt == "anthropic":
            # Reserve part of the requested total for the answer, keeping the SDK minimum.
            if max_tokens <= 1024:
                raise ModelSettingsError("Anthropic 思考模式需要超过 1024 tokens 的可用输出，请检查上下文或关闭思考。")
            budget = min(budget, max(1024, max_tokens * 3 // 4))
            return wrap_newapi_params({
                "thinking": {"type": "enabled", "budget_tokens": budget},
            })

        # Model-specific detection (these may use OpenAI-compatible APIs)
        if "deepseek" in model_lower:
            return wrap_newapi_params({"thinking": {"type": "enabled"}})
        if "qwen" in model_lower:
            return wrap_newapi_params({"enable_thinking": True, "thinking_budget": budget})
        if "doubao" in model_lower:
            return wrap_newapi_params({"reasoningEffort": effort})

        if pt in ("openai", "openai-chat", "openai-compatible", "newapi"):
            if _OPENAI_REASONING_MODEL.match(model_lower):
                return {"reasoning_effort": effort}
            # Gemini OpenAI-compatible endpoints (Gemini 3 thinking models)
            if "gemini" in model_lower:
                if "gemini-3" in model_lower:
                    return wrap_newapi_params({"reasoning_effort": effort})
                return wrap_newapi_params({
                    "extra_body": {
                        "google": {
                            "thinking_config": {
                                "thinking_budget": budget,
                                "include_thoughts": True,
                            }
                        }
                    }
                })
            return {}

        return {}

    async def _stream_multimodal(
        self,
        system_prompt: Optional[str],
        user_prompt: str,
        model_id: Optional[str],
        provider_type: str,
        api_host: Optional[str],
        api_key: str,
        image_urls: list[dict],
    ) -> AsyncGenerator[dict, None]:
        """流式生成多模态消息（绕过 SDK，用 httpx 复刻 Cherry Studio 的 HTTP 请求）

        fallback 链：
        1. openai-response → Responses API (POST /v1/responses)  — raw httpx
        2. 其他 / 回退     → Chat Completions (POST /v1/chat/completions) — raw httpx
        3. 全部失败        → 纯文本回退
        """
        import httpx
        import json as _json
        from src.services.llm_adapters import format_provider_url

        prefer_responses = _should_use_responses_api(provider_type, api_host)

        # 构建 base URL（与 Cherry Studio 保持一致）
        base_url = format_provider_url(provider_type, api_host) if api_host else api_host
        if base_url and not base_url.rstrip("/").endswith("/v1"):
            base_url = base_url.rstrip("/") + "/v1"
        if base_url and not base_url.startswith(("http://", "https://")):
            base_url = f"https://{base_url}"

        # Cherry Studio 风格 headers
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key or 'sk-placeholder'}",
            "HTTP-Referer": "https://cherry-ai.com",
            "X-Title": "Cherry Studio",
        }

        logger.info(
            f"[PDF Chat] 多模态流式生成(httpx): prefer_responses={prefer_responses}, "
            f"system={'yes' if system_prompt else 'no'}, "
            f"text_len={len(user_prompt)}, images={len(image_urls)}, "
            f"base_url={base_url}, model={model_id}"
        )

        # === 尝试 1: Responses API (Cherry Studio 的 OpenAIResponseAPIClient 格式) ===
        if prefer_responses:
            try:
                url = f"{base_url}/responses"
                input_messages = []
                if system_prompt:
                    input_messages.append({
                        "role": "developer",
                        "content": [{"type": "input_text", "text": system_prompt}]
                    })
                content_parts = [{"type": "input_text", "text": user_prompt}]
                for img in image_urls:
                    content_parts.append({
                        "type": "input_image",
                        "detail": "auto",
                        "image_url": img["url"],
                    })
                input_messages.append({"role": "user", "content": content_parts})

                body = {
                    "model": model_id,
                    "input": input_messages,
                    "stream": True,
                }

                logger.info(f"[PDF Chat] httpx POST {url} (Responses API)")

                async with httpx.AsyncClient(timeout=120.0) as client:
                    async with client.stream(
                        "POST", url, headers=headers,
                        content=_json.dumps(body, ensure_ascii=False).encode("utf-8"),
                    ) as resp:
                        if resp.status_code != 200:
                            error_body = await resp.aread()
                            raise Exception(
                                f"Responses API {resp.status_code}: {error_body.decode('utf-8', errors='replace')[:300]}"
                            )

                        has_content = False
                        async for line in resp.aiter_lines():
                            if not line or not line.startswith("data: "):
                                continue
                            data_str = line[6:]
                            if data_str.strip() == "[DONE]":
                                break
                            try:
                                event = _json.loads(data_str)
                            except _json.JSONDecodeError:
                                continue
                            # Responses API: response.output_text.delta
                            evt_type = event.get("type", "")
                            if evt_type == "response.output_text.delta":
                                delta = event.get("delta", "")
                                if delta:
                                    has_content = True
                                    yield {"type": "chunk", "content": delta}
                            # 也处理 response.completed
                            elif evt_type == "response.completed":
                                break

                        if has_content:
                            return
                        logger.warning("[PDF Chat] Responses API 返回空内容，回退到 Chat Completions")

            except Exception as e:
                logger.warning(f"[PDF Chat] Responses API 失败 ({e})，回退到 Chat Completions")

        # === 尝试 2: Chat Completions API (Cherry Studio 的 OpenAIApiClient 格式) ===
        try:
            url = f"{base_url}/chat/completions"
            sdk_messages = []
            if system_prompt:
                sdk_messages.append({"role": "system", "content": system_prompt})
            content_parts = [{"type": "text", "text": user_prompt}]
            for img in image_urls:
                content_parts.append({
                    "type": "image_url",
                    "image_url": {"url": img["url"]}
                })
            sdk_messages.append({"role": "user", "content": content_parts})

            body = {
                "model": model_id,
                "messages": sdk_messages,
                "stream": True,
                "max_tokens": 4096,
            }

            logger.info(f"[PDF Chat] httpx POST {url} (Chat Completions)")

            async with httpx.AsyncClient(timeout=120.0) as client:
                async with client.stream(
                    "POST", url, headers=headers,
                    content=_json.dumps(body, ensure_ascii=False).encode("utf-8"),
                ) as resp:
                    if resp.status_code != 200:
                        error_body = await resp.aread()
                        raise Exception(
                            f"Chat Completions {resp.status_code}: {error_body.decode('utf-8', errors='replace')[:300]}"
                        )

                    async for line in resp.aiter_lines():
                        if not line or not line.startswith("data: "):
                            continue
                        data_str = line[6:]
                        if data_str.strip() == "[DONE]":
                            break
                        try:
                            chunk = _json.loads(data_str)
                        except _json.JSONDecodeError:
                            continue
                        choices = chunk.get("choices", [])
                        if choices:
                            delta = choices[0].get("delta", {})
                            content = delta.get("content")
                            if content:
                                yield {"type": "chunk", "content": content}

            return
        except Exception as e:
            error_msg = str(e)
            logger.error(f"[PDF Chat] Chat Completions 多模态也失败: {error_msg}", exc_info=True)

            # 告知用户图片处理失败，回退到纯文本
            yield {"type": "chunk", "content": f"\n\n[图片处理失败: {error_msg[:200]}，回退到纯文本模式]\n\n"}
            try:
                full_prompt = (system_prompt + "\n\n" if system_prompt else "") + user_prompt
                async for chunk in self._generate_response(
                    full_prompt, None, model_id, provider_type, api_host, api_key,
                ):
                    yield {"type": "chunk", "content": chunk}
            except Exception as fallback_err:
                logger.error(f"[PDF Chat] 多模态回退也失败: {fallback_err}")
                yield {"type": "chunk", "content": f"\n[LLM 调用失败: {str(fallback_err)[:100]}]"}

    async def _stream_with_thinking(
        self,
        prompt: str,
        model_id: Optional[str],
        provider_type: str,
        api_host: Optional[str],
        api_key: str,
        system_prompt: Optional[str],
        user_prompt: Optional[str],
        reasoning_effort: str,
        image_urls: Optional[list[dict]] = None,
    ) -> AsyncGenerator[dict, None]:
        """流式生成（支持 thinking 事件）

        对齐 Cherry Studio 实现：
        1. Responses API (httpx) — reasoning.effort + reasoning.summary
        2. Chat Completions (httpx) — reasoning_effort 顶层参数
        3. 全部失败 → _generate_response 纯文本回退
        """
        import httpx
        import json as _json
        from src.services.llm_adapters import format_provider_url

        use_responses = _should_use_responses_api(provider_type, api_host)

        # 格式化 URL
        base_url = format_provider_url(provider_type, api_host) if api_host else api_host
        if base_url and not base_url.rstrip("/").endswith("/v1"):
            base_url = base_url.rstrip("/") + "/v1"
        if base_url and not base_url.startswith(("http://", "https://")):
            base_url = f"https://{base_url}"

        user_text = user_prompt or prompt

        # Normalize effort (very_high/xhigh → high)
        effort = reasoning_effort.lower() if reasoning_effort else "medium"
        if effort in ("very_high", "xhigh"):
            effort = "high"
        elif effort not in ("low", "medium", "high"):
            effort = "medium"

        # Cherry Studio headers
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key or 'sk-placeholder'}",
            "HTTP-Referer": "https://cherry-ai.com",
            "X-Title": "Cherry Studio",
        }

        api_name = "Responses" if use_responses else "Chat Completions"
        logger.info(
            f"[PDF Chat] _stream_with_thinking ({api_name}): model={model_id}, "
            f"images={len(image_urls) if image_urls else 0}, reasoning={effort}, "
            f"base_url={base_url}"
        )

        thinking_started = False

        # === 尝试 1: Responses API (Cherry Studio 的 OpenAIResponseAPIClient 格式) ===
        if use_responses:
            try:
                input_messages = []
                if system_prompt:
                    input_messages.append({
                        "role": "developer",
                        "content": [{"type": "input_text", "text": system_prompt}]
                    })
                if image_urls:
                    content_parts = [{"type": "input_text", "text": user_text}]
                    for img in image_urls:
                        content_parts.append({
                            "type": "input_image",
                            "detail": "auto",
                            "image_url": img["url"],
                        })
                    input_messages.append({"role": "user", "content": content_parts})
                else:
                    input_messages.append({"role": "user", "content": user_text})

                # Cherry Studio 格式：reasoning.effort + reasoning.summary
                body: dict = {
                    "model": model_id,
                    "input": input_messages,
                    "stream": True,
                    "max_output_tokens": 4096,
                    "reasoning": {
                        "effort": effort,
                        "summary": "detailed",
                    },
                }

                url = f"{base_url}/responses"
                logger.info(f"[PDF Chat] httpx POST {url} (Responses + thinking, effort={effort})")

                has_content = False
                async with httpx.AsyncClient(timeout=180.0) as hc:
                    async with hc.stream(
                        "POST", url, headers=headers,
                        content=_json.dumps(body, ensure_ascii=False).encode("utf-8"),
                    ) as resp:
                        if resp.status_code != 200:
                            error_body = await resp.aread()
                            raise Exception(
                                f"Responses API {resp.status_code}: "
                                f"{error_body.decode('utf-8', errors='replace')[:300]}"
                            )
                        async for line in resp.aiter_lines():
                            if not line or not line.startswith("data: "):
                                continue
                            data_str = line[6:]
                            if data_str.strip() == "[DONE]":
                                break
                            try:
                                event = _json.loads(data_str)
                            except _json.JSONDecodeError:
                                continue
                            evt_type = event.get("type", "")

                            # === 推理输出项开始（所有代理都会发送） ===
                            if evt_type == "response.output_item.added":
                                item = event.get("item", {})
                                if item.get("type") == "reasoning" and not thinking_started:
                                    thinking_started = True
                                    yield {"type": "thinking_start"}

                            # === 推理输出项完成 — 提取批量 summary 文本（Cherry Studio 模式） ===
                            elif evt_type == "response.output_item.done":
                                item = event.get("item", {})
                                if item.get("type") == "reasoning":
                                    # Cherry Studio: 不在 output_item.done 关闭思考
                                    # 提取 item.summary 中的批量文本作为回退
                                    summary_list = item.get("summary", [])
                                    if summary_list:
                                        for s in summary_list:
                                            if s.get("type") == "summary_text" and s.get("text"):
                                                if not thinking_started:
                                                    thinking_started = True
                                                    yield {"type": "thinking_start"}
                                                yield {"type": "thinking_delta", "content": s["text"]}
                                                has_content = True

                            # Reasoning summary part separator (Cherry Studio alignment)
                            elif evt_type == "response.reasoning_summary_part.added":
                                if thinking_started:
                                    yield {"type": "thinking_delta", "content": "\n\n"}

                            # Reasoning text (thinking content — 部分代理支持)
                            elif evt_type in (
                                "response.reasoning_text.delta",
                                "response.reasoning_summary_text.delta",
                            ):
                                if not thinking_started:
                                    thinking_started = True
                                    yield {"type": "thinking_start"}
                                yield {"type": "thinking_delta", "content": event.get("delta", "")}
                                has_content = True

                            # Normal text output
                            elif evt_type == "response.output_text.delta":
                                # 安全检查：如果因为某种原因思考还没关闭，在此关闭
                                if thinking_started:
                                    yield {"type": "thinking_complete"}
                                    thinking_started = False
                                delta = event.get("delta", "")
                                if delta:
                                    has_content = True
                                    yield {"type": "chunk", "content": delta}

                            elif evt_type == "response.completed":
                                break

                if has_content:
                    if thinking_started:
                        yield {"type": "thinking_complete"}
                    return
                logger.warning("[PDF Chat] Responses API thinking 返回空内容，回退到 Chat Completions")

            except Exception as e:
                logger.warning(f"[PDF Chat] Responses API thinking 失败 ({e})，回退到 Chat Completions")

        # === 尝试 2: Chat Completions (httpx) — reasoning_effort 顶层参数 ===
        try:
            sdk_messages = []
            if system_prompt:
                sdk_messages.append({"role": "system", "content": system_prompt})
            if image_urls:
                content_parts = [{"type": "text", "text": user_text}]
                for img in image_urls:
                    content_parts.append({
                        "type": "image_url",
                        "image_url": {"url": img["url"]}
                    })
                sdk_messages.append({"role": "user", "content": content_parts})
            else:
                sdk_messages.append({"role": "user", "content": user_text})

            # Chat Completions 的推理参数直接发送给网关。
            body = {
                "model": model_id,
                "messages": sdk_messages,
                "stream": True,
                "max_tokens": 4096,
            }
            body.update(_build_chat_completions_reasoning_params(provider_type, model_id, effort))

            url = f"{base_url}/chat/completions"
            logger.info(f"[PDF Chat] httpx POST {url} (Chat Completions + thinking, effort={effort})")

            thinking_started = False

            async with httpx.AsyncClient(timeout=180.0) as hc:
                async with hc.stream(
                    "POST", url, headers=headers,
                    content=_json.dumps(body, ensure_ascii=False).encode("utf-8"),
                ) as resp:
                    if resp.status_code != 200:
                        error_body = await resp.aread()
                        raise Exception(
                            f"Chat Completions {resp.status_code}: "
                            f"{error_body.decode('utf-8', errors='replace')[:300]}"
                        )
                    async for line in resp.aiter_lines():
                        if not line or not line.startswith("data: "):
                            continue
                        data_str = line[6:]
                        if data_str.strip() == "[DONE]":
                            break
                        try:
                            chunk = _json.loads(data_str)
                        except _json.JSONDecodeError:
                            continue
                        choices = chunk.get("choices", [])
                        if not choices:
                            continue
                        delta = choices[0].get("delta", {})

                        # Thinking/reasoning content
                        thinking_content = delta.get("reasoning_content") or delta.get("reasoning") or ""
                        if thinking_content:
                            if not thinking_started:
                                thinking_started = True
                                yield {"type": "thinking_start"}
                            yield {"type": "thinking_delta", "content": thinking_content}

                        # Text content
                        content = delta.get("content")
                        if content:
                            if thinking_started:
                                yield {"type": "thinking_complete"}
                                thinking_started = False
                            yield {"type": "chunk", "content": content}

            if thinking_started:
                yield {"type": "thinking_complete"}
            return

        except Exception as e:
            error_msg = str(e)
            logger.error(f"[PDF Chat] Chat Completions thinking 也失败: {error_msg}", exc_info=True)

            # === 尝试 3: 回退到纯文本流式（无 reasoning）===
            yield {"type": "chunk", "content": f"\n\n[思考模式失败: {error_msg[:150]}，回退到普通模式]\n\n"}
            async for chunk in self._generate_response(
                prompt, None, model_id, provider_type, api_host, api_key,
                image_urls=image_urls,
                system_prompt=system_prompt,
                user_prompt=user_prompt or prompt,
            ):
                yield {"type": "chunk", "content": chunk}

    def _convert_claude_tools_to_adapter(self, claude_tools: list[dict]) -> list:
        """将 Claude API 格式的工具定义转换为适配器的 ToolDefinition 格式

        Claude API 格式:
        {
            "name": "tool_name",
            "description": "Tool description",
            "input_schema": {
                "type": "object",
                "properties": {...},
                "required": [...]
            }
        }

        ToolDefinition 格式:
        ToolDefinition(
            name="tool_name",
            description="Tool description",
            parameters={...}  # JSON Schema
        )
        """
        from src.services.llm_adapters import ToolDefinition

        tools = []
        for ct in claude_tools:
            tools.append(ToolDefinition(
                name=ct.get("name", ""),
                description=ct.get("description", ""),
                parameters=ct.get("input_schema", {}),
            ))
        return tools

    @staticmethod
    def _recover_malformed_tool_calls(
        raw_text: str,
        mcp_tools: list[dict],
    ) -> list[tuple[str, dict]]:
        """从损坏的 XML 输出中恢复结构完整的工具调用

        部分模型/代理会损坏 <tool_use> 开标签（实测 grok 经 newapi 代理流出
        "montool_use>"），严格提取器全程不命中导致联网搜索静默失效。
        此处按内层 <name>/<arguments> 结构恢复调用：
        - 仅接受本轮已注入的工具名（防幻觉工具名）
        - 跳过 mcp__ 前缀的 Hub 工具（避开审批流，兜底只服务内置工具）
        - 每轮最多恢复 5 个
        """
        allowed = {t.get("name") for t in mcp_tools}
        calls: list[tuple[str, dict]] = []
        pattern = re.compile(
            r"<name>\s*([A-Za-z0-9_\-]+)\s*</name>\s*<arguments>\s*(\{.*?\})\s*</arguments>",
            re.S,
        )
        for name, args_json in pattern.findall(raw_text)[:5]:
            if name not in allowed or name.startswith("mcp__"):
                continue
            try:
                arguments = json.loads(args_json)
            except json.JSONDecodeError:
                continue
            if not isinstance(arguments, dict):
                continue
            calls.append((name, arguments))
        return calls

    async def _generate_response_with_prompt_tool_use(
        self,
        prompt: str,
        provider_id: Optional[str],
        model_id: str,
        provider_type: str,
        api_host: Optional[str],
        api_key: Optional[str],
        mcp_tools: list[dict],
        mcp_mode: Optional[str] = None,
        max_tool_rounds: int = 5,
        kb_tool_ids: Optional[list[str]] = None,
        image_urls: Optional[list[dict]] = None,
        reasoning_effort: Optional[str] = None,
        control: Optional[RoundControl] = None,
        generation: Optional[GenerationOptions] = None,
    ) -> AsyncGenerator[dict, None]:
        """使用 Prompt Tool Use (XML格式) 生成带工具调用的响应

        用于不支持原生工具调用的模型的回退方案。

        Args:
            prompt: 用户问题
            provider_id: Provider ID
            model_id: 模型ID
            provider_type: Provider类型
            api_host: API Host URL
            api_key: API Key
            mcp_tools: Claude API 格式的工具定义列表
            max_tool_rounds: 最大工具调用轮数

        Yields:
            事件字典：
            - {"type": "chunk", "content": "..."}
            - {"type": "tool_call", "tool": "...", "args": {...}}
            - {"type": "tool_result", "tool": "...", "result": "..."}
        """
        from src.services.mcp.prompt_tool_use import (
            format_tools_prompt,
            format_tool_result,
            format_tool_error,
            StreamingTagExtractor,
        )
        from src.services.mcp.manager import get_mcp_manager
        from src.services.mcp.pipeline import ToolExecutionPipeline

        logger.info(f"[PDF Chat] 使用 Prompt Tool Use 模式: tools_count={len(mcp_tools)}")

        # 生成工具提示（对齐 Cherry Studio）
        tools_prompt = format_tools_prompt(mcp_tools, user_system_prompt=prompt, mcp_mode=mcp_mode)

        # 构建增强的 prompt（系统提示 + 用户指令）
        enhanced_prompt = tools_prompt or prompt

        # 当有图片时，生成不含用户问题的工具系统提示（用于 system/user 消息分离）
        tools_system_only = None
        if image_urls:
            tools_system_only = format_tools_prompt(mcp_tools, user_system_prompt="", mcp_mode=mcp_mode)

        mcp_manager = get_mcp_manager()

        # Create unified pipeline for tool execution (Cherry alignment)
        hub_server = mcp_manager.get_hub_server() if hasattr(mcp_manager, 'get_hub_server') else None
        pipeline = ToolExecutionPipeline(
            mcp_manager=mcp_manager,
            hub_server=hub_server,
            max_depth=max_tool_rounds,
            kb_tool_ids=kb_tool_ids or [],
            allowed_tools={tool["name"] for tool in mcp_tools},
        )

        # 设置 Hub 审批回调（用于 Auto 模式下的工具审批）
        hub_approval_queue: asyncio.Queue = asyncio.Queue()
        if hub_server:
            def on_hub_approval_needed(request_id: str, server_name: str, tool_name: str, args: dict):
                """Hub 工具需要审批时的回调"""
                logger.info(f"[PDF Chat] Hub approval needed (XML): {server_name}/{tool_name} (request_id={request_id})")
                hub_approval_queue.put_nowait({
                    "type": "pending_approval",
                    "tool": f"mcp__{server_name}__{tool_name}",
                    "call_id": f"hub_{request_id[:16]}",
                    "request_id": request_id,
                    "args": args,
                })
            hub_server.set_approval_callback(on_hub_approval_needed, timeout=60)

        nudged = False  # "只宣告不调用"纠正指令只补发一次
        for round_num in range(max_tool_rounds):
            # 轮次边界的控制点：阶段推进 / 插话 / 暂停 / 终止（control=None 时无行为）
            if control is not None:
                directive = await control.before_round(round_num)
                if directive.abort:
                    if directive.reason:
                        yield {"type": "notice", "content": directive.reason}
                    break
                if directive.inject:
                    enhanced_prompt = enhanced_prompt + _NL2 + directive.inject

            if not pipeline.check_depth():
                logger.warning(f"[PDF Chat] Tool recursion depth limit reached: {pipeline.current_depth}/{pipeline.max_depth}")
                break
            pipeline.increment_depth()
            logger.info(f"[PDF Chat] Prompt Tool Use 轮次 {round_num + 1}/{max_tool_rounds}")

            # 创建流式提取器 (suppress_after_tool=True by default - Cherry alignment)
            extractor = StreamingTagExtractor()
            round_text = ""
            raw_round_text = ""  # 本轮原始输出（宽松兜底解析用）
            had_tool_calls = False
            text_already_streamed = False  # 防止最终轮文本重复输出

            # 生成响应（仅第一轮附带图片，避免重复传输）
            round_image_urls = image_urls if round_num == 0 else None
            # 当有图片时，分离 system/user 消息（参考 Cherry Studio）
            round_system = tools_system_only if round_image_urls else None
            round_user = prompt if round_image_urls else None

            # 思考强度透传：XML 工具模式同样支持 thinking（此前被静默丢弃）
            use_thinking = bool(
                reasoning_effort and reasoning_effort != 'off'
                and provider_type and (api_key or (provider_type or '').lower() == 'ollama')
            )

            async def _round_stream():
                if generation and provider_type:
                    async for ev in self._assistant_response(
                        enhanced_prompt, provider_type, api_host, api_key, model_id, generation,
                        round_system, round_user, reasoning_effort, round_image_urls,
                    ):
                        yield ev
                elif use_thinking:
                    async for ev in self._stream_with_thinking(
                        enhanced_prompt, model_id, provider_type, api_host, api_key,
                        round_system, round_user, reasoning_effort,
                        image_urls=round_image_urls,
                    ):
                        yield ev
                else:
                    async for text in self._generate_response(
                        enhanced_prompt, provider_id, model_id, provider_type, api_host, api_key,
                        image_urls=round_image_urls,
                        system_prompt=round_system,
                        user_prompt=round_user,
                    ):
                        yield {"type": "chunk", "content": text}

            async for stream_ev in _round_stream():
                ev_type = stream_ev.get("type")
                if ev_type in ("thinking_start", "thinking_delta", "thinking_complete"):
                    # 思考事件直接透传（前端渲染思考块），不进入工具标签提取
                    yield stream_ev
                    continue
                if ev_type != "chunk":
                    continue
                chunk = stream_ev.get("content", "")
                if not chunk:
                    continue
                raw_round_text += chunk
                extractor.feed(chunk)

                # 输出非工具调用的文本
                # 当 suppress_after_tool=True 时，工具调用后的文本会被自动抑制
                clean_text = extractor.get_clean_text()
                if clean_text:
                    # Stream pre-tool text immediately for better UX
                    if not had_tool_calls and (not generation or generation.stream):
                        yield {"type": "chunk", "content": clean_text}
                        text_already_streamed = True
                    round_text += clean_text

                # 检查并处理完成的工具调用
                for call in extractor.get_completed_calls():
                    # Generate call_id for XML tool calls
                    call_id = f"call_{uuid.uuid4().hex[:16]}"
                    logger.info(f"[PDF Chat] 检测到 XML 工具调用: {call.name} (call_id={call_id})")
                    had_tool_calls = True

                    yield {
                        "type": "tool_call",
                        "tool": call.name,
                        "args": call.arguments,
                        "call_id": call_id,
                    }

                    # 使用统一 Pipeline 执行工具（带 Hub 审批事件轮询）
                    is_hub_tool = call.name in ("search", "exec")
                    if is_hub_tool and hub_server:
                        # Hub 工具需要轮询审批队列
                        exec_task = asyncio.create_task(
                            pipeline.execute_tool(call.name, call.arguments, call_id)
                        )
                        while not exec_task.done():
                            # 检查队列中的审批事件
                            try:
                                approval_event = hub_approval_queue.get_nowait()
                                logger.info(f"[PDF Chat] Yielding Hub approval event (XML): {approval_event}")
                                yield approval_event
                            except asyncio.QueueEmpty:
                                pass
                            # 短暂等待让任务继续执行
                            await asyncio.sleep(0.1)
                        result = await exec_task
                    else:
                        result = await pipeline.execute_tool(call.name, call.arguments, call_id)

                    # 检查是否需要审批（Manual 模式的工具）
                    if result.pending_approval and result.approval_request_id:
                        logger.info(f"[PDF Chat] XML 工具需要审批: {call.name} (request_id={result.approval_request_id})")

                        # 发送审批请求事件到前端
                        yield {
                            "type": "pending_approval",
                            "tool": call.name,
                            "call_id": call_id,
                            "request_id": result.approval_request_id,
                            "args": call.arguments,
                            # 权限键（内置工具可能带 :network 后缀）。前端
                            # 「始终允许」要写回的是这一对，而不是 tool 名。
                            "server_name": result.approval_server,
                            "permission_tool": result.approval_tool,
                        }

                        # 等待审批结果
                        from src.services.mcp.permissions import get_permission_manager
                        permission_manager = get_permission_manager()
                        approved = await permission_manager.wait_for_approval(
                            result.approval_request_id, timeout=60
                        )

                        if approved:
                            logger.info(f"[PDF Chat] XML 工具已批准，继续执行: {call.name}")
                            # 执行已批准的工具
                            result = await pipeline.execute_approved_tool(call.name, call.arguments, call_id)
                            result_str = result.result
                        else:
                            # 审批被拒绝或超时
                            logger.info(f"[PDF Chat] XML 工具审批被拒绝或超时: {call.name}")
                            result_str = f"Tool {call.name} was rejected or approval timed out"
                            result = type(result)(
                                call_id=call_id,
                                tool_name=call.name,
                                result=result_str,
                                is_error=True,
                            )
                    else:
                        result_str = result.result

                    if result.is_error:
                        tool_result_xml = format_tool_error(call.name, result.result)
                    else:
                        tool_result_xml = format_tool_result(call.name, result.result)

                    tool_result_event = {
                        "type": "tool_result",
                        "tool": call.name,
                        "result": pipeline.truncate_result(result.result),
                        "call_id": call_id,
                        "is_error": result.is_error,
                    }
                    logger.info(f"[PDF Chat] Yielding XML tool_result event: call_id={call_id}, tool={call.name}")
                    yield tool_result_event

                    blocked_notice = _blocked_domain_notice(result.result)
                    if blocked_notice:
                        yield {"type": "notice", "content": blocked_notice}

                    # 将工具结果注入到下一轮的 prompt
                    enhanced_prompt = f"{enhanced_prompt}\n\n{tool_result_xml}\n\n{_tool_result_suffix(control)}"

            # Flush 剩余文本
            remaining = extractor.flush()
            if remaining:
                round_text += remaining

            # 解析失败的工具调用要如实告诉模型 —— 否则它以为自己已经提交过，
            # 那条结论就凭空消失了（真实跑测里一次丢掉 5 条 record_finding）
            broken = extractor.get_failed_tags()
            if broken:
                names = []
                for tag in broken:
                    m = re.search(r"<name>\s*(.*?)\s*</name>", tag, re.S | re.I)
                    names.append(m.group(1) if m else "未知工具")
                logger.warning(f"[PDF Chat] {len(broken)} 个工具调用解析失败，回报给模型: {names}")
                had_tool_calls = True
                notice = (
                    f"以下工具调用格式有误，没有被执行：{', '.join(names)}。"
                    "请重新发出，注意 <arguments> 里必须是**单个合法 JSON 对象**，"
                    "字符串内的换行写成 \\n、引号写成 \\\"，并且要有 </arguments></tool_use> 闭合标签。"
                )
                yield {"type": "notice", "content": notice}
                enhanced_prompt = f"{enhanced_prompt}\n\n<tool_error>{notice}</tool_error>"

            # 宽松兜底：严格提取器一无所获，但原始输出里存在结构完整的
            # <name>/<arguments> 对时（部分模型/代理会损坏 <tool_use> 开标签，
            # 例如流出 "montool_use>"），按内层结构恢复工具调用
            if not had_tool_calls:
                for name, arguments in self._recover_malformed_tool_calls(raw_round_text, mcp_tools):
                    call_id = f"call_{uuid.uuid4().hex[:16]}"
                    logger.info(f"[PDF Chat] 宽松解析恢复 XML 工具调用: {name} (call_id={call_id})")
                    had_tool_calls = True

                    yield {
                        "type": "tool_call",
                        "tool": name,
                        "args": arguments,
                        "call_id": call_id,
                    }

                    result = await pipeline.execute_tool(name, arguments, call_id)
                    if result.is_error:
                        tool_result_xml = format_tool_error(name, result.result)
                    else:
                        tool_result_xml = format_tool_result(name, result.result)

                    yield {
                        "type": "tool_result",
                        "tool": name,
                        "result": pipeline.truncate_result(result.result),
                        "call_id": call_id,
                        "is_error": result.is_error,
                    }

                    blocked_notice = _blocked_domain_notice(result.result)
                    if blocked_notice:
                        yield {"type": "notice", "content": blocked_notice}

                    enhanced_prompt = f"{enhanced_prompt}\n\n{tool_result_xml}\n\n{_tool_result_suffix(control)}"

            # 如果本轮没有工具调用，直接返回文本
            if not had_tool_calls:
                # 只宣告要调用工具却没给出 <tool_use>：补一次纠正指令重试，
                # 否则这半句话会被当成最终回答（用户视角=断流）。
                # 宣告文本已经流式发给前端，保留它作为"过程说明"，续写真正的回答。
                if (
                    not nudged
                    and round_num + 1 < max_tool_rounds
                    and _looks_like_tool_announcement(round_text)
                ):
                    nudged = True
                    logger.warning(
                        f"[PDF Chat] 模型仅宣告工具调用未给出 <tool_use>，补发纠正指令重试: {round_text[:50]!r}"
                    )
                    enhanced_prompt = (
                        f"{enhanced_prompt}\n\n{round_text}\n\n{_TOOL_NUDGE_PROMPT}"
                    )
                    if text_already_streamed:
                        # 宣告文本已经流到前端，续写前留出空行
                        yield {"type": "chunk", "content": "\n\n"}
                    continue

                # 只在文本尚未流式输出时才在这里输出（防止重复）
                if round_text and not text_already_streamed:
                    # Apply fallback cleanup (should rarely trigger with suppress_after_tool)
                    cleaned_text = self._strip_tool_result_leaks(round_text, pipeline.results_history)
                    if cleaned_text != round_text:
                        logger.warning(f"[PDF Chat] _strip_tool_result_leaks removed content (fallback cleanup triggered)")
                    if cleaned_text:
                        yield {"type": "chunk", "content": cleaned_text}
                elif remaining and text_already_streamed:
                    # 只输出 flush 出来的剩余文本（主体文本已流式输出）
                    cleaned_remaining = self._strip_tool_result_leaks(remaining, pipeline.results_history)
                    if cleaned_remaining:
                        yield {"type": "chunk", "content": cleaned_remaining}

                # 空转轮的控制点：harness 可据此把模型叫回去继续干活
                if control is not None and round_num + 1 < max_tool_rounds:
                    idle = await control.on_idle_round(round_num, round_text)
                    if idle.inject:
                        enhanced_prompt = enhanced_prompt + _NL2 + round_text + _NL2 + idle.inject
                        yield {"type": "chunk", "content": "\n\n"}
                        continue
                break

        logger.info(f"[PDF Chat] Prompt Tool Use 完成")
