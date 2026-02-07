<script setup lang="ts">
/**
 * Server Tools Manager Component
 * 统一管理单个服务器的工具和权限
 */
import { ref, computed, onMounted, watch } from 'vue'
import { useToast } from '@/composables/useToast'
import * as mcpApi from '@/api/mcp'
import type { MCPServer, MCPTool } from '@/api/mcp'

const props = defineProps<{
  server: MCPServer
}>()

const emit = defineEmits<{
  close: []
  execute: [tool: MCPTool]
}>()

const toast = useToast()

// State
const loading = ref(true)
const permissions = ref<Record<string, string>>({})
const defaultPermission = ref<mcpApi.ToolPermission>('ask')

// Permission options
const permissionOptions = [
  { value: 'auto', label: '自动', icon: 'check_circle', color: 'green', desc: '自动执行' },
  { value: 'ask', label: '询问', icon: 'help', color: 'yellow', desc: '每次询问' },
  { value: 'deny', label: '禁止', icon: 'block', color: 'red', desc: '禁止调用' },
]

// Computed
const tools = computed(() => props.server.tools || [])
const toolsCount = computed(() => tools.value.length)

// Load permissions
async function loadPermissions() {
  loading.value = true
  try {
    const result = await mcpApi.getPermissionsConfig() as mcpApi.PermissionsConfig & {
      permissions?: Record<string, Record<string, string>>
      servers?: Record<string, Record<string, string>>
    }
    const serverPerms = result.server_permissions || result.permissions || result.servers || {}
    permissions.value = serverPerms[props.server.name] || {}
    defaultPermission.value = result.default_permission || 'ask'
  } catch (e) {
    console.error('Failed to load permissions:', e)
    toast.error('加载权限配置失败')
  } finally {
    loading.value = false
  }
}

// Get permission for a tool
function getPermission(toolName: string): string {
  return permissions.value[toolName] || defaultPermission.value
}

// Set permission for a tool
async function setPermission(toolName: string, permission: string) {
  try {
    await mcpApi.setToolPermission(props.server.name, toolName, permission)
    permissions.value[toolName] = permission
    toast.success(`已设置 ${toolName} 权限为 ${getPermissionLabel(permission)}`)
  } catch (e) {
    console.error('Failed to set permission:', e)
    toast.error('设置权限失败')
  }
}

function getPermissionLabel(permission: string): string {
  return permissionOptions.find(o => o.value === permission)?.label || permission
}

// Extract original tool name from MCP tool name
function extractToolName(fullName: string): string {
  const match = fullName.match(/^mcp__(.+?)__(.+)$/)
  return match ? match[2] : fullName
}

// Check if all tools have the same permission
const allToolsActivePermission = computed(() => {
  if (tools.value.length === 0) return null
  let allPermission: string | null = null
  for (const tool of tools.value) {
    const toolName = extractToolName(tool.name)
    const perm = getPermission(toolName)
    if (allPermission === null) {
      allPermission = perm
    } else if (allPermission !== perm) {
      return null // Not all same
    }
  }
  return allPermission
})

// Bulk permission setting
async function setAllPermissions(permission: string) {
  for (const tool of tools.value) {
    const toolName = extractToolName(tool.name)
    try {
      await mcpApi.setToolPermission(props.server.name, toolName, permission)
      permissions.value[toolName] = permission
    } catch (e) {
      console.error(`Failed to set permission for ${toolName}:`, e)
    }
  }
  toast.success(`已将全部工具权限设为 ${getPermissionLabel(permission)}`)
}

// Watch for server change
watch(() => props.server, loadPermissions, { immediate: true })

onMounted(loadPermissions)
</script>

<template>
  <div class="server-tools-manager">
    <!-- Header -->
    <div class="manager-header">
      <div class="header-info">
        <div class="server-identity">
          <div class="server-logo" :class="{ running: server.running }">
            <span class="material-symbols-outlined">dns</span>
          </div>
          <div>
            <h2>{{ server.name }}</h2>
            <div class="server-meta">
              <span class="status-badge" :class="server.running ? 'running' : 'stopped'">
                {{ server.running ? '运行中' : '已停止' }}
              </span>
              <span class="tools-count">{{ toolsCount }} 个工具</span>
            </div>
          </div>
        </div>
      </div>
      <button class="close-btn" @click="emit('close')">
        <span class="material-symbols-outlined">close</span>
      </button>
    </div>

    <!-- Loading -->
    <div v-if="loading" class="loading-state">
      <span class="material-symbols-outlined spinning">sync</span>
      <p>加载中...</p>
    </div>

    <!-- Empty State -->
    <div v-else-if="tools.length === 0" class="empty-state">
      <span class="material-symbols-outlined">build_circle</span>
      <p>此服务器没有可用工具</p>
      <p class="hint">请先启动服务器以加载工具列表</p>
    </div>

    <!-- Tools List -->
    <div v-else class="tools-content">
      <div class="section-header">
        <span class="material-symbols-outlined">build</span>
        <span>工具列表与权限设置</span>
      </div>

      <!-- Legend and Bulk Actions -->
      <div class="legend-actions">
        <div class="legend">
          <div v-for="opt in permissionOptions" :key="opt.value" class="legend-item">
            <span class="material-symbols-outlined" :class="opt.color">{{ opt.icon }}</span>
            <span class="legend-label">{{ opt.label }}</span>
            <span class="legend-desc">- {{ opt.desc }}</span>
          </div>
        </div>
        <div class="bulk-actions">
          <span class="bulk-label">一键设置:</span>
          <button
            v-for="opt in permissionOptions"
            :key="opt.value"
            class="bulk-btn"
            :class="[opt.color, { active: allToolsActivePermission === opt.value }]"
            @click="setAllPermissions(opt.value)"
          >
            <span class="material-symbols-outlined">{{ opt.icon }}</span>
            <span>全部{{ opt.label }}</span>
          </button>
        </div>
      </div>

      <div class="tools-list">
        <div
          v-for="tool in tools"
          :key="tool.name"
          class="tool-item"
        >
          <div class="tool-main">
            <div class="tool-info">
              <div class="tool-header">
                <span class="tool-name">{{ extractToolName(tool.name) }}</span>
                <button class="execute-btn" @click="emit('execute', tool)" title="执行此工具">
                  <span class="material-symbols-outlined">play_arrow</span>
                </button>
              </div>
              <p v-if="tool.description" class="tool-desc">{{ tool.description }}</p>
            </div>

            <div class="permission-selector">
              <button
                v-for="opt in permissionOptions"
                :key="opt.value"
                class="perm-btn"
                :class="{
                  active: getPermission(extractToolName(tool.name)) === opt.value,
                  [opt.color]: true
                }"
                :title="opt.desc"
                @click="setPermission(extractToolName(tool.name), opt.value)"
              >
                <span class="material-symbols-outlined">{{ opt.icon }}</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.server-tools-manager {
  display: flex;
  flex-direction: column;
  height: 100%;
  max-height: 100%;
  background: var(--bg-panel);
  border: var(--border-base);
  border-radius: 12px;
  overflow: hidden;
}

