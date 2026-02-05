<script setup lang="ts">
/**
 * MCP Server Card Component
 * Enhanced with logo, status badges, and detailed info display
 */
import { ref, computed } from 'vue'
import type { MCPServer } from '@/api/mcp'

const props = defineProps<{
  server: MCPServer
  selected?: boolean
  selectable?: boolean
}>()

const emit = defineEmits<{
  start: [name: string]
  stop: [name: string]
  restart: [name: string]
  edit: [server: MCPServer]
  delete: [name: string]
  viewLogs: [server: MCPServer]
  toggleSelect: [name: string]
}>()

const showDetails = ref(false)

// Status helpers
function getStatusText(): string {
  if (props.server.error) return 'ERROR'
  if (props.server.running) return 'RUNNING'
  if (props.server.enabled) return 'STOPPED'
  return 'DISABLED'
}

function getStatusClass(): string {
  if (props.server.error) return 'error'
  if (props.server.running) return 'running'
  if (props.server.enabled) return 'stopped'
  return 'disabled'
}

// Transport badge color
function getTransportColor(): string {
  switch (props.server.transport) {
    case 'stdio': return '#3498db'
    case 'sse': return '#9b59b6'
    case 'streamable-http': return '#e67e22'
    default: return 'var(--c-text-muted)'
  }
}

// Get server logo (placeholder or custom)
const serverLogo = computed(() => {
  // Could be extended to support custom logos
  return null
})

// Capabilities summary
const capabilities = computed(() => {
  const caps = []
  const toolsCount = props.server.tools?.length || props.server.tools_count || 0
  if (toolsCount > 0) caps.push({ icon: 'build', label: `${toolsCount} Tools` })
  if ((props.server as any).resources?.length) caps.push({ icon: 'folder', label: `${(props.server as any).resources.length} Resources` })
  if ((props.server as any).prompts?.length) caps.push({ icon: 'chat', label: `${(props.server as any).prompts.length} Prompts` })
  if (props.server.auto_start) caps.push({ icon: 'play_circle', label: 'Auto-start' })
  const envVarCount = Object.keys(props.server.env || {}).length
  if (envVarCount > 0) caps.push({ icon: 'key', label: `${envVarCount} Env` })
  return caps
})
</script>

<template>
  <div class="server-card" :class="[getStatusClass(), { expanded: showDetails, selected: selected }]">
    <!-- Card Header -->
    <div class="card-header">
      <!-- Selection Checkbox -->
      <div v-if="selectable" class="selection-checkbox" @click.stop="emit('toggleSelect', server.name)">
        <span class="material-symbols-outlined">
          {{ selected ? 'check_box' : 'check_box_outline_blank' }}
        </span>
      </div>
      <div class="server-identity">
        <!-- Logo/Icon -->
        <div class="server-logo" :class="getStatusClass()">
          <img v-if="serverLogo" :src="serverLogo" alt="" />
          <span v-else class="material-symbols-outlined">dns</span>
          <div v-if="server.running" class="status-pulse"></div>
        </div>
        <div class="server-info">
          <h3>{{ server.name }}</h3>
          <div class="server-badges">
            <span class="status-badge" :class="getStatusClass()">
              {{ getStatusText() }}
            </span>
            <span class="transport-badge" :style="{ background: getTransportColor() }">
              {{ server.transport }}
            </span>
          </div>
        </div>
      </div>
      <div class="header-actions">
        <button
          class="toggle-btn"
          :class="{ active: showDetails }"
          @click="showDetails = !showDetails"
          title="Toggle details"
        >
          <span class="material-symbols-outlined">
            {{ showDetails ? 'expand_less' : 'expand_more' }}
          </span>
        </button>
      </div>
    </div>

    <!-- Description -->
    <p v-if="server.description" class="description">{{ server.description }}</p>

    <!-- Capabilities Summary -->
    <div v-if="capabilities.length > 0" class="capabilities">
      <div v-for="cap in capabilities" :key="cap.label" class="capability">
        <span class="material-symbols-outlined">{{ cap.icon }}</span>
        <span>{{ cap.label }}</span>
      </div>
    </div>

    <!-- Error Display -->
    <div v-if="server.error" class="error-section">
      <div class="error-header">
        <span class="material-symbols-outlined">error</span>
        <span>Error</span>
      </div>
      <div class="error-content">
        <pre>{{ server.error }}</pre>
      </div>
    </div>

    <!-- Expanded Details -->
    <div v-if="showDetails" class="details-section">
      <div class="meta-grid">
        <template v-if="server.transport === 'stdio'">
          <div class="meta-item">
            <span class="meta-label">COMMAND</span>
            <code class="meta-value">{{ server.command }}</code>
          </div>
          <div v-if="server.args?.length" class="meta-item full-width">
            <span class="meta-label">ARGUMENTS</span>
            <code class="meta-value">{{ server.args.join(' ') }}</code>
          </div>
        </template>
        <template v-else>
          <div class="meta-item full-width">
            <span class="meta-label">URL</span>
            <code class="meta-value">{{ server.url }}</code>
          </div>
        </template>
        <div class="meta-item">
          <span class="meta-label">TIMEOUT</span>
          <span class="meta-value">{{ server.timeout }}s</span>
        </div>
        <div class="meta-item">
          <span class="meta-label">ENABLED</span>
          <span class="meta-value">{{ server.enabled ? 'Yes' : 'No' }}</span>
        </div>
      </div>

      <!-- Tools List -->
      <div v-if="server.tools?.length" class="tools-section">
        <span class="section-label">AVAILABLE TOOLS</span>
        <div class="tools-list">
          <div v-for="tool in server.tools" :key="tool.name" class="tool-item">
            <span class="material-symbols-outlined">build</span>
            <div class="tool-info">
              <span class="tool-name">{{ tool.name }}</span>
              <span v-if="tool.description" class="tool-desc">{{ tool.description }}</span>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Card Actions -->
    <div class="card-actions">
      <div class="primary-actions">
        <template v-if="server.running">
          <button class="action-btn stop" title="Stop" @click="emit('stop', server.name)">
            <span class="material-symbols-outlined">stop</span>
            Stop
          </button>
          <button class="action-btn" title="Restart" @click="emit('restart', server.name)">
            <span class="material-symbols-outlined">restart_alt</span>
            Restart
          </button>
        </template>
        <button v-else class="action-btn start" title="Start" @click="emit('start', server.name)">
          <span class="material-symbols-outlined">play_arrow</span>
          Start
        </button>
      </div>
      <div class="secondary-actions">
        <button class="icon-btn" title="View Logs" @click="emit('viewLogs', server)">
          <span class="material-symbols-outlined">terminal</span>
        </button>
        <button class="icon-btn" title="Edit" @click="emit('edit', server)">
          <span class="material-symbols-outlined">edit</span>
        </button>
        <button class="icon-btn delete" title="Delete" @click="emit('delete', server.name)">
          <span class="material-symbols-outlined">delete</span>
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.server-card {
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  padding: 20px;
  transition: all 0.3s ease;
}

