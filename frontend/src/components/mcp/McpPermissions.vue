<script setup lang="ts">
/**
 * MCP Permissions Manager Component
 * View and configure tool call permissions
 */
import { ref, onMounted, onUnmounted, computed, watch } from 'vue'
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

// Collapsed state for servers
const collapsedServers = ref<Set<string>>(new Set())

// Permission options
const permissionOptions = [
  { value: 'auto', label: '自动', icon: 'check_circle', color: 'green', desc: '自动执行' },
  { value: 'ask', label: '询问', icon: 'help', color: 'yellow', desc: '每次询问' },
  { value: 'deny', label: '禁止', icon: 'block', color: 'red', desc: '禁止调用' },
]

// Group tools by server
interface ServerWithTools {
  name: string
  running: boolean
  tools: mcpApi.MCPTool[]
}

const serversWithTools = computed<ServerWithTools[]>(() => {
  const query = searchQuery.value.toLowerCase().trim()

  // Get unique server names from tools
  const serverMap = new Map<string, mcpApi.MCPTool[]>()
  for (const tool of tools.value) {
    const serverName = tool.server || 'unknown'
    if (!serverMap.has(serverName)) {
      serverMap.set(serverName, [])
    }
    serverMap.get(serverName)!.push(tool)
  }

  let result: ServerWithTools[] = Array.from(serverMap.entries()).map(([name, serverTools]) => {
    const server = servers.value.find(s => s.name === name)
    return {
      name,
      running: server?.running ?? false,
      tools: serverTools,
    }
  })

  // Filter by selected server
  if (selectedServer.value !== 'all') {
    result = result.filter(s => s.name === selectedServer.value)
  }

  // Filter by search query
  if (query) {
    result = result.map(s => ({
      ...s,
      tools: s.tools.filter(t =>
        t.name.toLowerCase().includes(query) ||
        t.description?.toLowerCase().includes(query)
      ),
    })).filter(s => s.tools.length > 0)
  }

  return result
})

// Initialize collapsed state when data changes (must be after serversWithTools is defined)
watch(serversWithTools, (newServers) => {
  // If collapsedServers is empty and we have servers, collapse all by default
  if (collapsedServers.value.size === 0 && newServers.length > 0) {
    collapsedServers.value = new Set(newServers.map(s => s.name))
  }
}, { immediate: true })

const totalTools = computed(() => tools.value.length)

const filteredToolsCount = computed(() =>
  serversWithTools.value.reduce((sum, s) => sum + s.tools.length, 0)
)

const serverOptions = computed(() => {
  const opts = [{ value: 'all', label: '全部服务器' }]
  for (const server of servers.value) {
    opts.push({ value: server.name, label: server.name })
  }
  return opts
})

// Custom dropdown state
const showServerDropdown = ref(false)
const serverFilterQuery = ref('')
const dropdownRef = ref<HTMLElement | null>(null)

const filteredServerOptions = computed(() => {
  const q = serverFilterQuery.value.toLowerCase().trim()
  if (!q) return serverOptions.value
  return serverOptions.value.filter(opt =>
    opt.label.toLowerCase().includes(q) || opt.value.toLowerCase().includes(q)
  )
})

const selectedServerLabel = computed(() =>
  serverOptions.value.find(o => o.value === selectedServer.value)?.label || '全部服务器'
)

function selectServerOption(value: string) {
  selectedServer.value = value
  showServerDropdown.value = false
  serverFilterQuery.value = ''
}

function handleClickOutside(e: MouseEvent) {
  if (dropdownRef.value && !dropdownRef.value.contains(e.target as Node)) {
    showServerDropdown.value = false
    serverFilterQuery.value = ''
  }
}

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

// Check if all tools globally have the same permission
const globalActivePermission = computed(() => {
  if (serversWithTools.value.length === 0) return null
  let allPermission: string | null = null
  for (const server of serversWithTools.value) {
    for (const tool of server.tools) {
      const toolName = extractToolName(tool.name)
      const perm = getPermission(server.name, toolName)
      if (allPermission === null) {
        allPermission = perm
      } else if (allPermission !== perm) {
        return null // Not all same
      }
    }
  }
  return allPermission
})

// Check if all tools in a server have the same permission
function getServerActivePermission(serverName: string): string | null {
  const server = serversWithTools.value.find(s => s.name === serverName)
  if (!server || server.tools.length === 0) return null
  let allPermission: string | null = null
  for (const tool of server.tools) {
    const toolName = extractToolName(tool.name)
    const perm = getPermission(serverName, toolName)
    if (allPermission === null) {
      allPermission = perm
    } else if (allPermission !== perm) {
      return null // Not all same
    }
  }
  return allPermission
}