/* Header */
.manager-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  padding: 16px 20px;
  border-bottom: var(--border-base);
  background: var(--bg-main);
  flex-shrink: 0;
}

.server-identity {
  display: flex;
  gap: 14px;
  align-items: center;
}

.server-logo {
  width: 48px;
  height: 48px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--bg-panel);
  border-radius: 10px;
}

.server-logo .material-symbols-outlined {
  font-size: 28px;
  color: var(--c-text-muted);
}

.server-logo.running .material-symbols-outlined {
  color: var(--c-secondary);
}

.manager-header h2 {
  margin: 0 0 6px 0;
  font-size: 1.2rem;
  color: var(--c-text-main);
}

.server-meta {
  display: flex;
  gap: 12px;
  align-items: center;
}

.status-badge {
  font-size: 0.7rem;
  padding: 3px 8px;
  border-radius: 4px;
  font-weight: 500;
}

.status-badge.running {
  background: rgba(0, 255, 150, 0.15);
  color: var(--c-secondary);
}

.status-badge.stopped {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.tools-count {
  font-size: 0.8rem;
  color: var(--c-text-muted);
}

.close-btn {
  width: 36px;
  height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 8px;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s ease;
}

.close-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

/* Loading & Empty */
.loading-state,
.empty-state {
  flex: 1;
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

.empty-state .hint {
  font-size: 0.8rem;
  margin-top: 8px;
  opacity: 0.7;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* Tools Content */
.tools-content {
  flex: 1;
  overflow-y: auto;
  padding: 16px 20px;
  min-height: 0;
}

.section-header {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--c-text-main);
  margin-bottom: 16px;
}

.section-header .material-symbols-outlined {
  font-size: 20px;
  color: var(--c-primary);
}

/* Legend and Bulk Actions */
.legend-actions {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 12px 16px;
  border: 1px solid var(--c-border);
  border-radius: 8px;
  margin-bottom: 16px;
}

.legend {
  display: flex;
  gap: 20px;
}

.legend-item {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.75rem;
}

.legend-item .material-symbols-outlined {
  font-size: 16px;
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

.bulk-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--c-border);
}

.bulk-label {
  font-size: 0.8rem;
  color: var(--c-text-muted);
  white-space: nowrap;
}

.bulk-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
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

/* Tools List */
.tools-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.tool-item {
  border: 1px solid var(--c-border);
  border-radius: 8px;
  padding: 14px 16px;
  transition: all 0.2s ease;
}

.tool-item:hover {
  border-color: var(--c-primary-dim);
}

.tool-main {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
}

.tool-info {
  flex: 1;
  min-width: 0;
}

.tool-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}

.tool-name {
  font-weight: 600;
  font-size: 0.9rem;
  color: var(--c-text-main);
  font-family: monospace;
}

.execute-btn {
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--c-primary-dim);
  border: 1px solid var(--c-primary);
  border-radius: 6px;
  color: var(--c-primary);
  cursor: pointer;
  transition: all 0.2s ease;
  opacity: 0;
}

.tool-item:hover .execute-btn {
  opacity: 1;
}

.execute-btn:hover {
  background: var(--c-primary);
  color: var(--bg-main);
}

.execute-btn .material-symbols-outlined {
  font-size: 16px;
}

.tool-desc {
  margin: 0;
  font-size: 0.8rem;
  color: var(--c-text-muted);
  line-height: 1.4;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* Permission Selector */
.permission-selector {
  display: flex;
  gap: 4px;
  flex-shrink: 0;
}

.perm-btn {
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
  transition: all 0.2s ease;
}

.perm-btn .material-symbols-outlined {
  font-size: 18px;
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

/* Scrollbar */
.tools-content::-webkit-scrollbar {
  width: 6px;
}

.tools-content::-webkit-scrollbar-track {
  background: transparent;
}

.tools-content::-webkit-scrollbar-thumb {
  background: var(--c-border);
  border-radius: 3px;
}
</style>