.server-card:hover {
  border-color: var(--c-primary-dim);
  box-shadow: 0 4px 20px rgba(0, 0, 0, 0.2);
}

.server-card.running {
  border-left: 3px solid var(--c-secondary);
}

.server-card.error {
  border-left: 3px solid var(--c-alert);
}

.server-card.stopped {
  border-left: 3px solid var(--c-primary);
}

.server-card.disabled {
  opacity: 0.6;
}

.server-card.selected {
  border-color: var(--c-primary);
  background: rgba(0, 212, 255, 0.05);
}

/* Selection Checkbox */
.selection-checkbox {
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  color: var(--c-text-muted);
  transition: all 0.2s ease;
  margin-right: 8px;
  flex-shrink: 0;
}

.selection-checkbox:hover {
  color: var(--c-primary);
}

.server-card.selected .selection-checkbox {
  color: var(--c-primary);
}

.selection-checkbox .material-symbols-outlined {
  font-size: 24px;
}

/* Header */
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 12px;
}

.server-identity {
  display: flex;
  gap: 14px;
}

.server-logo {
  position: relative;
  width: 48px;
  height: 48px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--bg-main);
  border-radius: 10px;
  flex-shrink: 0;
}

.server-logo img {
  width: 32px;
  height: 32px;
  border-radius: 6px;
}

.server-logo .material-symbols-outlined {
  font-size: 28px;
  color: var(--c-text-muted);
}

.server-logo.running .material-symbols-outlined {
  color: var(--c-secondary);
}

.server-logo.error .material-symbols-outlined {
  color: var(--c-alert);
}

.status-pulse {
  position: absolute;
  top: -2px;
  right: -2px;
  width: 12px;
  height: 12px;
  background: var(--c-secondary);
  border-radius: 50%;
  animation: pulse 2s infinite;
}

@keyframes pulse {
  0%, 100% { transform: scale(1); opacity: 1; }
  50% { transform: scale(1.2); opacity: 0.7; }
}

.server-info h3 {
  font-size: 1.1rem;
  margin: 0 0 8px 0;
  color: var(--c-text-main);
}

.server-badges {
  display: flex;
  gap: 8px;
}

.status-badge {
  font-size: 0.65rem;
  padding: 3px 8px;
  border-radius: 4px;
  font-weight: 600;
  letter-spacing: 0.05em;
}

