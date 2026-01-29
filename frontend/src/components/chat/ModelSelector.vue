<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useProvidersStore } from '@/stores/providers'

const props = withDefaults(
  defineProps<{
    showProviderName?: boolean
    compact?: boolean
  }>(),
  {
    showProviderName: true,
    compact: false,
  }
)

const emit = defineEmits<{
  change: [providerId: string, modelId: string]
}>()

const store = useProvidersStore()
const isOpen = ref(false)
const dropdownRef = ref<HTMLElement | null>(null)

onMounted(() => {
  store.initialize()
  document.addEventListener('click', handleClickOutside)
})

onUnmounted(() => {
  document.removeEventListener('click', handleClickOutside)
})

function handleClickOutside(e: MouseEvent) {
  if (dropdownRef.value && !dropdownRef.value.contains(e.target as Node)) {
    isOpen.value = false
  }
}

const displayText = computed(() => {
  if (!store.currentModel || !store.currentProvider) {
    return '选择模型'
  }
  if (props.showProviderName) {
    return `${store.currentProvider.name} / ${store.currentModel.name}`
  }
  return store.currentModel.name
})

const hasEnabledProviders = computed(() => store.enabledProviders.length > 0)

function selectModel(providerId: string, modelId: string) {
  store.setActiveModel(providerId, modelId)
  emit('change', providerId, modelId)
  isOpen.value = false
}

function getProviderIcon(type: string): string {
  const icons: Record<string, string> = {
    openai: 'auto_awesome',
    anthropic: 'psychology',
    google: 'token',
    deepseek: 'explore',
    ollama: 'computer',
    siliconflow: 'memory',
    yi: 'lightbulb',
    zhipu: 'model_training',
    newapi: 'hub',
    custom: 'settings',
  }
  return icons[type] || 'smart_toy'
}
</script>

<template>
  <div ref="dropdownRef" class="model-selector" :class="{ compact, open: isOpen }">
    <button class="selector-trigger" @click="isOpen = !isOpen">
      <span class="material-symbols-outlined icon">smart_toy</span>
      <span class="model-name">{{ displayText }}</span>
      <span class="material-symbols-outlined arrow">
        {{ isOpen ? 'expand_less' : 'expand_more' }}
      </span>
    </button>

    <div v-if="isOpen" class="selector-dropdown">
      <template v-if="hasEnabledProviders">
        <div
          v-for="provider in store.enabledProviders"
          :key="provider.id"
          class="provider-group"
        >
          <div class="provider-header">
            <span class="material-symbols-outlined">{{ getProviderIcon(provider.type) }}</span>
            <span>{{ provider.name }}</span>
          </div>
          <button
            v-for="model in provider.models"
            :key="model.id"
            class="model-option"
            :class="{
              active:
                store.activeModel?.modelId === model.id &&
                store.activeModel?.providerId === provider.id,
            }"
            @click="selectModel(provider.id, model.id)"
          >
            <span class="model-option-name">{{ model.name }}</span>
            <div class="model-badges">
              <span v-if="model.capabilities.vision" class="badge">Vision</span>
            </div>
          </button>
        </div>
      </template>

      <div v-else class="no-providers">
        <span class="material-symbols-outlined">warning</span>
        <span>未配置提供商</span>
        <RouterLink to="/settings" class="setup-link">去设置</RouterLink>
      </div>
    </div>
  </div>
</template>

<style scoped>
.model-selector {
  position: relative;
}

.selector-trigger {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 12px;
  background: var(--bg-main);
  border: var(--border-base);
  color: var(--c-text-main);
  font-size: 0.85rem;
  cursor: pointer;
  transition: all 0.2s ease;
  min-width: 200px;
}

.model-selector.compact .selector-trigger {
  min-width: auto;
  padding: 4px 10px;
  font-size: 0.8rem;
}

.selector-trigger:hover {
  border-color: var(--c-primary-dim);
}

.model-selector.open .selector-trigger {
  border-color: var(--c-primary);
}

.selector-trigger .icon {
  font-size: 18px;
  color: var(--c-primary);
}

.model-name {
  flex: 1;
  text-align: left;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.arrow {
  font-size: 18px;
  color: var(--c-text-muted);
}

/* Dropdown */
.selector-dropdown {
  position: absolute;
  top: calc(100% + 4px);
  left: 0;
  right: auto;
  min-width: 280px;
  max-height: 400px;
  overflow-y: auto;
  background: var(--bg-dropdown);
  border: var(--border-accent);
  z-index: 9999;
  animation: dropIn 0.15s ease;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.3);
}

@keyframes dropIn {
  from {
    opacity: 0;
    transform: translateY(-4px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.provider-group {
  padding: 8px 0;
  border-bottom: var(--border-base);
  background: var(--bg-dropdown);
}

.provider-group:last-child {
  border-bottom: none;
}

.provider-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 12px;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.05em;
  background: var(--bg-dropdown);
}

.provider-header .material-symbols-outlined {
  font-size: 16px;
}

.model-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 10px 12px 10px 36px;
  background: var(--bg-dropdown);
  border: none;
  color: var(--c-text-main);
  font-size: 0.85rem;
  text-align: left;
  cursor: pointer;
  transition: background 0.15s ease;
}

.model-option:hover {
  background: var(--c-primary-dim);
}

.model-option.active {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.model-option-name {
  flex: 1;
}

.model-badges {
  display: flex;
  gap: 4px;
}

.badge {
  padding: 2px 6px;
  font-size: 0.6rem;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  text-transform: uppercase;
  letter-spacing: 0.03em;
}

/* No Providers */
.no-providers {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 24px;
  color: var(--c-text-muted);
  text-align: center;
}

.no-providers .material-symbols-outlined {
  font-size: 32px;
  color: var(--c-alert);
}

.setup-link {
  color: var(--c-primary);
  font-size: 0.85rem;
  text-decoration: none;
}

.setup-link:hover {
  text-decoration: underline;
}
</style>
