<script setup lang="ts">
/**
 * MCP Tools Button Component
 * Three-state mode: off / auto / manual
 * - off: no MCP tools
 * - auto: AI auto-discovers and uses all enabled server tools
 * - manual: user selects which MCP servers to use (multi-select)
 */
import { ref, computed, onMounted, onUnmounted, inject } from 'vue'
import type { Ref } from 'vue'
import { useMcpStore } from '@/stores/mcp'

export type McpMode = 'off' | 'auto' | 'manual'
const MENU_ID = 'mcp'

const props = defineProps<{
  mode?: McpMode
  selectedServers?: string[]
  disabled?: boolean
}>()

const emit = defineEmits<{
  'update:mode': [value: McpMode]
  'update:selectedServers': [value: string[]]
}>()

const mcpStore = useMcpStore()

// Server section collapsed by default
const showServers = ref(false)

// Click-outside handling
const wrapperRef = ref<HTMLElement | null>(null)

function onDocumentClick(e: MouseEvent) {
  if (showMenu.value && wrapperRef.value && !wrapperRef.value.contains(e.target as Node)) {
    showMenu.value = false
  }
}

onMounted(async () => {
  document.addEventListener('click', onDocumentClick, true)
  await mcpStore.initialize()
})

onUnmounted(() => {
  document.removeEventListener('click', onDocumentClick, true)
})

// Inject shared menu state
const activeMenu = inject<Ref<string | null>>('activeMenu', ref(null))
const setActiveMenu = inject<(id: string | null) => void>('setActiveMenu', () => {})

const showMenu = computed({
  get: () => activeMenu.value === MENU_ID,
  set: (val: boolean) => setActiveMenu(val ? MENU_ID : null)
})

// Mode labels and icons
const modes: { value: McpMode; label: string; icon: string; desc: string }[] = [
  { value: 'off', label: '关闭', icon: 'block', desc: '不使用 MCP 工具' },
  { value: 'auto', label: '自动', icon: 'bolt', desc: 'AI 自动发现和调用工具' },
  { value: 'manual', label: '手动', icon: 'checklist', desc: '选择要使用的服务器' },
]

const currentMode = computed(() => props.mode || 'off')
const selectedServersList = computed(() => props.selectedServers || [])

const currentModeInfo = computed(() => 
  modes.find(m => m.value === currentMode.value) || modes[0]
)

// Running servers only
const availableServers = computed(() => mcpStore.runningServers)

const hasRunningServers = computed(() =>
  availableServers.value.length > 0
)
// 助手可继承手动或自动模式。即使还没有运行中的服务，也应允许用户先关闭。
const canOpen = computed(() => !props.disabled && (hasRunningServers.value || currentMode.value !== 'off'))

// Total available tools from all running servers (for menu header)
const totalAvailableTools = computed(() => mcpStore.toolCount)

function selectMode(mode: McpMode) {
  emit('update:mode', mode)
  if (mode !== 'manual') {
    showMenu.value = false
  }
}

function toggleServer(serverName: string) {
  const current = [...selectedServersList.value]
  const index = current.indexOf(serverName)
  if (index === -1) {
    current.push(serverName)
  } else {
    current.splice(index, 1)
  }
  emit('update:selectedServers', current)
}

function isServerSelected(serverName: string): boolean {
  return selectedServersList.value.includes(serverName)
}

function selectAllServers() {
  emit('update:selectedServers', availableServers.value.map(s => s.name))
}

function deselectAllServers() {
  emit('update:selectedServers', [])
}

function toggleMenu() {
  if (canOpen.value) {
    showMenu.value = !showMenu.value
  }
}
</script>

