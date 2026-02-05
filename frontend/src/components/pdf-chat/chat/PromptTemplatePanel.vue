<script setup lang="ts">
/**
 * PromptTemplatePanel - Browsable prompt template library
 *
 * Features:
 * - Search filtering
 * - Category grouping
 * - Click to use a template
 * - Add custom templates
 */
import { ref, computed, toRef } from 'vue'
import { usePromptTemplates, type PromptTemplate } from '@/composables/usePromptTemplates'
import { usePdfChatSystemPrompt } from '@/composables/usePdfChatSystemPrompt'

const props = defineProps<{
  sessionId?: string
}>()

const emit = defineEmits<{
  use: [prompt: string]
}>()

const { allTemplates, categories, getByCategory, search, addTemplate, removeTemplate } = usePromptTemplates()
const { systemPrompt } = usePdfChatSystemPrompt(toRef(props, 'sessionId'))

const searchQuery = ref('')
const showAddForm = ref(false)
const newTitle = ref('')
const newPrompt = ref('')
const newCategory = ref('Custom')
const newIcon = ref('edit_note')

const filteredTemplates = computed(() => {
  if (searchQuery.value.trim()) {
    return search(searchQuery.value)
  }
  return allTemplates.value
})

const groupedTemplates = computed(() => {
  if (searchQuery.value.trim()) {
    return [{ category: 'Results', templates: filteredTemplates.value }]
  }
  return categories.value.map(cat => ({
    category: cat,
    templates: getByCategory(cat),
  }))
})

function useTemplate(template: PromptTemplate) {
  emit('use', template.prompt)
}

function handleAdd() {
  if (!newTitle.value.trim() || !newPrompt.value.trim()) return
  addTemplate({
    title: newTitle.value.trim(),
    prompt: newPrompt.value.trim(),
    category: newCategory.value || 'Custom',
    icon: newIcon.value || 'edit_note',
  })
  newTitle.value = ''
  newPrompt.value = ''
  newCategory.value = 'Custom'
  newIcon.value = 'edit_note'
  showAddForm.value = false
}

function handleDelete(template: PromptTemplate) {
  if (template.isBuiltIn) return
  removeTemplate(template.id)
}

function clearSystemPrompt() {
  systemPrompt.value = ''
}
</script>

<template>
  <div class="prompt-panel">
    <!-- System Prompt -->
    <div class="system-prompt">
      <div class="system-header">
        <span class="system-title">系统提示词</span>
        <button
          class="clear-btn"
          :disabled="!props.sessionId || !systemPrompt"
          @click="clearSystemPrompt"
        >
          清空
        </button>
      </div>
      <textarea
        v-model="systemPrompt"
        class="system-textarea"
        rows="4"
        :disabled="!props.sessionId"
        placeholder="(可选) 留空使用默认提示词"
      />
      <div class="system-hint">仅对当前 PDF 会话生效</div>
    </div>

    <!-- Search -->
    <div class="panel-search">
      <span class="material-symbols-outlined">search</span>
      <input
        v-model="searchQuery"
        type="text"
        placeholder="Search templates..."
        class="search-input"
      />
      <button class="add-btn" title="Add template" @click="showAddForm = !showAddForm">
        <span class="material-symbols-outlined">{{ showAddForm ? 'close' : 'add' }}</span>
      </button>
    </div>

    <!-- Add Form -->
    <Transition name="slide">
      <div v-if="showAddForm" class="add-form">
        <input
          v-model="newTitle"
          type="text"
          placeholder="Template title"
          class="form-input"
        />
        <textarea
          v-model="newPrompt"
          placeholder="Prompt text..."
          class="form-textarea"
          rows="3"
        />
        <div class="form-row">
          <input
            v-model="newCategory"
            type="text"
            placeholder="Category"
            class="form-input small"
          />
          <button
            class="save-btn"
            :disabled="!newTitle.trim() || !newPrompt.trim()"
            @click="handleAdd"
          >
            <span class="material-symbols-outlined">check</span>
            Save
          </button>
        </div>
      </div>
    </Transition>

    <!-- Template List -->
    <div class="template-list">
      <div
        v-for="group in groupedTemplates"
        :key="group.category"
        class="template-group"
      >
        <div class="group-header">{{ group.category }}</div>
        <button
          v-for="template in group.templates"
          :key="template.id"
          class="template-item"
          @click="useTemplate(template)"
        >
          <span class="material-symbols-outlined tmpl-icon">{{ template.icon }}</span>
          <div class="tmpl-info">
            <span class="tmpl-title">{{ template.title }}</span>
            <span class="tmpl-preview">{{ template.prompt }}</span>
          </div>
          <button
            v-if="!template.isBuiltIn"
            class="tmpl-delete"
            title="Delete"
            @click.stop="handleDelete(template)"
          >
            <span class="material-symbols-outlined">delete</span>
          </button>
        </button>
      </div>

      <div v-if="filteredTemplates.length === 0" class="empty-state">
        <span class="material-symbols-outlined" style="font-size: 32px; opacity: 0.3;">search_off</span>
        <p class="text-muted">No templates found</p>
      </div>
    </div>
  </div>
