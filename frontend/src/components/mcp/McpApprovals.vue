<script setup lang="ts">
/**
 * MCP Approvals Panel Component
 * View and manage tool call approval requests
 */
import { ref, onMounted, onUnmounted, computed } from 'vue'
import { useToast } from '@/composables/useToast'
import * as mcpApi from '@/api/mcp'
import type { ApprovalRequest } from '@/api/mcp'

const toast = useToast()

// State
const loading = ref(true)
const approvals = ref<ApprovalRequest[]>([])
const selectedStatus = ref<string>('pending')

// Auto-refresh
let refreshTimer: ReturnType<typeof setInterval> | null = null

// Status options
const statusOptions = [
  { value: 'pending', label: '待审批', icon: 'pending', color: 'yellow' },
  { value: 'approved', label: '已批准', icon: 'check_circle', color: 'green' },
  { value: 'rejected', label: '已拒绝', icon: 'cancel', color: 'red' },
  { value: 'expired', label: '已过期', icon: 'schedule', color: 'gray' },
]

// Computed
const filteredApprovals = computed(() => {
  if (selectedStatus.value === 'all') {
    return approvals.value
  }
  return approvals.value.filter(a => a.status === selectedStatus.value)
})

const pendingCount = computed(() => {
  return approvals.value.filter(a => a.status === 'pending').length
})

// Load approvals
async function loadApprovals() {
  loading.value = true
  try {
    const result = await mcpApi.listApprovalRequests()
    approvals.value = result.requests
  } catch (e) {
    console.error('Failed to load approvals:', e)
    toast.error('加载审批列表失败')
  } finally {
    loading.value = false
  }
}

// Approve request
async function handleApprove(requestId: string) {
  try {
    await mcpApi.approveRequest(requestId)
    toast.success('已批准请求')
    await loadApprovals()
  } catch (e) {
    console.error('Failed to approve request:', e)
    toast.error('批准请求失败')
  }
}

// Reject request
async function handleReject(requestId: string) {
  const reason = prompt('请输入拒绝原因（可选）：')
  try {
    await mcpApi.rejectRequest(requestId, reason || undefined)
    toast.success('已拒绝请求')
    await loadApprovals()
  } catch (e) {
    console.error('Failed to reject request:', e)
    toast.error('拒绝请求失败')
  }
}

