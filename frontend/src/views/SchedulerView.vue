<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import HudCard from '@/components/common/HudCard.vue'
import api from '@/api/client'

interface ScheduledTask {
  id: string
  name: string
  description: string
  cron_expression: string
  enabled: boolean
  last_run?: string
  next_run?: string
  run_count: number
}

interface ExecutionLog {
  task_id: string
  started_at: string
  finished_at?: string
  status: 'success' | 'failed' | 'running'
  message?: string
}

const loading = ref(true)
const error = ref<string | null>(null)
const tasks = ref<ScheduledTask[]>([])
const logs = ref<ExecutionLog[]>([])
const schedulerRunning = ref(false)
const runningTask = ref<string | null>(null)

let refreshInterval: number | null = null

onMounted(async () => {
  await loadData()
  // Auto-refresh every 30 seconds
  refreshInterval = window.setInterval(loadData, 30000)
})

onUnmounted(() => {
  if (refreshInterval) {
    clearInterval(refreshInterval)
  }
})

async function loadData() {
  try {
    loading.value = true
    error.value = null

    const [statusRes, tasksRes, logsRes] = await Promise.all([
      api.get('/scheduler/status'),
      api.get('/scheduler/tasks'),
      api.get('/scheduler/logs', { params: { limit: 20 } }),
    ])

    schedulerRunning.value = statusRes.data.running ?? false
    tasks.value = tasksRes.data.tasks ?? []
    logs.value = logsRes.data.logs ?? []
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Failed to load scheduler data'
    console.error('Scheduler load error:', e)
  } finally {
    loading.value = false
  }
}

async function runTask(taskId: string) {
  try {
    runningTask.value = taskId
    await api.post(`/scheduler/tasks/${taskId}/run`)
    await loadData()
  } catch (e) {
    console.error('Run task error:', e)
  } finally {
    runningTask.value = null
  }
}

async function toggleTask(task: ScheduledTask) {
  try {
    const action = task.enabled ? 'disable' : 'enable'
    await api.post(`/scheduler/tasks/${task.id}/${action}`)
    await loadData()
  } catch (e) {
    console.error('Toggle task error:', e)
  }
}

function formatTime(dateStr?: string): string {
  if (!dateStr) return '-'
  const date = new Date(dateStr)
  return date.toLocaleString()
}

function getStatusColor(status: string): string {
  switch (status) {
    case 'success': return 'text-green'
    case 'failed': return 'text-red'
    case 'running': return 'text-cyan'
    default: return 'text-muted'
  }
}

function getStatusIcon(status: string): string {
  switch (status) {
    case 'success': return 'check_circle'
    case 'failed': return 'error'
    case 'running': return 'sync'
    default: return 'help'
  }
}
</script>

<template>
  <div class="scheduler-view">
    <!-- Page Header -->
    <div class="view-header">
      <div>
        <h1>SCHEDULER</h1>
        <p class="text-muted">Manage scheduled tasks and automation</p>
      </div>
      <div class="header-actions">
        <span :class="schedulerRunning ? 'status-running' : 'status-stopped'">
          <span class="material-symbols-outlined">{{ schedulerRunning ? 'play_circle' : 'stop_circle' }}</span>
          {{ schedulerRunning ? 'Running' : 'Stopped' }}
        </span>
        <button class="btn-cyber" @click="loadData">
          <span class="material-symbols-outlined" :class="{ spinning: loading }">refresh</span>
          REFRESH
        </button>
      </div>
    </div>

    <!-- Loading State -->
    <div v-if="loading && tasks.length === 0" class="loading-state">
      <span class="material-symbols-outlined spinning text-cyan">sync</span>
      <p class="text-muted">Loading scheduler...</p>
    </div>

    <!-- Error State -->
    <HudCard v-else-if="error" class="error-card">
      <div style="text-align: center; padding: 40px;">
        <span class="material-symbols-outlined text-red" style="font-size: 48px;">error</span>
        <p style="margin-top: 16px;">{{ error }}</p>
        <p class="text-muted">Make sure the backend is running</p>
      </div>
    </HudCard>

    <!-- Content -->
    <template v-else>
      <!-- Tasks Grid -->
      <div class="section">
        <h2 class="section-title">
          <span class="material-symbols-outlined text-cyan">event</span>
          SCHEDULED TASKS
        </h2>

        <div class="tasks-grid">
          <HudCard v-for="task in tasks" :key="task.id" class="task-card">
            <div class="task-header">
              <div class="task-info">
                <h3 class="task-name">{{ task.name }}</h3>
                <p class="task-desc">{{ task.description }}</p>
              </div>
              <button
                class="toggle-btn"
                :class="{ active: task.enabled }"
                @click="toggleTask(task)"
              >
                {{ task.enabled ? 'ON' : 'OFF' }}
              </button>
            </div>

            <div class="task-meta">
              <div class="meta-row">
                <span class="meta-label">Schedule:</span>
                <code class="meta-value">{{ task.cron_expression }}</code>
              </div>
              <div class="meta-row">
                <span class="meta-label">Last Run:</span>
                <span class="meta-value">{{ formatTime(task.last_run) }}</span>
              </div>
              <div class="meta-row">
                <span class="meta-label">Next Run:</span>
                <span class="meta-value">{{ formatTime(task.next_run) }}</span>
              </div>
              <div class="meta-row">
                <span class="meta-label">Total Runs:</span>
                <span class="meta-value">{{ task.run_count }}</span>
              </div>
            </div>

            <div class="task-actions">
              <button
                class="btn-ghost"
                :disabled="runningTask === task.id"
                @click="runTask(task.id)"
              >
                <span v-if="runningTask === task.id" class="material-symbols-outlined spinning">sync</span>
                <span v-else class="material-symbols-outlined">play_arrow</span>
                RUN NOW
              </button>
            </div>
          </HudCard>

          <HudCard v-if="tasks.length === 0" class="empty-card">
            <div style="text-align: center; padding: 40px;">
              <span class="material-symbols-outlined text-muted" style="font-size: 48px;">event_busy</span>
              <p class="text-muted" style="margin-top: 16px;">No scheduled tasks configured</p>
            </div>
          </HudCard>
        </div>
      </div>

      <!-- Recent Logs -->
      <div class="section">
        <h2 class="section-title">
          <span class="material-symbols-outlined text-cyan">history</span>
          RECENT EXECUTIONS
        </h2>

        <HudCard>
          <div v-if="logs.length === 0" class="empty-logs">
            <span class="material-symbols-outlined text-muted">schedule</span>
            <p class="text-muted">No execution logs yet</p>
          </div>

          <div v-else class="logs-list">
            <div v-for="log in logs" :key="`${log.task_id}-${log.started_at}`" class="log-item">
              <span class="material-symbols-outlined" :class="[getStatusColor(log.status), { spinning: log.status === 'running' }]">
                {{ getStatusIcon(log.status) }}
              </span>
              <div class="log-info">
                <span class="log-task">{{ log.task_id }}</span>
                <span class="log-time">{{ formatTime(log.started_at) }}</span>
              </div>
              <span v-if="log.message" class="log-message">{{ log.message }}</span>
            </div>
          </div>
        </HudCard>
      </div>
    </template>
  </div>
