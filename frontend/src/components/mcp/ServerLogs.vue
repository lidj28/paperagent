<script setup lang="ts">
/**
 * MCP Server Logs Panel Component
 * Real-time log viewer with filtering and export
 */
import { ref, computed, watch, onUnmounted, nextTick } from 'vue'
import type { MCPServer, MCPLogEntry } from '@/api/mcp'
import { getServerLogs, clearServerLogs } from '@/api/mcp'

const props = defineProps<{
  server: MCPServer | null
  visible: boolean
}>()

const emit = defineEmits<{
  close: []
}>()

// State
const logs = ref<MCPLogEntry[]>([])
const filter = ref<'all' | 'info' | 'warn' | 'error' | 'debug'>('all')
const searchQuery = ref('')
const autoScroll = ref(true)
const isPaused = ref(false)
const logsContainer = ref<HTMLElement | null>(null)

// Polling interval
let pollInterval: ReturnType<typeof setInterval> | null = null
const POLL_INTERVAL = 2000 // 2 seconds

// Filtered logs
const filteredLogs = computed(() => {
  let result = logs.value

  // Filter by level
  if (filter.value !== 'all') {
    result = result.filter(log => log.level === filter.value)
  }

  // Filter by search query
  if (searchQuery.value) {
    const query = searchQuery.value.toLowerCase()
    result = result.filter(log =>
      log.message.toLowerCase().includes(query) ||
      log.source?.toLowerCase().includes(query)
    )
  }

  return result
})

// Log counts by level
const logCounts = computed(() => ({
  all: logs.value.length,
  info: logs.value.filter(l => l.level === 'info').length,
  warn: logs.value.filter(l => l.level === 'warn').length,
  error: logs.value.filter(l => l.level === 'error').length,
  debug: logs.value.filter(l => l.level === 'debug').length,
}))

// Fetch logs from backend
async function fetchLogs() {
  if (!props.server || isPaused.value) return

  try {
    const result = await getServerLogs(props.server.name, {
      limit: 1000,
    })
    logs.value = result.logs
  } catch (err) {
    console.error('Failed to fetch logs:', err)
  }
}

// Auto-scroll to bottom
watch(filteredLogs, async () => {
  if (autoScroll.value && !isPaused.value) {
    await nextTick()
    scrollToBottom()
  }
})

function scrollToBottom() {
  if (logsContainer.value) {
    logsContainer.value.scrollTop = logsContainer.value.scrollHeight
  }
}

// Clear logs
async function handleClearLogs() {
  if (!props.server) return

  try {
    await clearServerLogs(props.server.name)
    logs.value = []
  } catch (err) {
    console.error('Failed to clear logs:', err)
  }
}

