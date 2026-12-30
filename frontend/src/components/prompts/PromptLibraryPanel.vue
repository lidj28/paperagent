<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import type { PromptTemplate } from '@/types/assistant'
import { usePromptLibraryStore } from '@/stores/promptLibrary'
import { useToast } from '@/composables/useToast'

const emit = defineEmits<{
  applyAsSystem: [content: string]
}>()

const store = usePromptLibraryStore()
const toast = useToast()
const saving = ref(false)

const search = ref('')
const activeCategory = ref<string | null>(null)
const showEditor = ref(false)
const editingTemplate = ref<PromptTemplate | null>(null)
const expandedTemplateId = ref<string | null>(null)

// Editor form
const editorTitle = ref('')
const editorContent = ref('')
const editorCategory = ref('Custom')

const categories = computed(() => {
  const cats = new Set<string>()
  for (const t of store.templates) {
    cats.add(t.category)
  }
  return Array.from(cats).sort()
})

const categoryIcons: Record<string, string> = {
  Analysis: 'analytics',
  Review: 'rate_review',
  Understanding: 'school',
  Extraction: 'table_chart',
  Custom: 'edit_note',
  Writing: 'edit',
  Research: 'science',
}

const filteredTemplates = computed(() => {
  let list = store.templates
  if (activeCategory.value) {
    list = list.filter(t => t.category === activeCategory.value)
  }
  if (search.value.trim()) {
    const q = search.value.toLowerCase()
    list = list.filter(t =>
      t.title.toLowerCase().includes(q) ||
      t.content.toLowerCase().includes(q)
    )
  }
  return list
})

function openCreate() {
  editingTemplate.value = null
  editorTitle.value = ''
  editorContent.value = ''
  editorCategory.value = 'Custom'
  showEditor.value = true
}

function openEdit(t: PromptTemplate) {
  if (t.isBuiltIn) return
  editingTemplate.value = t
  editorTitle.value = t.title
  editorContent.value = t.content
  editorCategory.value = t.category
  showEditor.value = true
}

function toggleExpand(id: string) {
  expandedTemplateId.value = expandedTemplateId.value === id ? null : id
}

async function saveTemplate() {
  if (!editorTitle.value.trim() || !editorContent.value.trim()) return

  if (saving.value) return
  saving.value = true
  try {
    const data = { title: editorTitle.value.trim(), content: editorContent.value, category: editorCategory.value.trim() || 'Custom' }
    const saved = editingTemplate.value
      ? await store.updateTemplate(editingTemplate.value.id, data)
      : await store.createTemplate(data)
    if (!saved) return toast.error('模板保存失败，输入内容已保留')
    activeCategory.value = null
    search.value = ''
    showEditor.value = false
  } finally {
    saving.value = false
  }
}

async function handleDelete(t: PromptTemplate) {
  if (t.isBuiltIn) return
  if (confirm(`Delete "${t.title}"?`)) {
    if (!await store.deleteTemplate(t.id)) toast.error('删除模板失败')
  }
}

async function copyToClipboard(content: string) {
  try {
    await navigator.clipboard.writeText(content)
    toast.success('提示词已复制')
  } catch {
    toast.error('复制失败，请手动复制模板内容')
  }
}

onMounted(() => {
  if (!store.templates.length) {
    store.initialize()
  }
})
</script>

