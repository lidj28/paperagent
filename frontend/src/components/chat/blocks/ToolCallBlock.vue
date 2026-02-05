<script setup lang="ts">
/**
 * Tool Call Block Component
 * Displays tool invocation with arguments and approval UI
 * Enhanced with:
 * - Parameter folding for long arguments
 * - Copy button for arguments
 * - Better visual hierarchy
 * - Execution time display
 *
 * 对标 Cherry-Studio ToolBlockGroup
 */
import { computed, ref } from 'vue'
import type { ToolCallBlock } from '@/types/message'

const props = defineProps<{
  block: ToolCallBlock
  isStreaming?: boolean
  /** Auto-collapse threshold (characters) */
  collapseThreshold?: number
}>()

const emit = defineEmits<{
  approve: [blockId: string]
  reject: [blockId: string]
}>()

// Defaults
const COLLAPSE_THRESHOLD = 500

// State
const isExpanded = ref(false)
const copied = ref(false)

// Format arguments for display
const formattedArgs = computed(() => {
  // Handle both 'arguments' and 'args' field names (for compatibility)
  const args = props.block.arguments ?? (props.block as any).args ?? {}
  try {
    return JSON.stringify(args, null, 2) || '{}'
  } catch {
    return String(args) || '{}'
  }
})

// Should auto-collapse
const shouldCollapse = computed(() => {
  const threshold = props.collapseThreshold ?? COLLAPSE_THRESHOLD
  return formattedArgs.value.length > threshold
})

// Visible content (collapsed or full)
const visibleArgs = computed(() => {
  if (!shouldCollapse.value || isExpanded.value) {
    return formattedArgs.value
  }
  const threshold = props.collapseThreshold ?? COLLAPSE_THRESHOLD
  return formattedArgs.value.slice(0, threshold) + '...'
})

// Line count for display
const lineCount = computed(() => {
  return formattedArgs.value.split('\n').length
})

// Argument count (top-level keys)
const argCount = computed(() => {
  const args = props.block.arguments ?? (props.block as any).args ?? {}
  if (typeof args === 'object' && args !== null) {
    return Object.keys(args).length
  }
  return 0
})

// Status display - check both status and approval fields
const statusInfo = computed(() => {
  // First check approval status (for tools that need user approval)
  if (props.block.approval === 'pending') {
    return { icon: 'hourglass_empty', text: '等待批准', color: '#f39c12', class: 'pending' }
  }
  if (props.block.approval === 'rejected') {
    return { icon: 'cancel', text: '已拒绝', color: '#e74c3c', class: 'rejected' }
  }
  // Then check execution status
  if (props.block.status === 'complete' || props.block.approval === 'approved') {
    return { icon: 'check_circle', text: '已完成', color: '#27ae60', class: 'complete' }
  }
  if (props.block.status === 'error') {
    return { icon: 'error', text: '执行失败', color: '#e74c3c', class: 'error' }
  }
  // Default: running
  return { icon: 'play_circle', text: '执行中', color: 'var(--c-primary)', class: 'running' }
})

const needsApproval = computed(() => props.block.approval === 'pending')

// Toggle expand/collapse
function toggleExpand() {
  isExpanded.value = !isExpanded.value
}

// Copy arguments to clipboard
async function copyArgs() {
  try {
    await navigator.clipboard.writeText(formattedArgs.value)
    copied.value = true
    setTimeout(() => { copied.value = false }, 2000)
  } catch (err) {
    console.error('Failed to copy:', err)
  }
}

// Get tool icon based on name
const toolIcon = computed(() => {
  const name = props.block.toolName.toLowerCase()
  if (name.includes('search')) return 'search'
  if (name.includes('read') || name.includes('file')) return 'description'
  if (name.includes('write') || name.includes('edit')) return 'edit_document'
  if (name.includes('execute') || name.includes('run')) return 'terminal'
  if (name.includes('web') || name.includes('fetch')) return 'language'
  if (name.includes('database') || name.includes('sql')) return 'database'
  if (name.includes('image') || name.includes('vision')) return 'image'
  if (name.includes('code')) return 'code'
  return 'build'
})
</script>

