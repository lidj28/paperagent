/**
 * useChatStream - 聊天 SSE 事件 → messages store 的统一处理
 *
 * PDF 阅读页与助手页的流式协议一致（chunk / thinking / tool / kb / done …），
 * 这里做唯一实现：合帧缓冲 + 事件归约 + 收尾。页面专属逻辑（审批弹窗、
 * 块落库、话题改名、引用面板…）通过 hooks 注入。
 */
import { useMessagesStore } from '@/stores/messages'
import type { Message, ToolCallBlock } from '@/types/message'
import { MessageBlockType } from '@/types/message'

/** 两页共用的事件形状（各自 API 层的事件类型都可结构化赋值到这里） */
export interface ChatStreamEvent {
  type: string
  content?: string
  message_id?: string
  tool?: string
  args?: Record<string, unknown>
  result?: unknown
  call_id?: string
  request_id?: string
  server_name?: string
  permission_tool?: string
  is_error?: boolean
  kb_citations?: unknown[]
  versions?: unknown
  active_version?: number
}

export interface PendingApprovalInfo {
  requestId: string
  toolName: string
  serverName: string
  /** 权限键：「始终允许」写回的是它，可能带后缀（execute_code:network），与 toolName 不同 */
  permissionTool: string
  arguments: Record<string, unknown>
  callId: string
}

export interface ChatStreamHooks {
  /** 需要审批的工具调用 */
  onPendingApproval?: (info: PendingApprovalInfo, event: ChatStreamEvent) => void
  /** done 事件（此时消息 id 已与后端对齐、状态已完成） */
  onDone?: (messageId: string, event: ChatStreamEvent) => void
  /** 后端认领消息 id 后 */
  onMessageId?: (messageId: string) => void
  /** 页面专属事件；返回 true 表示已处理 */
  onEvent?: (event: ChatStreamEvent, messageId: string) => boolean | void
}

/**
 * 流式 chunk 缓冲：150ms 合帧写入 store。
 * 非 delta 事件到达前必须 flushAll() 保证块顺序；
 * getMsgId 用 getter：done/message_start 可能替换消息 id。
 */
export function createStreamBuffers(getMsgId: () => string) {
  const messagesStore = useMessagesStore()
  let contentBuf = ''
  let thinkingBuf = ''
  let timer: number | null = null
  const FLUSH_MS = 150

  function doFlush() {
    timer = null
    const id = getMsgId()
    if (thinkingBuf) {
      messagesStore.appendThinkingText(id, thinkingBuf)
      thinkingBuf = ''
    }
    if (contentBuf) {
      const msg = messagesStore.getMessage(id)
      if (msg) {
        messagesStore.updateMessage(
          id,
          { content: (msg.content || '') + contentBuf },
          { persist: false }
        )
      }
      contentBuf = ''
    }
  }

  function schedule() {
    if (timer == null) timer = window.setTimeout(doFlush, FLUSH_MS)
  }

  return {
    pushContent(t: string) { contentBuf += t; schedule() },
    pushThinking(t: string) { thinkingBuf += t; schedule() },
    flushAll() {
      if (timer != null) { clearTimeout(timer); timer = null }
      doFlush()
    },
  }
}

/**
 * 建立一次流式会话的事件处理器。
 *
 * @param messageId 助手消息占位 id（重新生成时即被覆盖的那条）
 */