<template>
  <div class="prompt-library">
    <!-- Header -->
    <div class="library-header">
      <div class="header-left">
        <span class="material-symbols-outlined icon-glow">edit_note</span>
        <div class="header-text">
          <span class="header-title">Prompt Templates</span>
          <span class="header-desc">Quick prompts for document analysis</span>
        </div>
      </div>
      <span class="stat-badge">
        <span class="material-symbols-outlined">description</span>
        {{ store.templates.length }}
      </span>
    </div>

    <!-- Search & Actions -->
    <div class="toolbar">
      <div class="search-box">
        <span class="material-symbols-outlined">search</span>
        <input v-model="search" type="text" placeholder="Search templates..." class="search-input" />
      </div>
      <button class="btn-create" @click="openCreate">
        <span class="material-symbols-outlined">add</span>
        New Template
      </button>
    </div>

    <!-- Categories -->
    <div class="category-bar">
      <button
        class="cat-chip" :class="{ active: !activeCategory }"
        @click="activeCategory = null"
      >
        <span class="material-symbols-outlined">apps</span>
        All
      </button>
      <button
        v-for="cat in categories" :key="cat"
        class="cat-chip" :class="{ active: activeCategory === cat }"
        @click="activeCategory = cat"
      >
        <span class="material-symbols-outlined">{{ categoryIcons[cat] || 'folder' }}</span>
        {{ cat }}
      </button>
    </div>

    <!-- Template List -->
    <div class="templates-container">
      <div v-if="filteredTemplates.length" class="templates-list">
        <div
          v-for="t in filteredTemplates" :key="t.id"
          class="template-item"
          :class="{ expanded: expandedTemplateId === t.id, 'built-in': t.isBuiltIn }"
        >
          <div class="template-header" @click="toggleExpand(t.id)">
            <span class="material-symbols-outlined template-icon">{{ t.icon || 'edit_note' }}</span>
            <div class="template-info">
              <span class="template-title">{{ t.title }}</span>
              <span class="template-category">{{ t.category }}</span>
            </div>
            <span v-if="t.isBuiltIn" class="built-in-badge">BUILT-IN</span>
            <span class="material-symbols-outlined expand-icon">
              {{ expandedTemplateId === t.id ? 'expand_less' : 'expand_more' }}
            </span>
          </div>

          <!-- Expanded Content -->
          <div v-if="expandedTemplateId === t.id" class="template-body">
            <pre class="template-content">{{ t.content }}</pre>
            <div class="template-actions">
              <button class="btn-action" title="Copy" @click.stop="copyToClipboard(t.content)">
                <span class="material-symbols-outlined">content_copy</span>
                Copy
              </button>
              <button class="btn-action" title="用作系统提示词" @click.stop="emit('applyAsSystem', t.content)">
                <span class="material-symbols-outlined">psychology</span>
                用作系统提示词
              </button>
              <button v-if="!t.isBuiltIn" class="btn-action" title="Edit" @click.stop="openEdit(t)">
                <span class="material-symbols-outlined">edit</span>
                Edit
              </button>
              <button v-if="!t.isBuiltIn" class="btn-action danger" title="Delete" @click.stop="handleDelete(t)">
                <span class="material-symbols-outlined">delete</span>
              </button>
            </div>
          </div>
        </div>
      </div>

      <!-- Empty State -->
      <div v-else class="empty-state">
        <div class="empty-icon">
          <span class="material-symbols-outlined">search_off</span>
        </div>
        <h3>No templates found</h3>
        <p v-if="search">Try adjusting your search query</p>
        <p v-else>Create your first template to get started</p>
      </div>
    </div>

    <!-- Editor Modal -->
    <teleport to="body">
      <div v-if="showEditor" class="modal-overlay" @click.self="showEditor = false">
        <div class="modal-content">
          <div class="modal-header">
            <h3>{{ editingTemplate ? 'Edit Template' : 'New Template' }}</h3>
            <button class="btn-close" @click="showEditor = false">
              <span class="material-symbols-outlined">close</span>
            </button>
          </div>
          <div class="modal-body">
            <div class="field">
              <label>TITLE</label>
              <input v-model="editorTitle" type="text" placeholder="Template title" class="input" />
            </div>
            <div class="field">
              <label>CATEGORY</label>
              <input v-model="editorCategory" type="text" placeholder="Category" class="input" />
            </div>
            <div class="field">
              <label>CONTENT</label>
              <textarea v-model="editorContent" rows="6" placeholder="Prompt content..." class="input textarea"></textarea>
            </div>
          </div>
          <div class="modal-footer">
            <button class="btn-ghost" @click="showEditor = false">Cancel</button>
            <button class="btn-cyber" :disabled="!editorTitle.trim() || !editorContent.trim()" @click="saveTemplate">
              <span class="material-symbols-outlined">check</span>
              Save
            </button>
          </div>
        </div>
      </div>
    </teleport>
  </div>
</template>

<style scoped>
.prompt-library {
  display: flex;
  flex-direction: column;
  gap: 16px;
  height: 100%;
}

/* Header */
.library-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 12px;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.icon-glow {
  font-size: 28px;
  color: var(--c-primary);
  text-shadow: 0 0 8px var(--c-primary);
}

.header-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.header-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--c-text);
}

.header-desc {
  font-size: 11px;
  color: var(--c-text-muted);
}

.stat-badge {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 12px;
  background: var(--c-primary-dim);
  border: 1px solid var(--c-primary);
  border-radius: 16px;
  font-size: 13px;
  font-weight: 600;
  color: var(--c-primary);
}

.stat-badge .material-symbols-outlined {
  font-size: 16px;
}

/* Toolbar */
.toolbar {
  display: flex;
  gap: 12px;
  align-items: center;
}

.search-box {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 8px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  padding: 8px 14px;
  border-radius: 10px;
  transition: border-color 0.2s;
}

.search-box:focus-within {
  border-color: var(--c-primary);
}

.search-box .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-text-muted);
}

.search-input {
  flex: 1;
  background: transparent;
  border: none;
  color: var(--c-text);
  font-size: 13px;
  outline: none;
}

