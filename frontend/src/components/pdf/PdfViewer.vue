<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted, nextTick, shallowRef } from 'vue'
import { getPdfUrl, type SessionDetail } from '@/api/pdfChat'
import { useGlobalPdfSelection } from '@/composables/usePdfSelection'
import * as pdfjsLib from 'pdfjs-dist'

// 设置 PDF.js worker - 从 public 目录加载以避免 Vite/ESM 兼容性问题
pdfjsLib.GlobalWorkerOptions.workerSrc = '/pdf.worker.min.mjs'

const props = defineProps<{
  session: SessionDetail
}>()

const emit = defineEmits<{
  (e: 'selection-added'): void
}>()

// PDF.js 相关 - 使用 shallowRef 避免 Vue Proxy 包装（私有字段不兼容 Proxy）
const pdfDoc = shallowRef<pdfjsLib.PDFDocumentProxy | null>(null)
const containerRef = ref<HTMLDivElement | null>(null)
const pagesContainerRef = ref<HTMLDivElement | null>(null)

// 状态
const currentPage = ref(1)
const totalPages = ref(0)
const zoom = ref(100)
const isLoading = ref(true)
const loadError = ref<string | null>(null)
const renderedPages = ref<Set<number>>(new Set())

// 选区管理
const { addSelection, activeSelections, hasActiveSelection } = useGlobalPdfSelection()

// PDF URL
const pdfUrl = computed(() => getPdfUrl(props.session.id))

// 加载 PDF
async function loadPdf() {
  isLoading.value = true
  loadError.value = null
  renderedPages.value = new Set()

  try {
    const loadingTask = pdfjsLib.getDocument(pdfUrl.value)
    pdfDoc.value = await loadingTask.promise
    totalPages.value = pdfDoc.value.numPages

    // 渲染当前页面
    await renderVisiblePages()
  } catch (error) {
    console.error('Failed to load PDF:', error)
    loadError.value = error instanceof Error ? error.message : 'Failed to load PDF'
  } finally {
    isLoading.value = false
  }
}

// 渲染可见页面
async function renderVisiblePages() {
  if (!pdfDoc.value || !pagesContainerRef.value) return

  const container = pagesContainerRef.value
  const scrollTop = container.scrollTop
  const viewportHeight = container.clientHeight

  // 计算需要渲染的页面范围
  const scale = zoom.value / 100
  const firstPage = pdfDoc.value.getPage(1)
  const pageProxy = await firstPage
  const viewport = pageProxy.getViewport({ scale: 1 })
  const estimatedPageHeight = viewport.height * scale + 20 // 20px margin

  const startPage = Math.max(1, Math.floor(scrollTop / estimatedPageHeight))
  const endPage = Math.min(totalPages.value, Math.ceil((scrollTop + viewportHeight) / estimatedPageHeight) + 1)

  // 更新当前页码
  currentPage.value = startPage + 1

  // 渲染可见页面
  for (let pageNum = startPage; pageNum <= endPage; pageNum++) {
    if (!renderedPages.value.has(pageNum)) {
      await renderPage(pageNum)
    }
  }
}

