<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { addServer, updateServer, type MCPServer, type AddServerRequest } from '@/api/mcp'

const props = defineProps<{
  server?: MCPServer | null
}>()

const emit = defineEmits<{
  close: []
  saved: []
}>()

const isEdit = computed(() => !!props.server)

const form = ref<AddServerRequest>({
  name: '',
  command: '',
  args: [],
  description: '',
  env: {},
  transport: 'stdio',
  enabled: true,
  timeout: 30,
  auto_start: false,
})

const argsString = ref('')
const envString = ref('')
const saving = ref(false)
const error = ref<string | null>(null)

// Initialize form when editing
watch(() => props.server, (server) => {
  if (server) {
    form.value = {
      name: server.name,
      command: server.command,
      args: server.args || [],
      description: server.description || '',
      env: server.env || {},
      transport: server.transport || 'stdio',
      enabled: server.enabled,
      timeout: server.timeout || 30,
      auto_start: server.auto_start,
    }
    argsString.value = (server.args || []).join(' ')
    envString.value = Object.entries(server.env || {})
      .map(([k, v]) => `${k}=${v}`)
      .join('\n')
  }
}, { immediate: true })

function parseArgs() {
  form.value.args = argsString.value.trim()
    ? argsString.value.trim().split(/\s+/)
    : []
}

function parseEnv() {
  const env: Record<string, string> = {}
  for (const line of envString.value.split('\n')) {
    const trimmed = line.trim()
    if (!trimmed) continue
    const idx = trimmed.indexOf('=')
    if (idx > 0) {
      env[trimmed.slice(0, idx)] = trimmed.slice(idx + 1)
    }
  }
  form.value.env = env
}

async function handleSubmit() {
  if (!form.value.name || !form.value.command) {
    error.value = 'Name and command are required'
    return
  }

  parseArgs()
  parseEnv()

  try {
    saving.value = true
    error.value = null

    if (isEdit.value && props.server) {
      await updateServer(props.server.name, {
        description: form.value.description,
        command: form.value.command,
        args: form.value.args,
        env: form.value.env,
        enabled: form.value.enabled,
        timeout: form.value.timeout,
        auto_start: form.value.auto_start,
      })
    } else {
      await addServer(form.value)
    }

    emit('saved')
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'Failed to save server'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="modal-overlay" @click.self="emit('close')">
    <div class="modal-content">
      <div class="modal-header">
        <h2>{{ isEdit ? 'EDIT SERVER' : 'ADD SERVER' }}</h2>
        <button class="close-btn" @click="emit('close')">
          <span class="material-symbols-outlined">close</span>
        </button>
      </div>

      <form @submit.prevent="handleSubmit">
        <div v-if="error" class="error-banner">
          <span class="material-symbols-outlined">error</span>
          {{ error }}
        </div>

        <div class="form-group">
          <label>Server Name *</label>
          <input
            v-model="form.name"
            type="text"
            placeholder="my-mcp-server"
            :disabled="isEdit"
          />
        </div>

        <div class="form-group">
          <label>Command *</label>
          <input
            v-model="form.command"
            type="text"
            placeholder="npx or python"
          />
        </div>

        <div class="form-group">
          <label>Arguments (space-separated)</label>
          <input
            v-model="argsString"
            type="text"
            placeholder="-m my_server --port 8080"
          />
        </div>

        <div class="form-group">
          <label>Description</label>
          <input
            v-model="form.description"
            type="text"
            placeholder="What does this server do?"
          />
        </div>

        <div class="form-row">
          <div class="form-group">
            <label>Transport</label>
            <select v-model="form.transport">
              <option value="stdio">stdio</option>
              <option value="http">http</option>
              <option value="websocket">websocket</option>
            </select>
          </div>

          <div class="form-group">
            <label>Timeout (seconds)</label>
            <input
              v-model.number="form.timeout"
              type="number"
              min="1"
              max="300"
            />
          </div>
        </div>

        <div class="form-group">
          <label>Environment Variables (KEY=value, one per line)</label>
          <textarea
            v-model="envString"
            rows="3"
            placeholder="API_KEY=xxx&#10;DEBUG=true"
          ></textarea>
        </div>

        <div class="form-checkboxes">
          <label class="checkbox-label">
            <input v-model="form.enabled" type="checkbox" />
            <span>Enabled</span>
          </label>
          <label class="checkbox-label">
            <input v-model="form.auto_start" type="checkbox" />
            <span>Auto-start on load</span>
          </label>
        </div>

        <div class="modal-actions">
          <button type="button" class="btn-ghost" @click="emit('close')">
            CANCEL
          </button>
          <button type="submit" class="btn-cyber" :disabled="saving">
            <span v-if="saving" class="material-symbols-outlined spinning">sync</span>
            {{ isEdit ? 'UPDATE' : 'ADD SERVER' }}
          </button>
        </div>
      </form>
    </div>
  </div>
</template>

<style scoped>
.modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.8);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

.modal-content {
  background: var(--bg-main);
  border: var(--border-base);
  width: 100%;
  max-width: 500px;
  max-height: 90vh;
  overflow-y: auto;
}

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 20px;
  border-bottom: var(--border-base);
}

.modal-header h2 {
  font-size: 1.2rem;
  margin: 0;
}

.close-btn {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  padding: 4px;
}

.close-btn:hover {
  color: var(--c-primary);
}

form {
  padding: 20px;
}

.error-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px;
  background: rgba(255, 100, 100, 0.1);
  border: 1px solid var(--c-alert);
  color: var(--c-alert);
  margin-bottom: 20px;
}

.form-group {
  margin-bottom: 16px;
}

.form-group label {
  display: block;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  margin-bottom: 6px;
  letter-spacing: 0.05em;
}

.form-group input,
.form-group select,
.form-group textarea {
  width: 100%;
  padding: 10px 12px;
  background: var(--bg-panel);
  border: var(--border-base);
  color: var(--c-text-main);
  font-size: 0.9rem;
  font-family: inherit;
}

.form-group input:focus,
.form-group select:focus,
.form-group textarea:focus {
  outline: none;
  border-color: var(--c-primary);
}

.form-group input:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.form-group textarea {
  resize: vertical;
  font-family: monospace;
  font-size: 0.85rem;
}

.form-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}

.form-checkboxes {
  display: flex;
  gap: 24px;
  margin-bottom: 20px;
}

.checkbox-label {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  font-size: 0.85rem;
}

.checkbox-label input {
  width: 16px;
  height: 16px;
  accent-color: var(--c-primary);
}

.modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  padding-top: 16px;
  border-top: var(--border-base);
}

.btn-ghost {
  padding: 10px 20px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
}

.btn-ghost:hover {
  color: var(--c-text-main);
  border-color: var(--c-text-main);
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