// Export logs
function exportLogs() {
  const content = filteredLogs.value
    .map(log => `[${log.timestamp}] [${log.level.toUpperCase()}] ${log.message}`)
    .join('\n')

  const blob = new Blob([content], { type: 'text/plain' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `${props.server?.name || 'mcp'}-logs-${new Date().toISOString().slice(0, 10)}.txt`
  a.click()
  URL.revokeObjectURL(url)
}

// Copy logs to clipboard
async function copyLogs() {
  const content = filteredLogs.value
    .map(log => `[${log.timestamp}] [${log.level.toUpperCase()}] ${log.message}`)
    .join('\n')

  try {
    await navigator.clipboard.writeText(content)
  } catch (err) {
    console.error('Failed to copy logs:', err)
  }
}

// Toggle pause
function togglePause() {
  isPaused.value = !isPaused.value
}

// Format timestamp
function formatTime(timestamp: string): string {
  const date = new Date(timestamp)
  return date.toLocaleTimeString('en-US', {
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }) + '.' + date.getMilliseconds().toString().padStart(3, '0')
}

// Get level icon
function getLevelIcon(level: MCPLogEntry['level']): string {
  switch (level) {
    case 'info': return 'info'
    case 'warn': return 'warning'
    case 'error': return 'error'
    case 'debug': return 'bug_report'
    default: return 'circle'
  }
}

// Start/stop log polling
watch(() => props.visible, (visible) => {
  if (visible && props.server?.running) {
    // Initial fetch
    fetchLogs()
    // Start polling
    pollInterval = setInterval(fetchLogs, POLL_INTERVAL)
  } else {
    if (pollInterval) {
      clearInterval(pollInterval)
      pollInterval = null
    }
  }
}, { immediate: true })

// Watch for server changes
watch(() => props.server?.name, () => {
  logs.value = []
  if (props.visible && props.server?.running) {
    fetchLogs()
  }
})

onUnmounted(() => {
  if (pollInterval) {
    clearInterval(pollInterval)
  }
})
</script>

<template>
  <Teleport to="body">
    <Transition name="slide">
      <div v-if="visible" class="logs-panel">
        <!-- Header -->
        <div class="panel-header">
          <div class="header-left">
            <span class="material-symbols-outlined panel-icon">terminal</span>
            <h3>{{ server?.name }} - Logs</h3>
            <span v-if="server?.running" class="live-badge">
              <span class="live-dot"></span>
              LIVE
            </span>
          </div>
          <div class="header-actions">
            <button class="icon-btn" :class="{ active: isPaused }" @click="togglePause" title="Pause/Resume">
              <span class="material-symbols-outlined">{{ isPaused ? 'play_arrow' : 'pause' }}</span>
            </button>
            <button class="icon-btn" @click="scrollToBottom" title="Scroll to bottom">
              <span class="material-symbols-outlined">vertical_align_bottom</span>
            </button>
            <button class="icon-btn" @click="copyLogs" title="Copy logs">
              <span class="material-symbols-outlined">content_copy</span>
            </button>
            <button class="icon-btn" @click="exportLogs" title="Export logs">
              <span class="material-symbols-outlined">download</span>
            </button>
            <button class="icon-btn" @click="handleClearLogs" title="Clear logs">
              <span class="material-symbols-outlined">delete</span>
            </button>
            <button class="icon-btn close" @click="emit('close')" title="Close">
              <span class="material-symbols-outlined">close</span>
            </button>
          </div>
        </div>

        <!-- Toolbar -->
        <div class="panel-toolbar">
          <!-- Level filters -->
          <div class="filter-tabs">
            <button
              v-for="level in ['all', 'info', 'warn', 'error', 'debug'] as const"
              :key="level"
              class="filter-tab"
              :class="[level, { active: filter === level }]"
              @click="filter = level"
            >
              {{ level.toUpperCase() }}
              <span class="count">{{ logCounts[level] }}</span>
            </button>
          </div>

          <!-- Search -->
          <div class="search-box">
            <span class="material-symbols-outlined">search</span>
            <input
              v-model="searchQuery"
              type="text"
              placeholder="Search logs..."
            />
          </div>

          <!-- Auto-scroll toggle -->
          <label class="auto-scroll-toggle">
            <input v-model="autoScroll" type="checkbox" />
            <span>Auto-scroll</span>
          </label>
        </div>

        <!-- Logs Content -->
        <div ref="logsContainer" class="logs-content">
          <div v-if="filteredLogs.length === 0" class="empty-state">
            <span class="material-symbols-outlined">description</span>
            <span>No logs to display</span>
          </div>

          <div
            v-for="(log, index) in filteredLogs"
            :key="`${log.timestamp}-${index}`"
            class="log-entry"
            :class="log.level"
          >
            <span class="log-time">{{ formatTime(log.timestamp) }}</span>
            <span class="log-level" :class="log.level">
              <span class="material-symbols-outlined">{{ getLevelIcon(log.level) }}</span>
            </span>
            <span class="log-source" v-if="log.source">{{ log.source }}</span>
            <span class="log-message">{{ log.message }}</span>
          </div>
        </div>

        <!-- Status Bar -->
        <div class="panel-status">
          <span>{{ filteredLogs.length }} / {{ logs.length }} entries</span>
          <span v-if="isPaused" class="paused-indicator">
            <span class="material-symbols-outlined">pause</span>
            Paused
          </span>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.logs-panel {
  position: fixed;
  bottom: 0;
  left: 0;
  right: 0;
  height: 400px;
  background: var(--bg-card);
  border-top: 1px solid var(--c-border);
  display: flex;
  flex-direction: column;
  z-index: 1000;
  box-shadow: 0 -4px 20px rgba(0, 0, 0, 0.3);
}

/* Header */
.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  background: var(--bg-panel);
  border-bottom: 1px solid var(--c-border);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 10px;
}

.panel-icon {
  font-size: 20px;
  color: var(--c-primary);
}

.panel-header h3 {
  margin: 0;
  font-size: 0.95rem;
  font-weight: 600;
  color: var(--c-text-main);
}

.live-badge {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  background: rgba(0, 255, 150, 0.15);
  border-radius: 10px;
  font-size: 0.7rem;
  font-weight: 600;
  color: var(--c-secondary);
}

.live-dot {
  width: 6px;
  height: 6px;
  background: var(--c-secondary);
  border-radius: 50%;
  animation: blink 1s infinite;
}

@keyframes blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.3; }
}

