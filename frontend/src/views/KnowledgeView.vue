<script setup lang="ts">
/**
 * Knowledge Base Management View
 * Optimized UI with search, better layout, and professional design
 */
import { ref, computed, watch, onMounted } from 'vue'
import { useKnowledgeStore } from '@/stores/knowledge'
import KnowledgeList from '@/components/knowledge/KnowledgeList.vue'
import KnowledgeDetail from '@/components/knowledge/KnowledgeDetail.vue'
import AddKnowledgeModal from '@/components/knowledge/AddKnowledgeModal.vue'

const knowledgeStore = useKnowledgeStore()

const showAddModal = ref(false)
const selectedBaseId = ref<string | null>(null)
const createError = ref('')
const sidebarCollapsed = ref(false)

// Get all knowledge bases
const knowledgeBases = computed(() => knowledgeStore.allBases)

// Get selected knowledge base
const selectedBase = computed(() => {
  if (!selectedBaseId.value) return null
  return knowledgeStore.getBase(selectedBaseId.value)
})

// Stats
const totalBases = computed(() => knowledgeBases.value.length)
const totalDocuments = computed(() => knowledgeStore.totalDocuments)
const processingCount = computed(() => knowledgeStore.activeJobs.length)

// Select a knowledge base
function selectBase(baseId: string) {
  selectedBaseId.value = baseId
  knowledgeStore.setActiveBase(baseId)
}

// Create new knowledge base
async function handleCreateBase(data: {
  name: string
  description?: string
  chunkSize?: number
  chunkOverlap?: number
  topK?: number
  threshold?: number
}) {
  try {
    createError.value = ''
    const base = await knowledgeStore.createBase(data)
    selectedBaseId.value = base.id
    showAddModal.value = false
  } catch (e: any) {
    const detail = e?.response?.data?.detail || e?.message || ''
    if (e?.response?.status === 409 || detail.includes('已存在')) {
      createError.value = detail || '该名称已存在'
    } else {
      createError.value = detail || '创建失败，请重试'
    }
  }
}

// Delete knowledge base
async function handleDeleteBase(baseId: string) {
  if (confirm('确定要删除这个知识库吗？此操作不可撤销。')) {
    await knowledgeStore.deleteBase(baseId)
    if (selectedBaseId.value === baseId) {
      selectedBaseId.value = null
    }
  }
}

// Retry loading when the view mounts (handles case where store's auto-fetch
// failed because the backend wasn't ready yet at app startup)
onMounted(() => {
  if (knowledgeStore.allBases.length === 0 && !knowledgeStore.isLoading) {
    knowledgeStore.fetchBases()
  }
})

// Initialize — auto-select first base when list loads
watch(knowledgeBases, (bases) => {
  if (bases.length > 0 && !selectedBaseId.value) {
    selectedBaseId.value = bases[0].id
    knowledgeStore.setActiveBase(bases[0].id)
  }
}, { immediate: true })
</script>

<template>
  <div class="knowledge-view">
    <!-- Header -->
    <header class="view-header">
      <div class="header-left">
        <button class="sidebar-toggle" @click="sidebarCollapsed = !sidebarCollapsed" :title="sidebarCollapsed ? '展开侧栏' : '收起侧栏'">
          <span class="material-symbols-outlined">{{ sidebarCollapsed ? 'menu' : 'menu_open' }}</span>
        </button>
        <div class="header-title">
          <h1>
            <span class="material-symbols-outlined title-icon">auto_stories</span>
            知识库
          </h1>
          <div class="header-badges">
            <span class="badge">
              <span class="material-symbols-outlined">database</span>
              {{ totalBases }}
            </span>
            <span class="badge">
              <span class="material-symbols-outlined">description</span>
              {{ totalDocuments }}
            </span>
            <span v-if="processingCount > 0" class="badge processing">
              <span class="material-symbols-outlined spinning">progress_activity</span>
              {{ processingCount }}
            </span>
          </div>
        </div>
      </div>
      <div class="header-actions">
        <button class="create-btn" @click="showAddModal = true">
          <span class="material-symbols-outlined">add</span>
          <span class="btn-text">新建知识库</span>
        </button>
      </div>
    </header>

    <!-- Main Content -->
    <div class="view-content">
      <!-- Sidebar: Knowledge Base List -->
      <aside class="sidebar" :class="{ collapsed: sidebarCollapsed }">
        <KnowledgeList
          :bases="knowledgeBases"
          :selected-id="selectedBaseId"
          @select="selectBase"
          @delete="handleDeleteBase"
          @create="showAddModal = true"
        />
      </aside>

      <!-- Resize Handle -->
      <div class="resize-handle" v-if="!sidebarCollapsed"></div>

      <!-- Main: Knowledge Base Detail -->
      <main class="main-panel">
        <KnowledgeDetail
          v-if="selectedBase"
          :base="selectedBase"
          @update="(updates) => knowledgeStore.updateBase(selectedBase!.id, updates)"
        />
        <div v-else-if="knowledgeStore.isLoading" class="empty-state">
          <div class="empty-illustration">
            <span class="material-symbols-outlined spinning">progress_activity</span>
          </div>
          <h3>加载中...</h3>
        </div>
        <div v-else class="empty-state">
          <div class="empty-illustration">
            <span class="material-symbols-outlined">library_books</span>
          </div>
          <h3>{{ totalBases === 0 ? '开始构建你的知识库' : '选择一个知识库' }}</h3>
          <p v-if="totalBases === 0">知识库可以帮助 AI 基于你的文档进行精准回答</p>
          <p v-else>从左侧列表选择一个知识库查看详情</p>
          <button v-if="totalBases === 0" class="create-btn-lg" @click="showAddModal = true">
            <span class="material-symbols-outlined">add_circle</span>
            创建第一个知识库
          </button>
        </div>
      </main>
    </div>

    <!-- Add Knowledge Base Modal -->
    <AddKnowledgeModal
      :visible="showAddModal"
      :server-error="createError"
      @close="showAddModal = false; createError = ''"
      @create="handleCreateBase"
    />
  </div>
