<script setup lang="ts">
/**
 * MCP Manager Component
 * Orchestrates MCP server management with backend API integration
 */
import { ref, computed, onMounted } from 'vue'
import { useMcpStore } from '@/stores/mcp'
import ServerCard from './ServerCard.vue'
import AddServerModal from './AddServerModal.vue'
import ServerLogs from './ServerLogs.vue'
import ToolsBrowser from './ToolsBrowser.vue'
import ToolExecutor from './ToolExecutor.vue'
import type { MCPServer, MCPTool, MCPResource } from '@/api/mcp'
import { listServerResources, readServerResource } from '@/api/mcp'

// Store
const mcpStore = useMcpStore()

// UI State
const showAddModal = ref(false)
const showLogsModal = ref(false)
const selectedServer = ref<MCPServer | null>(null)
const selectedTool = ref<MCPTool | null>(null)
const activeTab = ref<'servers' | 'tools' | 'resources'>('servers')

// Resources state
const resources = ref<MCPResource[]>([])
const resourcesLoading = ref(false)
const selectedResourceServer = ref('')
const selectedResourceContent = ref<unknown>(null)
const selectedResourceUri = ref('')
const resourceContentLoading = ref(false)

// Computed
const servers = computed(() => mcpStore.servers)
const loading = computed(() => mcpStore.loading)
const error = computed(() => mcpStore.error)
const serverCount = computed(() => mcpStore.serverCount)
const toolCount = computed(() => mcpStore.toolCount)
const runningCount = computed(() => mcpStore.runningServers.length)
const runningServers = computed(() => mcpStore.runningServers)

// Initialize on mount
onMounted(async () => {
  await mcpStore.initialize()
})

// Server actions
async function handleStartServer(name: string) {
  await mcpStore.startServer(name)
}

async function handleStopServer(name: string) {
  await mcpStore.stopServer(name)
}

async function handleRestartServer(name: string) {
  await mcpStore.restartServer(name)
}

async function handleDeleteServer(name: string) {
  if (confirm(`确定要删除服务器 "${name}" 吗？`)) {
    await mcpStore.deleteServer(name)
  }
}

function handleEditServer(server: MCPServer) {
  selectedServer.value = server
  showAddModal.value = true
}

function handleViewLogs(server: MCPServer) {
  selectedServer.value = server
  showLogsModal.value = true
}

async function handleModalSaved() {
  showAddModal.value = false
  await mcpStore.initialize()
}

function handleSelectTool(tool: MCPTool) {
  selectedTool.value = tool
}

function handleOpenAddModal() {
  selectedServer.value = null
  showAddModal.value = true
}

async function handleRefresh() {
  await mcpStore.initialize()
}

async function handleSaveConfig() {
  await mcpStore.saveConfig()
}

// Resources actions
async function handleLoadResources(serverName: string) {
  selectedResourceServer.value = serverName
  selectedResourceContent.value = null
  selectedResourceUri.value = ''
  resourcesLoading.value = true
  try {
    const result = await listServerResources(serverName)
    resources.value = result.resources
  } catch (err) {
    console.error('Failed to load resources:', err)
    resources.value = []
  } finally {
    resourcesLoading.value = false
  }
}

async function handleReadResource(uri: string) {
  if (!selectedResourceServer.value) return
  selectedResourceUri.value = uri
  resourceContentLoading.value = true
  try {
    const result = await readServerResource(selectedResourceServer.value, uri)
    selectedResourceContent.value = result.content
  } catch (err) {
    console.error('Failed to read resource:', err)
    selectedResourceContent.value = `Error: ${err instanceof Error ? err.message : 'Unknown error'}`
  } finally {
    resourceContentLoading.value = false
  }
}
</script>

