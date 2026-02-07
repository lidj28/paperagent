<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { callTool, type MCPTool } from '@/api/mcp'

const props = defineProps<{
  tool: MCPTool
}>()

const emit = defineEmits<{
  close: []
}>()

interface ParamInput {
  name: string
  type: string
  description: string
  required: boolean
  value: string
  enumValues?: string[]
}

const params = ref<ParamInput[]>([])
const executing = ref(false)
const result = ref<unknown | null>(null)
const error = ref<string | null>(null)

// Parse input schema to create form fields
watch(() => props.tool, (tool) => {
  result.value = null
  error.value = null

  if (!tool.inputSchema?.properties) {
    params.value = []
    return
  }

  const required = tool.inputSchema.required || []
  params.value = Object.entries(tool.inputSchema.properties).map(([name, prop]) => ({
    name,
    type: prop.type || 'string',
    description: prop.description || '',
    required: required.includes(name),
    value: prop.default !== undefined ? String(prop.default) : '',
    enumValues: prop.enum,
  }))
}, { immediate: true })

const hasRequiredEmpty = computed(() =>
  params.value.some(p => p.required && !p.value.trim())
)

async function execute() {
  try {
    executing.value = true
    error.value = null
    result.value = null

    // Build arguments object
    const args: Record<string, unknown> = {}
    for (const param of params.value) {
      if (!param.value.trim()) continue

      // Try to parse as JSON for complex types
      if (param.type === 'object' || param.type === 'array') {
        try {
          args[param.name] = JSON.parse(param.value)
        } catch {
          args[param.name] = param.value
        }
      } else if (param.type === 'number' || param.type === 'integer') {
        args[param.name] = Number(param.value)
      } else if (param.type === 'boolean') {
        args[param.name] = param.value.toLowerCase() === 'true'
      } else {
        args[param.name] = param.value
      }
    }

    result.value = await callTool(props.tool.name, args)
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'Execution failed'
  } finally {
    executing.value = false
  }
}

function formatResult(data: unknown): string {
  if (typeof data === 'string') return data
  return JSON.stringify(data, null, 2)
}
</script>

<template>
  <div class="tool-executor">
    <div class="executor-header">
      <div>
        <h3>{{ tool.name }}</h3>
        <span v-if="tool.server" class="server-tag">{{ tool.server }}</span>
      </div>
      <button class="close-btn" @click="emit('close')">
        <span class="material-symbols-outlined">close</span>
      </button>
    </div>

    <p v-if="tool.description" class="tool-description">
      {{ tool.description }}
    </p>

    <div class="params-section">
      <h4 v-if="params.length">PARAMETERS</h4>

      <div v-if="params.length === 0" class="no-params">
        <span class="text-muted">No parameters required</span>
      </div>

      <div v-for="param in params" :key="param.name" class="param-field">
        <label>
          {{ param.name }}
          <span v-if="param.required" class="required">*</span>
          <span class="param-type">{{ param.type }}</span>
        </label>

        <select v-if="param.enumValues" v-model="param.value">
          <option value="">-- Select --</option>
          <option v-for="opt in param.enumValues" :key="opt" :value="opt">
            {{ opt }}
          </option>
        </select>

        <textarea
          v-else-if="param.type === 'object' || param.type === 'array'"
          v-model="param.value"
          rows="3"
          :placeholder="param.description || `Enter ${param.type}`"
        ></textarea>

        <input
          v-else
          v-model="param.value"
          :type="param.type === 'number' || param.type === 'integer' ? 'number' : 'text'"
          :placeholder="param.description"
        />

        <span v-if="param.description" class="param-hint">{{ param.description }}</span>
      </div>
    </div>

    <button
      class="execute-btn"
      :disabled="executing || hasRequiredEmpty"
      @click="execute"
    >
      <span v-if="executing" class="material-symbols-outlined spinning">sync</span>
      <span v-else class="material-symbols-outlined">play_arrow</span>
      {{ executing ? 'EXECUTING...' : 'EXECUTE TOOL' }}
    </button>

    <div v-if="error" class="result-section error">
      <h4>ERROR</h4>
      <pre>{{ error }}</pre>
    </div>

    <div v-if="result !== null" class="result-section success">
      <h4>RESULT</h4>
      <pre>{{ formatResult(result) }}</pre>
    </div>
  </div>
</template>

<style scoped>
.tool-executor {
  background: var(--bg-panel);
  border: var(--border-base);
  display: flex;
  flex-direction: column;
  max-height: 600px;
  overflow-y: auto;
}

.executor-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  padding: 16px;
  border-bottom: var(--border-base);
}

.executor-header h3 {
  font-size: 1rem;
  margin: 0 0 4px 0;
  font-family: monospace;
}

.server-tag {
  font-size: 0.7rem;
  padding: 2px 6px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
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

.tool-description {
  padding: 0 16px 16px;
  color: var(--c-text-muted);
  font-size: 0.85rem;
  line-height: 1.5;
  border-bottom: var(--border-base);
  margin: 0;
}

.params-section {
  padding: 16px;
  flex: 1;
}

.params-section h4 {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  margin: 0 0 16px 0;
  letter-spacing: 0.05em;
}

.no-params {
  text-align: center;
  padding: 20px;
}

.param-field {
  margin-bottom: 16px;
}

.param-field label {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.8rem;
  margin-bottom: 6px;
}

.param-field .required {
  color: var(--c-alert);
}

.param-type {
  font-size: 0.7rem;
  color: var(--c-text-muted);
  padding: 1px 4px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 3px;
  font-family: monospace;
}

.param-field input,
.param-field select,
.param-field textarea {
  width: 100%;
  padding: 10px 12px;
  background: var(--bg-main);
  border: var(--border-base);
  color: var(--c-text-main);
  font-size: 0.85rem;
  font-family: inherit;
}

.param-field textarea {
  font-family: monospace;
  resize: vertical;
}

.param-field input:focus,
.param-field select:focus,
.param-field textarea:focus {
  outline: none;
  border-color: var(--c-primary);
}

.param-hint {
  display: block;
  font-size: 0.7rem;
  color: var(--c-text-muted);
  margin-top: 4px;
}

.execute-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  margin: 0 16px 16px;
  padding: 12px;
  background: var(--c-primary-dim);
  border: 1px solid var(--c-primary);
  color: var(--c-primary);
  font-size: 0.85rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.execute-btn:hover:not(:disabled) {
  background: var(--c-primary);
  color: var(--bg-main);
}

.execute-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.result-section {
  margin: 0 16px 16px;
  border: var(--border-base);
}

.result-section h4 {
  font-size: 0.75rem;
  padding: 8px 12px;
  margin: 0;
  background: var(--bg-main);
  letter-spacing: 0.05em;
}

.result-section.error {
  border-color: var(--c-alert);
}

.result-section.error h4 {
  color: var(--c-alert);
}

.result-section.success h4 {
  color: var(--c-secondary);
}

.result-section pre {
  margin: 0;
  padding: 12px;
  font-size: 0.8rem;
  font-family: monospace;
  white-space: pre-wrap;
  word-break: break-all;
  max-height: 200px;
  overflow-y: auto;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
