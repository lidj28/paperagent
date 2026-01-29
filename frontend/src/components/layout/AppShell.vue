<script setup lang="ts">
import { ref, provide, computed } from 'vue'
import TopBar from './TopBar.vue'
import Sidebar from './Sidebar.vue'

const sidebarCollapsed = ref(false)
const sidebarWidth = ref(200)
const isResizing = ref(false)

const MIN_WIDTH = 48
const MAX_WIDTH = 320
const COLLAPSE_THRESHOLD = 80

function toggleSidebar() {
  if (sidebarCollapsed.value) {
    sidebarCollapsed.value = false
    sidebarWidth.value = 200
  } else {
    sidebarCollapsed.value = true
    sidebarWidth.value = MIN_WIDTH
  }
}

let rafId: number | null = null

function startResize(e: MouseEvent) {
  e.preventDefault()
  isResizing.value = true
  document.addEventListener('mousemove', onResize, { passive: true })
  document.addEventListener('mouseup', stopResize)
  document.body.style.cursor = 'col-resize'
  document.body.style.userSelect = 'none'
}

function onResize(e: MouseEvent) {
  if (!isResizing.value) return

  // Cancel any pending animation frame
  if (rafId) cancelAnimationFrame(rafId)

  // Use requestAnimationFrame for smooth updates
  rafId = requestAnimationFrame(() => {
    const newWidth = e.clientX

    if (newWidth < COLLAPSE_THRESHOLD) {
      sidebarCollapsed.value = true
      sidebarWidth.value = MIN_WIDTH
    } else if (newWidth >= COLLAPSE_THRESHOLD && newWidth <= MAX_WIDTH) {
      sidebarCollapsed.value = false
      sidebarWidth.value = newWidth
    } else if (newWidth > MAX_WIDTH) {
      sidebarCollapsed.value = false
      sidebarWidth.value = MAX_WIDTH
    }
  })
}

function stopResize() {
  if (rafId) {
    cancelAnimationFrame(rafId)
    rafId = null
  }
  isResizing.value = false
  document.removeEventListener('mousemove', onResize)
  document.removeEventListener('mouseup', stopResize)
  document.body.style.cursor = ''
  document.body.style.userSelect = ''
}

const gridStyle = computed(() => ({
  gridTemplateColumns: `${sidebarWidth.value}px 1fr`
}))

provide('sidebarCollapsed', sidebarCollapsed)
provide('toggleSidebar', toggleSidebar)
</script>

<template>
  <div
    class="app-shell"
    :class="{ 'sidebar-collapsed': sidebarCollapsed, 'is-resizing': isResizing }"
    :style="gridStyle"
  >
    <TopBar @toggle-sidebar="toggleSidebar" :collapsed="sidebarCollapsed" :sidebar-width="sidebarWidth" />
    <Sidebar />
    <div class="sidebar-resizer" @mousedown="startResize"></div>
    <main class="main-view">
      <router-view />
    </main>
  </div>
</template>

<style scoped>
.sidebar-resizer {
  position: absolute;
  top: 48px;
  left: v-bind('sidebarWidth + "px"');
  width: 6px;
  height: calc(100vh - 48px);
  cursor: col-resize;
  background: transparent;
  z-index: 100;
}

.sidebar-resizer:hover {
  background: var(--c-primary);
}

.is-resizing .sidebar-resizer {
  background: var(--c-primary);
}

/* Disable ALL transitions during resize for instant response */
.is-resizing,
.is-resizing *,
.is-resizing .sidebar,
.is-resizing .nav-btn,
.is-resizing .nav-label {
  transition: none !important;
}

.is-resizing {
  cursor: col-resize;
}
</style>
