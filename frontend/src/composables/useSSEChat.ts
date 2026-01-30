import { ref, shallowRef } from 'vue'
import type { ChatEvent, SelectionContext, ChatMessage } from '@/api/pdfChat'
import { useProvidersStore } from '@/stores/providers'

export interface UseSSEChatOptions {
  onChunk?: (content: string) => void
  onCitations?: (citations: unknown) => void
  onIntent?: (intent: string) => void
  onDone?: (messageId: string) => void
  onError?: (error: string) => void
}

export function useSSEChat(sessionId: ref<string>, options: UseSSEChatOptions = {}) {
  const isStreaming = ref(false)
  const currentResponse = ref('')
  const error = ref<string | null>(null)
  const messages = shallowRef<ChatMessage[]>([])
  const abortController = shallowRef<AbortController | null>(null)
  const providersStore = useProvidersStore()

  /**
   * Send a message and stream the response
   */
  async function sendMessage(message: string, selection?: SelectionContext) {
    if (!sessionId.value || isStreaming.value) return

    isStreaming.value = true
    currentResponse.value = ''
    error.value = null

    // Add user message to list
    const userMessage: ChatMessage = {
      id: `temp-${Date.now()}`,
      session_id: sessionId.value,
      role: 'user',
      content: message,
      references: [],
      timestamp: new Date().toISOString(),
    }
    messages.value = [...messages.value, userMessage]

    // Create abort controller for cancellation
    abortController.value = new AbortController()

    // Get current model selection and provider config
    const activeModel = providersStore.activeModel
    const provider = providersStore.currentProvider

    try {
      const response = await fetch(`/api/pdf-chat/sessions/${sessionId.value}/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message,
          selection,
          provider_id: activeModel?.providerId || null,
          model_id: activeModel?.modelId || null,
          // Send full provider config so backend can create adapter directly
          provider_type: provider?.type || null,
          api_host: provider?.apiHost || null,
          api_key: provider?.apiKey || null,
        }),
        signal: abortController.value.signal,
      })

      if (!response.ok) {
        throw new Error(`Request failed: ${response.status}`)
      }

      const reader = response.body?.getReader()
      if (!reader) {
        throw new Error('Response body is not readable')
      }

      const decoder = new TextDecoder()
      let buffer = ''
      let messageId = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break

        buffer += decoder.decode(value, { stream: true })

        // Parse SSE events
        const lines = buffer.split('\n')
        buffer = lines.pop() || ''

        for (const line of lines) {
          if (line.startsWith('data: ')) {
            const data = line.slice(6).trim()
            if (!data) continue

            try {
              const event = JSON.parse(data) as ChatEvent

              switch (event.type) {
                case 'chunk':
                  currentResponse.value += event.content || ''
                  options.onChunk?.(event.content || '')
                  break

                case 'citations':
                  options.onCitations?.(event.data)
                  break

                case 'intent':
                  options.onIntent?.(event.content || '')
                  break

                case 'done':
                  messageId = event.message_id || `msg-${Date.now()}`
                  options.onDone?.(messageId)
                  break

                case 'error':
                  throw new Error(event.content || 'Unknown error')
              }
            } catch (e) {
              if (e instanceof SyntaxError) continue // Skip malformed JSON
              throw e
            }
          }
        }
      }

      // Add assistant message to list
      const assistantMessage: ChatMessage = {
        id: messageId,
        session_id: sessionId.value,
        role: 'assistant',
        content: currentResponse.value,
        references: [],
        timestamp: new Date().toISOString(),
      }
      messages.value = [...messages.value, assistantMessage]

    } catch (e) {
      if (e instanceof Error && e.name === 'AbortError') {
        // Request was cancelled
        error.value = 'Request cancelled'
      } else {
        error.value = e instanceof Error ? e.message : 'Unknown error'
        options.onError?.(error.value)
      }
    } finally {
      isStreaming.value = false
      abortController.value = null
    }
  }

  /**
   * Cancel the current streaming request
   */
  function cancelStream() {
    if (abortController.value) {
      abortController.value.abort()
      abortController.value = null
    }
  }

  /**
   * Clear all messages
   */
  function clearMessages() {
    messages.value = []
    currentResponse.value = ''
    error.value = null
  }

  /**
   * Load message history from API
   */
  async function loadMessages() {
    if (!sessionId.value) return

    try {
      const response = await fetch(`/api/pdf-chat/sessions/${sessionId.value}/messages`)
      if (response.ok) {
        const data = await response.json()
        messages.value = data.messages || []
      }
    } catch (e) {
      console.error('Failed to load messages:', e)
    }
  }

  return {
    // State
    isStreaming,
    currentResponse,
    error,
    messages,

    // Actions
    sendMessage,
    cancelStream,
    clearMessages,
    loadMessages,
  }
}
