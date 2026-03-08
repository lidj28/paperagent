import { defineStore } from 'pinia'
import { ref, watch } from 'vue'

export type SidePanel = 'documents' | 'chat' | 'tools' | 'knowledge' | 'search' | 'prompts' | 'analysis' | null
export type PanelPosition = 'left' | 'right'

export interface LayoutState {
  sidePanel: SidePanel
  splitSize: number       // PDF viewer 占比百分比
  sidePanelWidth: number  // 侧面板宽度百分比
  panelPosition: PanelPosition  // 侧面板位置
  lastSessionId: string | null  // 最后打开的 session
}

const STORAGE_KEY = 'pdfchat_layout'

function loadState(): LayoutState {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved) return JSON.parse(saved)
  } catch { /* ignore */ }
  return { sidePanel: 'documents', splitSize: 55, sidePanelWidth: 35, panelPosition: 'right', lastSessionId: null }
}

export const useLayoutStore = defineStore('pdfChatLayout', () => {
  const saved = loadState()

  const sidePanel = ref<SidePanel>(saved.sidePanel)
  const splitSize = ref(saved.splitSize)
  const sidePanelWidth = ref(saved.sidePanelWidth)
  const panelPosition = ref<PanelPosition>(saved.panelPosition || 'right')
  const lastSessionId = ref<string | null>(saved.lastSessionId || null)

  function persist() {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({
      sidePanel: sidePanel.value,
      splitSize: splitSize.value,
      sidePanelWidth: sidePanelWidth.value,
      panelPosition: panelPosition.value,
      lastSessionId: lastSessionId.value
    }))
  }

  watch([sidePanel, splitSize, sidePanelWidth, panelPosition, lastSessionId], persist, { deep: true })

  function togglePanel(panel: SidePanel) {
    sidePanel.value = sidePanel.value === panel ? null : panel
  }

  function setSplitSize(size: number) {
    splitSize.value = Math.max(20, Math.min(80, size))
  }

  function togglePanelPosition() {
    panelPosition.value = panelPosition.value === 'right' ? 'left' : 'right'
  }

  return {
    sidePanel,
    splitSize,
    sidePanelWidth,
    panelPosition,
    lastSessionId,
    togglePanel,
    setSplitSize,
    togglePanelPosition
  }
})
