<script setup lang="ts">
/**
 * 添加提供商弹窗 — 仅负责创建（编辑在 ProviderDetailPanel 中进行）
 */
import { ref, computed, watch } from 'vue'
import { useProvidersStore } from '@/stores/providers'
import { BUILT_IN_PROVIDERS, getBuiltInProviderConfig } from '@/config/providers'
import { testProviderConnection } from '@/services/llm'
import type { LLMProvider, ProviderType } from '@/types/llm'

const props = defineProps<{
  isOpen: boolean
}>()

const emit = defineEmits<{
  close: []
  saved: [provider?: LLMProvider]
}>()

const store = useProvidersStore()

const isTesting = ref(false)
const saving = ref(false)
const testResult = ref<{ success: boolean; error?: string } | null>(null)

const form = ref({
  type: 'custom' as ProviderType,
  name: '',
  apiHost: '',
  apiKey: '',
})

watch(
  () => props.isOpen,
  (open) => {
    if (open) {
      form.value = { type: 'custom', name: '', apiHost: '', apiKey: '' }
      testResult.value = null
    }
  }
)

// 切换类型时带出内置默认值
watch(
  () => form.value.type,
  (type) => {
    const config = getBuiltInProviderConfig(type)
    form.value.name = config?.name || ''
    form.value.apiHost = config?.defaultApiHost || ''
    testResult.value = null
  }
)

const builtInConfig = computed(() => getBuiltInProviderConfig(form.value.type))

async function handleTest() {
  isTesting.value = true
  testResult.value = null
  testResult.value = await testProviderConnection(form.value.type, form.value.apiHost, form.value.apiKey)
  isTesting.value = false
}

async function handleSave() {
  saving.value = true
  try {
    const created = await store.upsertProvider({
      type: form.value.type,
      name: form.value.name.trim() || builtInConfig.value?.name || 'Custom Provider',
      apiHost: form.value.apiHost.trim(),
      apiKey: form.value.apiKey,
      enabled: true,
    })
    emit('saved', created)
    emit('close')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Teleport to="body">
    <div v-if="isOpen" class="modal-overlay" @click.self="emit('close')">
      <div class="modal-content">
        <div class="modal-header">
          <h2>添加提供商</h2>
          <button class="close-btn" @click="emit('close')">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>

        <div class="modal-body">
          <!-- 提供商类型 -->
          <div class="form-group">
            <label>提供商类型</label>
            <select v-model="form.type" class="form-input">
              <option v-for="bp in BUILT_IN_PROVIDERS" :key="bp.type" :value="bp.type">
                {{ bp.name }}
              </option>
              <option value="custom">自定义 (OpenAI 兼容)</option>
            </select>
          </div>

          <!-- 显示名称 -->
          <div class="form-group">
            <label>显示名称</label>
            <input
              v-model="form.name"
              class="form-input"
              :placeholder="builtInConfig?.name || 'My Provider'"
            />
          </div>

          <!-- API 地址 -->
          <div class="form-group">
            <label>API 地址</label>
            <input
              v-model="form.apiHost"
              class="form-input"
              :placeholder="builtInConfig?.defaultApiHost || 'https://api.example.com/v1'"
            />
          </div>

          <!-- API Key -->
          <div class="form-group">
            <label>API Key</label>
            <input
              v-model="form.apiKey"
              type="password"
              class="form-input"
              :placeholder="builtInConfig?.apiKeyPlaceholder || 'sk-...'"
            />
            <a
              v-if="builtInConfig?.helpUrl"
              :href="builtInConfig.helpUrl"
              target="_blank"
              class="help-link"
            >
              获取 API Key →
            </a>
          </div>

          <!-- 测试结果 -->
          <div v-if="testResult" class="test-result" :class="{ success: testResult.success }">
            <span class="material-symbols-outlined">
              {{ testResult.success ? 'check_circle' : 'error' }}
            </span>
            <span>{{ testResult.success ? '连接成功!' : testResult.error }}</span>
          </div>

          <p class="tip">保存后可在详情面板中「管理模型」在线获取模型列表。</p>
        </div>

        <div class="modal-footer">
          <button class="btn-ghost" :disabled="isTesting" @click="handleTest">
            <span class="material-symbols-outlined" :class="{ spinning: isTesting }">
              {{ isTesting ? 'sync' : 'network_check' }}
            </span>
            测试连接
          </button>
          <button class="btn-cyber" :disabled="saving" @click="handleSave">
            {{ saving ? '保存中...' : '保存' }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.7);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

:global([data-theme="light"]) .modal-overlay {
  background: rgba(0, 0, 0, 0.35);
}

.modal-content {
  background: var(--bg-card);
  border: var(--border-base);
  width: 90%;
  max-width: 460px;
  max-height: 80vh;
  overflow-y: auto;
}

:global([data-theme="light"]) .modal-content {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.15), 0 2px 10px rgba(0, 0, 0, 0.1);
}

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 20px;
  border-bottom: var(--border-base);
}

.modal-header h2 {
  font-size: 1rem;
  font-weight: 600;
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

.modal-body {
  padding: 20px;
}

.form-group {
  margin-bottom: 16px;
}

.form-group label {
  display: block;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  margin-bottom: 6px;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.form-input {
  width: 100%;
  padding: 10px 12px;
  background: var(--bg-main);
  border: var(--border-base);
  color: var(--c-text-main);
  font-size: 0.9rem;
}

.form-input:focus {
  outline: none;
  border-color: var(--c-primary);
}

.help-link {
  display: inline-block;
  margin-top: 6px;
  font-size: 0.75rem;
  color: var(--c-primary);
  text-decoration: none;
}

.help-link:hover {
  text-decoration: underline;
}

.test-result {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px;
  background: rgba(255, 100, 100, 0.1);
  border: 1px solid rgba(255, 100, 100, 0.3);
  margin-bottom: 16px;
  font-size: 0.85rem;
  color: var(--c-alert);
}

.test-result.success {
  background: rgba(100, 255, 150, 0.1);
  border-color: rgba(100, 255, 150, 0.3);
  color: var(--c-secondary);
}

.test-result .material-symbols-outlined {
  font-size: 18px;
}

.tip {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  margin: 0;
}

.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  padding: 16px 20px;
  border-top: var(--border-base);
}

.btn-ghost {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 14px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-ghost:hover:not(:disabled) {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.btn-ghost:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.btn-ghost .material-symbols-outlined {
  font-size: 16px;
}

.btn-cyber {
  padding: 8px 20px;
  background: var(--c-primary);
  border: 1px solid var(--c-primary);
  color: var(--bg-main);
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-cyber:hover:not(:disabled) {
  background: var(--c-primary-bright);
}

.btn-cyber:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
