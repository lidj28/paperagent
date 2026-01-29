<script setup lang="ts">
import type { MCPServer } from '@/api/mcp'

const props = defineProps<{
  server: MCPServer
}>()

const emit = defineEmits<{
  start: [name: string]
  stop: [name: string]
  restart: [name: string]
  edit: [server: MCPServer]
  delete: [name: string]
}>()

function getStatusColor(): string {
  if (props.server.error) return 'var(--c-alert)'
  if (props.server.running) return 'var(--c-secondary)'
  if (props.server.enabled) return 'var(--c-primary)'
  return 'var(--c-text-muted)'
}

function getStatusText(): string {
  if (props.server.error) return 'ERROR'
  if (props.server.running) return 'RUNNING'
  if (props.server.enabled) return 'STOPPED'
  return 'DISABLED'
}
</script>

<template>
  <div class="server-card" :class="{ running: server.running, error: !!server.error }">
    <div class="card-header">
      <div class="server-info">
        <div class="status-dot" :style="{ background: getStatusColor() }"></div>
        <h3>{{ server.name }}</h3>
      </div>
      <span class="status-badge" :style="{ color: getStatusColor(), borderColor: getStatusColor() }">
        {{ getStatusText() }}
      </span>
    </div>

    <p v-if="server.description" class="description">{{ server.description }}</p>

    <div class="meta-grid">
      <div class="meta-item">
        <span class="meta-label">COMMAND</span>
        <code class="meta-value">{{ server.command }}</code>
      </div>
      <div v-if="server.args?.length" class="meta-item">
        <span class="meta-label">ARGS</span>
        <code class="meta-value">{{ server.args.join(' ') }}</code>
      </div>
      <div class="meta-item">
        <span class="meta-label">TRANSPORT</span>
        <span class="meta-value">{{ server.transport }}</span>
      </div>
      <div class="meta-item">
        <span class="meta-label">TIMEOUT</span>
        <span class="meta-value">{{ server.timeout }}s</span>
      </div>
    </div>

    <div v-if="server.tools?.length" class="tools-section">
      <span class="meta-label">TOOLS ({{ server.tools.length }})</span>
      <div class="tools-list">
        <span v-for="tool in server.tools.slice(0, 5)" :key="tool.name" class="tool-chip">
          {{ tool.name }}
        </span>
        <span v-if="server.tools.length > 5" class="tool-chip more">
          +{{ server.tools.length - 5 }} more
        </span>
      </div>
    </div>

    <div v-if="server.error" class="error-message">
      <span class="material-symbols-outlined">error</span>
      {{ server.error }}
    </div>

    <div class="card-actions">
      <template v-if="server.running">
        <button class="action-btn" title="Stop" @click="emit('stop', server.name)">
          <span class="material-symbols-outlined">stop</span>
        </button>
        <button class="action-btn" title="Restart" @click="emit('restart', server.name)">
          <span class="material-symbols-outlined">restart_alt</span>
        </button>
      </template>
      <button v-else class="action-btn start" title="Start" @click="emit('start', server.name)">
        <span class="material-symbols-outlined">play_arrow</span>
      </button>
      <button class="action-btn" title="Edit" @click="emit('edit', server)">
        <span class="material-symbols-outlined">edit</span>
      </button>
      <button class="action-btn delete" title="Delete" @click="emit('delete', server.name)">
        <span class="material-symbols-outlined">delete</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.server-card {
  background: var(--bg-panel);
  border: var(--border-base);
  padding: 20px;
  transition: all 0.2s ease;
}

.server-card:hover {
  border-color: var(--c-primary-dim);
}

.server-card.running {
  border-left: 3px solid var(--c-secondary);
}

.server-card.error {
  border-left: 3px solid var(--c-alert);
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}

.server-info {
  display: flex;
  align-items: center;
  gap: 10px;
}

.status-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
}

.server-info h3 {
  font-size: 1.1rem;
  margin: 0;
}

.status-badge {
  font-size: 0.65rem;
  padding: 3px 8px;
  border: 1px solid;
  letter-spacing: 0.05em;
}

.description {
  color: var(--c-text-muted);
  font-size: 0.85rem;
  margin-bottom: 16px;
  line-height: 1.5;
}

.meta-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  margin-bottom: 16px;
}

.meta-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.meta-label {
  font-size: 0.65rem;
  color: var(--c-text-muted);
  letter-spacing: 0.05em;
}

.meta-value {
  font-size: 0.8rem;
  word-break: break-all;
}

code.meta-value {
  background: rgba(0, 0, 0, 0.3);
  padding: 2px 6px;
  font-family: monospace;
}

.tools-section {
  margin-bottom: 16px;
}

.tools-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
}

.tool-chip {
  font-size: 0.7rem;
  padding: 3px 8px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-radius: 3px;
}

.tool-chip.more {
  background: transparent;
  color: var(--c-text-muted);
  border: 1px dashed var(--c-text-muted);
}

.error-message {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 10px;
  background: rgba(255, 100, 100, 0.1);
  border: 1px solid var(--c-alert);
  color: var(--c-alert);
  font-size: 0.8rem;
  margin-bottom: 16px;
}

.error-message .material-symbols-outlined {
  font-size: 18px;
  flex-shrink: 0;
}

.card-actions {
  display: flex;
  gap: 8px;
  border-top: var(--border-base);
  padding-top: 16px;
}

.action-btn {
  width: 36px;
  height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.15s ease;
}

.action-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.action-btn.start:hover {
  background: rgba(0, 255, 150, 0.1);
  color: var(--c-secondary);
  border-color: var(--c-secondary);
}

.action-btn.delete:hover {
  background: rgba(255, 100, 100, 0.1);
  color: var(--c-alert);
  border-color: var(--c-alert);
}

.action-btn .material-symbols-outlined {
  font-size: 18px;
}
</style>
