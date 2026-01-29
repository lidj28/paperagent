import { defineStore } from 'pinia'
import { ref, watch } from 'vue'

export type SidePanel = 'sessions' | 'chat' | 'tools' | 'knowledge' | 'search' | 'prompts' | null

export interface LayoutState {
  sidePanel: SidePanel
  splitSize: number       // PDF viewer 占比百分比
  sidePanelWidth: number  // 侧面板宽度百分比
}

const STORAGE_KEY = 'pdfchat_layout'

function loadState(): LayoutState {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved) return JSON.parse(saved)
  } catch { /* ignore */ }
  return { sidePanel: 'sessions', splitSize: 55, sidePanelWidth: 35 }
}

export const useLayoutStore = defineStore('pdfChatLayout', () => {
  const saved = loadState()

  const sidePanel = ref<SidePanel>(saved.sidePanel)
  const splitSize = ref(saved.splitSize)
  const sidePanelWidth = ref(saved.sidePanelWidth)

  function persist() {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({
      sidePanel: sidePanel.value,
      splitSize: splitSize.value,
      sidePanelWidth: sidePanelWidth.value
    }))
  }

  watch([sidePanel, splitSize, sidePanelWidth], persist, { deep: true })

  function togglePanel(panel: SidePanel) {
    sidePanel.value = sidePanel.value === panel ? null : panel
  }

  function setSplitSize(size: number) {
    splitSize.value = Math.max(20, Math.min(80, size))
  }

  return {
    sidePanel,
    splitSize,
    sidePanelWidth,
    togglePanel,
    setSplitSize
  }
})