.btn-create {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  background: var(--c-primary-dim);
  border: 1px solid var(--c-primary);
  border-radius: 10px;
  color: var(--c-primary);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
}

.btn-create:hover {
  background: var(--c-primary);
  color: var(--bg-main);
}

.btn-create .material-symbols-outlined {
  font-size: 16px;
}

/* Category Bar */
.category-bar {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.cat-chip {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 14px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 20px;
  color: var(--c-text-muted);
  font-size: 12px;
  cursor: pointer;
  transition: all 0.2s;
}

.cat-chip .material-symbols-outlined {
  font-size: 14px;
}

.cat-chip:hover {
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.cat-chip.active {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
  color: var(--c-primary);
}

/* Templates Container */
.templates-container {
  flex: 1;
  overflow-y: auto;
}

.templates-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.template-item {
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 10px;
  transition: all 0.2s;
  overflow: hidden;
}

.template-item:hover {
  border-color: var(--c-primary);
}

.template-item.expanded {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.template-header {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  cursor: pointer;
}

.template-icon {
  font-size: 20px;
  color: var(--c-primary);
}

.template-info {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.template-title {
  font-size: 13px;
  font-weight: 500;
  color: var(--c-text);
}

.template-category {
  font-size: 10px;
  color: var(--c-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.built-in-badge {
  font-size: 9px;
  padding: 2px 8px;
  border-radius: 4px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  letter-spacing: 0.05em;
}

.expand-icon {
  font-size: 20px;
  color: var(--c-text-muted);
  transition: transform 0.2s;
}

/* Template Body */
.template-body {
  padding: 0 14px 14px;
  border-top: 1px solid var(--c-border);
}

.template-content {
  margin: 12px 0;
  padding: 12px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  font-family: 'JetBrains Mono', monospace;
  font-size: 12px;
  color: var(--c-text);
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}

.template-actions {
  display: flex;
  gap: 8px;
}

.btn-action {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 5px 10px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  font-size: 11px;
  cursor: pointer;
  transition: all 0.2s;
}

.btn-action:hover {
  border-color: var(--c-primary);
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.btn-action.danger:hover {
  border-color: var(--c-alert);
  color: var(--c-alert);
  background: rgba(255, 77, 77, 0.1);
}

.btn-action .material-symbols-outlined {
  font-size: 14px;
}

/* Empty State */
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 48px 24px;
  text-align: center;
}

.empty-icon {
  width: 64px;
  height: 64px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, var(--c-primary-dim), transparent);
  border: 1px solid var(--c-border);
  border-radius: 16px;
  margin-bottom: 16px;
}

.empty-icon .material-symbols-outlined {
  font-size: 32px;
  color: var(--c-primary);
  opacity: 0.6;
}

.empty-state h3 {
  font-size: 16px;
  color: var(--c-text);
  margin: 0 0 8px;
}

.empty-state p {
  font-size: 12px;
  color: var(--c-text-muted);
  margin: 0;
}

/* Modal */
.modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.7);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
  backdrop-filter: blur(4px);
}

.modal-content {
  background: var(--bg-main, #0d1117);
  border: 1px solid var(--c-border);
  border-radius: 16px;
  width: 520px;
  max-width: 90vw;
  max-height: 80vh;
  display: flex;
  flex-direction: column;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.5);
}

.modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 20px;
  border-bottom: 1px solid var(--c-border);
}

.modal-header h3 {
  font-size: 16px;
  color: var(--c-text);
  margin: 0;
}

.btn-close {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  background: transparent;
  border: none;
  border-radius: 8px;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s;
}

.btn-close:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.modal-body {
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  overflow-y: auto;
}

.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding: 14px 20px;
  border-top: 1px solid var(--c-border);
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.field label {
  font-size: 10px;
  color: var(--c-text-muted);
  letter-spacing: 0.08em;
}

.input {
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  padding: 10px 14px;
  color: var(--c-text);
  font-size: 13px;
  outline: none;
  transition: border-color 0.2s;
}

.input:focus {
  border-color: var(--c-primary);
}

.textarea {
  resize: vertical;
  font-family: 'JetBrains Mono', monospace;
  font-size: 12px;
  line-height: 1.6;
  min-height: 120px;
}

.btn-ghost {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 8px;
  color: var(--c-text-muted);
  font-size: 12px;
  cursor: pointer;
  transition: all 0.2s;
}

.btn-ghost:hover {
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.btn-cyber {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 18px;
  background: var(--c-primary-dim);
  border: 1px solid var(--c-primary);
  border-radius: 8px;
  color: var(--c-primary);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
}

.btn-cyber:hover {
  background: var(--c-primary);
  color: var(--bg-main);
}

.btn-cyber:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.btn-cyber .material-symbols-outlined {
  font-size: 16px;
}
</style>