// 渲染单个页面
async function renderPage(pageNum: number) {
  if (!pdfDoc.value || !pagesContainerRef.value) return
  if (renderedPages.value.has(pageNum)) return

  renderedPages.value.add(pageNum)

  try {
    const page = await pdfDoc.value.getPage(pageNum)
    const scale = zoom.value / 100
    const viewport = page.getViewport({ scale })

    // 获取或创建页面容器
    let pageContainer = pagesContainerRef.value.querySelector(`[data-page="${pageNum}"]`) as HTMLDivElement
    if (!pageContainer) {
      pageContainer = document.createElement('div')
      pageContainer.className = 'pdf-page'
      pageContainer.dataset.page = String(pageNum)
      pageContainer.style.width = `${viewport.width}px`
      pageContainer.style.height = `${viewport.height}px`

      // 按顺序插入
      const existingPages = pagesContainerRef.value.querySelectorAll('.pdf-page')
      let inserted = false
      for (const existing of existingPages) {
        const existingNum = parseInt(existing.getAttribute('data-page') || '0')
        if (existingNum > pageNum) {
          pagesContainerRef.value.insertBefore(pageContainer, existing)
          inserted = true
          break
        }
      }
      if (!inserted) {
        pagesContainerRef.value.appendChild(pageContainer)
      }
    }

    // 清空并重新渲染
    pageContainer.innerHTML = ''

    // 高 DPI 支持
    const outputScale = window.devicePixelRatio || 1
    const scaledViewport = page.getViewport({ scale: scale * outputScale })

    pageContainer.style.width = `${viewport.width}px`
    pageContainer.style.height = `${viewport.height}px`

    // 创建 canvas - 使用高分辨率渲染
    const canvas = document.createElement('canvas')
    canvas.className = 'pdf-canvas'
    canvas.width = scaledViewport.width
    canvas.height = scaledViewport.height
    canvas.style.width = `${viewport.width}px`
    canvas.style.height = `${viewport.height}px`

    const context = canvas.getContext('2d')!

    // 渲染 PDF 页面到 canvas（使用高分辨率 viewport）
    await page.render({
      canvasContext: context,
      viewport: scaledViewport,
    }).promise

    pageContainer.appendChild(canvas)

    // 创建文本层 (PDF.js 4.x API)
    const textLayerDiv = document.createElement('div')
    textLayerDiv.className = 'text-layer'

    const textContent = await page.getTextContent()

    // 使用 PDF.js 4.x 的 TextLayer
    const textLayer = new pdfjsLib.TextLayer({
      textContentSource: textContent,
      container: textLayerDiv,
      viewport,
    })
    await textLayer.render()

    pageContainer.appendChild(textLayerDiv)

    // 创建高亮层
    const highlightLayer = document.createElement('div')
    highlightLayer.className = 'highlight-layer'
    highlightLayer.dataset.pageIndex = String(pageNum - 1)
    pageContainer.appendChild(highlightLayer)

    // 添加选区事件监听
    textLayerDiv.addEventListener('mouseup', (e) => handleTextSelection(e, pageNum - 1))

  } catch (error) {
    console.error(`Failed to render page ${pageNum}:`, error)
    renderedPages.value.delete(pageNum)
  }
}

// 处理文本选区
function handleTextSelection(event: MouseEvent, pageIndex: number) {
  const selection = window.getSelection()
  if (!selection || selection.isCollapsed || !selection.toString().trim()) return

  const selectedText = selection.toString().trim()
  if (!selectedText) return

  // 获取选区边界框
  const range = selection.getRangeAt(0)
  const rects = range.getClientRects()
  if (rects.length === 0) return

  // 获取页面容器位置
  const pageContainer = (event.target as HTMLElement).closest('.pdf-page')
  if (!pageContainer) return

  const pageRect = pageContainer.getBoundingClientRect()
  const scale = zoom.value / 100

  // 计算相对于页面的 bbox
  const firstRect = rects[0]
  const lastRect = rects[rects.length - 1]

  const bbox = {
    x0: (Math.min(firstRect.left, lastRect.left) - pageRect.left) / scale,
    y0: (Math.min(firstRect.top, lastRect.top) - pageRect.top) / scale,
    x1: (Math.max(firstRect.right, lastRect.right) - pageRect.left) / scale,
    y1: (Math.max(firstRect.bottom, lastRect.bottom) - pageRect.top) / scale,
  }

  // 添加选区
  addSelection({
    type: 'text',
    text: selectedText,
    pageIndex,
    bbox,
  })

  // 添加视觉高亮
  addHighlight(pageIndex, bbox)

  // 通知父组件
  emit('selection-added')

  // 清除浏览器选区
  selection.removeAllRanges()
}

// 添加高亮
function addHighlight(pageIndex: number, bbox: { x0: number; y0: number; x1: number; y1: number }) {
  const highlightLayer = pagesContainerRef.value?.querySelector(
    `.highlight-layer[data-page-index="${pageIndex}"]`
  )
  if (!highlightLayer) return

  const scale = zoom.value / 100
  const highlight = document.createElement('div')
  highlight.className = 'selection-highlight'
  highlight.style.left = `${bbox.x0 * scale}px`
  highlight.style.top = `${bbox.y0 * scale}px`
  highlight.style.width = `${(bbox.x1 - bbox.x0) * scale}px`
  highlight.style.height = `${(bbox.y1 - bbox.y0) * scale}px`

  highlightLayer.appendChild(highlight)
}