<template>
  <div ref="wrapperRef" class="mcp-tools-btn-wrapper">
    <button
      class="tool-btn"
      :class="{
        active: currentMode !== 'off',
        auto: currentMode === 'auto',
        manual: currentMode === 'manual'
      }"
      :disabled="!canOpen"
      :title="hasRunningServers || currentMode !== 'off'
        ? `MCP: ${currentModeInfo.label}`
        : 'MCP 服务器未运行'"
      @click="toggleMenu"
    >
      <span class="material-symbols-outlined">{{ currentModeInfo.icon }}</span>
    </button>

    <!-- Mode selection menu -->
    <Transition name="fade-slide">
      <div v-if="showMenu" class="mode-menu">
        <div class="menu-header">
          <span class="material-symbols-outlined">extension</span>
          <span>MCP 工具模式</span>
          <span v-if="totalAvailableTools > 0" class="tool-count">{{ totalAvailableTools }} 工具</span>
        </div>
        
        <!-- Mode options -->
        <button
          v-for="m in modes"
          :key="m.value"
          class="mode-option"
          :disabled="m.value !== 'off' && !hasRunningServers"
          :class="{ active: currentMode === m.value }"
          @click="selectMode(m.value)"
        >
          <span class="material-symbols-outlined">{{ m.icon }}</span>
          <div class="option-text">
            <span class="option-label">{{ m.label }}</span>
            <span class="option-desc">{{ m.desc }}</span>
          </div>
          <span v-if="currentMode === m.value" class="material-symbols-outlined check">check</span>
        </button>

        <!-- Server list (show for all modes when there are running servers) -->
        <template v-if="availableServers.length > 0">
          <div class="server-section">
            <div class="server-header" @click="showServers = !showServers">
              <span class="material-symbols-outlined expand-icon" :class="{ expanded: showServers }">expand_more</span>
              <span>可用服务器 ({{ availableServers.length }})</span>
              <template v-if="currentMode === 'manual' && showServers">
                <div class="select-actions" @click.stop>
                  <button class="action-btn" @click="selectAllServers">全选</button>
                  <button class="action-btn" @click="deselectAllServers">清空</button>
                </div>
              </template>
            </div>
            <div v-show="showServers" class="server-list">
              <label
                v-for="server in availableServers"
                :key="server.name"
                class="server-item"
                :class="{
                  selected: currentMode === 'manual' && isServerSelected(server.name),
                  auto: currentMode === 'auto'
                }"
              >
                <input
                  v-if="currentMode === 'manual'"
                  type="checkbox"
                  :checked="isServerSelected(server.name)"
                  @change="toggleServer(server.name)"
                />
                <span v-else-if="currentMode === 'auto'" class="material-symbols-outlined check-icon">check_circle</span>
                <span class="server-icon material-symbols-outlined">dns</span>
                <div class="server-info">
                  <span class="server-name">{{ server.name }}</span>
                  <span class="server-tools">{{ mcpStore.getToolsByServer(server.name).length }} 工具</span>
                </div>
              </label>
            </div>
          </div>
        </template>

        <div v-if="availableServers.length === 0" class="menu-empty">
          没有运行中的 MCP 服务器
        </div>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.mcp-tools-btn-wrapper {
  position: relative;
}

.tool-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--c-text-secondary);
  cursor: pointer;
  transition: all 0.2s ease;
  position: relative;
}

/* 排除状态类：否则 hover 样式会盖住 active/auto/manual 高亮（点击后不即时变色） */
.tool-btn:hover:not(:disabled):not(.active):not(.auto):not(.manual) {
  background: var(--bg-hover);
  color: var(--c-text);
}

.tool-btn.active:hover:not(:disabled),
.tool-btn.auto:hover:not(:disabled),
.tool-btn.manual:hover:not(:disabled) {
  filter: brightness(1.15);
}

.tool-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.tool-btn.active {
  color: var(--c-primary);
  background: var(--c-primary-soft);
}

