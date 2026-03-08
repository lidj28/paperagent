<script setup lang="ts">
import { ref, onMounted, onUnmounted, computed } from 'vue'
import {
  getSchedulerStatus, getSchedulerLogs,
  enableTask, disableTask, runTask,
  startScheduler, stopScheduler,
  type SchedulerTask, type SchedulerStatus, type SchedulerLog,
} from '@/api/scheduler'
import {
  getSubscriptions, createSubscription, updateSubscription,
  deleteSubscription, crawlSubscription,
  getSources, getSourcesHealth,
  type Subscription, type SourceInfo, type SourceHealth,
} from '@/api/subscriptions'
import { getAgentProfiles, type AgentProfile } from '@/api/agentProfiles'

const loading = ref(true)
const error = ref<string | null>(null)
const schedulerStatus = ref<SchedulerStatus | null>(null)
const tasks = ref<SchedulerTask[]>([])
const logs = ref<SchedulerLog[]>([])
const logsTotal = ref(0)
const subscriptions = ref<Subscription[]>([])
const profiles = ref<AgentProfile[]>([])

const selectedTaskFilter = ref<string>('all')
const selectedStatusFilter = ref<string>('all')
const logsPage = ref(1)
const logsPageSize = 20

const actionLoading = ref<Record<string, boolean>>({})
const schedulerActionLoading = ref(false)

// Subscription edit
const showSubForm = ref(false)
const editingSub = ref<Subscription | null>(null)
const subForm = ref({
  name: '', description: '', keywords: '',
  sources: [] as string[], arxivCategories: '',
  crawlFrequency: 'daily', maxResultsPerSource: 20, enabled: true,
})
const subFormLoading = ref(false)

const availableSources = ref<{ value: string; label: string; available: boolean }[]>([])
const sourceHealth = ref<SourceHealth[]>([])
const sourceHealthLoading = ref(false)

let refreshInterval: ReturnType<typeof setInterval> | null = null

const filteredTaskOptions = computed(() => {
  const options = [{ value: 'all', label: 'All Tasks' }]
  tasks.value.forEach(task => { options.push({ value: task.id, label: task.name }) })
  return options
})

const statusOptions = [
  { value: 'all', label: 'All Status' },
  { value: 'running', label: 'Running' },
  { value: 'success', label: 'Success' },
  { value: 'failed', label: 'Failed' },
]

