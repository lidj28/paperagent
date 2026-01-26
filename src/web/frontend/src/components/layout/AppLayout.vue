<script setup lang="ts">
import { computed } from 'vue'
import { useUIStore } from '@/stores/ui'
import AppSidebar from './AppSidebar.vue'
import AppHeader from './AppHeader.vue'

const uiStore = useUIStore()

const mainClass = computed(() => ({
  'md:ml-56': !uiStore.sidebarCollapsed,
  'md:ml-[68px]': uiStore.sidebarCollapsed
}))

const isBackendLoading = computed(() =>
  uiStore.backendStatus !== 'ready' && uiStore.backendStatus !== 'failed'
)

const startupProgress = computed(() => {
  if (uiStore.backendStartupMaxRetries === 0) return 0
  return Math.min(100, (uiStore.backendStartupAttempt / uiStore.backendStartupMaxRetries) * 100)
})

const startupStatusText = computed(() => {
  switch (uiStore.backendStatus) {
    case 'starting': return '正在启动后端服务...'
    case 'waiting': return `等待后端就绪 (${uiStore.backendStartupAttempt}/${uiStore.backendStartupMaxRetries})...`
    case 'failed': return '后端启动失败'
    default: return '初始化中...'
  }
})
</script>

<template>
  <div class="min-h-full flex bg-slate-50">
    <!-- Backend Startup Overlay -->
    <Transition name="fade">
      <div v-if="isBackendLoading" class="startup-overlay">
        <div class="startup-content">
          <div class="startup-logo">
            <svg viewBox="0 0 48 48" class="w-16 h-16 text-blue-500 animate-pulse">
              <circle cx="24" cy="24" r="20" fill="none" stroke="currentColor" stroke-width="2" opacity="0.3" />
              <circle cx="24" cy="24" r="12" fill="none" stroke="currentColor" stroke-width="2" opacity="0.6" />
              <circle cx="24" cy="24" r="4" fill="currentColor" />
            </svg>
          </div>
          <h2 class="text-lg font-semibold text-slate-700 mt-4">PaperAgent</h2>
          <p class="text-sm text-slate-500 mt-1">{{ startupStatusText }}</p>
          <div class="startup-progress">
            <div class="startup-progress-bar" :style="{ width: startupProgress + '%' }"></div>
          </div>
        </div>
      </div>
    </Transition>

    <!-- Backend Failed Banner -->
    <div v-if="uiStore.backendStatus === 'failed'" class="backend-error-banner">
      <span>{{ uiStore.backendError || '后端服务启动失败' }}</span>
    </div>

    <!-- Sidebar -->
    <AppSidebar />

    <!-- Mobile Overlay -->
    <Transition name="fade">
      <div
        v-if="uiStore.sidebarMobileOpen"
        class="fixed inset-0 bg-black/60 backdrop-blur-sm z-20 md:hidden"
        @click="uiStore.closeMobileSidebar"
      />
    </Transition>

    <!-- Main Content -->
    <main
      class="flex-1 transition-all duration-300 ml-0"
      :class="mainClass"
    >
      <!-- Header -->
      <AppHeader />

      <!-- Page Content -->
      <div class="p-4 md:p-6 lg:p-8 animate-fade-in">
        <slot />
      </div>
    </main>
  </div>
</template>

<style scoped>
.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.3s ease;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}

.startup-overlay {
  position: fixed;
  inset: 0;
  z-index: 9999;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(255, 255, 255, 0.95);
  backdrop-filter: blur(8px);
}

.startup-content {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
}

.startup-logo {
  display: flex;
  align-items: center;
  justify-content: center;
}

.startup-progress {
  width: 200px;
  height: 3px;
  background: #e2e8f0;
  border-radius: 2px;
  margin-top: 16px;
  overflow: hidden;
}

.startup-progress-bar {
  height: 100%;
  background: linear-gradient(90deg, #3b82f6, #6366f1);
  border-radius: 2px;
  transition: width 0.3s ease;
}

.backend-error-banner {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  z-index: 9998;
  padding: 8px 16px;
  background: #fef2f2;
  color: #dc2626;
  text-align: center;
  font-size: 13px;
  border-bottom: 1px solid #fecaca;
}
</style>