</template>

<style scoped>
.knowledge-view {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: var(--bg-main);
}

/* Header */
.view-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0 20px;
  height: 52px;
  min-height: 52px;
  border-bottom: 1px solid var(--c-border);
  background: var(--bg-panel);
  gap: 16px;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.sidebar-toggle {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 6px;
  transition: all 0.2s ease;
  flex-shrink: 0;
}

.sidebar-toggle:hover {
  background: var(--bg-main);
  color: var(--c-text-main);
}

.header-title {
  display: flex;
  align-items: center;
  gap: 16px;
  min-width: 0;
}

.header-title h1 {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 1.05rem;
  font-weight: 600;
  margin: 0;
  color: var(--c-text-main);
  white-space: nowrap;
}

.title-icon {
  font-size: 22px;
  color: var(--c-primary);
}

.header-badges {
  display: flex;
  gap: 8px;
}

.badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 10px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  font-variant-numeric: tabular-nums;
}

.badge .material-symbols-outlined {
  font-size: 14px;
}

.badge.processing {
  color: var(--c-primary);
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.create-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 7px 16px;
  background: var(--c-primary);
  border: none;
  border-radius: 8px;
  color: var(--bg-main);
  font-size: 0.85rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s ease;
  white-space: nowrap;
}

.create-btn:hover {
  opacity: 0.9;
  box-shadow: 0 2px 8px rgba(0, 242, 255, 0.25);
}

.create-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Content */
.view-content {
  flex: 1;
  display: flex;
  overflow: hidden;
  margin: 12px;
  border: 1px solid var(--c-border);
  border-radius: 12px;
}

.sidebar {
  width: 280px;
  min-width: 280px;
  border-right: 1px solid var(--c-border);
  background: var(--bg-panel);
  overflow: hidden;
  transition: width 0.25s ease, min-width 0.25s ease, opacity 0.2s ease;
  border-radius: 12px 0 0 12px;
}

.sidebar.collapsed {
  width: 0;
  min-width: 0;
  border-right: none;
  opacity: 0;
  pointer-events: none;
}

.sidebar.collapsed + .resize-handle + .main-panel {
  border-radius: 12px;
}

.resize-handle {
  width: 3px;
  cursor: col-resize;
  background: transparent;
  transition: background 0.2s;
  flex-shrink: 0;
  margin-left: -2px;
}

.resize-handle:hover {
  background: var(--c-primary);
}

.main-panel {
  flex: 1;
  overflow-y: auto;
  min-width: 0;
  background: var(--bg-panel);
  border-radius: 0 12px 12px 0;
}

/* Empty State */
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  text-align: center;
  color: var(--c-text-muted);
  padding: 40px;
}

.empty-illustration {
  width: 96px;
  height: 96px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--c-primary-dim);
  border-radius: 24px;
  margin-bottom: 24px;
}

.empty-illustration .material-symbols-outlined {
  font-size: 48px;
  color: var(--c-primary);
  opacity: 0.7;
}

.empty-state h3 {
  font-size: 1.15rem;
  font-weight: 600;
  color: var(--c-text-main);
  margin: 0 0 8px 0;
}

.empty-state p {
  font-size: 0.9rem;
  margin: 0 0 28px 0;
  max-width: 320px;
  line-height: 1.5;
}

.create-btn-lg {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 28px;
  background: var(--c-primary);
  border: none;
  border-radius: 10px;
  color: var(--bg-main);
  font-size: 0.95rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s ease;
}

.create-btn-lg:hover {
  opacity: 0.9;
  box-shadow: 0 4px 16px rgba(0, 242, 255, 0.3);
}

.create-btn-lg .material-symbols-outlined {
  font-size: 22px;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* Responsive */
@media (max-width: 768px) {
  .sidebar {
    width: 240px;
    min-width: 240px;
  }
  .header-badges {
    display: none;
  }
  .btn-text {
    display: none;
  }
  .create-btn {
    padding: 7px 10px;
  }
}
</style>
