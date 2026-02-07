<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import type { MCPServer, MCPTool } from '@/api/mcp'

const props = defineProps<{
  servers: MCPServer[]
  selectedTool: MCPTool | null
}>()

const emit = defineEmits<{
  select: [tool: MCPTool]
}>()

// Search state
const searchQuery = ref('')
const selectedServer = ref<string>('all')

// Collapsed state for servers - default all collapsed
const collapsedServers = ref<Set<string>>(new Set())

interface ServerWithTools {
  name: string
  running: boolean
  tools: MCPTool[]
}

const allServersWithTools = computed<ServerWithTools[]>(() => {
  return props.servers
    .filter(s => s.tools && s.tools.length > 0)
    .map(s => ({
      name: s.name,
      running: s.running ?? false,
      tools: s.tools!.map(t => ({ ...t, server: s.name })),
    }))
})

// Initialize collapsed state when data changes (must be after allServersWithTools is defined)
watch(allServersWithTools, (newServers) => {
  // If collapsedServers is empty and we have servers, collapse all by default
  if (collapsedServers.value.size === 0 && newServers.length > 0) {
    collapsedServers.value = new Set(newServers.map(s => s.name))
  }
}, { immediate: true })

const serversWithTools = computed<ServerWithTools[]>(() => {
  const query = searchQuery.value.toLowerCase().trim()
  let servers = allServersWithTools.value

  // Filter by selected server
  if (selectedServer.value !== 'all') {
    servers = servers.filter(s => s.name === selectedServer.value)
  }

  // Filter by search query
  if (query) {
    servers = servers.map(s => ({
      ...s,
      tools: s.tools.filter(t =>
        t.name.toLowerCase().includes(query) ||
        t.description?.toLowerCase().includes(query)
      ),
    })).filter(s => s.tools.length > 0)
  }

  return servers
})

const totalTools = computed(() =>
  allServersWithTools.value.reduce((sum, s) => sum + s.tools.length, 0)
)

const filteredToolsCount = computed(() =>
  serversWithTools.value.reduce((sum, s) => sum + s.tools.length, 0)
)

const serverOptions = computed(() => {
  const opts = [{ value: 'all', label: '全部服务器' }]
  for (const server of allServersWithTools.value) {
    opts.push({ value: server.name, label: `${server.name} (${server.tools.length})` })
  }
  return opts
})

function isSelected(tool: MCPTool): boolean {
  return props.selectedTool?.name === tool.name &&
    props.selectedTool?.server === tool.server
}

function clearSearch() {
  searchQuery.value = ''
  selectedServer.value = 'all'
}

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

onMounted(() => document.addEventListener('mousedown', handleClickOutside))
onUnmounted(() => document.removeEventListener('mousedown', handleClickOutside))

function isCollapsed(serverName: string): boolean {
  return collapsedServers.value.has(serverName)
}

function toggleServer(serverName: string) {
  if (collapsedServers.value.has(serverName)) {
    collapsedServers.value.delete(serverName)
  } else {
    collapsedServers.value.add(serverName)
  }
  // Force reactivity
  collapsedServers.value = new Set(collapsedServers.value)
}

function toggleAllServers() {
  if (collapsedServers.value.size === serversWithTools.value.length) {
    // All collapsed, expand all
    collapsedServers.value = new Set()
  } else {
    // Collapse all
    collapsedServers.value = new Set(serversWithTools.value.map(s => s.name))
  }
}
</script>

