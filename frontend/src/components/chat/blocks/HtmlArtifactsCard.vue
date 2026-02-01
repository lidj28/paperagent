<script setup lang="ts">
/**
 * HTML Artifacts Card Component
 * Card-style HTML preview with streaming support
 * Click to open full-screen editor
 */
import { ref, computed, watch, onUnmounted } from 'vue'

const props = defineProps<{
  html: string
  isStreaming?: boolean
  language?: string
}>()

const emit = defineEmits<{
  openEditor: [html: string]
  save: [html: string]
  toggleCode: []
}>()

const iframeRef = ref<HTMLIFrameElement | null>(null)
const previewError = ref<string | null>(null)
const isLoading = ref(true)

// Debounce preview updates during streaming
const debouncedHtml = ref(props.html)
let debounceTimer: ReturnType<typeof setTimeout> | null = null

watch(() => props.html, (newHtml) => {
  if (props.isStreaming) {
    // Debounce during streaming to avoid too many iframe updates
    if (debounceTimer) clearTimeout(debounceTimer)
    debounceTimer = setTimeout(() => {
      debouncedHtml.value = newHtml
    }, 300)
  } else {
    debouncedHtml.value = newHtml
  }
})

// Generate safe HTML with sandbox wrapper
const safeHtml = computed(() => {
  const html = debouncedHtml.value
  // Wrap in basic HTML structure if not complete
  if (!html.includes('<html') && !html.includes('<!DOCTYPE')) {
    return `<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <style>
    body {
      margin: 0;
      padding: 16px;
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
      background: #fff;
      color: #333;
    }
  </style>
</head>
<body>
${html}
</body>
</html>`
  }
  return html
})

// Handle iframe load
function handleIframeLoad() {
  isLoading.value = false
  previewError.value = null
}

// Handle iframe error
function handleIframeError() {
  isLoading.value = false
  previewError.value = 'Failed to render preview'
}

// Open full editor
function openEditor() {
  emit('openEditor', props.html)
}

// Copy HTML to clipboard
async function copyHtml() {
  try {
    await navigator.clipboard.writeText(props.html)
  } catch (err) {
    console.error('Failed to copy:', err)
  }
}

// Download HTML file
function downloadHtml() {
  const blob = new Blob([props.html], { type: 'text/html' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = 'artifact.html'
  a.click()
  URL.revokeObjectURL(url)
}

onUnmounted(() => {
  if (debounceTimer) clearTimeout(debounceTimer)
})
</script>

<template>
  <div class="html-artifacts-card" :class="{ streaming: isStreaming }">
    <!-- Header -->
    <div class="card-header">
      <div class="header-left">
        <span class="material-symbols-outlined icon">code</span>
        <span class="title">HTML Preview</span>
        <span v-if="isStreaming" class="streaming-badge">
          <span class="dot"></span>
          Generating...
        </span>
      </div>
      <div class="header-actions">
        <button class="action-btn" title="View Code" @click.stop="emit('toggleCode')">
          <span class="material-symbols-outlined">code</span>
        </button>
        <button class="action-btn" title="Copy HTML" @click.stop="copyHtml">
          <span class="material-symbols-outlined">content_copy</span>
        </button>
        <button class="action-btn" title="Download" @click.stop="downloadHtml">
          <span class="material-symbols-outlined">download</span>
        </button>
        <button class="action-btn primary" title="Open Editor" @click.stop="openEditor">
          <span class="material-symbols-outlined">open_in_full</span>
        </button>
      </div>
    </div>

    <!-- Preview Area -->
    <div class="preview-container" @click="openEditor">
      <!-- Loading State -->
      <div v-if="isLoading" class="loading-overlay">
        <span class="material-symbols-outlined spinning">sync</span>
      </div>

      <!-- Error State -->
      <div v-if="previewError" class="error-overlay">
        <span class="material-symbols-outlined">error</span>
        <span>{{ previewError }}</span>
      </div>

      <!-- Preview iframe -->
      <iframe
        ref="iframeRef"
        :srcdoc="safeHtml"
        sandbox="allow-scripts allow-same-origin"
        class="preview-iframe"
        @load="handleIframeLoad"
        @error="handleIframeError"
      />

      <!-- Click overlay hint -->
      <div class="click-hint">
        <span class="material-symbols-outlined">open_in_full</span>
        <span>Click to edit</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.html-artifacts-card {
  background: var(--bg-card, #1a1a2e);
  border: 1px solid var(--c-border, #2a2a4a);
  border-radius: 8px;
  overflow: hidden;
  margin: 0.75em 0;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 14px;
  background: rgba(0, 0, 0, 0.2);
  border-bottom: 1px solid var(--c-border, #2a2a4a);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 8px;
}

.icon {
  font-size: 18px;
  color: var(--c-primary, #00f2ff);
}

.title {
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-text-main, #e0e0e0);
}

.streaming-badge {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.75rem;
  color: var(--c-primary, #00f2ff);
  padding: 2px 8px;
  background: rgba(0, 242, 255, 0.1);
  border-radius: 10px;
}

.streaming-badge .dot {
  width: 6px;
  height: 6px;
  background: var(--c-primary, #00f2ff);
  border-radius: 50%;
  animation: pulse 1.5s infinite;
}

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.3; }
}

.header-actions {
  display: flex;
  gap: 4px;
}

.action-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  background: transparent;
  border: none;
  color: var(--c-text-muted, #888);
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.2s ease;
}

.action-btn:hover {
  background: rgba(255, 255, 255, 0.1);
  color: var(--c-text-main, #e0e0e0);
}

.action-btn.primary {
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.1));
  color: var(--c-primary, #00f2ff);
}

.action-btn.primary:hover {
  background: var(--c-primary, #00f2ff);
  color: var(--bg-main, #0a0a1a);
}

.action-btn .material-symbols-outlined {
  font-size: 16px;
}

.preview-container {
  position: relative;
  height: 200px;
  cursor: pointer;
  overflow: hidden;
}

.preview-iframe {
  width: 100%;
  height: 100%;
  border: none;
  background: #fff;
  pointer-events: none;
}

.loading-overlay,
.error-overlay {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  background: rgba(0, 0, 0, 0.5);
  color: var(--c-text-muted, #888);
  font-size: 0.85rem;
}

.error-overlay {
  color: var(--c-alert, #ff3e3e);
}

.click-hint {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  background: rgba(0, 0, 0, 0.7);
  color: var(--c-text-main, #e0e0e0);
  font-size: 0.85rem;
  opacity: 0;
  transition: opacity 0.2s ease;
}

.preview-container:hover .click-hint {
  opacity: 1;
}

.click-hint .material-symbols-outlined {
  font-size: 32px;
  color: var(--c-primary, #00f2ff);
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* Streaming state */
.html-artifacts-card.streaming .preview-container {
  opacity: 0.8;
}
</style>
