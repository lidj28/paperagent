<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { getPdfUrl, type SessionDetail } from '@/api/pdfChat'

const props = defineProps<{
  session: SessionDetail
}>()

const iframeRef = ref<HTMLIFrameElement | null>(null)
const isLoading = ref(true)
const loadError = ref(false)

const pdfUrl = computed(() => getPdfUrl(props.session.id))

// Reset loading state when session changes
watch(() => props.session.id, () => {
  isLoading.value = true
  loadError.value = false
})

function handleLoad() {
  isLoading.value = false
}

function handleError() {
  isLoading.value = false
  loadError.value = true
}
</script>

<template>
  <div class="pdf-viewer">
    <!-- Loading Overlay -->
    <div v-if="isLoading" class="loading-overlay">
      <span class="material-symbols-outlined spinning text-cyan" style="font-size: 48px;">sync</span>
      <p class="text-muted" style="margin-top: 12px;">Loading PDF...</p>
    </div>

    <!-- Error State -->
    <div v-else-if="loadError" class="error-overlay">
      <span class="material-symbols-outlined text-red" style="font-size: 48px;">error</span>
      <p style="margin-top: 12px;">Failed to load PDF</p>
      <a :href="pdfUrl" target="_blank" class="btn-cyber" style="margin-top: 16px;">
        <span class="material-symbols-outlined">open_in_new</span>
        Open in Browser
      </a>
    </div>

    <!-- PDF iframe with browser's native viewer -->
    <iframe
      ref="iframeRef"
      :src="pdfUrl"
      class="pdf-iframe"
      @load="handleLoad"
      @error="handleError"
    />

    <!-- Info Bar -->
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
  background: var(--bg-main);
}

.pdf-iframe {
  width: 100%;
  height: calc(100% - 28px);
  border: none;
  background: white;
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

/* Info Bar */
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