<template>
  <div class="mcp-manager">
    <!-- Header -->
    <div class="manager-header">
      <div class="header-left">
        <h1>MCP 服务器管理</h1>
        <div class="stats">
          <span class="stat">
            <span class="material-symbols-outlined">dns</span>
            {{ serverCount }} 服务器
          </span>
          <span class="stat running">
            <span class="material-symbols-outlined">play_circle</span>
            {{ runningCount }} 运行中
          </span>
          <span class="stat">
            <span class="material-symbols-outlined">build</span>
            {{ toolCount }} 工具
          </span>
        </div>
      </div>
      <div class="header-actions">
        <button class="btn-ghost" @click="handleRefresh" :disabled="loading">
          <span class="material-symbols-outlined" :class="{ spinning: loading }">refresh</span>
          刷新
        </button>
        <button class="btn-ghost" @click="handleSaveConfig">
          <span class="material-symbols-outlined">save</span>
          保存配置
        </button>
        <button class="btn-primary" @click="handleOpenAddModal">
          <span class="material-symbols-outlined">add</span>
          添加服务器
        </button>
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
        服务器
      </button>
      <button
        class="tab"
        :class="{ active: activeTab === 'tools' }"
        @click="activeTab = 'tools'"
      >
        <span class="material-symbols-outlined">build</span>
        工具
        <span v-if="toolCount" class="tab-badge">{{ toolCount }}</span>
      </button>
      <button
        class="tab"
        :class="{ active: activeTab === 'resources' }"
        @click="activeTab = 'resources'"
      >
        <span class="material-symbols-outlined">folder_open</span>
        资源
      </button>
    </div>

    <!-- Error Display -->
    <div v-if="error" class="error-banner">
      <span class="material-symbols-outlined">error</span>
      <span>{{ error }}</span>
      <button @click="mcpStore.clearError()">
        <span class="material-symbols-outlined">close</span>
      </button>
    </div>

    <!-- Loading -->
    <div v-if="loading && servers.length === 0" class="loading-state">
      <span class="material-symbols-outlined spinning">sync</span>
      <span>加载中...</span>
    </div>

    <!-- Servers Tab -->
    <div v-else-if="activeTab === 'servers'" class="servers-grid">
      <template v-if="servers.length > 0">
        <ServerCard
          v-for="server in servers"
          :key="server.name"
          :server="server"
          @start="handleStartServer"
          @stop="handleStopServer"
          @restart="handleRestartServer"
          @edit="handleEditServer"
          @delete="handleDeleteServer"
          @view-logs="handleViewLogs"
        />
      </template>
      <div v-else class="empty-state">
        <span class="material-symbols-outlined">dns</span>
        <h3>没有 MCP 服务器</h3>
        <p>添加一个 MCP 服务器来扩展 AI 能力</p>
        <button class="btn-primary" @click="handleOpenAddModal">
          <span class="material-symbols-outlined">add</span>
          添加服务器
        </button>
      </div>
    </div>

    <!-- Tools Tab -->
    <div v-else-if="activeTab === 'tools'" class="tools-container">
      <div class="tools-layout">
        <ToolsBrowser :servers="servers" :selected-tool="selectedTool" @select="handleSelectTool" />
        <ToolExecutor v-if="selectedTool" :tool="selectedTool" @close="selectedTool = null" />
        <div v-else class="tool-placeholder">
          <span class="material-symbols-outlined">touch_app</span>
          <p>选择一个工具来执行</p>
        </div>
      </div>
    </div>

    <!-- Resources Tab -->
    <div v-else-if="activeTab === 'resources'" class="resources-container">
      <div class="resources-sidebar">
        <h3>选择服务器</h3>
        <div v-if="runningServers.length === 0" class="no-servers">
          没有运行中的服务器
        </div>
        <button
          v-for="server in runningServers"
          :key="server.name"
          class="server-btn"
          :class="{ active: selectedResourceServer === server.name }"
          @click="handleLoadResources(server.name)"
        >
          <span class="material-symbols-outlined">dns</span>
          {{ server.name }}
        </button>
      </div>
      <div class="resources-main">
        <div v-if="!selectedResourceServer" class="resources-empty">
          <span class="material-symbols-outlined">folder_open</span>
          <p>选择一个服务器来浏览资源</p>
        </div>
        <div v-else-if="resourcesLoading" class="resources-loading">
          <span class="material-symbols-outlined spinning">sync</span>
          加载中...
        </div>
        <div v-else-if="resources.length === 0" class="resources-empty">
          <span class="material-symbols-outlined">folder_off</span>
          <p>该服务器没有可用资源</p>
        </div>
        <div v-else class="resources-list">
          <div
            v-for="resource in resources"
            :key="resource.uri"
            class="resource-item"
            :class="{ active: selectedResourceUri === resource.uri }"
            @click="handleReadResource(resource.uri)"
          >
            <span class="material-symbols-outlined">description</span>
            <div class="resource-info">
              <span class="resource-name">{{ resource.name }}</span>
              <span class="resource-uri">{{ resource.uri }}</span>
              <span v-if="resource.description" class="resource-desc">{{ resource.description }}</span>
            </div>
            <span v-if="resource.mime_type" class="mime-badge">{{ resource.mime_type }}</span>
          </div>
        </div>
      </div>
      <div v-if="selectedResourceContent !== null" class="resource-content">
        <div class="content-header">
          <h4>{{ selectedResourceUri }}</h4>
          <button class="close-btn" @click="selectedResourceContent = null">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>
        <div v-if="resourceContentLoading" class="content-loading">
          <span class="material-symbols-outlined spinning">sync</span>
        </div>
        <pre v-else class="content-body">{{ typeof selectedResourceContent === 'string' ? selectedResourceContent : JSON.stringify(selectedResourceContent, null, 2) }}</pre>
      </div>
    </div>

    <!-- Add/Edit Server Modal -->
    <AddServerModal
      v-if="showAddModal"
      :server="selectedServer"
      @close="showAddModal = false"
      @saved="handleModalSaved"
    />

    <!-- Logs Modal -->
    <ServerLogs
      v-if="showLogsModal && selectedServer"
      :server="selectedServer"
      :visible="showLogsModal"
      @close="showLogsModal = false"
    />
  </div>
