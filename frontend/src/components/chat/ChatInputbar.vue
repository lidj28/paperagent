<script setup lang="ts">
/**
 * ChatInputbar - 共享聊天输入框（PDF 阅读 / 助手页公用）
 *
 * 负责通用部分：高度拖拽、附件（按钮/预览条/粘贴/拖放/错误提示）、
 * 文本域、发送/停止按钮。各页面专属控件通过插槽插入：
 *   tools        工具栏行（InputbarTools）
 *   above        输入行上方的自定义区域（命令面板、引用区、技能变量…）
 *   actions-left 输入行左侧附加按钮（PDF 的上下文范围下拉）
 */
import { ref, computed } from 'vue'
import AttachmentBar from '@/components/pdf-chat/chat/AttachmentBar.vue'
import type { Attachment } from '@/composables/useAttachments'

const props = withDefaults(defineProps<{
  modelValue: string
  placeholder?: string
  /** 输入禁用（如未选择助手） */
  disabled?: boolean
  isStreaming?: boolean
  /** 附件列表；不传即不显示附件按钮与预览条 */
  attachments?: Attachment[]
  /** 是否显示附件按钮（需页面接入 useAttachments 才有意义） */
  showAttach?: boolean
  /** 附件错误提示文案 */
  attachmentError?: string | null
  /** 覆盖默认的可发送判定（默认：有文本或有附件） */
  canSend?: boolean
  /** 文件选择框的 accept */
  accept?: string
}>(), {
  placeholder: '输入消息，Enter 发送，Shift+Enter 换行',
  disabled: false,
  isStreaming: false,
  attachments: () => [],
  showAttach: false,
  attachmentError: null,
  canSend: undefined,
  accept: 'image/*,.pdf,.txt,.md,.csv,.json,.py,.js,.jsx,.ts,.tsx,.yaml,.yml,.log,.xml,.html,.htm,.css,.scss,.sh,.c,.cpp,.h,.java,.go,.rs,.rb,.php,.sql,.lua,.toml,.ini,.env',
})

const emit = defineEmits<{
  'update:modelValue': [value: string]
  send: []
  stop: []
  /** 用户选择/粘贴/拖入文件 */
  files: [files: FileList]
  removeAttachment: [id: string]
  paste: [event: ClipboardEvent]
  dismissError: []
  input: [event: Event]
  keydown: [event: KeyboardEvent]
}>()

const fileInputRef = ref<HTMLInputElement | null>(null)
const textareaRef = ref<HTMLTextAreaElement | null>(null)

// ==================== 高度拖拽 ====================

const inputHeight = ref(36)
let dragStartY = 0
let dragStartHeight = 36

function startDrag(e: MouseEvent) {
  dragStartY = e.clientY
  dragStartHeight = inputHeight.value
  document.addEventListener('mousemove', onDrag)
  document.addEventListener('mouseup', stopDrag)
}

function onDrag(e: MouseEvent) {
  inputHeight.value = Math.min(Math.max(dragStartHeight + (dragStartY - e.clientY), 36), 240)
}

function stopDrag() {
  document.removeEventListener('mousemove', onDrag)
  document.removeEventListener('mouseup', stopDrag)
}

// ==================== 输入 ====================

const sendable = computed(() => {
  if (props.canSend !== undefined) return props.canSend
  return !!props.modelValue.trim() || props.attachments.length > 0
})

function onInput(e: Event) {
  const el = e.target as HTMLTextAreaElement
  emit('update:modelValue', el.value)
  emit('input', e)
}

function onKeydown(e: KeyboardEvent) {
  emit('keydown', e)
  if (e.defaultPrevented) return
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault()
    if (sendable.value && !props.isStreaming && !props.disabled) emit('send')
  }
}

function triggerFileAttach() {
  fileInputRef.value?.click()
}

function onFileChange(e: Event) {
  const input = e.target as HTMLInputElement
  if (input.files?.length) emit('files', input.files)
  input.value = ''
}

function focus() {
  textareaRef.value?.focus()
}

defineExpose({ focus, inputHeight })
</script>