// Extract original tool name from MCP tool name
function extractToolName(fullName: string): string {
  const match = fullName.match(/^mcp__(.+?)__(.+)$/)
  return match ? match[2] : fullName
}

function isCollapsed(serverName: string): boolean {
  return collapsedServers.value.has(serverName)
}

function toggleServer(serverName: string) {
  if (collapsedServers.value.has(serverName)) {
    collapsedServers.value.delete(serverName)
  } else {
    collapsedServers.value.add(serverName)
  }
  collapsedServers.value = new Set(collapsedServers.value)
}

function toggleAllServers() {
  if (collapsedServers.value.size === serversWithTools.value.length) {
    collapsedServers.value = new Set()
  } else {
    collapsedServers.value = new Set(serversWithTools.value.map(s => s.name))
  }
}

// Bulk permission setting
async function setServerPermission(serverName: string, permission: string) {
  const server = serversWithTools.value.find(s => s.name === serverName)
  if (!server) return

  for (const tool of server.tools) {
    const toolName = extractToolName(tool.name)
    try {
      await mcpApi.setToolPermission(serverName, toolName, permission)
      if (!permissions.value[serverName]) {
        permissions.value[serverName] = {}
      }
      permissions.value[serverName][toolName] = permission
    } catch (e) {
      console.error(`Failed to set permission for ${toolName}:`, e)
    }
  }
  toast.success(`已将 ${serverName} 所有工具权限设为 ${getPermissionLabel(permission)}`)
}

async function setAllPermissions(permission: string) {
  for (const server of serversWithTools.value) {
    for (const tool of server.tools) {
      const toolName = extractToolName(tool.name)
      try {
        await mcpApi.setToolPermission(server.name, toolName, permission)
        if (!permissions.value[server.name]) {
          permissions.value[server.name] = {}
        }
        permissions.value[server.name][toolName] = permission
      } catch (e) {
        console.error(`Failed to set permission for ${toolName}:`, e)
      }
    }
  }
  toast.success(`已将全部工具权限设为 ${getPermissionLabel(permission)}`)
}

onMounted(() => {
  loadData()
  document.addEventListener('mousedown', handleClickOutside)
})

onUnmounted(() => {
  document.removeEventListener('mousedown', handleClickOutside)
})
</script>

