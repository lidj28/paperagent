<script setup lang="ts">
/**
 * 管理模型弹窗 — 从提供商 API 在线拉取可用模型列表，
 * 搜索/能力过滤/分组展示，勾选添加或移除（对应 cherry-studio ManageModelsPopup）。
 */
import { ref, computed, watch } from 'vue'
import { useProvidersStore } from '@/stores/providers'
import { groupModels } from '@/utils/modelUtils'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import type { LLMProvider, LLMModel } from '@/types/llm'

const props = defineProps<{
  provider: LLMProvider
  isOpen: boolean
}>()

const emit = defineEmits<{
  close: []
}>()

const store = useProvidersStore()

const loading = ref(false)
const loadError = ref<string | null>(null)
const availableModels = ref<LLMModel[]>([])
const searchText = ref('')
const capabilityFilter = ref<'all' | 'functionCall' | 'vision' | 'reasoning' | 'embedding'>('all')

const FILTERS = [
  { key: 'all', label: '全部' },
  { key: 'functionCall', label: '工具调用' },
  { key: 'vision', label: '视觉' },
  { key: 'reasoning', label: '推理' },
  { key: 'embedding', label: '嵌入' },
] as const

const addedIds = computed(() => new Set(props.provider.models.map((m) => m.id)))

const filteredModels = computed(() => {
  const kw = searchText.value.trim().toLowerCase()
  return availableModels.value.filter((m) => {
    if (kw && !m.id.toLowerCase().includes(kw) && !m.name.toLowerCase().includes(kw)) return false
    if (capabilityFilter.value !== 'all' && !m.capabilities?.[capabilityFilter.value]) return false
    return true
  })
})

const groupedModels = computed(() => groupModels(filteredModels.value))

async function loadModels() {
  loading.value = true
  loadError.value = null
  try {
    const models = await store.fetchAvailableModels(props.provider.id)
    availableModels.value = models
    if (models.length === 0) {
      loadError.value = '未获取到模型列表，请检查 API 地址与 Key 是否正确'
    }
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : '获取模型列表失败'
  } finally {
    loading.value = false
  }
}

watch(
  () => props.isOpen,
  (open) => {
    if (open) {
      searchText.value = ''
      capabilityFilter.value = 'all'
      loadModels()
    }
  }
)

async function handleAdd(model: LLMModel) {
  await store.addModels(props.provider.id, [model]).catch(() => { /* store.error */ })
}

async function handleRemove(model: LLMModel) {
  await store.removeModel(props.provider.id, model.id).catch(() => { /* store.error */ })
}

function groupAllAdded(models: LLMModel[]): boolean {
  return models.every((m) => addedIds.value.has(m.id))
}

// 正在批量操作的分组名（禁用按钮防止重入）
const groupBusy = ref<string | null>(null)

// 移除全部的样式化确认弹窗（替代原生 confirm）
const confirmVisible = ref(false)
const confirmMessage = ref('')
let pendingRemoveGroup: { group: string; models: LLMModel[] } | null = null

async function handleGroupToggle(group: string, models: LLMModel[]) {
  if (groupBusy.value) return
  if (groupAllAdded(models)) {
    pendingRemoveGroup = { group, models }
    confirmMessage.value = `确定移除该分组全部 ${models.length} 个模型？已编辑的模型配置会一并丢失。`
    confirmVisible.value = true
  } else {
    groupBusy.value = group
    try {
      await store.addModels(props.provider.id, models).catch(() => { /* store.error */ })
    } finally {
      groupBusy.value = null
    }
  }
}

async function handleRemoveGroupConfirmed() {
  const pending = pendingRemoveGroup
  pendingRemoveGroup = null
  if (!pending || groupBusy.value) return
  groupBusy.value = pending.group
  try {
    await store.removeModels(props.provider.id, pending.models.map((m) => m.id)).catch(() => { /* store.error */ })
  } finally {
    groupBusy.value = null
  }
}
</script>

