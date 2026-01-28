<script setup lang="ts">
import { ref, onMounted, onUnmounted, computed } from 'vue'
import HudCard from '@/components/common/HudCard.vue'
import {
  getSchedulerStatus,
  getSchedulerLogs,
  enableTask,
  disableTask,
  runTask,
  startScheduler,
  stopScheduler,
  type SchedulerTask,
  type SchedulerStatus,
  type SchedulerLog,
} from '@/api/scheduler'

// State
const loading = ref(true)
const error = ref<string | null>(null)
const schedulerStatus = ref<SchedulerStatus | null>(null)
const tasks = ref<SchedulerTask[]>([])
const logs = ref<SchedulerLog[]>([])
const logsTotal = ref(0)

// Log filter state
const selectedTaskFilter = ref<string>('all')
const selectedStatusFilter = ref<string>('all')
const logsPage = ref(1)
const logsPageSize = 20

// Action state
const actionLoading = ref<Record<string, boolean>>({})
const schedulerActionLoading = ref(false)

// Auto-refresh
let refreshInterval: ReturnType<typeof setInterval> | null = null

// Computed
const filteredTaskOptions = computed(() => {
  const options = [{ value: 'all', label: 'All Tasks' }]
  tasks.value.forEach(task => {
    options.push({ value: task.id, label: task.name })
  })
  return options
})

const statusOptions = [
  { value: 'all', label: 'All Status' },
  { value: 'running', label: 'Running' },
  { value: 'success', label: 'Success' },
  { value: 'failed', label: 'Failed' },
]

// Load data
async function loadData() {
  try {
    error.value = null
    const statusResp = await getSchedulerStatus()
    schedulerStatus.value = statusResp.status
    tasks.value = statusResp.tasks
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'Failed to load scheduler status'
  } finally {
    loading.value = false
  }
}

async function loadLogs() {
  try {
    const params: Record<string, string | number> = {
      page: logsPage.value,
      page_size: logsPageSize,
    }
    if (selectedTaskFilter.value !== 'all') {
      params.task_id = selectedTaskFilter.value
    }
    if (selectedStatusFilter.value !== 'all') {
      params.status = selectedStatusFilter.value
    }
    const resp = await getSchedulerLogs(params)
    logs.value = resp.logs
    logsTotal.value = resp.total
  } catch (err) {
    console.error('Failed to load logs:', err)
  }
}

// Actions
async function handleToggleTask(task: SchedulerTask) {
  const key = `toggle-${task.id}`
  actionLoading.value[key] = true
  try {
    if (task.enabled) {
      await disableTask(task.id)
    } else {
      await enableTask(task.id)
    }
    await loadData()
  } catch (err) {
    console.error('Failed to toggle task:', err)
  } finally {
    actionLoading.value[key] = false
  }
}

async function handleRunTask(task: SchedulerTask) {
  const key = `run-${task.id}`
  actionLoading.value[key] = true
  try {
    await runTask(task.id)
    await loadData()
    await loadLogs()
  } catch (err) {
    console.error('Failed to run task:', err)
  } finally {
    actionLoading.value[key] = false
  }
}

async function handleToggleScheduler() {
  schedulerActionLoading.value = true
  try {
    if (schedulerStatus.value?.running) {
      await stopScheduler()
    } else {
      await startScheduler()
    }
    await loadData()
  } catch (err) {
    console.error('Failed to toggle scheduler:', err)
  } finally {
    schedulerActionLoading.value = false
  }
}

function handleFilterChange() {
  logsPage.value = 1
  loadLogs()
}

function handleRefreshLogs() {
  loadLogs()
}