async function loadData() {
  try {
    error.value = null
    const [statusResp, subsResp, profilesResp, sourcesResp] = await Promise.all([
      getSchedulerStatus(),
      getSubscriptions(),
      getAgentProfiles().catch(() => []),
      getSources().catch(() => ({ sources: [], defaultSources: [] })),
    ])
    schedulerStatus.value = statusResp.status
    tasks.value = statusResp.tasks
    subscriptions.value = subsResp.subscriptions
    profiles.value = profilesResp
    // Update available sources from API
    if (sourcesResp.sources.length > 0) {
      availableSources.value = sourcesResp.sources.map((s: SourceInfo) => ({
        value: s.name,
        label: s.displayName,
        available: s.isAvailable,
      }))
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'Failed to load scheduler status'
  } finally {
    loading.value = false
  }
}

async function loadLogs() {
  try {
    const params: Record<string, string | number> = { page: logsPage.value, page_size: logsPageSize }
    if (selectedTaskFilter.value !== 'all') params.task_id = selectedTaskFilter.value
    if (selectedStatusFilter.value !== 'all') params.status = selectedStatusFilter.value
    const resp = await getSchedulerLogs(params)
    logs.value = resp.logs.map(log => ({
      ...log,
      status: (log.status as string) === 'completed' ? 'success' : log.status,
    } as SchedulerLog))
    logsTotal.value = resp.total
  } catch (err) { console.error('Failed to load logs:', err) }
}

async function handleToggleScheduler() {
  schedulerActionLoading.value = true
  try {
    if (schedulerStatus.value?.running) await stopScheduler()
    else await startScheduler()
    await loadData()
  } catch (err) { console.error('Failed to toggle scheduler:', err) }
  finally { schedulerActionLoading.value = false }
}

async function handleToggleTask(task: SchedulerTask) {
  const key = `toggle-${task.id}`
  actionLoading.value[key] = true
  try {
    if (task.enabled) await disableTask(task.id)
    else await enableTask(task.id)
    await loadData()
  } catch (err) { console.error('Failed to toggle task:', err) }
  finally { actionLoading.value[key] = false }
}

async function handleRunTask(task: SchedulerTask) {
  const key = `run-${task.id}`
  actionLoading.value[key] = true
  try { await runTask(task.id); await loadData(); await loadLogs() }
  catch (err) { console.error('Failed to run task:', err) }
  finally { actionLoading.value[key] = false }
}

// Subscriptions
function openNewSubForm() {
  editingSub.value = null
  subForm.value = { name: '', description: '', keywords: '', sources: ['arxiv'], arxivCategories: '', crawlFrequency: 'daily', maxResultsPerSource: 20, enabled: true }
  showSubForm.value = true
}

function openEditSubForm(sub: Subscription) {
  editingSub.value = sub
  subForm.value = {
    name: sub.name, description: sub.description,
    keywords: sub.keywords.join(', '), sources: [...sub.sources],
    arxivCategories: sub.arxivCategories.join(', '),
    crawlFrequency: sub.crawlFrequency, maxResultsPerSource: sub.maxResultsPerSource, enabled: sub.enabled,
  }
  showSubForm.value = true
}

async function submitSubForm() {
  if (!subForm.value.name.trim()) return
  subFormLoading.value = true
  try {
    const data = {
      name: subForm.value.name.trim(), description: subForm.value.description.trim(),
      keywords: subForm.value.keywords.split(',').map(k => k.trim()).filter(Boolean),
      sources: subForm.value.sources,
      arxivCategories: subForm.value.arxivCategories.split(',').map(c => c.trim()).filter(Boolean),
      crawlFrequency: subForm.value.crawlFrequency,
      maxResultsPerSource: subForm.value.maxResultsPerSource, enabled: subForm.value.enabled,
    }
    if (editingSub.value) await updateSubscription(editingSub.value.id, data)
    else await createSubscription(data)
    showSubForm.value = false; editingSub.value = null
    await loadData()
  } catch (err) { console.error('Failed to save subscription:', err) }
  finally { subFormLoading.value = false }
}

async function handleDeleteSub(sub: Subscription) {
  if (!confirm(`确定删除订阅 "${sub.name}"？`)) return
  const key = `del-sub-${sub.id}`
  actionLoading.value[key] = true
  try { await deleteSubscription(sub.id); await loadData() }
  catch (err) { console.error('Failed to delete subscription:', err) }
  finally { actionLoading.value[key] = false }
}

async function handleCrawlSub(sub: Subscription) {
  const key = `crawl-${sub.id}`
  actionLoading.value[key] = true
  try { await crawlSubscription(sub.id); await loadData(); await loadLogs() }
  catch (err) { console.error('Failed to crawl subscription:', err) }
  finally { actionLoading.value[key] = false }
}

function toggleSubSource(source: string) {
  const idx = subForm.value.sources.indexOf(source)
  if (idx >= 0) subForm.value.sources.splice(idx, 1)
  else subForm.value.sources.push(source)
}

function handleFilterChange() { logsPage.value = 1; loadLogs() }

function getProfileName(profileId?: string) {
  if (!profileId) return '-'
  return profiles.value.find(p => p.id === profileId)?.name || profileId
}

// Formatters
function formatDateTime(isoStr?: string): string {
  if (!isoStr) return '-'
  return new Date(isoStr).toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' })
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
  return `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m`
}
function getStatusClass(status: string): string {
  const map: Record<string, string> = { running: 'status-running', success: 'status-success', completed: 'status-success', failed: 'status-failed', disabled: 'status-disabled', idle: 'status-idle' }
  return map[status] || ''
}
function getStatusIcon(status: string): string {
  const map: Record<string, string> = { running: 'sync', success: 'check_circle', completed: 'check_circle', failed: 'error', disabled: 'block', idle: 'schedule' }
  return map[status] || 'help'
}
function getFrequencyLabel(freq: string): string {
  const map: Record<string, string> = { hourly: '每小时', daily: '每天', weekly: '每周', manual: '手动' }
  return map[freq] || freq
}

async function loadSourceHealth() {
  sourceHealthLoading.value = true
  try {
    const resp = await getSourcesHealth()
    sourceHealth.value = resp.sources
  } catch (err) { console.error('Failed to load source health:', err) }
  finally { sourceHealthLoading.value = false }
}

function getCircuitIcon(state: string): string {
  if (state === 'closed') return 'check_circle'
  if (state === 'open') return 'error'
  return 'pending'  // half_open
}
function getCircuitClass(state: string): string {
  if (state === 'closed') return 'circuit-closed'
  if (state === 'open') return 'circuit-open'
  return 'circuit-half-open'
}
function getCircuitLabel(state: string): string {
  if (state === 'closed') return 'OK'
  if (state === 'open') return 'OPEN'
  return 'RECOVERING'
}

onMounted(async () => { await loadData(); await loadLogs(); await loadSourceHealth(); refreshInterval = setInterval(() => { if (!document.hidden) { loadData(); loadLogs() } }, 30000) })
onUnmounted(() => { if (refreshInterval) clearInterval(refreshInterval) })
</script>

<template>
  <div class="scheduler-panel">
    <div class="view-header">
      <div>
        <h1>SCHEDULER</h1>
        <p class="text-muted">管理订阅、调度任务与执行日志</p>
      </div>
      <div class="header-actions">
        <button class="btn-cyber" :class="{ 'btn-danger': schedulerStatus?.running }" :disabled="schedulerActionLoading" @click="handleToggleScheduler">
          <span v-if="schedulerActionLoading" class="material-symbols-outlined spinning">sync</span>
          <span v-else class="material-symbols-outlined">{{ schedulerStatus?.running ? 'stop' : 'play_arrow' }}</span>
          {{ schedulerStatus?.running ? 'STOP' : 'START' }}
        </button>
      </div>
    </div>

    <div v-if="loading" class="loading-state">
      <span class="material-symbols-outlined spinning text-cyan">sync</span>
      <p class="text-muted">Loading...</p>
    </div>

    <div v-else-if="error" class="error-state">
      <span class="material-symbols-outlined text-red">error</span>
      <p>{{ error }}</p>
      <button class="btn-ghost" @click="loadData">Retry</button>
    </div>

    <template v-else>
      <!-- Status Bar -->
      <div class="stats-bar-v">
        <div class="stat">
          <span class="stat-value" :class="schedulerStatus?.running ? 'text-green' : 'text-red'">{{ schedulerStatus?.running ? 'ON' : 'OFF' }}</span>
          <span class="stat-label">STATUS</span>
        </div>
        <div class="stat">
          <span class="stat-value text-cyan">{{ formatUptime(schedulerStatus?.uptime_seconds || 0) }}</span>
          <span class="stat-label">UPTIME</span>
        </div>
        <div class="stat">
          <span class="stat-value text-cyan">{{ schedulerStatus?.tasks_enabled }}/{{ schedulerStatus?.tasks_total }}</span>
          <span class="stat-label">TASKS</span>
        </div>
        <div class="stat">
          <span class="stat-value text-cyan">{{ subscriptions.length }}</span>
          <span class="stat-label">SUBSCRIPTIONS</span>
        </div>
      </div>

      <!-- Source Health -->
      <div class="section-card rounded-card">
        <div class="section-header">
          <h3 class="section-title"><span class="material-symbols-outlined text-cyan">monitor_heart</span> SOURCE HEALTH</h3>
          <button class="btn-ghost" :disabled="sourceHealthLoading" @click="loadSourceHealth">
            <span v-if="sourceHealthLoading" class="material-symbols-outlined spinning">sync</span>
            <span v-else class="material-symbols-outlined">refresh</span>
          </button>
        </div>
        <div v-if="sourceHealth.length > 0" class="health-grid">
          <div v-for="src in sourceHealth" :key="src.source" class="health-card" :class="[getCircuitClass(src.circuit_state), { unavailable: !src.is_available }]">
            <div class="health-header">
              <span class="health-name">{{ src.display_name }}</span>
              <span class="health-circuit" :class="getCircuitClass(src.circuit_state)">
                <span class="material-symbols-outlined">{{ getCircuitIcon(src.circuit_state) }}</span>
                {{ getCircuitLabel(src.circuit_state) }}
              </span>
            </div>
            <div class="health-stats">
              <span class="health-stat"><span class="label">Requests</span><span class="val">{{ src.request_count }}</span></span>
              <span class="health-stat"><span class="label">Errors</span><span class="val" :class="{ 'text-red': src.error_count > 0 }">{{ src.error_count }}</span></span>
              <span class="health-stat"><span class="label">Error Rate</span><span class="val" :class="{ 'text-red': src.error_rate > 0.3 }">{{ (src.error_rate * 100).toFixed(1) }}%</span></span>
              <span class="health-stat"><span class="label">Failures</span><span class="val" :class="{ 'text-red': src.consecutive_failures > 0 }">{{ src.consecutive_failures }}</span></span>
            </div>
          </div>
        </div>
        <div v-else class="empty-state"><span class="material-symbols-outlined text-muted">monitor_heart</span><p class="text-muted">暂无健康数据，点击刷新获取</p></div>
      </div>

      <!-- SUBSCRIPTIONS -->
      <div class="section-card rounded-card">
        <div class="section-header">
          <h3 class="section-title"><span class="material-symbols-outlined text-cyan">rss_feed</span> 订阅管理</h3>
          <button class="btn-ghost" @click="openNewSubForm"><span class="material-symbols-outlined">add</span> 新建订阅</button>
        </div>

        <div v-if="showSubForm" class="sub-form">
          <div class="form-title">{{ editingSub ? '编辑订阅' : '新建订阅' }}</div>
          <div class="form-row">
            <div class="form-group flex-1"><label>名称</label><input v-model="subForm.name" class="form-input" placeholder="例: AI 研究热点" /></div>
            <div class="form-group" style="width: 140px;"><label>频率</label><select v-model="subForm.crawlFrequency" class="form-input"><option value="hourly">每小时</option><option value="daily">每天</option><option value="weekly">每周</option><option value="manual">手动</option></select></div>
            <div class="form-group" style="width: 110px;"><label>每源数量</label><input v-model.number="subForm.maxResultsPerSource" type="number" class="form-input" min="1" max="100" /></div>
          </div>
          <div class="form-row"><div class="form-group flex-1"><label>关键词（逗号分隔）</label><input v-model="subForm.keywords" class="form-input" placeholder="例: LLM, transformer, agent" /></div></div>
          <div class="form-row"><div class="form-group flex-1"><label>arXiv 分类（逗号分隔，可选）</label><input v-model="subForm.arxivCategories" class="form-input" placeholder="例: cs.AI, cs.CL, cs.LG" /></div></div>
          <div class="form-group"><label>数据源</label><div class="source-toggles"><button v-for="src in availableSources" :key="src.value" class="source-tag" :class="{ active: subForm.sources.includes(src.value), disabled: !src.available }" :disabled="!src.available" @click="toggleSubSource(src.value)">{{ src.label }}{{ !src.available ? ' ⛔' : '' }}</button></div></div>
          <div class="form-actions">
            <button class="btn-ghost" @click="showSubForm = false; editingSub = null">取消</button>
            <button class="btn-cyber" :disabled="subFormLoading || !subForm.name.trim()" @click="submitSubForm">
              <span v-if="subFormLoading" class="material-symbols-outlined spinning">sync</span> {{ editingSub ? '保存' : '创建' }}
            </button>
          </div>
        </div>

        <div v-if="subscriptions.length > 0" class="sub-grid">
          <div v-for="sub in subscriptions" :key="sub.id" class="sub-card status-card" :class="[sub.enabled ? 'status-running' : 'status-disabled']">
            <div class="sub-card-header">
              <div class="sub-card-info"><span class="sub-name">{{ sub.name }}</span><span class="sub-freq">{{ getFrequencyLabel(sub.crawlFrequency) }}</span></div>
              <div class="sub-card-actions">
                <button class="btn-icon-sq btn-sm" title="编辑" @click="openEditSubForm(sub)"><span class="material-symbols-outlined">edit</span></button>
                <button class="btn-icon-sq btn-sm" :disabled="actionLoading[`crawl-${sub.id}`]" title="立即爬取" @click="handleCrawlSub(sub)"><span v-if="actionLoading[`crawl-${sub.id}`]" class="material-symbols-outlined spinning">sync</span><span v-else class="material-symbols-outlined">download</span></button>
                <button class="btn-icon-sq btn-sm danger" :disabled="actionLoading[`del-sub-${sub.id}`]" title="删除" @click="handleDeleteSub(sub)"><span class="material-symbols-outlined">delete</span></button>
              </div>
            </div>
            <div v-if="sub.description" class="sub-desc">{{ sub.description }}</div>
            <div class="sub-tags">
              <span v-for="kw in sub.keywords" :key="kw" class="tag keyword">{{ kw }}</span>
              <span v-for="src in sub.sources" :key="src" class="tag source">{{ src }}</span>
            </div>
            <div class="sub-stats">
              <span class="sub-stat"><span class="material-symbols-outlined">article</span> {{ sub.paperCount ?? sub.totalPapersFound }} 篇</span>
              <span class="sub-stat"><span class="material-symbols-outlined">schedule</span> {{ sub.lastCrawlAt ? formatDateTime(sub.lastCrawlAt) : '未爬取' }}</span>
            </div>
          </div>
        </div>
        <div v-else-if="!showSubForm" class="empty-state"><span class="material-symbols-outlined text-muted">rss_feed</span><p class="text-muted">暂无订阅，点击「新建订阅」开始</p></div>
      </div>

      <!-- TASKS -->
      <div class="section-card rounded-card">
        <h3 class="section-title"><span class="material-symbols-outlined text-cyan">task_alt</span> SCHEDULED TASKS</h3>
        <div class="tasks-grid">
          <div v-for="task in tasks" :key="task.id" class="task-card status-card" :class="[getStatusClass(task.status), { 'status-disabled': !task.enabled }]">
            <div class="task-header">
              <div class="task-status" :class="getStatusClass(task.status)"><span class="material-symbols-outlined" :class="{ spinning: task.status === 'running' }">{{ getStatusIcon(task.status) }}</span></div>
              <div class="task-info">
                <span class="task-name">{{ task.name }}</span>
                <span class="task-schedule">{{ task.schedule }}</span>
                <span v-if="task.profile_id" class="task-profile">Profile: {{ getProfileName(task.profile_id) }}</span>
              </div>
              <div class="task-actions">
                <button class="btn-icon-sq btn-sm" :class="{ active: task.enabled }" :disabled="actionLoading[`toggle-${task.id}`]" @click="handleToggleTask(task)">
                  <span v-if="actionLoading[`toggle-${task.id}`]" class="material-symbols-outlined spinning">sync</span>
                  <span v-else class="material-symbols-outlined">{{ task.enabled ? 'toggle_on' : 'toggle_off' }}</span>
                </button>
                <button class="btn-icon-sq btn-sm" :disabled="actionLoading[`run-${task.id}`] || task.status === 'running'" @click="handleRunTask(task)">
                  <span v-if="actionLoading[`run-${task.id}`]" class="material-symbols-outlined spinning">sync</span>
                  <span v-else class="material-symbols-outlined">play_arrow</span>
                </button>
              </div>
            </div>
            <div class="task-desc">{{ task.description }}</div>
            <div class="task-stats">
              <div class="stat-item"><span class="stat-label">LAST RUN</span><span class="stat-value">{{ formatDateTime(task.last_run) }}</span></div>
              <div class="stat-item"><span class="stat-label">NEXT RUN</span><span class="stat-value">{{ formatDateTime(task.next_run) }}</span></div>
              <div class="stat-item"><span class="stat-label">DURATION</span><span class="stat-value">{{ formatDuration(task.last_duration_ms) }}</span></div>
              <div class="stat-item"><span class="stat-label">RUNS</span><span class="stat-value">{{ task.run_count }}</span></div>
              <div class="stat-item" :class="{ 'has-errors': task.error_count > 0 }"><span class="stat-label">ERRORS</span><span class="stat-value">{{ task.error_count }}</span></div>
            </div>
            <div v-if="task.last_error" class="task-error"><span class="material-symbols-outlined">warning</span> {{ task.last_error }}</div>
          </div>
        </div>
        <div v-if="tasks.length === 0" class="empty-state"><span class="material-symbols-outlined text-muted">event_busy</span><p class="text-muted">No scheduled tasks configured</p></div>
      </div>

      <!-- LOGS -->
      <div class="section-card rounded-card">
        <div class="logs-header">
          <h3 class="section-title"><span class="material-symbols-outlined text-cyan">receipt_long</span> EXECUTION LOGS</h3>
          <div class="logs-filters">
            <select v-model="selectedTaskFilter" class="filter-select" @change="handleFilterChange"><option v-for="opt in filteredTaskOptions" :key="opt.value" :value="opt.value">{{ opt.label }}</option></select>
            <select v-model="selectedStatusFilter" class="filter-select" @change="handleFilterChange"><option v-for="opt in statusOptions" :key="opt.value" :value="opt.value">{{ opt.label }}</option></select>
            <button class="btn-ghost" @click="loadLogs"><span class="material-symbols-outlined">refresh</span></button>
          </div>
        </div>
        <div class="logs-table-wrapper">
          <table class="logs-table">
            <thead><tr><th>STATUS</th><th>TASK</th><th>STARTED</th><th>DURATION</th><th>MESSAGE</th></tr></thead>
            <tbody>
              <tr v-for="log in logs" :key="log.id">
                <td class="col-status"><span class="log-status-icon material-symbols-outlined" :class="[getStatusClass(log.status), { spinning: log.status === 'running' }]">{{ getStatusIcon(log.status) }}</span></td>
                <td class="col-task">{{ log.taskName }}</td>
                <td class="col-time">{{ formatDateTime(log.startedAt) }}</td>
                <td class="col-duration">{{ formatDuration(log.durationMs) }}</td>
                <td class="col-message"><span v-if="log.error" class="log-error">{{ log.error }}</span><span v-else>{{ log.message || '-' }}</span></td>
              </tr>
            </tbody>
          </table>
          <div v-if="logs.length === 0" class="empty-logs"><span class="material-symbols-outlined text-muted">history</span><p class="text-muted">No execution logs found</p></div>
        </div>
        <div v-if="logsTotal > logsPageSize" class="logs-pagination">
          <span class="pagination-info">{{ (logsPage - 1) * logsPageSize + 1 }}-{{ Math.min(logsPage * logsPageSize, logsTotal) }} of {{ logsTotal }}</span>
          <div class="pagination-controls">
            <button class="btn-icon-sq btn-sm" :disabled="logsPage <= 1" @click="logsPage--; loadLogs()"><span class="material-symbols-outlined">chevron_left</span></button>
            <span class="page-num">{{ logsPage }}</span>
            <button class="btn-icon-sq btn-sm" :disabled="logsPage * logsPageSize >= logsTotal" @click="logsPage++; loadLogs()"><span class="material-symbols-outlined">chevron_right</span></button>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.scheduler-panel { max-width: 1400px; }
.view-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 24px; }
.view-header h1 { font-size: 1.8rem; margin-bottom: 4px; }
.header-actions { display: flex; gap: 12px; }