<template>
  <Teleport to="body">
    <div v-if="isOpen" class="modal-overlay" @click.self="emit('close')">
      <div class="modal-content">
        <div class="modal-header">
          <h2>管理模型 — {{ provider.name }}</h2>
          <button class="close-btn" @click="emit('close')">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>

        <p v-if="store.error" role="alert" class="error">{{ store.error }}</p>
        <!-- 搜索 + 过滤 -->
        <div class="toolbar">
          <div class="search-box">
            <span class="material-symbols-outlined">search</span>
            <input v-model="searchText" class="search-input" placeholder="搜索模型 ID / 名称" />
          </div>
          <div class="filter-chips">
            <button
              v-for="f in FILTERS"
              :key="f.key"
              class="filter-chip"
              :class="{ active: capabilityFilter === f.key }"
              @click="capabilityFilter = f.key"
            >
              {{ f.label }}
            </button>
          </div>
        </div>

        <div class="modal-body">
          <!-- 加载中 -->
          <div v-if="loading" class="state-block">
            <span class="material-symbols-outlined spinning">sync</span>
            <p>正在获取模型列表...</p>
          </div>

          <!-- 错误 -->
          <div v-else-if="loadError && availableModels.length === 0" class="state-block error">
            <span class="material-symbols-outlined">error</span>
            <p>{{ loadError }}</p>
            <button class="btn-ghost" @click="loadModels">重试</button>
          </div>

          <!-- 空搜索结果 -->
          <div v-else-if="groupedModels.length === 0" class="state-block">
            <span class="material-symbols-outlined">search_off</span>
            <p>没有匹配的模型</p>
          </div>

          <!-- 分组列表 -->
          <div v-else class="group-list">
            <div v-for="g in groupedModels" :key="g.group" class="fetch-group">
              <div class="fetch-group-header">
                <span class="group-name">{{ g.group }}</span>
                <span class="group-count">{{ g.models.length }}</span>
                <button
                  class="btn-ghost small"
                  :disabled="groupBusy === g.group"
                  @click="handleGroupToggle(g.group, g.models)"
                >
                  <span v-if="groupBusy === g.group" class="material-symbols-outlined spinning">sync</span>
                  <template v-else>{{ groupAllAdded(g.models) ? '移除全部' : '添加全部' }}</template>
                </button>
              </div>
              <div
                v-for="model in g.models"
                :key="model.id"
                class="fetch-row"
                :class="{ added: addedIds.has(model.id) }"
              >
                <div class="model-info">
                  <span class="model-name">{{ model.name }}</span>
                  <span v-if="model.id !== model.name" class="model-id">{{ model.id }}</span>
                </div>
                <div class="row-badges">
                  <span v-if="model.capabilities?.functionCall" class="mini-badge" title="工具调用">
                    <span class="material-symbols-outlined">build</span>
                  </span>
                  <span v-if="model.capabilities?.vision" class="mini-badge" title="视觉">
                    <span class="material-symbols-outlined">visibility</span>
                  </span>
                  <span v-if="model.capabilities?.reasoning" class="mini-badge" title="推理">
                    <span class="material-symbols-outlined">psychology</span>
                  </span>
                  <span v-if="model.capabilities?.embedding" class="mini-badge" title="嵌入">
                    <span class="material-symbols-outlined">grid_on</span>
                  </span>
                </div>
                <button
                  v-if="addedIds.has(model.id)"
                  class="action-btn remove"
                  title="从提供商移除"
                  @click="handleRemove(model)"
                >
                  <span class="material-symbols-outlined">remove</span>
                </button>
                <button v-else class="action-btn add" title="添加到提供商" @click="handleAdd(model)">
                  <span class="material-symbols-outlined">add</span>
                </button>
              </div>
            </div>
          </div>
        </div>

        <div class="modal-footer">
          <span class="footer-stats">
            已添加 {{ provider.models.length }} 个模型<template v-if="availableModels.length">
              · 可用 {{ availableModels.length }} 个</template>
          </span>
          <div class="footer-actions">
            <button class="btn-ghost" :disabled="loading" @click="loadModels">
              <span class="material-symbols-outlined" :class="{ spinning: loading }">refresh</span>
              刷新
            </button>
            <button class="btn-cyber" @click="emit('close')">完成</button>
          </div>
        </div>
      </div>
    </div>
  </Teleport>

  <ConfirmDialog
    v-model:visible="confirmVisible"
    title="移除分组模型"
    :message="confirmMessage"
    confirm-text="移除"
    cancel-text="取消"
    variant="danger"
    @confirm="handleRemoveGroupConfirmed"
  />