export function createChatStream(messageId: string, hooks: ChatStreamHooks = {}) {
  const messagesStore = useMessagesStore()
  let msgId = messageId
  const buffers = createStreamBuffers(() => msgId)

  /** 认领后端消息 id：重连/刷新时库里可能已有半成品，先删再接管 */
  function adoptId(newId: string) {
    if (!newId || newId === msgId) return
    if (messagesStore.getMessage(newId)) messagesStore.deleteMessage(newId)
    messagesStore.replaceMessageId(msgId, newId)
    msgId = newId
    hooks.onMessageId?.(msgId)
  }

  function updateToolBlock(event: ChatStreamEvent, updates: Partial<ToolCallBlock>) {
    const currentMsg = messagesStore.getMessage(msgId)
    if (!currentMsg) return
    const target = (event.call_id
      ? currentMsg.blocks.find(
          b => b.type === MessageBlockType.TOOL_CALL
            && ((b as ToolCallBlock).toolCallId === event.call_id || b.id === event.call_id)
        )
      : [...currentMsg.blocks].reverse().find(
          b => b.type === MessageBlockType.TOOL_CALL && b.status === 'running'
        )) as ToolCallBlock | undefined
    if (target) {
      Object.assign(target, updates)
    }
  }

  function handle(event: ChatStreamEvent) {
    // chunk/thinking_delta 走缓冲；其它事件先冲刷缓冲，保证块顺序
    if (event.type !== 'chunk' && event.type !== 'thinking_delta') buffers.flushAll()

    if (hooks.onEvent?.(event, msgId) === true) return

    switch (event.type) {
      case 'run_start':
      case 'ping':
      case 'intent':
        break
      case 'message_start':
        if (event.message_id) adoptId(event.message_id)
        break
      case 'chunk':
        if (event.content) buffers.pushContent(event.content)
        break
      case 'thinking_start':
        messagesStore.startThinkingBlock(msgId)
        break
      case 'thinking_delta':
        if (event.content) buffers.pushThinking(event.content)
        break
      case 'thinking_complete':
        messagesStore.finishThinkingBlock(msgId)
        break
      case 'tool_call': {
        if (!event.tool) break
        const blockId = event.call_id || `block_${crypto.randomUUID()}`
        messagesStore.addBlockToMessage(msgId, {
          id: blockId,
          type: MessageBlockType.TOOL_CALL,
          toolName: event.tool,
          toolId: blockId,
          toolCallId: blockId,
          arguments: event.args || {},
          status: 'running',
          createdAt: Date.now(),
        } as ToolCallBlock)
        break
      }
      case 'tool_result':
        // 带上 approval:'approved' —— 工具已经执行完了，块上不能再挂着「等待批准」
        // 和那对按钮（审批被拒时后端也走 tool_result，此处由 is_error 体现）
        updateToolBlock(event, {
          result: event.result,
          status: event.is_error ? 'error' : 'complete',
          approval: 'approved',
        } as Partial<ToolCallBlock>)
        break
      case 'pending_approval': {
        if (!event.request_id || !event.tool) break
        updateToolBlock(event, { approval: 'pending' } as Partial<ToolCallBlock>)
        const parts = event.tool.match(/^mcp__(.+?)__(.+)$/)
        // 后端会直接给出权限键（server_name/permission_tool）；老事件没有这两个
        // 字段时退回按 mcp__ 名解析，内置工具（execute_code 等）归到伪 server
        // "builtin"，与后端 BUILTIN_SERVER 一致。
        const serverName = event.server_name || (parts ? parts[1] : 'builtin')
        const permissionTool = event.permission_tool || (parts ? parts[2] : event.tool)
        hooks.onPendingApproval?.({
          requestId: event.request_id,
          toolName: parts ? parts[2] : event.tool,
          serverName,
          permissionTool,
          arguments: event.args || {},
          callId: event.call_id || '',
        }, event)
        break
      }
      case 'notice':
        // 服务端提示（如知识库检索说明）：作为斜体行插入正文
        if (event.content) buffers.pushContent(`\n\n*${event.content}*\n\n`)
        break
      case 'kb_citations':
        if (event.kb_citations) {
          messagesStore.updateMessage(msgId, { kbCitations: event.kb_citations } as Partial<Message>)
        }
        break
      case 'done':
        if (event.message_id) adoptId(event.message_id)
        messagesStore.finishStreaming(msgId)
        hooks.onDone?.(msgId, event)
        break
      case 'error': {
        messagesStore.setMessageStatus(msgId, 'error')
        const currentMsg = messagesStore.getMessage(msgId)
        if (currentMsg) {
          messagesStore.updateMessage(msgId, {
            content: currentMsg.content + `\n\n> ⚠️ ${event.content || '未知错误'}`,
          })
        }
        break
      }
      default:
        break
    }
  }

  /** 收尾：冲刷缓冲，若仍在 streaming（中断/异常）则结束状态 */
  function finish() {
    buffers.flushAll()
    const finalMsg = messagesStore.getMessage(msgId)
    if (finalMsg && finalMsg.status === 'streaming') {
      messagesStore.finishStreaming(msgId)
    }
  }

  return {
    get messageId() { return msgId },
    handle,
    finish,
    flush: buffers.flushAll,
  }
}
