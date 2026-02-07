<script setup lang="ts">
import { ref, onMounted, onUnmounted, computed } from 'vue'
import HudCard from '@/components/common/HudCard.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import ServerCard from '@/components/mcp/ServerCard.vue'
import AddServerModal from '@/components/mcp/AddServerModal.vue'
import ToolsBrowser from '@/components/mcp/ToolsBrowser.vue'
import ToolExecutor from '@/components/mcp/ToolExecutor.vue'
import ServerLogs from '@/components/mcp/ServerLogs.vue'
import McpSettings from '@/components/mcp/McpSettings.vue'
import McpRegistry from '@/components/mcp/McpRegistry.vue'
import McpTelemetry from '@/components/mcp/McpTelemetry.vue'
import McpPermissions from '@/components/mcp/McpPermissions.vue'
import McpApprovals from '@/components/mcp/McpApprovals.vue'
import McpTasks from '@/components/mcp/McpTasks.vue'
import ServerToolsManager from '@/components/mcp/ServerToolsManager.vue'
import { useToast } from '@/composables/useToast'
import { useMcpStore } from '@/stores/mcp'
import {
  listServers,
  startServer,
  stopServer,
  restartServer,
  deleteServer,
  saveConfig,
  reloadConfig,
  type MCPServer,
  type MCPTool,
} from '@/api/mcp'

const toast = useToast()
const mcpStore = useMcpStore()

const loading = ref(true)
const error = ref<string | null>(null)
const servers = ref<MCPServer[]>([])
const initialized = ref(false)

const showAddModal = ref(false)
const editingServer = ref<MCPServer | null>(null)
const selectedTool = ref<MCPTool | null>(null)

type TabType = 'servers' | 'tools' | 'registry' | 'permissions' | 'approvals' | 'tasks' | 'telemetry' | 'settings'
const activeTab = ref<TabType>('servers')

// Logs panel state
const showLogsPanel = ref(false)
const logsServer = ref<MCPServer | null>(null)

// Server management panel state
const showServerManager = ref(false)
const managingServer = ref<MCPServer | null>(null)

// Delete confirmation state
const showDeleteConfirm = ref(false)
const serverToDelete = ref<string | null>(null)

// Batch selection state
const selectedServers = ref<Set<string>>(new Set())
const batchOperating = ref(false)

// Expand all state
const allExpanded = ref(false)

// Server search
const serverSearch = ref('')

// Computed
const runningCount = computed(() => servers.value.filter(s => s.running).length)
const totalTools = computed(() => servers.value.reduce((sum, s) => sum + (s.tools_count ?? s.tools?.length ?? 0), 0))
const installedServerNames = computed(() => servers.value.map(s => s.name))

// Filtered servers based on search
const filteredServers = computed(() => {
  const query = serverSearch.value.toLowerCase().trim()
  if (!query) return servers.value
  return servers.value.filter(s =>
    s.name.toLowerCase().includes(query) ||
    s.description?.toLowerCase().includes(query) ||
    s.command?.toLowerCase().includes(query)
  )
})

const hasSelection = computed(() => selectedServers.value.size > 0)
const allSelected = computed(() =>
  servers.value.length > 0 && selectedServers.value.size === servers.value.length
)
const selectedRunningCount = computed(() =>
  [...selectedServers.value].filter(name =>
    servers.value.find(s => s.name === name)?.running
  ).length
)
const selectedStoppedCount = computed(() =>
  selectedServers.value.size - selectedRunningCount.value
)

// Load servers
async function loadServers() {
  try {
    loading.value = true
    error.value = null
    const result = await listServers()
    servers.value = result.servers
    initialized.value = result.initialized
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'Failed to load servers'
  } finally {
    loading.value = false
  }
}

// Server actions
async function handleStart(name: string) {
  try {
    await startServer(name)
    await loadServers()
    toast.success(`Server "${name}" started`)
  } catch (err) {
    console.error('Failed to start server:', err)
    toast.error(`Failed to start server: ${err instanceof Error ? err.message : 'Unknown error'}`)
  }
}

async function handleStop(name: string) {
  try {
    await stopServer(name)
    await loadServers()
    toast.success(`Server "${name}" stopped`)
  } catch (err) {
    console.error('Failed to stop server:', err)
    toast.error(`Failed to stop server: ${err instanceof Error ? err.message : 'Unknown error'}`)
  }
}