</template>

<style scoped>
.modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.7);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1100;
}

:global([data-theme="light"]) .modal-overlay {
  background: rgba(0, 0, 0, 0.35);
}

.modal-content {
  background: var(--bg-card);
  border: var(--border-base);
  width: 90%;
  max-width: 640px;
  height: 80vh;
  display: flex;
  flex-direction: column;
}

:global([data-theme="light"]) .modal-content {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.15);
}

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 20px;
  border-bottom: var(--border-base);
  flex-shrink: 0;
}

.modal-header h2 {
  font-size: 1rem;
  font-weight: 600;
  margin: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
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

.toolbar {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 20px;
  border-bottom: var(--border-base);
  flex-shrink: 0;
}

.search-box {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: var(--bg-main);
  border: var(--border-base);
}

.search-box .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-text-muted);
}

.search-box:focus-within {
  border-color: var(--c-primary);
}

.search-box .search-input {
  flex: 1;
  padding: 0;
  background: transparent;
  border: none;
  outline: none;
  color: var(--c-text-main);
  font-size: 0.85rem;
}

.filter-chips {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.filter-chip {
  padding: 4px 12px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.75rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.filter-chip:hover {
  border-color: var(--c-primary);
}

.filter-chip.active {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.modal-body {
  flex: 1;
  overflow-y: auto;
  padding: 12px 20px;
}

.state-block {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 60px 20px;
  color: var(--c-text-muted);
}

.state-block .material-symbols-outlined {
  font-size: 40px;
}

.state-block.error {
  color: var(--c-alert);
}

.state-block p {
  margin: 0;
  font-size: 0.85rem;
}

.fetch-group {
  margin-bottom: 12px;
}

.fetch-group-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  background: var(--bg-main);
  border: var(--border-base);
  font-size: 0.8rem;
  font-weight: 600;
}

.fetch-group-header .group-name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.fetch-group-header .group-count {
  font-size: 0.7rem;
  color: var(--c-text-muted);
}

.fetch-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 7px 10px;
  border: var(--border-base);
  border-top: none;
}

.fetch-row.added {
  background: var(--c-primary-dim);
}

.fetch-row .model-info {
  flex: 1;
  min-width: 0;
}

.fetch-row .model-name {
  display: block;
  font-size: 0.85rem;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.fetch-row .model-id {
  display: block;
  font-size: 0.7rem;
  color: var(--c-text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.row-badges {
  display: flex;
  gap: 4px;
  flex-shrink: 0;
}

.mini-badge {
  display: flex;
  align-items: center;
  padding: 3px;
  color: var(--c-text-muted);
}

.mini-badge .material-symbols-outlined {
  font-size: 14px;
}

.action-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border-radius: 50%;
  border: 1px solid;
  background: transparent;
  cursor: pointer;
  flex-shrink: 0;
  transition: all 0.15s ease;
}

.action-btn .material-symbols-outlined {
  font-size: 16px;
}

.action-btn.add {
  border-color: var(--c-secondary);
  color: var(--c-secondary);
}

.action-btn.add:hover {
  background: var(--c-secondary);
  color: var(--bg-main);
}

.action-btn.remove {
  border-color: var(--c-alert);
  color: var(--c-alert);
}

.action-btn.remove:hover {
  background: var(--c-alert);
  color: var(--bg-main);
}

.modal-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 20px;
  border-top: var(--border-base);
  flex-shrink: 0;
}

.footer-stats {
  font-size: 0.78rem;
  color: var(--c-text-muted);
}

.footer-actions {
  display: flex;
  gap: 10px;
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
  padding: 3px 10px;
  font-size: 0.72rem;
}

.btn-ghost .material-symbols-outlined {
  font-size: 15px;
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