.loading-state, .error-state { display: flex; flex-direction: column; align-items: center; padding: 60px; gap: 12px; }
.loading-state .material-symbols-outlined, .error-state .material-symbols-outlined { font-size: 48px; }

/* Stats bar uses global .stats-bar-v */
.stats-bar-v { margin-bottom: 20px; }

.section-card { margin-bottom: 20px; }
.section-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; }
.section-header .section-title { margin-bottom: 0; padding-bottom: 0; border-bottom: none; }
.section-title { display: flex; align-items: center; gap: 10px; font-size: 0.95rem; margin-bottom: 20px; padding-bottom: 12px; border-bottom: var(--border-base); }
.section-title .material-symbols-outlined { font-size: 20px; }

/* Sub form */
.sub-form { background: var(--bg-main); border: var(--border-accent); border-radius: 10px; padding: 20px; margin-bottom: 20px; }
.form-title { font-weight: 600; font-size: 0.9rem; margin-bottom: 16px; }
.form-row { display: flex; gap: 12px; margin-bottom: 12px; }
.form-group { display: flex; flex-direction: column; gap: 4px; margin-bottom: 8px; }
.form-group.flex-1 { flex: 1; }
.form-group label { font-size: 0.7rem; color: var(--c-text-muted); letter-spacing: 0.04em; text-transform: uppercase; }
.form-input { padding: 8px 12px; background: var(--bg-card); border: 1px solid var(--c-border); border-radius: 6px; color: var(--c-text-main); font-size: 0.85rem; }
.form-input:focus { outline: none; border-color: var(--c-primary); }
.source-toggles { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 4px; }
.source-tag { padding: 5px 14px; background: var(--bg-card); border: 1px solid var(--c-border); border-radius: 6px; color: var(--c-text-muted); font-size: 0.75rem; cursor: pointer; transition: all 0.2s ease; }
.source-tag:hover { border-color: var(--c-primary); color: var(--c-primary); }
.source-tag.active { background: var(--c-primary-dim); border-color: var(--c-primary); color: var(--c-primary); }
.form-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 16px; padding-top: 12px; border-top: var(--border-base); }