// 清除所有高亮
function clearHighlights() {
  const highlights = pagesContainerRef.value?.querySelectorAll('.selection-highlight')
  highlights?.forEach(h => h.remove())
}

// 重新渲染（缩放变化时）
async function rerender() {
  renderedPages.value = new Set()
  if (pagesContainerRef.value) {
    pagesContainerRef.value.innerHTML = ''
  }
  await renderVisiblePages()
}

// 缩放控制
function zoomIn() {
  zoom.value = Math.min(zoom.value + 25, 300)
}

function zoomOut() {
  zoom.value = Math.max(zoom.value - 25, 50)
}

function resetZoom() {
  zoom.value = 100
}

// 页面导航
function goToPage(page: number) {
  if (page < 1 || page > totalPages.value || !pagesContainerRef.value) return

  currentPage.value = page
  const pageContainer = pagesContainerRef.value.querySelector(`[data-page="${page}"]`)
  if (pageContainer) {
    pageContainer.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
}

function prevPage() {
  goToPage(currentPage.value - 1)
}

function nextPage() {
  goToPage(currentPage.value + 1)
}

// 监听缩放变化
watch(zoom, async () => {
  await nextTick()
  await rerender()
})

// 监听 session 变化
watch(() => props.session.id, async () => {
  await loadPdf()
})

// 监听活动选区变化，更新高亮
watch(activeSelections, (selections) => {
  clearHighlights()
  for (const sel of selections) {
    if (sel.bbox) {
      addHighlight(sel.pageIndex, sel.bbox)
    }
  }
}, { deep: true })

// 滚动处理（懒加载）
let scrollTimeout: number | null = null
function handleScroll() {
  if (scrollTimeout) {
    clearTimeout(scrollTimeout)
  }
  scrollTimeout = window.setTimeout(() => {
    renderVisiblePages()
  }, 100)
}

onMounted(async () => {
  await loadPdf()

  // 添加滚动监听
  pagesContainerRef.value?.addEventListener('scroll', handleScroll)
})

onUnmounted(() => {
  pagesContainerRef.value?.removeEventListener('scroll', handleScroll)
  if (scrollTimeout) {
    clearTimeout(scrollTimeout)
  }
})
</script>

<template>
  <div ref="containerRef" class="pdf-viewer">
    <!-- Loading Overlay -->
    <div v-if="isLoading" class="loading-overlay">
      <span class="material-symbols-outlined spinning text-cyan" style="font-size: 48px;">sync</span>
      <p class="text-muted" style="margin-top: 12px;">Loading PDF...</p>
    </div>

    <!-- Error State -->
    <div v-else-if="loadError" class="error-overlay">
      <span class="material-symbols-outlined text-red" style="font-size: 48px;">error</span>
      <p style="margin-top: 12px;">{{ loadError }}</p>
      <a :href="pdfUrl" target="_blank" class="btn-cyber" style="margin-top: 16px;">
        <span class="material-symbols-outlined">open_in_new</span>
        Open in Browser
      </a>
    </div>

    <!-- PDF Pages Container -->
    <div ref="pagesContainerRef" class="pdf-pages-container">
      <!-- Pages will be rendered here dynamically -->
    </div>

    <!-- Page Navigation -->
    <div class="page-nav">
      <button class="nav-btn" :disabled="currentPage <= 1" @click="prevPage">
        <span class="material-symbols-outlined">chevron_left</span>
      </button>
      <span class="page-indicator">
        {{ currentPage }} / {{ totalPages }}
      </span>
      <button class="nav-btn" :disabled="currentPage >= totalPages" @click="nextPage">
        <span class="material-symbols-outlined">chevron_right</span>
      </button>
    </div>

    <!-- Zoom Controls -->
    <div class="zoom-controls">
      <button class="zoom-btn" title="Zoom Out" @click="zoomOut">
        <span class="material-symbols-outlined">remove</span>
      </button>
      <button class="zoom-label" title="Reset Zoom" @click="resetZoom">
        {{ zoom }}%
      </button>
      <button class="zoom-btn" title="Zoom In" @click="zoomIn">
        <span class="material-symbols-outlined">add</span>
      </button>
    </div>

    <!-- Selection Indicator -->
    <div v-if="hasActiveSelection" class="selection-indicator">
      <span class="material-symbols-outlined">format_quote</span>
      Selection active
    </div>

    <!-- PDF Info Bar -->
    <div class="pdf-info-bar">
      <span class="material-symbols-outlined" style="font-size: 14px;">description</span>
      <span class="pdf-title">{{ session.filename }}</span>
      <span class="pdf-pages">{{ session.page_count }} pages</span>
    </div>
  </div>
</template>

<style scoped>
.pdf-viewer {
  width: 100%;
  height: 100%;
  position: relative;
  overflow: hidden;
  background: #1a1a1a;
}

.pdf-pages-container {
  width: 100%;
  height: calc(100% - 28px);
  overflow: auto;
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 20px;
  gap: 20px;
}

.pdf-page {
  position: relative;
  background: white;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.3);
  flex-shrink: 0;
}

