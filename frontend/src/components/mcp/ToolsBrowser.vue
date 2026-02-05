<script setup lang="ts">
import { ref, computed } from 'vue'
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
  const opts = [{ value: 'all', label: 'All Servers' }]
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
</script>

<template>
  <div class="tools-browser">
    <div class="browser-header">
      <h3>
        <span class="material-symbols-outlined">build</span>
        AVAILABLE TOOLS
      </h3>
      <span class="tool-count">{{ filteredToolsCount }}/{{ totalTools }} tools</span>
    </div>

    <!-- Search Section -->
    <div class="search-section">
      <div class="search-box">
        <span class="material-symbols-outlined">search</span>
        <input
          v-model="searchQuery"
          type="text"
          placeholder="Search tools..."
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
      <select v-model="selectedServer" class="server-filter">
        <option v-for="opt in serverOptions" :key="opt.value" :value="opt.value">
          {{ opt.label }}
        </option>
      </select>
    </div>

    <div v-if="serversWithTools.length === 0" class="empty-state">
      <span class="material-symbols-outlined">build_circle</span>
      <p v-if="searchQuery || selectedServer !== 'all'">No tools match your search</p>
      <p v-else>No tools available</p>
      <p class="text-muted" v-if="!searchQuery && selectedServer === 'all'">Start a server to see its tools</p>
      <button v-else class="btn-clear" @click="clearSearch">Clear filters</button>
    </div>

    <div v-else class="servers-list">
      <div
        v-for="server in serversWithTools"
        :key="server.name"
        class="server-section"
      >
        <div class="server-header">
          <div class="server-name">
            <span
              class="status-dot"
              :class="{ running: server.running }"
            ></span>
            {{ server.name }}
          </div>
          <span class="tool-badge">{{ server.tools.length }}</span>
        </div>

        <div class="tools-list">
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
  background: rgba(0, 0, 0, 0.1);
}

.search-box {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 12px;
  background: var(--bg-main);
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

.server-filter {
  padding: 8px 12px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-main);
  font-size: 0.85rem;
  min-width: 140px;
}

.server-filter:focus {
  outline: none;
  border-color: var(--c-primary);
}

.servers-list {
  flex: 1;
  overflow-y: auto;
}

.server-section {
  border-bottom: var(--border-base);
}

.server-section:last-child {
  border-bottom: none;
}

.server-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  background: rgba(0, 0, 0, 0.2);
}

.server-name {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.8rem;
  font-weight: 600;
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
}

.tool-item {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
  padding: 12px 16px;
  background: transparent;
  border: none;
  border-bottom: 1px solid rgba(255, 255, 255, 0.05);
  cursor: pointer;
  text-align: left;
  transition: all 0.15s ease;
}

.tool-item:last-child {
  border-bottom: none;
}

.tool-item:hover {
  background: var(--c-primary-dim);
}

.tool-item.selected {
  background: var(--c-primary-dim);
  border-left: 3px solid var(--c-primary);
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