async function handleRestart(name: string) {
  try {
    await restartServer(name)
    await loadServers()
    toast.success(`Server "${name}" restarted`)
  } catch (err) {
    console.error('Failed to restart server:', err)
    toast.error(`Failed to restart server: ${err instanceof Error ? err.message : 'Unknown error'}`)
  }
}

function handleDelete(name: string) {
  serverToDelete.value = name
  showDeleteConfirm.value = true
}

async function confirmDelete() {
  if (!serverToDelete.value) return
  const name = serverToDelete.value
  try {
    await deleteServer(name)
    await loadServers()
    toast.success(`Server "${name}" deleted`)
  } catch (err) {
    console.error('Failed to delete server:', err)
    toast.error(`Failed to delete server: ${err instanceof Error ? err.message : 'Unknown error'}`)
  }
}

function handleEdit(server: MCPServer) {
  editingServer.value = server
  showAddModal.value = true
}

async function handleSaveConfig() {
  try {
    await saveConfig()
    toast.success('Configuration saved successfully')
  } catch (err) {
    console.error('Failed to save config:', err)
    toast.error(`Failed to save configuration: ${err instanceof Error ? err.message : 'Unknown error'}`)
  }
}

async function handleReloadConfig() {
  try {
    const result = await reloadConfig()
    servers.value = result.servers
    toast.success('Configuration reloaded successfully')
  } catch (err) {
    console.error('Failed to reload config:', err)
    toast.error(`Failed to reload configuration: ${err instanceof Error ? err.message : 'Unknown error'}`)
  }
}

function openAddModal() {
  editingServer.value = null
  showAddModal.value = true
}

function closeModal() {
  showAddModal.value = false
  editingServer.value = null
}

function handleServerSaved() {
  closeModal()
  loadServers()
}

function selectTool(tool: MCPTool) {
  selectedTool.value = tool
}

function handleViewLogs(server: MCPServer) {
  logsServer.value = server
  showLogsPanel.value = true
}

function closeLogsPanel() {
  showLogsPanel.value = false
  logsServer.value = null
}

function handleManageServer(server: MCPServer) {
  managingServer.value = server
  showServerManager.value = true
}

function closeServerManager() {
  showServerManager.value = false
  managingServer.value = null
}

function handleExecuteFromManager(tool: MCPTool) {
  selectedTool.value = tool
  closeServerManager()
  activeTab.value = 'tools'
}

function handleServerInstalled() {
  loadServers()
  activeTab.value = 'servers'
}

// Batch selection functions
function toggleServerSelection(name: string) {
  if (selectedServers.value.has(name)) {
    selectedServers.value.delete(name)
  } else {
    selectedServers.value.add(name)
  }
  // Force reactivity
  selectedServers.value = new Set(selectedServers.value)
}

function toggleAllServers() {
  if (allSelected.value) {
    selectedServers.value = new Set()
  } else {
    selectedServers.value = new Set(servers.value.map(s => s.name))
  }
}

function clearSelection() {
  selectedServers.value = new Set()
}

function toggleAllExpanded() {
  allExpanded.value = !allExpanded.value
}

// Batch operations
async function batchStartServers() {
  const toStart = [...selectedServers.value].filter(name =>
    !servers.value.find(s => s.name === name)?.running
  )

  if (toStart.length === 0) {
    toast.info('No stopped servers selected')
    return
  }

  batchOperating.value = true
  let successCount = 0
  let failCount = 0

  for (const name of toStart) {
    try {
      await startServer(name)
      successCount++
    } catch (err) {
      console.error(`Failed to start ${name}:`, err)
      failCount++
    }
  }

  await loadServers()
  batchOperating.value = false
  clearSelection()

  if (failCount === 0) {
    toast.success(`Started ${successCount} servers`)
  } else {
    toast.warning(`Started ${successCount}, failed ${failCount}`)
  }
}

async function batchStopServers() {
  const toStop = [...selectedServers.value].filter(name =>
    servers.value.find(s => s.name === name)?.running
  )

  if (toStop.length === 0) {
    toast.info('No running servers selected')
    return
  }

  batchOperating.value = true
  let successCount = 0
  let failCount = 0

  for (const name of toStop) {
    try {
      await stopServer(name)
      successCount++
    } catch (err) {
      console.error(`Failed to stop ${name}:`, err)
      failCount++
    }
  }

  await loadServers()
  batchOperating.value = false
  clearSelection()

  if (failCount === 0) {
    toast.success(`Stopped ${successCount} servers`)
  } else {
    toast.warning(`Stopped ${successCount}, failed ${failCount}`)
  }
}

