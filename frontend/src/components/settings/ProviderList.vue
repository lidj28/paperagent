<script setup lang="ts">
/**
 * 提供商列表（左侧栏）— cherry-studio 式布局的导航部分
 * 选中状态由父级（SettingsView）持有，本组件负责展示与新增入口。
 */
import { ref, computed, onMounted, watch } from 'vue'
import { useProvidersStore } from '@/stores/providers'
import ProviderEditModal from './ProviderEditModal.vue'
import type { LLMProvider, ProviderType } from '@/types/llm'

const props = defineProps<{
  selectedId: string | null
}>()

const emit = defineEmits<{
  select: [id: string]
}>()

const store = useProvidersStore()

const searchText = ref('')
const isAddModalOpen = ref(false)

const sortedProviders = computed(() => {
  // 已启用在前，其余按 sortOrder（内置厂商 = 声明顺序），最后按名称兜底
  return [...store.providers].sort((a, b) => {
    if (a.enabled !== b.enabled) return a.enabled ? -1 : 1
    const orderA = a.sortOrder ?? 999
    const orderB = b.sortOrder ?? 999
    if (orderA !== orderB) return orderA - orderB
    return a.name.localeCompare(b.name)
  })
})

const filteredProviders = computed(() => {
  const kw = searchText.value.trim().toLowerCase()
  if (!kw) return sortedProviders.value
  return sortedProviders.value.filter(
    (p) => p.name.toLowerCase().includes(kw) || p.type.toLowerCase().includes(kw)
  )
})

function getProviderIcon(type: ProviderType): string {
  const icons: Record<string, string> = {
    openai: 'auto_awesome',
    anthropic: 'psychology',
    google: 'token',
    xai: 'rocket_launch',
    mistral: 'air',
    openrouter: 'hub',
    deepseek: 'explore',
    moonshot: 'dark_mode',
    zhipu: 'auto_stories',
    dashscope: 'cloud',
    doubao: 'local_fire_department',
    hunyuan: 'water_drop',
    minimax: 'all_inclusive',
    spark: 'flare',
    siliconflow: 'memory',
    ollama: 'computer',
    newapi: 'settings_ethernet',
    custom: 'settings',
  }
  return icons[type] || 'smart_toy'
}

function ensureSelection() {
  if (sortedProviders.value.length === 0) return
  const exists = props.selectedId && store.providers.some((p) => p.id === props.selectedId)
  if (!exists) {
    emit('select', sortedProviders.value[0].id)
  }
}

onMounted(async () => {
  await store.initialize()
  ensureSelection()
})

// provider 增删后保证选中项有效（如删除当前选中的 provider）
watch(
  () => store.providers.length,
  () => ensureSelection()
)

function handleAdded(provider?: LLMProvider) {
  isAddModalOpen.value = false
  if (provider) {
    emit('select', provider.id)
  }
}
</script>

<template>
  <div class="provider-nav">
    <div class="nav-search">
      <span class="material-symbols-outlined">search</span>
      <input v-model="searchText" class="search-input" placeholder="搜索提供商" />
    </div>

    <div class="nav-list">
      <div v-if="store.isLoading && store.providers.length === 0" class="nav-loading">
        <span class="material-symbols-outlined spinning">sync</span>
      </div>

      <button
        v-for="provider in filteredProviders"
        :key="provider.id"
        class="nav-item"
        :class="{ active: provider.id === selectedId }"
        @click="emit('select', provider.id)"
      >
        <span class="provider-icon material-symbols-outlined">{{ getProviderIcon(provider.type) }}</span>
        <div class="item-info">
          <span class="item-name">{{ provider.name }}</span>
          <span class="item-meta">{{ provider.models.length }} 个模型</span>
        </div>
        <span class="status-dot" :class="{ on: provider.enabled }" :title="provider.enabled ? '已启用' : '未启用'"></span>
      </button>

      <div v-if="!store.isLoading && filteredProviders.length === 0" class="nav-empty">
        没有匹配的提供商
      </div>
    </div>

    <button class="add-btn" @click="isAddModalOpen = true">
      <span class="material-symbols-outlined">add</span>
      添加提供商
    </button>

    <ProviderEditModal :is-open="isAddModalOpen" @close="isAddModalOpen = false" @saved="handleAdded" />
  </div>
</template>

<style scoped>
.provider-nav {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}

.nav-search {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  background: var(--bg-main);
  border: var(--border-base);
  margin-bottom: 10px;
  flex-shrink: 0;
}

.nav-search .material-symbols-outlined {
  font-size: 17px;
  color: var(--c-text-muted);
}

.nav-search:focus-within {
  border-color: var(--c-primary);
}

.nav-search .search-input {
  flex: 1;
  min-width: 0;
  padding: 0;
  background: transparent;
  border: none;
  outline: none;
  color: var(--c-text-main);
  font-size: 0.83rem;
}

.nav-list {
  flex: 1;
  overflow-y: auto;
  min-height: 0;
}

.nav-loading {
  display: flex;
  justify-content: center;
  padding: 24px;
  color: var(--c-text-muted);
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 10px;
  background: transparent;
  border: 1px solid transparent;
  color: var(--c-text-main);
  cursor: pointer;
  text-align: left;
  transition: all 0.15s ease;
}

.nav-item:hover {
  background: var(--c-primary-dim);
}

.nav-item.active {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
}

.provider-icon {
  font-size: 20px;
  color: var(--c-text-muted);
  flex-shrink: 0;
}

.nav-item.active .provider-icon {
  color: var(--c-primary);
}

.item-info {
  flex: 1;
  min-width: 0;
}

.item-name {
  display: block;
  font-size: 0.85rem;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.item-meta {
  display: block;
  font-size: 0.68rem;
  color: var(--c-text-muted);
}

.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--c-text-muted);
  opacity: 0.4;
  flex-shrink: 0;
}

.status-dot.on {
  background: var(--c-secondary);
  opacity: 1;
}

.nav-empty {
  padding: 20px;
  text-align: center;
  font-size: 0.8rem;
  color: var(--c-text-muted);
}

.add-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 10px;
  margin-top: 10px;
  background: transparent;
  border: 1px dashed var(--c-text-muted);
  color: var(--c-text-muted);
  font-size: 0.82rem;
  cursor: pointer;
  transition: all 0.2s ease;
  flex-shrink: 0;
}

.add-btn:hover {
  border-color: var(--c-primary);
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.add-btn .material-symbols-outlined {
  font-size: 17px;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