<template>
  <div class="input-area">
    <!-- 高度拖拽条 -->
    <div class="input-resizer" @mousedown="startDrag">
      <div class="resizer-line"></div>
    </div>

    <slot name="tools" />
    <slot name="above" />

    <input
      v-if="showAttach"
      ref="fileInputRef"
      type="file"
      multiple
      :accept="accept"
      style="display: none;"
      @change="onFileChange"
    />

    <AttachmentBar
      v-if="showAttach"
      :attachments="attachments"
      @remove="(id: string) => emit('removeAttachment', id)"
    />

    <Transition name="att-error">
      <div v-if="attachmentError" class="attachment-error" @click="emit('dismissError')">
        <span class="material-symbols-outlined">warning</span>
        {{ attachmentError }}
      </div>
    </Transition>

    <div class="input-row">
      <button
        v-if="showAttach"
        class="attach-btn"
        title="添加附件"
        :disabled="isStreaming || disabled"
        @click="triggerFileAttach"
      >
        <span class="material-symbols-outlined">attach_file</span>
      </button>

      <slot name="actions-left" />

      <textarea
        ref="textareaRef"
        :value="modelValue"
        :placeholder="placeholder"
        :disabled="disabled"
        rows="1"
        :style="{ minHeight: inputHeight + 'px', maxHeight: inputHeight + 'px' }"
        @input="onInput"
        @keydown="onKeydown"
        @paste="(e: ClipboardEvent) => emit('paste', e)"
      />

      <div class="input-actions">
        <button
          v-if="isStreaming"
          class="action-btn stop"
          title="停止生成"
          @click="emit('stop')"
        >
          <span class="material-symbols-outlined">stop</span>
        </button>
        <button
          v-else
          class="action-btn send"
          :disabled="!sendable || disabled"
          title="发送"
          @click="emit('send')"
        >
          <span class="material-symbols-outlined">arrow_upward</span>
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.input-area {
  display: flex;
  flex-direction: column;
  background: var(--bg-panel);
  position: relative;
}

/* 高度拖拽条 —— 与 SplitPane 一致的观感 */
.input-resizer {
  height: 4px;
  cursor: ns-resize;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
}

.input-resizer .resizer-line {
  width: 100%;
  height: 1px;
  background: var(--c-border);
  transition: background-color 0.15s ease;
}

.input-resizer:hover .resizer-line,
.input-resizer:active .resizer-line {
  background: var(--c-primary);
}

.attachment-error {
  padding: 6px 14px;
  background: rgba(255, 165, 0, 0.12);
  color: #f59e0b;
  font-size: 0.8rem;
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
}

.attachment-error .material-symbols-outlined {
  font-size: 16px;
}

.att-error-enter-active,
.att-error-leave-active {
  transition: all 0.2s ease;
}

.att-error-enter-from,
.att-error-leave-to {
  opacity: 0;
  max-height: 0;
  padding-top: 0;
  padding-bottom: 0;
}

.input-row {
  display: flex;
  gap: 6px;
  align-items: flex-end;
  padding: 10px 12px;
}

.attach-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 32px;
  min-width: 32px;
  padding: 0 4px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 50%;
  transition: all 0.15s ease;
  flex-shrink: 0;
}

.attach-btn:hover:not(:disabled) {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.attach-btn:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

.attach-btn .material-symbols-outlined {
  font-size: 18px;
}

.input-row textarea {
  flex: 1;
  min-height: 36px;
  max-height: 240px;
  padding: 8px 14px;
  background: var(--bg-main);
  border: var(--border-base);
  border-radius: 18px;
  color: var(--c-text-main);
  font-size: 0.875rem;
  font-family: inherit;
  line-height: 1.5;
  resize: none;
  outline: none;
  transition: border-color 0.15s ease;
  overflow-y: auto;
}

.input-row textarea:focus {
  border-color: var(--c-primary);
}

.input-row textarea:disabled {
  opacity: 0.5;
}

.input-actions {
  display: flex;
  align-items: center;
}

.action-btn {
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--c-primary);
  border: none;
  border-radius: 50%;
  color: var(--bg-main);
  cursor: pointer;
  transition: all 0.15s ease;
}

.action-btn:hover:not(:disabled) {
  transform: scale(1.05);
}

.action-btn:disabled {
  background: var(--c-text-muted);
  opacity: 0.4;
  cursor: not-allowed;
}

.action-btn.stop {
  background: var(--c-alert);
}

.action-btn .material-symbols-outlined {
  font-size: 18px;
}
</style>
