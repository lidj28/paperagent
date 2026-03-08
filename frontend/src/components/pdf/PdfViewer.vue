<script setup lang="ts">
/**
 * PdfViewer - PDF.js based viewer with text selection and floating popup
 *
 * Renders PDF pages via canvas + text layer for native text selection.
 * Shows a floating selection popup with quick actions on text select.
 * Supports Ctrl+scroll zoom, PDF outline/TOC sidebar.
 */
import { ref, computed, watch, onMounted, onUnmounted, nextTick } from 'vue'
import { getPdfUrl, type SessionDetail, type SelectionContext, fetchRegionImageBase64 } from '@/api/pdfChat'
import { usePdfRenderer, type PdfOutlineItem } from '@/composables/usePdfRenderer'
import SelectionToolbar from '@/components/pdf-chat/viewer/SelectionToolbar.vue'
import OutlineNode from '@/components/pdf-chat/viewer/OutlineNode.vue'

const props = defineProps<{
  session: SessionDetail
  /** Persistent selection contexts (quotes) — used to render highlight overlays */
  selectionContexts?: SelectionContext[]
  /** Historical highlights from all past messages — rendered in a different color */
  historyHighlights?: SelectionContext[]
}>()

const emit = defineEmits<{
  quickAction: [type: string, prompt?: string]
  selectionChange: [selection: SelectionContext | null]
}>()

// PDF.js renderer
const {
  totalPages,
  currentPage,
  scale,
  scalePercent,
  isLoading,
  loadError,
  pages,
  loadDocument,
  renderPage,
  invalidateRenders,
  zoomIn,
  zoomOut,
  resetZoom,
  getOutline,
  goToPage,
} = usePdfRenderer()

// DOM refs
const viewerContainer = ref<HTMLDivElement | null>(null)
const pageRefs = ref<Map<number, { canvas: HTMLCanvasElement; textLayer: HTMLDivElement }>>(new Map())

// Selection popup state
const showPopup = ref(false)
const popupPos = ref({ x: 0, y: 0 })
const selectedText = ref('')
const selectedPage = ref(0)
const popupBelow = ref(false)

// Highlight regions for quoted text (temporary, before quote is confirmed)
interface HighlightRegion {
  page: number
  rects: { left: number; top: number; width: number; height: number }[]
}
const pendingHighlight = ref<HighlightRegion | null>(null)

// Quick actions toolbar
const showToolbar = ref(false)

// Outline / TOC
const outlineItems = ref<PdfOutlineItem[]>([])
const showOutline = ref(false)

// Structured content regions
interface StructuredRegion {
  id: string
  page: number
  type: 'figure' | 'table' | 'formula' | 'heading' | 'text' | 'code' | 'caption'
  label: string
  bbox: { x: number; y: number; w: number; h: number }
  content?: string
  html?: string
  latex?: string
  confidence: number
}
const structuredRegions = ref<StructuredRegion[]>([])
const showStructured = ref(false)
const structuredLoading = ref(false)
const structuredFetched = ref(false)
const structureEnabled = ref(false)
// Element type filter: empty = show all
const structuredFilter = ref<Set<string>>(new Set())
// Currently selected structured region
const selectedRegionId = ref<string | null>(null)
// Show/hide region labels
const showRegionLabels = ref(localStorage.getItem('paperagent-show-region-labels') !== 'false')
// Hover tooltip
const hoveredRegion = ref<StructuredRegion | null>(null)
const tooltipPos = ref({ x: 0, y: 0 })
// Parse mode
const showParseMenu = ref(false)
const reparseLoading = ref(false)
const currentParseMethod = ref<string | null>(null)
const pix2textAvailable = ref(false)
const mineruAvailable = ref(false)
const autoTarget = ref('pymupdf')
// Track if parse methods availability has been fetched (to avoid showing stale data)
const parseMethodsChecked = ref(false)
const parseMethodsChecking = ref(false)
// Page-level parse completion tracking
const parsedPages = ref<Set<number>>(new Set())
// Duration warning dialog
const showDurationWarning = ref(false)
const pendingParseMethod = ref<string | null>(null)
const dontShowDurationWarning = ref(localStorage.getItem('paperagent-no-duration-warn') === 'true')
// SSE 解析进度
const parseProgress = ref<{ done: number; total: number } | null>(null)
// 状态提示文字（告知用户当前操作）
const parseStatusText = ref('')
// FIX: AbortController 用于取消进行中的 reparse 请求
let reparseAbortController: AbortController | null = null

// Guard: prevent click from dismissing a popup that was just shown by mouseup
let popupJustShown = false

// Zoom debounce
let zoomDebounceTimer: ReturnType<typeof setTimeout> | null = null

// SSE: track whether new data has started arriving (for smooth region replacement)
let sseFirstBatchReceived = false

// Track which session a reparse belongs to
let reparseSessionId: string | null = null

// Page input for navigation
const pageInput = ref('')

const pdfUrl = computed(() => getPdfUrl(props.session.id))

// Load document when session changes
watch(() => props.session.id, async () => {
  // 取消进行中的 reparse SSE
  if (reparseAbortController) {
    reparseAbortController.abort()
    reparseAbortController = null
  }
  reparseSessionId = null
  reparseLoading.value = false
  parseProgress.value = null
  parseStatusText.value = ''
  structureEnabled.value = false
  currentParseMethod.value = ''  // 重置解析方法（新 session 可能没有解析过）
  showPopup.value = false
  showToolbar.value = false
  showOutline.value = false
  showStructured.value = false
  structuredFetched.value = false
  structuredRegions.value = []
  structuredFilter.value = new Set()
  parsedPages.value = new Set()
  selectedRegionId.value = null
  hoveredRegion.value = null
  outlineItems.value = []
  pageRefs.value.clear()
  await loadDocument(pdfUrl.value)
  outlineItems.value = await getOutline()
  await nextTick()
  renderVisiblePages()
}, { immediate: false })

onMounted(async () => {
  await loadDocument(pdfUrl.value)
  outlineItems.value = await getOutline()
  await nextTick()
  renderVisiblePages()
  // 预加载解析方法可用性
  checkParseMethods()
})

// Re-render visible pages when scale changes (debounced)
watch(scale, () => {
  invalidateRenders()
  if (zoomDebounceTimer) clearTimeout(zoomDebounceTimer)
  zoomDebounceTimer = setTimeout(() => {
    nextTick(() => renderVisiblePages())
  }, 150)
})

onUnmounted(() => {
  if (zoomDebounceTimer) clearTimeout(zoomDebounceTimer)
  // FIX: 组件卸载时取消进行中的 reparse
  if (reparseAbortController) {
    reparseAbortController.abort()
    reparseAbortController = null
  }
})

/**
 * Register page DOM elements for rendering
 */
function setPageRef(pageNum: number, el: HTMLDivElement | null) {
  if (!el) {
    pageRefs.value.delete(pageNum)
    return
  }
  const canvas = el.querySelector('canvas') as HTMLCanvasElement
  const textLayer = el.querySelector('.textLayer') as HTMLDivElement
  if (canvas && textLayer) {
    pageRefs.value.set(pageNum, { canvas, textLayer })
  }
}

/**
 * Render pages that are visible in the scroll viewport
 */
function renderVisiblePages() {
  if (!viewerContainer.value) return
  const container = viewerContainer.value
  const scrollTop = container.scrollTop
  const viewHeight = container.clientHeight
  const viewBottom = scrollTop + viewHeight

  // Find visible pages by checking each page element position
  for (const [pageNum, refs] of pageRefs.value.entries()) {
    const pageEl = refs.canvas.parentElement
    if (!pageEl) continue

    const pageTop = pageEl.offsetTop
    const pageBottom = pageTop + pageEl.offsetHeight

    // Check if page is in or near viewport (with 500px buffer)
    const isVisible = pageBottom > (scrollTop - 500) && pageTop < (viewBottom + 500)

    if (isVisible) {
      const pageInfo = pages.value.find(p => p.pageNumber === pageNum)
      if (!pageInfo?.rendered) {
        renderPage(pageNum, refs.canvas, refs.textLayer)
      }
    }
  }
}

/**
 * Handle scroll for lazy rendering and current page tracking
 */
function handleScroll() {
  renderVisiblePages()
  updateCurrentPage()
}

/**
 * Track which page is most visible in viewport
 */
function updateCurrentPage() {
  if (!viewerContainer.value) return
  const container = viewerContainer.value
  const scrollCenter = container.scrollTop + container.clientHeight / 2

  for (const [pageNum, refs] of pageRefs.value.entries()) {
    const pageEl = refs.canvas.parentElement
    if (!pageEl) continue
    const pageTop = pageEl.offsetTop
    const pageBottom = pageTop + pageEl.offsetHeight
    if (scrollCenter >= pageTop && scrollCenter < pageBottom) {
      currentPage.value = pageNum
      break
    }
  }
}

