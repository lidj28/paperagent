<script setup lang="ts">
/**
 * Knowledge Base Detail Component
 * Professional detail view with tabs for documents, search test, and settings
 */
import { ref, computed, watch, onMounted } from 'vue'
import { useKnowledgeStore } from '@/stores/knowledge'
import type { KnowledgeBase, KnowledgeItem } from '@/types/knowledge'
import * as kbApi from '@/api/knowledgeBase'

const props = defineProps<{
  base: KnowledgeBase
}>()

const emit = defineEmits<{
  update: [updates: Partial<KnowledgeBase>]
}>()

const knowledgeStore = useKnowledgeStore()

const activeTab = ref<'documents' | 'search' | 'settings'>('documents')
const isEditing = ref(false)
const editName = ref('')
const editDescription = ref('')
const fileInputRef = ref<HTMLInputElement | null>(null)

// URL form
const urlInput = ref('')
const showUrlInput = ref(false)

// Note form
const showNoteInput = ref(false)
const noteTitle = ref('')
const noteContent = ref('')

// Directory import form
const showDirInput = ref(false)
const dirPath = ref('')
const dirRecursive = ref(true)
const dirImporting = ref(false)
const dirResult = ref<{ queued: number; skipped: number } | null>(null)

// Search test
const searchQuery = ref('')

// Weight change handlers (linked: semantic + keyword = 1.0)
function saveSecret(field: 'qdrantApiKey' | 'rerankerApiKey' | 'embeddingApiKey', event: Event) {
  const input = event.target as HTMLInputElement
  emit('update', { [field]: input.value })
  input.value = ''
}

function onSemanticWeightChange(val: number) {
  const semantic = Math.round(val * 100) / 100
  const keyword = Math.round((1 - semantic) * 100) / 100
  emit('update', { semanticWeight: semantic, keywordWeight: keyword })
}

function onKeywordWeightChange(val: number) {
  const keyword = Math.round(val * 100) / 100
  const semantic = Math.round((1 - keyword) * 100) / 100
  emit('update', { semanticWeight: semantic, keywordWeight: keyword })
}
const searchResults = ref<any[]>([])
const isSearching = ref(false)
const searchTime = ref(0)
const hasSearched = ref(false)
const searchError = ref('')
const retrievalNote = ref('')

// Drag & drop
const isDragOver = ref(false)
const isUploading = ref(false)
const uploadCount = ref(0)
const uploadTotal = ref(0)
const uploadProgress = ref(0)  // 0-100 当前文件的字节级进度

// Item filter
const itemFilter = ref<'all' | 'completed' | 'processing' | 'failed'>('all')

// Items by status
const allItems = computed(() => props.base.items || [])
const completedItems = computed(() => allItems.value.filter(i => i.status === 'completed'))
const processingItems = computed(() => allItems.value.filter(i => i.status === 'processing' || i.status === 'pending'))
const failedItems = computed(() => allItems.value.filter(i => i.status === 'failed'))

const filteredItems = computed(() => {
  switch (itemFilter.value) {
    case 'completed': return completedItems.value
    case 'processing': return processingItems.value
    case 'failed': return failedItems.value
    default: return allItems.value
  }
})

// Stats
const totalChunks = computed(() =>
  completedItems.value.reduce((sum, i) => sum + (i.chunkCount || 0), 0)
)
const totalSize = computed(() =>
  allItems.value.reduce((sum, i) => sum + (i.fileSize || 0), 0)
)

// Load detail when base changes
watch(() => props.base.id, (id) => {
  if (id) {
    knowledgeStore.fetchBaseDetail(id)
    activeTab.value = 'documents'
    searchQuery.value = ''
    searchResults.value = []
    hasSearched.value = false
    searchError.value = ''
    retrievalNote.value = ''
  }
}, { immediate: true })

// Editing
function startEditing() {
  editName.value = props.base.name
  editDescription.value = props.base.description || ''
  isEditing.value = true
}

function saveEditing() {
  emit('update', { name: editName.value, description: editDescription.value })
  isEditing.value = false
}

function cancelEditing() {
  isEditing.value = false
}

// File upload
function triggerFileInput() {
  fileInputRef.value?.click()
}

async function handleFileSelect(event: Event) {
  const input = event.target as HTMLInputElement
  if (!input.files?.length) return
  await uploadFiles(Array.from(input.files))
  input.value = ''
}

async function uploadFiles(files: File[]) {
  isUploading.value = true
  uploadCount.value = 0
  uploadTotal.value = files.length
  uploadProgress.value = 0
  for (const file of files) {
    try {
      uploadProgress.value = 0
      await kbApi.uploadDocument(props.base.id, file, (pct: number) => {
        uploadProgress.value = pct
      })
      // 刷新 items
      await knowledgeStore.fetchBaseDetail(props.base.id)
    } catch (e: any) {
      console.error('Upload failed:', file.name, e)
    } finally {
      uploadCount.value++
    }
  }
  isUploading.value = false
}

// Drag & drop
function onDragOver(e: DragEvent) {
  e.preventDefault()
  isDragOver.value = true
}

function onDragLeave() {
  isDragOver.value = false
}

async function onDrop(e: DragEvent) {
  e.preventDefault()
  isDragOver.value = false
  const files = e.dataTransfer?.files
  if (files?.length) {
    await uploadFiles(Array.from(files))
  }
}

// URL
async function addUrl() {
  if (!urlInput.value.trim()) return
  try {
    await knowledgeStore.addUrl(props.base.id, urlInput.value.trim())
    urlInput.value = ''
    showUrlInput.value = false
  } catch (e: any) {
    console.error('Add URL failed:', e)
  }
}

// Note
async function addNote() {
  if (!noteContent.value.trim()) return
  try {
    await knowledgeStore.addNote(props.base.id, noteContent.value.trim(), noteTitle.value.trim() || undefined)
    noteTitle.value = ''
    noteContent.value = ''
    showNoteInput.value = false
  } catch (e: any) {
    console.error('Add note failed:', e)
  }
}

// Directory import
async function importDirectory() {
  if (!dirPath.value.trim()) return
  dirImporting.value = true
  dirResult.value = null
  try {
    const { importDirectory: apiImportDir } = await import('@/api/knowledgeBase')
    const res = await apiImportDir(props.base.id, dirPath.value.trim(), dirRecursive.value)
    dirResult.value = { queued: res.queued, skipped: res.skipped }
    if (res.queued > 0) {
      knowledgeStore.fetchBaseDetail(props.base.id)
    }
    dirPath.value = ''
  } catch (e: any) {
    console.error('Directory import failed:', e)
    dirResult.value = { queued: 0, skipped: -1 }
  } finally {
    dirImporting.value = false
  }
}

