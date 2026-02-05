<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { useProvidersStore } from '@/stores/providers'
import { BUILT_IN_PROVIDERS, getBuiltInProviderConfig } from '@/config/providers'
import type { LLMProvider, ProviderType, LLMModel, EndpointType } from '@/types/llm'

const props = defineProps<{
  provider?: LLMProvider | null
  isOpen: boolean
}>()

const emit = defineEmits<{
  close: []
  saved: []
}>()

const store = useProvidersStore()

const isTesting = ref(false)
const testResult = ref<{ success: boolean; error?: string } | null>(null)
const showAddModel = ref(false)

// Form state
const form = ref({
  id: '',
  type: 'custom' as ProviderType,
  name: '',
  apiHost: '',
  apiKey: '',
  enabled: true,
  models: [] as LLMModel[],
})

const newModel = ref({
  id: '',
  name: '',
  group: '',
  endpointType: 'openai' as EndpointType,
  contextLength: 128000,
})

// Reset form when modal opens
watch(
  () => props.isOpen,
  (open) => {
    if (open && props.provider) {
      form.value = {
        id: props.provider.id,
        type: props.provider.type,
        name: props.provider.name,
        apiHost: props.provider.apiHost,
        apiKey: props.provider.apiKey,
        enabled: props.provider.enabled,
        models: [...props.provider.models],
      }
    } else if (open) {
      form.value = {
        id: '',
        type: 'custom',
        name: '',
        apiHost: '',
        apiKey: '',
        enabled: true,
        models: [],
      }
    }
    testResult.value = null
    showAddModel.value = false
  }
)

// Update form when type changes (for new providers)
watch(
  () => form.value.type,
  (type) => {
    if (!props.provider) {
      const config = getBuiltInProviderConfig(type)
      if (config) {
        form.value.name = config.name
        form.value.apiHost = config.defaultApiHost
      }
    }
  }
)

const isEditing = computed(() => !!props.provider)
const builtInConfig = computed(() => getBuiltInProviderConfig(form.value.type))

const providerModels = computed(() => {
  return form.value.models
})

async function handleTest() {
  isTesting.value = true
  testResult.value = null

  // Temporarily save for testing
  const tempId = form.value.id || crypto.randomUUID()
  store.upsertProvider({ ...form.value, id: tempId } as LLMProvider & { type: ProviderType })

  const result = await store.testConnection(tempId)
  testResult.value = result

  // Remove temp if it was new
  if (!form.value.id) {
    store.removeProvider(tempId)
  }

  isTesting.value = false
}

function handleSave() {
  store.upsertProvider(form.value as LLMProvider & { type: ProviderType })
  emit('saved')
  emit('close')
}

function handleAddModel() {
  if (!newModel.value.id) return

  const model: LLMModel = {
    id: newModel.value.id,
    name: newModel.value.name || newModel.value.id,
    providerId: form.value.id || '',
    group: newModel.value.group || undefined,
    endpointType: newModel.value.endpointType,
    contextLength: newModel.value.contextLength,
    capabilities: { text: true, stream: true, vision: false, functionCall: true, embedding: false, reasoning: false },
    isCustom: true,
  }

  form.value.models.push(model)
  newModel.value = { id: '', name: '', group: '', endpointType: 'openai', contextLength: 128000 }
  showAddModel.value = false
}

function handleRemoveModel(modelId: string) {
  form.value.models = form.value.models.filter((m) => m.id !== modelId)
}

function toggleFunctionCall(model: LLMModel) {
  if (!model.isCustom) return
  model.capabilities.functionCall = !model.capabilities.functionCall
}
</script>