</template>

<style scoped>
.prompt-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

/* System prompt */
.system-prompt {
  padding: 12px;
  border-bottom: var(--border-base);
  background: var(--bg-panel);
}

.system-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}

.system-title {
  font-size: 0.85rem;
  color: var(--c-text-main);
}

.system-textarea {
  width: 100%;
  resize: vertical;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  padding: 8px;
  color: var(--c-text-main);
  font-size: 0.85rem;
  font-family: inherit;
}

.system-textarea:disabled {
  opacity: 0.6;
}

.system-hint {
  margin-top: 6px;
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.clear-btn {
  padding: 2px 8px;
  border: 1px solid var(--c-border);
  background: transparent;
  color: var(--c-text-muted);
  border-radius: 6px;
  cursor: pointer;
  font-size: 0.75rem;
  transition: all 0.12s ease;
}

.clear-btn:hover:not(:disabled) {
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.clear-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

/* Search */
.panel-search {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-bottom: var(--border-base);
}

.panel-search .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-text-muted);
}

.search-input {
  flex: 1;
  background: transparent;
  border: none;
  outline: none;
  color: var(--c-text-main);
  font-size: 0.85rem;
  font-family: inherit;
}

.search-input::placeholder {
  color: var(--c-text-muted);
  opacity: 0.6;
}

.add-btn {
  width: 24px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.12s ease;
}

.add-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.add-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Add Form */
.add-form {
  padding: 10px 12px;
  border-bottom: var(--border-base);
  display: flex;
  flex-direction: column;
  gap: 8px;
  background: var(--bg-panel);
}

.form-input {
  padding: 6px 10px;
  background: var(--bg-main);
  border: var(--border-base);
  border-radius: 6px;
  color: var(--c-text-main);
  font-size: 0.8rem;
  font-family: inherit;
  outline: none;
}

.form-input:focus {
  border-color: var(--c-primary);
}

.form-input.small {
  flex: 1;
}

.form-textarea {
  padding: 6px 10px;
  background: var(--bg-main);
  border: var(--border-base);
  border-radius: 6px;
  color: var(--c-text-main);
  font-size: 0.8rem;
  font-family: inherit;
  outline: none;
  resize: vertical;
  min-height: 60px;
}

.form-textarea:focus {
  border-color: var(--c-primary);
}

.form-row {
  display: flex;
  gap: 8px;
  align-items: center;
}

.save-btn {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 5px 12px;
  background: var(--c-primary);
  color: var(--bg-main);
  border: none;
  border-radius: 6px;
  font-size: 0.75rem;
  font-weight: 600;
  cursor: pointer;
  transition: opacity 0.12s ease;
}

.save-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.save-btn .material-symbols-outlined {
  font-size: 14px;
}

/* Slide transition */
.slide-enter-active,
.slide-leave-active {
  transition: all 0.2s ease;
}

.slide-enter-from,
.slide-leave-to {
  opacity: 0;
  max-height: 0;
  padding-top: 0;
  padding-bottom: 0;
}

/* Template List */
.template-list {
  flex: 1;
  overflow-y: auto;
  padding: 4px 0;
}

.template-group {
  margin-bottom: 4px;
}

.group-header {
  padding: 8px 12px 4px;
  font-size: 0.7rem;
  color: var(--c-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.template-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  width: 100%;
  padding: 8px 12px;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  cursor: pointer;
  text-align: left;
  transition: background 0.12s ease;
}

.template-item:hover {
  background: var(--c-primary-dim);
}

.tmpl-icon {
  font-size: 18px;
  color: var(--c-text-muted);
  margin-top: 2px;
  flex-shrink: 0;
}

.template-item:hover .tmpl-icon {
  color: var(--c-primary);
}

.tmpl-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.tmpl-title {
  font-size: 0.8rem;
  font-weight: 500;
}

.tmpl-preview {
  font-size: 0.7rem;
  color: var(--c-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.tmpl-delete {
  width: 22px;
  height: 22px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
  opacity: 0;
  transition: all 0.12s ease;
  flex-shrink: 0;
}

.template-item:hover .tmpl-delete {
  opacity: 1;
}

.tmpl-delete:hover {
  background: rgba(255, 62, 62, 0.15);
  color: var(--c-alert);
}

.tmpl-delete .material-symbols-outlined {
  font-size: 14px;
}

/* Empty state */
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 40px 20px;
  gap: 8px;
  text-align: center;
}

.text-muted {
  color: var(--c-text-muted);
  font-size: 0.85rem;
}
</style>
