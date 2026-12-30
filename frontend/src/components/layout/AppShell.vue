<script setup lang="ts">
import { ref, provide, computed, onMounted, onUnmounted } from 'vue'
import TopBar from './TopBar.vue'
import Sidebar from './Sidebar.vue'

// 首屏渲染完成后，空闲时预取懒加载路由 chunk。
// PdfChatView 静态引入了 pdfjs-dist（体积大），若等到用户点击才加载，
// 导航会有明显延迟且期间 router-view 为空白（深色主题下表现为黑屏）。
onMounted(() => {
  const prefetch = () => {
    import('@/views/PdfChatView.vue')
    import('@/views/McpView.vue')
    import('@/views/SkillsView.vue')
    import('@/views/KnowledgeView.vue')
    import('@/views/AssistantsView.vue')
    import('@/views/SettingsView.vue')
  }
  if ('requestIdleCallback' in window) {
    requestIdleCallback(prefetch, { timeout: 3000 })
  } else {
    setTimeout(prefetch, 1500)
  }
})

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

onUnmounted(() => {
  if (isResizing.value) stopResize()
})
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
      <router-view v-slot="{ Component }">
        <Transition name="page-fade" mode="out-in">
          <KeepAlive include="PdfChatView">
            <component :is="Component" />
          </KeepAlive>
        </Transition>
      </router-view>
    </main>
  </div>
</template>

<style scoped>
.sidebar-resizer {
  position: absolute;
  top: 48px;
  left: v-bind('sidebarWidth + "px"');
  width: 4px;
  height: calc(100vh - 48px);
  cursor: col-resize;
  background: transparent;
  z-index: 100;
  display: flex;
  align-items: center;
  justify-content: center;
}

.sidebar-resizer::after {
  content: '';
  width: 1px;
  height: 100%;
  background: var(--c-border, rgba(255, 255, 255, 0.1));
  transition: background-color 0.15s ease;
}

.sidebar-resizer:hover::after {
  background: var(--c-primary, #00f2ff);
}

.is-resizing .sidebar-resizer::after {
  background: var(--c-primary, #00f2ff);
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

/* ===================== PAGE TRANSITION ===================== */
.page-fade-enter-active,
.page-fade-leave-active {
  transition: opacity 0.18s ease, transform 0.18s ease;
}
.page-fade-enter-from {
  opacity: 0;
  transform: translateY(6px);
}
.page-fade-leave-to {
  opacity: 0;
  transform: translateY(-6px);
}
</style>