/**
 * Scroll to a specific page
 */
function scrollToPage(page: number) {
  goToPage(page)
  const pageEl = viewerContainer.value?.querySelector(`[data-page="${page}"]`) as HTMLElement
  if (pageEl) {
    pageEl.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
}

/**
 * Handle page input enter
 */
function handlePageInput() {
  const num = parseInt(pageInput.value)
  if (!isNaN(num) && num >= 1 && num <= totalPages.value) {
    scrollToPage(num)
  }
  pageInput.value = ''
}

/**
 * Ctrl+scroll wheel zoom
 */
function handleWheel(event: WheelEvent) {
  if (!event.ctrlKey && !event.metaKey) return
  event.preventDefault()
  if (event.deltaY < 0) {
    zoomIn()
  } else if (event.deltaY > 0) {
    zoomOut()
  }
}

/**
 * Outline navigation: scroll to a page from outline entry
 */
function handleOutlineClick(item: PdfOutlineItem) {
  if (item.pageNum > 0) {
    scrollToPage(item.pageNum)
  }
  // Keep outline open for further navigation
}

/**
 * Handle text selection in the text layer
 */
function handleMouseUp(_event: MouseEvent) {
  const selection = window.getSelection()
  if (!selection || selection.isCollapsed || !selection.toString().trim()) {
    return
  }

  const text = selection.toString().trim()
  if (!text) return

  // Clean up text: remove zero-width chars, fix hyphenated breaks, collapse whitespace
  selectedText.value = text
    .replace(/[\u200B\u200C\u200D\uFEFF]/g, '')     // zero-width chars from PDF.js
    .replace(/(\w)-\s*\n\s*(\w)/g, '$1$2')           // hyphenated line breaks
    .replace(/([^\n])\n([^\n])/g, '$1 $2')            // single newline → space
    .replace(/\s{2,}/g, ' ')                          // collapse runs of spaces
    .trim()

  // Determine which page the selection is on
  const anchorNode = selection.anchorNode
  const pageEl = (anchorNode as Element)?.closest?.('[data-page]') ||
                 (anchorNode?.parentElement)?.closest?.('[data-page]')
  if (pageEl) {
    selectedPage.value = parseInt(pageEl.getAttribute('data-page') || '1')
  }

  // Position popup near selection — capture geometry before clearing native selection
  const range = selection.getRangeAt(0)
  const rect = range.getBoundingClientRect()
  const containerRect = viewerContainer.value?.getBoundingClientRect()

  // Save highlight rects from current selection before clearing
  saveSelectionHighlight()

  // Clear native selection immediately to suppress browser popups (Edge Copilot etc.)
  window.getSelection()?.removeAllRanges()

  if (containerRect) {
    const x = rect.left - containerRect.left + rect.width / 2
    const y = rect.top - containerRect.top
    // Show above selection if enough room, otherwise below
    const popupHeight = 40 // approximate popup height
    if (y > popupHeight + 8) {
      popupPos.value = { x, y: y - 8 }
      popupBelow.value = false
    } else {
      popupPos.value = { x, y: rect.bottom - containerRect.top + 8 }
      popupBelow.value = true
    }
  }

  showPopup.value = true
  popupJustShown = true
  requestAnimationFrame(() => { popupJustShown = false })
}

/**
 * Popup action handlers
 */
function handleQuote() {
  if (!selectedText.value) return
  const hl = pendingHighlight.value
  emit('selectionChange', {
    text: selectedText.value,
    type: 'text',
    page: selectedPage.value - 1, // 0-indexed
    highlightRects: hl ? hl.rects : undefined,
    captureScale: hl ? scale.value : undefined,
  })
  pendingHighlight.value = null
  showPopup.value = false
}

function handleQuickActionFromPopup(action: string) {
  if (!selectedText.value) return
  // First set the selection context with highlight rects
  const hl = pendingHighlight.value
  emit('selectionChange', {
    text: selectedText.value,
    type: 'text',
    page: selectedPage.value - 1,
    highlightRects: hl ? hl.rects : undefined,
    captureScale: hl ? scale.value : undefined,
  })
  pendingHighlight.value = null
  // Then emit the quick action
  const prompts: Record<string, string> = {
    explain: `请解释以下内容：\n"${selectedText.value}"`,
    translate: `请将以下内容翻译为中文：\n"${selectedText.value}"`,
    summarize: `请总结以下内容的要点：\n"${selectedText.value}"`,
  }
  emit('quickAction', action, prompts[action] || selectedText.value)
  showPopup.value = false
}

function handleCopy() {
  if (!selectedText.value) return
  navigator.clipboard.writeText(selectedText.value)
  showPopup.value = false
}

function handleToolbarAction(type: string, prompt?: string) {
  emit('quickAction', type, prompt)
  showToolbar.value = false
}

/**
 * Merge highlight rects into continuous visual rows.
 * - Rects on the same line (similar top) are merged horizontally.
 * - Gaps between rows are closed so rects touch seamlessly.
 * - Middle lines of multi-line selections use full row width.
 * - Returns rects tagged with position info for border rendering.
 */
function mergeHighlightRects(rects: HighlightRegion['rects']): HighlightRegion['rects'] {
  if (rects.length <= 1) return rects

  // Group rects into rows by similar vertical position (within half line height)
  const sorted = [...rects].sort((a, b) => a.top - b.top || a.left - b.left)
  const rows: HighlightRegion['rects'][] = []
  let currentRow: HighlightRegion['rects'] = [sorted[0]]

  for (let i = 1; i < sorted.length; i++) {
    const r = sorted[i]
    const prevTop = currentRow[0].top
    const prevHeight = currentRow[0].height
    // Same row if vertical overlap is significant
    if (Math.abs(r.top - prevTop) < prevHeight * 0.5) {
      currentRow.push(r)
    } else {
      rows.push(currentRow)
      currentRow = [r]
    }
  }
  rows.push(currentRow)

  // Merge each row into a single rect
  const merged: HighlightRegion['rects'] = rows.map(row => {
    const minLeft = Math.min(...row.map(r => r.left))
    const maxRight = Math.max(...row.map(r => r.left + r.width))
    const minTop = Math.min(...row.map(r => r.top))
    const maxBottom = Math.max(...row.map(r => r.top + r.height))
    return {
      left: minLeft,
      top: minTop,
      width: maxRight - minLeft,
      height: maxBottom - minTop,
    }
  })

  // For multi-line selections, extend middle lines to full width
  if (merged.length >= 3) {
    const fullLeft = Math.min(...merged.map(r => r.left))
    const fullRight = Math.max(...merged.map(r => r.left + r.width))
    for (let i = 1; i < merged.length - 1; i++) {
      merged[i].left = fullLeft
      merged[i].width = fullRight - fullLeft
    }
  }

  // Close vertical gaps: make each row touch the next seamlessly
  for (let i = 0; i < merged.length - 1; i++) {
    const currentBottom = merged[i].top + merged[i].height
    const nextTop = merged[i + 1].top
    if (nextTop > currentBottom) {
      // Extend current row down to meet next row (no gap)
      merged[i].height = nextTop - merged[i].top
    } else if (nextTop < currentBottom) {
      // Rows overlap: extend current row to cover the overlap seamlessly
      // and adjust next row to start where current row ends
      const overlap = currentBottom - nextTop
      merged[i + 1].top = currentBottom
      merged[i + 1].height = Math.max(0, merged[i + 1].height - overlap)
    }
  }

  // Filter out zero-height rects that may result from overlap adjustment
  return merged.filter(r => r.height > 0)
}

/**
 * Save current selection as highlight overlay
 */
function saveSelectionHighlight() {
  const selection = window.getSelection()
  if (!selection || selection.rangeCount === 0) return

  const range = selection.getRangeAt(0)
  const clientRects = range.getClientRects()

  // Find which page the selection is on
  const pageNum = selectedPage.value
  const pageEl = viewerContainer.value?.querySelector(`[data-page="${pageNum}"]`) as HTMLElement
  if (!pageEl) return
  const pageRect = pageEl.getBoundingClientRect()

  const rawRects: HighlightRegion['rects'] = []
  for (let i = 0; i < clientRects.length; i++) {
    const r = clientRects[i]
    if (r.width < 1 || r.height < 1) continue // skip degenerate rects
    rawRects.push({
      left: r.left - pageRect.left,
      top: r.top - pageRect.top,
      width: r.width,
      height: r.height,
    })
  }

  // Merge and connect rects to form a continuous visual block
  const rects = mergeHighlightRects(rawRects)

  if (rects.length) {
    pendingHighlight.value = { page: pageNum, rects }
  }
}

/**
 * Get highlights for a specific page from persistent selectionContexts
 */
function getPageHighlights(pageNum: number): HighlightRegion[] {
  const results: HighlightRegion[] = []
  const contexts = props.selectionContexts || []
  for (const ctx of contexts) {
    // page in SelectionContext is 0-indexed, pageNum is 1-indexed
    if (ctx.highlightRects && ctx.highlightRects.length > 0 && (ctx.page ?? -1) + 1 === pageNum) {
      const ratio = ctx.captureScale ? scale.value / ctx.captureScale : 1
      results.push({
        page: pageNum,
        rects: ctx.highlightRects.map(r => ({
          left: r.left * ratio,
          top: r.top * ratio,
          width: r.width * ratio,
          height: r.height * ratio,
        })),
      })
    }
  }
  return results
}

/**
 * Get history highlights for a specific page (from all past messages)
 */
function getPageHistoryHighlights(pageNum: number): HighlightRegion[] {
  const results: HighlightRegion[] = []
  const contexts = props.historyHighlights || []
  for (const ctx of contexts) {
    if (ctx.highlightRects && ctx.highlightRects.length > 0 && (ctx.page ?? -1) + 1 === pageNum) {
      const ratio = ctx.captureScale ? scale.value / ctx.captureScale : 1
      results.push({
        page: pageNum,
        rects: ctx.highlightRects.map(r => ({
          left: r.left * ratio,
          top: r.top * ratio,
          width: r.width * ratio,
          height: r.height * ratio,
        })),
      })
    }
  }
  return results
}

/**
 * Toggle structured content overlay and fetch regions from backend
 */
async function toggleStructured() {
  if (showStructured.value) {
    showStructured.value = false
    selectedRegionId.value = null
    hoveredRegion.value = null
    parseStatusText.value = ''
    parsedPages.value = new Set()
    return
  }

  // 立即进入结构化模式，让 UI 响应更即时
  showStructured.value = true

  if (!structuredFetched.value) {
    parseStatusText.value = '正在加载结构数据...'
    await fetchStructuredRegions()
    parseStatusText.value = ''
  }
}

/**
 * Handle click on structured region
 */
async function handleStructuredClick(region: StructuredRegion) {
  // Toggle selection
  if (selectedRegionId.value === region.id) {
    selectedRegionId.value = null
    return
  }
  selectedRegionId.value = region.id

  // Build content to send to chat — prefer rich content, fallback to text, then label
  let text = ''
  if (region.type === 'table') {
    // Prefer markdown content for table references
    text = region.content || region.html || region.label || ''
  } else if (region.type === 'formula') {
    text = region.latex ? `$$${region.latex}$$` : (region.content || '')
  } else if (region.type === 'figure' || region.type === 'caption') {
    text = region.content || region.label || ''
  } else {
    text = region.content || ''
  }
  // Final fallback: only use type placeholder if nothing meaningful was found
  if (!text || text === region.type) {
    text = `[${region.type}: p.${region.page}]`
  }

  // Convert region bbox (percentage-based) to pixel highlight rects for persistent highlighting
  const pageEl = viewerContainer.value?.querySelector(`[data-page="${region.page}"]`) as HTMLElement
  let highlightRects: { left: number; top: number; width: number; height: number }[] | undefined
  let captureScale: number | undefined
  if (pageEl) {
    const pw = pageEl.clientWidth
    const ph = pageEl.clientHeight
    highlightRects = [{
      left: region.bbox.x * pw,
      top: region.bbox.y * ph,
      width: region.bbox.w * pw,
      height: region.bbox.h * ph,
    }]
    captureScale = scale.value
  }

  // For figure regions, fetch cropped image as base64
  // For table regions in standard mode, use markdown text directly (no screenshot)
  let regionImageBase64: string | undefined
  const isTable = region.type === 'table'
  if ((region.type === 'figure' || (isTable)) && region.bbox) {
    // Tables: skip image fetch, use markdown content directly
    if (!isTable) {
      try {
        const bbox = [
          region.bbox.x,
          region.bbox.y,
          region.bbox.x + region.bbox.w,
          region.bbox.y + region.bbox.h,
        ]
        regionImageBase64 = await fetchRegionImageBase64(
          props.session.id,
          region.page,
          bbox,
        )
      } catch (e) {
        console.warn('[PdfViewer] Failed to fetch region image:', e)
      }
    }
  }

  emit('selectionChange', {
    text,
    type: 'element',
    page: region.page - 1,
    bbox: [region.bbox.x, region.bbox.y, region.bbox.x + region.bbox.w, region.bbox.y + region.bbox.h],
    highlightRects,
    captureScale,
    regionImageBase64,
    elementType: region.type,
  })
}

/**
 * Get structured regions for a specific page
 */
function getPageStructuredRegions(pageNum: number) {
  let regions = structuredRegions.value.filter(r => r.page === pageNum)
  // Apply type filter if active
  if (structuredFilter.value.size > 0) {
    regions = regions.filter(r => structuredFilter.value.has(r.type))
  }
  return regions
}

/** Toggle region label visibility */
function toggleRegionLabels() {
  showRegionLabels.value = !showRegionLabels.value
  localStorage.setItem('paperagent-show-region-labels', String(showRegionLabels.value))
}

/** Toggle a type in the filter set */
function toggleStructuredFilter(type: string) {
  const newFilter = new Set(structuredFilter.value)
  if (newFilter.has(type)) {
    newFilter.delete(type)
  } else {
    newFilter.add(type)
  }
  structuredFilter.value = newFilter
}

/** Get unique element types present in the regions */
function getAvailableTypes(): string[] {
  const types = new Set(structuredRegions.value.map(r => r.type))
  return Array.from(types).sort()
}

/** Handle hover on structured region (for tooltip) */
function handleRegionMouseEnter(region: StructuredRegion, event: MouseEvent) {
  hoveredRegion.value = region
  const containerRect = viewerContainer.value?.getBoundingClientRect()
  if (containerRect) {
    tooltipPos.value = {
      x: event.clientX - containerRect.left,
      y: event.clientY - containerRect.top - 10,
    }
  }
}

function handleRegionMouseLeave() {
  hoveredRegion.value = null
}

/** Fetch available parse methods on demand */
async function checkParseMethods() {
  // Avoid redundant checks
  if (parseMethodsChecking.value) return
  parseMethodsChecking.value = true
  try {
    const resp = await fetch('/api/pdf-chat/parse-methods')
    if (resp.ok) {
      const data = await resp.json()
      const methods = data.methods || []
      const p2t = methods.find((m: any) => m.id === 'pix2text')
      pix2textAvailable.value = p2t?.available || false
      const mineru = methods.find((m: any) => m.id === 'mineru')
      mineruAvailable.value = mineru?.available || false
      autoTarget.value = data.auto_target || 'pymupdf'
      parseMethodsChecked.value = true
    }
  } catch { /* ignore */ } finally {
    parseMethodsChecking.value = false
  }
}

/** Re-parse with a specific method — with duration warning for slow modes */
function requestReparse(method: string) {
  if ((method === 'pix2text' || method === 'mineru') && !dontShowDurationWarning.value) {
    pendingParseMethod.value = method
    showDurationWarning.value = true
    showParseMenu.value = false
    return
  }
  handleReparse(method)
}

/** Confirm duration warning */
function confirmDurationWarning() {
  showDurationWarning.value = false
  if (pendingParseMethod.value) {
    handleReparse(pendingParseMethod.value)
    pendingParseMethod.value = null
  }
}

/** Cancel duration warning */
function cancelDurationWarning() {
  showDurationWarning.value = false
  pendingParseMethod.value = null
}

/** Toggle "don't show again" for duration warning */
function toggleDontShowWarning() {
  dontShowDurationWarning.value = !dontShowDurationWarning.value
  localStorage.setItem('paperagent-no-duration-warn', String(dontShowDurationWarning.value))
}

/** Re-parse with a specific method (支持 SSE 渐进解析) */
async function handleReparse(method: string, useStream = true) {
  showParseMenu.value = false
  // FIX: 取消进行中的 reparse 请求，允许切换解析方法
  if (reparseAbortController) {
    reparseAbortController.abort()
    reparseAbortController = null
  }
  reparseSessionId = props.session.id
  reparseLoading.value = true
  structuredFetched.value = false
  selectedRegionId.value = null
  parsedPages.value = new Set()
  parseProgress.value = null
  parseStatusText.value = ''

  const controller = new AbortController()
  reparseAbortController = controller

  // FIX: 409 重试逻辑
  const MAX_RETRIES = 3

  try {
    for (let attempt = 0; attempt <= MAX_RETRIES; attempt++) {
      if (controller.signal.aborted) break

      if (attempt > 0) {
        // 重试前等待，递增延迟
        await new Promise(r => setTimeout(r, 1000 + (attempt - 1) * 500))
        if (controller.signal.aborted) break
      }

      const resp = await fetch(`/api/pdf-chat/sessions/${props.session.id}/reparse`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          method,
          stream: useStream,
          currentPage: currentPage.value,
          window: 2,
        }),
        signal: controller.signal,
      })

      // FIX: 处理 409（会话锁忙），重试
      if (resp.status === 409 && attempt < MAX_RETRIES) {
        parseStatusText.value = `等待上次解析完成... (重试 ${attempt + 1}/${MAX_RETRIES})`
        console.warn(`[PdfViewer] Reparse busy (409), retry ${attempt + 1}/${MAX_RETRIES}`)
        continue
      }

      // 检查是否是 SSE 流式响应
      const contentType = resp.headers.get('content-type') || ''
      if (contentType.includes('text/event-stream')) {
        // SSE 流式处理
        const reader = resp.body?.getReader()
        const decoder = new TextDecoder()

        if (!reader) {
          throw new Error('无法读取响应流')
        }

        let buffer = ''
        while (true) {
          const { done, value } = await reader.read()
          if (done) break

          buffer += decoder.decode(value, { stream: true })
          const lines = buffer.split('\n')
          buffer = lines.pop() || '' // 保留不完整的行

          for (const line of lines) {
            if (!line.startsWith('data: ')) continue
            try {
              const event = JSON.parse(line.slice(6))
              handleSSEEvent(event, method)
            } catch { /* ignore parse error */ }
          }
        }

        // 处理剩余的 buffer
        if (buffer.startsWith('data: ')) {
          try {
            const event = JSON.parse(buffer.slice(6))
            handleSSEEvent(event, method)
          } catch { /* ignore */ }
        }

      } else if (resp.ok) {
        // JSON 响应（缓存命中或非流式）
        const data = await resp.json()
        if (data.success) {
          parseStatusText.value = ''
          currentParseMethod.value = data.method || method
          await fetchStructuredRegions()
          showStructured.value = true
        }
      } else {
        const errText = await resp.text().catch(() => '')
        parseStatusText.value = `解析失败: HTTP ${resp.status}`
        console.error(`[PdfViewer] Reparse failed: HTTP ${resp.status}`, errText)
      }

      break // 成功或非 409 错误，跳出重试循环
    }
  } catch (err: any) {
    if (err?.name !== 'AbortError') {
      parseStatusText.value = '解析请求失败'
      console.error('[PdfViewer] Reparse failed:', err)
    }
  } finally {
    if (reparseAbortController === controller) {
      reparseAbortController = null
    }
    reparseLoading.value = false
    parseProgress.value = null
    // 3 秒后自动清除状态文字
    if (parseStatusText.value) {
      setTimeout(() => { parseStatusText.value = '' }, 3000)
    }
  }
}