</template>

<style scoped>
.mcp-manager {
  padding: 24px;
  max-width: 1400px;
  margin: 0 auto;
}

/* Header */
.manager-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 24px;
}

.header-left h1 {
  font-size: 1.5rem;
  font-weight: 600;
  color: var(--c-text-main);
  margin: 0 0 12px 0;
}

.stats {
  display: flex;
  gap: 16px;
}

.stat {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.85rem;
  color: var(--c-text-muted);
}

.stat .material-symbols-outlined {
  font-size: 18px;
}

.stat.running {
  color: var(--c-secondary);
}

.header-actions {
  display: flex;
  gap: 12px;
}

/* Buttons */
.btn-ghost {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 8px;
  color: var(--c-text-muted);
  font-size: 0.85rem;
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

.btn-primary {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 20px;
  background: var(--c-primary);
  border: none;
  border-radius: 8px;
  color: var(--bg-main);
  font-size: 0.85rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-primary:hover {
  opacity: 0.9;
}

/* Tabs */
.tabs {
  display: flex;
  gap: 4px;
  margin-bottom: 24px;
  padding: 4px;
  background: var(--bg-panel);
  border-radius: 10px;
  width: fit-content;
}

.tab {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 10px 20px;
  background: transparent;
  border: none;
  border-radius: 8px;
  color: var(--c-text-muted);
  font-size: 0.85rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.tab:hover {
  color: var(--c-text-main);
}

.tab.active {
  background: var(--c-primary);
  color: var(--bg-main);
}

.tab .material-symbols-outlined {
  font-size: 18px;
}

/* Error Banner */
.error-banner {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 16px;
  background: rgba(255, 62, 62, 0.1);
  border: 1px solid rgba(255, 62, 62, 0.3);
  border-radius: 8px;
  margin-bottom: 24px;
  color: var(--c-alert);
}

.error-banner .material-symbols-outlined {
  font-size: 20px;
}

.error-banner button {
  margin-left: auto;
  background: none;
  border: none;
  color: var(--c-alert);
  cursor: pointer;
  padding: 4px;
}

/* Loading State */
.loading-state {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 60px;
  color: var(--c-text-muted);
}

/* Servers Grid */
.servers-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(400px, 1fr));
  gap: 20px;
}

/* Tools Container */
.tools-container {
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  padding: 20px;
}

.tools-layout {
  display: grid;
  grid-template-columns: 350px 1fr;
  gap: 20px;
  min-height: 500px;
}

.tool-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  background: var(--bg-main);
  border: 1px dashed var(--c-border);
  border-radius: 8px;
  color: var(--c-text-muted);
}

