/**
 * useAssistantChat - 助手话题聊天 composable
 *
 * 负责：历史消息加载（topic_messages → messagesStore，topicId 作 sessionId）、
 * SSE 流式发送（150ms 合帧缓冲）、重新生成、停止、工具审批状态。
 * 事件分发模式与 pdf ChatPanel 一致，但不背 PDF 包袱。
 */
import { ref } from 'vue'
import { useMessagesStore } from '@/stores/messages'
import { useAssistantsStore } from '@/stores/assistants'
import * as assistantsApi from '@/api/assistants'
import {
  streamTopicChat,
  attachTopicChat,
  getTopicActiveRun,
  stopTopicChat,
  topicBlocksToMessageBlocks,
  type TopicChatEvent,
  type TopicChatOverrides,
} from '@/api/assistantChat'
import { createChatStream } from '@/composables/useChatStream'
import type { PendingApprovalInfo } from '@/composables/useChatStream'
import type { Message } from '@/types/message'
import { createTextBlock } from '@/types/message'

export const CONTEXT_CLEAR_MARK = '__CONTEXT_CLEAR__'
/** 压缩摘要边界消息前缀（完整格式：__COMPACT__\n<摘要正文>） */
export const COMPACT_MARK = '__COMPACT__'

// 审批信息的形状由 useChatStream 统一定义（含权限键 permissionTool），
// 这里只做转出，避免两处各写一份而漂移。
export type { PendingApprovalInfo } from '@/composables/useChatStream'

