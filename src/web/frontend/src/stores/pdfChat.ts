/**
 * PDF Chat Pinia Store
 */
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import pdfChatApi from '@/api/pdfChat'
import type { SelectionContext } from '@/api/pdfChat'
import type {
  PDFChatSessionInfo,
  PDFChatSession,
  PDFChatMessage,
  AnswerCitation
} from '@/types/pdfChat'

export const usePdfChatStore = defineStore('pdfChat', () => {
  // 状态
  const sessions = ref<PDFChatSessionInfo[]>([])
  const currentSession = ref<PDFChatSession | null>(null)
  const messages = ref<PDFChatMessage[]>([])

  // 当前选区
  const currentSelection = ref<SelectionContext | null>(null)

  // 加载状态
  const isLoading = ref(false)
  const isUploading = ref(false)
  const isStreaming = ref(false)
  const uploadProgress = ref(0)

  // 当前流式响应
  const streamingContent = ref('')
  const streamingCitations = ref<AnswerCitation[]>([])
  const streamingIntent = ref('')

  // 错误状态
  const error = ref<string | null>(null)

  // 计算属性
  const hasCurrentSession = computed(() => currentSession.value !== null)
  const currentSessionId = computed(() => currentSession.value?.id || null)

  // 获取会话列表
  async function fetchSessions(limit = 20, offset = 0) {
    isLoading.value = true
    error.value = null

    try {
      const response = await pdfChatApi.getSessions(limit, offset)
      sessions.value = response.sessions
    } catch (e) {
      error.value = e instanceof Error ? e.message : '获取会话列表失败'
      throw e
    } finally {
      isLoading.value = false
    }
  }

  // 获取会话详情
  async function fetchSession(sessionId: string) {
    isLoading.value = true
    error.value = null

    try {
      const response = await pdfChatApi.getSession(sessionId)
      currentSession.value = response.session

      // 同时获取消息
      await fetchMessages(sessionId)
    } catch (e) {
      error.value = e instanceof Error ? e.message : '获取会话详情失败'
      throw e
    } finally {
      isLoading.value = false
    }
  }

  // 获取消息历史
  async function fetchMessages(sessionId: string, limit = 50, offset = 0) {
    try {
      const response = await pdfChatApi.getMessages(sessionId, limit, offset)
      messages.value = response.messages
    } catch (e) {
      error.value = e instanceof Error ? e.message : '获取消息失败'
      throw e
    }
  }

  // 上传PDF
  async function uploadPdf(file: File, title?: string) {
    isUploading.value = true
    uploadProgress.value = 0
    error.value = null

    try {
      // 模拟进度（实际进度需要使用 axios onUploadProgress）
      uploadProgress.value = 30

      const response = await pdfChatApi.uploadPdf(file, title)
      uploadProgress.value = 100

      // 刷新会话列表
      await fetchSessions()

      // 返回新会话ID
      return response.session_id
    } catch (e) {
      error.value = e instanceof Error ? e.message : '上传失败'
      throw e
    } finally {
      isUploading.value = false
      uploadProgress.value = 0
    }
  }

  // 发送消息
  async function sendMessage(message: string, selection?: SelectionContext) {
    if (!currentSessionId.value) {
      throw new Error('没有选中的会话')
    }

    isStreaming.value = true
    streamingContent.value = ''
    streamingCitations.value = []
    streamingIntent.value = ''
    error.value = null

    // 如果没有传入selection，使用当前选区
    const selectionToUse = selection || currentSelection.value || undefined

    // 添加用户消息到列表
    const userMessage: PDFChatMessage = {
      id: `temp_${Date.now()}`,
      session_id: currentSessionId.value,
      role: 'user',
      content: message,
      references: [],
      selection: selectionToUse,
      timestamp: new Date().toISOString(),
    }
    messages.value.push(userMessage)

    // 清除当前选区
    currentSelection.value = null

    try {
      await pdfChatApi.chat(
        currentSessionId.value,
        message,
        {
          selection: selectionToUse,
          onChunk: (content) => {
            streamingContent.value += content
          },
          onCitations: (citations) => {
            streamingCitations.value = citations
          },
          onIntent: (intent) => {
            streamingIntent.value = intent
          },
          onDone: (messageId) => {
            // 添加助手消息到列表
            const assistantMessage: PDFChatMessage = {
              id: messageId,
              session_id: currentSessionId.value!,
              role: 'assistant',
              content: streamingContent.value,
              references: [],
              citations: streamingCitations.value,
              timestamp: new Date().toISOString()
            }
            messages.value.push(assistantMessage)

            // 重置流式状态
            streamingContent.value = ''
            streamingCitations.value = []
            streamingIntent.value = ''
          },
          onError: (errorMsg) => {
            error.value = errorMsg
          }
        }
      )
    } catch (e) {
      error.value = e instanceof Error ? e.message : '发送消息失败'
      throw e
    } finally {
      isStreaming.value = false
    }
  }

  // 删除会话
  async function deleteSession(sessionId: string) {
    try {
      await pdfChatApi.deleteSession(sessionId)

      // 从列表中移除
      sessions.value = sessions.value.filter(s => s.id !== sessionId)

      // 如果删除的是当前会话，清空状态
      if (currentSession.value?.id === sessionId) {
        currentSession.value = null
        messages.value = []
      }
    } catch (e) {
      error.value = e instanceof Error ? e.message : '删除会话失败'
      throw e
    }
  }

  // 清空消息
  async function clearMessages() {
    if (!currentSessionId.value) return

    try {
      await pdfChatApi.clearMessages(currentSessionId.value)
      messages.value = []
    } catch (e) {
      error.value = e instanceof Error ? e.message : '清空消息失败'
      throw e
    }
  }

  // 选择会话
  function selectSession(sessionId: string) {
    return fetchSession(sessionId)
  }

  // 清除当前会话
  function clearCurrentSession() {
    currentSession.value = null
    messages.value = []
  }

  // 清除错误
  function clearError() {
    error.value = null
  }

  // 设置当前选区
  function setSelection(selection: SelectionContext) {
    currentSelection.value = selection
  }

  // 清除选区
  function clearSelection() {
    currentSelection.value = null
  }

  return {
    // 状态
    sessions,
    currentSession,
    messages,
    currentSelection,
    isLoading,
    isUploading,
    isStreaming,
    uploadProgress,
    streamingContent,
    streamingCitations,
    streamingIntent,
    error,

    // 计算属性
    hasCurrentSession,
    currentSessionId,

    // 方法
    fetchSessions,
    fetchSession,
    fetchMessages,
    uploadPdf,
    sendMessage,
    deleteSession,
    clearMessages,
    selectSession,
    clearCurrentSession,
    clearError,
    setSelection,
    clearSelection
  }
})