async function batchRestartServers() {
  const toRestart = [...selectedServers.value]

  if (toRestart.length === 0) {
    toast.info('No servers selected')
    return
  }

  batchOperating.value = true
  let successCount = 0
  let failCount = 0

  for (const name of toRestart) {
    try {
      await restartServer(name)
      successCount++
    } catch (err) {
      console.error(`Failed to restart ${name}:`, err)
      failCount++
    }
  }

  await loadServers()
  batchOperating.value = false
  clearSelection()

  if (failCount === 0) {
    toast.success(`Restarted ${successCount} servers`)
  } else {
    toast.warning(`Restarted ${successCount}, failed ${failCount}`)
  }
}

onMounted(() => {
  loadServers()
  mcpStore.connectSSE()
})

onUnmounted(() => {
  mcpStore.disconnectSSE()
})
</script>

<template>
  <div class="mcp-view">
    <!-- Header -->
    <div class="view-header">
      <div>
        <h1>MCP SERVERS</h1>
        <p class="text-muted">Manage Model Context Protocol servers and tools</p>
      </div>
      <div class="header-actions">
        <button class="btn-ghost" @click="handleReloadConfig">
          <span class="material-symbols-outlined">refresh</span>
          RELOAD
        </button>
        <button class="btn-ghost" @click="handleSaveConfig">
          <span class="material-symbols-outlined">save</span>
          SAVE CONFIG
        </button>
        <button class="btn-cyber" @click="openAddModal">
          <span class="material-symbols-outlined">add</span>
          ADD SERVER
        </button>
      </div>
    </div>

    <!-- Stats -->
    <div class="stats-bar">
      <div class="stat">
        <span class="stat-value">{{ servers.length }}</span>
        <span class="stat-label">SERVERS</span>
      </div>
      <div class="stat">
        <span class="stat-value text-green">{{ runningCount }}</span>
        <span class="stat-label">RUNNING</span>
      </div>
      <div class="stat">
        <span class="stat-value text-cyan">{{ totalTools }}</span>
        <span class="stat-label">TOOLS</span>
      </div>
      <div class="stat">
        <span class="stat-value" :class="initialized ? 'text-green' : 'text-muted'">
          {{ initialized ? 'YES' : 'NO' }}
        </span>
        <span class="stat-label">INITIALIZED</span>
      </div>
      <div class="stat live-indicator">
        <span class="live-dot" :class="{ connected: mcpStore.sseConnected }"></span>
        <span class="stat-label">{{ mcpStore.sseConnected ? 'LIVE' : 'OFFLINE' }}</span>
      </div>
    </div>

    <!-- Tabs -->
    <div class="tabs">
      <button
        class="tab"
        :class="{ active: activeTab === 'servers' }"
        @click="activeTab = 'servers'"
      >
        <span class="material-symbols-outlined">dns</span>
        SERVERS
      </button>
      <button
        class="tab"
        :class="{ active: activeTab === 'tools' }"
        @click="activeTab = 'tools'"
      >
        <span class="material-symbols-outlined">build</span>
        TOOLS
      </button>
      <button
        class="tab"
        :class="{ active: activeTab === 'permissions' }"
        @click="activeTab = 'permissions'"
      >
        <span class="material-symbols-outlined">security</span>
        PERMISSIONS
      </button>
      <button
        class="tab"
        :class="{ active: activeTab === 'approvals' }"
        @click="activeTab = 'approvals'"
      >
        <span class="material-symbols-outlined">fact_check</span>
        APPROVALS
        <span v-if="mcpStore.pendingApprovalsCount > 0" class="tab-badge">
          {{ mcpStore.pendingApprovalsCount }}
        </span>
      </button>
      <button
        class="tab"
        :class="{ active: activeTab === 'tasks' }"
        @click="activeTab = 'tasks'"
      >
        <span class="material-symbols-outlined">task</span>
        TASKS
        <span v-if="mcpStore.activeTasksCount > 0" class="tab-badge active-task">
          {{ mcpStore.activeTasksCount }}
        </span>
      </button>
      <button
        class="tab"
        :class="{ active: activeTab === 'telemetry' }"
        @click="activeTab = 'telemetry'"
      >
        <span class="material-symbols-outlined">analytics</span>
        STATS
      </button>
      <button
        class="tab"
        :class="{ active: activeTab === 'settings' }"
        @click="activeTab = 'settings'"
      >
        <span class="material-symbols-outlined">settings</span>
        SETTINGS
      </button>
      <button
        class="tab"
        :class="{ active: activeTab === 'registry' }"
        @click="activeTab = 'registry'"
      >
        <span class="material-symbols-outlined">extension</span>
        REGISTRY
      </button>
    </div>

    <!-- Loading -->
    <div v-if="loading" class="loading-state">
      <span class="material-symbols-outlined spinning text-cyan">sync</span>
      <p class="text-muted">Loading servers...</p>
    </div>

    <!-- Error -->
    <HudCard v-else-if="error" class="error-state">
      <span class="material-symbols-outlined text-red">error</span>
      <p>{{ error }}</p>
      <button class="btn-cyber" @click="loadServers">Retry</button>
    </HudCard>

    <!-- Servers Tab -->
    <template v-else-if="activeTab === 'servers'">
      <div v-if="servers.length === 0" class="empty-state">
        <span class="material-symbols-outlined">extension_off</span>
        <p>No MCP servers configured</p>
        <button class="btn-cyber" @click="openAddModal">Add Your First Server</button>
      </div>

      <template v-else>
        <!-- Batch Action Toolbar -->
        <div class="batch-toolbar">
          <div class="batch-select">
            <button class="select-all-btn" @click="toggleAllServers">
              <span class="material-symbols-outlined">
                {{ allSelected ? 'check_box' : (hasSelection ? 'indeterminate_check_box' : 'check_box_outline_blank') }}
              </span>
              <span>{{ allSelected ? 'Deselect All' : 'Select All' }}</span>
            </button>
            <span v-if="hasSelection" class="selection-count">
              {{ selectedServers.size }} selected
            </span>
          </div>
          <div class="toolbar-right">
            <button class="expand-all-btn" @click="toggleAllExpanded">
              <span class="material-symbols-outlined">
                {{ allExpanded ? 'unfold_less' : 'unfold_more' }}
              </span>
              <span>{{ allExpanded ? '全部收起' : '全部展开' }}</span>
            </button>
            <template v-if="hasSelection">
              <button
                class="batch-btn start"
                :disabled="batchOperating || selectedStoppedCount === 0"
                @click="batchStartServers"
              >
                <span class="material-symbols-outlined">play_arrow</span>
                Start ({{ selectedStoppedCount }})
              </button>
              <button
                class="batch-btn stop"
                :disabled="batchOperating || selectedRunningCount === 0"
                @click="batchStopServers"
              >
                <span class="material-symbols-outlined">stop</span>
                Stop ({{ selectedRunningCount }})
              </button>
              <button
                class="batch-btn"
                :disabled="batchOperating"
                @click="batchRestartServers"
              >
                <span class="material-symbols-outlined">restart_alt</span>
                Restart All
              </button>
              <button class="batch-btn cancel" @click="clearSelection">
                <span class="material-symbols-outlined">close</span>
                Clear
              </button>
            </template>
            <div class="search-box">
              <span class="material-symbols-outlined">search</span>
              <input
                v-model="serverSearch"
                type="text"
                placeholder="搜索服务器..."
                class="search-input"
              />
              <button v-if="serverSearch" class="clear-btn" @click="serverSearch = ''">
                <span class="material-symbols-outlined">close</span>
              </button>
            </div>
          </div>
          <div v-if="batchOperating" class="batch-progress">
            <span class="material-symbols-outlined spinning">sync</span>
            <span>Processing...</span>
          </div>
        </div>

        <div v-if="filteredServers.length === 0" class="empty-state">
          <span class="material-symbols-outlined">search_off</span>
          <p>没有匹配的服务器</p>
          <button class="btn-ghost" @click="serverSearch = ''">清除搜索</button>
        </div>

        <div v-else class="servers-grid">
          <ServerCard
            v-for="server in filteredServers"
            :key="server.name"
            :server="server"
            :selectable="true"
            :selected="selectedServers.has(server.name)"
            :expanded="allExpanded"
            @start="handleStart"
            @stop="handleStop"
            @restart="handleRestart"
            @edit="handleEdit"
            @delete="handleDelete"
            @view-logs="handleViewLogs"
            @toggle-select="toggleServerSelection"
            @manage="handleManageServer"
          />
        </div>
      </template>
    </template>

    <!-- Tools Tab -->
    <template v-else-if="activeTab === 'tools'">
      <div class="tools-layout">
        <ToolsBrowser
          :servers="servers"
          :selected-tool="selectedTool"
          @select="selectTool"
        />
        <ToolExecutor
          v-if="selectedTool"
          :tool="selectedTool"
          @close="selectedTool = null"
        />
        <div v-else class="no-tool-selected">
          <span class="material-symbols-outlined">touch_app</span>
          <p>Select a tool to execute</p>
        </div>
      </div>
    </template>

    <!-- Registry Tab -->
    <template v-else-if="activeTab === 'registry'">
      <HudCard class="registry-card">
        <McpRegistry
          :installed-servers="installedServerNames"
          @installed="handleServerInstalled"
        />
      </HudCard>
    </template>

    <!-- Permissions Tab -->
    <template v-else-if="activeTab === 'permissions'">
      <HudCard class="permissions-card">
        <McpPermissions />
      </HudCard>
    </template>

    <!-- Approvals Tab -->
    <template v-else-if="activeTab === 'approvals'">
      <HudCard class="approvals-card">
        <McpApprovals />
      </HudCard>
    </template>

    <!-- Tasks Tab -->
    <template v-else-if="activeTab === 'tasks'">
      <HudCard class="tasks-card">
        <McpTasks />
      </HudCard>
    </template>

    <!-- Telemetry Tab -->
    <template v-else-if="activeTab === 'telemetry'">
      <HudCard class="telemetry-card">
        <McpTelemetry />
      </HudCard>
    </template>

    <!-- Settings Tab -->
    <template v-else-if="activeTab === 'settings'">
      <HudCard class="settings-card">
        <McpSettings @close="activeTab = 'servers'" />
      </HudCard>
    </template>

    <!-- Add/Edit Modal -->
    <AddServerModal
      v-if="showAddModal"
      :server="editingServer"
      @close="closeModal"
      @saved="handleServerSaved"
    />

    <!-- Server Logs Panel -->
    <ServerLogs
      :server="logsServer"
      :visible="showLogsPanel"
      @close="closeLogsPanel"
    />

    <!-- Server Tools Manager Panel -->
    <Teleport to="body">
      <div v-if="showServerManager && managingServer" class="server-manager-overlay" @click.self="closeServerManager">
        <div class="server-manager-container">
          <ServerToolsManager
            :server="managingServer"
            @close="closeServerManager"
            @execute="handleExecuteFromManager"
          />
        </div>
      </div>
    </Teleport>

    <!-- Delete Confirmation -->
    <ConfirmDialog
      :visible="showDeleteConfirm"
      title="Delete Server"
      :message="`Delete server &quot;${serverToDelete}&quot;? This cannot be undone.`"
      confirm-text="Delete"
      cancel-text="Cancel"
      variant="danger"
      @confirm="confirmDelete"
      @update:visible="showDeleteConfirm = $event"
    />
  </div>
