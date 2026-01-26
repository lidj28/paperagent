import { defineStore } from 'pinia'
import { ref, watch } from 'vue'
import {
  isTauri,
  onBackendStartupProgress,
  onBackendReady,
  onBackendFailed,
} from '@/api/tauri'
import type { BackendStartupProgress } from '@/api/tauri'

export type BackendStatus = 'unknown' | 'starting' | 'waiting' | 'ready' | 'failed'

export const useUIStore = defineStore('ui', () => {
  // State
  const sidebarCollapsed = ref(false)
  const sidebarMobileOpen = ref(false)
  const theme = ref<'light' | 'dark'>('light')

  // Backend status
  const backendStatus = ref<BackendStatus>(isTauri() ? 'starting' : 'ready')
  const backendStartupAttempt = ref(0)
  const backendStartupMaxRetries = ref(30)
  const backendError = ref<string | null>(null)

  // Initialize from localStorage
  const savedCollapsed = localStorage.getItem('sidebarCollapsed')
  if (savedCollapsed) {
    sidebarCollapsed.value = savedCollapsed === 'true'
  }

  const savedTheme = localStorage.getItem('theme')
  if (savedTheme === 'dark' || savedTheme === 'light') {
    theme.value = savedTheme
  }

  // Watch and persist
  watch(sidebarCollapsed, (value) => {
    localStorage.setItem('sidebarCollapsed', String(value))
  })

  watch(theme, (value) => {
    localStorage.setItem('theme', value)
    document.documentElement.classList.toggle('dark', value === 'dark')
  })

  // Actions
  function toggleSidebar() {
    sidebarCollapsed.value = !sidebarCollapsed.value
  }

  function toggleMobileSidebar() {
    sidebarMobileOpen.value = !sidebarMobileOpen.value
  }

  function closeMobileSidebar() {
    sidebarMobileOpen.value = false
  }

  function toggleTheme() {
    theme.value = theme.value === 'light' ? 'dark' : 'light'
  }

  // Backend event listeners
  const unlisteners: Array<(() => void) | null> = []

  async function initBackendListeners() {
    if (!isTauri()) return

    const unlistenProgress = await onBackendStartupProgress((progress: BackendStartupProgress) => {
      backendStatus.value = progress.status as BackendStatus
      backendStartupAttempt.value = progress.attempt
      backendStartupMaxRetries.value = progress.max_retries
    })
    unlisteners.push(unlistenProgress)

    const unlistenReady = await onBackendReady(() => {
      backendStatus.value = 'ready'
      backendError.value = null
    })
    unlisteners.push(unlistenReady)

    const unlistenFailed = await onBackendFailed((event) => {
      backendStatus.value = 'failed'
      backendError.value = event.error || 'Backend startup failed'
    })
    unlisteners.push(unlistenFailed)
  }

  function cleanupListeners() {
    for (const unlisten of unlisteners) {
      unlisten?.()
    }
    unlisteners.length = 0
  }

  // Auto-init
  initBackendListeners()

  return {
    sidebarCollapsed,
    sidebarMobileOpen,
    theme,
    backendStatus,
    backendStartupAttempt,
    backendStartupMaxRetries,
    backendError,
    toggleSidebar,
    toggleMobileSidebar,
    closeMobileSidebar,
    toggleTheme,
    initBackendListeners,
    cleanupListeners,
  }
})