// Search test
async function handleSearch() {
  if (!searchQuery.value.trim()) return
  isSearching.value = true
  searchError.value = ''
  retrievalNote.value = ''
  hasSearched.value = true
  const start = Date.now()
  try {
    const res = await kbApi.search(searchQuery.value.trim(), [props.base.id], props.base.topK, props.base.threshold)
    searchResults.value = res.results || []
    const engine = res.retrieval?.[props.base.id]
    if (engine) {
      retrievalNote.value = {
        qdrant: '本次检索已使用 Qdrant 向量索引',
        faiss: '本次检索已使用 FAISS 向量索引',
        numpy: '本次检索使用本地 NumPy 向量计算，当前环境未加载 FAISS',
        keyword: '本次检索仅使用关键词。需要向量检索时，请检查向量服务、嵌入配置和已索引文档。',
      }[engine]
    }
    searchTime.value = Date.now() - start
  } catch (e: any) {
    console.error('Search failed:', e)
    searchError.value = e?.response?.data?.detail || e?.message || '搜索失败'
    searchResults.value = []
  } finally {
    isSearching.value = false
  }
}

// Item actions
async function removeItem(itemId: string) {
  if (confirm('确定要删除这个条目吗？')) {
    await knowledgeStore.removeItem(props.base.id, itemId)
  }
}

async function retryItem(itemId: string) {
  await knowledgeStore.retryItem(props.base.id, itemId)
}

async function reprocessItem(itemId: string) {
  await knowledgeStore.reprocessItem(props.base.id, itemId)
}

// Helpers
function getItemIcon(item: KnowledgeItem): string {
  switch (item.type) {
    case 'file': return 'description'
    case 'url': return 'language'
    case 'note': return 'sticky_note_2'
    default: return 'article'
  }
}

function getItemTypeLabel(item: KnowledgeItem): string {
  switch (item.type) {
    case 'file': return '文件'
    case 'url': return '网页'
    case 'note': return '笔记'
    default: return '文档'
  }
}

function getStatusLabel(status: string): string {
  switch (status) {
    case 'completed': return '已完成'
    case 'processing': return '处理中'
    case 'pending': return '等待中'
    case 'failed': return '失败'
    default: return status
  }
}

onMounted(() => {
  knowledgeStore.fetchBaseDetail(props.base.id)
})

