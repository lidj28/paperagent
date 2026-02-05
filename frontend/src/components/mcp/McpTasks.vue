<script setup lang="ts">
/**
 * MCP Tasks Panel Component
 * View and manage running tool call tasks
 */
import { ref, onMounted, onUnmounted, computed } from 'vue'
import { useToast } from '@/composables/useToast'
import * as mcpApi from '@/api/mcp'
import type { MCPTask } from '@/api/mcp'

const toast = useToast()

// State
const loading = ref(true)
const tasks = ref<MCPTask[]>([])
const selectedStatus = ref<string>('all')
const showCancelAllConfirm = ref(false)

// Auto-refresh
let refreshTimer: ReturnType<typeof setInterval> | null = null

// Status options
const statusOptions = [
  { value: 'all', label: '全部' },
  { value: 'pending', label: '等待中', icon: 'hourglass_empty', color: 'gray' },
  { value: 'running', label: '执行中', icon: 'play_circle', color: 'blue' },
  { value: 'completed', label: '已完成', icon: 'check_circle', color: 'green' },
  { value: 'failed', label: '失败', icon: 'error', color: 'red' },
  { value: 'cancelled', label: '已取消', icon: 'cancel', color: 'yellow' },
]

// Computed
const filteredTasks = computed(() => {
  if (selectedStatus.value === 'all') {
    return tasks.value
  }
  return tasks.value.filter(t => t.status === selectedStatus.value)
})

const activeCount = computed(() => {
  return tasks.value.filter(t => t.status === 'running' || t.status === 'pending').length
})

const hasActiveTasks = computed(() => activeCount.value > 0)

// Load tasks
async function loadTasks() {
  loading.value = true
  try {
    const result = await mcpApi.listTasks({ limit: 100 })
    tasks.value = result.tasks
  } catch (e) {
    console.error('Failed to load tasks:', e)
    toast.error('加载任务列表失败')
  } finally {
    loading.value = false
  }
}

// Cancel task
async function handleCancel(taskId: string) {
  const reason = prompt('请输入取消原因（可选）：')
  try {
    await mcpApi.cancelTask(taskId, reason || undefined)
    toast.success('任务已取消')
    await loadTasks()
  } catch (e) {
    console.error('Failed to cancel task:', e)
    toast.error('取消任务失败')
  }
}

// Cancel all tasks
async function handleCancelAll() {
  try {
    const result = await mcpApi.cancelAllTasks('Batch cancel from UI')
    toast.success(`已取消 ${result.cancelled_count} 个任务`)
    showCancelAllConfirm.value = false
    await loadTasks()
  } catch (e) {
    console.error('Failed to cancel all tasks:', e)
    toast.error('批量取消失败')
  }
}

