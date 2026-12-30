"""Assistant Chat Service - 助手聊天服务

基于 ChatGenerationMixin 的助手对话生成：
- 配置解析：Topic → Assistant（get_resolved_config）
- 模型解析走后端：assistant.modelProviderId/modelId → llm_providers 表取 type/host/key，
  未配置时回退到全局 active model（前端无需内联传 key）
- 历史上下文：get_topic_context_messages（支持 __CONTEXT_CLEAR__ 标记）
- 记忆注入 / 联网搜索 / 知识库 / MCP 工具注入
- 流式落库：user 消息先存，assistant 空占位 + 2 秒节流增量更新 + 完成时 blocks 定稿
- 话题自动命名（首轮完成后）与记忆自动抽取（后台任务）
- per-topic 取消
"""

import asyncio
import logging
import time
import uuid
from datetime import datetime, timedelta
from typing import AsyncGenerator, Optional

from src.models.assistant import generate_topic_message_id
from src.services.chat_generation import ChatGenerationMixin, GenerationOptions
from src.services.database import get_database
from src.services.llm import get_llm_service

logger = logging.getLogger(__name__)

# 话题默认名（自动命名只在名称仍为默认时触发）
DEFAULT_TOPIC_NAMES = {'New Conversation', '新对话', '新话题', 'New Topic'}

# 压缩摘要边界标记（消息格式：__COMPACT__\n<摘要正文>）
COMPACT_MARK = '__COMPACT__'

# 压缩时读取的最大轮数（远大于常规 contextCount，覆盖边界后的全部历史）
COMPACT_CONTEXT_LIMIT = 500

# per-topic 取消标记（topic_id → True 表示请求停止）
_cancel_flags: dict[str, bool] = {}


def request_cancel(topic_id: str) -> bool:
    """请求停止某话题正在进行的生成，返回是否存在进行中的生成"""
    if topic_id in _cancel_flags:
        _cancel_flags[topic_id] = True
        return True
    return False


# ==================== 可重连的生成运行（断线/切页/刷新不断流） ====================

# 完成后的运行保留时长：期间刷新页面仍可拉到完整事件流补齐尾部
_RUN_RETENTION_SEC = 600


class TopicRun:
    """一次话题生成的后台运行。

    生成在 asyncio 后台任务里跑，事件先落到 events 缓冲；HTTP 连接只是缓冲的
    订阅者。因此关闭页面/切路由/刷新都不会中断生成，重连时按 index 续读即可。
    """

    def __init__(self, topic_id: str, run_id: str):
        self.topic_id = topic_id
        self.run_id = run_id
        self.events: list[dict] = []
        self.done = False
        self.assistant_msg_id: Optional[str] = None
        self.finished_at: Optional[float] = None
        self._updated = asyncio.Event()
        self.task: Optional[asyncio.Task] = None

    async def _pump(self, gen: AsyncGenerator[dict, None]):
        try:
            async for ev in gen:
                if ev.get("type") == "message_start":
                    self.assistant_msg_id = ev.get("message_id")
                self.events.append(ev)
                self._updated.set()
        except Exception as e:  # 生成器自身异常兜底，保证订阅者能收尾
            logger.error(f"[Assistant Chat] 后台生成异常 topic={self.topic_id}: {e}", exc_info=True)
            self.events.append({"type": "error", "content": f"生成失败: {e}"})
        finally:
            self.done = True
            self.finished_at = time.monotonic()
            self._updated.set()

    async def follow(self, from_index: int = 0) -> AsyncGenerator[tuple[int, dict], None]:
        """从 from_index 开始订阅事件；运行结束且事件读完后正常返回。"""
        i = max(0, from_index)
        while True:
            if i < len(self.events):
                yield i, self.events[i]
                i += 1
                continue
            if self.done:
                return
            self._updated.clear()
            if i < len(self.events) or self.done:
                continue
            try:
                await asyncio.wait_for(self._updated.wait(), timeout=15)
            except asyncio.TimeoutError:
                # 心跳：避免代理/浏览器在长工具调用期间掐断空闲连接
                yield -1, {"type": "ping"}


# topic_id → 最近一次运行（进行中或刚结束）
_runs: dict[str, TopicRun] = {}


