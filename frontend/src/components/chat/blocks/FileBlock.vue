<script setup lang="ts">
/**
 * File Block Component
 * Renders file references with download, preview, and open actions
 */
import { computed, ref } from 'vue'
import type { FileBlock } from '@/types/message'

const props = defineProps<{
  block: FileBlock
  isStreaming?: boolean
}>()

const isHovering = ref(false)

// Format file size for display
function formatFileSize(bytes?: number): string {
  if (!bytes) return ''
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(1)} GB`
}

// Get file icon based on mime type or extension
const fileIcon = computed(() => {
  const mime = props.block.mimeType?.toLowerCase() || ''
  const ext = props.block.filename.split('.').pop()?.toLowerCase() || ''

  // Document types
  if (mime.includes('pdf') || ext === 'pdf') return 'picture_as_pdf'
  if (mime.includes('word') || ['doc', 'docx'].includes(ext)) return 'description'
  if (mime.includes('excel') || mime.includes('spreadsheet') || ['xls', 'xlsx', 'csv'].includes(ext)) return 'table_chart'
  if (mime.includes('powerpoint') || mime.includes('presentation') || ['ppt', 'pptx'].includes(ext)) return 'slideshow'

  // Code/text types
  if (mime.includes('text') || ['txt', 'md', 'json', 'xml', 'yaml', 'yml'].includes(ext)) return 'article'
  if (mime.includes('javascript') || mime.includes('typescript') || ['js', 'ts', 'jsx', 'tsx'].includes(ext)) return 'code'
  if (['py', 'java', 'cpp', 'c', 'h', 'cs', 'go', 'rs', 'rb', 'php'].includes(ext)) return 'code'
  if (['html', 'htm', 'css', 'scss', 'sass', 'less'].includes(ext)) return 'code'

  // Image types
  if (mime.includes('image') || ['png', 'jpg', 'jpeg', 'gif', 'svg', 'webp', 'ico', 'bmp'].includes(ext)) return 'image'

  // Audio types
  if (mime.includes('audio') || ['mp3', 'wav', 'ogg', 'flac', 'aac', 'm4a'].includes(ext)) return 'audio_file'

  // Video types
  if (mime.includes('video') || ['mp4', 'webm', 'avi', 'mov', 'mkv', 'wmv'].includes(ext)) return 'video_file'

  // Archive types
  if (mime.includes('zip') || mime.includes('archive') || ['zip', 'rar', '7z', 'tar', 'gz', 'bz2'].includes(ext)) return 'folder_zip'

  // Default
  return 'insert_drive_file'
})

// Get file type label
const fileTypeLabel = computed(() => {
  const ext = props.block.filename.split('.').pop()?.toUpperCase() || ''
  return ext || 'FILE'
})

// Check if file can be previewed
const canPreview = computed(() => {
  const mime = props.block.mimeType?.toLowerCase() || ''
  const ext = props.block.filename.split('.').pop()?.toLowerCase() || ''

  // Images can be previewed
  if (mime.includes('image') || ['png', 'jpg', 'jpeg', 'gif', 'svg', 'webp'].includes(ext)) return true

  // Text files can be previewed
  if (mime.includes('text') || ['txt', 'md', 'json', 'xml', 'yaml', 'yml'].includes(ext)) return true

  // Code files can be previewed
  if (['js', 'ts', 'jsx', 'tsx', 'py', 'java', 'cpp', 'c', 'h', 'cs', 'go', 'rs', 'html', 'css'].includes(ext)) return true

  // PDF can be previewed
  if (mime.includes('pdf') || ext === 'pdf') return true

  return false
})

// Download file
async function downloadFile() {
  try {
    // Create a download link
    const link = document.createElement('a')
    link.href = props.block.path
    link.download = props.block.filename
    link.click()
  } catch (err) {
    console.error('Failed to download file:', err)
  }
}

// Open file in system default application
async function openFile() {
  // In browser/dev mode, open in new tab
  // When Tauri is integrated, this will use the shell plugin
  window.open(props.block.path, '_blank')
}

// Preview file (emit event for parent to handle)
const emit = defineEmits<{
  preview: [path: string, filename: string, mimeType?: string]
}>()

function previewFile() {
  emit('preview', props.block.path, props.block.filename, props.block.mimeType)
}
</script>

<template>
  <div
    class="file-block"
    :class="{ streaming: isStreaming, hovering: isHovering }"
    @mouseenter="isHovering = true"
    @mouseleave="isHovering = false"
  >
    <!-- File Icon -->
    <div class="file-icon">
      <span class="material-symbols-outlined">{{ fileIcon }}</span>
    </div>

    <!-- File Info -->
    <div class="file-info">
      <div class="file-name" :title="block.filename">
        {{ block.filename }}
      </div>
      <div class="file-meta">
        <span class="file-type">{{ fileTypeLabel }}</span>
        <span v-if="block.size" class="file-size">{{ formatFileSize(block.size) }}</span>
      </div>
    </div>

    <!-- Actions -->
    <div class="file-actions">
      <button
        v-if="canPreview"
        class="action-btn"
        @click="previewFile"
        title="Preview"
      >
        <span class="material-symbols-outlined">visibility</span>
      </button>
      <button
        class="action-btn"
        @click="openFile"
        title="Open"
      >
        <span class="material-symbols-outlined">open_in_new</span>
      </button>
      <button
        class="action-btn"
        @click="downloadFile"
        title="Download"
      >
        <span class="material-symbols-outlined">download</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.file-block {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  background: var(--bg-card);
  border: var(--border-base);
  border-radius: 8px;
  margin: 0.5em 0;
  transition: all 0.2s ease;
}

.file-block:hover,
.file-block.hovering {
  border-color: var(--c-primary-dim);
  background: var(--bg-panel-hover);
}

.file-block.streaming {
  opacity: 0.7;
}

.file-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  background: var(--c-primary-dim);
  border-radius: 8px;
  flex-shrink: 0;
}

.file-icon .material-symbols-outlined {
  font-size: 24px;
  color: var(--c-primary);
}

.file-info {
  flex: 1;
  min-width: 0;
  overflow: hidden;
}

.file-name {
  font-size: 0.9rem;
  font-weight: 500;
  color: var(--c-text-main);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.file-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 4px;
}

.file-type {
  font-size: 0.7rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  padding: 2px 6px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-radius: 3px;
}

.file-size {
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.file-actions {
  display: flex;
  gap: 4px;
  opacity: 0;
  transition: opacity 0.2s ease;
}

.file-block:hover .file-actions,
.file-block.hovering .file-actions {
  opacity: 1;
}

.action-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s ease;
  border-radius: 6px;
}

.action-btn:hover {
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.action-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Light theme adjustments */
[data-theme="light"] .file-block {
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08);
}

[data-theme="light"] .file-block:hover {
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.12);
}
</style>