.pdf-canvas {
  display: block;
}

.text-layer {
  position: absolute;
  left: 0;
  top: 0;
  right: 0;
  bottom: 0;
  overflow: hidden;
  opacity: 0.3;
  line-height: 1;
  pointer-events: auto;
}

.text-layer > span {
  color: transparent;
  position: absolute;
  white-space: pre;
  transform-origin: 0% 0%;
}

.text-layer ::selection {
  background: rgba(0, 200, 255, 0.4);
}

.highlight-layer {
  position: absolute;
  left: 0;
  top: 0;
  right: 0;
  bottom: 0;
  pointer-events: none;
}

.selection-highlight {
  position: absolute;
  background: rgba(0, 200, 255, 0.25);
  border: 1px solid rgba(0, 200, 255, 0.6);
  border-radius: 2px;
  pointer-events: none;
}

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

/* Page Navigation */
.page-nav {
  position: absolute;
  top: 12px;
  left: 50%;
  transform: translateX(-50%);
  display: flex;
  align-items: center;
  gap: 8px;
  background: var(--bg-panel);
  border: var(--border-base);
  border-radius: 6px;
  padding: 4px 8px;
  z-index: 20;
  opacity: 0.9;
  transition: opacity 0.2s ease;
}

.page-nav:hover {
  opacity: 1;
}

.nav-btn {
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.15s ease;
}

.nav-btn:hover:not(:disabled) {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.nav-btn:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

.page-indicator {
  font-size: 0.8rem;
  color: var(--c-text-main);
  min-width: 60px;
  text-align: center;
}

/* Zoom Controls */
.zoom-controls {
  position: absolute;
  bottom: 40px;
  left: 50%;
  transform: translateX(-50%);
  display: flex;
  align-items: center;
  gap: 2px;
  background: var(--bg-panel);
  border: var(--border-base);
  border-radius: 6px;
  padding: 2px;
  z-index: 20;
  opacity: 0.8;
  transition: opacity 0.2s ease;
}

.zoom-controls:hover {
  opacity: 1;
}

.zoom-btn {
  width: 26px;
  height: 26px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.15s ease;
}

.zoom-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.zoom-btn .material-symbols-outlined {
  font-size: 16px;
}

.zoom-label {
  min-width: 40px;
  height: 26px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  font-size: 0.7rem;
  cursor: pointer;
}

.zoom-label:hover {
  color: var(--c-primary);
}

/* Selection Indicator */
.selection-indicator {
  position: absolute;
  top: 12px;
  right: 12px;
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  background: var(--c-primary-dim);
  border: 1px solid var(--c-primary);
  border-radius: 16px;
  font-size: 0.75rem;
  color: var(--c-primary);
  z-index: 20;
}

.selection-indicator .material-symbols-outlined {
  font-size: 14px;
}

/* PDF Info Bar */
.pdf-info-bar {
  position: absolute;
  bottom: 0;
  left: 0;
  right: 0;
  height: 28px;
  background: var(--bg-panel);
  border-top: var(--border-base);
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 0 12px;
  font-size: 0.7rem;
}

.pdf-title {
  flex: 1;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.pdf-pages {
  color: var(--c-text-muted);
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
