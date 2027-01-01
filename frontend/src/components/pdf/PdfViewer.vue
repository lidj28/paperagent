<script setup lang="ts">
/**
 * PdfViewer - PDF.js based viewer with text selection and floating popup
 *
 * Renders PDF pages via canvas + text layer for native text selection.
 * Shows a floating selection popup with quick actions on text select.
 * Supports Ctrl+scroll zoom, PDF outline/TOC sidebar.
 */
import { ref, computed, watch, onMounted, onUnmounted, nextTick } from 'vue'
import { getPdfUrl, quoteWindow, type SessionDetail, type SelectionContext, fetchRegionImageBase64 } from '@/api/pdfChat'
import { usePdfRenderer, type PdfOutlineItem } from '@/composables/usePdfRenderer'
import { getParseMethodLabel, usePdfRegions, type Region as StructuredRegion } from '@/composables/usePdfRegions'
import { useResearchProgress } from '@/composables/useResearchProgress'
import ResearchEditor from '@/components/research/ResearchEditor.vue'
import { getMemory, type RecordSource } from '@/api/research'
import SelectionToolbar from '@/components/pdf-chat/viewer/SelectionToolbar.vue'
import OutlineNode from '@/components/pdf-chat/viewer/OutlineNode.vue'

const props = defineProps<{
  session: SessionDetail
  jumpPage?: number
  jumpExcerpt?: string
  /** Persistent selection contexts (quotes) — used to render highlight overlays */
  selectionContexts?: SelectionContext[]
  /** Historical highlights from all past messages — rendered in a different color */
  historyHighlights?: SelectionContext[]
}>()

