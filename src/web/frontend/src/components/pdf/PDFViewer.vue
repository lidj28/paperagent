<template>
  <div class="pdf-viewer" ref="containerRef">
    <!-- 工具栏 -->
    <div class="pdf-toolbar">
      <div class="toolbar-left">
        <n-button size="small" @click="zoomOut" :disabled="scale <= 0.5">
          <template #icon><n-icon><zoom-out-icon /></n-icon></template>
        </n-button>
        <span class="zoom-level">{{ Math.round(scale * 100) }}%</span>
        <n-button size="small" @click="zoomIn" :disabled="scale >= 3">
          <template #icon><n-icon><zoom-in-icon /></n-icon></template>
        </n-button>
      </div>
      <div class="toolbar-center">
        <span class="page-info">{{ currentPage }} / {{ totalPages }}</span>
      </div>
      <div class="toolbar-right">
        <n-button size="small" quaternary @click="fitWidth">
          适应宽度
        </n-button>
      </div>
    </div>

    <!-- 选区提示 -->
    <div v-if="selectedText" class="selection-hint">
      <div class="selection-preview">
        <span class="selection-label">已选中:</span>
        <span class="selection-text">{{ truncateText(selectedText, 100) }}</span>
      </div>
      <n-button size="tiny" type="primary" @click="confirmSelection">
        引用此内容提问
      </n-button>
      <n-button size="tiny" quaternary @click="clearSelection">
        取消
      </n-button>
    </div>

    <!-- PDF页面容器 -->
    <div class="pdf-pages" ref="pagesRef" @scroll="handleScroll">
      <n-spin v-if="loading" class="loading-spinner" />
      <div v-if="error" class="error-message">
        <n-icon size="48"><alert-icon /></n-icon>
        <p>{{ error }}</p>
        <n-button @click="loadPdf">重试</n-button>
      </div>
      <div
        v-for="pageNum in totalPages"
        :key="pageNum"
        :ref="el => setPageRef(pageNum, el)"
        class="pdf-page-wrapper"
        :data-page="pageNum"
      >
        <canvas :ref="el => setCanvasRef(pageNum, el)" class="pdf-canvas"></canvas>
        <div :ref="el => setTextLayerRef(pageNum, el)" class="text-layer"></div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted, watch, nextTick, h } from 'vue'
import { NButton, NIcon, NSpin } from 'naive-ui'
import { Icon } from '@iconify/vue'
import * as pdfjsLib from 'pdfjs-dist'

// 设置worker
pdfjsLib.GlobalWorkerOptions.workerSrc = `https://cdnjs.cloudflare.com/ajax/libs/pdf.js/${pdfjsLib.version}/pdf.worker.min.mjs`

// 图标
const ZoomInIcon = { render: () => h(Icon, { icon: 'lucide:zoom-in' }) }
const ZoomOutIcon = { render: () => h(Icon, { icon: 'lucide:zoom-out' }) }
const AlertIcon = { render: () => h(Icon, { icon: 'lucide:alert-circle' }) }

// Props
const props = defineProps<{
  pdfUrl: string
}>()

// Emits
const emit = defineEmits<{
  (e: 'selection', data: { text: string; pageIndex: number; bbox?: { x0: number; y0: number; x1: number; y1: number } }): void
  (e: 'pageChange', pageNum: number): void
}>()

// Refs
const containerRef = ref<HTMLElement | null>(null)
const pagesRef = ref<HTMLElement | null>(null)
const pageRefs = ref<Map<number, HTMLElement>>(new Map())
const canvasRefs = ref<Map<number, HTMLCanvasElement>>(new Map())
const textLayerRefs = ref<Map<number, HTMLElement>>(new Map())

// State
const loading = ref(false)
const error = ref('')
const scale = ref(1.0)
const currentPage = ref(1)
const totalPages = ref(0)
const selectedText = ref('')
const selectionPageIndex = ref(0)

// PDF document
let pdfDoc: pdfjsLib.PDFDocumentProxy | null = null
let renderTasks: Map<number, pdfjsLib.RenderTask> = new Map()

// 设置refs的辅助函数
function setPageRef(pageNum: number, el: any) {
  if (el) pageRefs.value.set(pageNum, el as HTMLElement)
}

function setCanvasRef(pageNum: number, el: any) {
  if (el) canvasRefs.value.set(pageNum, el as HTMLCanvasElement)
}

function setTextLayerRef(pageNum: number, el: any) {
  if (el) textLayerRefs.value.set(pageNum, el as HTMLElement)
}

// 加载PDF
async function loadPdf() {
  if (!props.pdfUrl) return

  loading.value = true
  error.value = ''

  try {
    const loadingTask = pdfjsLib.getDocument(props.pdfUrl)
    pdfDoc = await loadingTask.promise
    totalPages.value = pdfDoc.numPages

    await nextTick()
    await renderAllPages()
    setupSelectionListener()
  } catch (e: any) {
    error.value = e.message || '加载PDF失败'
    console.error('PDF load error:', e)
  } finally {
    loading.value = false
  }
}

// 渲染所有页面
async function renderAllPages() {
  if (!pdfDoc) return

  for (let pageNum = 1; pageNum <= pdfDoc.numPages; pageNum++) {
    await renderPage(pageNum)
  }
}