.tool-placeholder .material-symbols-outlined {
  font-size: 48px;
  margin-bottom: 12px;
  opacity: 0.5;
}

/* Resources Container */
.resources-container {
  display: grid;
  grid-template-columns: 200px 1fr 400px;
  gap: 20px;
  min-height: 500px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  padding: 20px;
}

.resources-sidebar {
  border-right: 1px solid var(--c-border);
  padding-right: 20px;
}

.resources-sidebar h3 {
  font-size: 0.8rem;
  color: var(--c-text-muted);
  margin: 0 0 12px 0;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.no-servers {
  font-size: 0.85rem;
  color: var(--c-text-muted);
  text-align: center;
  padding: 20px 0;
}

.server-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 10px 12px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  font-size: 0.85rem;
  cursor: pointer;
  margin-bottom: 8px;
  transition: all 0.15s ease;
}

.server-btn:hover {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.server-btn.active {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.server-btn .material-symbols-outlined {
  font-size: 18px;
}

.resources-main {
  overflow-y: auto;
}

.resources-empty,
.resources-loading {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  color: var(--c-text-muted);
}

.resources-empty .material-symbols-outlined,
.resources-loading .material-symbols-outlined {
  font-size: 48px;
  margin-bottom: 12px;
  opacity: 0.5;
}

.resources-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.resource-item {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 12px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.resource-item:hover {
  border-color: var(--c-primary);
}

.resource-item.active {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.resource-item .material-symbols-outlined {
  font-size: 20px;
  color: var(--c-primary);
  margin-top: 2px;
}

.resource-info {
  flex: 1;
  min-width: 0;
}

.resource-name {
  display: block;
  font-size: 0.9rem;
  font-weight: 500;
  color: var(--c-text-main);
}

.resource-uri {
  display: block;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  font-family: monospace;
  margin-top: 2px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.resource-desc {
  display: block;
  font-size: 0.8rem;
  color: var(--c-text-muted);
  margin-top: 4px;
}

.mime-badge {
  font-size: 0.65rem;
  padding: 2px 6px;
  background: rgba(0, 0, 0, 0.3);
  border-radius: 4px;
  color: var(--c-text-muted);
}

.resource-content {
  border-left: 1px solid var(--c-border);
  padding-left: 20px;
  display: flex;
  flex-direction: column;
}

.content-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}

.content-header h4 {
  margin: 0;
  font-size: 0.85rem;
  font-family: monospace;
  color: var(--c-text-main);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.content-header .close-btn {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  padding: 4px;
}

.content-header .close-btn:hover {
  color: var(--c-alert);
}

.content-loading {
  display: flex;
  align-items: center;
  justify-content: center;
  flex: 1;
  color: var(--c-text-muted);
}

.content-body {
  flex: 1;
  margin: 0;
  padding: 12px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  font-size: 0.8rem;
  font-family: 'Fira Code', monospace;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-all;
}

.tab-badge {
  font-size: 0.65rem;
  padding: 2px 6px;
  background: var(--c-primary);
  color: var(--bg-main);
  border-radius: 10px;
  margin-left: 4px;
}

.tab.active .tab-badge {
  background: var(--bg-main);
  color: var(--c-primary);
}

/* Empty State */
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 60px 20px;
  background: var(--bg-panel);
  border: 1px dashed var(--c-border);
  border-radius: 12px;
  text-align: center;
  grid-column: 1 / -1;
}

.empty-state .material-symbols-outlined {
  font-size: 48px;
  color: var(--c-primary);
  margin-bottom: 16px;
}

.empty-state h3 {
  margin: 0 0 8px 0;
  font-size: 1.1rem;
  color: var(--c-text-main);
}

.empty-state p {
  margin: 0 0 20px 0;
  color: var(--c-text-muted);
  font-size: 0.9rem;
}

/* Spinning animation */
.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* Responsive */
@media (max-width: 768px) {
  .manager-header {
    flex-direction: column;
    gap: 16px;
  }
  
  .servers-grid {
    grid-template-columns: 1fr;
  }
}
</style>
