<script setup lang="ts">
/**
 * Knowledge Base Detail Component
 * Detailed view and management of a knowledge base
 */
import { ref, computed } from 'vue'
import { useKnowledgeStore } from '@/stores/knowledge'
import type { KnowledgeBase, KnowledgeItem } from '@/types/knowledge'

const props = defineProps<{
  base: KnowledgeBase
}>()

const emit = defineEmits<{
  update: [updates: Partial<KnowledgeBase>]
}>()

const knowledgeStore = useKnowledgeStore()

const activeTab = ref<'documents' | 'settings'>('documents')
const isEditing = ref(false)
const editName = ref('')
const editDescription = ref('')
const fileInputRef = ref<HTMLInputElement | null>(null)
const urlInput = ref('')
const showUrlInput = ref(false)

// Items by status
const completedItems = computed(() => props.base.items?.filter(i => i.status === 'completed') || [])
const processingItems = computed(() => props.base.items?.filter(i => i.status === 'processing') || [])
const failedItems = computed(() => props.base.items?.filter(i => i.status === 'failed') || [])

// Start editing
function startEditing() {
  editName.value = props.base.name
  editDescription.value = props.base.description || ''
  isEditing.value = true
}

// Save editing
function saveEditing() {
  emit('update', {
    name: editName.value,
    description: editDescription.value,
  })
  isEditing.value = false
}

// Cancel editing
function cancelEditing() {
  isEditing.value = false
}

// Trigger file input
function triggerFileInput() {
  fileInputRef.value?.click()
}

// Handle file selection
async function handleFileSelect(event: Event) {
  const input = event.target as HTMLInputElement
  if (!input.files?.length) return

  for (const file of input.files) {
    await knowledgeStore.addDocument(props.base.id, file)
  }

  input.value = ''
}

// Add URL
async function addUrl() {
  if (!urlInput.value.trim()) return

  await knowledgeStore.addUrl(props.base.id, urlInput.value.trim())
  urlInput.value = ''
  showUrlInput.value = false
}

// Remove item
async function removeItem(itemId: string) {
  if (confirm('确定要删除这个文档吗？')) {
    await knowledgeStore.removeItem(props.base.id, itemId)
  }
}

// Get item icon
function getItemIcon(item: KnowledgeItem): string {
  switch (item.type) {
    case 'file': return 'description'
    case 'url': return 'link'
    case 'note': return 'note'
    default: return 'article'
  }
}

