<script setup lang="ts">
/**
 * VariableInputDialog — Prompt variable input for skills
 *
 * When a skill has promptVariables, this dialog appears above the input area
 * as a collapsible panel, allowing the user to fill in variable values.
 */
import { ref, computed, watch } from 'vue'
import type { PromptVariable } from '@/types/skill'

const props = defineProps<{
  variables: PromptVariable[]
  modelValue: Record<string, string>
  visible: boolean
}>()

const emit = defineEmits<{
  'update:modelValue': [value: Record<string, string>]
  close: []
}>()

const localValues = ref<Record<string, string>>({})

// Sync from parent
watch(() => props.modelValue, (v) => {
  localValues.value = { ...v }
}, { immediate: true, deep: true })

// Sync back to parent on change
function updateValue(name: string, value: string) {
  localValues.value[name] = value
  emit('update:modelValue', { ...localValues.value })
}

// Validation
const errors = computed(() => {
  const errs: Record<string, string> = {}
  for (const v of props.variables) {
    const val = localValues.value[v.name]
    if (v.required && (!val || val.trim() === '')) {
      errs[v.name] = `${v.label} 为必填项`
    }
    if (val && v.type === 'number') {
      const num = parseFloat(val)
      if (isNaN(num)) errs[v.name] = `${v.label} 必须为数字`
      else if (v.min !== undefined && num < v.min) errs[v.name] = `最小值 ${v.min}`
      else if (v.max !== undefined && num > v.max) errs[v.name] = `最大值 ${v.max}`
    }
  }
  return errs
})

// Count filled values
const filledCount = computed(() => {
  return props.variables.filter(v => {
    const val = localValues.value[v.name]
    return val && val.trim() !== ''
  }).length
})
</script>

<template>
  <Transition name="slide">
    <div v-if="visible && variables.length > 0" class="variable-panel">
      <div class="panel-header">
        <div class="panel-title">
          <span class="material-symbols-outlined">data_object</span>
          <span>变量设置</span>
          <span class="var-count">{{ filledCount }}/{{ variables.length }}</span>
        </div>
        <button class="close-btn" @click="emit('close')" title="收起">
          <span class="material-symbols-outlined">expand_more</span>
        </button>
      </div>

      <div class="panel-body">
        <div
          v-for="variable in variables"
          :key="variable.name"
          class="var-field"
          :class="{ error: errors[variable.name] }"
        >
          <label :for="'var-' + variable.name">
            {{ variable.label || variable.name }}
            <span v-if="variable.required" class="required">*</span>
          </label>

          <!-- Select type -->
          <select
            v-if="variable.type === 'select' && variable.options?.length"
            :id="'var-' + variable.name"
            :value="localValues[variable.name] || ''"
            class="var-input"
            @change="updateValue(variable.name, ($event.target as HTMLSelectElement).value)"
          >
            <option value="">请选择...</option>
            <option v-for="opt in variable.options" :key="opt" :value="opt">
              {{ opt }}
            </option>
          </select>

          <!-- Multiline type -->
          <textarea
            v-else-if="variable.type === 'multiline'"
            :id="'var-' + variable.name"
            :value="localValues[variable.name] || ''"
            class="var-input var-textarea"
            rows="3"
            :placeholder="variable.description || variable.label"
            @input="updateValue(variable.name, ($event.target as HTMLTextAreaElement).value)"
          />

          <!-- Number type -->
          <input
            v-else-if="variable.type === 'number'"
            :id="'var-' + variable.name"
            type="number"
            :value="localValues[variable.name] || ''"
            class="var-input"
            :min="variable.min"
            :max="variable.max"
            :placeholder="variable.description || variable.label"
            @input="updateValue(variable.name, ($event.target as HTMLInputElement).value)"
          />

          <!-- Date type -->
          <input
            v-else-if="variable.type === 'date'"
            :id="'var-' + variable.name"
            type="date"
            :value="localValues[variable.name] || ''"
            class="var-input"
            @input="updateValue(variable.name, ($event.target as HTMLInputElement).value)"
          />

          <!-- Default: text -->
          <input
            v-else
            :id="'var-' + variable.name"
            type="text"
            :value="localValues[variable.name] || ''"
            class="var-input"
            :placeholder="variable.description || variable.label"
            @input="updateValue(variable.name, ($event.target as HTMLInputElement).value)"
          />

          <span v-if="errors[variable.name]" class="error-text">{{ errors[variable.name] }}</span>
        </div>
      </div>
    </div>
  </Transition>
</template>

<style scoped>
.variable-panel {
  border: 1px solid var(--c-border);
  border-radius: 10px;
  background: var(--bg-panel);
  margin: 0 12px 8px;
  overflow: hidden;
}

.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 12px;
  border-bottom: 1px solid var(--c-border);
  background: rgba(0, 0, 0, 0.1);
}

:global([data-theme="light"]) .panel-header {
  background: rgba(0, 0, 0, 0.02);
}

.panel-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.8rem;
  font-weight: 500;
  color: var(--c-text-main);
}

.panel-title .material-symbols-outlined {
  font-size: 16px;
  color: var(--c-primary);
}

.var-count {
  font-size: 0.7rem;
  padding: 1px 6px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-radius: 8px;
}

.close-btn {
  width: 24px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
  padding: 0;
}

.close-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.close-btn .material-symbols-outlined {
  font-size: 18px;
}

.panel-body {
  padding: 10px 12px;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 10px;
  max-height: 200px;
  overflow-y: auto;
}

.var-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.var-field label {
  font-size: 0.75rem;
  font-weight: 500;
  color: var(--c-text-muted);
}

.required {
  color: var(--c-alert);
  margin-left: 2px;
}

.var-input {
  width: 100%;
  padding: 6px 10px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-main);
  font-size: 0.83rem;
  font-family: inherit;
  outline: none;
  transition: border-color 0.15s;
}

.var-input:focus {
  border-color: var(--c-primary);
}

.var-textarea {
  resize: vertical;
  min-height: 40px;
}

.var-field.error .var-input {
  border-color: var(--c-alert);
}

.error-text {
  font-size: 0.7rem;
  color: var(--c-alert);
}

/* Slide transition */
.slide-enter-active,
.slide-leave-active {
  transition: all 0.25s ease;
  overflow: hidden;
}

.slide-enter-from,
.slide-leave-to {
  opacity: 0;
  max-height: 0;
  margin-bottom: 0;
}

.slide-enter-to,
.slide-leave-from {
  max-height: 300px;
}
</style>