<template>
  <div class="mcp-permissions">
    <div class="permissions-header">
      <h3>工具权限管理</h3>
      <p class="header-desc">控制 MCP 工具的调用权限</p>
    </div>

    <!-- Filters -->
    <div class="filters">
      <div ref="dropdownRef" class="filter-item dropdown-wrapper">
        <button class="dropdown-trigger" @click="showServerDropdown = !showServerDropdown">
          <span class="trigger-label">{{ selectedServerLabel }}</span>
          <span class="material-symbols-outlined trigger-arrow">
            {{ showServerDropdown ? 'expand_less' : 'expand_more' }}
          </span>
        </button>
        <Transition name="dropdown-fade">
          <div v-if="showServerDropdown" class="dropdown-menu">
            <div class="dropdown-search">
              <span class="material-symbols-outlined">search</span>
              <input
                v-model="serverFilterQuery"
                type="text"
                placeholder="搜索服务器..."
                class="dropdown-search-input"
                @click.stop
              />
            </div>
            <div class="dropdown-options">
              <button
                v-for="opt in filteredServerOptions"
                :key="opt.value"
                class="dropdown-option"
                :class="{ active: selectedServer === opt.value }"
                @click="selectServerOption(opt.value)"
              >
                <span v-if="opt.value !== 'all'" class="status-dot running"></span>
                {{ opt.label }}
              </button>
              <div v-if="filteredServerOptions.length === 0" class="dropdown-empty">
                无匹配服务器
              </div>
            </div>
          </div>
        </Transition>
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
      <button class="btn-ghost" @click="toggleAllServers" title="展开/折叠全部">
        <span class="material-symbols-outlined">
          {{ collapsedServers.size === serversWithTools.length ? 'unfold_more' : 'unfold_less' }}
        </span>
      </button>
      <button class="btn-ghost" @click="loadData">
        <span class="material-symbols-outlined">refresh</span>
      </button>
    </div>

    <!-- Global Permission Actions -->
    <div v-if="!loading && serversWithTools.length > 0" class="global-actions">
      <span class="action-label">全局设置:</span>
      <div class="bulk-btns">
        <button
          v-for="opt in permissionOptions"
          :key="opt.value"
          class="bulk-btn"
          :class="[opt.color, { active: globalActivePermission === opt.value }]"
          @click="setAllPermissions(opt.value)"
        >
          <span class="material-symbols-outlined">{{ opt.icon }}</span>
          <span>全部{{ opt.label }}</span>
        </button>
      </div>
    </div>

    <!-- Loading -->
    <div v-if="loading" class="loading-state">
      <span class="material-symbols-outlined spinning">sync</span>
      <p>加载中...</p>
    </div>

    <!-- Empty State -->
    <div v-else-if="serversWithTools.length === 0" class="empty-state">
      <span class="material-symbols-outlined">policy</span>
      <p>没有找到工具</p>
    </div>

    <!-- Servers with Tools -->
    <div v-else class="servers-list">
      <div
        v-for="server in serversWithTools"
        :key="server.name"
        class="server-section"
        :class="{ collapsed: isCollapsed(server.name) }"
      >
        <div class="server-header">
          <div class="server-name" @click="toggleServer(server.name)">
            <span class="material-symbols-outlined expand-icon">
              {{ isCollapsed(server.name) ? 'chevron_right' : 'expand_more' }}
            </span>
            <span class="status-dot" :class="{ running: server.running }"></span>
            {{ server.name }}
          </div>
          <div class="server-actions">
            <div class="server-bulk-btns" @click.stop>
              <button
                v-for="opt in permissionOptions"
                :key="opt.value"
                class="server-perm-btn"
                :class="[opt.color, { active: getServerActivePermission(server.name) === opt.value }]"
                :title="`全部${opt.label}`"
                @click="setServerPermission(server.name, opt.value)"
              >
                <span class="material-symbols-outlined">{{ opt.icon }}</span>
              </button>
            </div>
            <span class="tool-badge">{{ server.tools.length }} 个工具</span>
          </div>
        </div>

        <div v-if="!isCollapsed(server.name)" class="tools-list">
          <div
            v-for="tool in server.tools"
            :key="tool.name"
            class="tool-item"
          >
            <div class="tool-info">
              <div class="tool-name">
                <span class="name">{{ extractToolName(tool.name) }}</span>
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
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Stats -->
    <div class="stats-bar">
      <span class="stat">{{ filteredToolsCount }}/{{ totalTools }} 个工具</span>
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

/* Custom Dropdown */
.dropdown-wrapper {
  position: relative;
  min-width: 150px;
}