</template>

<style scoped>
.mcp-view {
  padding: 0;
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

.btn-ghost .material-symbols-outlined {
  font-size: 16px;
}

.stats-bar {
  display: flex;
  gap: 32px;
  padding: 16px 24px;
  background: var(--bg-panel);
  border: var(--border-base);
  margin-bottom: 24px;
}

.stat {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.stat-value {
  font-size: 1.5rem;
  font-weight: 700;
}

.stat-label {
  font-size: 0.7rem;
  color: var(--c-text-muted);
  letter-spacing: 0.05em;
}

/* Live Indicator */
.live-indicator {
  flex-direction: row;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.live-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--c-text-muted);
  transition: all 0.3s ease;
}

.live-dot.connected {
  background: var(--c-secondary);
  box-shadow: 0 0 8px var(--c-secondary);
  animation: pulse-glow 2s ease-in-out infinite;
}

@keyframes pulse-glow {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.6; }
}

.tabs {
  display: flex;
  gap: 4px;
  margin-bottom: 24px;
}

.tab {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 10px 20px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.tab:hover {
  background: var(--c-primary-dim);
}

.tab.active {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.tab .material-symbols-outlined {
  font-size: 18px;
}

/* Tab Badge */
.tab-badge {
  font-size: 0.65rem;
  padding: 2px 6px;
  border-radius: 10px;
  background: var(--c-alert);
  color: #fff;
  font-weight: 600;
  min-width: 18px;
  text-align: center;
}

.tab-badge.active-task {
  background: var(--c-primary);
}

.loading-state,
.error-state,
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 60px 20px;
  text-align: center;
}

.loading-state .material-symbols-outlined,
.error-state .material-symbols-outlined,
.empty-state .material-symbols-outlined {
  font-size: 48px;
  margin-bottom: 16px;
}

.empty-state .material-symbols-outlined {
  color: var(--c-text-muted);
}

.servers-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(400px, 1fr));
  gap: 16px;
}