function formatSize(bytes?: number): string {
  if (!bytes) return '-'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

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
      <div class="header-main">
        <div v-if="!isEditing" class="header-info">
          <div class="title-row">
            <h2>{{ base.name }}</h2>
            <button class="icon-btn" @click="startEditing" title="编辑">
              <span class="material-symbols-outlined">edit</span>
            </button>
          </div>
          <p v-if="base.description" class="description">{{ base.description }}</p>
        </div>
        <div v-else class="header-edit">
          <input v-model="editName" type="text" class="name-input" placeholder="知识库名称" autofocus />
          <textarea v-model="editDescription" class="desc-input" placeholder="描述（可选）" rows="2" />
          <div class="edit-actions">
            <button class="btn-secondary" @click="cancelEditing">取消</button>
            <button class="btn-primary" @click="saveEditing">保存</button>
          </div>
        </div>
      </div>

      <!-- Stats Cards -->
      <div class="stats-row">
        <div class="stat-card">
          <span class="material-symbols-outlined stat-icon">description</span>
          <div class="stat-content">
            <span class="stat-value">{{ base.documentCount }}</span>
            <span class="stat-label">文档</span>
          </div>
        </div>
        <div class="stat-card">
          <span class="material-symbols-outlined stat-icon">data_object</span>
          <div class="stat-content">
            <span class="stat-value">{{ totalChunks }}</span>
            <span class="stat-label">分块</span>
          </div>
        </div>
        <div class="stat-card">
          <span class="material-symbols-outlined stat-icon">hard_drive</span>
          <div class="stat-content">
            <span class="stat-value">{{ formatSize(totalSize) }}</span>
            <span class="stat-label">大小</span>
          </div>
        </div>
        <div v-if="processingItems.length > 0" class="stat-card processing">
          <span class="material-symbols-outlined stat-icon spinning">progress_activity</span>
          <div class="stat-content">
            <span class="stat-value">{{ processingItems.length }}</span>
            <span class="stat-label">处理中</span>
          </div>
        </div>
      </div>
    </div>

    <!-- Tabs -->
    <div class="tabs">
      <button class="tab" :class="{ active: activeTab === 'documents' }" @click="activeTab = 'documents'">
        <span class="material-symbols-outlined">folder</span>
        文档
        <span class="tab-count" v-if="allItems.length">{{ allItems.length }}</span>
      </button>
      <button class="tab" :class="{ active: activeTab === 'search' }" @click="activeTab = 'search'">
        <span class="material-symbols-outlined">search</span>
        检索测试
      </button>
      <button class="tab" :class="{ active: activeTab === 'settings' }" @click="activeTab = 'settings'">
        <span class="material-symbols-outlined">tune</span>
        设置
      </button>
    </div>

    <!-- Documents Tab -->
    <div v-if="activeTab === 'documents'" class="tab-content">
      <!-- Drag & Drop Upload Zone -->
      <div
        class="drop-zone"
        :class="{ 'drag-over': isDragOver, uploading: isUploading }"
        @dragover="onDragOver"
        @dragleave="onDragLeave"
        @drop="onDrop"
        @click="triggerFileInput"
      >
        <input
          ref="fileInputRef"
          type="file"
          multiple
          accept=".pdf,.txt,.md,.docx,.pptx,.xlsx,.csv,.json,.yaml,.yml,.py,.js,.ts,.html,.htm,.epub"
          style="display: none"
          @change="handleFileSelect"
        />
        <div class="drop-content">
          <span class="material-symbols-outlined drop-icon">{{ isUploading ? 'cloud_sync' : 'cloud_upload' }}</span>
          <div class="drop-text">
            <p v-if="isUploading" class="drop-title">正在上传 {{ uploadCount + 1 }}/{{ uploadTotal }}（{{ uploadProgress }}%）</p>
            <p v-else class="drop-title">拖拽文件到此处上传</p>
            <p class="drop-subtitle">或点击选择文件 · 支持 PDF、EPUB、TXT、Markdown、Word、HTML 等格式</p>
          </div>
        </div>
        <div v-if="isUploading" class="upload-progress-bar">
          <div class="upload-progress" :style="{ width: `${uploadTotal ? ((uploadCount + uploadProgress / 100) / uploadTotal * 100) : 0}%` }"></div>
        </div>
      </div>

      <!-- Add Actions -->
      <div class="add-actions">
        <button class="action-chip" @click="showUrlInput = !showUrlInput" :class="{ active: showUrlInput }">
          <span class="material-symbols-outlined">language</span>
          网址
        </button>
        <button class="action-chip" @click="showNoteInput = !showNoteInput" :class="{ active: showNoteInput }">
          <span class="material-symbols-outlined">edit_note</span>
          笔记
        </button>
        <button class="action-chip" @click="showDirInput = !showDirInput" :class="{ active: showDirInput }">
          <span class="material-symbols-outlined">folder_open</span>
          文件夹
        </button>
      </div>

      <!-- URL Input -->
      <Transition name="slide">
        <div v-if="showUrlInput" class="input-card">
          <div class="input-card-header">
            <span class="material-symbols-outlined">language</span>
            添加网页
          </div>
          <input v-model="urlInput" type="url" placeholder="https://example.com" @keyup.enter="addUrl" />
          <div class="input-card-actions">
            <button class="btn-secondary sm" @click="showUrlInput = false">取消</button>
            <button class="btn-primary sm" @click="addUrl" :disabled="!urlInput.trim()">添加</button>
          </div>
        </div>
      </Transition>

      <!-- Note Input -->
      <Transition name="slide">
        <div v-if="showNoteInput" class="input-card">
          <div class="input-card-header">
            <span class="material-symbols-outlined">edit_note</span>
            添加笔记
          </div>
          <input v-model="noteTitle" type="text" placeholder="标题（可选）" />
          <textarea v-model="noteContent" placeholder="输入笔记内容..." rows="4" />
          <div class="input-card-actions">
            <button class="btn-secondary sm" @click="showNoteInput = false">取消</button>
            <button class="btn-primary sm" @click="addNote" :disabled="!noteContent.trim()">添加</button>
          </div>
        </div>
      </Transition>

      <!-- Directory Import -->
      <Transition name="slide">
        <div v-if="showDirInput" class="input-card">
          <div class="input-card-header">
            <span class="material-symbols-outlined">folder_open</span>
            导入文件夹
          </div>
          <input v-model="dirPath" type="text" placeholder="输入文件夹路径，如 D:\documents\papers" @keyup.enter="importDirectory" />
          <label class="checkbox-row">
            <input type="checkbox" v-model="dirRecursive" />
            <span>递归扫描子目录</span>
          </label>
          <div v-if="dirResult" class="dir-result">
            <span v-if="dirResult.skipped === -1" class="error-text">导入失败</span>
            <span v-else>已导入 {{ dirResult.queued }} 个文件，跳过 {{ dirResult.skipped }} 个</span>
          </div>
          <div class="input-card-actions">
            <button class="btn-secondary sm" @click="showDirInput = false">取消</button>
            <button class="btn-primary sm" @click="importDirectory" :disabled="!dirPath.trim() || dirImporting">
              {{ dirImporting ? '导入中...' : '导入' }}
            </button>
          </div>
        </div>
      </Transition>

      <!-- Item Filters -->
      <div v-if="allItems.length > 0" class="item-filters">
        <button
          v-for="f in [
            { key: 'all', label: '全部', count: allItems.length },
            { key: 'completed', label: '已完成', count: completedItems.length },
            { key: 'processing', label: '处理中', count: processingItems.length },
            { key: 'failed', label: '失败', count: failedItems.length },
          ]"
          :key="f.key"
          class="filter-chip"
          :class="{ active: itemFilter === f.key }"
          @click="itemFilter = f.key as any"
          v-show="f.count > 0 || f.key === 'all'"
        >
          {{ f.label }}
          <span class="chip-count">{{ f.count }}</span>
        </button>
      </div>

      <!-- Items List -->
      <div class="items-list">
        <TransitionGroup name="item" tag="div">
          <div
            v-for="item in filteredItems"
            :key="item.id"
            class="item-card"
            :class="item.status"
          >
            <div class="item-icon-wrap" :class="item.type">
              <span class="material-symbols-outlined">{{ getItemIcon(item) }}</span>
            </div>
            <div class="item-body">
              <div class="item-name">{{ item.filename || item.content }}</div>
              <div class="item-tags">
                <span class="item-tag type">{{ getItemTypeLabel(item) }}</span>
                <span class="item-tag status" :class="item.status">
                  {{ item.canResume ? '已中断' : getStatusLabel(item.status) }}
                </span>
                <span v-if="item.fileSize" class="item-tag">{{ formatSize(item.fileSize) }}</span>
                <span v-if="item.chunkCount" class="item-tag">{{ item.chunkCount }} 块</span>
                <span class="item-tag date">{{ formatDate(item.createdAt) }}</span>
              </div>
              <div v-if="item.status === 'processing' || item.status === 'pending'" class="item-progress">
                <div class="progress-bar">
                  <div class="progress-fill" :style="{ width: `${(item.progress ?? 0) * 100}%` }"></div>
                </div>
                <span class="progress-text">{{ Math.round((item.progress ?? 0) * 100) }}%</span>
              </div>
              <div v-if="item.lastIncremental" class="item-incremental">
                <span class="incr-tag added">+{{ item.lastIncremental.added }}</span>
                <span class="incr-tag removed">-{{ item.lastIncremental.removed }}</span>
                <span class="incr-tag unchanged">={{ item.lastIncremental.unchanged }}</span>
              </div>
              <div v-if="item.status === 'failed' && item.error" class="item-error">
                <span class="material-symbols-outlined">error</span>
                {{ item.error }}
              </div>
            </div>
            <div class="item-actions">
              <button v-if="item.status === 'completed' || item.canResume" class="icon-btn sm"
                @click="reprocessItem(item.id)" :title="item.canResume ? '继续处理' : '重新处理（增量更新）'">
                <span class="material-symbols-outlined">sync</span>
              </button>
              <button v-if="item.status === 'failed'" class="icon-btn sm" @click="retryItem(item.id)" title="重试">
                <span class="material-symbols-outlined">refresh</span>
              </button>
              <button class="icon-btn sm danger" @click="removeItem(item.id)" title="删除">
                <span class="material-symbols-outlined">delete</span>
              </button>
            </div>
          </div>
        </TransitionGroup>

        <!-- Empty State -->
        <div v-if="allItems.length === 0" class="empty-items">
          <span class="material-symbols-outlined">note_stack</span>
          <p class="empty-title">暂无文档</p>
          <p class="empty-hint">拖拽文件到上方区域，或添加网址/笔记来构建知识库</p>
        </div>
      </div>
    </div>

    <!-- Search Test Tab -->
    <div v-if="activeTab === 'search'" class="tab-content">
      <div class="search-test">
        <div class="search-input-wrap">
          <span class="material-symbols-outlined">search</span>
          <input
            v-model="searchQuery"
            type="text"
            placeholder="输入查询内容测试检索效果..."
            @keyup.enter="handleSearch"
          />
          <button class="btn-primary sm" @click="handleSearch" :disabled="!searchQuery.trim() || isSearching">
            {{ isSearching ? '搜索中...' : '搜索' }}
          </button>
        </div>

        <p v-if="retrievalNote" class="setting-hint" role="status">{{ retrievalNote }}</p>
        <div v-if="isSearching" class="search-loading">
          <span class="material-symbols-outlined spinning">progress_activity</span>
          <span>正在检索...</span>
        </div>

        <div v-else-if="searchError" class="search-error">
          <span class="material-symbols-outlined">error</span>
          <p>{{ searchError }}</p>
          <p class="hint">请检查后端服务是否正常运行</p>
        </div>

        <div v-else-if="searchResults.length > 0" class="search-results">
          <div class="results-header">
            找到 {{ searchResults.length }} 条结果
            <span v-if="searchTime" class="search-time">（{{ searchTime }}ms）</span>
          </div>
          <div v-for="(result, idx) in searchResults" :key="idx" class="result-card">
            <div class="result-header">
              <span class="result-rank">#{{ idx + 1 }}</span>
              <span v-if="result.score" class="result-score">
                相似度: {{ (result.score * 100).toFixed(1) }}%
              </span>
              <span v-if="result.source_name || result.source" class="result-source">{{ result.source_name || result.source }}</span>
            </div>
            <div v-if="result.metadata && (result.metadata.page || result.metadata.section_path)" class="result-meta">
              <span v-if="result.metadata.page" class="meta-tag page">
                <span class="material-symbols-outlined">description</span>
                第 {{ result.metadata.page }} 页<span v-if="result.metadata.page_end && result.metadata.page_end !== result.metadata.page">-{{ result.metadata.page_end }} 页</span>
              </span>
              <span v-if="result.metadata.section_path && result.metadata.section_path.length" class="meta-tag section">
                <span class="material-symbols-outlined">account_tree</span>
                {{ result.metadata.section_path.join(' › ') }}
              </span>
            </div>
            <div class="result-content">{{ result.content || result.text }}</div>
          </div>
        </div>

        <div v-else-if="hasSearched && !isSearching" class="search-empty">
          <span class="material-symbols-outlined">search_off</span>
          <p>未找到相关结果</p>
          <p class="hint">尝试使用不同的关键词或调整检索设置</p>
        </div>

        <div v-else class="search-placeholder">
          <span class="material-symbols-outlined">quiz</span>
          <p>输入问题测试知识库检索效果</p>
          <p class="hint">结果将按相似度排序，显示匹配的文档片段</p>
        </div>
      </div>
    </div>

    <!-- Settings Tab -->
    <div v-if="activeTab === 'settings'" class="tab-content">
      <div class="settings-content">
        <div class="settings-section">
          <div class="section-header">
            <span class="material-symbols-outlined">manage_search</span>
            <div>
              <h4>检索设置</h4>
              <p class="section-desc">控制知识库检索时的行为参数</p>
            </div>
          </div>
          <div class="setting-item">
            <div class="setting-label">
              <label>Top K</label>
              <span class="setting-hint">返回最相关的文档数量</span>
            </div>
            <div class="setting-control">
              <input
                type="range"
                :value="base.topK"
                min="1"
                max="20"
                step="1"
                class="range-input"
                @change="emit('update', { topK: Number(($event.target as HTMLInputElement).value) })"
              />
              <span class="range-value">{{ base.topK }}</span>
            </div>
          </div>
          <div class="setting-item">
            <div class="setting-label">
              <label>相似度阈值</label>
              <span class="setting-hint">最低相似度分数 (0-1)</span>
            </div>
            <div class="setting-control">
              <input
                type="range"
                :value="base.threshold"
                min="0"
                max="1"
                step="0.05"
                class="range-input"
                @change="emit('update', { threshold: Number(($event.target as HTMLInputElement).value) })"
              />
              <span class="range-value">{{ base.threshold }}</span>
            </div>
          </div>
          <div class="setting-item">
            <div class="setting-label">
              <label>语义权重</label>
              <span class="setting-hint">向量语义搜索的权重</span>
            </div>
            <div class="setting-control">
              <input
                type="range"
                :value="base.semanticWeight ?? 0.7"
                min="0"
                max="1"
                step="0.05"
                class="range-input"
                @change="onSemanticWeightChange(Number(($event.target as HTMLInputElement).value))"
              />
              <span class="range-value">{{ (base.semanticWeight ?? 0.7).toFixed(2) }}</span>
            </div>
          </div>
          <div class="setting-item">
            <div class="setting-label">
              <label>关键词权重</label>
              <span class="setting-hint">BM25 关键词搜索的权重</span>
            </div>
            <div class="setting-control">
              <input
                type="range"
                :value="base.keywordWeight ?? 0.3"
                min="0"
                max="1"
                step="0.05"
                class="range-input"
                @change="onKeywordWeightChange(Number(($event.target as HTMLInputElement).value))"
              />
              <span class="range-value">{{ (base.keywordWeight ?? 0.3).toFixed(2) }}</span>
            </div>
          </div>
          <div class="setting-item">
            <div class="setting-label">
              <label>查询改写</label>
              <span class="setting-hint">LLM 自动分析和优化检索查询</span>
            </div>
            <div class="setting-control">
              <label class="toggle-switch">
                <input
                  type="checkbox"
                  :checked="base.queryRewriteEnabled ?? true"
                  @change="emit('update', { queryRewriteEnabled: ($event.target as HTMLInputElement).checked })"
                />
                <span class="toggle-slider"></span>
              </label>
              <span class="toggle-label">{{ (base.queryRewriteEnabled ?? true) ? '已启用' : '已关闭' }}</span>
            </div>
          </div>
        </div>

        <div class="settings-section">
          <div class="section-header">
            <span class="material-symbols-outlined">database</span>
            <div>
              <h4>索引设置</h4>
              <p class="section-desc">控制向量索引的类型和性能</p>
            </div>
          </div>
          <div class="setting-item">
            <div class="setting-label">
              <label>向量后端</label>
              <span class="setting-hint">本地索引优先使用 FAISS，未安装时使用 NumPy。Qdrant 支持本地持久化或远程服务。</span>
            </div>
            <div class="setting-control">
              <select
                class="select-input"
                :value="base.vectorBackend || 'faiss'"
                @change="emit('update', { vectorBackend: ($event.target as HTMLSelectElement).value })"
              >
                <option value="faiss">FAISS（默认）</option>
                <option value="qdrant">Qdrant</option>
              </select>
            </div>
          </div>
          <template v-if="base.embeddingModelId && ['openai', 'ollama'].includes(base.embeddingProviderId)">
            <div class="setting-item">
              <div class="setting-label">
                <label for="embedding-host">嵌入服务地址</label>
                <span class="setting-hint">{{ base.embeddingModelId }} 会把待嵌入的文本发送到此地址。更改后请重新填写密钥。</span>
              </div>
              <div class="setting-control">
                <input id="embedding-host" type="url" class="text-input" :value="base.embeddingBaseUrl"
                  @change="emit('update', { embeddingBaseUrl: ($event.target as HTMLInputElement).value.trim() })" />
              </div>
            </div>
            <div v-if="base.embeddingProviderId === 'openai'" class="setting-item">
              <div class="setting-label"><label for="embedding-key">嵌入服务密钥</label></div>
              <div class="setting-control">
                <input id="embedding-key" type="password" autocomplete="new-password" class="text-input"
                  :placeholder="base.embeddingApiKeyConfigured ? '已设置，输入新值替换' : '可选'"
                  @change="saveSecret('embeddingApiKey', $event)" />
                <button v-if="base.embeddingApiKeyConfigured" @click="emit('update', { embeddingApiKey: '' })">清除密钥</button>
              </div>
            </div>
          </template>
          <template v-if="(base.vectorBackend || 'faiss') === 'qdrant'">
            <div class="setting-item">
              <div class="setting-label">
                <label>Qdrant 地址</label>
                <span class="setting-hint">留空使用本地磁盘。远程模式将同步向量，变更地址后需重新填写密钥。</span>
              </div>
              <div class="setting-control">
                <input
                  type="text"
                  class="text-input"
                  placeholder="http://localhost:6333（留空=嵌入式）"
                  :value="base.qdrantUrl || ''"
                  @change="emit('update', { qdrantUrl: ($event.target as HTMLInputElement).value })"
                />
              </div>
            </div>
            <div class="setting-item">
              <div class="setting-label">
                <label>Qdrant API Key</label>
                <span class="setting-hint">远程模式时的认证密钥（可选）</span>
              </div>
              <div class="setting-control">
                <input
                  type="password"
                  class="text-input"
                  :placeholder="base.qdrantApiKeyConfigured ? '已设置，输入新值替换' : '可选'"
                  :value="base.qdrantApiKey"
                  @change="saveSecret('qdrantApiKey', $event)"
                />
                <button v-if="base.qdrantApiKeyConfigured" @click="emit('update', { qdrantApiKey: '' })">清除密钥</button>
              </div>
            </div>
          </template>
          <div v-if="(base.vectorBackend || 'faiss') !== 'qdrant'" class="setting-item">
            <div class="setting-label">
              <label>索引类型</label>
              <span class="setting-hint">Flat 精确搜索；HNSW 近似搜索（大数据集更快）；Auto 自动切换</span>
            </div>
            <div class="setting-control">
              <select
                class="select-input"
                :value="base.indexType || 'auto'"
                @change="emit('update', { indexType: ($event.target as HTMLSelectElement).value })"
              >
                <option value="auto">Auto（推荐）</option>
                <option value="flat">Flat（精确）</option>
                <option value="hnsw">HNSW（高性能）</option>
              </select>
            </div>
          </div>
        </div>

        <div class="settings-section">
          <div class="section-header">
            <span class="material-symbols-outlined">content_cut</span>
            <div>
              <h4>分块设置</h4>
              <p class="section-desc">控制文档被切分成小块的方式</p>
            </div>
          </div>
          <div class="setting-item">
            <div class="setting-label">
              <label>块大小</label>
              <span class="setting-hint">每个文本块的字符数</span>
            </div>
            <div class="setting-control">
              <input
                type="range"
                :value="base.chunkSize"
                min="100"
                max="4000"
                step="100"
                class="range-input"
                @change="emit('update', { chunkSize: Number(($event.target as HTMLInputElement).value) })"
              />
              <span class="range-value">{{ base.chunkSize }}</span>
            </div>
          </div>
          <div class="setting-item">
            <div class="setting-label">
              <label>重叠大小</label>
              <span class="setting-hint">相邻块之间的重叠字符数</span>
            </div>
            <div class="setting-control">
              <input
                type="range"
                :value="base.chunkOverlap"
                min="0"
                max="500"
                step="10"
                class="range-input"
                @change="emit('update', { chunkOverlap: Number(($event.target as HTMLInputElement).value) })"
              />
              <span class="range-value">{{ base.chunkOverlap }}</span>
            </div>
          </div>
          <div class="setting-item">
            <div class="setting-label">
              <label>分块方法</label>
              <span class="setting-hint">文本分割算法</span>
            </div>
            <div class="setting-control">
              <select
                class="select-input"
                :value="base.chunkMethod || 'recursive'"
                @change="emit('update', { chunkMethod: ($event.target as HTMLSelectElement).value })"
              >
                <option value="recursive">递归分隔符（推荐）</option>
                <option value="sliding_window">滑动窗口</option>
                <option value="semantic">语义分块（基于语义相似度智能分块，效果更好但速度较慢）</option>
              </select>
            </div>
          </div>
        </div>

        <div class="settings-section">
          <div class="section-header">
            <span class="material-symbols-outlined">swap_vert</span>
            <div>
              <h4>重排序 (Reranker)</h4>
              <p class="section-desc">使用外部 Reranker 模型对搜索结果重新排序以提升相关性</p>
            </div>
          </div>
          <div class="setting-item">
            <div class="setting-label">
              <label>重排策略</label>
              <span class="setting-hint">选择重排序方式</span>
            </div>
            <div class="setting-control">
              <select
                class="select-input"
                :value="base.rerankStrategy || 'none'"
                @change="emit('update', { rerankStrategy: ($event.target as HTMLSelectElement).value })"
              >
                <option value="none">无</option>
                <option value="mmr">MMR 多样性</option>
                <option value="reranker">外部 Reranker</option>
              </select>
            </div>
          </div>
          <template v-if="(base.rerankStrategy || 'none') === 'reranker'">
            <div class="setting-item">
              <div class="setting-label">
                <label>提供商</label>
                <span class="setting-hint">Reranker API 类型</span>
              </div>
              <div class="setting-control">
                <select
                  class="select-input"
                  :value="base.rerankerProviderId || 'default'"
                  @change="emit('update', { rerankerProviderId: ($event.target as HTMLSelectElement).value })"
                >
                  <option value="default">通用 (OpenAI 兼容)</option>
                  <option value="jina">Jina</option>
                  <option value="voyage">VoyageAI</option>
                  <option value="bailian">阿里百炼</option>
                  <option value="tei">TEI (HuggingFace)</option>
                </select>
              </div>
            </div>
            <div class="setting-item">
              <div class="setting-label">
                <label>模型名</label>
                <span class="setting-hint">Reranker 模型 ID</span>
              </div>
              <div class="setting-control">
                <input
                  type="text"
                  class="text-input"
                  placeholder="如 jina-reranker-v2-base-multilingual"
                  :value="base.rerankerModelId || ''"
                  @change="emit('update', { rerankerModelId: ($event.target as HTMLInputElement).value })"
                />
              </div>
            </div>
            <div class="setting-item">
              <div class="setting-label">
                <label>API 地址</label>
                <span class="setting-hint">Reranker 服务地址</span>
              </div>
              <div class="setting-control">
                <input
                  type="text"
                  class="text-input"
                  placeholder="https://api.jina.ai"
                  :value="base.rerankerBaseUrl || ''"
                  @change="emit('update', { rerankerBaseUrl: ($event.target as HTMLInputElement).value })"
                />
              </div>
            </div>
            <div class="setting-item">
              <div class="setting-label">
                <label>API Key</label>
                <span class="setting-hint">API 密钥</span>
              </div>
              <div class="setting-control">
                <input
                  type="password"
                  class="text-input"
                  :placeholder="base.rerankerApiKeyConfigured ? '已设置，输入新值替换' : 'sk-...'"
                  :value="base.rerankerApiKey"
                  @change="saveSecret('rerankerApiKey', $event)"
                />
                <button v-if="base.rerankerApiKeyConfigured" @click="emit('update', { rerankerApiKey: '' })">清除密钥</button>
              </div>
            </div>
          </template>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.knowledge-detail {
  max-width: 960px;
  padding: 24px;
}