.status-badge.running {
  background: rgba(0, 255, 150, 0.15);
  color: var(--c-secondary);
}

.status-badge.error {
  background: rgba(255, 62, 62, 0.15);
  color: var(--c-alert);
}

.status-badge.stopped {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.status-badge.disabled {
  background: rgba(128, 128, 128, 0.15);
  color: var(--c-text-muted);
}

.transport-badge {
  font-size: 0.6rem;
  padding: 3px 8px;
  border-radius: 4px;
  color: #fff;
  font-weight: 500;
  text-transform: uppercase;
}

.toggle-btn {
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

.toggle-btn:hover,
.toggle-btn.active {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

/* Description */
.description {
  color: var(--c-text-muted);
  font-size: 0.85rem;
  margin: 0 0 16px 0;
  line-height: 1.5;
}

/* Capabilities */
.capabilities {
  display: flex;
  gap: 16px;
  margin-bottom: 16px;
}

.capability {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.8rem;
  color: var(--c-text-muted);
}

.capability .material-symbols-outlined {
  font-size: 16px;
  color: var(--c-primary);
}

/* Error Section */
.error-section {
  background: rgba(255, 62, 62, 0.08);
  border: 1px solid rgba(255, 62, 62, 0.3);
  border-radius: 8px;
  margin-bottom: 16px;
  overflow: hidden;
}

.error-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  background: rgba(255, 62, 62, 0.1);
  color: var(--c-alert);
  font-size: 0.85rem;
  font-weight: 500;
}

.error-header .material-symbols-outlined {
  font-size: 18px;
}

.error-content {
  padding: 12px 14px;
}

.error-content pre {
  margin: 0;
  font-size: 0.8rem;
  color: var(--c-alert);
  white-space: pre-wrap;
  word-break: break-all;
  font-family: 'Fira Code', monospace;
}

/* Details Section */
.details-section {
  padding-top: 16px;
  border-top: 1px solid var(--c-border);
  margin-top: 16px;
}

.meta-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
  margin-bottom: 20px;
}

.meta-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.meta-item.full-width {
  grid-column: 1 / -1;
}

.meta-label {
  font-size: 0.65rem;
  color: var(--c-text-muted);
  letter-spacing: 0.05em;
  text-transform: uppercase;
}

.meta-value {
  font-size: 0.85rem;
  color: var(--c-text-main);
}

code.meta-value {
  background: rgba(0, 0, 0, 0.3);
  padding: 6px 10px;
  border-radius: 4px;
  font-family: 'Fira Code', monospace;
  font-size: 0.8rem;
  word-break: break-all;
}

/* Tools Section */
.tools-section {
  margin-top: 16px;
}

.section-label {
  display: block;
  font-size: 0.65rem;
  color: var(--c-text-muted);
  letter-spacing: 0.05em;
  margin-bottom: 12px;
}

.tools-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 200px;
  overflow-y: auto;
}

.tool-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 12px;
  background: var(--bg-main);
  border-radius: 6px;
}

.tool-item .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-primary);
  margin-top: 2px;
}

.tool-info {
  flex: 1;
  min-width: 0;
}

.tool-name {
  display: block;
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-text-main);
}

.tool-desc {
  display: block;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  margin-top: 2px;
  line-height: 1.4;
}

/* Card Actions */
.card-actions {
  display: flex;
  justify-content: space-between;
  align-items: center;
  border-top: 1px solid var(--c-border);
  padding-top: 16px;
  margin-top: 16px;
}

.primary-actions {
  display: flex;
  gap: 8px;
}

.action-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.action-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.action-btn.start {
  background: rgba(0, 255, 150, 0.1);
  border-color: var(--c-secondary);
  color: var(--c-secondary);
}

.action-btn.start:hover {
  background: var(--c-secondary);
  color: var(--bg-main);
}

.action-btn.stop {
  background: rgba(255, 62, 62, 0.1);
  border-color: var(--c-alert);
  color: var(--c-alert);
}

.action-btn.stop:hover {
  background: var(--c-alert);
  color: #fff;
}

.action-btn .material-symbols-outlined {
  font-size: 18px;
}

.secondary-actions {
  display: flex;
  gap: 4px;
}

.icon-btn {
  width: 36px;
  height: 36px;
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

.icon-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.icon-btn.delete:hover {
  background: rgba(255, 62, 62, 0.1);
  color: var(--c-alert);
  border-color: var(--c-alert);
}

.icon-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Scrollbar */
.tools-list::-webkit-scrollbar {
  width: 4px;
}

.tools-list::-webkit-scrollbar-track {
  background: transparent;
}

.tools-list::-webkit-scrollbar-thumb {
  background: var(--c-border);
  border-radius: 2px;
}
</style>
