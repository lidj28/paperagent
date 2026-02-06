<script setup lang="ts">
/**
 * MCP Permissions Manager Component
 * View and configure tool call permissions
 */
import { ref, onMounted, computed } from 'vue'
import { useToast } from '@/composables/useToast'
import * as mcpApi from '@/api/mcp'

const toast = useToast()

// State
const loading = ref(true)
const permissions = ref<Record<string, Record<string, string>>>({})
const defaultPermission = ref<mcpApi.ToolPermission>('ask')
const tools = ref<mcpApi.MCPTool[]>([])
const servers = ref<mcpApi.MCPServer[]>([])

// Filters
const selectedServer = ref<string>('all')
const searchQuery = ref('')

// Permission options
const permissionOptions = [
  { value: 'auto', label: '自动', icon: 'check_circle', color: 'green', desc: '自动执行' },
  { value: 'ask', label: '询问', icon: 'help', color: 'yellow', desc: '每次询问' },
  { value: 'deny', label: '禁止', icon: 'block', color: 'red', desc: '禁止调用' },
]

// Computed
const filteredTools = computed(() => {
  let result = tools.value

  // Filter by server
  if (selectedServer.value !== 'all') {
    result = result.filter(t => t.server === selectedServer.value)
  }

  // Filter by search
  if (searchQuery.value) {
    const query = searchQuery.value.toLowerCase()
    result = result.filter(t =>
      t.name.toLowerCase().includes(query) ||
      t.description?.toLowerCase().includes(query)
    )
  }

  return result
})

const serverOptions = computed(() => {
  const opts = [{ value: 'all', label: '全部服务器' }]
  for (const server of servers.value) {
    opts.push({ value: server.name, label: server.name })
  }
  return opts
})

// Get permission for a tool
function getPermission(serverName: string, toolName: string): string {
  return permissions.value[serverName]?.[toolName] || defaultPermission.value
}

// Load data
async function loadData() {
  loading.value = true
  try {
    const [permResult, toolsResult, serversResult] = await Promise.all([
      mcpApi.getPermissionsConfig(),
      mcpApi.listTools(),
      mcpApi.listServers(),
    ])

    const permConfig = permResult as mcpApi.PermissionsConfig & {
      permissions?: Record<string, Record<string, string>>
      default?: mcpApi.ToolPermission
      servers?: Record<string, Record<string, string>>
    }
    permissions.value =
      permConfig.server_permissions ||
      permConfig.permissions ||
      permConfig.servers ||
      {}
    defaultPermission.value =
      permConfig.default_permission ||
      permConfig.default ||
      'ask'
    tools.value = toolsResult.tools
    servers.value = serversResult.servers
  } catch (e) {
    console.error('Failed to load permissions:', e)
    toast.error('加载权限配置失败')
  } finally {
    loading.value = false
  }
}

// Set permission
async function setPermission(serverName: string, toolName: string, permission: string) {
  try {
    await mcpApi.setToolPermission(serverName, toolName, permission)

    // Update local state
    if (!permissions.value[serverName]) {
      permissions.value[serverName] = {}
    }
    permissions.value[serverName][toolName] = permission

    toast.success(`已设置 ${toolName} 权限为 ${getPermissionLabel(permission)}`)
  } catch (e) {
    console.error('Failed to set permission:', e)
    toast.error('设置权限失败')
  }
}

// Reset permission
async function resetPermission(serverName: string, toolName: string) {
  try {
    await mcpApi.removeToolPermission(serverName, toolName)

    // Update local state
    if (permissions.value[serverName]) {
      delete permissions.value[serverName][toolName]
    }

    toast.success(`已重置 ${toolName} 权限`)
  } catch (e) {
    console.error('Failed to reset permission:', e)
    toast.error('重置权限失败')
  }
}

function getPermissionLabel(permission: string): string {
  return permissionOptions.find(o => o.value === permission)?.label || permission
}

function getPermissionIcon(permission: string): string {
  return permissionOptions.find(o => o.value === permission)?.icon || 'help'
}

function getPermissionColor(permission: string): string {
  return permissionOptions.find(o => o.value === permission)?.color || 'gray'
}

// Extract original tool name from MCP tool name
function extractToolName(fullName: string): string {
  const match = fullName.match(/^mcp__(.+?)__(.+)$/)
  return match ? match[2] : fullName
}

onMounted(loadData)
</script>

