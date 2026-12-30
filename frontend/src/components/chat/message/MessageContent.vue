<script setup lang="ts">
/**
 * MessageContent - 共享消息体渲染（PDF 阅读 / 助手页公用）
 *
 * 助手消息：块渲染（思考/工具/图片…）+ markdown 正文；
 * 用户消息：图片缩略图 + 纯文本 + 文件卡片。
 * 引用点击、图片点击以事件抛给页面处理。
 */
import BlockRenderer from '@/components/chat/blocks/BlockRenderer.vue'
import MarkdownRenderer from '@/components/chat/MarkdownRenderer.vue'
import type { Message } from '@/types/message'

const props = defineProps<{ message: Message }>()

const emit = defineEmits<{
  citationClick: [index: number]
  imageClick: [url: string]
}>()

function blocksOf(type: string) {
  return (props.message.blocks || []).filter(b => b.type === type) as any[]
}

function getFileIcon(mimeType?: string, filename?: string): string {
  const mime = (mimeType || '').toLowerCase()
  const ext = filename?.split('.').pop()?.toLowerCase() || ''
  if (mime.includes('pdf') || ext === 'pdf') return 'picture_as_pdf'
  if (['py'].includes(ext)) return 'terminal'
  if (['js', 'jsx', 'ts', 'tsx'].includes(ext)) return 'javascript'
  if (['json'].includes(ext)) return 'data_object'
  if (['sql'].includes(ext)) return 'database'
  if (['md'].includes(ext)) return 'article'
  if (['csv'].includes(ext)) return 'table_chart'
  if (['html', 'htm', 'css', 'scss', 'xml'].includes(ext)) return 'code'
  if (['c', 'cpp', 'h', 'java', 'go', 'rs', 'rb', 'php'].includes(ext)) return 'code'
  if (['sh', 'bash', 'bat', 'cmd'].includes(ext)) return 'terminal'
  if (['yaml', 'yml', 'toml', 'ini', 'conf', 'env'].includes(ext)) return 'settings'
  if (['log'].includes(ext)) return 'receipt_long'
  if (mime.includes('text')) return 'description'
  return 'attach_file'
}

function getFileIconClass(mimeType?: string): string {
  const mime = (mimeType || '').toLowerCase()
  if (mime.includes('pdf')) return 'icon-pdf'
  if (mime.includes('image')) return 'icon-image'
  if (mime.includes('text') || mime.includes('json') || mime.includes('xml') || mime.includes('javascript')) return 'icon-code'
  return 'icon-default'
}

function formatAttSize(bytes: number): string {
  if (bytes < 1024) return `${bytes}B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)}KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)}MB`
}
</script>

<template>
  <div
    class="message-content"
    :class="{ 'markdown-body': message.role === 'assistant', 'is-user': message.role !== 'assistant' }"
  >
    <template v-if="message.role === 'assistant'">
      <BlockRenderer
        v-for="block in message.blocks"
        :key="block.id"
        :block="block"
        :is-streaming="message.status === 'streaming'"
      />
      <MarkdownRenderer
        v-if="message.content"
        :content="message.content"
        :is-streaming="message.status === 'streaming'"
        @citationClick="(idx: number) => emit('citationClick', idx)"
      />
    </template>

    <template v-else>
      <div v-if="blocksOf('image').length" class="user-images">
        <div
          v-for="block in blocksOf('image')"
          :key="block.id"
          class="user-image-thumb"
          @click="emit('imageClick', block.url)"
        >
          <img :src="block.url" :alt="block.alt || ''" />
        </div>
      </div>

      <span v-if="message.content">{{ message.content }}</span>

      <div v-if="blocksOf('file').length" class="user-files">
        <div v-for="block in blocksOf('file')" :key="block.id" class="user-file-card">
          <div class="ufc-icon" :class="getFileIconClass(block.mimeType)">
            <span class="material-symbols-outlined">{{ getFileIcon(block.mimeType, block.filename) }}</span>
          </div>
          <div class="ufc-info">
            <span class="ufc-name" :title="block.filename">{{ block.filename }}</span>
            <span v-if="block.size" class="ufc-size">{{ formatAttSize(block.size) }}</span>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.message-content {
  font-size: 0.9rem;
  line-height: 1.65;
  color: var(--c-text-main);
  word-break: break-word;
}

.message-content.is-user {
  white-space: pre-wrap;
}

/* 用户图片附件 */
.user-images {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 6px;
}

.user-image-thumb {
  width: 120px;
  height: 120px;
  border-radius: 10px;
  overflow: hidden;
  cursor: zoom-in;
  border: 2px solid rgba(255, 255, 255, 0.12);
  transition: border-color 0.15s ease, transform 0.15s ease;
  flex-shrink: 0;
}

.user-image-thumb:hover {
  border-color: rgba(255, 255, 255, 0.35);
  transform: scale(1.03);
}

.user-image-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

/* 用户文件附件卡片 */
.user-files {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 6px;
}

.user-file-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 10px;
  max-width: 280px;
  transition: background 0.15s ease;
}

.user-file-card:hover {
  background: rgba(255, 255, 255, 0.14);
}

.ufc-icon {
  width: 36px;
  height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  flex-shrink: 0;
}

.ufc-icon.icon-pdf {
  background: rgba(239, 68, 68, 0.15);
  color: #f87171;
}

.ufc-icon.icon-image {
  background: rgba(139, 92, 246, 0.15);
  color: #a78bfa;
}

.ufc-icon.icon-code {
  background: rgba(59, 130, 246, 0.15);
  color: #60a5fa;
}

.ufc-icon.icon-default {
  background: rgba(255, 255, 255, 0.1);
  color: rgba(255, 255, 255, 0.65);
}

.ufc-icon .material-symbols-outlined {
  font-size: 20px;
}

.ufc-info {
  display: flex;
  flex-direction: column;
  min-width: 0;
  flex: 1;
}

.ufc-name {
  font-size: 0.78rem;
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  color: inherit;
}

.ufc-size {
  font-size: 0.65rem;
  opacity: 0.6;
  margin-top: 1px;
}
</style>