/* Header */
.detail-header {
  margin-bottom: 24px;
}

.header-main {
  margin-bottom: 16px;
}

.title-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.header-info h2 {
  font-size: 1.4rem;
  font-weight: 700;
  margin: 0;
  color: var(--c-text-main);
  line-height: 1.3;
}

.description {
  font-size: 0.88rem;
  color: var(--c-text-muted);
  margin: 6px 0 0 0;
  line-height: 1.5;
}

.icon-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 6px;
  transition: all 0.15s;
  flex-shrink: 0;
}

.icon-btn:hover {
  background: var(--bg-main);
  color: var(--c-primary);
}

.icon-btn .material-symbols-outlined {
  font-size: 18px;
}

.icon-btn.sm {
  width: 28px;
  height: 28px;
}

.icon-btn.sm .material-symbols-outlined {
  font-size: 17px;
}

.icon-btn.danger:hover {
  background: rgba(255, 62, 62, 0.1);
  color: var(--c-alert);
}

/* Edit form */
.header-edit {
  max-width: 480px;
}

.name-input {
  width: 100%;
  padding: 10px 14px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  color: var(--c-text-main);
  font-size: 1.1rem;
  font-weight: 600;
  margin-bottom: 8px;
  outline: none;
}

.name-input:focus { border-color: var(--c-primary); }