// 渲染单个页面
async function renderPage(pageNum: number) {
  if (!pdfDoc) return

  const canvas = canvasRefs.value.get(pageNum)
  const textLayer = textLayerRefs.value.get(pageNum)
  if (!canvas || !textLayer) return

  // 取消之前的渲染任务
  const existingTask = renderTasks.get(pageNum)
  if (existingTask) {
    existingTask.cancel()
  }

  try {
    const page = await pdfDoc.getPage(pageNum)
    const viewport = page.getViewport({ scale: scale.value })

    // 设置canvas尺寸
    const context = canvas.getContext('2d')
    if (!context) return

    canvas.height = viewport.height
    canvas.width = viewport.width

    // 渲染页面
    const renderTask = page.render({
      canvasContext: context,
      viewport: viewport
    })
    renderTasks.set(pageNum, renderTask)
    await renderTask.promise

    // 渲染文本层
    const textContent = await page.getTextContent()
    textLayer.innerHTML = ''
    textLayer.style.width = `${viewport.width}px`
    textLayer.style.height = `${viewport.height}px`

    // 使用pdfjsLib的TextLayer
    pdfjsLib.renderTextLayer({
      textContentSource: textContent,
      container: textLayer,
      viewport: viewport,
      textDivs: []
    })
  } catch (e: any) {
    if (e.name !== 'RenderingCancelledException') {
      console.error(`Render page ${pageNum} error:`, e)
    }
  }
}

// 设置选区监听
function setupSelectionListener() {
  document.addEventListener('mouseup', handleMouseUp)
}

// 处理鼠标抬起（选区完成）
function handleMouseUp() {
  const selection = window.getSelection()
  if (!selection || selection.isCollapsed) {
    return
  }

  const text = selection.toString().trim()
  if (!text) return

  // 检查选区是否在PDF容器内
  const range = selection.getRangeAt(0)
  const container = range.commonAncestorContainer
  if (!pagesRef.value?.contains(container as Node)) {
    return
  }

  // 获取页码
  let pageElement = container as HTMLElement
  while (pageElement && !pageElement.dataset?.page) {
    pageElement = pageElement.parentElement as HTMLElement
  }
  const pageNum = pageElement?.dataset?.page ? parseInt(pageElement.dataset.page) : 1

  selectedText.value = text
  selectionPageIndex.value = pageNum - 1 // 转为0-indexed
}

// 确认选区
function confirmSelection() {
  if (selectedText.value) {
    emit('selection', {
      text: selectedText.value,
      pageIndex: selectionPageIndex.value
    })
  }
  clearSelection()
}

// 清除选区
function clearSelection() {
  selectedText.value = ''
  window.getSelection()?.removeAllRanges()
}

// 截断文本
function truncateText(text: string, maxLen: number): string {
  if (text.length <= maxLen) return text
  return text.slice(0, maxLen) + '...'
}

// 缩放
function zoomIn() {
  if (scale.value < 3) {
    scale.value = Math.min(3, scale.value + 0.25)
    renderAllPages()
  }
}

function zoomOut() {
  if (scale.value > 0.5) {
    scale.value = Math.max(0.5, scale.value - 0.25)
    renderAllPages()
  }
}

function fitWidth() {
  if (!containerRef.value || !pdfDoc) return
  const containerWidth = containerRef.value.clientWidth - 40 // padding
  // 假设页面宽度为612点（标准US Letter）
  scale.value = containerWidth / 612
  renderAllPages()
}

// 滚动处理
function handleScroll() {
  if (!pagesRef.value) return

  const scrollTop = pagesRef.value.scrollTop
  const containerHeight = pagesRef.value.clientHeight

  // 找到当前可见页面
  for (const [pageNum, pageEl] of pageRefs.value) {
    const rect = pageEl.getBoundingClientRect()
    const containerRect = pagesRef.value.getBoundingClientRect()

    if (rect.top <= containerRect.top + containerHeight / 2 &&
        rect.bottom >= containerRect.top + containerHeight / 2) {
      if (currentPage.value !== pageNum) {
        currentPage.value = pageNum
        emit('pageChange', pageNum)
      }
      break
    }
  }
}

// 跳转到指定页面
function scrollToPage(pageNum: number) {
  const pageEl = pageRefs.value.get(pageNum)
  if (pageEl && pagesRef.value) {
    pageEl.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
}

// 暴露方法
defineExpose({
  scrollToPage,
  getCurrentPage: () => currentPage.value
})

// 监听URL变化
watch(() => props.pdfUrl, () => {
  loadPdf()
}, { immediate: true })

// 清理
onUnmounted(() => {
  document.removeEventListener('mouseup', handleMouseUp)
  for (const task of renderTasks.values()) {
    task.cancel()
  }
  pdfDoc?.destroy()
})
</script>

<style scoped>
.pdf-viewer {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: #525659;
}

.pdf-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 12px;
  background: #404040;
  border-bottom: 1px solid #333;
}

.toolbar-left,
.toolbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.zoom-level {
  color: #fff;
  font-size: 12px;
  min-width: 45px;
  text-align: center;
}

.page-info {
  color: #fff;
  font-size: 14px;
}

.selection-hint {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: #f0f9ff;
  border-bottom: 1px solid #bae6fd;
}

.selection-preview {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 8px;
  overflow: hidden;
}

.selection-label {
  font-weight: 500;
  color: #0369a1;
  white-space: nowrap;
}

.selection-text {
  color: #475569;
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pdf-pages {
  flex: 1;
  overflow-y: auto;
  padding: 20px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 20px;
}

.loading-spinner {
  margin: 100px auto;
}

.error-message {
  text-align: center;
  color: #fff;
  padding: 40px;
}

.error-message p {
  margin: 16px 0;
}

.pdf-page-wrapper {
  position: relative;
  background: #fff;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.3);
}

.pdf-canvas {
  display: block;
}

.text-layer {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  overflow: hidden;
  opacity: 0.2;
  line-height: 1.0;
}

.text-layer > span {
  position: absolute;
  white-space: pre;
  color: transparent;
  pointer-events: all;
}

.text-layer ::selection {
  background: rgba(0, 100, 200, 0.3);
}
</style>