/** 处理 SSE 事件 */
function handleSSEEvent(event: any, method: string) {
  // 忽略旧 session 的 SSE 事件
  if (reparseSessionId && reparseSessionId !== props.session.id) {
    return
  }
  switch (event.type) {
    case 'start':
      sseFirstBatchReceived = false
      parseProgress.value = { done: event.done || 0, total: event.total || 1 }
      parseStatusText.value = event.methodLabel
        ? `${event.methodLabel} — 准备解析...`
        : `正在解析 (${getParseMethodLabel(method)})...`
      break

    case 'pages_done':
      if (!sseFirstBatchReceived) {
        sseFirstBatchReceived = true
        structuredRegions.value = []
      }
      if (event.elements && Array.isArray(event.elements)) {
        mergeStructuredElements(event.elements)
        // Track parsed pages
        for (const elem of event.elements) {
          if (elem.page) parsedPages.value.add(elem.page)
        }
      }
      parseProgress.value = { done: event.done || 0, total: event.total || 1 }
      parseStatusText.value = `正在解析 ${event.done || 0}/${event.total || '?'} 页...`
      if (!showStructured.value) {
        showStructured.value = true
        structuredFetched.value = true
      }
      break

    case 'done':
      currentParseMethod.value = event.method || method
      parseProgress.value = null
      structuredFetched.value = true
      sseFirstBatchReceived = false
      parseStatusText.value = event.cancelled
        ? '解析已取消'
        : ''
      break

    case 'error':
      parseStatusText.value = `解析出错: ${event.message || '未知错误'}`
      console.error('[PdfViewer] SSE error:', event.message)
      break
  }
}

