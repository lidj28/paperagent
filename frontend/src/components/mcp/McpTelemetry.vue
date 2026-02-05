<template>
  <div class="mcp-telemetry">
    <!-- Header -->
    <div class="telemetry-header">
      <select v-model="timeRange" class="time-select">
        <option value="1h">Last hour</option>
        <option value="6h">Last 6 hours</option>
        <option value="24h">Last 24 hours</option>
        <option value="7d">Last 7 days</option>
      </select>
      <div class="header-actions">
        <button class="btn-ghost" @click="loadData" :disabled="loading">
          <span class="material-symbols-outlined" :class="{ spinning: loading }">sync</span>
          REFRESH
        </button>
        <button class="btn-ghost btn-danger" @click="handleClear">
          <span class="material-symbols-outlined">delete</span>
          CLEAR DATA
        </button>
      </div>
    </div>

    <!-- Summary cards -->
    <div class="summary-cards">
      <div class="summary-card">
        <div class="card-value">{{ stats?.summary.total_calls ?? 0 }}</div>
        <div class="card-label">TOTAL CALLS</div>
      </div>
      <div class="summary-card success">
        <div class="card-value text-green">{{ formatPercent(stats?.summary.success_rate) }}</div>
        <div class="card-label">SUCCESS RATE</div>
      </div>
      <div class="summary-card error">
        <div class="card-value text-red">{{ stats?.summary.total_errors ?? 0 }}</div>
        <div class="card-label">ERRORS</div>
      </div>
      <div class="summary-card">
        <div class="card-value text-cyan">{{ stats?.summary.unique_tools ?? 0 }}</div>
        <div class="card-label">TOOLS USED</div>
      </div>
      <div class="summary-card">
        <div class="card-value">{{ stats?.summary.unique_servers ?? 0 }}</div>
        <div class="card-label">SERVERS</div>
      </div>
    </div>

    <!-- Top tools -->
    <div class="section">
      <div class="section-header">
        <h3>TOP TOOLS</h3>
        <select v-model="sortBy" class="sort-select">
          <option value="calls">By calls</option>
          <option value="errors">By errors</option>
          <option value="duration">By duration</option>
        </select>
      </div>

      <div class="data-table">
        <div class="table-header">
          <div class="col-tool">Tool</div>
          <div class="col-calls">Calls</div>
          <div class="col-success">Success</div>
          <div class="col-duration">Avg Time</div>
          <div class="col-time">Last Called</div>
        </div>
        <div v-if="loading" class="table-loading">
          <span class="material-symbols-outlined spinning text-cyan">sync</span>
        </div>
        <div v-else-if="topTools.length === 0" class="table-empty">
          No tools called yet
        </div>
        <div v-else class="table-body">
          <div v-for="tool in topTools" :key="`${tool.server_name}/${tool.tool_name}`" class="table-row">
            <div class="col-tool">
              <span class="tool-name">{{ tool.tool_name }}</span>
              <span class="server-name">{{ tool.server_name }}</span>
            </div>
            <div class="col-calls">{{ tool.total_calls }}</div>
            <div class="col-success">
              <span
                class="badge"
                :class="tool.success_rate >= 0.9 ? 'badge-success' : tool.success_rate >= 0.7 ? 'badge-warning' : 'badge-error'"
              >
                {{ formatPercent(tool.success_rate) }}
              </span>
            </div>
            <div class="col-duration">{{ tool.avg_duration_ms ? Math.round(tool.avg_duration_ms) + 'ms' : '-' }}</div>
            <div class="col-time">{{ tool.last_called ? formatTime(tool.last_called) : '-' }}</div>
          </div>
        </div>
      </div>
    </div>

    <!-- Error tools -->
    <div v-if="errorTools.length > 0" class="section">
      <div class="section-header">
        <h3>HIGH ERROR RATE TOOLS</h3>
        <span class="badge badge-warning">{{ errorTools.length }} tools</span>
      </div>

      <div class="error-tools-list">
        <div
          v-for="tool in errorTools"
          :key="`${tool.server_name}/${tool.tool_name}`"
          class="error-tool-item"
        >
          <div class="tool-info">
            <span class="tool-name">{{ tool.tool_name }}</span>
            <span class="server-name">{{ tool.server_name }}</span>
          </div>
          <div class="tool-stats">
            <span class="badge badge-error">{{ formatPercent(tool.error_rate) }} errors</span>
            <span class="call-count">{{ tool.total_calls }} calls</span>
          </div>
          <div v-if="tool.last_error" class="last-error">{{ tool.last_error }}</div>
        </div>
      </div>
    </div>

    <!-- Recent spans -->
    <div class="section">
      <div class="section-header">
        <h3>RECENT CALLS</h3>
        <button class="btn-text" @click="showAllSpans = true">View all</button>
      </div>

      <div class="spans-list">
        <div
          v-for="span in recentSpans"
          :key="span.id"
          class="span-item"
          :class="span.status"
        >
          <div class="span-status">
            <span
              class="material-symbols-outlined"
              :class="getStatusClass(span.status)"
            >
              {{ getStatusIcon(span.status) }}
            </span>
          </div>
          <div class="span-info">
            <div class="span-tool">{{ span.tool_name }}</div>
            <div class="span-server">{{ span.server_name }}</div>
          </div>
          <div class="span-duration">{{ span.duration_ms ? span.duration_ms + 'ms' : '-' }}</div>
          <div class="span-time">{{ formatTime(span.start_time) }}</div>
        </div>
      </div>
    </div>

    <!-- Hourly distribution -->
    <div class="section">
      <div class="section-header">
        <h3>HOURLY DISTRIBUTION</h3>
      </div>
      <div class="hourly-chart">
        <div
          v-for="hour in 24"
          :key="hour - 1"
          class="hour-bar"
          :style="{ height: getHourHeight(hour - 1) }"
          :title="`${hour - 1}:00 - ${stats?.hourly_distribution[hour - 1] || 0} calls`"
        />
      </div>
      <div class="hour-labels">
        <span>0h</span>
        <span>6h</span>
        <span>12h</span>
        <span>18h</span>
        <span>23h</span>
      </div>
    </div>

    <!-- All spans modal -->
    <Teleport to="body">
      <div v-if="showAllSpans" class="modal-overlay" @click.self="showAllSpans = false">
      <div class="modal-content modal-large">
        <div class="modal-header">
          <div class="modal-title-section">
            <span class="material-symbols-outlined text-cyan">history</span>
            <div>
              <h2>All Tool Calls</h2>
              <p class="text-muted">{{ allSpans.length }} calls in the selected time range</p>
            </div>
          </div>
          <button class="btn-icon" @click="showAllSpans = false">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>
        <div class="modal-body">
          <!-- Filters -->
          <div class="modal-filters">
            <select v-model="spanFilter.status" class="filter-select">
              <option value="">All statuses</option>
              <option value="success">Success</option>
              <option value="error">Error</option>
              <option value="cancelled">Cancelled</option>
              <option value="timeout">Timeout</option>
            </select>
            <input
              v-model="spanFilter.search"
              type="text"
              placeholder="Filter by tool name..."
              class="filter-input"
            />
          </div>

          <div class="data-table">
            <div class="table-header">
              <div class="col-status">Status</div>
              <div class="col-tool">Tool</div>
              <div class="col-server">Server</div>
              <div class="col-duration">Duration</div>
              <div class="col-time">Time</div>
            </div>
            <div v-if="loadingSpans" class="table-loading">
              <span class="material-symbols-outlined spinning text-cyan">sync</span>
              <p class="text-muted">Loading spans...</p>
            </div>
            <div v-else-if="filteredSpans.length === 0" class="table-empty">
              <span class="material-symbols-outlined">inbox</span>
              <p>No tool calls found</p>
            </div>
            <div v-else class="table-body table-scrollable">
              <div v-for="span in filteredSpans" :key="span.id" class="table-row" :class="span.status">
                <div class="col-status">
                  <span
                    class="badge"
                    :class="span.status === 'success' ? 'badge-success' : span.status === 'error' ? 'badge-error' : 'badge-default'"
                  >
                    {{ span.status }}
                  </span>
                </div>
                <div class="col-tool">
                  <span class="tool-name">{{ span.tool_name }}</span>
                </div>
                <div class="col-server">
                  <span class="server-name">{{ span.server_name }}</span>
                </div>
                <div class="col-duration">{{ span.duration_ms ? span.duration_ms + 'ms' : '-' }}</div>
                <div class="col-time">{{ formatTime(span.start_time) }}</div>
              </div>
            </div>
          </div>
        </div>
        <div class="modal-footer">
          <span class="text-muted">Showing {{ filteredSpans.length }} of {{ allSpans.length }} calls</span>
          <button class="btn-ghost" @click="showAllSpans = false">Close</button>
        </div>
      </div>
    </div>
    </Teleport>

    <!-- Clear confirmation modal -->
    <Teleport to="body">
      <div v-if="showClearConfirm" class="modal-overlay" @click.self="showClearConfirm = false">
      <div class="modal-content modal-confirm">
        <div class="modal-header">
          <div class="modal-title-section">
            <span class="material-symbols-outlined text-red">warning</span>
            <div>
              <h2>Clear Telemetry Data</h2>
              <p class="text-muted">This action cannot be undone</p>
            </div>
          </div>
          <button class="btn-icon" @click="showClearConfirm = false">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>
        <div class="modal-body">
          <div class="confirm-message">
            <p>Are you sure you want to clear all telemetry data?</p>
            <p class="text-muted">This will permanently delete:</p>
            <ul class="confirm-list">
              <li>{{ stats?.summary.total_calls ?? 0 }} tool call records</li>
              <li>All execution statistics</li>
              <li>Error logs and traces</li>
            </ul>
          </div>
        </div>
        <div class="modal-footer">
          <button class="btn-ghost" @click="showClearConfirm = false" :disabled="clearing">
            Cancel
          </button>
          <button class="btn-danger-solid" @click="confirmClear" :disabled="clearing">
            <span v-if="clearing" class="material-symbols-outlined spinning">sync</span>
            <span v-else class="material-symbols-outlined">delete</span>
            {{ clearing ? 'Clearing...' : 'Clear All Data' }}
          </button>
        </div>
      </div>
    </div>
    </Teleport>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import {
  getTelemetryStats,
  getTopTools,
  getErrorTools,
  listTelemetrySpans,
  clearTelemetry,
  type TelemetryStats,
  type ToolStats,
  type TelemetrySpan,
} from '@/api/mcp'

