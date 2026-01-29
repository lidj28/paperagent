<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useProvidersStore } from '@/stores/providers'

const providersStore = useProvidersStore()

const isAddingProvider = ref(false)
const newProvider = ref({
  name: '',
  type: 'openai',
  apiHost: 'https://api.openai.com/v1',
  apiKey: '',
})

const providerTypes = [
  { value: 'openai', label: 'OpenAI', defaultHost: 'https://api.openai.com/v1' },
  { value: 'anthropic', label: 'Anthropic', defaultHost: 'https://api.anthropic.com' },
  { value: 'gemini', label: 'Google Gemini', defaultHost: 'https://generativelanguage.googleapis.com' },
  { value: 'openai-response', label: 'OpenAI Responses', defaultHost: 'https://api.openai.com/v1' },
]

onMounted(() => {
  providersStore.fetchProviders()
})

function onTypeChange() {
  const type = providerTypes.find(t => t.value === newProvider.value.type)
  if (type) {
    newProvider.value.apiHost = type.defaultHost
  }
}

async function addProvider() {
  try {
    const res = await fetch('/api/providers', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: newProvider.value.name,
        type: newProvider.value.type,
        apiHost: newProvider.value.apiHost,
        apiKey: newProvider.value.apiKey,
      }),
    })
    if (res.ok) {
      await providersStore.fetchProviders()
      isAddingProvider.value = false
      newProvider.value = { name: '', type: 'openai', apiHost: 'https://api.openai.com/v1', apiKey: '' }
    }
  } catch (e) {
    console.error('Failed to add provider:', e)
  }
}

async function deleteProvider(id: string) {
  if (!confirm('确定删除此提供商?')) return
  try {
    const res = await fetch(`/api/providers/${id}`, { method: 'DELETE' })
    if (res.ok) {
      await providersStore.fetchProviders()
    }
  } catch (e) {
    console.error('Failed to delete provider:', e)
  }
}

async function testProvider(id: string) {
  try {
    const res = await fetch(`/api/providers/${id}/test`, { method: 'POST' })
    const data = await res.json()
    if (res.ok) {
      alert(`连接成功! 发现 ${data.models?.length || 0} 个模型`)
    } else {
      alert(`连接失败: ${data.detail || '未知错误'}`)
    }
  } catch (e) {
    alert(`测试失败: ${e}`)
  }
}

async function refreshModels(id: string) {
  try {
    const res = await fetch(`/api/providers/${id}/models/refresh`, { method: 'POST' })
    if (res.ok) {
      await providersStore.fetchProviders()
      alert('模型列表已刷新')
    }
  } catch (e) {
    console.error('Failed to refresh models:', e)
  }
}
</script>

<template>
  <div class="provider-list">
    <div class="provider-actions">
      <button class="btn btn-primary" @click="isAddingProvider = true" v-if="!isAddingProvider">
        + 添加提供商
      </button>
    </div>

    <!-- Add Provider Form -->
    <div v-if="isAddingProvider" class="add-provider-form">
      <div class="form-row">
        <label>名称</label>
        <input v-model="newProvider.name" placeholder="如: My OpenAI" />
      </div>
      <div class="form-row">
        <label>类型</label>
        <select v-model="newProvider.type" @change="onTypeChange">
          <option v-for="t in providerTypes" :key="t.value" :value="t.value">
            {{ t.label }}
          </option>
        </select>
      </div>
      <div class="form-row">
        <label>API Host</label>
        <input v-model="newProvider.apiHost" placeholder="https://api.openai.com/v1" />
      </div>
      <div class="form-row">
        <label>API Key</label>
        <input v-model="newProvider.apiKey" type="password" placeholder="sk-..." />
      </div>
      <div class="form-actions">
        <button class="btn btn-primary" @click="addProvider">保存</button>
        <button class="btn btn-secondary" @click="isAddingProvider = false">取消</button>
      </div>
    </div>

    <!-- Provider List -->
    <div v-if="providersStore.isLoading" class="loading">加载中...</div>
    <div v-else-if="providersStore.providers.length === 0" class="empty">
      暂无提供商配置，点击上方按钮添加
    </div>
    <div v-else class="providers">
      <div v-for="provider in providersStore.providers" :key="provider.id" class="provider-card">
        <div class="provider-info">
          <div class="provider-name">
            {{ provider.name }}
            <span class="provider-type">{{ provider.type }}</span>
            <span v-if="provider.id === providersStore.defaultProviderId" class="default-badge">默认</span>
          </div>
          <div class="provider-host">{{ provider.apiHost }}</div>
          <div class="provider-models" v-if="provider.models.length > 0">
            {{ provider.models.length }} 个模型
          </div>
        </div>
        <div class="provider-actions">
          <button class="btn btn-sm" @click="testProvider(provider.id)">测试</button>
          <button class="btn btn-sm" @click="refreshModels(provider.id)">刷新模型</button>
          <button class="btn btn-sm btn-danger" @click="deleteProvider(provider.id)">删除</button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.provider-list {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.add-provider-form {
  background: var(--bg-panel);
  border: var(--border-base);
  border-radius: 8px;
  padding: 1rem;
}

.form-row {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  margin-bottom: 0.75rem;
}

.form-row label {
  font-size: 0.875rem;
  color: var(--c-text-muted);
}

.form-row input,
.form-row select {
  padding: 0.5rem;
  border: var(--border-base);
  border-radius: 4px;
  background: var(--bg-main);
  color: var(--c-text-main);
}

.form-actions {
  display: flex;
  gap: 0.5rem;
  margin-top: 1rem;
}

.providers {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.provider-card {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0.75rem 1rem;
  background: var(--bg-panel);
  border: var(--border-base);
  border-radius: 6px;
}

.provider-name {
  font-weight: 500;
  display: flex;
  align-items: center;
  gap: 0.5rem;
  color: var(--c-text-main);
}

.provider-type {
  font-size: 0.75rem;
  padding: 0.125rem 0.375rem;
  background: var(--bg-card);
  border-radius: 4px;
  color: var(--c-text-muted);
}

.default-badge {
  font-size: 0.75rem;
  padding: 0.125rem 0.375rem;
  background: var(--c-secondary);
  color: var(--bg-main);
  border-radius: 4px;
}

.provider-host {
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.provider-models {
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.provider-actions {
  display: flex;
  gap: 0.25rem;
}

.btn {
  padding: 0.375rem 0.75rem;
  border: var(--border-base);
  border-radius: 4px;
  background: var(--bg-main);
  color: var(--c-text-main);
  cursor: pointer;
  font-size: 0.875rem;
  transition: all 0.2s ease;
}

.btn:hover {
  background: var(--bg-panel-hover);
}

.btn-primary {
  background: var(--c-primary);
  border-color: var(--c-primary);
  color: var(--bg-main);
}

.btn-primary:hover {
  background: var(--c-primary-bright);
}

.btn-secondary {
  background: transparent;
  border: var(--border-accent);
  color: var(--c-primary);
}

.btn-secondary:hover {
  background: var(--c-primary-dim);
}

.btn-danger {
  color: var(--c-alert);
  border-color: var(--c-alert);
}

.btn-danger:hover {
  background: var(--c-alert);
  color: white;
}

.btn-sm {
  padding: 0.25rem 0.5rem;
  font-size: 0.75rem;
}

.loading,
.empty {
  text-align: center;
  padding: 2rem;
  color: var(--c-text-muted);
}
</style>