.tool-btn.auto {
  color: var(--c-success, #22c55e);
  background: rgba(34, 197, 94, 0.1);
}

.tool-btn.manual {
  color: var(--c-warning, #f59e0b);
  background: rgba(245, 158, 11, 0.1);
}

.tool-btn .material-symbols-outlined {
  font-size: 20px;
}

/* Menu */
.mode-menu {
  position: absolute;
  bottom: 100%;
  left: 50%;
  transform: translateX(-50%);
  margin-bottom: 8px;
  min-width: 260px;
  max-width: calc(100vw - 32px);
  background: var(--bg-elevated, var(--bg-card));
  border: 1px solid var(--c-border);
  border-radius: 10px;
  box-shadow: var(--shadow-lg, 0 8px 24px rgba(0, 0, 0, 0.3));
  overflow: hidden;
  z-index: 100;
}

.menu-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  font-size: 13px;
  font-weight: 600;
  color: var(--c-text-main);
  border-bottom: 1px solid var(--c-border);
  background: var(--bg-panel);
}

.menu-header .material-symbols-outlined {
  font-size: 18px;
}

.menu-header .tool-count {
  margin-left: auto;
  font-size: 11px;
  font-weight: 500;
  color: var(--c-primary);
  padding: 2px 6px;
  background: var(--c-primary-soft);
  border-radius: 4px;
}

.mode-option {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 10px 12px;
  border: none;
  background: transparent;
  cursor: pointer;
  transition: background 0.15s ease;
  text-align: left;
}

.mode-option:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}

.mode-option:hover:not(:disabled) {
  background: var(--bg-hover, rgba(0,0,0,0.05));
}

.mode-option.active {
  background: var(--c-primary-soft);
}

.mode-option .material-symbols-outlined {
  font-size: 20px;
  color: var(--c-text-muted);
}

.mode-option.active .material-symbols-outlined {
  color: var(--c-primary);
}

.option-text {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.option-label {
  font-size: 14px;
  font-weight: 500;
  color: var(--c-text-main);
}

.option-desc {
  font-size: 11px;
  color: var(--c-text-muted);
}

.mode-option .check {
  font-size: 18px;
  color: var(--c-primary);
}

/* Server selection */
.server-section {
  border-top: 1px solid var(--c-border);
  padding: 8px 0;
}

.server-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 4px 12px 8px;
  font-size: 12px;
  font-weight: 500;
  color: var(--c-text-muted);
  cursor: pointer;
  user-select: none;
}

.server-header:hover {
  color: var(--c-text-main);
}

.expand-icon {
  font-size: 18px;
  transition: transform 0.2s ease;
  transform: rotate(-90deg);
  margin-right: 2px;
}

.expand-icon.expanded {
  transform: rotate(0deg);
}

.select-actions {
  display: flex;
  gap: 8px;
}

.action-btn {
  font-size: 11px;
  color: var(--c-primary);
  background: none;
  border: none;
  cursor: pointer;
  padding: 0;
}

.action-btn:hover {
  text-decoration: underline;
}

.server-list {
  max-height: 200px;
  overflow-y: auto;
}

.server-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  cursor: pointer;
  transition: background 0.15s ease;
}

.server-item:hover {
  background: var(--bg-hover);
}

.server-item.selected {
  background: var(--c-primary-soft);
}

.server-item.auto {
  background: rgba(34, 197, 94, 0.05);
}

.server-item .check-icon {
  font-size: 18px;
  color: var(--c-success, #22c55e);
}

.server-item input[type="checkbox"] {
  width: 16px;
  height: 16px;
  accent-color: var(--c-primary);
}

.server-icon {
  font-size: 18px;
  color: var(--c-text-muted);
}

.server-item.selected .server-icon {
  color: var(--c-primary);
}

.server-info {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.server-name {
  font-size: 13px;
  font-weight: 500;
  color: var(--c-text-main);
}

.server-tools {
  font-size: 11px;
  color: var(--c-text-muted);
}

.menu-empty {
  padding: 16px 12px;
  text-align: center;
  font-size: 12px;
  color: var(--c-text-muted);
}

/* Transitions */
.fade-slide-enter-active,
.fade-slide-leave-active {
  transition: all 0.2s ease;
}

.fade-slide-enter-from,
.fade-slide-leave-to {
  opacity: 0;
  transform: translateX(-50%) translateY(8px);
}
</style>