// State
const loading = ref(false)
const loadingSpans = ref(false)
const stats = ref<TelemetryStats | null>(null)
const topTools = ref<ToolStats[]>([])
const errorTools = ref<ToolStats[]>([])
const recentSpans = ref<TelemetrySpan[]>([])
const allSpans = ref<TelemetrySpan[]>([])
const showAllSpans = ref(false)
const showClearConfirm = ref(false)
const clearing = ref(false)

const timeRange = ref('24h')
const sortBy = ref<'calls' | 'errors' | 'duration'>('calls')
const spanFilter = ref({
  status: '',
  search: '',
})

// Computed
const sinceTimestamp = computed(() => {
  const now = Date.now() / 1000
  switch (timeRange.value) {
    case '1h': return now - 3600
    case '6h': return now - 6 * 3600
    case '24h': return now - 24 * 3600
    case '7d': return now - 7 * 24 * 3600
    default: return now - 24 * 3600
  }
})

const filteredSpans = computed(() => {
  let result = allSpans.value

  if (spanFilter.value.status) {
    result = result.filter(s => s.status === spanFilter.value.status)
  }

  if (spanFilter.value.search) {
    const search = spanFilter.value.search.toLowerCase()
    result = result.filter(s =>
      s.tool_name.toLowerCase().includes(search) ||
      s.server_name.toLowerCase().includes(search)
    )
  }

  return result
})