/** FIX: 取消进行中的解析 */
function cancelReparse() {
  if (reparseAbortController) {
    reparseAbortController.abort()
    reparseAbortController = null
  }
  parseStatusText.value = '正在取消...'
  // reparseLoading will be set to false in the finally block of handleReparse
}

/** 增量合并结构化元素（按 id 去重） */
function mergeStructuredElements(newElements: any[]) {
  const existingIds = new Set(structuredRegions.value.map(e => e.id))
  for (const elem of newElements) {
    if (existingIds.has(elem.id)) continue
    const elemType = elem.type || 'text'
    const elemContent = elem.content || elem.text || ''
    structuredRegions.value.push({
      id: elem.id,
      page: elem.page,
      type: elemType,
      label: (elem.label && elem.label !== elemType) ? elem.label : (elemContent ? elemContent.slice(0, 60) : elemType),
      bbox: elem.bbox || { x: 0, y: 0, w: 0, h: 0 },
      content: elemContent,
      html: elem.html || null,
      latex: elem.latex || null,
      confidence: elem.confidence ?? 1.0,
    })
    existingIds.add(elem.id)
  }
}

/** 获取解析方法显示名称 */
function getParseMethodLabel(method: string): string {
  if (!method) return '未解析'
  const labels: Record<string, string> = {
    pymupdf: '轻量 (PyMuPDF)',
    pix2text: '标准 (Pix2Text)',
    mineru: '高级 (MinerU)',
  }
  return labels[method] || method
}

/** 获取结构化区域数据（不切换显示状态） */
async function fetchStructuredRegions() {
  structuredLoading.value = true
  try {
    const resp = await fetch(`/api/pdf-chat/sessions/${props.session.id}/structure`)
    if (resp.ok) {
      const data = await resp.json()
      structureEnabled.value = data.structure_enabled !== false
      // 设置当前解析方法（仅当有值时更新，避免覆盖默认空值）
      if (data.current_parse_method) {
        currentParseMethod.value = data.current_parse_method
      }
      const regions = (data.regions || []).map((r: any) => {
        const rType = r.type || 'text'
        const rContent = r.content || r.text || ''
        return {
          id: r.id || `r-${r.page}-${r.type}-${Math.random().toString(36).slice(2, 6)}`,
          page: r.page,
          type: rType,
          label: (r.label && r.label !== rType) ? r.label : (rContent ? rContent.slice(0, 60) : rType),
          bbox: r.bbox || { x: 0, y: 0, w: 0, h: 0 },
          content: rContent,
          html: r.html || null,
          latex: r.latex || null,
          confidence: r.confidence ?? 1.0,
        }
      })
      structuredRegions.value = regions
      // Track which pages have been parsed
      parsedPages.value = new Set(regions.map((r: any) => r.page))
    }
    structuredFetched.value = true
  } catch (err) {
    console.error('[PdfViewer] Failed to fetch structured regions:', err)
  } finally {
    structuredLoading.value = false
  }
}

/**
 * Dismiss popup on outside click — but preserve it when there's an active selection
 */
/**
 * Scroll to a specific page and optionally highlight position.
 * Called externally via defineExpose when user clicks "locate" on a quote.
 */
function scrollToHighlight(page: number, rects?: { left: number; top: number; width: number; height: number }[], captureScale?: number) {
  // page is 0-indexed from SelectionContext, convert to 1-indexed
  const pageNum = page + 1
  const container = viewerContainer.value
  if (!container) return

  // Ensure page is rendered first, then scroll
  goToPage(pageNum)
  nextTick(() => {
    renderVisiblePages()
    nextTick(() => {
      const pageEl = container.querySelector(`[data-page="${pageNum}"]`) as HTMLElement
      if (!pageEl) return

      if (rects && rects.length > 0) {
        // Scale rects from capture scale to current scale
        const ratio = captureScale ? scale.value / captureScale : 1
        // Calculate the vertical center of all highlight rects
        const minTop = Math.min(...rects.map(r => r.top)) * ratio
        const maxBottom = Math.max(...rects.map(r => (r.top + r.height))) * ratio
        const highlightCenter = (minTop + maxBottom) / 2
        // Scroll so the highlight center is vertically centered in the viewport
        const targetScroll = pageEl.offsetTop + highlightCenter - container.clientHeight / 2
        container.scrollTo({ top: Math.max(0, targetScroll), behavior: 'smooth' })
      } else {
        pageEl.scrollIntoView({ behavior: 'smooth', block: 'start' })
      }

      // Flash only the specific highlight rects being located (after scroll settles)
      setTimeout(() => {
        const allRects = pageEl.querySelectorAll('.highlight-layer .highlight-rect')
        if (rects && rects.length > 0) {
          const ratio = captureScale ? scale.value / captureScale : 1
          // Build a set of expected positions (rounded to 1dp) for matching
          const expected = new Set(rects.map(r =>
            `${(r.left * ratio).toFixed(1)},${(r.top * ratio).toFixed(1)}`
          ))
          allRects.forEach(el => {
            const htmlEl = el as HTMLElement
            const key = `${parseFloat(htmlEl.style.left).toFixed(1)},${parseFloat(htmlEl.style.top).toFixed(1)}`
            if (expected.has(key)) {
              htmlEl.classList.remove('highlight-flash')
              void htmlEl.offsetWidth
              htmlEl.classList.add('highlight-flash')
            }
          })
        } else {
          // Fallback: flash all on the page
          allRects.forEach(el => {
            el.classList.remove('highlight-flash')
            void (el as HTMLElement).offsetWidth
            el.classList.add('highlight-flash')
          })
        }
      }, 400)
    })
  })
}

