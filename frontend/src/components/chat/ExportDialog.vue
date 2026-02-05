<script setup lang="ts">
/**
 * Export Dialog Component
 *
 * 导出对话框 - 对标 Cherry-Studio 实现
 *
 * 功能：
 * 1. 多格式选择 (Markdown/HTML/JSON/TXT)
 * 2. 导出选项配置
 * 3. 预览与下载
 */
import { ref, computed, watch } from 'vue'
import type { Message } from '@/types/message'
import {
  exportMessages,
  downloadExport,
  copyExportToClipboard,
  type ExportFormat,
  type ExportOptions,
  type ExportResult,
} from '@/services/export'

// ==================== Props & Emits ====================

const props = defineProps<{
  /** 是否显示对话框 */
  visible: boolean
  /** 要导出的消息 */
  messages: Message[]
  /** 会话标题 */
  sessionTitle?: string
}>()

const emit = defineEmits<{
  (e: 'update:visible', value: boolean): void
  (e: 'exported', result: ExportResult): void
}>()

// ==================== State ====================

const selectedFormat = ref<ExportFormat>('markdown')
const includeThinking = ref(false)
const includeToolCalls = ref(false)
const includeTimestamps = ref(true)
const includeMetadata = ref(false)
const isExporting = ref(false)
const exportResult = ref<ExportResult | null>(null)
const showPreview = ref(false)

// ==================== Format Options ====================

const formatOptions = [
  {
    value: 'markdown' as ExportFormat,
    label: 'Markdown',
    icon: 'description',
    description: '通用格式，支持大多数编辑器',
  },
  {
    value: 'markdown_reason' as ExportFormat,
    label: 'Markdown (含思考)',
    icon: 'psychology',
    description: '包含 AI 思考过程',
  },
  {
    value: 'html' as ExportFormat,
    label: 'HTML',
    icon: 'code',
    description: '网页格式，可直接在浏览器打开',
  },
  {
    value: 'json' as ExportFormat,
    label: 'JSON',
    icon: 'data_object',
    description: '结构化数据，便于程序处理',
  },
  {
    value: 'txt' as ExportFormat,
    label: '纯文本',
    icon: 'text_snippet',
    description: '无格式文本',
  },
]

// ==================== Computed ====================

const dialogVisible = computed({
  get: () => props.visible,
  set: (value) => emit('update:visible', value),
})

const exportOptions = computed<Partial<ExportOptions>>(() => ({
  format: selectedFormat.value,
  title: props.sessionTitle,
  includeThinking: includeThinking.value || selectedFormat.value === 'markdown_reason',
  includeToolCalls: includeToolCalls.value,
  includeTimestamps: includeTimestamps.value,
  includeMetadata: includeMetadata.value,
}))

const previewContent = computed(() => {
  if (!exportResult.value) return ''
  const content = exportResult.value.content
  // 限制预览长度
  if (content.length > 5000) {
    return content.slice(0, 5000) + '\n\n... (内容已截断)'
  }
  return content
})

// ==================== Methods ====================

function handleExport() {
  if (props.messages.length === 0) return

  isExporting.value = true
  try {
    const result = exportMessages(props.messages, exportOptions.value)
    exportResult.value = result
    showPreview.value = true
  } catch (error) {
    console.error('Export failed:', error)
  } finally {
    isExporting.value = false
  }
}

function handleDownload() {
  if (!exportResult.value) return
  downloadExport(exportResult.value)
  emit('exported', exportResult.value)
  dialogVisible.value = false
}

async function handleCopy() {
  if (!exportResult.value) return
  const success = await copyExportToClipboard(exportResult.value)
  if (success) {
    // TODO: Show toast notification
    console.log('Copied to clipboard')
  }
}

function handleClose() {
  dialogVisible.value = false
  showPreview.value = false
  exportResult.value = null
}

function handleBack() {
  showPreview.value = false
  exportResult.value = null
}