// Methods
function formatPercent(value?: number): string {
  if (value === undefined || value === null) return '-'
  return `${(value * 100).toFixed(1)}%`
}

function formatTime(timestamp: number): string {
  return new Date(timestamp * 1000).toLocaleTimeString()
}

function getStatusClass(status: string): string {
  switch (status) {
    case 'success': return 'text-green'
    case 'error': return 'text-red'
    case 'cancelled':
    case 'timeout': return 'text-yellow'
    default: return 'text-muted'
  }
}

function getStatusIcon(status: string): string {
  switch (status) {
    case 'success': return 'check_circle'
    case 'error': return 'cancel'
    case 'cancelled': return 'block'
    case 'timeout': return 'schedule'
    default: return 'radio_button_unchecked'
  }
}

function getHourHeight(hour: number): string {
  if (!stats.value) return '0%'
  const max = Math.max(...Object.values(stats.value.hourly_distribution), 1)
  const count = stats.value.hourly_distribution[hour] || 0
  return `${(count / max) * 100}%`
}

async function loadData() {
  loading.value = true
  try {
    const since = sinceTimestamp.value

    const [statsRes, topRes, errorRes, spansRes] = await Promise.all([
      getTelemetryStats({ since }),
      getTopTools({ limit: 10, sort_by: sortBy.value, since }),
      getErrorTools({ since }),
      listTelemetrySpans({ limit: 10, since }),
    ])

    stats.value = statsRes
    topTools.value = topRes.tools
    errorTools.value = errorRes.tools
    recentSpans.value = spansRes.spans
  } catch (err) {
    console.error('Failed to load telemetry:', err)
  } finally {
    loading.value = false
  }
}