const emit = defineEmits<{
  jumped: []
  quickAction: [type: string, prompt?: string]
  /** 选区速答：交给伴随窗口就地回答（不进主对话） */
  quickAsk: [payload: {
    action: 'explain' | 'translate' | 'summarize' | 'search'
    selection: SelectionContext
    anchor: { left: number; top: number; right: number; bottom: number } | null
  }]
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
  releasePage,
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
const selectedContext = ref<SelectionContext['context']>()
const popupBelow = ref(false)
/** 选区在视口中的矩形：伴随窗口据此贴着选区弹出（popupPos 是容器相对坐标，不能直接用） */
const selectionViewportRect = ref<{ left: number; top: number; right: number; bottom: number } | null>(null)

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

const {
  showStructured, structuredRegions, selectedRegionId, hoveredRegion, structuredFilter, byPage, regionTypes,
  structuredLoading, showParseMenu, reparseLoading, currentParseMethod, runningMethod, pendingParseMethod,
  parseProgress, parseStatusText, parsedPages, methods, parseMethodsChecking, options, available,
  toggleStructured, checkParseMethods, requestReparse, confirmDurationWarning, cancelReparse,
} = usePdfRegions(() => props.session.id, currentPage)
const showRegionLabels = ref(localStorage.getItem('paperagent-show-region-labels') === 'true')
const typeNames: Record<string, string> = {
  text: '正文', caption: '图表说明', figure: '图片', table: '表格',
  formula: '公式', algorithm: '算法', heading: '标题', code: '代码',
}
const modeName = computed(() => getParseMethodLabel(runningMethod.value || currentParseMethod.value || ''))
const regionHint = computed(() => {
  if (parseStatusText.value) return parseStatusText.value
  if (structuredLoading.value || currentParseMethod.value !== 'native') return ''
  if (!structuredRegions.value.some(r => r.page === currentPage.value)) {
    return '本页未发现可选区域。扫描件可尝试在分区菜单中选择识别模型。'
  }
  return ''
})

// Guard: prevent click from dismissing a popup that was just shown by mouseup
let popupJustShown = false

// Zoom debounce
let zoomDebounceTimer: ReturnType<typeof setTimeout> | null = null

// Page input for navigation
const pageInput = ref('')

const pdfUrl = computed(() => getPdfUrl(props.session.id))

// The parent keys the viewer by session, so a slow previous PDF cannot replace this one.
const progress = useResearchProgress(props.session.id, currentPage)
const researchSource = ref<RecordSource>()
const documentReady = ref(false)
const researchHighlight = ref<HighlightRegion>()
let lookup = 0

function relativeRects(page: number) {
  const bounds = pageRefs.value.get(page)?.canvas.parentElement?.getBoundingClientRect()
  const mark = pendingHighlight.value
  if (!bounds?.width || !bounds.height || !mark || mark.page !== page || mark.rects.length > 200) return []
  return mark.rects.map(rect => {
    const left = Math.max(0, rect.left / bounds.width)
    const top = Math.max(0, rect.top / bounds.height)
    const right = Math.min(1, (rect.left + rect.width) / bounds.width)
    const bottom = Math.min(1, (rect.top + rect.height) / bounds.height)
    return { left, top, width: right - left, height: bottom - top }
  }).filter(rect => rect.width > 0 && rect.height > 0)
}

function rememberPage(selection = false) {
  const page = selection ? selectedPage.value : currentPage.value
  researchSource.value = {
    title: props.session.title || props.session.filename,
    session_id: props.session.id,
    page,
    quote: selection ? selectedText.value : undefined,
    rects: selection ? relativeRects(page) : [],
  }
  showPopup.value = false
}

async function highlightExcerpt(id: string, page: number, ticket: number) {
  try {
    const item = await getMemory(id)
    if (ticket !== lookup || item.session_id !== props.session.id || item.page !== page ||
        item.source_status !== 'available' || !item.rects?.length || currentPage.value !== page) return
    researchHighlight.value = { page, rects: item.rects }
    const el = pageRefs.value.get(page)?.canvas.parentElement
    const container = viewerContainer.value
    if (!el || !container) return
    const { top, left } = item.rects[0]
    container.scrollTop = el.offsetTop + Math.max(0, top * el.offsetHeight - container.clientHeight * 0.3)
    if (el.offsetWidth > container.clientWidth) {
      container.scrollLeft = Math.max(0, left * el.offsetWidth - 50)
    }
  } catch {
    // A deleted annotation should not prevent navigation to its page.
  }
}
function locate(page: number) {
  if (page < 1 || page > totalPages.value) return
  goToPage(page)
  const el = pageRefs.value.get(page)?.canvas.parentElement
  if (el && viewerContainer.value) viewerContainer.value.scrollTop = el.offsetTop
  renderVisiblePages()
}
function applyJump() {
  if (!documentReady.value || !props.jumpPage) return false
  const target = props.jumpPage
  const excerpt = props.jumpExcerpt
  researchHighlight.value = undefined
  ++lookup
  emit('jumped')
  if (target < 1 || target > totalPages.value) return false
  locate(target)
  if (excerpt) void highlightExcerpt(excerpt, target, lookup)
  return true
}
watch(() => props.jumpPage, applyJump, { flush: 'post' })

async function syncProgress() {
  if (progress.ready.value) {
    await progress.save()
    return
  }
  const page = await progress.restore()
  if (page) locate(page)
  progress.start()
}
onMounted(async () => {
  const bookmark = progress.restore()
  await loadDocument(pdfUrl.value)
  if (loadError.value) return
  await nextTick()
  renderVisiblePages()
  const saved = await bookmark
  if (!viewerContainer.value) return
  documentReady.value = true
  if (!applyJump() && saved && currentPage.value === 1) locate(saved)
  progress.start()
  outlineItems.value = await getOutline()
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
 * Render pages that are visible in the scroll viewport,
 * and release bitmaps of pages far outside it (P2-1 内存回收)
 */
function renderVisiblePages() {
  if (!viewerContainer.value) return
  const container = viewerContainer.value
  const scrollTop = container.scrollTop
  const viewHeight = container.clientHeight
  const viewBottom = scrollTop + viewHeight
  // 回收阈值：视口外 3 屏
  const releaseMargin = viewHeight * 3

  // 每轮扫描前构建 rendered 状态索引，避免循环内 O(n) find
  const renderedMap = new Map(pages.value.map(p => [p.pageNumber, p.rendered]))

  // Find visible pages by checking each page element position
  for (const [pageNum, refs] of pageRefs.value.entries()) {
    const pageEl = refs.canvas.parentElement
    if (!pageEl) continue

    const pageTop = pageEl.offsetTop
    const pageBottom = pageTop + pageEl.offsetHeight

    // Check if page is in or near viewport (with 500px buffer)
    const isVisible = pageBottom > (scrollTop - 500) && pageTop < (viewBottom + 500)

    if (isVisible) {
      if (!renderedMap.get(pageNum)) {
        renderPage(pageNum, refs.canvas, refs.textLayer)
      }
    } else {
      // 远离视口的已渲染页面：释放位图，滚回来时再渲染
      const isFar = pageBottom < (scrollTop - releaseMargin) || pageTop > (viewBottom + releaseMargin)
      if (isFar && renderedMap.get(pageNum)) {
        releasePage(pageNum, refs.canvas, refs.textLayer)
      }
    }
  }
}

/**
 * Handle scroll for lazy rendering and current page tracking (rAF 合帧)
 */
let scrollRafPending = false
function handleScroll() {
  hoveredRegion.value = null
  if (scrollRafPending) return
  scrollRafPending = true
  requestAnimationFrame(() => {
    scrollRafPending = false
    renderVisiblePages()
    updateCurrentPage()
  })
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

// In a mixed-width PDF the shared scrollbar can be past this page's right edge.
function panStartLeft(container: HTMLElement, target: EventTarget | null) {
  const sheet = target instanceof Element && target.closest<HTMLElement>('.page-wrapper')
  if (!sheet || sheet.offsetWidth <= container.clientWidth) return null
  return Math.min(sheet.offsetWidth - container.clientWidth, container.scrollLeft)
}

// Let PDF.js handle text selection and the browser handle touch, wheels and scrollbars.
// Capture only after a real drag so an ordinary click still selects a figure.
let pan: { id: number; x: number; left: number } | null = null
const panning = ref(false)
function startPan(event: PointerEvent) {
  const container = viewerContainer.value
  if (!container || event.pointerType !== 'mouse' || container.scrollWidth <= container.clientWidth) return
  const target = event.target
  if (event.button !== 0 && event.button !== 1) return
  if (event.button === 0 && target instanceof Element && target.closest('.textLayer span')) return
  const left = panStartLeft(container, target)
  if (left === null) return
  event.preventDefault()
  pan = { id: event.pointerId, x: event.clientX, left }
}

function movePan(event: PointerEvent) {
  const container = viewerContainer.value
  if (!container || pan?.id !== event.pointerId) return
  const dx = pan.x - event.clientX
  if (!panning.value) {
    if (Math.abs(dx) < 4) return
    container.setPointerCapture(event.pointerId)
    panning.value = true
  }
  container.scrollLeft = pan.left + dx
}

function endPan(event: PointerEvent) {
  if (pan?.id !== event.pointerId) return
  pan = null
  panning.value = false
}

/**
 * Ctrl+scroll wheel zoom
 */
function handleWheel(event: WheelEvent) {
  if (!event.ctrlKey && !event.metaKey) {
    // When scrolling back, skip any extra width belonging to a different page.
    const dx = event.deltaX || (event.shiftKey ? event.deltaY : 0)
    const container = viewerContainer.value
    if (dx < 0 && container) {
      const left = panStartLeft(container, event.target)
      if (left !== null && left < container.scrollLeft) container.scrollLeft = left
    }
    return
  }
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
function cleanPdfText(text: string) {
  return text.replace(/[\u00ad\u200B\uFEFF]/g, '')
    .replace(/([A-Za-z]{2})-[ \t]*\r?\n\s*(?=[a-z])/g, '$1')
    .replace(/\s+/g, ' ')
    .trim()
}

// 快速问答保留一份候选范围，具体发给模型的句子由后端按本轮动作裁剪。
const QUICK_RADIUS = 720

/** 以原生 Range 两端为准，沿 PDF.js 文本层截取同页原文，保留换行分隔。 */
function readPdfSelection(layer: Element, range: Range, selection: Selection): {
  text: string
  context?: SelectionContext['context']
} {
  if (!layer.contains(range.endContainer)) {
    return { text: cleanPdfText(selection.toString()), context: { before: '', after: '' } }
  }
  if (range.startContainer.nodeType !== Node.TEXT_NODE ||
      range.endContainer.nodeType !== Node.TEXT_NODE) {
    return { text: cleanPdfText(selection.toString()) }
  }

  const walker = document.createTreeWalker(layer, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT, {
    acceptNode: node => (node.nodeType === Node.TEXT_NODE || node.nodeName === 'BR')
      ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP,
  })
  const piece = (node: Node) => node.nodeName === 'BR' ? '\n' : (node.nodeValue || '')
  // Chrome 的 Selection.toString() 会丢掉 PDF.js 文本行之间的 BR，导致
  // 相邻单词粘在一起，也会让换行断词保留多余的连字符。
  function selected() {
    const { startContainer, endContainer, startOffset, endOffset } = range
    if (startContainer === endContainer) return piece(startContainer).slice(startOffset, endOffset)
    const parts = [piece(startContainer).slice(startOffset)]
    walker.currentNode = startContainer
    while (walker.nextNode() && walker.currentNode !== endContainer) {
      parts.push(piece(walker.currentNode))
    }
    parts.push(piece(endContainer).slice(0, endOffset))
    return parts.join('')
  }

  function read(before: boolean) {
    walker.currentNode = before ? range.startContainer : range.endContainer
    const anchor = walker.currentNode.nodeValue || ''
    let text = before ? anchor.slice(0, range.startOffset) : anchor.slice(range.endOffset)
    while (text.length < QUICK_RADIUS) {
      const node = before ? walker.previousNode() : walker.nextNode()
      if (!node) break
      text = before ? piece(node) + text : text + piece(node)
    }
    // 避免截断非 BMP 数学符号的一半，导致后端无法解析请求。
    return cleanPdfText(before
      ? text.slice(-QUICK_RADIUS).replace(/^[\uDC00-\uDFFF]/, '')
      : text.slice(0, QUICK_RADIUS).replace(/[\uD800-\uDBFF]$/, ''))
  }
  return { text: cleanPdfText(selected()), context: { before: read(true), after: read(false) } }
}

function handleMouseUp(_event: MouseEvent) {
  const selection = window.getSelection()
  if (!selection?.rangeCount || selection.isCollapsed) return

  const range = selection.getRangeAt(0)
  const start = range.startContainer
  const element = start instanceof Element ? start : start.parentElement
  const layer = element?.closest('.textLayer')
  const pageEl = layer?.closest<HTMLElement>('[data-page]')
  if (!layer || !pageEl || !viewerContainer.value?.contains(pageEl)) return
  const { text, context } = readPdfSelection(layer, range, selection)
  if (!text) return
  selectedText.value = text
  selectedPage.value = Number(pageEl.dataset.page)
  selectedContext.value = context
  pendingHighlight.value = null

  const rect = range.getBoundingClientRect()
  const containerRect = viewerContainer.value?.getBoundingClientRect()
  selectionViewportRect.value = {
    left: rect.left,
    top: rect.top,
    right: rect.right,
    bottom: rect.bottom,
  }

  // Save highlight rects from current selection before clearing
  saveSelectionHighlight()

  // Clear native selection immediately to suppress browser popups (Edge Copilot etc.)
  window.getSelection()?.removeAllRanges()

  if (containerRect) {
    const x = Math.max(120, Math.min(containerRect.width - 120, rect.left - containerRect.left + rect.width / 2))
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
    context: quoteWindow(selectedContext.value),
    highlightRects: hl ? hl.rects : undefined,
    captureScale: hl ? scale.value : undefined,
  })
  pendingHighlight.value = null
  showPopup.value = false
}

/**
 * 选区速答：不进主对话输入框，交给伴随窗口就地回答。
 * 临时高亮保留（不 clear pendingHighlight），让用户知道浮窗在讲哪一段。
 */
function handleQuickAsk(action: 'explain' | 'translate' | 'summarize' | 'search') {
  if (!selectedText.value) return
  const hl = pendingHighlight.value
  emit('quickAsk', {
    action,
    selection: {
      text: selectedText.value,
      type: 'text',
      page: selectedPage.value - 1,
      context: selectedContext.value,
      highlightRects: hl ? hl.rects : undefined,
      captureScale: hl ? scale.value : undefined,
    },
    anchor: selectionViewportRect.value,
  })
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

  // Text, formulas and tables are quoted directly. Only figures need a crop.
  const session = props.session.id
  let regionImageBase64: string | undefined
  if (region.type === 'figure') {
    const { x, y, w, h } = region.bbox
    try {
      regionImageBase64 = await fetchRegionImageBase64(session, region.page, [x, y, x + w, y + h])
    } catch (error) {
      console.warn('[PdfViewer] Failed to fetch region image:', error)
    }
    if (session !== props.session.id || selectedRegionId.value !== region.id || !showStructured.value) return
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

// Keep the PDF.js text layer interactive. A drag selects text, a click hits
// the topmost object, and Alt+click selects a panel of a compound table.
function hitRegion(page: number, event: MouseEvent): StructuredRegion | undefined {
  if (!showStructured.value || event.buttons) return
  const regions = byPage.value.get(page)
  if (!regions) return
  const rect = (event.currentTarget as HTMLElement).getBoundingClientRect()
  const x = (event.clientX - rect.left) / rect.width
  const y = (event.clientY - rect.top) / rect.height
  const contains = (b: StructuredRegion['bbox']) =>
    x >= b.x && x <= b.x + b.w && y >= b.y && y <= b.y + b.h
  for (let i = regions.length - 1; i >= 0; i--) {
    const item = regions[i]
    if (!contains(item.bbox)) continue
    if (event.altKey && event.type === 'click') {
      const part = item.metadata?.parts?.find(p => contains(p.bbox))
      if (part) return { ...item, ...part, html: undefined, id: item.id + '-' + part.bbox.y }
    }
    return item
  }
}

function clickRegion(page: number, event: MouseEvent) {
  if (popupJustShown || window.getSelection()?.isCollapsed === false) return
  const hit = hitRegion(page, event)
  if (hit) void handleStructuredClick(hit)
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
        const minLeft = Math.min(...rects.map(r => r.left)) * ratio
        const maxRight = Math.max(...rects.map(r => r.left + r.width)) * ratio
        const targetLeft = pageEl.offsetWidth > container.clientWidth
          ? (minLeft + maxRight - container.clientWidth) / 2
          : container.scrollLeft
        container.scrollTo({ top: Math.max(0, targetScroll), left: Math.max(0, targetLeft), behavior: 'smooth' })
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

const cancelModelButton = ref<HTMLButtonElement | null>(null)
const skipNextWarning = ref(false)
watch(pendingParseMethod, async method => {
  if (method) {
    skipNextWarning.value = false
    await nextTick()
    cancelModelButton.value?.focus()
  }
})

function toggleParseMenu() {
  showParseMenu.value = !showParseMenu.value
  if (showParseMenu.value) void checkParseMethods()
}

function handleContainerClick(event: MouseEvent) {
  const target = event.target as HTMLElement
  if (!target.closest('.parse-mode-wrapper')) showParseMenu.value = false
  // Don't dismiss if clicking on the popup itself
  if (target.closest('.selection-popup')) return
  // Don't dismiss if popup was just shown by mouseup in the same event cycle
  if (popupJustShown) return
  showPopup.value = false
  if (target.closest('.pages-container')) {
    ++lookup
    researchHighlight.value = undefined
  }
  // Clear pending highlight when clicking outside (deselecting)
  pendingHighlight.value = null
}
</script>

<template>
  <div class="pdf-viewer" @click="handleContainerClick">
    <ResearchEditor v-if="researchSource" :source="researchSource"
        @saved="researchSource=undefined" @close="researchSource=undefined" />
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
        :class="{ panning }"
        tabindex="0"
        role="region"
        aria-label="PDF 页面，可拖动空白处或按住 Shift 滚动以横向移动"
        @pointerdown="startPan"
        @pointermove="movePan"
        @pointerup="endPan"
        @pointercancel="endPan"
        @pointerleave="endPan"
        @lostpointercapture="endPan"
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
          @click="clickRegion(pageInfo.pageNumber, $event)"
          @mousemove="hoveredRegion = hitRegion(pageInfo.pageNumber, $event) || null"
          @mouseleave="hoveredRegion = null"
          :style="{
            '--page-width': `${pageInfo.width * scale}px`,
            height: `${pageInfo.height * scale}px`,
          }"
        >
          <canvas class="page-canvas" />
          <div class="textLayer" :class="{ hidden: !pageInfo.rendered }" />

          <!-- Page-level parse completion badge -->
          <div v-if="showStructured && parsedPages.has(pageInfo.pageNumber)" class="page-parsed-badge" :title="`第 ${pageInfo.pageNumber} 页已解析`">
            <span class="material-symbols-outlined">check_circle</span>
          </div>

          <!-- Highlight overlays for quoted text — single isolation layer prevents overlapping blending -->
          <div class="highlight-layer">
            <div v-if="researchHighlight?.page === pageInfo.pageNumber" class="highlight-group">
              <div v-for="(rect,i) in researchHighlight.rects" :key="i" class="highlight-rect research"
                 :style="{left:rect.left*100+'%',top:rect.top*100+'%',width:rect.width*100+'%',height:rect.height*100+'%'}" />
            </div>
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
              v-for="region in byPage.get(pageInfo.pageNumber)"
              :key="`sr-${region.id}`"
              class="structured-region"
              :class="[
                `region-${region.type}`,
                { 'region-selected': selectedRegionId === region.id, 'region-hover': hoveredRegion?.id === region.id }
              ]"
              :style="{
                left: `${region.bbox.x * 100}%`,
                top: `${region.bbox.y * 100}%`,
                width: `${region.bbox.w * 100}%`,
                height: `${region.bbox.h * 100}%`,
              }"
              aria-hidden="true"
            >
              <span v-if="showRegionLabels || hoveredRegion?.id === region.id" class="region-label">
                {{ typeNames[region.type] || region.type }}
              </span>
            </div>
          </template>
        </div>
      </div>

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
        <button class="popup-btn" title="解释（浮窗速答）" @click="handleQuickAsk('explain')">
          <span class="material-symbols-outlined">psychology</span>
        </button>
        <button class="popup-btn" title="翻译（浮窗速答）" @click="handleQuickAsk('translate')">
          <span class="material-symbols-outlined">translate</span>
        </button>
        <button class="popup-btn" title="总结（浮窗速答）" @click="handleQuickAsk('summarize')">
          <span class="material-symbols-outlined">summarize</span>
        </button>
        <button class="popup-btn" title="搜索相关资料（联网）" @click="handleQuickAsk('search')">
          <span class="material-symbols-outlined">travel_explore</span>
        </button>
        <button class="popup-btn" title="摘录到课题" aria-label="摘录到课题" @click="rememberPage(true)">
          <span class="material-symbols-outlined">bookmark_add</span>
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
      <div
        v-if="pendingParseMethod" class="duration-warning-overlay"
        @click.self="pendingParseMethod = null" @keydown.esc="pendingParseMethod = null"
      >
        <div class="duration-warning-dialog" role="dialog" aria-modal="true" aria-labelledby="region-warning">
          <div class="dw-icon">
            <span class="material-symbols-outlined">schedule</span>
          </div>
          <h3 id="region-warning" class="dw-title">使用 {{ getParseMethodLabel(pendingParseMethod) }} 分区？</h3>
          <p class="dw-subtitle">
            <template v-if="pendingParseMethod === 'mineru'">MinerU 会一次分析整份 PDF，共 {{ totalPages }} 页。</template>
            <template v-else>Pix2Text 会从第 {{ currentPage }} 页开始，逐页识别整份 PDF，共 {{ totalPages }} 页。可随时停止后续页面。</template>
            首次使用可能需要下载模型。识别会占用更多内存或显存，处理时间取决于页数和设备。
          </p>
          <label class="dw-remember"><input v-model="skipNextWarning" type="checkbox" />
            此设备下次使用 {{ getParseMethodLabel(pendingParseMethod) }} 时不再提醒
          </label>
          <div class="dw-actions">
            <button ref="cancelModelButton" class="dw-btn dw-cancel" @click="pendingParseMethod = null">取消</button>
            <button class="dw-btn dw-confirm" @click="confirmDurationWarning(skipNextWarning)">确认使用</button>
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

      <button class="bar-btn memory-action" title="记录当前页" aria-label="记录当前页"
              :disabled="!documentReady" @click="rememberPage()">
        <span class="material-symbols-outlined">note_add</span><span>记笔记</span>
      </button>
      <button v-if="progress.failed.value" class="bar-btn" title="重试同步进度" @click="syncProgress">
        <span class="material-symbols-outlined">sync_problem</span>重试
      </button>
      <button v-else class="bar-btn memory-action" :class="{ active:progress.finished.value }"
              :title="progress.finished.value?'改为在读':'标为已读'"
              :aria-label="progress.finished.value?'改为在读':'标为已读'"
              :disabled="!progress.ready.value || progress.changing.value" @click="progress.toggle">
        <span class="material-symbols-outlined">{{progress.finished.value?'check_circle':'task_alt'}}</span>
        <span>{{ progress.finished.value?'已读':'标为已读' }}</span>
      </button>

      <!-- Right: zoom + toolbar toggle -->
      <div class="zoom-controls">
        <button class="nav-btn" title="缩小 (Ctrl+-)" @click="zoomOut">
          <span class="material-symbols-outlined">remove</span>
        </button>
        <span class="zoom-label" title="点击恢复 100%，拖动页面空白处或按住 Shift 滚轮可左右移动" @click="resetZoom">{{ scalePercent }}%</span>
        <button class="nav-btn" title="放大 (Ctrl++)" @click="zoomIn">
          <span class="material-symbols-outlined">add</span>
        </button>
      </div>

      <button
        class="bar-btn region-toggle"
        :class="{ active: showStructured }"
        :aria-pressed="showStructured"
        :title="showStructured ? '关闭论文分区' : '打开论文分区，默认使用轻量识别'"
        @click="toggleStructured"
      >
        <span class="material-symbols-outlined">dashboard</span>
        <span v-if="!showStructured">分区</span>
      </button>

      <div v-if="showStructured" class="parse-mode-wrapper" @keydown.esc="showParseMenu = false">
        <button
          class="bar-btn parse-mode-btn"
          :disabled="structuredLoading"
          :aria-expanded="showParseMenu"
          :title="'选择分区方式，当前为' + modeName"
          @click="toggleParseMenu"
        >
          <span>{{ modeName }}</span>
          <span class="material-symbols-outlined" :class="{ spinning: structuredLoading }">
            {{ structuredLoading ? 'sync' : 'expand_less' }}
          </span>
        </button>
        <div v-if="parseProgress" class="parse-progress">
          <div class="parse-progress-bar" :style="{ width: (parseProgress.done / parseProgress.total) * 100 + '%' }"></div>
          <span class="parse-progress-text">{{ parseProgress.done }}/{{ parseProgress.total }}</span>
        </div>
        <button v-if="reparseLoading" class="bar-btn cancel-btn" title="取消分区" @click="cancelReparse">
          <span class="material-symbols-outlined">close</span>
        </button>
        <div v-if="regionHint && !showParseMenu" role="status" class="parse-status-text">
          {{ regionHint }}
        </div>
        <Transition name="popup">
          <div v-if="showParseMenu" class="parse-menu" aria-label="论文分区">
            <div class="parse-menu-header">分区方式</div>
            <div v-if="parseMethodsChecking" class="parse-menu-loading">正在检测可用方式…</div>
            <button v-else-if="!methods.length" class="parse-menu-item" @click="checkParseMethods">
              检测失败，点击重试
            </button>
            <template v-else>
              <button
                v-for="option in options"
                :key="option.id"
                class="parse-menu-item"
                :class="{ active: currentParseMethod === option.id, disabled: !available(option.id) }"
                :disabled="!available(option.id)"
                :aria-pressed="currentParseMethod === option.id"
                @click="requestReparse(option.id)"
              >
                <span class="material-symbols-outlined parse-icon">{{ option.icon }}</span>
                <span class="parse-item-info">
                  <span class="parse-item-name">
                    {{ getParseMethodLabel(option.id) }}
                    <small v-if="!available(option.id)">服务端未安装</small>
                    <small v-else-if="option.id === 'native' || option.id === 'pymupdf'">默认</small>
                    <small v-else>可选模型</small>
                  </span>
                  <span class="parse-item-description">{{ option.description }}</span>
                </span>
                <span v-if="currentParseMethod === option.id" class="material-symbols-outlined parse-check">check</span>
              </button>
            </template>
            <div v-if="regionTypes.length" class="parse-settings">
              <label class="region-label-toggle">
                <input type="checkbox" :checked="showRegionLabels" @change="toggleRegionLabels" />
                显示区域标签
              </label>
              <div class="type-filter-chips">
                <button
                  v-for="t in regionTypes" :key="t" class="filter-chip"
                  :class="['chip-' + t, { active: !structuredFilter.size || structuredFilter.has(t) }]"
                  :aria-pressed="!structuredFilter.size || structuredFilter.has(t)"
                  @click="toggleStructuredFilter(t)"
                >{{ typeNames[t] || t }}</button>
              </div>
            </div>
            <p class="parse-hint">单击引用整块，拖动选择文字。组合表格可用 Alt + 单击引用子表。</p>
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
.dw-remember {
  display: block;
  margin: 0 0 16px;
  font-size: 13px;
}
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
  position: relative;
  flex: 1;
  min-width: 0;
  overflow: auto;
  /* One shared scroll range, as wide as the widest sheet. */
  display: grid;
  grid-template-columns: minmax(max-content, 1fr);
  grid-auto-rows: max-content;
  align-content: start;
  justify-items: start;
  gap: 8px;
  padding: 12px 0;
  background: #525659;
}

.pages-container::-webkit-scrollbar {
  height: 12px;
}

.pages-container::-webkit-scrollbar-thumb:horizontal {
  background: #85898d;
  border: 2px solid transparent;
  background-clip: padding-box;
}

.pages-container.panning {
  cursor: grabbing;
  user-select: none;
}

[data-theme="light"] .pages-container {
  background: #d0d0d0;
}

/* Page wrapper */
.page-wrapper {
  /* Center a sheet that fits. Otherwise stop at its own right edge when a wider sheet scrolls. */
  --space: calc(100% - var(--page-width));
  position: sticky;
  inset-inline-start: min(var(--space) / 2, var(--space));
  width: var(--page-width);
  background: white;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.3);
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
.highlight-rect.research {
  background: #ffcc3c;
  opacity: 0.42;
  outline: 1px solid #e6a91a;
}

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
  pointer-events: none;
  user-select: none;
  box-sizing: border-box;
  z-index: 6;
  transition: background-color 0.15s ease, border-color 0.15s ease;
  display: flex;
  align-items: flex-end;
  justify-content: flex-start;
  animation: region-fade-in 0.3s ease both;
}

.structured-region.region-hover {
  border-color: rgba(0, 200, 100, 0.9);
  background: rgba(0, 200, 100, 0.08);
}

.structured-region.region-figure {
  border-color: rgba(59, 130, 246, 0.5);
}

.structured-region.region-figure.region-hover {
  border-color: rgba(59, 130, 246, 0.9);
  background: rgba(59, 130, 246, 0.08);
}

.structured-region.region-table {
  border-color: rgba(168, 85, 247, 0.5);
}

.structured-region.region-table.region-hover {
  border-color: rgba(168, 85, 247, 0.9);
  background: rgba(168, 85, 247, 0.08);
}

.structured-region.region-formula {
  border-color: rgba(245, 158, 11, 0.5);
}

.structured-region.region-formula.region-hover {
  border-color: rgba(245, 158, 11, 0.9);
  background: rgba(245, 158, 11, 0.08);
}

.structured-region.region-heading {
  border-color: rgba(156, 163, 175, 0.4);
  border-style: solid;
  border-width: 0 0 1.5px 0;
}

.structured-region.region-heading.region-hover {
  border-color: rgba(156, 163, 175, 0.8);
  background: rgba(156, 163, 175, 0.06);
}

.structured-region.region-algorithm,
.structured-region.region-code {
  border-color: rgba(34, 197, 94, 0.5);
}

.structured-region.region-code.region-hover {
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

.structured-region.region-text.region-hover {
  border: 1px dashed rgba(148, 163, 184, 0.4);
  background: rgba(148, 163, 184, 0.04);
}

/* Selected region */
.structured-region.region-selected {
  border-color: var(--c-primary, #0891b2);
  border-style: solid !important;
  border-width: 2.5px !important;
  background: rgba(0, 242, 255, 0.1) !important;
  box-shadow: 0 0 8px rgba(0, 242, 255, 0.25);
}

.type-filter-chips {
  display: flex;
}

.filter-chip {
  cursor: pointer;
  border: 1px solid;
  border-radius: 8px;
  background: transparent;
}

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
  width: min(278px, 76vw);
  max-height: min(460px, 75vh);
  overflow-y: auto;
  padding: 5px;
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
  opacity: 0.7;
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

.pdf-bottom-bar .region-toggle,
.pdf-bottom-bar .parse-mode-btn {
  width: auto;
  padding: 0 5px;
  gap: 3px;
  margin-left: 0;
  opacity: 1;
  white-space: nowrap;
  font-size: 0.73rem;
  flex-shrink: 0;
}

.pdf-bottom-bar .parse-mode-btn {
  border: 1px solid var(--c-border, rgba(148, 163, 184, 0.28));
  padding-right: 2px;
}

.parse-icon {
  font-size: 19px;
}

.parse-item-name small {
  margin-left: 4px;
  color: var(--c-text-muted, #8899aa);
  font-size: 0.68rem;
}

.parse-item-description,
.parse-hint {
  font-size: 0.72rem;
  color: var(--c-text-muted, #8899aa);
  line-height: 1.5;
}

.parse-hint {
  padding: 8px 10px 6px;
  margin: 0;
}

.parse-settings {
  padding: 8px 10px 4px;
  border-top: 1px solid var(--c-border, rgba(148, 163, 184, 0.2));
}

.region-label-toggle {
  display: flex;
  gap: 6px;
  align-items: center;
  margin-bottom: 8px;
  color: var(--c-text-main);
  cursor: pointer;
}

.parse-mode-wrapper .type-filter-chips {
  flex-wrap: wrap;
  gap: 5px;
  margin: 0;
}

.parse-mode-wrapper .filter-chip {
  font-size: 0.7rem;
  padding: 2px 7px;
  color: var(--c-text-muted);
  border-color: var(--c-border, rgba(148, 163, 184, 0.35));
}

.parse-mode-wrapper .filter-chip.active {
  background: var(--c-primary-dim, rgba(35, 152, 192, 0.14));
  border-color: var(--c-primary, #0891b2);
  color: var(--c-text-main);
}

.parse-status-text {
  position: absolute;
  bottom: calc(100% + 9px);
  right: 0;
  min-width: 220px;
  width: max-content;
  max-width: min(300px, 76vw);
  background: var(--bg-card, #1e2336);
  color: var(--c-text-main, #e0e0e0);
  border: 1px solid var(--c-border, rgba(148, 163, 184, 0.25));
  padding: 9px 12px;
  border-radius: 9px;
  font-size: 0.75rem;
  line-height: 1.5;
  overflow-wrap: anywhere;
  z-index: 20;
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
  position: absolute;
  top: 0;
  left: 0;
  transform: translateY(-100%);
  white-space: nowrap;
}

.pdf-viewer button .material-symbols-outlined {
  pointer-events: none;
  max-width: 1.1em;
  overflow: hidden;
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
  /* 新选区的工具栏需要能盖住仍然打开的伴随窗口。 */
  z-index: 3001;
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
  container-type: inline-size;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  min-height: 32px;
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

.pdf-bottom-bar .memory-action {
  display: flex;
  width: auto;
  padding: 0 4px;
  white-space: nowrap;
  flex-shrink: 0;
  font: inherit;
  gap: 4px;
}
@container (max-width: 670px) {
  .memory-action > span:last-child, .bar-icon { display:none; }
}
@container (max-width: 460px) {
  .pdf-title { display:none; }
  .pdf-bottom-bar > .bar-btn { margin-left: 0; }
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
