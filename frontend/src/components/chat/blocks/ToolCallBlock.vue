<script setup lang="ts">
/**
 * Tool Call Block Component
 * Displays tool invocation with arguments and approval UI
 */
import { computed } from 'vue'
import type { ToolCallBlock } from '@/types/message'

const props = defineProps<{
  block: ToolCallBlock
  isStreaming?: boolean
}>()

const emit = defineEmits<{
  approve: [blockId: string]
  reject: [blockId: string]
}>()

// Format arguments for display
const formattedArgs = computed(() => {
  try {
    return JSON.stringify(props.block.arguments, null, 2)
  } catch {
    return String(props.block.arguments)
  }
})

// Status display
const statusInfo = computed(() => {
  switch (props.block.approval) {
    case 'pending':
      return { icon: 'hourglass_empty', text: '等待批准', color: '#f39c12' }
    case 'approved':
      return { icon: 'check_circle', text: '已批准', color: '#27ae60' }
    case 'rejected':
      return { icon: 'cancel', text: '已拒绝', color: '#e74c3c' }
    default:
      return { icon: 'play_circle', text: '执行中', color: 'var(--c-primary)' }
  }
})

const needsApproval = computed(() => props.block.approval === 'pending')
</script>

<template>
  <div class="tool-call-block" :class="{ pending: needsApproval }">
    <div class="tool-header">
      <div class="tool-info">
        <span class="material-symbols-outlined tool-icon">build</span>
        <span class="tool-name">{{ block.toolName }}</span>
      </div>
      <div class="tool-status" :style="{ color: statusInfo.color }">
        <span class="material-symbols-outlined">{{ statusInfo.icon }}</span>
        <span class="status-text">{{ statusInfo.text }}</span>
      </div>
    </div>

    <div class="tool-args">
      <div class="args-label">参数</div>
      <pre class="args-content">{{ formattedArgs }}</pre>
    </div>

    <div v-if="needsApproval" class="approval-actions">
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
</template>

<style scoped>
.tool-call-block {
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-left: 3px solid var(--c-primary);
  margin: 0.75em 0;
  overflow: hidden;
}

.tool-call-block.pending {
  border-left-color: #f39c12;
}

.tool-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 14px;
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

.tool-status {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 0.8rem;
}

.tool-status .material-symbols-outlined {
  font-size: 16px;
}

.tool-args {
  padding: 12px 14px;
  background: var(--bg-main);
}

.args-label {
  font-size: 0.7rem;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--c-text-muted);
  margin-bottom: 6px;
}

.args-content {
  margin: 0;
  font-family: 'Fira Code', monospace;
  font-size: 0.8rem;
  line-height: 1.5;
  color: var(--c-text-main);
  white-space: pre-wrap;
  word-wrap: break-word;
  max-height: 200px;
  overflow-y: auto;
}

.approval-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding: 12px 14px;
  border-top: 1px solid var(--c-border);
  background: rgba(243, 156, 18, 0.1);
}

.btn-approve,
.btn-reject {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  border: none;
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
</style>
