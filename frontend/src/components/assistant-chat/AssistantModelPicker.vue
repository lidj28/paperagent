<script setup lang="ts">
/**
 * AssistantModelPicker - 会话级模型选择器
 *
 * 与 ModelSelector 不同：不改全局 activeModel，只输出会话级临时覆盖。
 * 生效优先级（后端一致）：会话覆盖 > 助手绑定模型 > 全局 active model。
 */
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useProvidersStore } from '@/stores/providers'
import type { Assistant } from '@/types/assistant'

export interface ModelOverride {
  providerId: string
  modelId: string
}

const props = defineProps<{
  assistant?: Assistant | null
  modelValue?: ModelOverride | null
}>()

const emit = defineEmits<{
  'update:modelValue': [value: ModelOverride | null]
}>()

const providersStore = useProvidersStore()
const isOpen = ref(false)
const rootRef = ref<HTMLElement | null>(null)

/** 展示用：覆盖 > 助手绑定 > 全局 active */
const effectiveLabel = computed(() => {
  if (props.modelValue) return modelName(props.modelValue.providerId, props.modelValue.modelId)
  if (props.assistant?.modelId) {
    return `${modelName(props.assistant.modelProviderId, props.assistant.modelId)}（助手默认）`
  }
  const am = providersStore.activeModel
  if (am) return `${modelName(am.providerId, am.modelId)}（全局默认）`
  return '选择模型'
})

function modelName(providerId: string | undefined, modelId: string): string {
  const provider = providersStore.providers.find(p => p.id === providerId)
  const model = provider?.models.find(m => m.id === modelId)
  return model?.name || modelId
}

function toggle() {
  isOpen.value = !isOpen.value
}

function selectModel(providerId: string, modelId: string) {
  emit('update:modelValue', { providerId, modelId })
  isOpen.value = false
}

function clearOverride() {
  emit('update:modelValue', null)
  isOpen.value = false
}

function onDocClick(e: MouseEvent) {
  if (isOpen.value && rootRef.value && !rootRef.value.contains(e.target as Node)) {
    isOpen.value = false
  }
}

onMounted(() => document.addEventListener('click', onDocClick))
onUnmounted(() => document.removeEventListener('click', onDocClick))
</script>

<template>
  <div ref="rootRef" class="model-picker">
    <button class="picker-trigger" :class="{ overridden: !!modelValue }" @click="toggle">
      <span class="material-symbols-outlined">neurology</span>
      <span class="picker-label">{{ effectiveLabel }}</span>
      <span class="material-symbols-outlined chevron" :class="{ open: isOpen }">expand_more</span>
    </button>

    <Transition name="picker-drop">
      <div v-if="isOpen" class="picker-dropdown">
        <button class="picker-item follow-item" :class="{ active: !modelValue }" @click="clearOverride">
          <span class="material-symbols-outlined">settings_backup_restore</span>
          跟随助手/全局默认
        </button>
        <template v-for="provider in providersStore.enabledProviders" :key="provider.id">
          <div v-if="provider.models.length" class="picker-group-label">{{ provider.name }}</div>
          <button
            v-for="model in provider.models"
            :key="`${provider.id}:${model.id}`"
            class="picker-item"
            :class="{ active: modelValue?.providerId === provider.id && modelValue?.modelId === model.id }"
            @click="selectModel(provider.id, model.id)"
          >
            <span class="model-name">{{ model.name || model.id }}</span>
          </button>
        </template>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.model-picker {
  position: relative;
}

.picker-trigger {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-main);
  font-size: 0.78rem;
  cursor: pointer;
  transition: all 0.15s ease;
  max-width: 260px;
}

.picker-trigger:hover {
  border-color: var(--c-primary);
}

.picker-trigger.overridden {
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.picker-trigger .material-symbols-outlined {
  font-size: 15px;
}

.picker-label {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.chevron {
  transition: transform 0.15s ease;
}

.chevron.open {
  transform: rotate(180deg);
}

.picker-dropdown {
  position: absolute;
  top: calc(100% + 4px);
  right: 0;
  min-width: 240px;
  max-height: 320px;
  overflow-y: auto;
  padding: 6px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.25);
  z-index: 200;
}

.picker-group-label {
  padding: 6px 10px 2px;
  font-size: 0.68rem;
  color: var(--c-text-muted);
  letter-spacing: 1px;
  text-transform: uppercase;
}

.picker-item {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 7px 10px;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  font-size: 0.8rem;
  text-align: left;
  cursor: pointer;
  border-radius: 6px;
  transition: all 0.15s ease;
}

.picker-item:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.picker-item.active {
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.follow-item {
  border-bottom: 1px solid var(--c-border);
  border-radius: 6px 6px 0 0;
  margin-bottom: 4px;
}

.follow-item .material-symbols-outlined {
  font-size: 15px;
}

.model-name {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.picker-drop-enter-active,
.picker-drop-leave-active {
  transition: all 0.15s ease;
}

.picker-drop-enter-from,
.picker-drop-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}
</style>