.desc-input {
  width: 100%;
  padding: 10px 14px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  color: var(--c-text-main);
  font-size: 0.88rem;
  resize: none;
  margin-bottom: 12px;
  outline: none;
  font-family: inherit;
}

.desc-input:focus { border-color: var(--c-primary); }

.edit-actions {
  display: flex;
  gap: 8px;
}

/* Stats */
.stats-row {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
}

.stat-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 16px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 10px;
  min-width: 110px;
}

.stat-icon {
  font-size: 22px;
  color: var(--c-primary);
  opacity: 0.7;
}

.stat-content {
  display: flex;
  flex-direction: column;
}

.stat-value {
  font-size: 1.1rem;
  font-weight: 700;
  color: var(--c-text-main);
  line-height: 1.2;
}

.stat-label {
  font-size: 0.72rem;
  color: var(--c-text-muted);
}

.stat-card.processing .stat-icon {
  color: var(--c-primary);
}

.stat-card.processing .stat-value {
  color: var(--c-primary);
}

/* Tabs */
.tabs {
  display: flex;
  gap: 2px;
  margin-bottom: 20px;
  border-bottom: 1px solid var(--c-border);
}

.tab {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 11px 16px;
  background: transparent;
  border: none;
  border-bottom: 2px solid transparent;
  color: var(--c-text-muted);
  font-size: 0.88rem;
  cursor: pointer;
  transition: all 0.15s ease;
  margin-bottom: -1px;
  white-space: nowrap;
}

