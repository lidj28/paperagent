/**
 * Assistant Chat API - 助手话题聊天（SSE 流式）
 *
 * 对接后端 POST /api/topics/{topicId}/chat（SSE）与 /stop。
 * SSE 解析模式与 pdfChat.streamChat 一致：fetch + ReadableStream 手动按行解析。
 */

import type { MessageBlock, ThinkingBlock } from '@/types/message'
import { MessageBlockType } from '@/types/message'

// ==================== 事件类型 ====================

export interface TopicChatEvent {
  type:
    | 'run_start'
    | 'message_start'
    | 'ping'
    | 'chunk'
    | 'thinking_start'
    | 'thinking_delta'
    | 'thinking_complete'
    | 'tool_call'
    | 'tool_result'
    | 'notice'
    | 'pending_approval'
    | 'citations'
    | 'kb_citations'
    | 'topic_updated'
    | 'done'
    | 'error'
  content?: string
  tool?: string
  args?: Record<string, unknown>
  call_id?: string
  result?: unknown
  is_error?: boolean
  request_id?: string
  message_id?: string
  topic_id?: string
  name?: string
  citations?: unknown[]
  kb_citations?: unknown[]
  /** 事件序号：断线重连时用于续读（run_start/ping 无此字段） */
  index?: number
  run_id?: string
  /** done 事件在重新生成时带回该消息的版本列表与当前版本 */
  versions?: unknown[]
  active_version?: number
}

/** 会话级临时覆盖（不改助手配置） */
export interface TopicChatOverrides {
  providerId?: string
  modelId?: string
  webSearchEnabled?: boolean
  knowledgeBaseIds?: string[]
  mcpMode?: string
  mcpServers?: string[]
  reasoningEffort?: string
  /** 技能包（.claude/skills/）：不传 = 默认全部常驻 */
  skillsEnabled?: boolean
  skillNames?: string[]
}

// ==================== SSE 流式聊天 ====================

export async function* streamTopicChat(
  topicId: string,
  message: string,
  options: TopicChatOverrides & { regenerate?: boolean } = {},
  signal?: AbortSignal,
): AsyncGenerator<TopicChatEvent> {
  const response = await fetch(`/api/topics/${topicId}/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message,
      regenerate: options.regenerate ?? false,
      provider_id: options.providerId,
      model_id: options.modelId,
      web_search_enabled: options.webSearchEnabled,
      knowledge_base_ids: options.knowledgeBaseIds,
      mcp_mode: options.mcpMode,
      mcp_servers: options.mcpServers,
      reasoning_effort: options.reasoningEffort,
      skills_enabled: options.skillsEnabled,
      skill_names: options.skillNames,
    }),
    signal,
  })

  yield* parseSSE(response, signal)
}

/** 重连正在进行（或刚结束）的生成，从 fromIndex 续读事件 */
export async function* attachTopicChat(
  topicId: string,
  fromIndex = 0,
  runId?: string,
  signal?: AbortSignal,
): AsyncGenerator<TopicChatEvent> {
  const qs = new URLSearchParams({ from_index: String(fromIndex) })
  if (runId) qs.set('run_id', runId)
  const response = await fetch(`/api/topics/${topicId}/stream?${qs}`, { signal })
  yield* parseSSE(response, signal)
}

export interface TopicActiveRun {
  active: boolean
  run_id?: string
  done?: boolean
  event_count?: number
  message_id?: string
}

/** 查询该话题是否有进行中（或刚结束待补齐）的生成 */
export async function getTopicActiveRun(topicId: string): Promise<TopicActiveRun> {
  try {
    const res = await fetch(`/api/topics/${topicId}/active`)
    if (!res.ok) return { active: false }
    return (await res.json()) as TopicActiveRun
  } catch {
    return { active: false }
  }
}

/** SSE 逐行解析（fetch + ReadableStream） */
async function* parseSSE(response: Response, signal?: AbortSignal): AsyncGenerator<TopicChatEvent> {
  if (!response.ok) {
    throw new Error(`Chat request failed: ${response.status}`)
  }

  const reader = response.body?.getReader()
  if (!reader) throw new Error('No response body')
  const decoder = new TextDecoder()
  let buffer = ''

  try {
    while (true) {
      if (signal?.aborted) break
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() || ''
      for (const line of lines) {
        if (!line.startsWith('data: ')) continue
        const data = line.slice(6)
        if (!data.trim()) continue
        try {
          yield JSON.parse(data) as TopicChatEvent
        } catch {
          // 跳过坏 JSON 行
        }
      }
    }
  } finally {
    reader.releaseLock()
  }
}

export async function stopTopicChat(topicId: string): Promise<void> {
  await fetch(`/api/topics/${topicId}/stop`, { method: 'POST' })
}

// ==================== 块转换 ====================

/**
 * 后端 blocks_json → 前端 MessageBlock。
 * 后端格式：thinking {type, content, duration} /
 * tool_call {type, tool, args, callId, status: running|done|error, result}
 */
export function topicBlocksToMessageBlocks(rawBlocks: Record<string, unknown>[]): MessageBlock[] {
  if (!rawBlocks?.length) return []
  const blocks: MessageBlock[] = []
  for (const b of rawBlocks) {
    if (b.type === 'thinking') {
      blocks.push({
        id: (b.id as string) || crypto.randomUUID(),
        type: MessageBlockType.THINKING,
        content: (b.content as string) || '',
        duration: typeof b.duration === 'number' ? b.duration * 1000 : undefined,
        collapsed: true,
        status: 'complete',
        createdAt: Date.now(),
      } as ThinkingBlock)
    } else if (b.type === 'tool_call') {
      const callId = (b.callId as string) || crypto.randomUUID()
      blocks.push({
        id: callId,
        type: MessageBlockType.TOOL_CALL,
        toolName: (b.tool as string) || 'unknown',
        toolId: (b.tool as string) || 'unknown',
        toolCallId: callId,
        arguments: (b.args as Record<string, unknown>) || {},
        result: b.result as string | Record<string, unknown> | undefined,
        status: b.status === 'error' ? 'error' : b.status === 'running' ? 'running' : 'complete',
        createdAt: Date.now(),
      } as MessageBlock)
    }
    // 其余类型暂不入库，跳过
  }
  return blocks
}