<template>
  <Teleport to="body">
    <div v-if="isOpen" class="modal-overlay" @click.self="emit('close')">
      <div class="modal-content">
        <div class="modal-header">
          <h2>{{ isEditing ? '编辑提供商' : '添加提供商' }}</h2>
          <button class="close-btn" @click="emit('close')">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>

        <div class="modal-body">
          <!-- Provider Type -->
          <div class="form-group">
            <label>提供商类型</label>
            <select v-model="form.type" class="form-input">
              <option v-for="bp in BUILT_IN_PROVIDERS" :key="bp.type" :value="bp.type">
                {{ bp.name }}
              </option>
              <option value="custom">自定义 (OpenAI 兼容)</option>
            </select>
          </div>

          <!-- Name -->
          <div class="form-group">
            <label>显示名称</label>
            <input
              v-model="form.name"
              class="form-input"
              :placeholder="builtInConfig?.name || 'My Provider'"
            />
          </div>

          <!-- API Host -->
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

          <!-- Test Result -->
          <div
            v-if="testResult"
            class="test-result"
            :class="{ success: testResult.success }"
          >
            <span class="material-symbols-outlined">
              {{ testResult.success ? 'check_circle' : 'error' }}
            </span>
            <span>{{ testResult.success ? '连接成功!' : testResult.error }}</span>
          </div>

          <!-- Models Section (always visible) -->
          <div class="models-section">
            <div class="section-header">
              <h3>模型列表</h3>
              <button class="btn-ghost small" @click="showAddModel = !showAddModel">
                <span class="material-symbols-outlined">{{ showAddModel ? 'remove' : 'add' }}</span>
                {{ showAddModel ? '取消' : '添加模型' }}
              </button>
            </div>

            <!-- Add Model Form -->
            <div v-if="showAddModel" class="add-model-modal">
              <div class="add-model-header">
                <h4>添加模型</h4>
                <button class="close-btn" @click="showAddModel = false">
                  <span class="material-symbols-outlined">close</span>
                </button>
              </div>
              <div class="add-model-body">
                <div class="field-row">
                  <label class="field-label">
                    <span class="required">*</span> 模型 ID
                    <span class="material-symbols-outlined help-icon" title="模型的唯一标识符，如 gpt-4o、claude-3-opus">help</span>
                  </label>
                  <input
                    v-model="newModel.id"
                    class="field-input"
                    placeholder="必填 例如 gpt-3.5-turbo"
                  />
                </div>
                <div class="field-row">
                  <label class="field-label">
                    模型名称
                    <span class="material-symbols-outlined help-icon" title="显示名称，不填则使用模型ID">help</span>
                  </label>
                  <input
                    v-model="newModel.name"
                    class="field-input"
                    placeholder="例如 GPT-4"
                  />
                </div>
                <div class="field-row">
                  <label class="field-label">
                    分组名称
                    <span class="material-symbols-outlined help-icon" title="用于分类模型，如 ChatGPT、Claude">help</span>
                  </label>
                  <input
                    v-model="newModel.group"
                    class="field-input"
                    placeholder="例如 ChatGPT"
                  />
                </div>
                <div class="field-row">
                  <label class="field-label">
                    <span class="required">*</span> 端点类型
                    <span class="material-symbols-outlined help-icon" title="API 端点类型">help</span>
                  </label>
                  <select v-model="newModel.endpointType" class="field-input">
                    <option value="openai">OpenAI</option>
                    <option value="openai-response">OpenAI-Response</option>
                    <option value="anthropic">Anthropic</option>
                    <option value="gemini">Gemini</option>
                    <option value="openai-image">图像生成 (OpenAI)</option>
                    <option value="jina-rerank">Jina 重排序</option>
                    <option value="embeddings">Embeddings</option>
                  </select>
                </div>
              </div>
              <div class="add-model-footer">
                <button class="btn-primary" :disabled="!newModel.id" @click="handleAddModel">
                  添加模型
                </button>
              </div>
            </div>

            <!-- Model List -->
            <div class="model-list">
              <div
                v-for="model in providerModels"
                :key="model.id"
                class="model-item"
                :class="{ custom: model.isCustom }"
              >
                <div class="model-info">
                  <span class="model-name">{{ model.name }}</span>
                  <span class="model-id">{{ model.id }}</span>
                </div>
                <div class="model-badges">
                  <span v-if="model.group" class="badge group">{{ model.group }}</span>
                  <span v-if="model.endpointType" class="badge endpoint">{{ model.endpointType }}</span>
                  <span v-if="model.capabilities.vision" class="badge">Vision</span>
                  <span
                    v-if="model.isCustom"
                    class="badge function-call clickable"
                    :class="{ enabled: model.capabilities.functionCall }"
                    title="点击切换工具调用支持"
                    @click="toggleFunctionCall(model)"
                  >
                    <span class="material-symbols-outlined">{{ model.capabilities.functionCall ? 'build' : 'build_circle' }}</span>
                    {{ model.capabilities.functionCall ? 'Tool Call' : 'No Tools' }}
                  </span>
                  <span v-if="model.isCustom" class="badge custom">自定义</span>
                </div>
                <button
                  v-if="model.isCustom"
                  class="btn-icon"
                  @click="handleRemoveModel(model.id)"
                >
                  <span class="material-symbols-outlined">close</span>
                </button>
              </div>
            </div>
          </div>
        </div>

        <div class="modal-footer">
          <button class="btn-ghost" :disabled="isTesting" @click="handleTest">
            <span v-if="isTesting" class="material-symbols-outlined spinning">sync</span>
            <span v-else class="material-symbols-outlined">network_check</span>
            测试连接
          </button>
          <button class="btn-cyber" @click="handleSave">
            保存
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.modal-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.7);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