// Format timestamp
function formatTime(timestamp: number | null): string {
  if (!timestamp) return '-'
  const date = new Date(timestamp * 1000)
  return date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

// Calculate duration
function getDuration(task: MCPTask): string {
  if (!task.started_at) return '-'

  const endTime = task.finished_at || Date.now() / 1000
  const durationMs = (endTime - task.started_at) * 1000

  if (durationMs < 1000) return `${Math.round(durationMs)}ms`
  if (durationMs < 60000) return `${(durationMs / 1000).toFixed(1)}s`
  return `${(durationMs / 60000).toFixed(1)}m`
}

// Get status info
function getStatusInfo(status: string) {
  return statusOptions.find(o => o.value === status) || { label: status, icon: 'help', color: 'gray' }
}

// Check if task can be cancelled
function canCancel(task: MCPTask): boolean {
  return task.status === 'pending' || task.status === 'running'
}

// Lifecycle
onMounted(() => {
  loadTasks()
  // Auto-refresh every 3 seconds
  refreshTimer = setInterval(loadTasks, 3000)
})

onUnmounted(() => {
  if (refreshTimer) {
    clearInterval(refreshTimer)
  }
})
</script>

<template>
  <div class="mcp-tasks">
    <div class="tasks-header">
      <div class="header-info">
        <h3>任务管理</h3>
        <span v-if="activeCount > 0" class="active-badge">
          {{ activeCount }} 执行中
        </span>
      </div>
      <p class="header-desc">查看和管理工具调用任务</p>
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
          <span v-if="opt.icon" class="material-symbols-outlined" :class="opt.color">
            {{ opt.icon }}
          </span>
          {{ opt.label }}
        </button>
      </div>
      <div class="header-actions">
        <button
          v-if="hasActiveTasks"
          class="btn-danger"
          @click="showCancelAllConfirm = true"
        >
          <span class="material-symbols-outlined">cancel</span>
          取消全部
        </button>
        <button class="btn-ghost" @click="loadTasks" :disabled="loading">
          <span class="material-symbols-outlined" :class="{ spinning: loading }">refresh</span>
        </button>
      </div>
    </div>

    <!-- Loading -->
    <div v-if="loading && tasks.length === 0" class="loading-state">
      <span class="material-symbols-outlined spinning">sync</span>
      <p>加载中...</p>
    </div>

    <!-- Empty State -->
    <div v-else-if="filteredTasks.length === 0" class="empty-state">
      <span class="material-symbols-outlined">task</span>
      <p>没有任务记录</p>
    </div>

    <!-- Tasks List -->
    <div v-else class="tasks-list">
      <div
        v-for="task in filteredTasks"
        :key="task.id"
        class="task-item"
        :class="task.status"
      >
        <div class="task-header">
          <div class="tool-info">
            <span class="tool-name">{{ task.tool_name }}</span>
            <span class="server-badge">{{ task.server_name }}</span>
          </div>
          <div class="status-badge" :class="getStatusInfo(task.status).color">
            <span class="material-symbols-outlined">{{ getStatusInfo(task.status).icon }}</span>
            {{ getStatusInfo(task.status).label }}
          </div>
        </div>

        <div class="task-body">
          <div class="task-meta">
            <div class="meta-row">
              <span class="meta-label">任务 ID:</span>
              <span class="meta-value mono">{{ task.id.substring(0, 8) }}...</span>
            </div>
            <div class="meta-row">
              <span class="meta-label">创建时间:</span>
              <span class="meta-value">{{ formatTime(task.created_at) }}</span>
            </div>
            <div v-if="task.started_at" class="meta-row">
              <span class="meta-label">开始时间:</span>
              <span class="meta-value">{{ formatTime(task.started_at) }}</span>
            </div>
            <div class="meta-row">
              <span class="meta-label">耗时:</span>
              <span class="meta-value">{{ getDuration(task) }}</span>
            </div>
          </div>

          <div v-if="task.error" class="error-info">
            <span class="material-symbols-outlined">error</span>
            <span class="error-text">{{ task.error }}</span>
          </div>

          <div v-if="task.cancel_reason" class="cancel-info">
            <span class="material-symbols-outlined">info</span>
            <span class="cancel-text">取消原因: {{ task.cancel_reason }}</span>
          </div>
        </div>

        <div class="task-footer">
          <div class="progress-indicator" v-if="task.status === 'running'">
            <div class="progress-bar"></div>
          </div>
          <button
            v-if="canCancel(task)"
            class="btn-cancel"
            @click="handleCancel(task.id)"
          >
            <span class="material-symbols-outlined">stop</span>
            取消
          </button>
        </div>
      </div>
    </div>

    <!-- Cancel All Confirm Dialog -->
    <div v-if="showCancelAllConfirm" class="confirm-overlay" @click.self="showCancelAllConfirm = false">
      <div class="confirm-dialog">
        <h4>确认取消全部任务</h4>
        <p>这将取消所有正在执行和等待中的任务，确定继续吗？</p>
        <div class="confirm-actions">
          <button class="btn-ghost" @click="showCancelAllConfirm = false">取消</button>
          <button class="btn-danger" @click="handleCancelAll">确定取消全部</button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.mcp-tasks {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.tasks-header {
  margin-bottom: 20px;
}

.header-info {
  display: flex;
  align-items: center;
  gap: 12px;
}

.tasks-header h3 {
  margin: 0;
  font-size: 1.1rem;
  color: var(--c-text-main);
}

.active-badge {
  font-size: 0.75rem;
  padding: 2px 10px;
  background: rgba(59, 130, 246, 0.2);
  color: rgb(59, 130, 246);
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
  flex-wrap: wrap;
  gap: 12px;
}

.status-tabs {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
}

.status-tab {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 12px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  font-size: 0.75rem;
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
  font-size: 14px;
}

.status-tab .blue { color: rgb(59, 130, 246); }
.status-tab .green { color: rgb(34, 197, 94); }
.status-tab .yellow { color: rgb(234, 179, 8); }
.status-tab .red { color: rgb(239, 68, 68); }
.status-tab .gray { color: var(--c-text-muted); }

.header-actions {
  display: flex;
  gap: 8px;
}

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

.btn-danger {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 14px;
  background: rgba(239, 68, 68, 0.15);
  border: 1px solid rgb(239, 68, 68);
  border-radius: 6px;
  color: rgb(239, 68, 68);
  font-size: 0.85rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-danger:hover {
  background: rgb(239, 68, 68);
  color: white;
}

.btn-danger .material-symbols-outlined {
  font-size: 16px;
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

/* Tasks List */
.tasks-list {
  flex: 1;
  overflow-y: auto;
}

.task-item {
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  margin-bottom: 10px;
  overflow: hidden;
}

.task-item.running {
  border-left: 3px solid rgb(59, 130, 246);
}

.task-item.pending {
  border-left: 3px solid var(--c-text-muted);
}

.task-item.completed {
  border-left: 3px solid rgb(34, 197, 94);
}

.task-item.failed {
  border-left: 3px solid rgb(239, 68, 68);
}

.task-item.cancelled {
  border-left: 3px solid rgb(234, 179, 8);
  opacity: 0.8;
}

.task-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 14px;
  border-bottom: 1px solid var(--c-border);
}

.tool-info {
  display: flex;
  align-items: center;
  gap: 8px;
}

.tool-name {
  font-weight: 600;
  font-size: 0.9rem;
  color: var(--c-text-main);
}

.server-badge {
  font-size: 0.65rem;
  padding: 2px 6px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-radius: 4px;
}

.status-badge {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 0.75rem;
  padding: 3px 8px;
  border-radius: 4px;
}

.status-badge .material-symbols-outlined {
  font-size: 14px;
}

.status-badge.blue {
  background: rgba(59, 130, 246, 0.15);
  color: rgb(59, 130, 246);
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

.task-body {
  padding: 12px 14px;
}

.task-meta {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 8px;
}

.meta-row {
  display: flex;
  gap: 8px;
  font-size: 0.8rem;
}

.meta-label {
  color: var(--c-text-muted);
}

.meta-value {
  color: var(--c-text-main);
}

.meta-value.mono {
  font-family: monospace;
}

.error-info,
.cancel-info {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  margin-top: 10px;
  padding: 8px;
  border-radius: 6px;
  font-size: 0.8rem;
}

.error-info {
  background: rgba(239, 68, 68, 0.1);
  color: rgb(239, 68, 68);
}

.cancel-info {
  background: rgba(234, 179, 8, 0.1);
  color: rgb(234, 179, 8);
}

.error-info .material-symbols-outlined,
.cancel-info .material-symbols-outlined {
  font-size: 16px;
  flex-shrink: 0;
}

.task-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 14px;
  background: rgba(0, 0, 0, 0.1);
}

.progress-indicator {
  flex: 1;
  height: 3px;
  background: rgba(59, 130, 246, 0.2);
  border-radius: 2px;
  overflow: hidden;
  margin-right: 12px;
}

.progress-bar {
  height: 100%;
  width: 30%;
  background: rgb(59, 130, 246);
  border-radius: 2px;
  animation: progress 1.5s ease-in-out infinite;
}

@keyframes progress {
  0% { transform: translateX(-100%); }
  100% { transform: translateX(400%); }
}

.btn-cancel {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 4px;
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-cancel:hover {
  background: rgba(239, 68, 68, 0.15);
  border-color: rgb(239, 68, 68);
  color: rgb(239, 68, 68);
}

.btn-cancel .material-symbols-outlined {
  font-size: 14px;
}

/* Confirm Dialog */
.confirm-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.6);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

.confirm-dialog {
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  padding: 24px;
  max-width: 400px;
  width: 90%;
}

.confirm-dialog h4 {
  margin: 0 0 12px 0;
  font-size: 1.1rem;
  color: var(--c-text-main);
}

.confirm-dialog p {
  margin: 0 0 20px 0;
  font-size: 0.9rem;
  color: var(--c-text-muted);
}

.confirm-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
}

.confirm-actions .btn-ghost {
  padding: 8px 16px;
}
</style>
