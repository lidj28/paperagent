<script setup lang="ts">
/**
 * Knowledge Base Management View
 * Full-featured knowledge base management interface
 */
import { ref, computed, watch } from 'vue'
import { useKnowledgeStore } from '@/stores/knowledge'
import KnowledgeList from '@/components/knowledge/KnowledgeList.vue'
import KnowledgeDetail from '@/components/knowledge/KnowledgeDetail.vue'
import AddKnowledgeModal from '@/components/knowledge/AddKnowledgeModal.vue'

const knowledgeStore = useKnowledgeStore()

const showAddModal = ref(false)
const selectedBaseId = ref<string | null>(null)
const createError = ref('')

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
    <div class="view-header">
      <div class="header-left">
        <h1>
          <span class="material-symbols-outlined">menu_book</span>
          知识库管理
        </h1>
        <div class="stats">
          <span class="stat">
            <span class="material-symbols-outlined">folder</span>
            {{ totalBases }} 个知识库
          </span>
          <span class="stat">
            <span class="material-symbols-outlined">description</span>
            {{ totalDocuments }} 个文档
          </span>
          <span v-if="processingCount > 0" class="stat processing">
            <span class="material-symbols-outlined spinning">sync</span>
            {{ processingCount }} 处理中
          </span>
        </div>
      </div>
      <button class="create-btn" @click="showAddModal = true">
        <span class="material-symbols-outlined">add</span>
        新建知识库
      </button>
    </div>

    <!-- Main Content -->
    <div class="view-content">
      <!-- Sidebar: Knowledge Base List -->
      <aside class="sidebar">
        <KnowledgeList
          :bases="knowledgeBases"
          :selected-id="selectedBaseId"
          @select="selectBase"
          @delete="handleDeleteBase"
          @create="showAddModal = true"
        />
      </aside>

      <!-- Main: Knowledge Base Detail -->
      <main class="main-panel">
        <KnowledgeDetail
          v-if="selectedBase"
          :base="selectedBase"
          @update="(updates) => knowledgeStore.updateBase(selectedBase!.id, updates)"
        />
        <div v-else class="empty-state">
          <span class="material-symbols-outlined">folder_open</span>
          <h3>选择或创建知识库</h3>
          <p>从左侧选择一个知识库，或创建新的知识库开始使用</p>
          <button class="create-btn" @click="showAddModal = true">
            <span class="material-symbols-outlined">add</span>
            新建知识库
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
  padding: 16px 24px;
  border-bottom: 1px solid var(--c-border);
  background: var(--bg-panel);
}

.header-left h1 {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 1.25rem;
  font-weight: 600;
  margin: 0 0 8px 0;
  color: var(--c-text-main);
}

.header-left h1 .material-symbols-outlined {
  font-size: 24px;
  color: var(--c-primary);
}

.stats {
  display: flex;
  gap: 16px;
}

.stat {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.85rem;
  color: var(--c-text-muted);
}

.stat .material-symbols-outlined {
  font-size: 16px;
}

.stat.processing {
  color: var(--c-primary);
}

.create-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 20px;
  background: var(--c-primary);
  border: none;
  border-radius: 8px;
  color: var(--bg-main);
  font-size: 0.9rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s ease;
}

.create-btn:hover {
  transform: translateY(-1px);
  box-shadow: 0 4px 12px rgba(0, 242, 255, 0.3);
}

.create-btn .material-symbols-outlined {
  font-size: 20px;
}

/* Content */
.view-content {
  flex: 1;
  display: flex;
  overflow: hidden;
}

.sidebar {
  width: 300px;
  border-right: 1px solid var(--c-border);
  background: var(--bg-panel);
  overflow-y: auto;
}

.main-panel {
  flex: 1;
  overflow-y: auto;
  padding: 24px;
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
}

.empty-state .material-symbols-outlined {
  font-size: 64px;
  opacity: 0.3;
  margin-bottom: 16px;
}

.empty-state h3 {
  font-size: 1.1rem;
  font-weight: 500;
  color: var(--c-text-main);
  margin: 0 0 8px 0;
}

.empty-state p {
  font-size: 0.9rem;
  margin: 0 0 24px 0;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