.dropdown-trigger {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  width: 100%;
  padding: 8px 12px;
  background: var(--bg-card, #1a1a2e);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-main);
  font-size: 0.9rem;
  cursor: pointer;
  transition: border-color 0.15s ease;
}

.dropdown-trigger:hover {
  border-color: var(--c-primary);
}

.trigger-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.trigger-arrow {
  font-size: 18px !important;
  color: var(--c-text-muted);
  flex-shrink: 0;
}

.dropdown-menu {
  position: absolute;
  top: calc(100% + 4px);
  left: 0;
  right: 0;
  min-width: 180px;
  background: var(--bg-card, #1a1a2e);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.3);
  z-index: 200;
  overflow: hidden;
}

.dropdown-search {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 10px;
  border-bottom: 1px solid var(--c-border);
}

.dropdown-search .material-symbols-outlined {
  font-size: 16px;
  color: var(--c-text-muted);
}

.dropdown-search-input {
  flex: 1;
  padding: 4px 0;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  font-size: 0.8rem;
  outline: none;
}

.dropdown-search-input::placeholder {
  color: var(--c-text-muted);
}

.dropdown-options {
  max-height: 200px;
  overflow-y: auto;
  padding: 4px;
}

.dropdown-option {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 8px 10px;
  background: transparent;
  border: none;
  border-radius: 4px;
  color: var(--c-text-main);
  font-size: 0.85rem;
  cursor: pointer;
  text-align: left;
  transition: background 0.15s ease;
}

.dropdown-option:hover {
  background: var(--c-primary-dim);
}

.dropdown-option.active {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.dropdown-empty {
  padding: 12px;
  text-align: center;
  font-size: 0.8rem;
  color: var(--c-text-muted);
}

.dropdown-fade-enter-active {
  transition: all 0.15s ease;
}
.dropdown-fade-leave-active {
  transition: all 0.1s ease;
}
.dropdown-fade-enter-from,
.dropdown-fade-leave-to {
  opacity: 0;
  transform: translateY(-4px);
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

/* Global Actions */
.global-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  border: 1px solid var(--c-border);
  border-radius: 8px;
  margin-bottom: 16px;
}

.action-label {
  font-size: 0.85rem;
  color: var(--c-text-muted);
  white-space: nowrap;
}

.bulk-btns {
  display: flex;
  gap: 8px;
}

.bulk-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 14px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.bulk-btn .material-symbols-outlined {
  font-size: 16px;
}

.bulk-btn:hover {
  background: rgba(255, 255, 255, 0.05);
}

.bulk-btn.green:hover {
  background: rgba(34, 197, 94, 0.15);
  border-color: rgb(34, 197, 94);
  color: rgb(34, 197, 94);
}

.bulk-btn.yellow:hover {
  background: rgba(234, 179, 8, 0.15);
  border-color: rgb(234, 179, 8);
  color: rgb(234, 179, 8);
}

.bulk-btn.red:hover {
  background: rgba(239, 68, 68, 0.15);
  border-color: rgb(239, 68, 68);
  color: rgb(239, 68, 68);
}

.bulk-btn.active.green {
  background: rgba(34, 197, 94, 0.15);
  border-color: rgb(34, 197, 94);
  color: rgb(34, 197, 94);
}

.bulk-btn.active.yellow {
  background: rgba(234, 179, 8, 0.15);
  border-color: rgb(234, 179, 8);
  color: rgb(234, 179, 8);
}

.bulk-btn.active.red {
  background: rgba(239, 68, 68, 0.15);
  border-color: rgb(239, 68, 68);
  color: rgb(239, 68, 68);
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

/* Servers List */
.servers-list {
  flex: 1;
  overflow-y: auto;
}

.server-section {
  margin-bottom: 12px;
  border: 1px solid var(--c-border);
  border-radius: 8px;
  overflow: hidden;
}

.server-section.collapsed {
  margin-bottom: 8px;
}

.server-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  cursor: pointer;
  transition: all 0.2s ease;
}

.server-header:hover {
  background: var(--c-primary-dim);
}

.server-name {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--c-text-main);
  cursor: pointer;
}

.server-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.server-bulk-btns {
  display: flex;
  gap: 4px;
}

.server-perm-btn {
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s ease;
}

.server-perm-btn .material-symbols-outlined {
  font-size: 16px;
}

.server-perm-btn:hover {
  background: rgba(255, 255, 255, 0.05);
}

.server-perm-btn.green:hover {
  background: rgba(34, 197, 94, 0.15);
  border-color: rgb(34, 197, 94);
  color: rgb(34, 197, 94);
}

.server-perm-btn.yellow:hover {
  background: rgba(234, 179, 8, 0.15);
  border-color: rgb(234, 179, 8);
  color: rgb(234, 179, 8);
}

.server-perm-btn.red:hover {
  background: rgba(239, 68, 68, 0.15);
  border-color: rgb(239, 68, 68);
  color: rgb(239, 68, 68);
}

.server-perm-btn.active.green {
  background: rgba(34, 197, 94, 0.15);
  border-color: rgb(34, 197, 94);
  color: rgb(34, 197, 94);
}

.server-perm-btn.active.yellow {
  background: rgba(234, 179, 8, 0.15);
  border-color: rgb(234, 179, 8);
  color: rgb(234, 179, 8);
}

.server-perm-btn.active.red {
  background: rgba(239, 68, 68, 0.15);
  border-color: rgb(239, 68, 68);
  color: rgb(239, 68, 68);
}

.expand-icon {
  font-size: 18px !important;
  color: var(--c-text-muted) !important;
  transition: transform 0.2s ease;
}

.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--c-text-muted);
}

.status-dot.running {
  background: var(--c-secondary);
}

.tool-badge {
  font-size: 0.75rem;
  padding: 3px 10px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-radius: 12px;
}

/* Tools List */
.tools-list {
  padding: 8px;
}

.tool-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 16px;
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

/* Stats Bar */
.stats-bar {
  display: flex;
  justify-content: flex-end;
  padding: 12px 0;
  border-top: 1px solid var(--c-border);
  margin-top: 16px;
}

.stat {
  font-size: 0.8rem;
  color: var(--c-text-muted);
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