<template>
  <div class="mcp-permissions">
    <div class="permissions-header">
      <h3>工具权限管理</h3>
      <p class="header-desc">控制 MCP 工具的调用权限</p>
    </div>

    <!-- Filters -->
    <div class="filters">
      <div class="filter-item">
        <select v-model="selectedServer" class="select-input">
          <option v-for="opt in serverOptions" :key="opt.value" :value="opt.value">
            {{ opt.label }}
          </option>
        </select>
      </div>
      <div class="filter-item search">
        <span class="material-symbols-outlined">search</span>
        <input
          v-model="searchQuery"
          type="text"
          placeholder="搜索工具..."
          class="search-input"
        />
      </div>
      <button class="btn-ghost" @click="loadData">
        <span class="material-symbols-outlined">refresh</span>
      </button>
    </div>

    <!-- Loading -->
    <div v-if="loading" class="loading-state">
      <span class="material-symbols-outlined spinning">sync</span>
      <p>加载中...</p>
    </div>

    <!-- Empty State -->
    <div v-else-if="filteredTools.length === 0" class="empty-state">
      <span class="material-symbols-outlined">policy</span>
      <p>没有找到工具</p>
    </div>

    <!-- Tools List -->
    <div v-else class="tools-list">
      <div
        v-for="tool in filteredTools"
        :key="tool.name"
        class="tool-item"
      >
        <div class="tool-info">
          <div class="tool-name">
            <span class="name">{{ extractToolName(tool.name) }}</span>
            <span class="server-badge">{{ tool.server }}</span>
          </div>
          <p class="tool-desc">{{ tool.description || '无描述' }}</p>
        </div>

        <div class="permission-selector">
          <button
            v-for="opt in permissionOptions"
            :key="opt.value"
            class="perm-btn"
            :class="{
              active: getPermission(tool.server!, extractToolName(tool.name)) === opt.value,
              [opt.color]: true
            }"
            :title="opt.desc"
            @click="setPermission(tool.server!, extractToolName(tool.name), opt.value)"
          >
            <span class="material-symbols-outlined">{{ opt.icon }}</span>
            <span class="label">{{ opt.label }}</span>
          </button>
        </div>
      </div>
    </div>

    <!-- Legend -->
    <div class="legend">
      <div v-for="opt in permissionOptions" :key="opt.value" class="legend-item">
        <span class="material-symbols-outlined" :class="opt.color">{{ opt.icon }}</span>
        <span class="legend-label">{{ opt.label }}</span>
        <span class="legend-desc">{{ opt.desc }}</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.mcp-permissions {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.permissions-header {
  margin-bottom: 20px;
}

.permissions-header h3 {
  margin: 0 0 4px 0;
  font-size: 1.1rem;
  color: var(--c-text-main);
}

.header-desc {
  margin: 0;
  font-size: 0.85rem;
  color: var(--c-text-muted);
}

/* Filters */
.filters {
  display: flex;
  gap: 12px;
  margin-bottom: 20px;
}

.filter-item {
  display: flex;
  align-items: center;
}

.filter-item.search {
  flex: 1;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  padding: 0 12px;
}

.filter-item.search .material-symbols-outlined {
  font-size: 20px;
  color: var(--c-text-muted);
}

.search-input {
  flex: 1;
  padding: 8px 10px;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  font-size: 0.9rem;
}

.search-input:focus {
  outline: none;
}

.select-input {
  padding: 8px 12px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-main);
  font-size: 0.9rem;
  min-width: 150px;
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

.btn-ghost:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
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

/* Tools List */
.tools-list {
  flex: 1;
  overflow-y: auto;
}

.tool-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 16px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  margin-bottom: 10px;
}

.tool-info {
  flex: 1;
  min-width: 0;
}

.tool-name {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}

.tool-name .name {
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

.tool-desc {
  margin: 0;
  font-size: 0.8rem;
  color: var(--c-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* Permission Selector */
.permission-selector {
  display: flex;
  gap: 6px;
}

.perm-btn {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 12px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.perm-btn .material-symbols-outlined {
  font-size: 16px;
}

.perm-btn:hover {
  background: rgba(255, 255, 255, 0.05);
}

.perm-btn.active.green {
  background: rgba(34, 197, 94, 0.15);
  border-color: rgb(34, 197, 94);
  color: rgb(34, 197, 94);
}

.perm-btn.active.yellow {
  background: rgba(234, 179, 8, 0.15);
  border-color: rgb(234, 179, 8);
  color: rgb(234, 179, 8);
}

.perm-btn.active.red {
  background: rgba(239, 68, 68, 0.15);
  border-color: rgb(239, 68, 68);
  color: rgb(239, 68, 68);
}

/* Legend */
.legend {
  display: flex;
  gap: 24px;
  padding: 16px;
  margin-top: 16px;
  border-top: 1px solid var(--c-border);
}

.legend-item {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.8rem;
}

.legend-item .material-symbols-outlined {
  font-size: 18px;
}

.legend-item .green { color: rgb(34, 197, 94); }
.legend-item .yellow { color: rgb(234, 179, 8); }
.legend-item .red { color: rgb(239, 68, 68); }

.legend-label {
  font-weight: 500;
  color: var(--c-text-main);
}

.legend-desc {
  color: var(--c-text-muted);
}
</style>