.tab:hover { color: var(--c-text-main); }

.tab.active {
  color: var(--c-primary);
  border-bottom-color: var(--c-primary);
}

.tab .material-symbols-outlined { font-size: 18px; }

.tab-count {
  font-size: 0.72rem;
  background: var(--c-border);
  padding: 1px 7px;
  border-radius: 8px;
  color: var(--c-text-muted);
}

.tab.active .tab-count {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.tab-content { min-height: 300px; }

/* Buttons */
.btn-primary {
  padding: 8px 18px;
  background: var(--c-primary);
  border: none;
  border-radius: 7px;
  color: var(--bg-main);
  font-size: 0.85rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s;
}

.btn-primary:hover { opacity: 0.9; }
.btn-primary:disabled { opacity: 0.5; cursor: not-allowed; }
.btn-primary.sm { padding: 6px 14px; font-size: 0.82rem; }

.btn-secondary {
  padding: 8px 18px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 7px;
  color: var(--c-text-muted);
  font-size: 0.85rem;
  cursor: pointer;
  transition: all 0.15s;
}

.btn-secondary:hover { border-color: var(--c-text-muted); color: var(--c-text-main); }
.btn-secondary.sm { padding: 6px 14px; font-size: 0.82rem; }

/* Drop Zone */
.drop-zone {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 28px 24px;
  margin-bottom: 16px;
  border: 2px dashed var(--c-border);
  border-radius: 12px;
  background: var(--bg-panel);
  cursor: pointer;
  transition: all 0.2s ease;
}

.drop-zone:hover {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.drop-zone.drag-over {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
  transform: scale(1.005);
}

.drop-content {
  display: flex;
  align-items: center;
  gap: 16px;
}

.drop-icon {
  font-size: 36px;
  color: var(--c-text-muted);
  transition: color 0.2s;
}

.drop-zone:hover .drop-icon,
.drop-zone.drag-over .drop-icon {
  color: var(--c-primary);
}

.drop-text {
  text-align: left;
}

.drop-title {
  font-size: 0.92rem;
  color: var(--c-text-main);
  margin: 0 0 4px 0;
  font-weight: 500;
}

.drop-subtitle {
  font-size: 0.78rem;
  color: var(--c-text-muted);
  margin: 0;
}

.upload-progress-bar {
  width: 100%;
  height: 3px;
  background: var(--c-border);
  border-radius: 2px;
  margin-top: 12px;
  overflow: hidden;
}

.upload-progress {
  height: 100%;
  background: var(--c-primary);
  transition: width 0.3s ease;
}

/* Add Actions */
.add-actions {
  display: flex;
  gap: 8px;
  margin-bottom: 16px;
}

.action-chip {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 14px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 20px;
  color: var(--c-text-muted);
  font-size: 0.82rem;
  cursor: pointer;
  transition: all 0.15s;
}

.action-chip:hover,
.action-chip.active {
  border-color: var(--c-primary);
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.action-chip .material-symbols-outlined { font-size: 17px; }

/* Slide transition */
.slide-enter-active,
.slide-leave-active {
  transition: all 0.2s ease;
}
.slide-enter-from,
.slide-leave-to {
  opacity: 0;
  max-height: 0;
  margin-bottom: 0;
}

/* Input Cards */
.input-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 16px;
  padding: 16px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 10px;
}

.input-card-header {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-text-main);
}

.input-card-header .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-primary);
}

