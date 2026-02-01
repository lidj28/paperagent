<script setup lang="ts">
/**
 * Artifact Block Component
 * Renders HTML/SVG/Chart artifacts with iframe sandbox preview
 * Supports version history and fullscreen mode
 */
import { ref, computed, onMounted, watch } from 'vue'
import type { ArtifactBlock } from '@/types/message'

const props = defineProps<{
  block: ArtifactBlock
  isStreaming?: boolean
}>()

const emit = defineEmits<{
  (e: 'open-fullscreen', artifact: ArtifactBlock): void
  (e: 'version-change', artifactId: string, version: number): void
}>()

const iframeRef = ref<HTMLIFrameElement | null>(null)
const isLoading = ref(true)
const hasError = ref(false)
const isExpanded = ref(false)

// Artifact type icon mapping
const typeIcon = computed(() => {
  switch (props.block.artifactType) {
    case 'html': return 'code'
    case 'svg': return 'image'
    case 'chart': return 'bar_chart'
    case 'canvas': return 'draw'
    case 'react': return 'widgets'
    default: return 'article'
  }
})

// Artifact type label
const typeLabel = computed(() => {
  switch (props.block.artifactType) {
    case 'html': return 'HTML'
    case 'svg': return 'SVG'
    case 'chart': return 'Chart'
    case 'canvas': return 'Canvas'
    case 'react': return 'React'
    default: return 'Artifact'
  }
})

// Generate safe iframe content
const iframeContent = computed(() => {
  const content = props.block.content || ''

  // Wrap content in a basic HTML structure if it's not a full document
  if (!content.trim().startsWith('<!DOCTYPE') && !content.trim().startsWith('<html')) {
    return `<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <style>
    * { margin: 0; padding: 0; box-sizing: border-box; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
      padding: 16px;
      background: #fff;
      color: #333;
    }
  </style>
</head>
<body>
${content}
</body>
</html>`
  }
  return content
})

// Update iframe content
function updateIframe() {
  if (!iframeRef.value) return

  try {
    isLoading.value = true
    hasError.value = false

    const blob = new Blob([iframeContent.value], { type: 'text/html' })
    const url = URL.createObjectURL(blob)
    iframeRef.value.src = url

    // Cleanup blob URL after load
    iframeRef.value.onload = () => {
      isLoading.value = false
      URL.revokeObjectURL(url)
    }

    iframeRef.value.onerror = () => {
      isLoading.value = false
      hasError.value = true
      URL.revokeObjectURL(url)
    }
  } catch (e) {
    console.error('Failed to render artifact:', e)
    isLoading.value = false
    hasError.value = true
  }
}

// Copy content to clipboard
async function copyContent() {
  try {
    await navigator.clipboard.writeText(props.block.content || '')
  } catch (e) {
    console.error('Failed to copy:', e)
  }
}

// Open in fullscreen popup
function openFullscreen() {
  emit('open-fullscreen', props.block)
}

// Toggle expanded view
function toggleExpand() {
  isExpanded.value = !isExpanded.value
}

onMounted(() => {
  updateIframe()
})

watch(() => props.block.content, () => {
  updateIframe()
})
</script>

<template>
  <div class="artifact-block" :class="{ expanded: isExpanded, streaming: isStreaming }">
    <!-- Header -->
    <div class="artifact-header">
      <div class="artifact-info">
        <span class="material-symbols-outlined type-icon">{{ typeIcon }}</span>
        <span class="artifact-title">{{ block.title || 'Untitled Artifact' }}</span>
        <span class="artifact-type">{{ typeLabel }}</span>
        <span v-if="block.version" class="artifact-version">v{{ block.version }}</span>
      </div>
      <div class="artifact-actions">
        <button class="action-btn" title="Copy code" @click="copyContent">
          <span class="material-symbols-outlined">content_copy</span>
        </button>
        <button class="action-btn" title="Open in popup" @click="openFullscreen">
          <span class="material-symbols-outlined">open_in_new</span>
        </button>
        <button class="action-btn" :title="isExpanded ? 'Collapse' : 'Expand'" @click="toggleExpand">
          <span class="material-symbols-outlined">
            {{ isExpanded ? 'collapse_content' : 'expand_content' }}
          </span>
        </button>
      </div>
    </div>

    <!-- Preview -->
    <div class="artifact-preview" :class="{ loading: isLoading, error: hasError }">
      <div v-if="isLoading" class="loading-overlay">
        <span class="material-symbols-outlined spinning">progress_activity</span>
      </div>

      <div v-if="hasError" class="error-overlay">
        <span class="material-symbols-outlined">error</span>
        <span>Failed to render artifact</span>
      </div>

      <!-- Sandboxed iframe - no same-origin for security -->
      <iframe
        ref="iframeRef"
        class="artifact-iframe"
        sandbox="allow-scripts"
        title="Artifact Preview"
      />
    </div>

    <!-- Streaming indicator -->
    <div v-if="isStreaming" class="streaming-indicator">
      <span class="material-symbols-outlined spinning">sync</span>
      <span>Generating...</span>
    </div>
  </div>
</template>

<style scoped>
.artifact-block {
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  overflow: hidden;
}

.artifact-block.streaming {
  border-color: var(--c-primary-dim);
}

/* Header */
.artifact-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  background: var(--bg-panel);
  border-bottom: 1px solid var(--c-border);
}

.artifact-info {
  display: flex;
  align-items: center;
  gap: 8px;
}

.type-icon {
  font-size: 18px;
  color: var(--c-primary);
}

.artifact-title {
  font-size: 0.9rem;
  font-weight: 500;
  color: var(--c-text-main);
}

.artifact-type {
  font-size: 0.75rem;
  padding: 2px 8px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-radius: 10px;
}

.artifact-version {
  font-size: 0.7rem;
  color: var(--c-text-muted);
}

.artifact-actions {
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
  border-radius: 6px;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s;
}

.action-btn:hover {
  background: var(--bg-card);
  color: var(--c-primary);
}

.action-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Preview */
.artifact-preview {
  position: relative;
  height: 300px;
  background: #fff;
}

.artifact-block.expanded .artifact-preview {
  height: 500px;
}

.artifact-iframe {
  width: 100%;
  height: 100%;
  border: none;
  background: #fff;
}

/* Loading */
.loading-overlay,
.error-overlay {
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
  background: var(--bg-card);
  color: var(--c-text-muted);
  z-index: 1;
}

.error-overlay {
  color: #e74c3c;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* Streaming */
.streaming-indicator {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 8px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  font-size: 0.8rem;
}

.streaming-indicator .material-symbols-outlined {
  font-size: 16px;
}
</style>