// Format timestamp
function formatTime(timestamp: number): string {
  const date = new Date(timestamp * 1000)
  return date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

// Format wait time
function formatWaitTime(ms: number | null): string {
  if (ms === null) return '-'
  if (ms < 1000) return `${ms}ms`
  return `${(ms / 1000).toFixed(1)}s`
}

// Get status label
function getStatusLabel(status: string): string {
  return statusOptions.find(o => o.value === status)?.label || status
}

// Get status color
function getStatusColor(status: string): string {
  return statusOptions.find(o => o.value === status)?.color || 'gray'
}

// Get status icon
function getStatusIcon(status: string): string {
  return statusOptions.find(o => o.value === status)?.icon || 'help'
}

// Format arguments for display
function formatArgs(args: Record<string, unknown>): string {
  try {
    return JSON.stringify(args, null, 2)
  } catch {
    return String(args)
  }
}

// Lifecycle
onMounted(() => {
  loadApprovals()
  // Auto-refresh every 5 seconds for pending approvals
  refreshTimer = setInterval(loadApprovals, 5000)
})

onUnmounted(() => {
  if (refreshTimer) {
    clearInterval(refreshTimer)
  }
})
</script>

<template>
  <div class="mcp-approvals">
    <div class="approvals-header">
      <div class="header-info">
        <h3>审批请求</h3>
        <span v-if="pendingCount > 0" class="pending-badge">
          {{ pendingCount }} 待处理
        </span>
      </div>
      <p class="header-desc">管理工具调用审批请求</p>
    </div>

    <!-- Filters -->
    <div class="filters">
      <div class="status-tabs">
        <button
          v-for="opt in statusOptions"
          :key="opt.value"
          class="status-tab"
          :class="{ active: selectedStatus === opt.value }"
          @click="selectedStatus = opt.value"
        >
          <span class="material-symbols-outlined" :class="opt.color">{{ opt.icon }}</span>
          {{ opt.label }}
        </button>
        <button
          class="status-tab"
          :class="{ active: selectedStatus === 'all' }"
          @click="selectedStatus = 'all'"
        >
          全部
        </button>
      </div>
      <button class="btn-ghost" @click="loadApprovals" :disabled="loading">
        <span class="material-symbols-outlined" :class="{ spinning: loading }">refresh</span>
      </button>
    </div>

    <!-- Loading -->
    <div v-if="loading && approvals.length === 0" class="loading-state">
      <span class="material-symbols-outlined spinning">sync</span>
      <p>加载中...</p>
    </div>

    <!-- Empty State -->
    <div v-else-if="filteredApprovals.length === 0" class="empty-state">
      <span class="material-symbols-outlined">fact_check</span>
      <p>{{ selectedStatus === 'pending' ? '没有待处理的审批请求' : '没有审批记录' }}</p>
    </div>

    <!-- Approvals List -->
    <div v-else class="approvals-list">
      <div
        v-for="approval in filteredApprovals"
        :key="approval.id"
        class="approval-item"
        :class="approval.status"
      >
        <div class="approval-header">
          <div class="tool-info">
            <span class="tool-name">{{ approval.tool_name }}</span>
            <span class="server-badge">{{ approval.server_name }}</span>
          </div>
          <div class="status-badge" :class="getStatusColor(approval.status)">
            <span class="material-symbols-outlined">{{ getStatusIcon(approval.status) }}</span>
            {{ getStatusLabel(approval.status) }}
          </div>
        </div>

        <div class="approval-body">
          <div class="args-section">
            <label>调用参数:</label>
            <pre class="args-code">{{ formatArgs(approval.arguments) }}</pre>
          </div>
        </div>

        <div class="approval-footer">
          <div class="meta-info">
            <span class="meta-item">
              <span class="material-symbols-outlined">schedule</span>
              {{ formatTime(approval.created_at) }}
            </span>
            <span v-if="approval.wait_time_ms !== null" class="meta-item">
              <span class="material-symbols-outlined">timer</span>
              {{ formatWaitTime(approval.wait_time_ms) }}
            </span>
            <span v-if="approval.reject_reason" class="meta-item reason">
              <span class="material-symbols-outlined">info</span>
              {{ approval.reject_reason }}
            </span>
          </div>

          <div v-if="approval.status === 'pending'" class="actions">
            <button class="btn-approve" @click="handleApprove(approval.id)">
              <span class="material-symbols-outlined">check</span>
              批准
            </button>
            <button class="btn-reject" @click="handleReject(approval.id)">
              <span class="material-symbols-outlined">close</span>
              拒绝
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.mcp-approvals {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.approvals-header {
  margin-bottom: 20px;
}

.header-info {
  display: flex;
  align-items: center;
  gap: 12px;
}

.approvals-header h3 {
  margin: 0;
  font-size: 1.1rem;
  color: var(--c-text-main);
}

.pending-badge {
  font-size: 0.75rem;
  padding: 2px 10px;
  background: rgba(234, 179, 8, 0.2);
  color: rgb(234, 179, 8);
  border-radius: 12px;
  font-weight: 600;
}

.header-desc {
  margin: 4px 0 0 0;
  font-size: 0.85rem;
  color: var(--c-text-muted);
}

/* Filters */
.filters {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
}

.status-tabs {
  display: flex;
  gap: 4px;
}

.status-tab {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 14px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.status-tab:hover {
  background: rgba(255, 255, 255, 0.05);
}

.status-tab.active {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.status-tab .material-symbols-outlined {
  font-size: 16px;
}

.status-tab .green { color: rgb(34, 197, 94); }
.status-tab .yellow { color: rgb(234, 179, 8); }
.status-tab .red { color: rgb(239, 68, 68); }
.status-tab .gray { color: var(--c-text-muted); }

.btn-ghost {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 8px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-ghost:hover:not(:disabled) {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.btn-ghost:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

/* Loading & Empty */
.loading-state,
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 60px 20px;
  color: var(--c-text-muted);
}

.loading-state .material-symbols-outlined,
.empty-state .material-symbols-outlined {
  font-size: 48px;
  margin-bottom: 12px;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* Approvals List */
.approvals-list {
  flex: 1;
  overflow-y: auto;
}

.approval-item {
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  margin-bottom: 12px;
  overflow: hidden;
}

.approval-item.pending {
  border-left: 3px solid rgb(234, 179, 8);
}

.approval-item.approved {
  border-left: 3px solid rgb(34, 197, 94);
}

.approval-item.rejected {
  border-left: 3px solid rgb(239, 68, 68);
}

.approval-item.expired {
  border-left: 3px solid var(--c-text-muted);
  opacity: 0.7;
}

.approval-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 16px;
  border-bottom: 1px solid var(--c-border);
}

.tool-info {
  display: flex;
  align-items: center;
  gap: 10px;
}

.tool-name {
  font-weight: 600;
  color: var(--c-text-main);
}

.server-badge {
  font-size: 0.7rem;
  padding: 2px 8px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-radius: 4px;
}

.status-badge {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 0.8rem;
  padding: 4px 10px;
  border-radius: 4px;
}

.status-badge .material-symbols-outlined {
  font-size: 16px;
}

.status-badge.green {
  background: rgba(34, 197, 94, 0.15);
  color: rgb(34, 197, 94);
}

.status-badge.yellow {
  background: rgba(234, 179, 8, 0.15);
  color: rgb(234, 179, 8);
}

.status-badge.red {
  background: rgba(239, 68, 68, 0.15);
  color: rgb(239, 68, 68);
}

.status-badge.gray {
  background: rgba(156, 163, 175, 0.15);
  color: var(--c-text-muted);
}

.approval-body {
  padding: 14px 16px;
}

.args-section label {
  display: block;
  font-size: 0.8rem;
  color: var(--c-text-muted);
  margin-bottom: 6px;
}

.args-code {
  margin: 0;
  padding: 10px;
  background: rgba(0, 0, 0, 0.2);
  border-radius: 6px;
  font-size: 0.8rem;
  font-family: monospace;
  color: var(--c-text-main);
  overflow-x: auto;
  max-height: 150px;
}

.approval-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  background: rgba(0, 0, 0, 0.1);
}

.meta-info {
  display: flex;
  gap: 16px;
  flex-wrap: wrap;
}

.meta-item {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 0.8rem;
  color: var(--c-text-muted);
}

.meta-item .material-symbols-outlined {
  font-size: 14px;
}

.meta-item.reason {
  color: rgb(239, 68, 68);
}

.actions {
  display: flex;
  gap: 8px;
}

.btn-approve,
.btn-reject {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 14px;
  border: none;
  border-radius: 6px;
  font-size: 0.85rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-approve {
  background: rgb(34, 197, 94);
  color: white;
}

.btn-approve:hover {
  background: rgb(22, 163, 74);
}

.btn-reject {
  background: rgb(239, 68, 68);
  color: white;
}

.btn-reject:hover {
  background: rgb(220, 38, 38);
}

.btn-approve .material-symbols-outlined,
.btn-reject .material-symbols-outlined {
  font-size: 18px;
}
</style>
