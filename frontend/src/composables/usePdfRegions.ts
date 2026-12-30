import { computed, onUnmounted, ref, watch, type Ref } from 'vue'
import type { ParseMethod, StructuredRegion } from '@/api/pdfChat'

type Mode = 'native' | 'pymupdf' | 'pix2text' | 'mineru'
type WarningStorage = Pick<Storage, 'getItem' | 'setItem'>
const warningKey = (mode: Mode) => 'paperagent-pdf-warning-hidden:' + mode

export type Region = StructuredRegion & {
  metadata?: { parts?: { bbox: StructuredRegion['bbox']; content: string }[] }
}

const labels: Record<string, string> = {
  native: '轻量分区', pymupdf: '旧版分区', pix2text: 'Pix2Text', mineru: 'MinerU',
}
export function getParseMethodLabel(method: string) {
  return labels[method] || method || '分区方式'
}

interface CachedRegions {
  regions: Region[]
  current_parse_method: Mode | null
  structure_status?: string
}

interface ParseEvent {
  type: 'start' | 'status' | 'pages_done' | 'done' | 'error'
  message?: string
  parsedPages?: number[]
  pages?: number[]
  elements?: Region[]
  done?: number
  total?: number
  cancelled?: boolean
}

// The server emits one JSON data field per SSE message. Keep partial UTF-8
// characters and split lines intact when a network packet ends mid-message.
async function readEvents(response: Response, receive: (data: ParseEvent) => void) {
  if (!response.body) throw new Error('无法读取分区结果')
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let finished = false
  try {
    while (!finished) {
      const { value, done } = await reader.read()
      buffer += decoder.decode(value, { stream: !done })
      const lines = buffer.split('\n')
      buffer = done ? '' : lines.pop() || ''
      for (const line of lines) {
        if (!line.startsWith('data:')) continue
        const data: ParseEvent = JSON.parse(line.slice(5))
        receive(data)
        if (data.type === 'done') finished = true
      }
      if (done) break
    }
    if (!finished) throw new Error('连接已中断，请重新选择分区方式')
  } finally {
    if (!finished) await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}

export function usePdfRegions(sessionId: () => string, currentPage: Ref<number>, storage?: WarningStorage) {
  const showStructured = ref(false)
  const structuredRegions = ref<Region[]>([])
  const structuredFilter = ref(new Set<string>())
  const selectedRegionId = ref<string | null>(null)
  const hoveredRegion = ref<Region | null>(null)
  const showParseMenu = ref(false)
  const currentParseMethod = ref<Mode | null>(null)
  const runningMethod = ref<Mode | null>(null)
  const pendingParseMethod = ref<Mode | null>(null)
  const parsedPages = ref(new Set<number>())
  const parseStatusText = ref('')
  const parseProgress = ref<{ done: number; total: number } | null>(null)
  const structuredLoading = ref(false)
  const methods = ref<ParseMethod[]>([])
  const parseMethodsChecking = ref(false)
  const reparseLoading = computed(() => runningMethod.value !== null)
  const available = (id: Mode) => methods.value.some(m => m.id === id && m.available)
  const lightMethod = computed<Mode>(() => available('native') ? 'native' : 'pymupdf')
  const options = computed(() => [
    { id: lightMethod.value, icon: 'bolt', description: !available('native')
      ? '兼容旧版服务，使用 PyMuPDF'
      : currentParseMethod.value === 'native'
        ? '点击重新识别整篇论文，优先处理当前页'
        : '利用文字和图形定位，无需下载模型' },
    { id: 'pix2text' as const, icon: 'functions', description: '逐页识别公式和扫描文字' },
    { id: 'mineru' as const, icon: 'grid_view', description: '整篇分析复杂版式与表格' },
  ])
  const byPage = computed(() => {
    const groups = new Map<number, Region[]>()
    for (const item of structuredRegions.value) {
      if (structuredFilter.value.size && !structuredFilter.value.has(item.type)) continue
      if (!groups.has(item.page)) groups.set(item.page, [])
      groups.get(item.page)!.push(item)
    }
    return groups
  })
  const regionTypes = computed(() => [...new Set(structuredRegions.value.map(r => r.type))].sort())
  let active: AbortController | null = null
  let loaded = false

  function resetSelection() {
    selectedRegionId.value = null
    hoveredRegion.value = null
    structuredFilter.value = new Set()
  }

  function cancelReparse() {
    active?.abort()
    active = null
    runningMethod.value = null
    structuredLoading.value = false
    parseProgress.value = null
    parseStatusText.value = ''
    loaded = false
  }

  watch(sessionId, () => {
    cancelReparse()
    resetSelection()
    pendingParseMethod.value = null
    currentParseMethod.value = null
    showStructured.value = showParseMenu.value = false
    structuredRegions.value = []
    parsedPages.value = new Set()
  })
  onUnmounted(cancelReparse)

  async function checkParseMethods() {
    if (parseMethodsChecking.value) return
    parseMethodsChecking.value = true
    try {
      const response = await fetch('/api/pdf-chat/parse-methods')
      if (!response.ok) throw new Error()
      methods.value = (await response.json()).methods || []
    } catch {
      methods.value = []
    } finally {
      parseMethodsChecking.value = false
    }
  }

  async function readCache(url: string, controller: AbortController) {
    const response = await fetch(url + '/structure', { signal: controller.signal })
    if (!response.ok) throw new Error('读取分区失败，请重试')
    const data: CachedRegions = await response.json()
    if (active !== controller) return
    resetSelection()
    structuredRegions.value = data.regions || []
    currentParseMethod.value = data.current_parse_method
    parsedPages.value = new Set(structuredRegions.value.map(r => r.page))
    loaded = true
    return data
  }

  async function openRegions(method?: Mode) {
    if (active) return
    // Only an explicit re-selection requests a refresh. Reopening the
    // overlay and resuming an interrupted document still reuse cached pages.
    const force = method === 'native' && currentParseMethod.value === 'native'
    const controller = new AbortController()
    const url = '/api/pdf-chat/sessions/' + encodeURIComponent(sessionId())
    active = controller
    showParseMenu.value = false
    parseStatusText.value = ''
    structuredLoading.value = true
    try {
      if (!method) {
        const cached = await readCache(url, controller)
        if (!cached) return
        const resumeNative = cached.current_parse_method === 'native'
          && ['partial', 'parsing'].includes(cached.structure_status || '')
        if (cached.regions.length && !resumeNative) return
        if (cached.current_parse_method === 'native' && cached.structure_status === 'completed') return
        if (!methods.value.length) await checkParseMethods()
        if (active !== controller) return
        // An older server may route "auto" to an installed OCR model.
        method = lightMethod.value
        if (!available(method)) throw new Error('未能获取分区方式，请打开菜单重试')
      }

      runningMethod.value = method
      let response: Response
      for (let attempt = 0; ; attempt++) {
        response = await fetch(url + '/reparse', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ method, stream: true, currentPage: currentPage.value, window: 2, force }),
          signal: controller.signal,
        })
        if (response.status !== 409 || attempt >= 3) break
        parseStatusText.value = '正在等待上一次解析结束…'
        await new Promise(resolve => setTimeout(resolve, 1000 + 500 * attempt))
        if (active !== controller) return
      }
      if (active !== controller) return
      if (!response.ok) {
        const data = await response.json().catch(() => ({}))
        throw new Error(data.detail || '解析失败，请重试')
      }
      if (!response.headers.get('content-type')?.includes('text/event-stream')) {
        const result = await response.json()
        if (!result.success) throw new Error(result.error || '解析失败，请重试')
        if (active === controller) await readCache(url, controller)
        return
      }

      const requested = method
      let started = false
      let cachedElements: Region[] = []
      const pages = new Set<number>()
      function activate() {
        if (started) return
        resetSelection()
        currentParseMethod.value = requested
        structuredRegions.value = cachedElements
        parsedPages.value = pages
        started = true
      }
      await readEvents(response, event => {
        if (active !== controller) return
        if (event.type === 'error') throw new Error(event.message || '分区失败')
        if (event.type === 'status') {
          parseStatusText.value = event.message || ''
          return
        }
        parseProgress.value = { done: event.done || 0, total: event.total || 1 }
        if (event.type === 'start') {
          cachedElements = event.elements || []
          event.parsedPages?.forEach(page => pages.add(page))
        } else if (event.type === 'pages_done') {
          // Keep the visible result until another method has real regions.
          if (event.elements?.length || cachedElements.length) activate()
          for (const page of event.pages || []) (started ? parsedPages.value : pages).add(page)
          if (event.elements?.length) structuredRegions.value.push(...event.elements)
          parseStatusText.value = ''
        } else if (event.type === 'done') {
          if (event.cancelled) throw new Error('分区已取消')
          activate()
          loaded = true
          parseStatusText.value = ''
        }
      })
    } catch (error) {
      if (active !== controller) return
      loaded = false
      parseStatusText.value = error instanceof Error ? error.message : '分区失败，请重试'
    } finally {
      if (active === controller) {
        active = null
        runningMethod.value = null
        structuredLoading.value = false
        parseProgress.value = null
      }
    }
  }

  function toggleStructured() {
    showStructured.value = !showStructured.value
    showParseMenu.value = false
    pendingParseMethod.value = null
    if (!showStructured.value) {
      if (active) cancelReparse()
      selectedRegionId.value = null
      hoveredRegion.value = null
    } else if (!loaded) {
      void openRegions()
    }
  }

  function requestReparse(mode: Mode) {
    if (active || !available(mode)) return
    showParseMenu.value = false
    if (mode === 'pix2text' || mode === 'mineru') {
      let dismissed = false
      try { dismissed = (storage ?? localStorage).getItem(warningKey(mode)) === '1' } catch { /* warn by default */ }
      if (!dismissed) {
        pendingParseMethod.value = mode
        return
      }
    }
    void openRegions(mode)
  }

  function confirmDurationWarning(remember = false) {
    const mode = pendingParseMethod.value
    pendingParseMethod.value = null
    if (!mode || !available(mode)) return
    if (remember) {
      try { (storage ?? localStorage).setItem(warningKey(mode), '1') } catch { /* this run only */ }
    }
    void openRegions(mode)
  }

  return {
    showStructured, structuredRegions, selectedRegionId, hoveredRegion, structuredFilter, byPage, regionTypes,
    structuredLoading, showParseMenu, reparseLoading, currentParseMethod, runningMethod, pendingParseMethod,
    parseProgress, parseStatusText, parsedPages, methods, parseMethodsChecking, options, available,
    toggleStructured, checkParseMethods, requestReparse, confirmDurationWarning, cancelReparse,
  }
}