:global([data-theme="light"]) .modal-overlay {
  background: transparent;
}

.modal-content {
  background: var(--bg-card);
  border: var(--border-base);
  width: 90%;
  max-width: 500px;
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

.form-input.small {
  padding: 8px 10px;
  font-size: 0.85rem;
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

/* Models Section */
.models-section {
  margin-top: 20px;
  padding-top: 20px;
  border-top: var(--border-base);
}

.section-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}

.section-header h3 {
  font-size: 0.85rem;
  font-weight: 600;
  margin: 0;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

/* Add Model Modal */
.add-model-modal {
  background: var(--bg-card);
  border: var(--border-accent);
  margin-bottom: 16px;
}

.add-model-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  border-bottom: var(--border-base);
}

.add-model-header h4 {
  margin: 0;
  font-size: 0.9rem;
  font-weight: 600;
}

.add-model-body {
  padding: 16px;
}

.field-row {
  display: flex;
  align-items: center;
  margin-bottom: 16px;
}

.field-row:last-child {
  margin-bottom: 0;
}

.field-label {
  display: flex;
  align-items: center;
  gap: 4px;
  width: 100px;
  flex-shrink: 0;
  font-size: 0.85rem;
  color: var(--c-text-main);
}

.field-label .required {
  color: #ff6b6b;
}

.field-label .help-icon {
  font-size: 14px;
  color: var(--c-text-muted);
  cursor: help;
}

.field-input {
  flex: 1;
  padding: 10px 12px;
  background: var(--bg-main);
  border: var(--border-base);
  color: var(--c-text-main);
  font-size: 0.85rem;
}

.field-input:focus {
  outline: none;
  border-color: var(--c-primary);
}

.field-input::placeholder {
  color: var(--c-text-muted);
}

.add-model-footer {
  display: flex;
  justify-content: flex-end;
  padding: 12px 16px;
  border-top: var(--border-base);
}

.btn-primary {
  padding: 8px 20px;
  background: var(--c-secondary);
  border: none;
  color: #fff;
  font-size: 0.85rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-primary:hover:not(:disabled) {
  opacity: 0.9;
}

.btn-primary:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.form-row {
  display: flex;
  gap: 8px;
}

.form-row .form-input {
  flex: 1;
}

.add-model-form > .btn-ghost {
  align-self: flex-end;
}

.model-list {
  max-height: 200px;
  overflow-y: auto;
}

.model-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  background: var(--bg-main);
  margin-bottom: 4px;
}

.model-item.custom {
  background: var(--c-primary-dim);
}

.model-info {
  flex: 1;
  min-width: 0;
}

.model-name {
  display: block;
  font-size: 0.85rem;
  font-weight: 500;
}

.model-id {
  display: block;
  font-size: 0.7rem;
  color: var(--c-text-muted);
}

.model-badges {
  display: flex;
  gap: 4px;
}

.badge {
  padding: 2px 6px;
  font-size: 0.65rem;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  text-transform: uppercase;
}

.badge.custom {
  background: rgba(255, 200, 100, 0.2);
  color: #ffc864;
}

.badge.group {
  background: rgba(100, 200, 255, 0.2);
  color: #64c8ff;
}

.badge.endpoint {
  background: rgba(200, 100, 255, 0.2);
  color: #c864ff;
}

.badge.function-call {
  display: flex;
  align-items: center;
  gap: 4px;
  background: rgba(150, 150, 150, 0.2);
  color: #888;
}

.badge.function-call.enabled {
  background: rgba(100, 255, 100, 0.2);
  color: #64ff64;
}

.badge.function-call .material-symbols-outlined {
  font-size: 12px;
}

.badge.clickable {
  cursor: pointer;
  transition: all 0.2s ease;
}

.badge.clickable:hover {
  transform: scale(1.05);
  box-shadow: 0 0 8px rgba(100, 255, 100, 0.3);
}

.btn-icon {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  padding: 4px;
}

.btn-icon:hover {
  color: var(--c-alert);
}

.btn-icon .material-symbols-outlined {
  font-size: 16px;
}

/* Modal Footer */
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

.btn-ghost.small {
  padding: 4px 8px;
  font-size: 0.75rem;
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

.btn-cyber:hover {
  background: var(--c-primary-bright);
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