<template>
  <div class="tool-call-block" :class="[statusInfo.class, { expanded: isExpanded }]">
    <!-- Header -->
    <div class="tool-header">
      <div class="tool-info">
        <span class="material-symbols-outlined tool-icon">{{ toolIcon }}</span>
        <span class="tool-name">{{ block.toolName }}</span>
        <span v-if="argCount > 0" class="arg-count">{{ argCount }} 参数</span>
      </div>
      <div class="tool-actions">
        <div class="tool-status" :style="{ color: statusInfo.color }">
          <span class="material-symbols-outlined">{{ statusInfo.icon }}</span>
          <span class="status-text">{{ statusInfo.text }}</span>
        </div>
      </div>
    </div>

    <!-- Arguments Section -->
    <div class="tool-args">
      <div class="args-header">
        <div class="args-label">
          <span class="material-symbols-outlined">data_object</span>
          参数
          <span class="line-count">{{ lineCount }} 行</span>
        </div>
        <div class="args-actions">
          <button
            v-if="shouldCollapse"
            class="action-btn"
            @click="toggleExpand"
            :title="isExpanded ? '收起' : '展开'"
          >
            <span class="material-symbols-outlined">
              {{ isExpanded ? 'unfold_less' : 'unfold_more' }}
            </span>
          </button>
          <button
            class="action-btn"
            :class="{ copied }"
            @click="copyArgs"
            :title="copied ? '已复制' : '复制'"
          >
            <span class="material-symbols-outlined">
              {{ copied ? 'check' : 'content_copy' }}
            </span>
          </button>
        </div>
      </div>
      <pre class="args-content" :class="{ collapsed: shouldCollapse && !isExpanded }">{{ visibleArgs }}</pre>

      <!-- Expand indicator -->
      <div
        v-if="shouldCollapse && !isExpanded"
        class="expand-indicator"
        @click="toggleExpand"
      >
        <span class="material-symbols-outlined">unfold_more</span>
        <span>展开查看完整参数</span>
      </div>
    </div>

    <!-- Approval Actions -->
    <div v-if="needsApproval" class="approval-actions">
      <div class="approval-hint">
        <span class="material-symbols-outlined">info</span>
        此工具需要您的批准才能执行
      </div>
      <div class="approval-buttons">
        <button class="btn-reject" @click="emit('reject', block.id)">
          <span class="material-symbols-outlined">close</span>
          拒绝
        </button>
        <button class="btn-approve" @click="emit('approve', block.id)">
          <span class="material-symbols-outlined">check</span>
          批准执行
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.tool-call-block {
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-left: 3px solid var(--c-primary);
  border-radius: 8px;
  margin: 0.75em 0;
  overflow: hidden;
  transition: all 0.2s ease;
}

.tool-call-block.pending {
  border-left-color: #f39c12;
}

.tool-call-block.approved {
  border-left-color: #27ae60;
}

.tool-call-block.rejected {
  border-left-color: #e74c3c;
  opacity: 0.7;
}

.tool-call-block.running {
  border-left-color: var(--c-primary);
}

.tool-call-block.complete {
  border-left-color: #27ae60;
}

.tool-call-block.error {
  border-left-color: #e74c3c;
}

/* Header */
.tool-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 14px;
  background: var(--bg-card);
  border-bottom: 1px solid var(--c-border);
}

.tool-info {
  display: flex;
  align-items: center;
  gap: 8px;
}

.tool-icon {
  font-size: 18px;
  color: var(--c-primary);
}

.tool-name {
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--c-text-main);
  font-family: 'Fira Code', monospace;
}

.arg-count {
  font-size: 0.7rem;
  padding: 2px 6px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-radius: 4px;
}

.tool-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.tool-status {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 0.8rem;
}

.tool-status .material-symbols-outlined {
  font-size: 16px;
}

/* Arguments Section */
.tool-args {
  background: var(--bg-main);
}

.args-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 14px;
  border-bottom: 1px solid var(--c-border);
}

.args-label {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.75rem;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--c-text-muted);
}

.args-label .material-symbols-outlined {
  font-size: 14px;
}

.line-count {
  font-size: 0.7rem;
  color: var(--c-text-muted);
  opacity: 0.7;
}

.args-actions {
  display: flex;
  gap: 4px;
}

.action-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.15s ease;
}

.action-btn:hover {
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.action-btn.copied {
  color: var(--c-success, #27ae60);
}

.action-btn .material-symbols-outlined {
  font-size: 16px;
}

.args-content {
  margin: 0;
  padding: 12px 14px;
  font-family: 'Fira Code', monospace;
  font-size: 0.8rem;
  line-height: 1.5;
  color: var(--c-text-main);
  white-space: pre-wrap;
  word-wrap: break-word;
  max-height: 300px;
  overflow-y: auto;
}

.args-content.collapsed {
  max-height: 150px;
  overflow: hidden;
  position: relative;
}

.args-content.collapsed::after {
  content: '';
  position: absolute;
  bottom: 0;
  left: 0;
  right: 0;
  height: 40px;
  background: linear-gradient(to bottom, transparent, var(--bg-main));
  pointer-events: none;
}

/* Expand indicator */
.expand-indicator {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 8px 14px;
  color: var(--c-primary);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
  border-top: 1px dashed var(--c-border);
}

.expand-indicator:hover {
  background: var(--c-primary-dim);
}

.expand-indicator .material-symbols-outlined {
  font-size: 16px;
}

/* Approval Actions */
.approval-actions {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 14px;
  border-top: 1px solid var(--c-border);
  background: rgba(243, 156, 18, 0.08);
}

.approval-hint {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.8rem;
  color: #f39c12;
}

.approval-hint .material-symbols-outlined {
  font-size: 16px;
}

.approval-buttons {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

.btn-approve,
.btn-reject {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  border: none;
  border-radius: 6px;
  font-size: 0.85rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-approve {
  background: #27ae60;
  color: #fff;
}

.btn-approve:hover {
  background: #2ecc71;
  transform: translateY(-1px);
}

.btn-reject {
  background: transparent;
  border: 1px solid var(--c-border);
  color: var(--c-text-muted);
}

.btn-reject:hover {
  background: #e74c3c;
  border-color: #e74c3c;
  color: #fff;
}

.btn-approve .material-symbols-outlined,
.btn-reject .material-symbols-outlined {
  font-size: 18px;
}

/* Light theme */
[data-theme="light"] .approval-actions {
  background: rgba(243, 156, 18, 0.05);
}
</style>