// Helpers
function formatDateTime(isoStr?: string): string {
  if (!isoStr) return '-'
  const date = new Date(isoStr)
  return date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

function formatDuration(ms?: number): string {
  if (ms === undefined || ms === null) return '-'
  if (ms < 1000) return `${ms}ms`
  if (ms < 60000) return `${(ms / 1000).toFixed(1)}s`
  return `${(ms / 60000).toFixed(1)}m`
}

function formatUptime(seconds: number): string {
  if (seconds < 60) return `${seconds}s`
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ${seconds % 60}s`
  const hours = Math.floor(seconds / 3600)
  const mins = Math.floor((seconds % 3600) / 60)
  return `${hours}h ${mins}m`
}

function getStatusClass(status: string): string {
  switch (status) {
    case 'running': return 'status-running'
    case 'success': return 'status-success'
    case 'failed': return 'status-failed'
    case 'disabled': return 'status-disabled'
    case 'idle': return 'status-idle'
    default: return ''
  }
}

function getStatusIcon(status: string): string {
  switch (status) {
    case 'running': return 'sync'
    case 'success': return 'check_circle'
    case 'failed': return 'error'
    case 'disabled': return 'block'
    case 'idle': return 'schedule'
    default: return 'help'
  }
}

// Lifecycle
onMounted(async () => {
  await loadData()
  await loadLogs()
  // Auto-refresh every 10 seconds
  refreshInterval = setInterval(() => {
    loadData()
    loadLogs()
  }, 10000)
})

onUnmounted(() => {
  if (refreshInterval) {
    clearInterval(refreshInterval)
  }
})
</script>

<template>
  <div class="scheduler-view">
    <!-- Page Header -->
    <div class="view-header">
      <div>
        <h1>SCHEDULER</h1>
        <p class="text-muted">Manage scheduled tasks and view execution logs</p>
      </div>
      <div class="header-actions">
        <button
          class="btn-cyber"
          :class="{ 'btn-danger': schedulerStatus?.running }"
          :disabled="schedulerActionLoading"
          @click="handleToggleScheduler"
        >
          <span v-if="schedulerActionLoading" class="material-symbols-outlined spinning">sync</span>
          <span v-else class="material-symbols-outlined">
            {{ schedulerStatus?.running ? 'stop' : 'play_arrow' }}
          </span>
          {{ schedulerStatus?.running ? 'STOP SCHEDULER' : 'START SCHEDULER' }}
        </button>
      </div>
    </div>

    <!-- Loading State -->
    <div v-if="loading" class="loading-state">
      <span class="material-symbols-outlined spinning text-cyan">sync</span>
      <p class="text-muted">Loading scheduler status...</p>
    </div>

    <!-- Error State -->
    <div v-else-if="error" class="error-state">
      <span class="material-symbols-outlined text-red">error</span>
      <p>{{ error }}</p>
      <button class="btn-ghost" @click="loadData">Retry</button>
    </div>

    <template v-else>
      <!-- Status Overview -->
      <div class="status-bar">
        <div class="status-item">
          <span class="material-symbols-outlined" :class="schedulerStatus?.running ? 'text-green' : 'text-muted'">
            {{ schedulerStatus?.running ? 'radio_button_checked' : 'radio_button_unchecked' }}
          </span>
          <span class="status-label">{{ schedulerStatus?.running ? 'RUNNING' : 'STOPPED' }}</span>
        </div>
        <div class="status-item">
          <span class="material-symbols-outlined text-cyan">timer</span>
          <span class="status-label">UPTIME: {{ formatUptime(schedulerStatus?.uptime_seconds || 0) }}</span>
        </div>
        <div class="status-item">
          <span class="material-symbols-outlined text-cyan">list</span>
          <span class="status-label">TASKS: {{ schedulerStatus?.tasks_enabled }}/{{ schedulerStatus?.tasks_total }}</span>
        </div>
        <div class="status-item">
          <span class="material-symbols-outlined text-yellow">sync</span>
          <span class="status-label">RUNNING: {{ schedulerStatus?.tasks_running }}</span>
        </div>
      </div>

      <!-- Tasks Grid -->
      <HudCard class="tasks-section">
        <h3 class="section-title">
          <span class="material-symbols-outlined text-cyan">task_alt</span>
          SCHEDULED TASKS
        </h3>

        <div class="tasks-grid">
          <div
            v-for="task in tasks"
            :key="task.id"
            class="task-card"
            :class="{ disabled: !task.enabled }"
          >
            <div class="task-header">
              <div class="task-status" :class="getStatusClass(task.status)">
                <span
                  class="material-symbols-outlined"
                  :class="{ spinning: task.status === 'running' }"
                >
                  {{ getStatusIcon(task.status) }}
                </span>
              </div>
              <div class="task-info">
                <span class="task-name">{{ task.name }}</span>
                <span class="task-schedule">{{ task.schedule }}</span>
              </div>
              <div class="task-actions">
                <button
                  class="action-btn"
                  :class="{ active: task.enabled }"
                  :disabled="actionLoading[`toggle-${task.id}`]"
                  :title="task.enabled ? 'Disable' : 'Enable'"
                  @click="handleToggleTask(task)"
                >
                  <span v-if="actionLoading[`toggle-${task.id}`]" class="material-symbols-outlined spinning">sync</span>
                  <span v-else class="material-symbols-outlined">
                    {{ task.enabled ? 'toggle_on' : 'toggle_off' }}
                  </span>
                </button>
                <button
                  class="action-btn run"
                  :disabled="actionLoading[`run-${task.id}`] || task.status === 'running'"
                  title="Run Now"
                  @click="handleRunTask(task)"
                >
                  <span v-if="actionLoading[`run-${task.id}`]" class="material-symbols-outlined spinning">sync</span>
                  <span v-else class="material-symbols-outlined">play_arrow</span>
                </button>
              </div>
            </div>

            <div class="task-desc">{{ task.description }}</div>

            <div class="task-stats">
              <div class="stat-item">
                <span class="stat-label">LAST RUN</span>
                <span class="stat-value">{{ formatDateTime(task.last_run) }}</span>
              </div>
              <div class="stat-item">
                <span class="stat-label">NEXT RUN</span>
                <span class="stat-value">{{ formatDateTime(task.next_run) }}</span>
              </div>
              <div class="stat-item">
                <span class="stat-label">DURATION</span>
                <span class="stat-value">{{ formatDuration(task.last_duration_ms) }}</span>
              </div>
              <div class="stat-item">
                <span class="stat-label">RUNS</span>
                <span class="stat-value">{{ task.run_count }}</span>
              </div>
              <div class="stat-item" :class="{ 'has-errors': task.error_count > 0 }">
                <span class="stat-label">ERRORS</span>
                <span class="stat-value">{{ task.error_count }}</span>
              </div>
            </div>

            <div v-if="task.last_error" class="task-error">
              <span class="material-symbols-outlined">warning</span>
              {{ task.last_error }}
            </div>
          </div>
        </div>

        <div v-if="tasks.length === 0" class="empty-state">
          <span class="material-symbols-outlined text-muted">event_busy</span>
          <p class="text-muted">No scheduled tasks configured</p>
        </div>
      </HudCard>

      <!-- Execution Logs -->
      <HudCard class="logs-section">
        <div class="logs-header">
          <h3 class="section-title">
            <span class="material-symbols-outlined text-cyan">receipt_long</span>
            EXECUTION LOGS
          </h3>
          <div class="logs-filters">
            <select v-model="selectedTaskFilter" class="filter-select" @change="handleFilterChange">
              <option v-for="opt in filteredTaskOptions" :key="opt.value" :value="opt.value">
                {{ opt.label }}
              </option>
            </select>
            <select v-model="selectedStatusFilter" class="filter-select" @change="handleFilterChange">
              <option v-for="opt in statusOptions" :key="opt.value" :value="opt.value">
                {{ opt.label }}
              </option>
            </select>
            <button class="btn-ghost" @click="handleRefreshLogs">
              <span class="material-symbols-outlined">refresh</span>
              REFRESH
            </button>
          </div>
        </div>

        <div class="logs-table-wrapper">
          <table class="logs-table">
            <thead>
              <tr>
                <th>STATUS</th>
                <th>TASK</th>
                <th>STARTED</th>
                <th>DURATION</th>
                <th>MESSAGE</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="log in logs" :key="log.id" :class="getStatusClass(log.status)">
                <td class="col-status">
                  <span
                    class="log-status-icon material-symbols-outlined"
                    :class="[getStatusClass(log.status), { spinning: log.status === 'running' }]"
                  >
                    {{ getStatusIcon(log.status) }}
                  </span>
                </td>
                <td class="col-task">{{ log.task_name }}</td>
                <td class="col-time">{{ formatDateTime(log.started_at) }}</td>
                <td class="col-duration">{{ formatDuration(log.duration_ms) }}</td>
                <td class="col-message">
                  <span v-if="log.error" class="log-error">{{ log.error }}</span>
                  <span v-else>{{ log.message || '-' }}</span>
                </td>
              </tr>
            </tbody>
          </table>

          <div v-if="logs.length === 0" class="empty-logs">
            <span class="material-symbols-outlined text-muted">history</span>
            <p class="text-muted">No execution logs found</p>
          </div>
        </div>

        <div v-if="logsTotal > logsPageSize" class="logs-pagination">
          <span class="pagination-info">
            Showing {{ (logsPage - 1) * logsPageSize + 1 }}-{{ Math.min(logsPage * logsPageSize, logsTotal) }} of {{ logsTotal }}
          </span>
          <div class="pagination-controls">
            <button
              class="btn-ghost"
              :disabled="logsPage <= 1"
              @click="logsPage--; loadLogs()"
            >
              <span class="material-symbols-outlined">chevron_left</span>
            </button>
            <span class="page-num">{{ logsPage }}</span>
            <button
              class="btn-ghost"
              :disabled="logsPage * logsPageSize >= logsTotal"
              @click="logsPage++; loadLogs()"
            >
              <span class="material-symbols-outlined">chevron_right</span>
            </button>
          </div>
        </div>
      </HudCard>
    </template>
  </div>
</template>

<style scoped>
.scheduler-view {
  max-width: 1400px;
}

.view-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 24px;
}

.view-header h1 {
  font-size: 1.8rem;
  margin-bottom: 4px;
}

.header-actions {
  display: flex;
  gap: 12px;
}

.btn-cyber {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 20px;
  background: var(--c-primary);
  border: none;
  color: var(--bg-main);
  font-weight: 600;
  font-size: 0.85rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-cyber:hover {
  filter: brightness(1.1);
}

.btn-cyber:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-cyber.btn-danger {
  background: var(--c-alert);
}

.loading-state,
.error-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 60px;
  gap: 12px;
}

.loading-state .material-symbols-outlined,
.error-state .material-symbols-outlined {
  font-size: 48px;
}

/* Status Bar */
.status-bar {
  display: flex;
  gap: 24px;
  padding: 16px 20px;
  background: var(--bg-card);
  border: var(--border-base);
  margin-bottom: 20px;
}

.status-item {
  display: flex;
  align-items: center;
  gap: 8px;
}

.status-item .material-symbols-outlined {
  font-size: 18px;
}

.status-label {
  font-size: 0.8rem;
  font-weight: 500;
  letter-spacing: 0.05em;
}

.text-green { color: var(--c-secondary); }
.text-yellow { color: #f0c040; }
.text-red { color: var(--c-alert); }
.text-cyan { color: var(--c-primary); }
.text-muted { color: var(--c-text-muted); }

/* Section Title */
.section-title {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 0.95rem;
  margin-bottom: 20px;
  padding-bottom: 12px;
  border-bottom: var(--border-base);
}

.section-title .material-symbols-outlined {
  font-size: 20px;
}

/* Tasks Section */
.tasks-section {
  margin-bottom: 20px;
}

.tasks-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(380px, 1fr));
  gap: 16px;
}

.task-card {
  background: var(--bg-main);
  border: var(--border-base);
  padding: 16px;
  transition: all 0.2s ease;
}

.task-card:hover {
  border-color: var(--c-primary-dim);
}

.task-card.disabled {
  opacity: 0.6;
}

.task-header {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 12px;
}

.task-status {
  width: 36px;
  height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  background: rgba(255, 255, 255, 0.05);
}

.task-status .material-symbols-outlined {
  font-size: 20px;
}

.task-status.status-running { background: rgba(0, 200, 200, 0.2); color: var(--c-primary); }
.task-status.status-success { background: rgba(0, 200, 100, 0.2); color: var(--c-secondary); }
.task-status.status-failed { background: rgba(255, 100, 100, 0.2); color: var(--c-alert); }
.task-status.status-idle { background: rgba(255, 255, 255, 0.05); color: var(--c-text-muted); }
.task-status.status-disabled { background: rgba(255, 255, 255, 0.05); color: var(--c-text-muted); }

.task-info {
  flex: 1;
  min-width: 0;
}

.task-name {
  display: block;
  font-weight: 600;
  font-size: 0.95rem;
  margin-bottom: 2px;
}

.task-schedule {
  display: block;
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.task-actions {
  display: flex;
  gap: 6px;
}

.action-btn {
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s ease;
}

.action-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.action-btn.active {
  color: var(--c-primary);
}

.action-btn.run:hover {
  background: rgba(0, 200, 100, 0.1);
  color: var(--c-secondary);
  border-color: var(--c-secondary);
}

.action-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.action-btn .material-symbols-outlined {
  font-size: 18px;
}

.task-desc {
  font-size: 0.8rem;
  color: var(--c-text-muted);
  margin-bottom: 12px;
  line-height: 1.4;
}

.task-stats {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  padding-top: 12px;
  border-top: var(--border-base);
}

.stat-item {
  flex: 1;
  min-width: 70px;
}

.stat-label {
  display: block;
  font-size: 0.65rem;
  color: var(--c-text-muted);
  margin-bottom: 2px;
  letter-spacing: 0.05em;
}

.stat-value {
  font-size: 0.8rem;
  font-weight: 500;
}

.stat-item.has-errors .stat-value {
  color: var(--c-alert);
}

.task-error {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  margin-top: 12px;
  padding: 8px 10px;
  background: rgba(255, 100, 100, 0.1);
  border-left: 2px solid var(--c-alert);
  font-size: 0.75rem;
  color: var(--c-alert);
}

.task-error .material-symbols-outlined {
  font-size: 14px;
  flex-shrink: 0;
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 40px;
  gap: 8px;
}

.empty-state .material-symbols-outlined {
  font-size: 48px;
}

/* Logs Section */
.logs-section {
  margin-top: 20px;
}

.logs-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}

.logs-header .section-title {
  margin-bottom: 0;
  padding-bottom: 0;
  border-bottom: none;
}

.logs-filters {
  display: flex;
  gap: 10px;
  align-items: center;
}

.filter-select {
  padding: 6px 10px;
  background: var(--bg-main);
  border: var(--border-base);
  color: var(--c-text-main);
  font-size: 0.8rem;
  cursor: pointer;
}

.filter-select:focus {
  outline: none;
  border-color: var(--c-primary);
}

.btn-ghost {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.75rem;
  cursor: pointer;
}

.btn-ghost:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.btn-ghost:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.btn-ghost .material-symbols-outlined {
  font-size: 16px;
}

/* Logs Table */
.logs-table-wrapper {
  overflow-x: auto;
}

.logs-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.8rem;
}

.logs-table th {
  text-align: left;
  padding: 10px 12px;
  background: var(--bg-main);
  font-size: 0.7rem;
  color: var(--c-text-muted);
  letter-spacing: 0.05em;
  border-bottom: var(--border-base);
}

.logs-table td {
  padding: 10px 12px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.03);
}

.logs-table tr:hover td {
  background: rgba(255, 255, 255, 0.02);
}

.col-status {
  width: 60px;
  text-align: center;
}

.log-status-icon {
  font-size: 18px;
}

.log-status-icon.status-running { color: var(--c-primary); }
.log-status-icon.status-success { color: var(--c-secondary); }
.log-status-icon.status-failed { color: var(--c-alert); }

.col-task {
  font-weight: 500;
}

.col-time {
  color: var(--c-text-muted);
  white-space: nowrap;
}

.col-duration {
  white-space: nowrap;
}

.col-message {
  max-width: 300px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.log-error {
  color: var(--c-alert);
}

.empty-logs {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 40px;
  gap: 8px;
}

.empty-logs .material-symbols-outlined {
  font-size: 40px;
}

/* Pagination */
.logs-pagination {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 16px;
  padding-top: 16px;
  border-top: var(--border-base);
}

.pagination-info {
  font-size: 0.8rem;
  color: var(--c-text-muted);
}

.pagination-controls {
  display: flex;
  align-items: center;
  gap: 8px;
}

.page-num {
  font-size: 0.85rem;
  font-weight: 500;
  min-width: 24px;
  text-align: center;
}

/* Animations */
.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
</template>
