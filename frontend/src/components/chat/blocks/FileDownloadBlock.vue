<script setup lang="ts">
/**
 * File Download Block Component
 * Displays AI-generated downloadable files with preview and download actions
 */
import { computed } from 'vue'
import type { FileDownloadBlock } from '@/types/message'

const props = defineProps<{
  block: FileDownloadBlock
  isStreaming?: boolean
}>()

// Format file size
function formatSize(bytes: number): string {
  if (bytes === 0) return '0 B'
  const k = 1024
  const sizes = ['B', 'KB', 'MB', 'GB']
  const i = Math.floor(Math.log(bytes) / Math.log(k))
  return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i]
}

// Get file icon based on MIME type
const fileIcon = computed(() => {
  const mime = props.block.mimeType || ''

  if (mime.startsWith('image/')) return 'image'
  if (mime.startsWith('video/')) return 'movie'
  if (mime.startsWith('audio/')) return 'audio_file'
  if (mime.includes('pdf')) return 'picture_as_pdf'
  if (mime.includes('spreadsheet') || mime.includes('excel') || mime.includes('csv')) return 'table_chart'
  if (mime.includes('word') || mime.includes('document')) return 'description'
  if (mime.includes('zip') || mime.includes('archive') || mime.includes('compressed')) return 'folder_zip'
  if (mime.includes('json')) return 'data_object'
  if (mime.includes('xml') || mime.includes('html')) return 'code'
  if (mime.includes('text')) return 'article'

  return 'draft'
})

// Get file type label
const fileTypeLabel = computed(() => {
  const mime = props.block.mimeType || ''
  const filename = props.block.filename || ''

  // Try to get extension from filename
  const ext = filename.split('.').pop()?.toUpperCase()
  if (ext && ext.length <= 5) return ext

  // Fallback to MIME type parsing
  if (mime.includes('pdf')) return 'PDF'
  if (mime.includes('spreadsheet') || mime.includes('excel')) return 'Excel'
  if (mime.includes('csv')) return 'CSV'
  if (mime.includes('word')) return 'Word'
  if (mime.includes('json')) return 'JSON'
  if (mime.includes('zip')) return 'ZIP'
  if (mime.startsWith('image/')) return 'Image'

  return 'File'
})

// Whether file can be previewed
const canPreview = computed(() => {
  const mime = props.block.mimeType || ''
  return mime.startsWith('image/') || mime.includes('pdf') || mime.includes('text')
})

// Download file
function downloadFile() {
  if (!props.block.downloadUrl) return

  const link = document.createElement('a')
  link.href = props.block.downloadUrl
  link.download = props.block.filename || 'download'
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
}

// Preview file
function previewFile() {
  if (!props.block.downloadUrl) return
  window.open(props.block.downloadUrl, '_blank')
}
</script>

<template>
  <div class="file-download-block" :class="{ streaming: isStreaming }">
    <div class="file-icon">
      <span class="material-symbols-outlined">{{ fileIcon }}</span>
    </div>

    <div class="file-info">
      <div class="file-name">{{ block.filename || 'Untitled File' }}</div>
      <div class="file-meta">
        <span class="file-type">{{ fileTypeLabel }}</span>
        <span class="separator">•</span>
        <span class="file-size">{{ formatSize(block.fileSize || 0) }}</span>
      </div>
    </div>

    <div class="file-actions">
      <button v-if="canPreview" class="action-btn preview" title="Preview" @click="previewFile">
        <span class="material-symbols-outlined">visibility</span>
      </button>
      <button class="action-btn download" title="Download" @click="downloadFile">
        <span class="material-symbols-outlined">download</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.file-download-block {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 14px 16px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  transition: all 0.2s;
}

.file-download-block:hover {
  border-color: var(--c-primary-dim);
}

.file-download-block.streaming {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

/* Icon */
.file-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 48px;
  height: 48px;
  background: var(--c-primary-dim);
  border-radius: 10px;
  flex-shrink: 0;
}

.file-icon .material-symbols-outlined {
  font-size: 26px;
  color: var(--c-primary);
}

/* Info */
.file-info {
  flex: 1;
  min-width: 0;
}

.file-name {
  font-size: 0.95rem;
  font-weight: 500;
  color: var(--c-text-main);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.file-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
  font-size: 0.8rem;
  color: var(--c-text-muted);
}

.separator {
  opacity: 0.5;
}

.file-type {
  padding: 1px 6px;
  background: var(--bg-panel);
  border-radius: 4px;
  font-size: 0.7rem;
  font-weight: 500;
}

/* Actions */
.file-actions {
  display: flex;
  gap: 8px;
}

.action-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s;
}

.action-btn:hover {
  color: var(--c-primary);
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.action-btn.download {
  background: var(--c-primary);
  border-color: var(--c-primary);
  color: #fff;
}

.action-btn.download:hover {
  background: var(--c-primary-hover);
  border-color: var(--c-primary-hover);
  color: #fff;
}

.action-btn .material-symbols-outlined {
  font-size: 20px;
}
</style>
