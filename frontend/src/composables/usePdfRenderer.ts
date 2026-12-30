/**
 * PDF.js 渲染引擎 Composable
 * 管理 PDF 文档加载、页面渲染、缩放、滚动
 */
import { ref, shallowRef, computed, onBeforeUnmount } from 'vue'
import * as pdfjsLib from 'pdfjs-dist'

// 设置 worker
pdfjsLib.GlobalWorkerOptions.workerSrc = '/pdf.worker.min.mjs'

export interface PageInfo {
  pageNumber: number
  width: number
  height: number
  rendered: boolean
}

export interface PdfOutlineItem {
  title: string
  pageNum: number
  children: PdfOutlineItem[]
}

export function usePdfRenderer() {
  // Document state
  const pdfDoc = shallowRef<pdfjsLib.PDFDocumentProxy | null>(null)
  const totalPages = ref(0)
  const currentPage = ref(1)
  const scale = ref(1.0)
  const isLoading = ref(false)
  const loadError = ref<string | null>(null)
  const pages = shallowRef<PageInfo[]>([])

  // Rendering locks (prevent double-render)
  const renderingPages = new Set<number>()
  // Track render generation to cancel stale renders on zoom change
  let renderGeneration = 0

  // Scale presets
  const MIN_SCALE = 0.5
  const MAX_SCALE = 3.0
  const SCALE_STEP = 0.2
  // 渲染分辨率封顶：scale × dpr 超过该值时降低输出像素比，避免高倍缩放下位图内存爆炸
  const MAX_RENDER_PIXEL_RATIO = 3.0

  /**
   * 加载 PDF 文档
   */
  async function loadDocument(url: string): Promise<void> {
    isLoading.value = true
    loadError.value = null

    try {
      // Destroy previous document
      if (pdfDoc.value) {
        pdfDoc.value.destroy()
        pdfDoc.value = null
      }

      const loadingTask = pdfjsLib.getDocument({
        url,
        cMapUrl: 'https://cdn.jsdelivr.net/npm/pdfjs-dist@4.4.168/cmaps/',
        cMapPacked: true,
      })

      const doc = await loadingTask.promise
      pdfDoc.value = doc
      totalPages.value = doc.numPages
      currentPage.value = 1

      // Build page info
      const pageInfos: PageInfo[] = []
      for (let i = 1; i <= doc.numPages; i++) {
        const page = await doc.getPage(i)
        const viewport = page.getViewport({ scale: 1.0 })
        pageInfos.push({
          pageNumber: i,
          width: viewport.width,
          height: viewport.height,
          rendered: false,
        })
      }
      pages.value = pageInfos
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err)
      loadError.value = msg
      console.error('[PDF Renderer] Load failed:', msg)
    } finally {
      isLoading.value = false
    }
  }

  /**
   * 渲染单个页面到 canvas + textLayer
   */
  async function renderPage(
    pageNum: number,
    canvas: HTMLCanvasElement,
    textLayerDiv: HTMLDivElement,
  ): Promise<void> {
    if (!pdfDoc.value) return
    if (renderingPages.has(pageNum)) return

    renderingPages.add(pageNum)
    const gen = renderGeneration

    try {
      const page = await pdfDoc.value.getPage(pageNum)
      if (gen !== renderGeneration) return // scale changed, abort

      const viewport = page.getViewport({ scale: scale.value })

      // Setup canvas for HiDPI — 输出像素比封顶（scale×dpr ≤ MAX_RENDER_PIXEL_RATIO）
      const rawDpr = window.devicePixelRatio || 1
      const dpr = Math.min(rawDpr, Math.max(1, MAX_RENDER_PIXEL_RATIO / scale.value))
      canvas.width = Math.floor(viewport.width * dpr)
      canvas.height = Math.floor(viewport.height * dpr)
      // Don't set canvas.style.width/height — CSS stretches canvas to fill page-wrapper
      // This gives instant visual zoom (blurry stretch) before crisp re-render

      const ctx = canvas.getContext('2d')!
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

      // Render canvas
      await page.render({
        canvasContext: ctx,
        viewport,
      }).promise

      if (gen !== renderGeneration) return // scale changed, abort

      // Render text layer
      textLayerDiv.innerHTML = ''
      textLayerDiv.style.width = `${viewport.width}px`
      textLayerDiv.style.height = `${viewport.height}px`
      // Set scale factor CSS variable for PDF.js text layer precision
      textLayerDiv.style.setProperty('--scale-factor', String(scale.value))

      const textContent = await page.getTextContent()

      // Use PDF.js text layer rendering
      const textLayerTask = pdfjsLib.renderTextLayer({
        textContentSource: textContent,
        container: textLayerDiv,
        viewport,
      })
      await textLayerTask?.promise

      if (gen !== renderGeneration) return // scale changed, abort

      // Mark page as rendered
      const newPages = [...pages.value]
      const idx = newPages.findIndex(p => p.pageNumber === pageNum)
      if (idx >= 0) {
        newPages[idx] = { ...newPages[idx], rendered: true }
        pages.value = newPages
      }
    } catch (err) {
      if (gen !== renderGeneration) return // stale render, ignore error
      console.error(`[PDF Renderer] Render page ${pageNum} failed:`, err)
    } finally {
      renderingPages.delete(pageNum)
    }
  }

  /**
   * 释放视口外页面的位图与文本层，回收内存；下次进入视口时重新渲染
   */
  function releasePage(
    pageNum: number,
    canvas: HTMLCanvasElement,
    textLayerDiv: HTMLDivElement,
  ): void {
    if (renderingPages.has(pageNum)) return // 渲染中的页面不回收
    const idx = pages.value.findIndex(p => p.pageNumber === pageNum)
    if (idx < 0 || !pages.value[idx].rendered) return
    // 置 0 尺寸释放 canvas 位图
    canvas.width = 0
    canvas.height = 0
    textLayerDiv.innerHTML = ''
    const newPages = [...pages.value]
    newPages[idx] = { ...newPages[idx], rendered: false }
    pages.value = newPages
  }

  /**
   * 缩放控制
   */
  function zoomIn(): void {
    scale.value = Math.min(scale.value + SCALE_STEP, MAX_SCALE)
  }

  function zoomOut(): void {
    scale.value = Math.max(scale.value - SCALE_STEP, MIN_SCALE)
  }

  function setScale(s: number): void {
    scale.value = Math.max(MIN_SCALE, Math.min(s, MAX_SCALE))
  }

  function resetZoom(): void {
    scale.value = 1.0
  }

  /**
   * 标记所有页面为未渲染并废弃正在进行的渲染
   */
  function invalidateRenders(): void {
    renderGeneration++
    renderingPages.clear()
    const newPages = pages.value.map(p => ({ ...p, rendered: false }))
    pages.value = newPages
  }

  /**
   * 获取 PDF 目录/大纲
   */
  async function getOutline(): Promise<PdfOutlineItem[]> {
    if (!pdfDoc.value) return []
    try {
      const outline = await pdfDoc.value.getOutline()
      if (!outline) return []
      return await buildOutlineTree(outline)
    } catch {
      return []
    }
  }

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  async function buildOutlineTree(items: any[]): Promise<PdfOutlineItem[]> {
    const result: PdfOutlineItem[] = []
    for (const item of items) {
      let pageNum = 0
      if (item.dest) {
        try {
          // dest can be a string name or an array [pageRef, ...]
          const dest = typeof item.dest === 'string'
            ? await pdfDoc.value!.getDestination(item.dest)
            : item.dest
          if (dest && dest[0]) {
            const pageIndex = await pdfDoc.value!.getPageIndex(dest[0])
            pageNum = pageIndex + 1
          }
        } catch { /* ignore dest resolve errors */ }
      }
      const children = item.items?.length ? await buildOutlineTree(item.items) : []
      result.push({ title: item.title, pageNum, children })
    }
    return result
  }

  /**
   * 页面导航
   */
  function goToPage(page: number): void {
    if (page >= 1 && page <= totalPages.value) {
      currentPage.value = page
    }
  }

  function nextPage(): void {
    goToPage(currentPage.value + 1)
  }

  function prevPage(): void {
    goToPage(currentPage.value - 1)
  }

  /**
   * 销毁
   */
  function destroy(): void {
    if (pdfDoc.value) {
      pdfDoc.value.destroy()
      pdfDoc.value = null
    }
    renderingPages.clear()
    pages.value = []
    totalPages.value = 0
  }

  onBeforeUnmount(destroy)

  const scalePercent = computed(() => Math.round(scale.value * 100))

  return {
    // State
    pdfDoc,
    totalPages,
    currentPage,
    scale,
    scalePercent,
    isLoading,
    loadError,
    pages,

    // Actions
    loadDocument,
    renderPage,
    releasePage,
    invalidateRenders,
    zoomIn,
    zoomOut,
    setScale,
    resetZoom,
    getOutline,
    goToPage,
    nextPage,
    prevPage,
    destroy,
  }
}