<template>
  <div class="tools-browser">
    <div class="browser-header">
      <h3>
        <span class="material-symbols-outlined">build</span>
        可用工具
      </h3>
      <div class="header-actions">
        <button class="toggle-all-btn" @click="toggleAllServers" title="展开/折叠全部">
          <span class="material-symbols-outlined">
            {{ collapsedServers.size === serversWithTools.length ? 'unfold_more' : 'unfold_less' }}
          </span>
        </button>
        <span class="tool-count">{{ filteredToolsCount }}/{{ totalTools }} 个工具</span>
      </div>
    </div>

    <!-- Search Section -->
    <div class="search-section">
      <div class="search-box">
        <span class="material-symbols-outlined">search</span>
        <input
          v-model="searchQuery"
          type="text"
          placeholder="搜索工具..."
          class="search-input"
        />
        <button
          v-if="searchQuery || selectedServer !== 'all'"
          class="clear-btn"
          @click="clearSearch"
        >
          <span class="material-symbols-outlined">close</span>
        </button>
      </div>
      <div ref="dropdownRef" class="server-dropdown-wrapper">
        <button class="server-dropdown-trigger" @click="showServerDropdown = !showServerDropdown">
          <span class="trigger-label">{{ selectedServerLabel }}</span>
          <span class="material-symbols-outlined trigger-arrow">
            {{ showServerDropdown ? 'expand_less' : 'expand_more' }}
          </span>
        </button>
        <Transition name="dropdown-fade">
          <div v-if="showServerDropdown" class="server-dropdown-menu">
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
    </div>

    <div v-if="serversWithTools.length === 0" class="empty-state">
      <span class="material-symbols-outlined">build_circle</span>
      <p v-if="searchQuery || selectedServer !== 'all'">没有匹配的工具</p>
      <p v-else>没有可用工具</p>
      <p class="text-muted" v-if="!searchQuery && selectedServer === 'all'">启动服务器以查看工具</p>
      <button v-else class="btn-clear" @click="clearSearch">清除筛选</button>
    </div>

    <div v-else class="servers-list">
      <div
        v-for="server in serversWithTools"
        :key="server.name"
        class="server-section"
        :class="{ collapsed: isCollapsed(server.name) }"
      >
        <div class="server-header" @click="toggleServer(server.name)">
          <div class="server-name">
            <span class="material-symbols-outlined expand-icon">
              {{ isCollapsed(server.name) ? 'chevron_right' : 'expand_more' }}
            </span>
            <span
              class="status-dot"
              :class="{ running: server.running }"
            ></span>
            {{ server.name }}
          </div>
          <span class="tool-badge">{{ server.tools.length }}</span>
        </div>

        <div v-if="!isCollapsed(server.name)" class="tools-list">
          <button
            v-for="tool in server.tools"
            :key="tool.name"
            class="tool-item"
            :class="{ selected: isSelected(tool) }"
            @click="emit('select', tool)"
          >
            <span class="tool-name">{{ tool.name }}</span>
            <span v-if="tool.description" class="tool-desc">
              {{ tool.description.slice(0, 60) }}{{ tool.description.length > 60 ? '...' : '' }}
            </span>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.tools-browser {
  background: var(--bg-panel);
  border: var(--border-base);
  display: flex;
  flex-direction: column;
  max-height: 600px;
}

.browser-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px;
  border-bottom: var(--border-base);
}

.browser-header h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.9rem;
  margin: 0;
}

.browser-header .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-primary);
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.toggle-all-btn {
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 4px;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s ease;
}

.toggle-all-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.toggle-all-btn .material-symbols-outlined {
  font-size: 18px;
}

.tool-count {
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 40px 20px;
  text-align: center;
}

.empty-state .material-symbols-outlined {
  font-size: 48px;
  color: var(--c-text-muted);
  margin-bottom: 12px;
}

.btn-clear {
  margin-top: 12px;
  padding: 6px 14px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-clear:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

/* Search Section */
.search-section {
  display: flex;
  gap: 10px;
  padding: 12px 16px;
  border-bottom: var(--border-base);
}

.search-box {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 12px;
  border: 1px solid var(--c-border);
  border-radius: 6px;
}

.search-box .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-text-muted);
}

.search-input {
  flex: 1;
  padding: 8px 0;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  font-size: 0.85rem;
}

.search-input:focus {
  outline: none;
}

.search-input::placeholder {
  color: var(--c-text-muted);
}

.clear-btn {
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

.clear-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.clear-btn .material-symbols-outlined {
  font-size: 16px;
}

/* Custom Server Dropdown */
.server-dropdown-wrapper {
  position: relative;
  min-width: 140px;
}

.server-dropdown-trigger {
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
  font-size: 0.85rem;
  cursor: pointer;
  transition: border-color 0.15s ease;
}

.server-dropdown-trigger:hover {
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

.server-dropdown-menu {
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
  font-size: 0.8rem;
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

.servers-list {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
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
  font-size: 0.8rem;
  font-weight: 600;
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
  font-size: 0.7rem;
  padding: 2px 8px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-radius: 10px;
}

.tools-list {
  display: flex;
  flex-direction: column;
  padding: 8px;
  gap: 6px;
}

.tool-item {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
  padding: 12px 14px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  cursor: pointer;
  text-align: left;
  transition: all 0.15s ease;
}

.tool-item:hover {
  border-color: var(--c-primary-dim);
  background: var(--c-primary-dim);
}

.tool-item.selected {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
}

.tool-name {
  font-size: 0.85rem;
  color: var(--c-text-main);
  font-family: monospace;
}

.tool-desc {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  line-height: 1.4;
}
</style>