.input-card input,
.input-card textarea {
  width: 100%;
  padding: 10px 14px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  color: var(--c-text-main);
  font-size: 0.88rem;
  font-family: inherit;
  outline: none;
}

.input-card textarea {
  resize: vertical;
  min-height: 80px;
}

.input-card input:focus,
.input-card textarea:focus {
  border-color: var(--c-primary);
}

.input-card-actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}

.checkbox-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.85rem;
  color: var(--c-text-muted);
  cursor: pointer;
}

.checkbox-row input[type="checkbox"] {
  accent-color: var(--c-primary);
}

.dir-result {
  font-size: 0.8rem;
  padding: 6px 10px;
  background: var(--bg-main);
  border-radius: 6px;
  color: var(--c-text-muted);
}

.dir-result .error-text {
  color: var(--c-alert);
}

/* Item Filters */
.item-filters {
  display: flex;
  gap: 6px;
  margin-bottom: 16px;
}

.filter-chip {
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 5px 12px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 16px;
  color: var(--c-text-muted);
  font-size: 0.78rem;
  cursor: pointer;
  transition: all 0.15s;
}

.filter-chip:hover {
  border-color: var(--c-text-muted);
}

.filter-chip.active {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.chip-count {
  font-variant-numeric: tabular-nums;
}

/* Item transition */
.item-enter-active,
.item-leave-active {
  transition: all 0.2s ease;
}
.item-enter-from {
  opacity: 0;
  transform: translateY(-8px);
}
.item-leave-to {
  opacity: 0;
  transform: translateX(20px);
}

/* Item Cards */
.item-card {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 12px 14px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 10px;
  margin-bottom: 8px;
  transition: all 0.15s;
}

.item-card:hover {
  border-color: var(--c-primary-dim);
}

.item-card.failed {
  border-color: rgba(255, 62, 62, 0.2);
}

.item-icon-wrap {
  width: 36px;
  height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  flex-shrink: 0;
  background: var(--c-primary-dim);
}

.item-icon-wrap .material-symbols-outlined {
  font-size: 20px;
  color: var(--c-primary);
}

.item-icon-wrap.url {
  background: rgba(59, 130, 246, 0.1);
}
.item-icon-wrap.url .material-symbols-outlined {
  color: #3b82f6;
}

.item-icon-wrap.note {
  background: rgba(234, 179, 8, 0.1);
}
.item-icon-wrap.note .material-symbols-outlined {
  color: #eab308;
}

.item-body {
  flex: 1;
  min-width: 0;
}

.item-name {
  font-size: 0.88rem;
  font-weight: 500;
  color: var(--c-text-main);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  line-height: 1.3;
}

.item-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
}

.item-tag {
  font-size: 0.7rem;
  padding: 1px 8px;
  border-radius: 4px;
  background: var(--bg-main);
  color: var(--c-text-muted);
}

.item-tag.type {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.item-tag.status.completed {
  background: rgba(16, 185, 129, 0.1);
  color: var(--c-success, #10b981);
}

.item-tag.status.processing,
.item-tag.status.pending {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.item-tag.status.failed {
  background: rgba(255, 62, 62, 0.1);
  color: var(--c-alert);
}

.item-progress {
  margin-top: 8px;
  display: flex;
  align-items: center;
  gap: 8px;
}

.progress-text {
  font-size: 0.72rem;
  color: var(--c-primary);
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  min-width: 32px;
}

.progress-bar {
  height: 3px;
  background: var(--c-border);
  border-radius: 2px;
  overflow: hidden;
}

.progress-fill {
  height: 100%;
  background: var(--c-primary);
  transition: width 0.5s ease;
  border-radius: 2px;
}

.item-error {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 0.75rem;
  color: var(--c-alert);
  margin-top: 6px;
}

.item-error .material-symbols-outlined {
  font-size: 14px;
}

.item-incremental {
  display: flex;
  gap: 6px;
  margin-top: 6px;
}

.incr-tag {
  font-size: 0.7rem;
  padding: 1px 6px;
  border-radius: 4px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}

.incr-tag.added {
  background: rgba(16, 185, 129, 0.1);
  color: #10b981;
}

.incr-tag.removed {
  background: rgba(255, 62, 62, 0.1);
  color: var(--c-alert);
}

.incr-tag.unchanged {
  background: var(--bg-main);
  color: var(--c-text-muted);
}

.item-actions {
  display: flex;
  gap: 2px;
  opacity: 0;
  transition: opacity 0.15s;
  flex-shrink: 0;
  margin-top: 4px;
}

.item-card:hover .item-actions {
  opacity: 1;
}

.item-card.failed .item-actions {
  opacity: 1;
}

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
  opacity: 0.25;
  margin-bottom: 12px;
}

.empty-title { margin: 0; font-size: 0.95rem; color: var(--c-text-main); }
.empty-hint { font-size: 0.82rem; margin-top: 6px; }

/* Search Test */
.search-test {
  max-width: 700px;
}

.search-input-wrap {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 10px;
  margin-bottom: 20px;
}

.search-input-wrap:focus-within {
  border-color: var(--c-primary);
}

.search-input-wrap .material-symbols-outlined {
  font-size: 20px;
  color: var(--c-text-muted);
}

.search-input-wrap input {
  flex: 1;
  background: transparent;
  border: none;
  outline: none;
  color: var(--c-text-main);
  font-size: 0.9rem;
}

.search-input-wrap input::placeholder {
  color: var(--c-text-muted);
}

.search-loading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 40px;
  color: var(--c-text-muted);
  font-size: 0.9rem;
}

.results-header {
  font-size: 0.82rem;
  color: var(--c-text-muted);
  margin-bottom: 12px;
}

.result-card {
  padding: 14px 16px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 10px;
  margin-bottom: 10px;
}

.result-header {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}

.result-rank {
  font-size: 0.78rem;
  font-weight: 600;
  color: var(--c-primary);
}

.result-score {
  font-size: 0.75rem;
  padding: 2px 8px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-radius: 4px;
}

.result-source {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.result-content {
  font-size: 0.85rem;
  color: var(--c-text-main);
  line-height: 1.6;
  white-space: pre-wrap;
  max-height: 120px;
  overflow: hidden;
}

.result-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 8px;
}

.meta-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 0.72rem;
  padding: 2px 8px;
  border-radius: 4px;
  color: var(--c-text-muted);
  background: var(--bg-main);
}