async function loadAllSpans() {
  loadingSpans.value = true
  try {
    const res = await listTelemetrySpans({ limit: 200, since: sinceTimestamp.value })
    allSpans.value = res.spans
  } catch (err) {
    console.error(err)
  } finally {
    loadingSpans.value = false
  }
}

function handleClear() {
  showClearConfirm.value = true
}

async function confirmClear() {
  clearing.value = true
  try {
    await clearTelemetry()
    await loadData()
    showClearConfirm.value = false
  } catch (err) {
    console.error('Failed to clear data:', err)
  } finally {
    clearing.value = false
  }
}

watch(showAllSpans, (show) => {
  if (show) loadAllSpans()
})

watch([timeRange, sortBy], () => {
  loadData()
})

onMounted(() => {
  loadData()
})
</script>

<style scoped>
.mcp-telemetry {
  padding: 16px 0;
}

.telemetry-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
  gap: 12px;
}

.header-actions {
  display: flex;
  gap: 8px;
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
  transition: all 0.2s ease;
}

.btn-ghost:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.btn-ghost:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.btn-ghost.btn-danger:hover {
  background: rgba(231, 76, 60, 0.1);
  color: var(--c-error, #e74c3c);
  border-color: var(--c-error, #e74c3c);
}

.time-select,
.sort-select {
  padding: 8px 12px;
  background: var(--bg-panel);
  border: var(--border-base);
  color: var(--c-text);
  font-size: 14px;
  cursor: pointer;
}

.summary-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
  gap: 12px;
  margin-bottom: 24px;
}

.summary-card {
  background: var(--bg-panel);
  border: var(--border-base);
  padding: 16px;
  text-align: center;
}

.summary-card.success {
  border-color: var(--c-success);
}

.summary-card.error {
  border-color: var(--c-error, #e74c3c);
}

.card-value {
  font-size: 1.5rem;
  font-weight: 700;
  margin-bottom: 4px;
}

.card-label {
  font-size: 0.7rem;
  color: var(--c-text-muted);
  letter-spacing: 0.05em;
}

.section {
  margin-bottom: 24px;
}

.section-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}

.section-header h3 {
  margin: 0;
  font-size: 0.9rem;
  color: var(--c-text);
}

/* Data table */
.data-table {
  background: var(--bg-panel);
  border: var(--border-base);
}

.table-header {
  display: grid;
  grid-template-columns: 2fr 1fr 1fr 1fr 1fr;
  gap: 8px;
  padding: 12px 16px;
  border-bottom: var(--border-base);
  font-size: 0.7rem;
  color: var(--c-text-muted);
  text-transform: uppercase;
}

.table-body {
  max-height: 300px;
  overflow-y: auto;
}

.table-scrollable {
  max-height: 400px;
}

.table-row {
  display: grid;
  grid-template-columns: 2fr 1fr 1fr 1fr 1fr;
  gap: 8px;
  padding: 10px 16px;
  border-bottom: var(--border-base);
  font-size: 13px;
  align-items: center;
}

.table-row:last-child {
  border-bottom: none;
}

.table-loading,
.table-empty {
  padding: 40px;
  text-align: center;
  color: var(--c-text-muted);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
}

.table-empty .material-symbols-outlined {
  font-size: 32px;
  opacity: 0.5;
}

.col-tool {
  display: flex;
  flex-direction: column;
}

.tool-name {
  font-weight: 500;
}

.server-name {
  font-size: 11px;
  color: var(--c-text-muted);
}

/* Badges */
.badge {
  display: inline-block;
  padding: 2px 8px;
  font-size: 11px;
  font-weight: 500;
}

.badge-success {
  background: var(--c-success);
  color: var(--bg-base);
}

.badge-warning {
  background: var(--c-warning, #f39c12);
  color: var(--bg-base);
}

.badge-error {
  background: var(--c-error, #e74c3c);
  color: var(--bg-base);
}

.badge-default {
  background: var(--c-text-muted);
  color: var(--bg-base);
}

/* Error tools */
.error-tools-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.error-tool-item {
  background: var(--bg-panel);
  border: 1px solid var(--c-error, #e74c3c);
  padding: 12px;
}

.tool-info {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 4px;
}

.tool-stats {
  display: flex;
  gap: 8px;
  align-items: center;
}

.call-count {
  font-size: 12px;
  color: var(--c-text-muted);
}

.last-error {
  margin-top: 8px;
  font-size: 12px;
  color: var(--c-error, #e74c3c);
  font-family: monospace;
}

/* Spans list */
.spans-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.span-item {
  display: grid;
  grid-template-columns: 24px 1fr 80px 100px;
  gap: 12px;
  align-items: center;
  padding: 8px 12px;
  background: var(--bg-panel);
  border: var(--border-base);
}

.span-status {
  display: flex;
  align-items: center;
}

.span-status .material-symbols-outlined {
  font-size: 20px;
}

.span-tool {
  font-weight: 500;
}

.span-server {
  font-size: 12px;
  color: var(--c-text-muted);
}

.span-duration,
.span-time {
  font-size: 12px;
  color: var(--c-text-muted);
  text-align: right;
}

/* Hourly chart */
.hourly-chart {
  display: flex;
  align-items: flex-end;
  gap: 2px;
  height: 60px;
  padding: 0 4px;
  background: var(--bg-panel);
  border: var(--border-base);
}

.hour-bar {
  flex: 1;
  background: var(--c-primary);
  min-height: 2px;
  transition: height 0.3s;
}

.hour-labels {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  color: var(--c-text-muted);
  padding: 4px;
}

/* Buttons */
.btn-text {
  background: transparent;
  border: none;
  color: var(--c-primary);
  font-size: 12px;
  cursor: pointer;
  text-transform: uppercase;
}

.btn-text:hover {
  text-decoration: underline;
}

.btn-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  cursor: pointer;
}

.btn-icon:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

/* Modal */
.modal-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.85);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
  padding: 20px;
}

.modal-content {
  background: var(--bg-panel);
  border: var(--border-base);
  width: 500px;
  max-width: 100%;
  max-height: calc(100vh - 40px);
  overflow-y: auto;
  margin: auto;
}

.modal-large {
  width: 800px;
}

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px;
  border-bottom: var(--border-base);
}

.modal-title-section {
  display: flex;
  gap: 12px;
  align-items: flex-start;
}

.modal-title-section .material-symbols-outlined {
  font-size: 28px;
  margin-top: 2px;
}

.modal-title-section h2 {
  margin: 0 0 2px 0;
  font-size: 18px;
}

.modal-title-section p {
  margin: 0;
  font-size: 12px;
}

.modal-header h2 {
  margin: 0;
  font-size: 18px;
}

.modal-body {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.modal-filters {
  display: flex;
  gap: 12px;
}

.filter-select {
  padding: 8px 12px;
  background: var(--bg-base);
  border: var(--border-base);
  color: var(--c-text);
  font-size: 13px;
  cursor: pointer;
}

.filter-input {
  flex: 1;
  padding: 8px 12px;
  background: var(--bg-base);
  border: var(--border-base);
  color: var(--c-text);
  font-size: 13px;
}

.filter-input:focus {
  outline: none;
  border-color: var(--c-primary);
}

.modal-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  border-top: var(--border-base);
  font-size: 12px;
}

/* Utility */
.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

.text-green { color: var(--c-success); }
.text-red { color: var(--c-error, #e74c3c); }
.text-cyan { color: var(--c-primary); }
.text-yellow { color: var(--c-warning, #f39c12); }
.text-muted { color: var(--c-text-muted); }

/* Confirm Modal */
.modal-confirm {
  width: 420px;
}

.confirm-message {
  font-size: 14px;
  line-height: 1.6;
}

.confirm-message p {
  margin: 0 0 8px 0;
}

.confirm-list {
  margin: 8px 0 0 0;
  padding-left: 20px;
  color: var(--c-text-muted);
  font-size: 13px;
}

.confirm-list li {
  margin: 4px 0;
}

.btn-danger-solid {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  background: var(--c-error, #e74c3c);
  border: 1px solid var(--c-error, #e74c3c);
  color: white;
  font-size: 0.75rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-danger-solid:hover {
  background: #c0392b;
  border-color: #c0392b;
}

.btn-danger-solid:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-danger-solid .material-symbols-outlined {
  font-size: 16px;
}
</style>