/* Batch Toolbar */
.batch-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px;
  background: var(--bg-panel);
  border: var(--border-base);
  margin-bottom: 16px;
  gap: 16px;
}

.batch-select {
  display: flex;
  align-items: center;
  gap: 12px;
}

.search-box {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 12px;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  min-width: 200px;
}

.search-box .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-text-muted);
}

.search-box .search-input {
  flex: 1;
  padding: 8px 0;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  font-size: 0.85rem;
}

.search-box .search-input:focus {
  outline: none;
}

.search-box .search-input::placeholder {
  color: var(--c-text-muted);
}

.search-box .clear-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 2px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.2s ease;
}

.search-box .clear-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.search-box .clear-btn .material-symbols-outlined {
  font-size: 16px;
}

.toolbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.expand-all-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  background: transparent;
  border: 1px solid var(--c-border);
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.expand-all-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.expand-all-btn .material-symbols-outlined {
  font-size: 18px;
}

.select-all-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  background: transparent;
  border: 1px solid var(--c-border);
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.select-all-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.select-all-btn .material-symbols-outlined {
  font-size: 20px;
}

.selection-count {
  font-size: 0.8rem;
  color: var(--c-primary);
  padding: 4px 8px;
  background: var(--c-primary-dim);
  border-radius: 4px;
}