.meta-tag .material-symbols-outlined {
  font-size: 13px;
}

.meta-tag.page {
  background: rgba(59, 130, 246, 0.1);
  color: #3b82f6;
}

.meta-tag.section {
  background: rgba(139, 92, 246, 0.1);
  color: #8b5cf6;
}

.search-empty,
.search-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 48px 24px;
  text-align: center;
  color: var(--c-text-muted);
}

.search-empty .material-symbols-outlined,
.search-placeholder .material-symbols-outlined {
  font-size: 48px;
  opacity: 0.25;
  margin-bottom: 12px;
}

.search-empty p,
.search-placeholder p {
  margin: 0;
  font-size: 0.92rem;
  color: var(--c-text-main);
}

.search-empty .hint,
.search-placeholder .hint {
  font-size: 0.82rem;
  color: var(--c-text-muted);
  margin-top: 6px;
}

.search-error {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 48px 24px;
  text-align: center;
  color: var(--c-alert);
}

.search-error .material-symbols-outlined {
  font-size: 48px;
  opacity: 0.5;
  margin-bottom: 12px;
}

.search-error p {
  margin: 0;
  font-size: 0.92rem;
}

.search-error .hint {
  font-size: 0.82rem;
  color: var(--c-text-muted);
  margin-top: 6px;
}

.search-time {
  font-size: 0.78rem;
  color: var(--c-text-muted);
}

/* Settings */
.settings-content {
  max-width: 560px;
}

.settings-section {
  margin-bottom: 28px;
  padding: 20px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 12px;
}

.section-header {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 20px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--c-border);
}

.section-header > .material-symbols-outlined {
  font-size: 22px;
  color: var(--c-primary);
  margin-top: 2px;
}

.section-header h4 {
  font-size: 0.95rem;
  font-weight: 600;
  color: var(--c-text-main);
  margin: 0;
}

.section-desc {
  font-size: 0.78rem;
  color: var(--c-text-muted);
  margin: 4px 0 0 0;
}

.setting-item {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 20px;
  margin-bottom: 18px;
}

.setting-item:last-child {
  margin-bottom: 0;
}

.setting-label {
  flex-shrink: 0;
  min-width: 100px;
}

.setting-label label {
  display: block;
  font-size: 0.88rem;
  font-weight: 500;
  color: var(--c-text-main);
}

.setting-hint {
  display: block;
  font-size: 0.72rem;
  color: var(--c-text-muted);
  margin-top: 2px;
}

.setting-control {
  display: flex;
  align-items: center;
  gap: 12px;
  flex: 1;
  max-width: 280px;
}

.range-input {
  flex: 1;
  height: 4px;
  -webkit-appearance: none;
  appearance: none;
  background: var(--c-border);
  border-radius: 2px;
  outline: none;
}

.range-input::-webkit-slider-thumb {
  -webkit-appearance: none;
  width: 14px;
  height: 14px;
  background: var(--c-primary);
  border-radius: 50%;
  cursor: pointer;
  transition: transform 0.15s;
}

.range-input::-webkit-slider-thumb:hover {
  transform: scale(1.2);
}

.range-value {
  min-width: 40px;
  text-align: center;
  font-size: 0.85rem;
  font-weight: 600;
  color: var(--c-text-main);
  font-variant-numeric: tabular-nums;
}

.select-input {
  flex: 1;
  padding: 7px 10px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 7px;
  color: var(--c-text-main);
  font-size: 0.85rem;
  outline: none;
  cursor: pointer;
  max-width: 280px;
}

.select-input:focus { border-color: var(--c-primary); }

.text-input {
  flex: 1;
  padding: 7px 10px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 7px;
  color: var(--c-text-main);
  font-size: 0.85rem;
  outline: none;
  max-width: 280px;
}

.text-input:focus { border-color: var(--c-primary); }

.text-input::placeholder {
  color: var(--c-text-muted);
  font-size: 0.8rem;
}

.spinning {
  animation: spin 1s linear infinite;
}

/* Toggle Switch */
.toggle-switch {
  position: relative;
  display: inline-block;
  width: 40px;
  height: 22px;
  flex-shrink: 0;
}

.toggle-switch input {
  opacity: 0;
  width: 0;
  height: 0;
}

.toggle-slider {
  position: absolute;
  cursor: pointer;
  inset: 0;
  background: var(--c-border);
  border-radius: 11px;
  transition: 0.2s;
}

.toggle-slider::before {
  content: "";
  position: absolute;
  height: 16px;
  width: 16px;
  left: 3px;
  bottom: 3px;
  background: white;
  border-radius: 50%;
  transition: 0.2s;
}

.toggle-switch input:checked + .toggle-slider {
  background: var(--c-primary);
}

.toggle-switch input:checked + .toggle-slider::before {
  transform: translateX(18px);
}

.toggle-label {
  font-size: 0.82rem;
  color: var(--c-text-muted);
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
