<script setup lang="ts">
/**
 * PdfViewer - PDF document viewer with quick actions toolbar
 *
 * Uses browser's native PDF viewer via iframe.
 * Includes a toggleable quick-actions toolbar for common AI prompts.
 */
import { ref, computed, watch } from 'vue'
import { getPdfUrl, type SessionDetail } from '@/api/pdfChat'
import SelectionToolbar from '@/components/pdf-chat/viewer/SelectionToolbar.vue'

const props = defineProps<{
  session: SessionDetail
}>()

const emit = defineEmits<{
  quickAction: [type: string, prompt?: string]
}>()

const embedRef = ref<HTMLEmbedElement | null>(null)
const isLoading = ref(true)
const loadError = ref(false)
const showToolbar = ref(false)

const pdfUrl = computed(() => getPdfUrl(props.session.id))

// Reset loading state when session changes
watch(() => props.session.id, () => {
  isLoading.value = true
  loadError.value = false
  showToolbar.value = false
})

function handleLoad() {
  isLoading.value = false
}

function handleError() {
  isLoading.value = false
  loadError.value = true
}

function handleQuickAction(type: string, prompt?: string) {
  emit('quickAction', type, prompt)
  showToolbar.value = false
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

    <!-- PDF embed with browser's native viewer -->
    <embed
      ref="embedRef"
      :src="pdfUrl"
      type="application/pdf"
      class="pdf-embed"
      @load="handleLoad"
      @error="handleError"
    />

    <!-- Quick Actions Toolbar (floating) -->
    <Transition name="toolbar">
      <SelectionToolbar
        v-if="showToolbar"
        @action="handleQuickAction"
      />
    </Transition>

    <!-- Info Bar -->
    <div class="pdf-info-bar">
      <span class="material-symbols-outlined" style="font-size: 14px;">description</span>
      <span class="pdf-title">{{ session.filename }}</span>
      <span class="pdf-pages">{{ session.page_count }} pages</span>

      <button
        class="info-btn"
        :class="{ active: showToolbar }"
        title="Quick Actions"
        @click="showToolbar = !showToolbar"
      >
        <span class="material-symbols-outlined">auto_fix_high</span>
      </button>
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
  display: flex;
  flex-direction: column;
}

.pdf-embed {
  flex: 1;
  width: 100%;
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
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 0 12px;
  height: 28px;
  background: var(--bg-panel);
  border-top: var(--border-base);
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

.info-btn {
  width: 22px;
  height: 22px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.12s ease;
  margin-left: 4px;
}

.info-btn:hover,
.info-btn.active {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.info-btn .material-symbols-outlined {
  font-size: 14px;
}

/* Toolbar transition */
.toolbar-enter-active,
.toolbar-leave-active {
  transition: all 0.2s ease;
}

.toolbar-enter-from,
.toolbar-leave-to {
  opacity: 0;
  transform: translateY(10px);
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