// Reset when dialog opens
watch(() => props.visible, (visible) => {
  if (visible) {
    showPreview.value = false
    exportResult.value = null
  }
})
</script>

<template>
  <Teleport to="body">
    <Transition name="modal">
      <div v-if="dialogVisible" class="export-dialog-overlay" @click.self="handleClose">
        <div class="export-dialog">
          <!-- Header -->
          <div class="dialog-header">
            <button v-if="showPreview" class="back-btn" @click="handleBack">
              <span class="material-symbols-rounded">arrow_back</span>
            </button>
            <h3>{{ showPreview ? '导出预览' : '导出对话' }}</h3>
            <button class="close-btn" @click="handleClose">
              <span class="material-symbols-rounded">close</span>
            </button>
          </div>

          <!-- Content -->
          <div class="dialog-content">
            <!-- Format Selection -->
            <template v-if="!showPreview">
              <div class="section">
                <h4>导出格式</h4>
                <div class="format-grid">
                  <button
                    v-for="format in formatOptions"
                    :key="format.value"
                    class="format-option"
                    :class="{ active: selectedFormat === format.value }"
                    @click="selectedFormat = format.value"
                  >
                    <span class="material-symbols-rounded">{{ format.icon }}</span>
                    <span class="label">{{ format.label }}</span>
                    <span class="description">{{ format.description }}</span>
                  </button>
                </div>
              </div>

              <!-- Options -->
              <div class="section">
                <h4>导出选项</h4>
                <div class="options-list">
                  <label class="option-item">
                    <input
                      v-model="includeTimestamps"
                      type="checkbox"
                    >
                    <span>包含时间戳</span>
                  </label>
                  <label class="option-item">
                    <input
                      v-model="includeMetadata"
                      type="checkbox"
                    >
                    <span>包含元数据 (模型、Token 用量)</span>
                  </label>
                  <label class="option-item">
                    <input
                      v-model="includeThinking"
                      type="checkbox"
                      :disabled="selectedFormat === 'markdown_reason'"
                    >
                    <span>包含思考过程</span>
                  </label>
                  <label class="option-item">
                    <input
                      v-model="includeToolCalls"
                      type="checkbox"
                    >
                    <span>包含工具调用</span>
                  </label>
                </div>
              </div>

              <!-- Info -->
              <div class="section info">
                <span class="material-symbols-rounded">info</span>
                <span>将导出 {{ messages.length }} 条消息</span>
              </div>
            </template>

            <!-- Preview -->
            <template v-else>
              <div class="preview-container">
                <div class="preview-header">
                  <span class="filename">{{ exportResult?.filename }}</span>
                  <span class="size">{{ Math.round((exportResult?.content.length || 0) / 1024) }} KB</span>
                </div>
                <pre class="preview-content">{{ previewContent }}</pre>
              </div>
            </template>
          </div>

          <!-- Footer -->
          <div class="dialog-footer">
            <template v-if="!showPreview">
              <button class="btn secondary" @click="handleClose">取消</button>
              <button
                class="btn primary"
                :disabled="isExporting || messages.length === 0"
                @click="handleExport"
              >
                <span v-if="isExporting" class="material-symbols-rounded spinning">progress_activity</span>
                <span v-else class="material-symbols-rounded">preview</span>
                预览
              </button>
            </template>
            <template v-else>
              <button class="btn secondary" @click="handleCopy">
                <span class="material-symbols-rounded">content_copy</span>
                复制
              </button>
              <button class="btn primary" @click="handleDownload">
                <span class="material-symbols-rounded">download</span>
                下载
              </button>
            </template>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.export-dialog-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.6);
  backdrop-filter: blur(4px);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

:global([data-theme="light"]) .export-dialog-overlay {
  background: transparent;
  backdrop-filter: none;
}

.export-dialog {
  background: var(--bg-panel);
  border: var(--border-base);
  border-radius: 16px;
  width: 90%;
  max-width: 560px;
  max-height: 80vh;
  display: flex;
  flex-direction: column;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.3);
}