defineExpose({ scrollToHighlight })

function handleContainerClick(event: MouseEvent) {
  const target = event.target as HTMLElement
  // Don't dismiss if clicking on the popup itself
  if (target.closest('.selection-popup')) return
  // Don't dismiss if popup was just shown by mouseup in the same event cycle
  if (popupJustShown) return
  showPopup.value = false
  // Clear pending highlight when clicking outside (deselecting)
  pendingHighlight.value = null
}
</script>

<template>
  <div class="pdf-viewer" @click="handleContainerClick">
    <!-- Loading Overlay -->
    <div v-if="isLoading" class="loading-overlay">
      <span class="material-symbols-outlined spinning text-cyan" style="font-size: 48px;">sync</span>
      <p class="text-muted" style="margin-top: 12px;">Loading PDF...</p>
    </div>

    <!-- Error State -->
    <div v-else-if="loadError" class="error-overlay">
      <span class="material-symbols-outlined text-red" style="font-size: 48px;">error</span>
      <p style="margin-top: 12px;">Failed to load PDF</p>
      <p class="text-muted" style="font-size: 0.75rem; margin-top: 4px;">{{ loadError }}</p>
      <a :href="pdfUrl" target="_blank" class="btn-cyber" style="margin-top: 16px;">
        <span class="material-symbols-outlined">open_in_new</span>
        Open in Browser
      </a>
    </div>

    <!-- Main content area (outline sidebar + pages) -->
    <div v-else class="viewer-body">
      <!-- Outline / TOC Sidebar -->
      <Transition name="outline">
        <div v-if="showOutline && outlineItems.length" class="outline-sidebar">
          <div class="outline-header">
            <span class="material-symbols-outlined" style="font-size: 16px;">toc</span>
            <span>目录</span>
            <button class="outline-close" @click="showOutline = false">
              <span class="material-symbols-outlined">close</span>
            </button>
          </div>
          <div class="outline-list">
            <OutlineNode
              v-for="(item, idx) in outlineItems"
              :key="idx"
              :item="item"
              :depth="0"
              @navigate="handleOutlineClick"
            />
          </div>
        </div>
      </Transition>

      <!-- PDF Pages Container -->
      <div
        ref="viewerContainer"
        class="pages-container"
        @scroll="handleScroll"
        @mouseup="handleMouseUp"
        @wheel="handleWheel"
        @contextmenu.prevent
      >
        <div
          v-for="pageInfo in pages"
          :key="pageInfo.pageNumber"
          :ref="(el) => setPageRef(pageInfo.pageNumber, el as HTMLDivElement)"
          :data-page="pageInfo.pageNumber"
          class="page-wrapper"
          :style="{
            width: `${pageInfo.width * scale}px`,
            height: `${pageInfo.height * scale}px`,
          }"
        >
          <canvas class="page-canvas" />
          <div class="textLayer" :class="{ hidden: !pageInfo.rendered }" />

          <!-- Page-level parse completion badge -->
          <div v-if="parsedPages.has(pageInfo.pageNumber)" class="page-parsed-badge" :title="`第 ${pageInfo.pageNumber} 页已解析`">
            <span class="material-symbols-outlined">check_circle</span>
          </div>

          <!-- Highlight overlays for quoted text — single isolation layer prevents overlapping blending -->
          <div class="highlight-layer">
            <!-- History highlights (all past message quotes — amber) -->
            <template v-for="(hl, hlIdx) in getPageHistoryHighlights(pageInfo.pageNumber)" :key="`hhl-${hlIdx}`">
              <div class="highlight-group history">
                <div
                  v-for="(rect, rIdx) in hl.rects"
                  :key="`h-${hlIdx}-${rIdx}`"
                  class="highlight-rect history"
                  :style="{
                    left: `${rect.left}px`,
                    top: `${rect.top}px`,
                    width: `${rect.width}px`,
                    height: `${rect.height}px`,
                  }"
                />
              </div>
            </template>
            <!-- Current pending selection highlights (cyan) -->
            <template v-for="(hl, hlIdx) in getPageHighlights(pageInfo.pageNumber)" :key="`hl-${hlIdx}`">
              <div class="highlight-group">
                <div
                  v-for="(rect, rIdx) in hl.rects"
                  :key="`${hlIdx}-${rIdx}`"
                  class="highlight-rect"
                  :style="{
                    left: `${rect.left}px`,
                    top: `${rect.top}px`,
                    width: `${rect.width}px`,
                    height: `${rect.height}px`,
                  }"
                />
              </div>
            </template>
            <!-- Pending selection highlight (preview before quoting) -->
            <template v-if="pendingHighlight && pendingHighlight.page === pageInfo.pageNumber">
              <div class="highlight-group pending">
                <div
                  v-for="(rect, rIdx) in pendingHighlight.rects"
                  :key="`pending-${rIdx}`"
                  class="highlight-rect pending"
                  :style="{
                    left: `${rect.left}px`,
                    top: `${rect.top}px`,
                    width: `${rect.width}px`,
                    height: `${rect.height}px`,
                  }"
                />
              </div>
            </template>
          </div>

          <!-- Structured content overlays (figures/tables/formulas/headings/code) -->
          <template v-if="showStructured">
            <div
              v-for="region in getPageStructuredRegions(pageInfo.pageNumber)"
              :key="`sr-${region.id}`"
              class="structured-region"
              :class="[
                `region-${region.type}`,
                { 'region-selected': selectedRegionId === region.id }
              ]"
              :style="{
                left: `${region.bbox.x * 100}%`,
                top: `${region.bbox.y * 100}%`,
                width: `${region.bbox.w * 100}%`,
                height: `${region.bbox.h * 100}%`,
              }"
              :title="`${region.type}: ${region.content?.slice(0, 80) || region.label}`"
              @click.stop="handleStructuredClick(region)"
              @mouseenter="handleRegionMouseEnter(region, $event)"
              @mouseleave="handleRegionMouseLeave"
            >
              <span v-if="showRegionLabels" class="region-label">{{ region.type === 'text' && region.content ? region.content.slice(0, 40) + (region.content.length > 40 ? '…' : '') : (region.label || region.type) }}</span>
            </div>
          </template>
          <!-- 结构化未启用提示（已移除） -->
        </div>
      </div>

      <!-- Structured region hover tooltip -->
      <Transition name="popup">
        <div
          v-if="hoveredRegion && showStructured"
          class="region-tooltip"
          :style="{
            left: `${tooltipPos.x}px`,
            top: `${tooltipPos.y}px`,
          }"
        >
          <div class="tooltip-type">{{ hoveredRegion.type }}</div>
          <div class="tooltip-content">{{ (hoveredRegion.content || hoveredRegion.html || hoveredRegion.latex || '').slice(0, 120) }}{{ ((hoveredRegion.content || hoveredRegion.html || hoveredRegion.latex || '').length) > 120 ? '…' : '' }}</div>
        </div>
      </Transition>
    </div>

    <!-- Selection Popup -->
    <Transition name="popup">
      <div
        v-if="showPopup"
        class="selection-popup"
        :class="{ below: popupBelow }"
        :style="{
          left: `${popupPos.x}px`,
          top: `${popupPos.y}px`,
        }"
      >
        <button class="popup-btn" title="引用到对话" @click="handleQuote">
          <span class="material-symbols-outlined">format_quote</span>
        </button>
        <button class="popup-btn" title="解释" @click="handleQuickActionFromPopup('explain')">
          <span class="material-symbols-outlined">psychology</span>
        </button>
        <button class="popup-btn" title="翻译" @click="handleQuickActionFromPopup('translate')">
          <span class="material-symbols-outlined">translate</span>
        </button>
        <button class="popup-btn" title="总结" @click="handleQuickActionFromPopup('summarize')">
          <span class="material-symbols-outlined">summarize</span>
        </button>
        <button class="popup-btn" title="复制" @click="handleCopy">
          <span class="material-symbols-outlined">content_copy</span>
        </button>
      </div>
    </Transition>

    <!-- Quick Actions Toolbar (floating) -->
    <Transition name="toolbar">
      <SelectionToolbar
        v-if="showToolbar"
        @action="handleToolbarAction"
      />
    </Transition>

    <!-- Duration Warning Dialog -->
    <Transition name="popup">
      <div v-if="showDurationWarning" class="duration-warning-overlay" @click.self="cancelDurationWarning">
        <div class="duration-warning-dialog">
          <div class="dw-icon">
            <span class="material-symbols-outlined">schedule</span>
          </div>
          <h3 class="dw-title">此模式可能耗时较长，是否继续？</h3>
          <p class="dw-subtitle">{{ getParseMethodLabel(pendingParseMethod || '') }} 需要对每页进行深度分析</p>
          <label class="dw-checkbox">
            <input type="checkbox" :checked="dontShowDurationWarning" @change="toggleDontShowWarning" />
            <span>不再提醒</span>
          </label>
          <div class="dw-actions">
            <button class="dw-btn dw-cancel" @click="cancelDurationWarning">取消</button>
            <button class="dw-btn dw-confirm" @click="confirmDurationWarning">继续</button>
          </div>
        </div>
      </div>
    </Transition>

    <!-- Bottom Bar: Info + Navigation + Zoom -->
    <div class="pdf-bottom-bar">
      <!-- Left: outline toggle + file info -->
      <button
        v-if="outlineItems.length"
        class="bar-btn"
        :class="{ active: showOutline }"
        title="目录"
        @click="showOutline = !showOutline"
      >
        <span class="material-symbols-outlined">toc</span>
      </button>
      <span class="material-symbols-outlined bar-icon">description</span>
      <span class="pdf-title">{{ session.filename }}</span>

      <!-- Center: page navigation -->
      <div class="page-nav">
        <button class="nav-btn" :disabled="currentPage <= 1" @click="scrollToPage(currentPage - 1)">
          <span class="material-symbols-outlined">chevron_left</span>
        </button>
        <span class="page-label">
          <input
            v-model="pageInput"
            class="page-input"
            :placeholder="String(currentPage)"
            @keyup.enter="handlePageInput"
            @blur="pageInput = ''"
          />
          <span class="page-sep">/</span>
          <span>{{ totalPages }}</span>
        </span>
        <button class="nav-btn" :disabled="currentPage >= totalPages" @click="scrollToPage(currentPage + 1)">
          <span class="material-symbols-outlined">chevron_right</span>
        </button>
      </div>

      <!-- Right: zoom + toolbar toggle -->
      <div class="zoom-controls">
        <button class="nav-btn" title="缩小 (Ctrl+-)" @click="zoomOut">
          <span class="material-symbols-outlined">remove</span>
        </button>
        <span class="zoom-label" @click="resetZoom">{{ scalePercent }}%</span>
        <button class="nav-btn" title="放大 (Ctrl++)" @click="zoomIn">
          <span class="material-symbols-outlined">add</span>
        </button>
      </div>

      <button
        class="bar-btn"
        :class="{ active: showStructured }"
        :title="showStructured ? `结构化内容 (${getParseMethodLabel(currentParseMethod || '')})` : '结构化内容 (图表/公式)'"
        @click="toggleStructured"
      >
        <span class="material-symbols-outlined" :class="{ spinning: structuredLoading }">dashboard</span>
      </button>

      <!-- Element type filter chips (shown when structured view is active) -->
      <template v-if="showStructured && structuredRegions.length">
        <div class="type-filter-chips">
          <button
            v-for="t in getAvailableTypes()"
            :key="t"
            class="filter-chip"
            :class="[`chip-${t}`, { active: structuredFilter.size === 0 || structuredFilter.has(t) }]"
            @click="toggleStructuredFilter(t)"
          >{{ t }}</button>
        </div>
      </template>

      <!-- Region label toggle (shown when structured view is active) -->
      <button
        v-if="showStructured"
        class="bar-btn"
        :class="{ active: showRegionLabels }"
        :title="showRegionLabels ? '隐藏选区标签' : '显示选区标签'"
        @click="toggleRegionLabels"
      >
        <span class="material-symbols-outlined">label</span>
      </button>

      <!-- Parse mode switch (shown when structured view is active) -->
      <div v-if="showStructured" class="parse-mode-wrapper">
        <button
          class="bar-btn parse-mode-btn"
          :disabled="reparseLoading"
          :title="currentParseMethod ? `当前模式: ${getParseMethodLabel(currentParseMethod)}` : '选择解析模式'"
          @click="showParseMenu = !showParseMenu; checkParseMethods()"
        >
          <span class="material-symbols-outlined">{{ reparseLoading ? 'sync' : 'tune' }}</span>
        </button>
        <!-- 解析进度条 -->
        <div v-if="parseProgress" class="parse-progress">
          <div class="parse-progress-bar" :style="{ width: `${(parseProgress.done / parseProgress.total) * 100}%` }"></div>
          <span class="parse-progress-text">{{ parseProgress.done }}/{{ parseProgress.total }}</span>
        </div>
        <!-- FIX: 取消解析按钮 -->
        <button
          v-if="reparseLoading"
          class="bar-btn cancel-btn"
          title="取消解析"
          @click="cancelReparse"
        >
          <span class="material-symbols-outlined">close</span>
        </button>
        <span v-if="parseStatusText && !parseProgress" class="parse-status-text">{{ parseStatusText }}</span>
        <Transition name="popup">
          <div v-if="showParseMenu" class="parse-menu">
            <div class="parse-menu-header">选择解析模式</div>
            <!-- Loading state while checking parse methods -->
            <div v-if="parseMethodsChecking || !parseMethodsChecked" class="parse-menu-loading">
              <span class="material-symbols-outlined spinning" style="font-size: 16px;">sync</span>
              <span>检测可用模式...</span>
            </div>
            <template v-else>
              <button
                class="parse-menu-item"
                :class="{ active: currentParseMethod === 'pymupdf' }"
                @click="requestReparse('pymupdf')"
              >
                <span class="material-symbols-outlined" style="font-size: 14px;">bolt</span>
                <div class="parse-item-info">
                  <span class="parse-item-name">轻量模式</span>
                </div>
                <span v-if="currentParseMethod === 'pymupdf'" class="material-symbols-outlined parse-check">check_circle</span>
              </button>
              <button
                class="parse-menu-item"
                :class="{ active: currentParseMethod === 'pix2text', disabled: !pix2textAvailable }"
                :disabled="!pix2textAvailable"
                @click="pix2textAvailable && requestReparse('pix2text')"
              >
                <span class="material-symbols-outlined" style="font-size: 14px;">auto_awesome</span>
                <div class="parse-item-info">
                  <span class="parse-item-name">标准模式</span>
                </div>
                <span v-if="currentParseMethod === 'pix2text'" class="material-symbols-outlined parse-check">check_circle</span>
              </button>
              <button
                class="parse-menu-item"
                :class="{ active: currentParseMethod === 'mineru', disabled: !mineruAvailable }"
                :disabled="!mineruAvailable"
                @click="mineruAvailable && requestReparse('mineru')"
              >
                <span class="material-symbols-outlined" style="font-size: 14px;">science</span>
                <div class="parse-item-info">
                  <span class="parse-item-name">高级模式</span>
                </div>
                <span v-if="currentParseMethod === 'mineru'" class="material-symbols-outlined parse-check">check_circle</span>
              </button>
            </template>
          </div>
        </Transition>
      </div>

      <button
        class="bar-btn"
        :class="{ active: showToolbar }"
        title="Quick Actions"
        @click="showToolbar = !showToolbar"
      >
        <span class="material-symbols-outlined">auto_fix_high</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.structure-empty-hint {
  position: fixed;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  text-align: center;
  color: var(--text-muted, #888);
  pointer-events: none;
  z-index: 10;
}
.structure-empty-hint .material-symbols-outlined {
  font-size: 48px;
  opacity: 0.4;
}
.structure-empty-hint p {
  margin: 8px 0 0;
  font-size: 0.95rem;
}
.structure-empty-hint .hint-sub {
  font-size: 0.8rem;
  opacity: 0.6;
}

.pdf-viewer {
  width: 100%;
  height: 100%;
  position: relative;
  overflow: hidden;
  background: var(--bg-main);
  display: flex;
  flex-direction: column;
}

/* Viewer body: outline sidebar + pages side-by-side */
.viewer-body {
  flex: 1;
  display: flex;
  overflow: hidden;
  min-height: 0;
}

/* Outline / TOC Sidebar */
.outline-sidebar {
  width: 240px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  background: var(--bg-panel);
  border-right: var(--border-base);
  overflow: hidden;
}

.outline-header {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 10px;
  font-size: 0.8rem;
  font-weight: 600;
  color: var(--c-text-main);
  border-bottom: var(--border-base);
  flex-shrink: 0;
}

.outline-close {
  margin-left: auto;
  width: 20px;
  height: 20px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 3px;
}

.outline-close:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.outline-close .material-symbols-outlined {
  font-size: 16px;
}

.outline-list {
  flex: 1;
  overflow-y: auto;
  padding: 4px 0;
}

/* Outline transitions */
.outline-enter-active,
.outline-leave-active {
  transition: all 0.2s ease;
}

.outline-enter-from,
.outline-leave-to {
  width: 0;
  opacity: 0;
}

/* Pages scrollable container */
.pages-container {
  flex: 1;
  overflow: auto;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 12px 0;
  background: #525659;
}

[data-theme="light"] .pages-container {
  background: #d0d0d0;
}

/* Page wrapper */
.page-wrapper {
  position: relative;
  background: white;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.3);
  flex-shrink: 0;
  /* Contain text selection within each page — prevents cross-page selection */
  user-select: contain;
  /* Layout containment to prevent text layer overflow affecting other pages */
  contain: layout;
}