/* Sub cards — inherits .status-card for border-left indicator */
.sub-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(360px, 1fr)); gap: 16px; }
.sub-card { transition: all 0.2s ease; }
.sub-card:hover { border-color: var(--c-primary); }
.sub-card-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.sub-card-info { display: flex; align-items: center; gap: 10px; }
.sub-name { font-weight: 600; font-size: 0.95rem; }
.sub-freq { font-size: 0.7rem; padding: 2px 10px; background: var(--c-primary-dim); color: var(--c-primary); border-radius: 4px; }
.sub-card-actions { display: flex; gap: 4px; }
.sub-desc { font-size: 0.8rem; color: var(--c-text-muted); margin-bottom: 10px; line-height: 1.4; }
.sub-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
.tag { padding: 2px 10px; font-size: 0.7rem; border-radius: 4px; }
.tag.keyword { background: var(--c-primary-dim); color: var(--c-primary); border: 1px solid var(--c-primary); }
.tag.source { background: var(--c-primary-dim); color: var(--c-secondary); border: 1px solid var(--c-secondary); }
.sub-stats { display: flex; gap: 16px; padding-top: 10px; border-top: var(--border-base); }
.sub-stat { display: flex; align-items: center; gap: 4px; font-size: 0.75rem; color: var(--c-text-muted); }
.sub-stat .material-symbols-outlined { font-size: 14px; }