</template>

<style scoped>
.scheduler-view {
  max-width: 1200px;
}

.view-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 30px;
}

.view-header h1 {
  font-size: 1.8rem;
  margin-bottom: 4px;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 16px;
}

.status-running,
.status-stopped {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.85rem;
}

.status-running {
  color: var(--c-secondary);
}

.status-stopped {
  color: var(--c-text-muted);
}

.status-running .material-symbols-outlined,
.status-stopped .material-symbols-outlined {
  font-size: 18px;
}

.loading-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 60px;
}

.loading-state .material-symbols-outlined {
  font-size: 48px;
}

.section {
  margin-bottom: 40px;
}

.section-title {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 1rem;
  margin-bottom: 20px;
}

.section-title .material-symbols-outlined {
  font-size: 20px;
}

/* Tasks Grid */
.tasks-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(350px, 1fr));
  gap: 20px;
}

.task-card {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.task-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}

.task-name {
  font-size: 1rem;
  margin: 0;
}

.task-desc {
  font-size: 0.8rem;
  color: var(--c-text-muted);
  margin: 4px 0 0;
}

.toggle-btn {
  padding: 4px 12px;
  font-size: 0.7rem;
  background: transparent;
  border: 1px solid var(--c-primary);
  color: var(--c-primary);
  cursor: pointer;
  flex-shrink: 0;
}

.toggle-btn.active {
  background: var(--c-primary);
  color: var(--bg-main);
}

.task-meta {
  font-size: 0.8rem;
}

.meta-row {
  display: flex;
  justify-content: space-between;
  padding: 6px 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.05);
}

.meta-row:last-child {
  border-bottom: none;
}

.meta-label {
  color: var(--c-text-muted);
}

.meta-value {
  color: var(--c-text-main);
}

.meta-value code {
  background: var(--bg-main);
  padding: 2px 6px;
  font-family: monospace;
  font-size: 0.75rem;
}

.task-actions {
  margin-top: auto;
}

.btn-ghost {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 12px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.75rem;
  cursor: pointer;
  width: 100%;
  justify-content: center;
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

.btn-ghost .material-symbols-outlined {
  font-size: 16px;
}

/* Logs */
.empty-logs {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 40px;
  gap: 12px;
}

.empty-logs .material-symbols-outlined {
  font-size: 32px;
}

.logs-list {
  display: flex;
  flex-direction: column;
}

.log-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.05);
}

.log-item:last-child {
  border-bottom: none;
}

.log-item .material-symbols-outlined {
  font-size: 20px;
}

.log-info {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.log-task {
  font-size: 0.85rem;
  font-weight: 500;
}

.log-time {
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.log-message {
  font-size: 0.8rem;
  color: var(--c-text-muted);
  max-width: 300px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.text-green {
  color: var(--c-secondary);
}

.text-red {
  color: var(--c-alert);
}

.text-cyan {
  color: var(--c-primary);
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