// Format file size
function formatSize(bytes?: number): string {
  if (!bytes) return ''
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

// Format date
function formatDate(timestamp: number | string): string {
  const date = new Date(timestamp)
  return date.toLocaleDateString('zh-CN', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}
</script>

<template>
  <div class="knowledge-detail">
    <!-- Header -->
    <div class="detail-header">
      <div v-if="!isEditing" class="header-info">
        <h2>{{ base.name }}</h2>
        <p v-if="base.description" class="description">{{ base.description }}</p>
        <button class="edit-btn" @click="startEditing">
          <span class="material-symbols-outlined">edit</span>
          编辑
        </button>
      </div>
      <div v-else class="header-edit">
        <input
          v-model="editName"
          type="text"
          class="name-input"
          placeholder="知识库名称"
        />
        <textarea
          v-model="editDescription"
          class="desc-input"
          placeholder="描述（可选）"
          rows="2"
        />
        <div class="edit-actions">
          <button class="cancel-btn" @click="cancelEditing">取消</button>
          <button class="save-btn" @click="saveEditing">保存</button>
        </div>
      </div>

      <div class="header-stats">
        <div class="stat">
          <span class="stat-value">{{ base.documentCount }}</span>
          <span class="stat-label">文档</span>
        </div>
        <div class="stat">
          <span class="stat-value">{{ completedItems.length }}</span>
          <span class="stat-label">已完成</span>
        </div>
        <div v-if="processingItems.length > 0" class="stat processing">
          <span class="stat-value">{{ processingItems.length }}</span>
          <span class="stat-label">处理中</span>
        </div>
      </div>
    </div>

    <!-- Tabs -->
    <div class="tabs">
      <button
        class="tab"
        :class="{ active: activeTab === 'documents' }"
        @click="activeTab = 'documents'"
      >
        <span class="material-symbols-outlined">description</span>
        文档
      </button>
      <button
        class="tab"
        :class="{ active: activeTab === 'settings' }"
        @click="activeTab = 'settings'"
      >
        <span class="material-symbols-outlined">settings</span>
        设置
      </button>
    </div>

    <!-- Documents Tab -->
    <div v-if="activeTab === 'documents'" class="tab-content">
      <!-- Add Actions -->
      <div class="add-actions">
        <input
          ref="fileInputRef"
          type="file"
          multiple
          accept=".pdf,.txt,.md,.doc,.docx,.csv,.json"
          style="display: none"
          @change="handleFileSelect"
        />
        <button class="add-btn" @click="triggerFileInput">
          <span class="material-symbols-outlined">upload_file</span>
          上传文件
        </button>
        <button class="add-btn" @click="showUrlInput = !showUrlInput">
          <span class="material-symbols-outlined">link</span>
          添加网址
        </button>
      </div>

      <!-- URL Input -->
      <div v-if="showUrlInput" class="url-input-row">
        <input
          v-model="urlInput"
          type="url"
          placeholder="输入网址..."
          @keyup.enter="addUrl"
        />
        <button class="confirm-btn" @click="addUrl">添加</button>
        <button class="cancel-btn" @click="showUrlInput = false">取消</button>
      </div>

      <!-- Items List -->
      <div class="items-list">
        <!-- Processing Items -->
        <div v-if="processingItems.length > 0" class="items-section">
          <h4>处理中</h4>
          <div
            v-for="item in processingItems"
            :key="item.id"
            class="item processing"
          >
            <span class="material-symbols-outlined item-icon">{{ getItemIcon(item) }}</span>
            <div class="item-info">
              <span class="item-name">{{ item.filename || item.content }}</span>
              <div class="progress-bar">
                <div class="progress" :style="{ width: `${item.progress || 0}%` }"></div>
              </div>
            </div>
            <span class="material-symbols-outlined status-icon spinning">sync</span>
          </div>
        </div>

        <!-- Completed Items -->
        <div v-if="completedItems.length > 0" class="items-section">
          <h4>已完成</h4>
          <div
            v-for="item in completedItems"
            :key="item.id"
            class="item"
          >
            <span class="material-symbols-outlined item-icon">{{ getItemIcon(item) }}</span>
            <div class="item-info">
              <span class="item-name">{{ item.filename || item.content }}</span>
              <span class="item-meta">
                <span v-if="item.fileSize">{{ formatSize(item.fileSize) }}</span>
                <span>{{ formatDate(item.createdAt) }}</span>
              </span>
            </div>
            <span class="material-symbols-outlined status-icon success">check_circle</span>
            <button class="remove-btn" @click="removeItem(item.id)">
              <span class="material-symbols-outlined">delete</span>
            </button>
          </div>
        </div>

        <!-- Failed Items -->
        <div v-if="failedItems.length > 0" class="items-section">
          <h4>失败</h4>
          <div
            v-for="item in failedItems"
            :key="item.id"
            class="item failed"
          >
            <span class="material-symbols-outlined item-icon">{{ getItemIcon(item) }}</span>
            <div class="item-info">
              <span class="item-name">{{ item.filename || item.content }}</span>
              <span class="item-error">{{ item.error || '处理失败' }}</span>
            </div>
            <span class="material-symbols-outlined status-icon error">error</span>
            <button class="remove-btn" @click="removeItem(item.id)">
              <span class="material-symbols-outlined">delete</span>
            </button>
          </div>
        </div>

        <!-- Empty State -->
        <div v-if="base.items?.length === 0" class="empty-items">
          <span class="material-symbols-outlined">folder_open</span>
          <p>暂无文档</p>
          <p class="hint">上传文件或添加网址来构建知识库</p>
        </div>
      </div>
    </div>

    <!-- Settings Tab -->
    <div v-if="activeTab === 'settings'" class="tab-content settings-content">
      <div class="settings-section">
        <h4>检索设置</h4>
        <div class="setting-row">
          <label>Top K</label>
          <input
            type="number"
            :value="base.topK"
            min="1"
            max="20"
            @change="emit('update', { topK: Number(($event.target as HTMLInputElement).value) })"
          />
          <span class="hint">返回最相关的文档数量</span>
        </div>
        <div class="setting-row">
          <label>相似度阈值</label>
          <input
            type="number"
            :value="base.threshold"
            min="0"
            max="1"
            step="0.1"
            @change="emit('update', { threshold: Number(($event.target as HTMLInputElement).value) })"
          />
          <span class="hint">最低相似度分数 (0-1)</span>
        </div>
      </div>

      <div class="settings-section">
        <h4>分块设置</h4>
        <div class="setting-row">
          <label>块大小</label>
          <input
            type="number"
            :value="base.chunkSize"
            min="100"
            max="4000"
            step="100"
            @change="emit('update', { chunkSize: Number(($event.target as HTMLInputElement).value) })"
          />
          <span class="hint">每个文本块的字符数</span>
        </div>
        <div class="setting-row">
          <label>重叠大小</label>
          <input
            type="number"
            :value="base.chunkOverlap"
            min="0"
            max="500"
            step="50"
            @change="emit('update', { chunkOverlap: Number(($event.target as HTMLInputElement).value) })"
          />
          <span class="hint">相邻块之间的重叠字符数</span>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.knowledge-detail {
  max-width: 900px;
}

/* Header */
.detail-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 24px;
  padding-bottom: 24px;
  border-bottom: 1px solid var(--c-border);
}

.header-info h2 {
  font-size: 1.5rem;
  font-weight: 600;
  margin: 0 0 8px 0;
  color: var(--c-text-main);
}

.description {
  font-size: 0.9rem;
  color: var(--c-text-muted);
  margin: 0 0 12px 0;
}

.edit-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.edit-btn:hover {
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.edit-btn .material-symbols-outlined {
  font-size: 16px;
}

/* Header Edit */
.header-edit {
  flex: 1;
  max-width: 400px;
}

.name-input {
  width: 100%;
  padding: 10px 14px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  color: var(--c-text-main);
  font-size: 1.1rem;
  font-weight: 500;
  margin-bottom: 8px;
}

.desc-input {
  width: 100%;
  padding: 10px 14px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  color: var(--c-text-main);
  font-size: 0.9rem;
  resize: none;
  margin-bottom: 12px;
}

.edit-actions {
  display: flex;
  gap: 8px;
}

.cancel-btn,
.save-btn {
  padding: 8px 16px;
  border-radius: 6px;
  font-size: 0.85rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.cancel-btn {
  background: transparent;
  border: 1px solid var(--c-border);
  color: var(--c-text-muted);
}

.save-btn {
  background: var(--c-primary);
  border: none;
  color: var(--bg-main);
}

/* Header Stats */
.header-stats {
  display: flex;
  gap: 24px;
}

.stat {
  text-align: center;
}

.stat-value {
  display: block;
  font-size: 1.5rem;
  font-weight: 600;
  color: var(--c-text-main);
}

.stat-label {
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.stat.processing .stat-value {
  color: var(--c-primary);
}

/* Tabs */
.tabs {
  display: flex;
  gap: 4px;
  margin-bottom: 20px;
  border-bottom: 1px solid var(--c-border);
}

.tab {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 20px;
  background: transparent;
  border: none;
  border-bottom: 2px solid transparent;
  color: var(--c-text-muted);
  font-size: 0.9rem;
  cursor: pointer;
  transition: all 0.2s ease;
  margin-bottom: -1px;
}

.tab:hover {
  color: var(--c-text-main);
}

.tab.active {
  color: var(--c-primary);
  border-bottom-color: var(--c-primary);
}

.tab .material-symbols-outlined {
  font-size: 18px;
}

/* Tab Content */
.tab-content {
  min-height: 300px;
}

/* Add Actions */
.add-actions {
  display: flex;
  gap: 12px;
  margin-bottom: 20px;
}

.add-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 16px;
  background: var(--bg-panel);
  border: 1px dashed var(--c-border);
  border-radius: 8px;
  color: var(--c-text-muted);
  font-size: 0.85rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.add-btn:hover {
  border-color: var(--c-primary);
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.add-btn .material-symbols-outlined {
  font-size: 20px;
}

/* URL Input */
.url-input-row {
  display: flex;
  gap: 8px;
  margin-bottom: 20px;
}

.url-input-row input {
  flex: 1;
  padding: 10px 14px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  color: var(--c-text-main);
  font-size: 0.9rem;
}

.confirm-btn {
  padding: 10px 20px;
  background: var(--c-primary);
  border: none;
  border-radius: 8px;
  color: var(--bg-main);
  font-size: 0.85rem;
  cursor: pointer;
}

/* Items List */
.items-section {
  margin-bottom: 24px;
}

.items-section h4 {
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-text-muted);
  margin: 0 0 12px 0;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  margin-bottom: 8px;
  transition: all 0.2s ease;
}

.item:hover {
  border-color: var(--c-primary-dim);
}

.item-icon {
  font-size: 24px;
  color: var(--c-primary);
}

.item-info {
  flex: 1;
  min-width: 0;
}

.item-name {
  display: block;
  font-size: 0.9rem;
  color: var(--c-text-main);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.item-meta {
  display: flex;
  gap: 12px;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  margin-top: 4px;
}

.item-error {
  display: block;
  font-size: 0.75rem;
  color: var(--c-alert);
  margin-top: 4px;
}

.progress-bar {
  height: 4px;
  background: var(--c-border);
  border-radius: 2px;
  margin-top: 8px;
  overflow: hidden;
}

.progress {
  height: 100%;
  background: var(--c-primary);
  transition: width 0.3s ease;
}

.status-icon {
  font-size: 20px;
}

.status-icon.success {
  color: var(--c-success, #10b981);
}

.status-icon.error {
  color: var(--c-alert);
}

.remove-btn {
  width: 32px;
  height: 32px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 6px;
  opacity: 0;
  transition: all 0.2s ease;
}

.item:hover .remove-btn {
  opacity: 1;
}

.remove-btn:hover {
  background: rgba(255, 62, 62, 0.1);
  color: var(--c-alert);
}

.remove-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Empty Items */
.empty-items {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 48px 24px;
  text-align: center;
  color: var(--c-text-muted);
}

.empty-items .material-symbols-outlined {
  font-size: 48px;
  opacity: 0.3;
  margin-bottom: 12px;
}

.empty-items p {
  margin: 0;
  font-size: 0.9rem;
}

.empty-items .hint {
  font-size: 0.8rem;
  margin-top: 8px;
}

/* Settings */
.settings-content {
  max-width: 500px;
}

.settings-section {
  margin-bottom: 32px;
}

.settings-section h4 {
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--c-text-main);
  margin: 0 0 16px 0;
}

.setting-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
}

.setting-row label {
  width: 100px;
  font-size: 0.85rem;
  color: var(--c-text-muted);
}

.setting-row input {
  width: 120px;
  padding: 8px 12px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-main);
  font-size: 0.9rem;
}

.setting-row .hint {
  width: 100%;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  margin-left: 112px;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