.page-canvas {
  display: block;
  /* Stretch canvas to fill page-wrapper for instant visual zoom */
  width: 100%;
  height: 100%;
  user-select: none;
}

/* PDF.js text layer - must match the PDF.js expected class structure */
.textLayer {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  overflow: hidden;
  line-height: 1;
}

.textLayer.hidden {
  opacity: 0;
  pointer-events: none;
}

.textLayer :deep(span) {
  color: transparent;
  position: absolute;
  white-space: pre;
  transform-origin: 0 0;
}

.textLayer :deep(span)::selection {
  /* Light transparent selection highlight during mouse drag */
  background: rgba(100, 150, 255, 0.15);
}

.textLayer :deep(br) {
  display: none;
}

/* Loading / Error overlays */
.loading-overlay,
.error-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  background: var(--bg-main);
  z-index: 10;
}

/* Highlight overlay for quoted text */
.highlight-layer {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  pointer-events: none;
  z-index: 5;
  isolation: isolate;
}

/* Highlight group: wraps all rects of one highlight, provides outer border via outline */
.highlight-group {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  pointer-events: none;
}

.highlight-rect {
  position: absolute;
  background: rgb(144, 238, 144);
  opacity: 0.2;
  border: none;
  pointer-events: none;
  /* Use box-decoration-break for seamless multi-line appearance */
  box-decoration-break: clone;
}

