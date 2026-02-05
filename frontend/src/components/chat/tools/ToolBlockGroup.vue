<script setup lang="ts">
/**
 * Tool Block Group Component
 * Groups multiple tool calls/results with collapse and batch operations
 * 对标 Cherry-Studio ToolBlockGroup
 *
 * Features:
 * - Collapsible group header
 * - Batch approval for pending tools
 * - Execution statistics
 * - Progress indicator
 */
import { computed, ref } from 'vue'
import type { MessageBlock, ToolCallBlock, ToolResultBlock } from '@/types/message'
import ToolCallBlockVue from '../blocks/ToolCallBlock.vue'
import ToolResultBlockVue from '../blocks/ToolResultBlock.vue'

const props = defineProps<{
  /** Tool call and result blocks */
  blocks: MessageBlock[]
  /** Is streaming */
  isStreaming?: boolean
}>()

const emit = defineEmits<{
  approve: [blockId: string]
  reject: [blockId: string]
  approveAll: []
  rejectAll: []
}>()

// State
const isExpanded = ref(true)

// Filter tool blocks
const toolCalls = computed(() =>
  props.blocks.filter((b): b is ToolCallBlock => b.type === 'tool_call')
)

const toolResults = computed(() =>
  props.blocks.filter((b): b is ToolResultBlock => b.type === 'tool_result')
)

// Statistics
const stats = computed(() => {
  const pending = toolCalls.value.filter(t => t.approval === 'pending').length
  const approved = toolCalls.value.filter(t => t.approval === 'approved').length
  const rejected = toolCalls.value.filter(t => t.approval === 'rejected').length
  const completed = toolResults.value.length
  const errors = toolResults.value.filter(t => t.isError).length

  return {
    total: toolCalls.value.length,
    pending,
    approved,
    rejected,
    completed,
    errors,
    success: completed - errors,
  }
})

// Has pending approvals
const hasPending = computed(() => stats.value.pending > 0)

// Progress percentage
const progress = computed(() => {
  if (stats.value.total === 0) return 100
  return Math.round((stats.value.completed / stats.value.total) * 100)
})

// Status color
const statusColor = computed(() => {
  if (stats.value.errors > 0) return '#e74c3c'
  if (stats.value.pending > 0) return '#f39c12'
  if (stats.value.completed === stats.value.total) return '#27ae60'
  return 'var(--c-primary)'
})

// Toggle expand
function toggleExpand() {
  isExpanded.value = !isExpanded.value
}

// Batch approve all pending
function approveAll() {
  emit('approveAll')
}

// Batch reject all pending
function rejectAll() {
  emit('rejectAll')
}

// Get result for a tool call
function getResultForCall(callId: string): ToolResultBlock | undefined {
  return toolResults.value.find(r => r.toolCallId === callId)
}
</script>

<template>
  <div class="tool-block-group" :class="{ collapsed: !isExpanded }">
    <!-- Group Header -->
    <div class="group-header" @click="toggleExpand">
      <div class="header-left">
        <span class="material-symbols-outlined toggle-icon">
          {{ isExpanded ? 'expand_more' : 'chevron_right' }}
        </span>
        <span class="material-symbols-outlined group-icon">build</span>
        <span class="group-title">工具调用</span>
        <span class="tool-count">{{ stats.total }} 个工具</span>
      </div>

      <div class="header-right">
        <!-- Statistics badges -->
        <div class="stats-badges">
          <span v-if="stats.pending > 0" class="badge pending">
            <span class="material-symbols-outlined">hourglass_empty</span>
            {{ stats.pending }}
          </span>
          <span v-if="stats.success > 0" class="badge success">
            <span class="material-symbols-outlined">check_circle</span>
            {{ stats.success }}
          </span>
          <span v-if="stats.errors > 0" class="badge error">
            <span class="material-symbols-outlined">error</span>
            {{ stats.errors }}
          </span>
        </div>

        <!-- Progress bar -->
        <div v-if="!isExpanded" class="progress-bar">
          <div
            class="progress-fill"
            :style="{ width: `${progress}%`, backgroundColor: statusColor }"
          />
        </div>
      </div>
    </div>

    <!-- Batch Actions (when has pending) -->
    <div v-if="hasPending && isExpanded" class="batch-actions">
      <div class="batch-info">
        <span class="material-symbols-outlined">info</span>
        {{ stats.pending }} 个工具等待批准
      </div>
      <div class="batch-buttons">
        <button class="batch-btn reject" @click.stop="rejectAll">
          <span class="material-symbols-outlined">close</span>
          全部拒绝
        </button>
        <button class="batch-btn approve" @click.stop="approveAll">
          <span class="material-symbols-outlined">check</span>
          全部批准
        </button>
      </div>
    </div>

    <!-- Tool Blocks -->
    <div v-show="isExpanded" class="group-content">
      <template v-for="call in toolCalls" :key="call.id">
        <!-- Tool Call -->
        <ToolCallBlockVue
          :block="call"
          :is-streaming="isStreaming"
          @approve="emit('approve', $event)"
          @reject="emit('reject', $event)"
        />

        <!-- Tool Result (if exists) -->
        <ToolResultBlockVue
          v-if="getResultForCall(call.id)"
          :block="getResultForCall(call.id)!"
          :is-streaming="isStreaming"
        />
      </template>
    </div>

    <!-- Collapsed Summary -->
    <div v-if="!isExpanded" class="collapsed-summary">
      <div class="summary-tools">
        <span
          v-for="call in toolCalls.slice(0, 5)"
          :key="call.id"
          class="tool-chip"
          :class="{
            pending: call.approval === 'pending',
            approved: call.approval === 'approved',
            rejected: call.approval === 'rejected',
          }"
        >
          {{ call.toolName }}
        </span>
        <span v-if="toolCalls.length > 5" class="more-chip">
          +{{ toolCalls.length - 5 }} more
        </span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.tool-block-group {
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 10px;
  margin: 0.75em 0;
  overflow: hidden;
}

