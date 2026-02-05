import { ref, computed, type Ref } from 'vue'

const STORAGE_KEY = 'pdfchat_system_prompts'

type PromptMap = Record<string, string>

function readMap(): PromptMap {
  if (typeof localStorage === 'undefined') return {}
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw) as PromptMap
    return parsed && typeof parsed === 'object' ? parsed : {}
  } catch {
    return {}
  }
}

function writeMap(map: PromptMap) {
  if (typeof localStorage === 'undefined') return
  localStorage.setItem(STORAGE_KEY, JSON.stringify(map))
}

const promptCache = ref<PromptMap>(readMap())

function persistCache() {
  writeMap(promptCache.value)
}

export function getPdfChatSystemPrompt(sessionId: string): string {
  if (!sessionId) return ''
  return promptCache.value[sessionId] || ''
}

export function setPdfChatSystemPrompt(sessionId: string, prompt: string) {
  if (!sessionId) return
  const value = prompt.trim()
  if (value) {
    promptCache.value = { ...promptCache.value, [sessionId]: prompt }
  } else {
    const { [sessionId]: _omit, ...rest } = promptCache.value
    promptCache.value = rest
  }
  persistCache()
}

export function usePdfChatSystemPrompt(sessionId: Ref<string | null | undefined>) {
  const systemPrompt = computed({
    get() {
      const id = sessionId.value
      return id ? getPdfChatSystemPrompt(id) : ''
    },
    set(value: string) {
      const id = sessionId.value
      if (!id) return
      setPdfChatSystemPrompt(id, value)
    },
  })

  return { systemPrompt }
}