/* Task cards — inherits .status-card for border-left indicator */
.tasks-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(380px, 1fr)); gap: 16px; }
.task-card { transition: all 0.2s ease; }
.task-card:hover { border-color: var(--c-primary); }
.task-header { display: flex; align-items: center; gap: 12px; margin-bottom: 12px; }
.task-status { width: 36px; height: 36px; display: flex; align-items: center; justify-content: center; border-radius: 8px; background: var(--c-primary-dim); }
.task-status .material-symbols-outlined { font-size: 20px; }
.task-status.status-running { background: var(--c-primary-dim); color: var(--c-primary); }
.task-status.status-success { background: var(--c-primary-dim); color: var(--c-secondary); }
.task-status.status-failed { background: var(--c-primary-dim); color: var(--c-alert); }
.task-status.status-idle, .task-status.status-disabled { background: var(--c-primary-dim); color: var(--c-text-muted); }
.task-info { flex: 1; min-width: 0; }
.task-name { display: block; font-weight: 600; font-size: 0.95rem; margin-bottom: 2px; }
.task-schedule { display: block; font-size: 0.75rem; color: var(--c-text-muted); }
.task-profile { display: block; font-size: 0.7rem; color: var(--c-primary); margin-top: 2px; }
.task-actions { display: flex; gap: 6px; }
.btn-icon-sq.active { color: var(--c-primary); border-color: var(--c-primary); }
.task-desc { font-size: 0.8rem; color: var(--c-text-muted); margin-bottom: 12px; line-height: 1.4; }
.task-stats { display: flex; flex-wrap: wrap; gap: 12px; padding-top: 12px; border-top: var(--border-base); }
.stat-item { flex: 1; min-width: 70px; }
.stat-label { display: block; font-size: 0.65rem; color: var(--c-text-muted); margin-bottom: 2px; letter-spacing: 0.05em; }
.stat-value { font-size: 0.8rem; font-weight: 500; }
.stat-item.has-errors .stat-value { color: var(--c-alert); }
.task-error { display: flex; align-items: flex-start; gap: 6px; margin-top: 12px; padding: 8px 12px; background: var(--c-primary-dim); border-left: 2px solid var(--c-alert); border-radius: 6px; font-size: 0.75rem; color: var(--c-alert); }
.task-error .material-symbols-outlined { font-size: 14px; flex-shrink: 0; }

