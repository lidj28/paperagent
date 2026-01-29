<script setup lang="ts">
import { computed } from 'vue'
import { useProvidersStore } from '@/stores/providers'

const props = withDefaults(defineProps<{
  compact?: boolean
  showProviderName?: boolean
}>(), {
  compact: false,
  showProviderName: true,
})

const providersStore = useProvidersStore()

const displayText = computed(() => {
  const model = providersStore.selectedModel
  const provider = providersStore.selectedProvider
  if (!model) return '选择模型'
  if (props.showProviderName && provider) {
    return `${provider.name} / ${model.name}`
  }
  return model.name
})

function handleProviderChange(e: Event) {
  const target = e.target as HTMLSelectElement
  providersStore.selectProvider(target.value)
}

function handleModelChange(e: Event) {
  const target = e.target as HTMLSelectElement
  providersStore.selectModel(target.value)
}
</script>

<template>
  <div class="model-selector" :class="{ compact }">
    <select
      v-if="!compact"
      :value="providersStore.selectedProviderId"
      @change="handleProviderChange"
      class="provider-select"
    >
      <option v-for="p in providersStore.providers" :key="p.id" :value="p.id">
        {{ p.name }}
      </option>
    </select>

    <select
      :value="providersStore.selectedModelId"
      @change="handleModelChange"
      class="model-select"
    >
      <option v-for="m in providersStore.availableModels" :key="m.id" :value="m.id">
        {{ compact ? m.name : m.id }}
      </option>
    </select>

    <span v-if="compact" class="compact-label">{{ displayText }}</span>
  </div>
</template>

<style scoped>
.model-selector {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.model-selector.compact {
  gap: 0.25rem;
}

.provider-select,
.model-select {
  padding: 0.25rem 0.5rem;
  border: var(--border-base);
  border-radius: 4px;
  background: var(--bg-main);
  color: var(--c-text-main);
  font-size: 0.875rem;
  transition: border-color 0.2s ease;
}

.provider-select:hover,
.model-select:hover {
  border-color: var(--c-primary);
}

.provider-select:focus,
.model-select:focus {
  outline: none;
  border-color: var(--c-primary);
}

.model-selector.compact .model-select {
  max-width: 120px;
  font-size: 0.75rem;
}

.compact-label {
  font-size: 0.75rem;
  color: var(--c-text-muted);
}
</style>
