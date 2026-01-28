<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import HudCard from '@/components/common/HudCard.vue'
import ServerCard from '@/components/mcp/ServerCard.vue'
import AddServerModal from '@/components/mcp/AddServerModal.vue'
import ToolsBrowser from '@/components/mcp/ToolsBrowser.vue'
import ToolExecutor from '@/components/mcp/ToolExecutor.vue'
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

const loading = ref(true)
const error = ref<string | null>(null)
const servers = ref<MCPServer[]>([])
const initialized = ref(false)

const showAddModal = ref(false)
const editingServer = ref<MCPServer | null>(null)
const selectedTool = ref<MCPTool | null>(null)

const activeTab = ref<'servers' | 'tools'>('servers')

// Computed
const runningCount = computed(() => servers.value.filter(s => s.running).value?.length ?? 0)
const totalTools = computed(() => servers.value.reduce((sum, s) => sum + (s.tools?.length ?? 0), 0))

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
  } catch (err) {
    console.error('Failed to start server:', err)
  }
}

async function handleStop(name: string) {
  try {
    await stopServer(name)
    await loadServers()
  } catch (err) {
    console.error('Failed to stop server:', err)
  }
}

async function handleRestart(name: string) {
  try {
    await restartServer(name)
    await loadServers()
  } catch (err) {
    console.error('Failed to restart server:', err)
  }
}

async function handleDelete(name: string) {
  if (!confirm(`Delete server "${name}"? This cannot be undone.`)) return
  try {
    await deleteServer(name)
    await loadServers()
  } catch (err) {
    console.error('Failed to delete server:', err)
  }
}

function handleEdit(server: MCPServer) {
  editingServer.value = server
  showAddModal.value = true
}

async function handleSaveConfig() {
  try {
    await saveConfig()
    alert('Configuration saved successfully')
  } catch (err) {
    console.error('Failed to save config:', err)
  }
}

async function handleReloadConfig() {
  try {
    const result = await reloadConfig()
    servers.value = result.servers
    alert('Configuration reloaded successfully')
  } catch (err) {
    console.error('Failed to reload config:', err)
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

onMounted(loadServers)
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

      <div v-else class="servers-grid">
        <ServerCard
          v-for="server in servers"
          :key="server.name"
          :server="server"
          @start="handleStart"
          @stop="handleStop"
          @restart="handleRestart"
          @edit="handleEdit"
          @delete="handleDelete"
        />
      </div>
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

    <!-- Add/Edit Modal -->
    <AddServerModal
      v-if="showAddModal"
      :server="editingServer"
      @close="closeModal"
      @saved="handleServerSaved"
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

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