/* Group Header */
.group-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 14px;
  background: var(--bg-card);
  cursor: pointer;
  transition: background 0.15s ease;
}

.group-header:hover {
  background: var(--c-primary-dim);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 8px;
}

.toggle-icon {
  font-size: 20px;
  color: var(--c-text-muted);
  transition: transform 0.2s ease;
}

.group-icon {
  font-size: 18px;
  color: var(--c-primary);
}

.group-title {
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--c-text-main);
}

.tool-count {
  font-size: 0.75rem;
  padding: 2px 8px;
  background: var(--bg-main);
  color: var(--c-text-muted);
  border-radius: 10px;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 12px;
}

/* Statistics badges */
.stats-badges {
  display: flex;
  gap: 6px;
}

.badge {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  font-size: 0.75rem;
  border-radius: 10px;
}

.badge .material-symbols-outlined {
  font-size: 14px;
}

.badge.pending {
  background: rgba(243, 156, 18, 0.15);
  color: #f39c12;
}

.badge.success {
  background: rgba(39, 174, 96, 0.15);
  color: #27ae60;
}

.badge.error {
  background: rgba(231, 76, 60, 0.15);
  color: #e74c3c;
}

/* Progress bar */
.progress-bar {
  width: 60px;
  height: 4px;
  background: var(--bg-main);
  border-radius: 2px;
  overflow: hidden;
}

.progress-fill {
  height: 100%;
  transition: width 0.3s ease;
}

/* Batch Actions */
.batch-actions {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 14px;
  background: rgba(243, 156, 18, 0.08);
  border-bottom: 1px solid var(--c-border);
}

.batch-info {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.85rem;
  color: #f39c12;
}

.batch-info .material-symbols-outlined {
  font-size: 16px;
}

.batch-buttons {
  display: flex;
  gap: 8px;
}

.batch-btn {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 12px;
  border: none;
  border-radius: 6px;
  font-size: 0.8rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s ease;
}

.batch-btn .material-symbols-outlined {
  font-size: 16px;
}

.batch-btn.approve {
  background: #27ae60;
  color: white;
}

.batch-btn.approve:hover {
  background: #2ecc71;
}

.batch-btn.reject {
  background: transparent;
  border: 1px solid var(--c-border);
  color: var(--c-text-muted);
}

.batch-btn.reject:hover {
  background: #e74c3c;
  border-color: #e74c3c;
  color: white;
}

/* Group Content */
.group-content {
  padding: 8px;
}

.group-content > * {
  margin: 8px 0;
}

.group-content > *:first-child {
  margin-top: 0;
}

.group-content > *:last-child {
  margin-bottom: 0;
}

/* Collapsed Summary */
.collapsed-summary {
  padding: 10px 14px;
  border-top: 1px solid var(--c-border);
}

.summary-tools {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.tool-chip {
  padding: 4px 10px;
  font-size: 0.75rem;
  font-family: 'Fira Code', monospace;
  background: var(--bg-main);
  color: var(--c-text-muted);
  border-radius: 4px;
  border-left: 2px solid var(--c-primary);
}

.tool-chip.pending {
  border-left-color: #f39c12;
}

.tool-chip.approved {
  border-left-color: #27ae60;
}

.tool-chip.rejected {
  border-left-color: #e74c3c;
  opacity: 0.6;
}

.more-chip {
  padding: 4px 10px;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  font-style: italic;
}

/* Light theme */
[data-theme="light"] .batch-actions {
  background: rgba(243, 156, 18, 0.05);
}
</style>
