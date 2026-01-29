<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useProvidersStore } from '@/stores/providers'
import { getBuiltInProviderConfig, BUILT_IN_PROVIDERS } from '@/config/providers'
import ProviderEditModal from './ProviderEditModal.vue'
import type { LLMProvider, ProviderType } from '@/types/llm'

const store = useProvidersStore()

const editingProvider = ref<LLMProvider | null>(null)
const isModalOpen = ref(false)
const testingId = ref<string | null>(null)
const testResults = ref<Record<string, { success: boolean; error?: string }>>({})

onMounted(() => {
  store.initialize()
})

function openEditModal(provider?: LLMProvider) {
  editingProvider.value = provider || null
  isModalOpen.value = true
}

function closeModal() {
  isModalOpen.value = false
  editingProvider.value = null
}

async function handleTest(provider: LLMProvider) {
  testingId.value = provider.id
  testResults.value[provider.id] = { success: false }

  const result = await store.testConnection(provider.id)
  testResults.value[provider.id] = result
  testingId.value = null
}

function handleToggle(provider: LLMProvider) {
  // Only allow enabling if API key is set (or not required)
  const config = getBuiltInProviderConfig(provider.type)
  if (!provider.enabled && config?.apiKeyRequired && !provider.apiKey) {
    openEditModal(provider)
    return
  }
  store.toggleProvider(provider.id)
}

function getProviderIcon(type: ProviderType): string {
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

const sortedProviders = computed(() => {
  // Built-in first, then custom, sorted by name
  return [...store.providers].sort((a, b) => {
    if (a.isBuiltIn !== b.isBuiltIn) return a.isBuiltIn ? -1 : 1
    return a.name.localeCompare(b.name)
  })
})
</script>

<template>
  <div class="provider-list">
    <div class="list-header">
      <div class="header-info">
        <span class="header-count">{{ store.enabledProviders.length }} / {{ store.providers.length }} 已启用</span>
      </div>
      <button class="btn-ghost" @click="openEditModal()">
        <span class="material-symbols-outlined">add</span>
        添加提供商
      </button>
    </div>

    <div class="providers-grid">
      <div
        v-for="provider in sortedProviders"
        :key="provider.id"
        class="provider-card"
        :class="{ enabled: provider.enabled, testing: testingId === provider.id }"
      >
        <div class="provider-header">
          <span class="provider-icon material-symbols-outlined">{{ getProviderIcon(provider.type) }}</span>
          <div class="provider-info">
            <span class="provider-name">{{ provider.name }}</span>
            <span class="provider-type">{{ provider.type.toUpperCase() }}</span>
          </div>
          <button
            class="toggle-btn"
            :class="{ active: provider.enabled }"
            @click="handleToggle(provider)"
          >
            {{ provider.enabled ? 'ON' : 'OFF' }}
          </button>
        </div>

        <div class="provider-details">
          <div class="detail-row">
            <span class="detail-label">API Host:</span>
            <span class="detail-value truncate">{{ provider.apiHost }}</span>
          </div>
          <div class="detail-row">
            <span class="detail-label">API Key:</span>
            <span class="detail-value">
              {{ provider.apiKey ? '••••••••' + provider.apiKey.slice(-4) : '未设置' }}
            </span>
          </div>
          <div class="detail-row">
            <span class="detail-label">模型数量:</span>
            <span class="detail-value">{{ provider.models.length }}</span>
          </div>
        </div>

        <div v-if="testResults[provider.id]" class="test-result" :class="{ success: testResults[provider.id].success }">
          <span class="material-symbols-outlined">
            {{ testResults[provider.id].success ? 'check_circle' : 'error' }}
          </span>
          <span>{{ testResults[provider.id].success ? '连接成功' : testResults[provider.id].error }}</span>
        </div>

        <div class="provider-actions">
          <button class="btn-ghost" :disabled="testingId === provider.id" @click="handleTest(provider)">
            <span v-if="testingId === provider.id" class="material-symbols-outlined spinning">sync</span>
            <span v-else class="material-symbols-outlined">network_check</span>
            测试
          </button>
          <button class="btn-ghost" @click="openEditModal(provider)">
            <span class="material-symbols-outlined">edit</span>
            编辑
          </button>
          <button
            v-if="!provider.isBuiltIn"
            class="btn-ghost danger"
            @click="store.removeProvider(provider.id)"
          >
            <span class="material-symbols-outlined">delete</span>
          </button>
        </div>
      </div>
    </div>

    <ProviderEditModal
      :is-open="isModalOpen"
      :provider="editingProvider"
      @close="closeModal"
      @saved="closeModal"
    />
  </div>
</template>

<style scoped>
.provider-list {
  width: 100%;
}

.list-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}

.header-count {
  font-size: 0.8rem;
  color: var(--c-text-muted);
}

.providers-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 16px;
}

.provider-card {
  padding: 16px;
  background: var(--bg-main);
  border: var(--border-base);
  transition: all 0.2s ease;
}

.provider-card:hover {
  border-color: var(--c-primary-dim);
}

.provider-card.enabled {
  border-color: var(--c-primary);
}

.provider-card.testing {
  opacity: 0.7;
}

.provider-header {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 12px;
}

.provider-icon {
  font-size: 28px;
  color: var(--c-text-muted);
}

.provider-card.enabled .provider-icon {
  color: var(--c-primary);
}

.provider-info {
  flex: 1;
}

.provider-name {
  display: block;
  font-weight: 600;
  font-size: 0.95rem;
}

.provider-type {
  display: block;
  font-size: 0.7rem;
  color: var(--c-text-muted);
  letter-spacing: 0.05em;
}

.toggle-btn {
  padding: 4px 12px;
  font-size: 0.7rem;
  background: transparent;
  border: 1px solid var(--c-primary);
  color: var(--c-primary);
  cursor: pointer;
  transition: all 0.2s ease;
}

.toggle-btn.active {
  background: var(--c-primary);
  color: var(--bg-main);
}

.provider-details {
  margin-bottom: 12px;
  padding: 8px 0;
  border-top: 1px solid rgba(255, 255, 255, 0.05);
}

.detail-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 0.8rem;
  padding: 4px 0;
}

.detail-label {
  color: var(--c-text-muted);
}

.detail-value {
  color: var(--c-text-main);
}

.detail-value.truncate {
  max-width: 180px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.test-result {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px;
  margin-bottom: 12px;
  background: rgba(255, 100, 100, 0.1);
  border: 1px solid rgba(255, 100, 100, 0.3);
  font-size: 0.8rem;
  color: var(--c-alert);
}

.test-result.success {
  background: rgba(100, 255, 150, 0.1);
  border-color: rgba(100, 255, 150, 0.3);
  color: var(--c-secondary);
}

.test-result .material-symbols-outlined {
  font-size: 16px;
}

.provider-actions {
  display: flex;
  gap: 8px;
  padding-top: 12px;
  border-top: 1px solid rgba(255, 255, 255, 0.05);
}

.btn-ghost {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 10px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.75rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-ghost:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.btn-ghost:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.btn-ghost.danger:hover {
  background: rgba(255, 100, 100, 0.1);
  color: var(--c-alert);
  border-color: var(--c-alert);
}

.btn-ghost .material-symbols-outlined {
  font-size: 16px;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

@media (max-width: 900px) {
  .providers-grid {
    grid-template-columns: 1fr;
  }
}
</style>