.header-actions {
  display: flex;
  gap: 4px;
}

.icon-btn {
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.15s ease;
}

.icon-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.icon-btn.active {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.icon-btn.close:hover {
  background: rgba(255, 62, 62, 0.1);
  color: var(--c-alert);
  border-color: var(--c-alert);
}

.icon-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Toolbar */
.panel-toolbar {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 10px 16px;
  background: var(--bg-main);
  border-bottom: 1px solid var(--c-border);
}

.filter-tabs {
  display: flex;
  gap: 4px;
}

.filter-tab {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  font-size: 0.7rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.15s ease;
}

.filter-tab:hover {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
}

.filter-tab.active {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.filter-tab.warn.active {
  background: rgba(243, 156, 18, 0.15);
  border-color: #f39c12;
  color: #f39c12;
}

.filter-tab.error.active {
  background: rgba(255, 62, 62, 0.15);
  border-color: var(--c-alert);
  color: var(--c-alert);
}

.filter-tab .count {
  padding: 2px 6px;
  background: rgba(0, 0, 0, 0.2);
  border-radius: 8px;
  font-size: 0.65rem;
}

.search-box {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1;
  max-width: 300px;
  padding: 6px 12px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 6px;
}

.search-box .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-text-muted);
}

.search-box input {
  flex: 1;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  font-size: 0.85rem;
  outline: none;
}

.search-box input::placeholder {
  color: var(--c-text-muted);
}

.auto-scroll-toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.8rem;
  color: var(--c-text-muted);
  cursor: pointer;
}

.auto-scroll-toggle input {
  accent-color: var(--c-primary);
}

/* Logs Content */
.logs-content {
  flex: 1;
  overflow-y: auto;
  padding: 8px 16px;
  font-family: 'Fira Code', 'Consolas', monospace;
  font-size: 0.8rem;
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  gap: 12px;
  color: var(--c-text-muted);
}

.empty-state .material-symbols-outlined {
  font-size: 48px;
  opacity: 0.3;
}

.log-entry {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 6px 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.03);
}

.log-entry:hover {
  background: rgba(255, 255, 255, 0.02);
}

.log-time {
  color: var(--c-text-muted);
  font-size: 0.75rem;
  flex-shrink: 0;
}

.log-level {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  flex-shrink: 0;
}

.log-level .material-symbols-outlined {
  font-size: 16px;
}

.log-level.info { color: #3498db; }
.log-level.warn { color: #f39c12; }
.log-level.error { color: var(--c-alert); }
.log-level.debug { color: #9b59b6; }

.log-source {
  font-size: 0.7rem;
  padding: 2px 6px;
  background: rgba(0, 0, 0, 0.3);
  border-radius: 4px;
  color: var(--c-text-muted);
  flex-shrink: 0;
}

.log-message {
  flex: 1;
  color: var(--c-text-main);
  word-break: break-word;
}

.log-entry.error .log-message {
  color: var(--c-alert);
}

.log-entry.warn .log-message {
  color: #f39c12;
}

/* Status Bar */
.panel-status {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 16px;
  background: var(--bg-panel);
  border-top: 1px solid var(--c-border);
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.paused-indicator {
  display: flex;
  align-items: center;
  gap: 4px;
  color: #f39c12;
}

.paused-indicator .material-symbols-outlined {
  font-size: 14px;
}

/* Slide animation */
.slide-enter-active,
.slide-leave-active {
  transition: transform 0.3s ease;
}

.slide-enter-from,
.slide-leave-to {
  transform: translateY(100%);
}

/* Scrollbar */
.logs-content::-webkit-scrollbar {
  width: 6px;
}

.logs-content::-webkit-scrollbar-track {
  background: transparent;
}

.logs-content::-webkit-scrollbar-thumb {
  background: var(--c-border);
  border-radius: 3px;
}
</style>
