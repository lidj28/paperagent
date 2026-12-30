<script setup lang="ts">
/**
 * 提供商详情面板（右侧）— API 配置 + 模型分组管理
 * 配合左侧 ProviderList 构成 cherry-studio 式的模型设置布局。
 */
import { ref, computed, watch } from 'vue'
import { useProvidersStore } from '@/stores/providers'
import { getBuiltInProviderConfig } from '@/config/providers'
import { groupModels } from '@/utils/modelUtils'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import ModelListGroup from './ModelListGroup.vue'
import ModelEditPopup from './ModelEditPopup.vue'
import ModelManagePopup from './ModelManagePopup.vue'
import type { LLMProvider, LLMModel } from '@/types/llm'

const props = defineProps<{
  provider: LLMProvider
}>()

const emit = defineEmits<{
  deleted: []
}>()

const store = useProvidersStore()

const builtInConfig = computed(() => getBuiltInProviderConfig(props.provider.type))

// ==================== API 配置（失焦保存） ====================
const apiKeyDraft = ref(props.provider.apiKey)
const apiHostDraft = ref(props.provider.apiHost)
const showApiKey = ref(false)

watch(
  () => props.provider.id,
  () => {
    apiKeyDraft.value = props.provider.apiKey
    apiHostDraft.value = props.provider.apiHost
    showApiKey.value = false
    testResult.value = null
    modelSearch.value = ''
  }
)

async function saveApiKey() {
  const { id, apiKey } = props.provider
  const value = apiKeyDraft.value
  if (value === apiKey) return true
  testResult.value = null
  try {
    await store.updateApiKey(id, value)
    return true
  } catch {
    if (props.provider.id === id && apiKeyDraft.value === value) apiKeyDraft.value = props.provider.apiKey
    return false
  }
}

async function saveApiHost() {
  const { id, apiHost } = props.provider
  const value = apiHostDraft.value
  if (value === apiHost) return true
  testResult.value = null
  try {
    await store.updateApiHost(id, value)
    return true
  } catch {
    if (props.provider.id === id && apiHostDraft.value === value) apiHostDraft.value = props.provider.apiHost
    return false
  }
}

// ==================== 测试连接 ====================
const isTesting = ref(false)
const testResult = ref<{ success: boolean; error?: string } | null>(null)

async function handleTest() {
  const id = props.provider.id
  isTesting.value = true
  testResult.value = null
  try {
    if (!await saveApiKey() || props.provider.id !== id || !await saveApiHost()) return
    const result = await store.testConnection(id)
    if (props.provider.id === id) testResult.value = result
  } finally {
    isTesting.value = false
  }
}

// ==================== 提供商操作 ====================
// 样式化确认弹窗（替代原生 confirm）
const confirmVisible = ref(false)
const confirmTitle = ref('')
const confirmMessage = ref('')
let confirmAction: (() => Promise<void>) | null = null

function askConfirm(title: string, message: string, action: () => Promise<void>) {
  confirmTitle.value = title
  confirmMessage.value = message
  confirmAction = action
  confirmVisible.value = true
}

async function handleConfirmed() {
  const action = confirmAction
  confirmAction = null
  if (action) await action().catch(() => { /* store.error is shown above the panel */ })
}

async function handleToggle() {
  await store.toggleProvider(props.provider.id).catch(() => { /* store restores its last confirmed state */ })
}

function handleDeleteProvider() {
  if (props.provider.isBuiltIn) return
  const id = props.provider.id
  askConfirm(
    '删除提供商',
    `确定删除提供商 "${props.provider.name}"？其下所有模型配置将一并删除。`,
    async () => {
      await store.removeProvider(id)
      emit('deleted')
    }
  )
}

// ==================== 模型列表 ====================
const modelSearch = ref('')
const showManagePopup = ref(false)
const showEditPopup = ref(false)
const editingModel = ref<LLMModel | null>(null)

const filteredModels = computed(() => {
  const kw = modelSearch.value.trim().toLowerCase()
  if (!kw) return props.provider.models
  return props.provider.models.filter(
    (m) => m.id.toLowerCase().includes(kw) || m.name.toLowerCase().includes(kw)
  )
})

const groupedModels = computed(() => groupModels(filteredModels.value))