def _gc_runs():
    now = time.monotonic()
    for tid, run in list(_runs.items()):
        if run.done and run.finished_at and now - run.finished_at > _RUN_RETENTION_SEC:
            _runs.pop(tid, None)


def get_active_run(topic_id: str) -> Optional[TopicRun]:
    """取该话题当前运行（含刚结束仍在保留期内的）"""
    _gc_runs()
    return _runs.get(topic_id)


def start_run(topic_id: str, message: str, overrides: Optional[dict] = None) -> TopicRun:
    """启动一次后台生成；若该话题已有未完成运行，直接复用（避免重复生成）"""
    _gc_runs()
    existing = _runs.get(topic_id)
    if existing and not existing.done:
        return existing

    run = TopicRun(topic_id, uuid.uuid4().hex)
    _runs[topic_id] = run
    service = get_assistant_chat_service()
    run.task = asyncio.create_task(run._pump(service.chat(topic_id, message, overrides)))
    return run


class AssistantChatService(ChatGenerationMixin):
    """助手聊天服务（生成管线复用 ChatGenerationMixin）"""

    def __init__(self):
        self.llm = get_llm_service()
        self.db = get_database()

    # ==================== 配置解析 ====================

    @staticmethod
    def _normalize_settings(settings: Optional[dict]) -> dict:
        """归一化 settings 键名为 camelCase（存量数据可能是 snake_case）"""
        try:
            from src.models.assistant import AssistantSettings
            return AssistantSettings.model_validate(settings or {}).model_dump()
        except Exception:
            return settings or {}

    def _resolve_model(self, resolved: dict, overrides: dict) -> Optional[dict]:
        """解析生效模型：覆盖 > 助手绑定 > 全局 active model。

        返回 {providerId, modelId, providerType, apiHost, apiKey}，无法解析时返回 None。
        """
        provider_id = overrides.get('providerId') or resolved.get('modelProviderId')
        model_id = overrides.get('modelId') or resolved.get('modelId')

        if not (provider_id and model_id):
            active = self.db.get_active_model()
            if active:
                provider_id = provider_id or active.get('providerId')
                model_id = model_id or active.get('modelId')

        if not (provider_id and model_id):
            return None

        provider = self.db.get_llm_provider(provider_id)
        if not provider:
            return None

        return {
            'providerId': provider_id,
            'modelId': model_id,
            'providerType': provider.get('type'),
            'apiHost': provider.get('apiHost'),
            'apiKey': provider.get('apiKey'),
        }

    def _build_tools(self, resolved: dict, overrides: dict) -> tuple[list[dict], list[str], str, list[str]]:
        """组装工具列表。

        返回 (mcp_tools, kb_ids, effective_mcp_mode, effective_mcp_servers)。
        知识库在无工具支持时由调用方走 Prompt 注入。
        """
        settings = resolved.get('settings') or {}
        mcp_tools: list[dict] = []

        # 联网搜索：覆盖 > 助手 settings
        web_search = overrides.get('webSearchEnabled')
        if web_search is None:
            web_search = bool(settings.get('webSearchEnabled'))
        if web_search:
            try:
                from src.services.tools import get_tool_executor
                executor = get_tool_executor()
                ws_tool = executor.get('web_search')
                if ws_tool:
                    mcp_tools.append(ws_tool.to_claude_tool_schema())
                try:
                    from src.services.web_search import get_web_search_service
                    if get_web_search_service().is_fetch_url_enabled():
                        fetch_tool = executor.get('fetch_url')
                        if fetch_tool:
                            mcp_tools.append(fetch_tool.to_claude_tool_schema())
                except Exception as e:
                    logger.warning(f"[Assistant Chat] fetch_url 注入失败: {e}")
            except Exception as e:
                logger.warning(f"[Assistant Chat] 联网搜索工具注入失败: {e}")

        # 技能包（.claude/skills/）渐进式加载工具：默认常驻，让模型自行判断要不要用
        # overrides 只用于缩小目录范围（skillNames）或整体关闭（skillsEnabled=False）
        skills_enabled = overrides.get('skillsEnabled', True)
        if skills_enabled:
            try:
                from src.services.skill_tool import get_skill_tool_definitions
                seen = {t.get('name') for t in mcp_tools}
                for tool_def in get_skill_tool_definitions(overrides.get('skillNames')):
                    if tool_def['name'] not in seen:
                        mcp_tools.append(tool_def)
                        seen.add(tool_def['name'])
            except Exception as e:
                logger.warning(f"[Assistant Chat] 技能工具注入失败: {e}")

        # 内嵌 Python 沙箱：execute_code / run_skill_script 常驻，让模型自行判断要不要用。
        # 两者都是 CODE_EXEC 级别，pipeline 会逐次向用户申请批准，所以"常驻"不等于"敞开"。
        # 不注入的话，skill_tool 的 ENV_NOTE 让模型去调 run_skill_script，模型却看不到这个
        # 工具 —— 技能包里的 scripts/*.py 就等于永远跑不起来。
        try:
            from src.services.sandbox import sandbox_runtime_info
            if sandbox_runtime_info().get('available'):
                from src.services.tools import get_tool_executor
                executor = get_tool_executor()
                seen = {t.get('name') for t in mcp_tools}
                sandbox_tools = ('execute_code', 'run_skill_script') if skills_enabled else ('execute_code',)
                for tool_name in sandbox_tools:
                    tool = executor.get(tool_name)
                    if tool and tool_name not in seen:
                        mcp_tools.append(tool.to_claude_tool_schema())
            else:
                logger.info("[Assistant Chat] 沙箱运行时未安装，跳过代码执行工具注入")
        except Exception as e:
            logger.warning(f"[Assistant Chat] 代码执行工具注入失败: {e}")

        # 知识库
        kb_ids = overrides.get('knowledgeBaseIds')
        if kb_ids is None:
            kb_ids = list(settings.get('knowledgeBaseIds') or [])

        # MCP
        mcp_mode = overrides.get('mcpMode') or resolved.get('mcpMode', 'off')
        mcp_servers = overrides.get('mcpServers')
        if mcp_servers is None:
            mcp_servers = list(resolved.get('mcpServers') or [])

        return mcp_tools, kb_ids, mcp_mode, mcp_servers

    def _build_prompt(self, system_text: str, history: list[dict], message: str) -> str:
        """构建完整提示词（system + 对话历史 + 当前问题）"""
        parts = []
        if system_text:
            parts.append(system_text)

        if history:
            lines = ["### 对话历史"]
            for msg in history:
                role = "用户" if msg['role'] == 'user' else "助手"
                content = (msg.get('content') or '')[:2000]
                lines.append(f"{role}: {content}")
            parts.append("\n".join(lines))

        parts.append(f"### 当前问题\n{message}\n\n请回答用户的问题。")
        return "\n\n".join(parts)

    # ==================== 主流程 ====================

    async def chat(
        self,
        topic_id: str,
        message: str,
        overrides: Optional[dict] = None,
    ) -> AsyncGenerator[dict, None]:
        """助手对话（SSE 事件流）

        overrides 支持：providerId/modelId/webSearchEnabled/knowledgeBaseIds/
        mcpMode/mcpServers/reasoningEffort/regenerate
        """
        overrides = overrides or {}

        topic = self.db.get_topic(topic_id)
        if not topic:
            yield {"type": "error", "content": "话题不存在"}
            return

        from src.services.assistant_service import get_assistant_service
        asst_svc = get_assistant_service()
        resolved = asst_svc.get_resolved_config(topic['assistantId'])
        if not resolved:
            yield {"type": "error", "content": "助手不存在"}
            return

        model = self._resolve_model(resolved, overrides)
        if not model:
            yield {"type": "error", "content": "未配置可用模型：请在助手设置或全局模型设置中选择模型"}
            return

        settings = self._normalize_settings(resolved.get('settings'))
        resolved['settings'] = settings  # 归一化后回写，_build_tools 直接用
        context_count = int(settings.get('contextCount', 5))

        # ---- regenerate：原地覆盖上一条回复（旧回答保留为历史版本） ----
        regenerate = bool(overrides.get('regenerate'))
        regen_msg_id: Optional[str] = None
        if regenerate:
            recent = self.db.get_topic_messages(topic_id, limit=1000)
            # 只在最后一个上下文边界（CONTEXT_CLEAR/COMPACT）之后找，避免动到边界标记
            boundary_idx = -1
            for i, m in enumerate(recent):
                if self.db._is_context_boundary(m):
                    boundary_idx = i
            after_boundary = recent[boundary_idx + 1:]
            last_user = next((m for m in reversed(after_boundary) if m['role'] == 'user'), None)
            if not last_user:
                yield {"type": "error", "content": "没有可重新生成的消息"}
                return
            # 复用最后一条 user 之后的那条 assistant 消息：不删除，重新生成写回同一条
            idx = recent.index(last_user)
            for m in recent[idx + 1:]:
                if m['role'] == 'assistant':
                    regen_msg_id = m['id']
                elif m['role'] == 'user':
                    break
            message = message or last_user['content']

        # ---- 历史上下文（regenerate 时排除被重写的那条回复与刚复用的 user 消息） ----
        history = self.db.get_topic_context_messages(topic_id, context_count + int(regenerate)) if context_count else []
        if regenerate and history:
            if history[-1]['role'] == 'assistant' and history[-1]['id'] == regen_msg_id:
                history = history[:-1]
            if history and history[-1]['role'] == 'user':
                history = history[:-1]

        # ---- 落库：user 消息 ----
        if not regenerate:
            user_msg_id = generate_topic_message_id()
            self.db.add_topic_message({
                'id': user_msg_id,
                'topicId': topic_id,
                'role': 'user',
                'content': message,
                'blocks': [],
                'timestamp': datetime.now().isoformat(),
            })
            # 真实 id 回传前端：编辑/删除历史消息要用库 id 调后端，
            # 否则前端手里只有本地 UUID，删除会静默失败
            yield {"type": "user_message", "message_id": user_msg_id}

        # ---- 系统提示：promptOverride > systemPrompt，+ 记忆注入 ----
        system_text = (topic.get('promptOverride') or resolved.get('systemPrompt') or '').strip()

        memory_enabled = bool(resolved.get('memoryEnabled'))
        if memory_enabled:
            try:
                from src.services.user_memory import get_user_memory_service
                mem_ctx = get_user_memory_service().get_memory_context(topic['assistantId'])
                if mem_ctx:
                    system_text = f"{system_text}\n\n{mem_ctx}" if system_text else mem_ctx
            except Exception as e:
                logger.warning(f"[Assistant Chat] 记忆注入失败: {e}")

        # ---- 压缩摘要注入（当前上下文边界为 __COMPACT__ 时） ----
        try:
            compact_summary = self.db.get_topic_compact_summary(topic_id) if context_count else None
        except Exception as e:
            logger.warning(f"[Assistant Chat] 压缩摘要读取失败: {e}")
            compact_summary = None
        if compact_summary:
            compact_block = (
                "## 之前对话的摘要\n"
                "以下是本话题更早对话的压缩摘要，请视为已经发生的对话背景：\n"
                f"{compact_summary}"
            )
            system_text = f"{system_text}\n\n{compact_block}" if system_text else compact_block

        # ---- 工具组装 ----
        mcp_tools, kb_ids, mcp_mode, mcp_servers = self._build_tools(resolved, overrides)

        # MCP 服务器工具
        hub_system_prompt = None
        if mcp_mode and mcp_mode != 'off':
            try:
                server_tools, hub_system_prompt = await self._get_mcp_tools(mcp_mode, mcp_servers)
                seen = {t.get('name') for t in mcp_tools}
                for t in server_tools:
                    if t.get('name') not in seen:
                        mcp_tools.append(t)
            except Exception as e:
                logger.warning(f"[Assistant Chat] MCP 工具获取失败: {e}")
        if hub_system_prompt:
            system_text = f"{hub_system_prompt}\n\n---\n\n{system_text}" if system_text else hub_system_prompt

        # 知识库：有工具支持时注入 knowledge_search 工具，否则 Prompt 注入
        if kb_ids:
            try:
                from src.services.kb_tool import get_kb_tool_definition, inject_kb_context
                from src.services.knowledge_base import get_knowledge_base_service
                kb_svc = get_knowledge_base_service()
                kb_names = [
                    (kb_svc.get_knowledge_base(kid) or {}).get('name', kid)
                    for kid in kb_ids
                ]
                has_tool_support = bool(mcp_tools) or (mcp_mode and mcp_mode != 'off')
                if has_tool_support:
                    mcp_tools.append(get_kb_tool_definition(kb_names))
                else:
                    kb_ctx = await inject_kb_context(query=message, base_ids=kb_ids)
                    if kb_ctx:
                        system_text = f"{system_text}\n\n{kb_ctx}" if system_text else kb_ctx
            except Exception as e:
                logger.warning(f"[Assistant Chat] 知识库集成失败: {e}")

        # ---- 构建提示词 ----
        prompt = self._build_prompt(system_text, history, message)
        user_prompt = prompt
        if system_text and prompt.startswith(system_text):
            user_prompt = prompt[len(system_text):].lstrip()

        reasoning_effort = overrides.get('reasoningEffort') or settings.get('reasoningEffort')

        # ---- 落库：assistant 空占位（重新生成时复用原消息，回答就地覆盖） ----
        if regen_msg_id:
            assistant_msg_id = regen_msg_id
            # 先把旧回答固化为版本 0，避免流式落库把它冲掉
            self.db.ensure_message_version_snapshot(assistant_msg_id)
        else:
            assistant_msg_id = generate_topic_message_id()
            self.db.add_topic_message({
                'id': assistant_msg_id,
                'topicId': topic_id,
                'role': 'assistant',
                'content': '',
                'blocks': [],
                'timestamp': datetime.now().isoformat(),
            })
        # 尽早告知消息 id：断线重连时前端据此定位/替换库里的半成品消息
        yield {"type": "message_start", "message_id": assistant_msg_id}

        assistant_content = ""
        blocks: list[dict] = []
        thinking_block: Optional[dict] = None
        last_save_len = 0
        last_save_ts = time.monotonic()
        cancelled = False
        finalized = False  # 内容是否已定稿（重新生成走版本追加，避免 finally 重复写）
        _cancel_flags[topic_id] = False

        try:
            async for event in self._generate_response_with_tools(
                prompt,
                model['providerId'],
                model['modelId'],
                model['providerType'],
                model['apiHost'],
                model['apiKey'],
                mcp_tools,
                mcp_mode,
                system_prompt=system_text,
                user_prompt=user_prompt,
                reasoning_effort=reasoning_effort,
                kb_tool_ids=kb_ids,
                generation=GenerationOptions.from_settings(settings),
            ):
                if _cancel_flags.get(topic_id):
                    cancelled = True
                    yield {"type": "notice", "content": "已停止生成"}
                    break

                etype = event.get("type")
                if etype == "chunk":
                    assistant_content += event["content"]
                    yield event
                    now = time.monotonic()
                    if len(assistant_content) > last_save_len and now - last_save_ts >= 2.0:
                        self.db.update_topic_message(assistant_msg_id, content=assistant_content)
                        last_save_len = len(assistant_content)
                        last_save_ts = now
                elif etype == "thinking_start":
                    thinking_block = {"type": "thinking", "content": "", "startedAt": time.monotonic()}
                    yield event
                elif etype == "thinking_delta":
                    if thinking_block is not None:
                        thinking_block["content"] += event.get("content", "")
                    yield event
                elif etype == "thinking_complete":
                    if thinking_block is not None:
                        started = thinking_block.pop("startedAt", None)
                        if started is not None:
                            thinking_block["duration"] = round(time.monotonic() - started, 1)
                        blocks.append(thinking_block)
                        thinking_block = None
                    yield event
                elif etype == "tool_call":
                    blocks.append({
                        "type": "tool_call",
                        "tool": event.get("tool"),
                        "args": event.get("args"),
                        "callId": event.get("call_id"),
                        "status": "running",
                    })
                    yield event
                elif etype == "tool_result":
                    call_id = event.get("call_id")
                    for b in reversed(blocks):
                        if b.get("type") == "tool_call" and b.get("callId") == call_id:
                            b["result"] = event.get("result")
                            b["status"] = "error" if event.get("is_error") else "done"
                            break
                    yield event
                else:
                    # notice / pending_approval / citations 等直接透传
                    yield event

            # ---- 话题自动命名（首轮完成后） ----
            if not cancelled and assistant_content:
                topic_now = self.db.get_topic(topic_id)
                if topic_now and topic_now.get('name') in DEFAULT_TOPIC_NAMES:
                    new_name = await self._auto_name_topic(message, assistant_content, model)
                    if new_name:
                        self.db.update_topic(topic_id, {'name': new_name})
                        yield {"type": "topic_updated", "topic_id": topic_id, "name": new_name}

            # ---- 重新生成：把新回答追加为新版本并设为当前版本 ----
            version_info = None
            if regen_msg_id and assistant_content:
                updated = self.db.add_message_version(assistant_msg_id, assistant_content, blocks)
                if updated:
                    finalized = True
                    version_info = {
                        "versions": updated['versions'],
                        "active_version": updated['activeVersion'],
                    }

            done_event = {"type": "done", "message_id": assistant_msg_id}
            if version_info:
                done_event.update(version_info)
            yield done_event

            # ---- 记忆自动抽取（后台任务，不阻塞响应） ----
            if not cancelled and memory_enabled and assistant_content:
                asyncio.create_task(
                    self._extract_memory(topic['assistantId'], topic_id)
                )
        except GeneratorExit:
            logger.info(f"[Assistant Chat] 流式响应中断: GeneratorExit, 已生成 {len(assistant_content)} 字符")
            raise
        except (asyncio.CancelledError, Exception) as e:
            logger.warning(f"[Assistant Chat] 流式响应中断: {type(e).__name__}: {e}")
            yield {"type": "error", "content": f"生成失败: {e}"}
        finally:
            _cancel_flags.pop(topic_id, None)
            if regen_msg_id and not finalized:
                # 重新生成中途取消/失败：有内容就存成新版本（可左右切回旧回答），
                # 一个字都没生成则回滚到原版本，不留下空回复
                if assistant_content or blocks:
                    self.db.add_message_version(assistant_msg_id, assistant_content, blocks)
                else:
                    self.db.set_active_message_version(assistant_msg_id, 0)
            elif not finalized and (assistant_content or blocks):
                # 无论正常/取消/异常，都定稿内容与块
                self.db.update_topic_message(assistant_msg_id, content=assistant_content, blocks=blocks)

    # ==================== 上下文压缩 ====================

    async def compact_topic(self, topic_id: str, overrides: Optional[dict] = None) -> dict:
        """将话题当前有效上下文压缩为摘要，插入 __COMPACT__ 边界消息。

        边界之前的消息保留在库中但不再进入上下文；后续对话通过 system prompt
        注入摘要。若已有生效摘要，会并入新一轮压缩（链式压缩不丢更早背景）。

        返回 {success, summary, message} 或 {success: False, error, status}。
        """
        overrides = overrides or {}

        topic = self.db.get_topic(topic_id)
        if not topic:
            return {"success": False, "error": "话题不存在", "status": 404}
        if topic_id in _cancel_flags:
            return {"success": False, "error": "正在生成回复，请等待完成后再压缩", "status": 409}

        from src.services.assistant_service import get_assistant_service
        resolved = get_assistant_service().get_resolved_config(topic['assistantId'])
        if not resolved:
            return {"success": False, "error": "助手不存在", "status": 404}

        model = self._resolve_model(resolved, overrides)
        if not model:
            return {"success": False, "error": "未配置可用模型：请在助手设置或全局模型设置中选择模型", "status": 400}

        history = self.db.get_topic_context_messages(topic_id, COMPACT_CONTEXT_LIMIT)
        if len(history) < 2:
            return {"success": False, "error": "对话内容太少，无需压缩", "status": 400}
        if len(history) >= COMPACT_CONTEXT_LIMIT * 2:
            logger.warning(
                f"[Assistant Chat] 话题 {topic_id} 边界后消息超过 {COMPACT_CONTEXT_LIMIT * 2} 条，"
                "更早的部分未纳入本次摘要"
            )

        prev_summary = self.db.get_topic_compact_summary(topic_id)

        lines = []
        if prev_summary:
            lines.append(f"（此前已压缩的更早对话摘要）\n{prev_summary}\n\n（其后的对话）")
        for m in history:
            role = "用户" if m['role'] == 'user' else "助手"
            content = (m.get('content') or '')[:2000]
            lines.append(f"{role}: {content}")
        conversation = "\n".join(lines)

        prompt = (
            "请将以下对话历史压缩为一份摘要，用于替代原始历史继续对话。要求：\n"
            "1. 保留：用户的核心诉求与目标、已确认的结论与决定、重要事实（名称、数据、偏好、约束）、未完成的任务\n"
            "2. 省略：寒暄、重复表述、已被推翻的中间讨论\n"
            "3. 用第三人称陈述（如\"用户询问了…，助手说明了…\"）\n"
            "4. 直接输出摘要正文，不要标题或解释，控制在400字以内\n\n"
            f"{conversation}"
        )

        try:
            summary = await asyncio.wait_for(
                self.llm.generate(
                    prompt=prompt,
                    provider_id=model['providerId'],
                    model_id=model['modelId'],
                    max_tokens=1024,
                    temperature=0.3,
                ),
                timeout=120,
            )
        except Exception as e:
            logger.warning(f"[Assistant Chat] 上下文压缩失败: {e}")
            return {"success": False, "error": f"摘要生成失败: {e}", "status": 500}

        summary = (summary or '').strip()
        if not summary:
            return {"success": False, "error": "摘要生成为空，请重试", "status": 500}

        # 边界标记紧跟最后一条已摘要消息：压缩期间新到达的消息落在边界之后，
        # 仍留在上下文里，不会被静默截断
        try:
            marker_ts = (
                datetime.fromisoformat(history[-1]['timestamp']) + timedelta(microseconds=1)
            ).isoformat()
        except (ValueError, TypeError, KeyError):
            marker_ts = datetime.now().isoformat()

        msg = {
            'id': generate_topic_message_id(),
            'topicId': topic_id,
            'role': 'system',
            'content': f"{COMPACT_MARK}\n{summary}",
            'blocks': [],
            'timestamp': marker_ts,
        }
        if not self.db.add_topic_message(msg):
            return {"success": False, "error": "摘要写入失败，请重试", "status": 500}
        logger.info(f"[Assistant Chat] 话题 {topic_id} 上下文已压缩：{len(history)} 条消息 → {len(summary)} 字摘要")
        return {"success": True, "summary": summary, "message": msg}

    # ==================== 话题自动命名 ====================

    async def _auto_name_topic(self, question: str, answer: str, model: dict) -> Optional[str]:
        """用当前模型生成 ≤12 字的话题标题"""
        prompt = (
            "根据以下对话生成一个简短的话题标题。要求：不超过12个字，"
            "不要引号、标点或任何解释，直接输出标题本身。\n\n"
            f"用户: {question[:500]}\n助手: {answer[:500]}"
        )
        try:
            name = await asyncio.wait_for(
                self.llm.generate(
                    prompt=prompt,
                    provider_id=model['providerId'],
                    model_id=model['modelId'],
                    max_tokens=64,
                    temperature=0.3,
                ),
                timeout=30,
            )
            name = (name or '').strip().strip('"\'""''《》').split('\n')[0].strip()
            if not name:
                return None
            return name[:20]  # 防御性截断（模型可能超出12字）
        except Exception as e:
            logger.warning(f"[Assistant Chat] 话题自动命名失败: {e}")
            return None

    # ==================== 记忆自动抽取 ====================

    async def _extract_memory(self, assistant_id: str, topic_id: str):
        """对话完成后从最近消息中抽取记忆事实（后台任务）"""
        try:
            from src.services.user_memory import get_user_memory_service
            mem_svc = get_user_memory_service()
            messages = self.db.get_topic_context_messages(topic_id, 10)
            facts = await mem_svc.extract_facts(messages)
            if facts:
                stats = await mem_svc.update_memory(assistant_id, facts, source_topic_id=topic_id)
                logger.info(f"[Assistant Chat] 记忆抽取完成: {stats}")
        except Exception as e:
            logger.warning(f"[Assistant Chat] 记忆抽取失败: {e}")


# 全局实例
_assistant_chat_service: Optional[AssistantChatService] = None


def get_assistant_chat_service() -> AssistantChatService:
    """获取全局助手聊天服务"""
    global _assistant_chat_service
    if _assistant_chat_service is None:
        _assistant_chat_service = AssistantChatService()
    return _assistant_chat_service