:global([data-theme="light"]) .export-dialog {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.15), 0 2px 10px rgba(0, 0, 0, 0.1);
}

.dialog-header {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 16px 20px;
  border-bottom: var(--border-base);
}

.dialog-header h3 {
  flex: 1;
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  color: var(--c-text-main);
}

.back-btn,
.close-btn {
  background: none;
  border: none;
  padding: 8px;
  border-radius: 8px;
  cursor: pointer;
  color: var(--c-text-muted);
  transition: all 0.2s;
}

.back-btn:hover,
.close-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.dialog-content {
  flex: 1;
  overflow-y: auto;
  padding: 20px;
}

.section {
  margin-bottom: 24px;
}

.section:last-child {
  margin-bottom: 0;
}

.section h4 {
  margin: 0 0 12px;
  font-size: 14px;
  font-weight: 600;
  color: var(--c-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.format-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px;
}

.format-option {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
  padding: 14px;
  background: var(--bg-card);
  border: 2px solid transparent;
  border-radius: 12px;
  cursor: pointer;
  text-align: left;
  transition: all 0.2s;
}

.format-option:hover {
  border-color: var(--c-primary-dim);
}

.format-option.active {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.format-option .material-symbols-rounded {
  font-size: 24px;
  color: var(--c-primary);
}

.format-option .label {
  font-size: 14px;
  font-weight: 600;
  color: var(--c-text-main);
}

.format-option .description {
  font-size: 12px;
  color: var(--c-text-muted);
}

.options-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.option-item {
  display: flex;
  align-items: center;
  gap: 12px;
  cursor: pointer;
  font-size: 14px;
  color: var(--c-text-main);
}

.option-item input[type="checkbox"] {
  width: 18px;
  height: 18px;
  accent-color: var(--c-primary);
  cursor: pointer;
}

.option-item input:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.section.info {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 16px;
  background: var(--c-primary-dim);
  border-radius: 8px;
  font-size: 14px;
  color: var(--c-text-muted);
}

.section.info .material-symbols-rounded {
  font-size: 20px;
  color: var(--c-primary);
}

.preview-container {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.preview-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 12px;
  background: var(--bg-card);
  border-radius: 8px;
}

.preview-header .filename {
  font-size: 14px;
  font-weight: 500;
  color: var(--c-text-main);
}

.preview-header .size {
  font-size: 12px;
  color: var(--c-text-muted);
}

.preview-content {
  margin: 0;
  padding: 16px;
  background: var(--bg-card);
  border-radius: 8px;
  font-family: 'Fira Code', monospace;
  font-size: 12px;
  line-height: 1.5;
  color: var(--c-text-main);
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 400px;
  overflow-y: auto;
}

.dialog-footer {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  padding: 16px 20px;
  border-top: var(--border-base);
}

.btn {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 20px;
  border: none;
  border-radius: 8px;
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
}

.btn .material-symbols-rounded {
  font-size: 18px;
}

.btn.primary {
  background: var(--c-primary);
  color: var(--bg-main);
}

.btn.primary:hover:not(:disabled) {
  background: var(--c-primary-bright);
}

.btn.primary:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.btn.secondary {
  background: var(--bg-card);
  color: var(--c-text-main);
  border: var(--border-base);
}

.btn.secondary:hover {
  background: var(--bg-panel-hover);
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* Modal Transition */
.modal-enter-active,
.modal-leave-active {
  transition: opacity 0.2s ease;
}

.modal-enter-active .export-dialog,
.modal-leave-active .export-dialog {
  transition: transform 0.2s ease;
}

.modal-enter-from,
.modal-leave-to {
  opacity: 0;
}

.modal-enter-from .export-dialog,
.modal-leave-to .export-dialog {
  transform: scale(0.95) translateY(20px);
}

/* Responsive */
@media (max-width: 600px) {
  .format-grid {
    grid-template-columns: 1fr;
  }

  .export-dialog {
    width: 95%;
    max-height: 90vh;
  }
}
</style>