export function useAssistantChat() {
  const messagesStore = useMessagesStore()
  const assistantsStore = useAssistantsStore()

  const isStreaming = ref(false)
  const error = ref<string | null>(null)
  const pendingApproval = ref<PendingApprovalInfo | null>(null)
  const messagesLoading = ref(false)
  let abortController: AbortController | null = null
  /**
   * 当前占用界面的这一次生成。detached=true 表示主动脱离（切话题/切页/卸载），
   * 不是真的失败，也不结束消息状态。用对象而非布尔标志，是为了让"旧连接的
   * finally"不会误伤已经开始的新连接（切话题后立刻发送时的竞态）。
   */
  type Run = { detached: boolean }
  let activeRun: Run | null = null

  // ==================== 历史加载 ====================

  /** 从后端加载话题历史消息，覆盖本地 store（topicId 作 sessionId） */
  async function loadMessages(topicId: string) {
    messagesLoading.value = true
    try {
      const result = await assistantsApi.getTopicMessages(topicId, 200)
      messagesStore.clearSessionMessages(topicId)
      for (const m of result.messages) {
        const isClearMark = m.role === 'system' && m.content === CONTEXT_CLEAR_MARK
        const msg: Message = {
          id: m.id,
          sessionId: topicId,
          role: m.role,
          content: isClearMark ? CONTEXT_CLEAR_MARK : m.content,
          blocks: m.role === 'assistant' ? topicBlocksToMessageBlocks(m.blocks) : [],
          status: 'complete',
          createdAt: m.timestamp,
          versionCount: m.versions?.length ?? 0,
          activeVersion: m.activeVersion ?? 0,
        }
        messagesStore.addMessage(msg)
      }
    } catch (err) {
      console.error('Failed to load topic messages:', err)
    } finally {
      messagesLoading.value = false
    }
  }

  // ==================== 发送 / 重新生成 ====================

  async function runStream(
    topicId: string,
    generator: AsyncGenerator<TopicChatEvent>,
    /** 重新生成：就地复用这条消息，不新建气泡（避免"先追加再删旧"的跳动） */
    reuseMessageId?: string,
    /** 本次发送的用户消息本地 id；后端回传真实 id 时替换 */
    userMessageId?: string,
  ) {
    let assistantMsgId: string = reuseMessageId || crypto.randomUUID()
    if (reuseMessageId) {
      messagesStore.setMessageBlocks(reuseMessageId, [])
      messagesStore.updateMessage(reuseMessageId, {
        content: '',
        status: 'streaming',
      }, { persist: false })
    } else {
      messagesStore.addMessage({
        id: assistantMsgId,
        sessionId: topicId,
        role: 'assistant',
        content: '',
        blocks: [],
        status: 'streaming',
        createdAt: new Date().toISOString(),
      })
    }

    // 事件归约与 PDF 阅读页共用 createChatStream，这里只注入助手页专属逻辑
    const stream = createChatStream(assistantMsgId, {
      onMessageId: id => { assistantMsgId = id },
      onPendingApproval: info => { pendingApproval.value = info },
      onEvent: (event) => {
        // 用户消息落库后回传真实 id：本地 UUID 换成库 id（编辑/删除要用它）
        if (event.type === 'user_message') {
          const realId = (event as TopicChatEvent).message_id
          if (userMessageId && realId && realId !== userMessageId) {
            messagesStore.replaceMessageId(userMessageId, realId)
          }
          return true
        }
        if (event.type === 'topic_updated') {
          const e = event as TopicChatEvent
          if (e.topic_id && e.name) assistantsStore.applyTopicRename(e.topic_id, e.name)
          return true
        }
        if (event.type === 'error') {
          error.value = (event.content as string) || '未知错误'
          return false // 仍交给共用处理器写入消息
        }
        return false
      },
      onDone: (id, event) => {
        const versions = event.versions as unknown[] | undefined
        if (versions?.length) {
          messagesStore.updateMessage(id, {
            versionCount: versions.length,
            activeVersion: event.active_version ?? versions.length - 1,
          } as Partial<Message>)
        }
        assistantsStore.touchTopic(topicId)
      },
    })

    isStreaming.value = true
    error.value = null
    const run: Run = { detached: false }
    activeRun = run

    try {
      for await (const event of generator) stream.handle(event)
    } catch (e) {
      if ((e as Error).name !== 'AbortError' && !run.detached) {
        console.error('Assistant chat streaming error:', e)
        error.value = (e as Error).message || '请求失败'
        messagesStore.setMessageStatus(assistantMsgId, 'error')
      }
    } finally {
      // 主动脱离（切话题/切页/卸载）时后端仍在生成，消息保持 streaming，回来重连续读
      if (run.detached) {
        stream.flush()
      } else {
        stream.finish()
      }
      // 已被新一次生成接管时不要回写共享状态，否则会锁死/清空新连接
      if (activeRun === run) {
        activeRun = null
        abortController = null
        if (!run.detached) {
          isStreaming.value = false
          pendingApproval.value = null
        }
      }
    }
  }

  /** 发送消息（自动落本地 user 消息） */
  async function send(topicId: string, text: string, overrides: TopicChatOverrides = {}) {
    const message = text.trim()
    if (!message || isStreaming.value) return
    const userMsgId = crypto.randomUUID()
    messagesStore.addMessage({
      id: userMsgId,
      sessionId: topicId,
      role: 'user',
      content: message,
      blocks: [createTextBlock(message)],
      status: 'complete',
      createdAt: new Date().toISOString(),
    })
    abortController = new AbortController()
    await runStream(
      topicId,
      streamTopicChat(topicId, message, overrides, abortController.signal),
      undefined,
      userMsgId,
    )
  }

  /** 重新生成最后一条助手回复（后端原地覆盖，旧回答保留为历史版本） */
  async function regenerate(topicId: string, overrides: TopicChatOverrides = {}) {
    if (isStreaming.value) return
    // 就地覆盖最后一条助手回复，避免新气泡先出现在下方
    const lastAssistantId = [...messagesStore.getMessagesForSession(topicId)]
      .reverse()
      .find(m => m.role === 'assistant')?.id
    abortController = new AbortController()
    await runStream(
      topicId,
      streamTopicChat(topicId, '', { ...overrides, regenerate: true }, abortController.signal),
      lastAssistantId,
    )
  }

  /**
   * 若该话题后端仍有进行中的生成，重连续读（切页返回 / 刷新后调用）。
   * 事件从 index 0 全量重放，库里加载到的半成品消息会在 message_start 时被接管。
   */
  async function resumeIfActive(topicId: string): Promise<boolean> {
    if (isStreaming.value) return false
    const info = await getTopicActiveRun(topicId)
    if (!info.active) return false
    abortController = new AbortController()
    await runStream(topicId, attachTopicChat(topicId, 0, info.run_id, abortController.signal))
    return true
  }

  /**
   * 切话题/切页/卸载：只断开本地连接，后端继续生成（回来时 resumeIfActive 续读）。
   * 界面状态立刻释放——否则新话题的发送按钮会被上一次未完成的生成锁死。
   */
  function detach() {
    if (activeRun) activeRun.detached = true
    activeRun = null
    abortController?.abort()
    abortController = null
    isStreaming.value = false
    pendingApproval.value = null
  }

  /** 切换某条回复展示的版本（重新生成产生的多版本） */
  async function switchVersion(topicId: string, messageId: string, index: number) {
    if (isStreaming.value) return
    const res = await assistantsApi.setMessageVersion(topicId, messageId, index)
    const m = res.message
    messagesStore.setMessageBlocks(messageId, topicBlocksToMessageBlocks(m.blocks))
    messagesStore.updateMessage(messageId, {
      content: m.content,
      versionCount: m.versions?.length ?? 0,
      activeVersion: m.activeVersion ?? index,
    } as Partial<Message>)
  }

  /** 停止当前生成（前端断流 + 后端取消） */
  function stop(topicId: string) {
    abortController?.abort()
    abortController = null
    stopTopicChat(topicId).catch(() => {})
  }

  function clearApproval() {
    pendingApproval.value = null
  }

  return {
    isStreaming,
    error,
    pendingApproval,
    messagesLoading,
    loadMessages,
    send,
    regenerate,
    resumeIfActive,
    detach,
    switchVersion,
    stop,
    clearApproval,
  }
}
