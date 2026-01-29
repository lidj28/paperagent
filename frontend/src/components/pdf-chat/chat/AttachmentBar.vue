<script setup lang="ts">
/**
 * AttachmentBar - Displays attached files with thumbnails and remove buttons
 *
 * Shown above the chat input when attachments are present.
 */
import type { Attachment } from '@/composables/useAttachments'

const props = defineProps<{
  attachments: Attachment[]
}>()

const emit = defineEmits<{
  remove: [id: string]
}>()

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes}B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)}KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)}MB`
}

function getTypeIcon(type: string): string {
  switch (type) {
    case 'image': return 'image'
    case 'pdf': return 'picture_as_pdf'
    case 'text': return 'description'
    default: return 'attach_file'
  }
}
</script>

<template>
  <div v-if="attachments.length > 0" class="attachment-bar">
    <div
      v-for="att in attachments"
      :key="att.id"
      class="attachment-item"
      :class="att.type"
    >
      <!-- Image preview -->
      <div v-if="att.type === 'image' && att.preview" class="att-preview">
        <img :src="att.preview" :alt="att.name" />
      </div>

      <!-- File icon for non-images -->
      <div v-else class="att-icon">
        <span class="material-symbols-outlined">{{ getTypeIcon(att.type) }}</span>
      </div>

      <!-- File info -->
      <div class="att-info">
        <span class="att-name" :title="att.name">{{ att.name }}</span>
        <span class="att-size">{{ formatSize(att.size) }}</span>
      </div>

      <!-- Remove button -->
      <button class="att-remove" title="Remove" @click="emit('remove', att.id)">
        <span class="material-symbols-outlined">close</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.attachment-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 8px 12px;
  border-bottom: var(--border-base);
  background: var(--bg-panel);
}

.attachment-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 8px;
  background: var(--bg-main);
  border: var(--border-base);
  border-radius: 8px;
  max-width: 200px;
  position: relative;
  transition: border-color 0.12s ease;
}

.attachment-item:hover {
  border-color: var(--c-primary-dim);
}

.attachment-item:hover .att-remove {
  opacity: 1;
}

/* Image preview */
.att-preview {
  width: 36px;
  height: 36px;
  border-radius: 4px;
  overflow: hidden;
  flex-shrink: 0;
}

.att-preview img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

/* File icon */
.att-icon {
  width: 36px;
  height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  flex-shrink: 0;
}

.attachment-item.pdf .att-icon {
  background: rgba(239, 68, 68, 0.1);
  color: #ef4444;
}

.attachment-item.text .att-icon {
  background: rgba(59, 130, 246, 0.1);
  color: #3b82f6;
}

.attachment-item.image .att-icon {
  background: rgba(139, 92, 246, 0.1);
  color: #8b5cf6;
}

.att-icon .material-symbols-outlined {
  font-size: 20px;
}

/* File info */
.att-info {
  display: flex;
  flex-direction: column;
  min-width: 0;
  flex: 1;
}

.att-name {
  font-size: 0.75rem;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--c-text-main);
}

.att-size {
  font-size: 0.65rem;
  color: var(--c-text-muted);
}

/* Remove button */
.att-remove {
  position: absolute;
  top: -6px;
  right: -6px;
  width: 18px;
  height: 18px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--c-alert, #ff3e3e);
  border: none;
  border-radius: 50%;
  color: #fff;
  cursor: pointer;
  opacity: 0;
  transition: opacity 0.12s ease;
}

.att-remove .material-symbols-outlined {
  font-size: 12px;
}
</style>