function openEditModel(model: LLMModel) {
  editingModel.value = model
  showEditPopup.value = true
}

function openAddModel() {
  editingModel.value = null
  showEditPopup.value = true
}

function handleRemoveModel(model: LLMModel) {
  const providerId = props.provider.id
  askConfirm('移除模型', `确定移除模型 "${model.name}"？`, async () => {
    await store.removeModel(providerId, model.id)
  })
}

async function handleSetDefault(model: LLMModel) {
  await store.setActiveModel(props.provider.id, model.id)
}
</script>

<template>
  <div class="provider-detail">
    <!-- 头部 -->
    <div class="detail-header">
      <div class="header-title">
        <h3>{{ provider.name }}</h3>
        <span class="type-badge">{{ provider.type.toUpperCase() }}</span>
      </div>
      <div class="header-actions">
        <button
          v-if="!provider.isBuiltIn"
          class="icon-btn danger"
          title="删除提供商"
          @click="handleDeleteProvider"
        >
          <span class="material-symbols-outlined">delete</span>
        </button>
        <button class="toggle-btn" :class="{ active: provider.enabled }" @click="handleToggle">
          {{ provider.enabled ? '已启用' : '未启用' }}
        </button>
      </div>
    </div>

    <!-- API 配置 -->
    <div class="config-section">
      <div class="form-group">
        <label>API Key</label>
        <div class="input-with-action">
          <input
            v-model="apiKeyDraft"
            :type="showApiKey ? 'text' : 'password'"
            class="form-input"
            :placeholder="builtInConfig?.apiKeyPlaceholder || 'sk-...'"
            @blur="saveApiKey"
          />
          <button class="icon-btn" :title="showApiKey ? '隐藏' : '显示'" @click="showApiKey = !showApiKey">
            <span class="material-symbols-outlined">{{ showApiKey ? 'visibility_off' : 'visibility' }}</span>
          </button>
        </div>
        <a v-if="builtInConfig?.helpUrl" :href="builtInConfig.helpUrl" target="_blank" class="help-link">
          获取 API Key →
        </a>
      </div>

      <div class="form-group">
        <label>API 地址</label>
        <input
          v-model="apiHostDraft"
          class="form-input"
          :placeholder="builtInConfig?.defaultApiHost || 'https://api.example.com/v1'"
          @blur="saveApiHost"
        />
      </div>

      <div class="test-row">
        <button class="btn-ghost" :disabled="isTesting" @click="handleTest">
          <span class="material-symbols-outlined" :class="{ spinning: isTesting }">
            {{ isTesting ? 'sync' : 'network_check' }}
          </span>
          测试连接
        </button>
        <span v-if="testResult" class="test-result" :class="{ success: testResult.success }">
          <span class="material-symbols-outlined">
            {{ testResult.success ? 'check_circle' : 'error' }}
          </span>
          {{ testResult.success ? '连接成功' : testResult.error }}
        </span>
      </div>
    </div>

    <!-- 模型列表 -->
    <div class="models-section">
      <div class="models-header">
        <h4>模型列表 <span class="model-count">{{ provider.models.length }}</span></h4>
        <div class="models-actions">
          <button class="btn-ghost" @click="showManagePopup = true">
            <span class="material-symbols-outlined">cloud_download</span>
            管理模型
          </button>
          <button class="btn-ghost" @click="openAddModel">
            <span class="material-symbols-outlined">add</span>
            手动添加
          </button>
        </div>
      </div>

      <div v-if="provider.models.length > 6" class="model-search">
        <span class="material-symbols-outlined">search</span>
        <input v-model="modelSearch" class="search-input" placeholder="搜索模型" />
      </div>

      <!-- 空状态 -->
      <div v-if="provider.models.length === 0" class="empty-models">
        <span class="material-symbols-outlined">smart_toy</span>
        <p>还没有添加模型</p>
        <p class="hint">点击「管理模型」从 API 在线获取，或「手动添加」录入模型 ID</p>
      </div>

      <div v-else-if="groupedModels.length === 0" class="empty-models">
        <span class="material-symbols-outlined">search_off</span>
        <p>没有匹配的模型</p>
      </div>

      <!-- 分组列表 -->
      <div v-else class="model-groups">
        <ModelListGroup
          v-for="g in groupedModels"
          :key="g.group"
          :group="g.group"
          :models="g.models"
          :provider-id="provider.id"
          :active-model="store.activeModel"
          @edit="openEditModel"
          @remove="handleRemoveModel"
          @set-default="handleSetDefault"
        />
      </div>
    </div>

    <!-- 弹窗 -->
    <ModelManagePopup :provider="provider" :is-open="showManagePopup" @close="showManagePopup = false" />
    <ModelEditPopup
      :provider="provider"
      :model="editingModel"
      :is-open="showEditPopup"
      @close="showEditPopup = false"
    />
    <ConfirmDialog
      v-model:visible="confirmVisible"
      :title="confirmTitle"
      :message="confirmMessage"
      confirm-text="确定"
      cancel-text="取消"
      variant="danger"
      @confirm="handleConfirmed"
    />
  </div>