/* Pending selection highlight (preview before quoting) — uses blue tint */
.highlight-rect.pending {
  background: rgb(100, 160, 255);
  opacity: 0.25;
}

/* History highlights from past messages — amber/orange tint */
.highlight-rect.history {
  background: rgb(255, 183, 77);
  opacity: 0.22;
}

/* Outer border for the entire highlight group via drop-shadow on the container.
   This creates a visual border around the combined shape of all rects,
   without internal borders between adjacent rects. */
.highlight-group::after {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  pointer-events: none;
  /* Inherit the painted area to create outline effect */
}

/* Use a subtle left+right border via box-shadow on first and last rects only */
.highlight-rect:first-child {
  /* No special border — the group outline handles it */
}

.highlight-rect:last-child {
  /* No special border — the group outline handles it */
}

/* Flash animation for locate feature */
.highlight-rect.highlight-flash {
  animation: highlight-pulse 1.5s ease-out;
}

@keyframes highlight-pulse {
  0% { background: rgba(255, 200, 0, 0.6); }
  30% { background: rgba(255, 200, 0, 0.4); }
  60% { background: rgba(255, 200, 0, 0.2); }
  100% { background: rgba(144, 238, 144, 0.3); }
}

/* Structured content region overlays */
.structured-region {
  position: absolute;
  border: 2px dashed rgba(0, 200, 100, 0.5);
  border-radius: 4px;
  cursor: pointer;
  z-index: 6;
  transition: all 0.15s ease;
  display: flex;
  align-items: flex-end;
  justify-content: flex-start;
  animation: region-fade-in 0.3s ease both;
}

.structured-region:hover {
  border-color: rgba(0, 200, 100, 0.9);
  background: rgba(0, 200, 100, 0.08);
}

.structured-region.region-figure {
  border-color: rgba(59, 130, 246, 0.5);
}

.structured-region.region-figure:hover {
  border-color: rgba(59, 130, 246, 0.9);
  background: rgba(59, 130, 246, 0.08);
}

.structured-region.region-table {
  border-color: rgba(168, 85, 247, 0.5);
}

.structured-region.region-table:hover {
  border-color: rgba(168, 85, 247, 0.9);
  background: rgba(168, 85, 247, 0.08);
}

.structured-region.region-formula {
  border-color: rgba(245, 158, 11, 0.5);
}

.structured-region.region-formula:hover {
  border-color: rgba(245, 158, 11, 0.9);
  background: rgba(245, 158, 11, 0.08);
}

.structured-region.region-heading {
  border-color: rgba(156, 163, 175, 0.4);
  border-style: solid;
  border-width: 0 0 1.5px 0;
}

.structured-region.region-heading:hover {
  border-color: rgba(156, 163, 175, 0.8);
  background: rgba(156, 163, 175, 0.06);
}

.structured-region.region-code {
  border-color: rgba(34, 197, 94, 0.5);
}

.structured-region.region-code:hover {
  border-color: rgba(34, 197, 94, 0.9);
  background: rgba(34, 197, 94, 0.08);
}

.structured-region.region-caption {
  border-color: rgba(148, 163, 184, 0.4);
  border-style: dotted;
}

.structured-region.region-text {
  border-color: transparent;
  border-style: none;
}

.structured-region.region-text:hover {
  border: 1px dashed rgba(148, 163, 184, 0.4);
  background: rgba(148, 163, 184, 0.04);
}

/* Selected region */
.structured-region.region-selected {
  border-style: solid !important;
  border-width: 2.5px !important;
  background: rgba(0, 242, 255, 0.1) !important;
  box-shadow: 0 0 8px rgba(0, 242, 255, 0.25);
}

/* Hover tooltip */
.region-tooltip {
  position: absolute;
  z-index: 200;
  transform: translate(-50%, -100%);
  max-width: 320px;
  padding: 6px 10px;
  background: var(--bg-card, #1e2336);
  border: 1px solid var(--c-border, rgba(255, 255, 255, 0.1));
  border-radius: 6px;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.4);
  pointer-events: none;
}