/* Logs */
.logs-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; }
.logs-header .section-title { margin-bottom: 0; padding-bottom: 0; border-bottom: none; }
.logs-filters { display: flex; gap: 10px; align-items: center; }
.filter-select { padding: 6px 10px; background: var(--bg-main); border: 1px solid var(--c-border); border-radius: 6px; color: var(--c-text-main); font-size: 0.8rem; cursor: pointer; }
.filter-select:focus { outline: none; border-color: var(--c-primary); }
.logs-table-wrapper { overflow-x: auto; border: 1px solid var(--c-border); border-radius: 8px; }
.logs-table { width: 100%; border-collapse: collapse; font-size: 0.8rem; }
.logs-table th { text-align: left; padding: 10px 12px; background: var(--bg-main); font-size: 0.7rem; color: var(--c-text-muted); letter-spacing: 0.05em; border-bottom: 1px solid var(--c-border); }
.logs-table td { padding: 10px 12px; border-bottom: 1px solid var(--c-border); }
.logs-table tr:last-child td { border-bottom: none; }
.logs-table tr:hover td { background: var(--c-primary-dim); }
.col-status { width: 60px; text-align: center; }
.log-status-icon { font-size: 18px; }
.log-status-icon.status-running { color: var(--c-primary); }
.log-status-icon.status-success { color: var(--c-secondary); }
.log-status-icon.status-failed { color: var(--c-alert); }
.col-task { font-weight: 500; }
.col-time { color: var(--c-text-muted); white-space: nowrap; }
.col-duration { white-space: nowrap; }
.col-message { max-width: 300px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.log-error { color: var(--c-alert); }

.empty-state, .empty-logs { display: flex; flex-direction: column; align-items: center; padding: 40px; gap: 8px; }
.empty-state .material-symbols-outlined, .empty-logs .material-symbols-outlined { font-size: 48px; }

.logs-pagination { display: flex; justify-content: space-between; align-items: center; margin-top: 16px; padding-top: 16px; border-top: var(--border-base); }
.pagination-info { font-size: 0.8rem; color: var(--c-text-muted); }
.pagination-controls { display: flex; align-items: center; gap: 8px; }
.page-num { font-size: 0.85rem; font-weight: 500; min-width: 24px; text-align: center; }

/* Source Health */
.health-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 12px; }
.health-card { padding: 14px 16px; background: var(--bg-main); border: 1px solid var(--c-border); border-radius: 8px; border-left: 3px solid var(--c-secondary); transition: all 0.2s ease; }
.health-card.circuit-open { border-left-color: var(--c-alert); }
.health-card.circuit-half-open { border-left-color: var(--c-warning, #f0ad4e); }
.health-card.circuit-closed { border-left-color: var(--c-secondary); }
.health-card.unavailable { opacity: 0.5; }
.health-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.health-name { font-weight: 600; font-size: 0.9rem; }
.health-circuit { display: flex; align-items: center; gap: 4px; font-size: 0.7rem; font-weight: 600; letter-spacing: 0.05em; padding: 2px 8px; border-radius: 4px; }
.health-circuit .material-symbols-outlined { font-size: 14px; }
.health-circuit.circuit-closed { background: rgba(40, 167, 69, 0.15); color: var(--c-secondary, #28a745); }
.health-circuit.circuit-open { background: rgba(220, 53, 69, 0.15); color: var(--c-alert); }
.health-circuit.circuit-half-open { background: rgba(240, 173, 78, 0.15); color: var(--c-warning, #f0ad4e); }
.health-stats { display: flex; gap: 16px; flex-wrap: wrap; }
.health-stat { display: flex; flex-direction: column; gap: 2px; }
.health-stat .label { font-size: 0.65rem; color: var(--c-text-muted); letter-spacing: 0.04em; text-transform: uppercase; }
.health-stat .val { font-size: 0.85rem; font-weight: 500; }
</style>