</template>

<style scoped>
.provider-detail {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.detail-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding-bottom: 14px;
  border-bottom: var(--border-base);
  margin-bottom: 16px;
}

.header-title {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.header-title h3 {
  font-size: 1.05rem;
  margin: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.type-badge {
  padding: 2px 8px;
  font-size: 0.65rem;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  flex-shrink: 0;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.toggle-btn {
  padding: 6px 16px;
  font-size: 0.75rem;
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

.config-section {
  margin-bottom: 20px;
}

.form-group {
  margin-bottom: 14px;
}

.form-group label {
  display: block;
  font-size: 0.72rem;
  color: var(--c-text-muted);
  margin-bottom: 6px;
  letter-spacing: 0.05em;
}

.form-input {
  width: 100%;
  padding: 9px 12px;
  background: var(--bg-main);
  border: var(--border-base);
  color: var(--c-text-main);
  font-size: 0.87rem;
}

.form-input:focus {
  outline: none;
  border-color: var(--c-primary);
}

.input-with-action {
  display: flex;
  gap: 6px;
  align-items: center;
}

.input-with-action .form-input {
  flex: 1;
}

.help-link {
  display: inline-block;
  margin-top: 6px;
  font-size: 0.72rem;
  color: var(--c-primary);
  text-decoration: none;
}

.help-link:hover {
  text-decoration: underline;
}

.test-row {
  display: flex;
  align-items: center;
  gap: 12px;
}

.test-result {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.8rem;
  color: var(--c-alert);
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

.test-result.success {
  color: var(--c-secondary);
}

.test-result .material-symbols-outlined {
  font-size: 16px;
}

.models-section {
  flex: 1;
  min-height: 0;
}

.models-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
  gap: 10px;
  flex-wrap: wrap;
}

.models-header h4 {
  font-size: 0.85rem;
  margin: 0;
  display: flex;
  align-items: center;
  gap: 8px;
}

.model-count {
  font-size: 0.7rem;
  color: var(--c-text-muted);
  background: var(--c-primary-dim);
  padding: 1px 8px;
  border-radius: 8px;
}

.models-actions {
  display: flex;
  gap: 8px;
}

.model-search {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 12px;
  background: var(--bg-main);
  border: var(--border-base);
  margin-bottom: 10px;
}

.model-search .material-symbols-outlined {
  font-size: 17px;
  color: var(--c-text-muted);
}

.model-search:focus-within {
  border-color: var(--c-primary);
}

.model-search .search-input {
  flex: 1;
  padding: 0;
  background: transparent;
  border: none;
  outline: none;
  color: var(--c-text-main);
  font-size: 0.85rem;
}

.empty-models {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 40px 20px;
  color: var(--c-text-muted);
  border: 1px dashed var(--c-text-muted);
  opacity: 0.85;
}

.empty-models .material-symbols-outlined {
  font-size: 36px;
}

.empty-models p {
  margin: 0;
  font-size: 0.85rem;
}

.empty-models .hint {
  font-size: 0.72rem;
  opacity: 0.8;
}

.icon-btn {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  padding: 4px;
  display: flex;
}

.icon-btn .material-symbols-outlined {
  font-size: 18px;
}

.icon-btn:hover {
  color: var(--c-primary);
}

.icon-btn.danger:hover {
  color: var(--c-alert);
}

.btn-ghost {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 7px 12px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.78rem;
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
  font-size: 15px;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