.batch-actions {
  display: flex;
  gap: 8px;
}

.batch-btn {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 12px;
  background: transparent;
  border: 1px solid var(--c-border);
  color: var(--c-text-muted);
  font-size: 0.75rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.batch-btn:hover:not(:disabled) {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.batch-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.batch-btn.start {
  border-color: var(--c-secondary);
  color: var(--c-secondary);
}

.batch-btn.start:hover:not(:disabled) {
  background: rgba(0, 255, 150, 0.15);
}

.batch-btn.stop {
  border-color: var(--c-alert);
  color: var(--c-alert);
}

.batch-btn.stop:hover:not(:disabled) {
  background: rgba(255, 62, 62, 0.15);
}

.batch-btn.cancel {
  border-color: var(--c-text-muted);
}

.batch-btn .material-symbols-outlined {
  font-size: 16px;
}

.batch-progress {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.8rem;
  color: var(--c-primary);
}

.tools-layout {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 20px;
  min-height: 500px;
}

.no-tool-selected {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  background: var(--bg-panel);
  border: var(--border-base);
  color: var(--c-text-muted);
}

.no-tool-selected .material-symbols-outlined {
  font-size: 48px;
  margin-bottom: 12px;
}

.settings-card {
  max-width: 800px;
}

.registry-card,
.telemetry-card,
.permissions-card,
.approvals-card,
.tasks-card {
  max-width: 1200px;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* Server Manager Overlay */
.server-manager-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.75);
  backdrop-filter: blur(4px);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
  padding: 20px;
}

.server-manager-container {
  width: 100%;
  max-width: 700px;
  height: 80vh;
  max-height: 600px;
  background: var(--bg-card, #1a1a2e);
  border-radius: 12px;
  box-shadow: 0 16px 48px rgba(0, 0, 0, 0.5);
  animation: slideIn 0.2s ease-out;
}

@keyframes slideIn {
  from {
    opacity: 0;
    transform: translateY(-20px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}
</style>
