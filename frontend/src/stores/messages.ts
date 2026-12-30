/** Messages and ordered blocks for assistant topics and PDF conversations. */
import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { Message, MessageBlock, MessageStatus, ThinkingBlock } from '@/types/message'
import { createThinkingBlock, MessageBlockType } from '@/types/message'

const STORAGE_KEY = 'paperagent_messages'
const isTemporary = (sid: string) => sid.startsWith('quickask-')

export const useMessagesStore = defineStore('messages', () => {
  // ==================== State ====================
  const messages = ref<Map<string, Message>>(new Map())

  // 按 session 维护有序消息 id 索引，避免每次全量 filter+sort
  const sessionMsgIds = ref<Map<string, string[]>>(new Map())

  /**
   * 时间戳排序键。
   * 后端返回的是不带时区的本地时间（"2026-08-19T10:35:57.1"），
   * 前端本地新建消息用的是 toISOString()（UTC 带 Z）——两者字符串直接比大小
   * 会让新消息排到历史消息前面（东八区差 8 小时）。统一按毫秒时间戳比较。
   */
  function timeKey(iso?: string): number {
    if (!iso) return 0
    const t = Date.parse(iso)
    return Number.isNaN(t) ? 0 : t
  }

  function indexInsert(msg: Message): void {
    let arr = sessionMsgIds.value.get(msg.sessionId)
    if (!arr) {
      arr = []
      sessionMsgIds.value.set(msg.sessionId, arr)
    }
    // 常见情况为按时间尾插；乱序时按 createdAt 二分插入
    const key = timeKey(msg.createdAt)
    const last = arr.length ? messages.value.get(arr[arr.length - 1]) : undefined
    if (!last || key >= timeKey(last.createdAt)) {
      arr.push(msg.id)
      return
    }
    let lo = 0, hi = arr.length
    while (lo < hi) {
      const mid = (lo + hi) >> 1
      const m = messages.value.get(arr[mid])
      if (m && timeKey(m.createdAt) <= key) lo = mid + 1
      else hi = mid
    }
    arr.splice(lo, 0, msg.id)
  }

  function indexRemove(sessionId: string, messageId: string): void {
    const arr = sessionMsgIds.value.get(sessionId)
    if (!arr) return
    const i = arr.indexOf(messageId)
    if (i >= 0) arr.splice(i, 1)
  }

  function rebuildIndex(): void {
    const map = new Map<string, string[]>()
    const sorted = Array.from(messages.value.values()).sort(
      (a, b) => timeKey(a.createdAt) - timeKey(b.createdAt)
    )
    for (const m of sorted) {
      let arr = map.get(m.sessionId)
      if (!arr) { arr = []; map.set(m.sessionId, arr) }
      arr.push(m.id)
    }
    sessionMsgIds.value = map
  }

  const thinkingListeners = new Set<() => void>()

  function onThinkingChunk(handler: () => void) {
    thinkingListeners.add(handler)
    return () => { thinkingListeners.delete(handler) }
  }

  // ==================== Message Operations ====================

  function getMessage(messageId: string): Message | undefined {
    return messages.value.get(messageId)
  }

  function getMessagesForSession(sessionId: string): Message[] {
    // 走 session 索引（有序 id 列表），避免全量 filter+sort
    const ids = sessionMsgIds.value.get(sessionId)
    if (!ids) return []
    const result: Message[] = []
    for (const id of ids) {
      const m = messages.value.get(id)
      if (m) result.push(m)
    }
    return result
  }

  function addMessage(message: Message): void {
    messages.value.set(message.id, message)
    indexInsert(message)
    if (!isTemporary(message.sessionId)) persist()
  }

  function updateMessage(
    messageId: string,
    updates: Partial<Message>,
    opts?: { persist?: boolean }
  ): void {
    const message = messages.value.get(messageId)
    if (message) {
      Object.assign(message, updates, { updatedAt: new Date().toISOString() })
      // 流式 chunk 合帧写入时跳过 persist（整库 JSON 序列化开销大），结束时统一持久化
      if (opts?.persist !== false && !isTemporary(message.sessionId)) persist()
    }
  }

  function setMessageStatus(messageId: string, status: MessageStatus): void {
    const message = messages.value.get(messageId)
    if (message) {
      message.status = status
    }
  }

  function addBlockToMessage(messageId: string, block: MessageBlock): void {
    const message = messages.value.get(messageId)
    if (message) {
      message.blocks.push(block)
    }
  }

  /** 切换回答版本时整体替换消息块。 */
  function setMessageBlocks(messageId: string, newBlocks: MessageBlock[]): void {
    const message = messages.value.get(messageId)
    if (!message) return
    message.blocks = newBlocks
    persist()
  }

  function deleteMessage(messageId: string): void {
    const message = messages.value.get(messageId)
    if (message) {
      messages.value.delete(messageId)
      indexRemove(message.sessionId, messageId)
      if (!isTemporary(message.sessionId)) persist()
    }
  }

  /**
   * Replace a message's ID (for regenerate scenarios where backend creates a new message)
   */
  function replaceMessageId(oldId: string, newId: string): void {
    const message = messages.value.get(oldId)
    if (message && oldId !== newId) {
      // Update message ID
      message.id = newId
      // Move to new key in map
      messages.value.delete(oldId)
      messages.value.set(newId, message)
      // 同步 session 索引中的 id
      const arr = sessionMsgIds.value.get(message.sessionId)
      if (arr) {
        const i = arr.indexOf(oldId)
        if (i >= 0) arr[i] = newId
      }
      persist()
    }
  }

  function clearSessionMessages(sessionId: string): void {
    for (const id of sessionMsgIds.value.get(sessionId) || []) {
      const msg = messages.value.get(id)
      if (msg?.sessionId !== sessionId) continue
      messages.value.delete(id)
    }
    sessionMsgIds.value.delete(sessionId)
    if (!isTemporary(sessionId)) persist()
  }

  function startThinkingBlock(messageId: string): ThinkingBlock | null {
    const message = messages.value.get(messageId)
    if (!message) return null

    const thinkingBlock = createThinkingBlock('')
    addBlockToMessage(messageId, thinkingBlock)
    return thinkingBlock
  }

  function appendThinkingText(messageId: string, text: string): void {
    const message = messages.value.get(messageId)
    if (!message) return

    const thinkingBlock = message.blocks.find(
      (b) => b.type === MessageBlockType.THINKING && b.status === 'streaming'
    ) as ThinkingBlock | undefined

    if (thinkingBlock) {
      thinkingBlock.content += text
      thinkingListeners.forEach(handler => handler())
    }
  }

  function finishThinkingBlock(messageId: string): void {
    const message = messages.value.get(messageId)
    if (!message) return

    const thinkingBlock = message.blocks.find(
      (b) => b.type === MessageBlockType.THINKING && b.status === 'streaming'
    ) as ThinkingBlock | undefined

    if (thinkingBlock) {
      thinkingBlock.status = 'complete'
      thinkingBlock.duration = Date.now() - thinkingBlock.createdAt
    }
  }

  function finishStreaming(messageId: string): void {
    const message = messages.value.get(messageId)
    if (!message) return

    message.status = 'complete'
    for (const block of message.blocks) {
      if (block.status === 'streaming') {
        block.status = 'complete'
      }
    }

    if (!isTemporary(message.sessionId)) persist()
  }

  // ==================== Persistence ====================

  function persist(): void {
    try {
      // 保存正式会话时也要排除并行生成中的浮窗消息。
      const messagesData = Array.from(messages.value.values()).filter(m => !isTemporary(m.sessionId))
      localStorage.setItem(STORAGE_KEY, JSON.stringify(messagesData))
    } catch (e) {
      console.error('Failed to persist messages:', e)
    }
  }

  function load(): void {
    try {
      const messagesData = localStorage.getItem(STORAGE_KEY)

      if (messagesData) {
        const saved: Message[] = JSON.parse(messagesData)
        const parsed = saved.filter(m => !isTemporary(m.sessionId))
        if (saved.length !== parsed.length) localStorage.setItem(STORAGE_KEY, JSON.stringify(parsed))
        messages.value = new Map(parsed.map((m) => [m.id, m]))
        rebuildIndex()
      }
    } catch (e) {
      console.error('Failed to load messages:', e)
    }
  }

  // Initialize
  load()

  return {
    // State
    messages,

    // Message operations
    getMessage,
    getMessagesForSession,
    addMessage,
    updateMessage,
    setMessageStatus,
    addBlockToMessage,
    setMessageBlocks,
    deleteMessage,
    replaceMessageId,
    clearSessionMessages,
    startThinkingBlock,
    appendThinkingText,
    finishThinkingBlock,
    finishStreaming,
    onThinkingChunk,
  }
})
