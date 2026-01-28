/**
 * PDF 选区管理 Composable
 * 管理文本选区状态、历史、多选区组合
 */
import { computed, shallowRef } from 'vue'

// 选区类型 - 与后端 SelectionType 对齐
export type SelectionType = 'text' | 'bbox' | 'table_cell' | 'element'

// 单个选区
export interface PdfSelection {
  id: string
  type: SelectionType
  text: string
  pageIndex: number
  bbox: { x0: number; y0: number; x1: number; y1: number } | null
  elementId?: string
  row?: number
  col?: number
  timestamp: number
}

// 选区历史条目
export interface SelectionHistoryEntry {
  selection: PdfSelection
  highlighted: boolean
}

// 生成唯一选区ID
function generateSelectionId(): string {
  return `sel_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`
}

export function usePdfSelection() {
  // 当前活动选区列表（支持多选区）
  const activeSelections = shallowRef<PdfSelection[]>([])

  // 选区历史（持久化）
  const selectionHistory = shallowRef<SelectionHistoryEntry[]>([])

  // 最大历史条目数
  const MAX_HISTORY = 50

  /**
   * 添加新选区
   */
  function addSelection(params: {
    type: SelectionType
    text: string
    pageIndex: number
    bbox?: { x0: number; y0: number; x1: number; y1: number }
    elementId?: string
    row?: number
    col?: number
  }): PdfSelection {
    const selection: PdfSelection = {
      id: generateSelectionId(),
      type: params.type,
      text: params.text,
      pageIndex: params.pageIndex,
      bbox: params.bbox || null,
      elementId: params.elementId,
      row: params.row,
      col: params.col,
      timestamp: Date.now(),
    }

    // 添加到活动选区
    activeSelections.value = [...activeSelections.value, selection]

    // 添加到历史
    const historyEntry: SelectionHistoryEntry = {
      selection,
      highlighted: true,
    }
    const newHistory = [historyEntry, ...selectionHistory.value].slice(0, MAX_HISTORY)
    selectionHistory.value = newHistory

    return selection
  }

  /**
   * 移除活动选区
   */
  function removeSelection(selectionId: string): void {
    activeSelections.value = activeSelections.value.filter(s => s.id !== selectionId)
  }

  /**
   * 清除所有活动选区
   */
  function clearActiveSelections(): void {
    activeSelections.value = []
  }

  /**
   * 切换历史条目的高亮状态
   */
  function toggleHistoryHighlight(selectionId: string): void {
    selectionHistory.value = selectionHistory.value.map(entry =>
      entry.selection.id === selectionId
        ? { ...entry, highlighted: !entry.highlighted }
        : entry
    )
  }

  /**
   * 从历史恢复选区到活动列表
   */
  function restoreFromHistory(selectionId: string): void {
    const entry = selectionHistory.value.find(e => e.selection.id === selectionId)
    if (entry && !activeSelections.value.find(s => s.id === selectionId)) {
      activeSelections.value = [...activeSelections.value, entry.selection]
    }
  }

  /**
   * 获取用于发送给后端的选区上下文（多选区合并）
   */
  const selectionContext = computed(() => {
    if (activeSelections.value.length === 0) return null

    // 单选区直接返回
    if (activeSelections.value.length === 1) {
      const sel = activeSelections.value[0]
      return {
        type: sel.type,
        text: sel.text,
        page_index: sel.pageIndex,
        bbox: sel.bbox,
        element_id: sel.elementId,
        row: sel.row,
        col: sel.col,
      }
    }

    // 多选区：合并文本，取第一个选区的类型和页码
    const combinedText = activeSelections.value
      .map(s => s.text)
      .join('\n---\n')

    const first = activeSelections.value[0]
    return {
      type: first.type,
      text: combinedText,
      page_index: first.pageIndex,
      bbox: first.bbox,
      element_id: first.elementId,
    }
  })

  /**
   * 选区摘要（用于UI展示）
   */
  const selectionSummary = computed(() => {
    if (activeSelections.value.length === 0) return null

    const count = activeSelections.value.length
    const totalChars = activeSelections.value.reduce((sum, s) => sum + s.text.length, 0)
    const pages = [...new Set(activeSelections.value.map(s => s.pageIndex + 1))].sort((a, b) => a - b)

    return {
      count,
      totalChars,
      pages,
      preview: activeSelections.value[0].text.slice(0, 100) + (activeSelections.value[0].text.length > 100 ? '...' : ''),
    }
  })

  /**
   * 是否有活动选区
   */
  const hasActiveSelection = computed(() => activeSelections.value.length > 0)

  return {
    // State
    activeSelections,
    selectionHistory,

    // Computed
    selectionContext,
    selectionSummary,
    hasActiveSelection,

    // Actions
    addSelection,
    removeSelection,
    clearActiveSelections,
    toggleHistoryHighlight,
    restoreFromHistory,
  }
}

// 创建全局单例以在组件间共享
let globalInstance: ReturnType<typeof usePdfSelection> | null = null

export function useGlobalPdfSelection() {
  if (!globalInstance) {
    globalInstance = usePdfSelection()
  }
  return globalInstance
}