.tooltip-type {
  font-size: 0.65rem;
  text-transform: uppercase;
  color: var(--c-text-muted, #8899aa);
  margin-bottom: 2px;
}

.tooltip-content {
  font-size: 0.75rem;
  color: var(--c-text-main, #e0e0e0);
  line-height: 1.3;
  word-break: break-word;
}

/* Type filter chips */
.type-filter-chips {
  display: flex;
  gap: 3px;
  margin-left: 2px;
}

.filter-chip {
  font-size: 0.6rem;
  padding: 1px 6px;
  border-radius: 8px;
  border: 1px solid rgba(255, 255, 255, 0.15);
  background: transparent;
  color: var(--text-muted, #8899aa);
  cursor: pointer;
  transition: all 0.15s ease;
  text-transform: capitalize;
}

.filter-chip.active {
  color: white;
  border-color: transparent;
}

.filter-chip.chip-figure.active { background: rgba(59, 130, 246, 0.4); }
.filter-chip.chip-table.active { background: rgba(168, 85, 247, 0.4); }
.filter-chip.chip-formula.active { background: rgba(245, 158, 11, 0.4); }
.filter-chip.chip-heading.active { background: rgba(156, 163, 175, 0.4); }
.filter-chip.chip-text.active { background: rgba(148, 163, 184, 0.3); }
.filter-chip.chip-code.active { background: rgba(34, 197, 94, 0.4); }
.filter-chip.chip-caption.active { background: rgba(148, 163, 184, 0.3); }

/* Parse mode switch */
.parse-mode-wrapper {
  position: relative;
  display: flex;
  align-items: center;
  gap: 6px;
}

.parse-mode-btn .material-symbols-outlined {
  font-size: 16px;
}

.parse-menu {
  position: absolute;
  bottom: calc(100% + 8px);
  right: 0;
  min-width: 220px;
  padding: 4px;
  background: var(--bg-card, #1e2336);
  border: 1px solid var(--c-border, rgba(255, 255, 255, 0.1));
  border-radius: 12px;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.2), 0 2px 10px rgba(0, 0, 0, 0.1);
  z-index: 100;
}

.parse-menu-header {
  font-size: 0.7rem;
  font-weight: 600;
  color: var(--c-text-muted, #8899aa);
  padding: 6px 10px 4px;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.parse-menu-loading {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 10px;
  color: var(--c-text-muted, #8899aa);
  font-size: 0.8rem;
}

.parse-menu-item {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 8px 10px;
  border: none;
  background: transparent;
  color: var(--c-text-muted, #b0b0b0);
  cursor: pointer;
  border-radius: 6px;
  font-size: 0.8rem;
  text-align: left;
  transition: background 0.15s;
}

.parse-item-info {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.parse-item-name {
  font-weight: 500;
  color: var(--c-text-main, #e0e0e0);
}

.parse-check {
  font-size: 14px;
  color: var(--c-primary, #00f2ff);
}

.parse-menu-item:hover:not(.disabled) {
  background: var(--bg-panel-hover, rgba(255, 255, 255, 0.06));
}

.parse-menu-item.active {
  color: var(--c-primary, #00f2ff);
}

.parse-menu-item.disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

/* 解析进度条 - compact inline pill */
.parse-progress {
  position: relative;
  width: 88px;
  height: 14px;
  background: rgba(255, 255, 255, 0.1);
  border-radius: 7px;
  overflow: hidden;
  flex-shrink: 0;
  border: 1px solid rgba(255, 255, 255, 0.08);
}

[data-theme="light"] .parse-progress {
  background: #e0e0e0;
  border: 1px solid rgba(0, 0, 0, 0.12);
}

.parse-progress-bar {
  position: absolute;
  top: 0;
  left: 0;
  height: 100%;
  background: #00F2FF;
  border-radius: 7px;
  transition: width 0.5s cubic-bezier(0.4, 0, 0.2, 1);
}

[data-theme="light"] .parse-progress-bar {
  background: #006064;
}

.parse-progress-text {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 0.55rem;
  font-weight: 600;
  color: #fff;
  letter-spacing: 0.3px;
  text-shadow: 0 0 2px rgba(0, 0, 0, 0.5);
}

[data-theme="light"] .parse-progress-text {
  color: #fff;
  text-shadow:
    -1px -1px 0 rgba(0,0,0,0.6),
     1px -1px 0 rgba(0,0,0,0.6),
    -1px  1px 0 rgba(0,0,0,0.6),
     1px  1px 0 rgba(0,0,0,0.6);
}

/* Status text next to progress */
.parse-status-text {
  font-size: 0.6rem;
  color: var(--c-text-muted, #8899aa);
  white-space: nowrap;
  max-width: 140px;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* Cancel button during parsing */
.cancel-btn {
  color: var(--c-text-muted, #8899aa) !important;
  opacity: 0.8 !important;
}

.cancel-btn:hover {
  color: #f44336 !important;
  background: rgba(244, 67, 54, 0.15) !important;
  opacity: 1 !important;
}

.cancel-btn .material-symbols-outlined {
  font-size: 14px;
}

.region-label {
  font-size: 0.6rem;
  padding: 1px 4px;
  border-radius: 2px;
  color: white;
  background: rgba(0, 0, 0, 0.5);
  margin: 2px;
  white-space: nowrap;
}

/* Selection Popup */
.selection-popup {
  position: absolute;
  transform: translate(-50%, -100%);
  display: flex;
  align-items: center;
  gap: 2px;
  padding: 4px;
  background: var(--bg-dropdown, #1a1f2e);
  border: var(--border-accent);
  border-radius: 8px;
  box-shadow: 0 4px 20px rgba(0, 0, 0, 0.4);
  z-index: 100;
}

.selection-popup.below {
  transform: translate(-50%, 0);
}

.popup-btn {
  width: 30px;
  height: 30px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  opacity: 0.7;
  cursor: pointer;
  border-radius: 6px;
  transition: all 0.12s ease;
}

.popup-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  opacity: 1;
}

.popup-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Bottom Bar */
.pdf-bottom-bar {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 0 10px;
  height: 32px;
  background: var(--bg-panel);
  border-top: var(--border-base);
  font-size: 0.7rem;
  flex-shrink: 0;
}

.bar-icon {
  font-size: 14px;
  color: var(--c-text-muted);
}

.pdf-title {
  flex: 1;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  min-width: 0;
}

/* Page Navigation */
.page-nav {
  display: flex;
  align-items: center;
  gap: 2px;
}

.nav-btn {
  width: 22px;
  height: 22px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  opacity: 0.6;
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.12s ease;
}

.nav-btn:hover:not(:disabled) {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  opacity: 1;
}

.nav-btn:disabled {
  opacity: 0.25;
  cursor: not-allowed;
}

.nav-btn .material-symbols-outlined {
  font-size: 16px;
}

.page-label {
  display: flex;
  align-items: center;
  gap: 2px;
  font-size: 0.7rem;
  color: var(--c-text-muted);
}

.page-input {
  width: 28px;
  text-align: center;
  background: transparent;
  border: 1px solid transparent;
  color: var(--c-text-main);
  font-size: 0.7rem;
  border-radius: 3px;
  outline: none;
  padding: 1px 2px;
}

.page-input:focus {
  border-color: var(--c-primary);
  background: var(--bg-main);
}

.page-input::placeholder {
  color: var(--c-text-main);
  opacity: 0.8;
}

.page-sep {
  color: var(--c-text-muted);
  opacity: 0.5;
}

/* Zoom Controls */
.zoom-controls {
  display: flex;
  align-items: center;
  gap: 2px;
}

.zoom-label {
  font-size: 0.65rem;
  color: var(--c-text-muted);
  min-width: 32px;
  text-align: center;
  cursor: pointer;
  border-radius: 3px;
  padding: 2px 4px;
  transition: all 0.12s ease;
}

.zoom-label:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

/* Bar button (toolbar toggle) */
.bar-btn {
  width: 22px;
  height: 22px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  opacity: 0.6;
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.12s ease;
  margin-left: 4px;
}

.bar-btn:hover,
.bar-btn.active {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  opacity: 1;
}

.bar-btn .material-symbols-outlined {
  font-size: 14px;
}

/* Popup transition */
.popup-enter-active,
.popup-leave-active {
  transition: all 0.15s ease;
}

.popup-enter-from,
.popup-leave-to {
  opacity: 0;
  transform: translate(-50%, -90%);
}

/* Toolbar transition */
.toolbar-enter-active,
.toolbar-leave-active {
  transition: all 0.2s ease;
}

.toolbar-enter-from,
.toolbar-leave-to {
  opacity: 0;
  transform: translateY(10px);
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

@keyframes region-fade-in {
  from { opacity: 0; transform: scale(0.97); }
  to { opacity: 1; transform: scale(1); }
}

/* Page-level parse completion badge */
.page-parsed-badge {
  position: absolute;
  top: 6px;
  right: 6px;
  z-index: 8;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  background: rgba(0, 200, 100, 0.85);
  border-radius: 50%;
  box-shadow: 0 2px 6px rgba(0, 200, 100, 0.4);
  pointer-events: none;
  animation: badge-pop 0.3s ease both;
}

.page-parsed-badge .material-symbols-outlined {
  font-size: 14px;
  color: white;
}

@keyframes badge-pop {
  from { transform: scale(0); opacity: 0; }
  50% { transform: scale(1.2); }
  to { transform: scale(1); opacity: 1; }
}

/* Duration Warning Dialog */
.duration-warning-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.7);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 500;
}

.duration-warning-dialog {
  background: var(--bg-card, #1e2336);
  border: 1px solid var(--c-border, rgba(255, 255, 255, 0.1));
  border-radius: 12px;
  padding: 24px;
  max-width: 380px;
  width: 90%;
  text-align: center;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.2), 0 2px 10px rgba(0, 0, 0, 0.1);
}

.dw-icon {
  margin-bottom: 12px;
}

.dw-icon .material-symbols-outlined {
  font-size: 40px;
  color: var(--c-warning, #f39c12);
}

.dw-title {
  font-size: 1rem;
  font-weight: 600;
  margin: 0 0 6px;
  color: var(--c-text-main, #e0e0e0);
}

.dw-subtitle {
  font-size: 0.8rem;
  color: var(--c-text-muted, #8899aa);
  margin: 0 0 16px;
}

.dw-checkbox {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.78rem;
  color: var(--c-text-muted, #8899aa);
  cursor: pointer;
  margin-bottom: 18px;
}

.dw-checkbox input {
  accent-color: var(--c-primary, #00d4ff);
}

.dw-actions {
  display: flex;
  gap: 10px;
  justify-content: center;
}

.dw-btn {
  padding: 8px 24px;
  border: none;
  border-radius: 8px;
  font-size: 0.85rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s;
}

.dw-cancel {
  background: transparent;
  border: 1px solid var(--c-border, rgba(255, 255, 255, 0.15));
  color: var(--c-text-muted, #b0b0b0);
}

.dw-cancel:hover {
  background: var(--bg-panel-hover, rgba(255, 255, 255, 0.06));
  color: var(--c-text-main);
}

.dw-confirm {
  background: var(--c-primary, #00d4ff);
  color: #000;
  font-weight: 600;
}

.dw-confirm:hover {
  opacity: 0.9;
}
</style>
