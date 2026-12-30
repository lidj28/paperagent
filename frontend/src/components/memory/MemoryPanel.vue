<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { useToast } from '@/composables/useToast'
import type { MemoryFact, MemoryCategory } from '@/types/assistant'
import { useMemoryStore } from '@/stores/memory'

const props = defineProps<{
  assistantId?: string
}>()

const store = useMemoryStore()
const toast = useToast()

const showAddForm = ref(false)
const newContent = ref('')
const newCategory = ref<MemoryCategory>('response_style')

// === 记忆分类定义 ===
// 对齐后端 user_memory.py MEMORY_CATEGORIES

const categoryLabels: Record<string, string> = {
  // 回复偏好
  response_style: '回复风格',
  output_format: '输出格式',
  language: '语言偏好',
  communication: '沟通方式',
  // 用户背景
  expertise: '专业领域',
  tools: '工具环境',
  context: '用户上下文',
  workflow: '工作习惯',
  // 行为指令
  do: '要求做',
  avoid: '要求避免',
  // Legacy
  preference: 'Preference',
  fact: 'Fact',
  instruction: 'Instruction',
  style: 'Style',
}

const categoryIcons: Record<string, string> = {
  // 回复偏好
  response_style: 'format_align_left',
  output_format: 'view_list',
  language: 'translate',
  communication: 'chat',
  // 用户背景
  expertise: 'school',
  tools: 'build',
  context: 'work',
  workflow: 'route',
  // 行为指令
  do: 'check_circle',
  avoid: 'block',
  // Legacy
  preference: 'favorite',
  fact: 'info',
  instruction: 'rule',
  style: 'palette',
}

// Category groups for organized display
const categoryGroups = [
  {
    label: '回复偏好',
    categories: ['response_style', 'output_format', 'language', 'communication'],
  },
  {
    label: '用户背景',
    categories: ['expertise', 'tools', 'context', 'workflow'],
  },
  {
    label: '行为指令',
    categories: ['do', 'avoid'],
  },
]

// Example facts for demonstration
const exampleFacts = [
  { category: 'response_style', content: '偏好简洁直接的回答，先给结论再解释' },
  { category: 'output_format', content: '代码要使用代码块，并添加注释' },
  { category: 'language', content: '使用中文交流，技术术语可以用英文' },
  { category: 'expertise', content: 'Python 后端开发者，熟悉 FastAPI 和 Vue' },
  { category: 'tools', content: '使用 VS Code 在 Windows 环境开发' },
  { category: 'context', content: '正在开发 PaperAgent 项目' },
  { category: 'do', content: '检查代码中的潜在错误和安全问题' },
  { category: 'avoid', content: '不要过度解释基础概念' },
]

const groupedFacts = computed(() => store.factsByCategory)

async function handleAdd() {
  if (!newContent.value.trim()) return
  const added = await store.addFact({
    content: newContent.value.trim(),
    category: newCategory.value,
    assistantId: props.assistantId,
  })
  if (!added) return toast.error('保存记忆失败，输入内容已保留')
  newContent.value = ''
  showAddForm.value = false
}

async function handleAddExample(example: { category: string; content: string }) {
  const added = await store.addFact({
    content: example.content,
    category: example.category as MemoryCategory,
    assistantId: props.assistantId,
  })
  if (!added) toast.error('保存记忆失败')
}

async function handleDelete(fact: MemoryFact) {
  if (confirm('确定删除这条记忆吗？')) {
    if (!await store.deleteFact(fact.id)) toast.error('删除记忆失败')
  }
}

async function handleClearAll() {
  const scope = props.assistantId ? '当前助手的专属记忆' : '全局记忆'
  if (confirm(`确定清空${scope}吗？此操作无法撤销。`)) {
    if (!await store.clearFacts(props.assistantId)) toast.error('清空记忆失败')
  }
}

watch(() => props.assistantId, async id => {
  if (!await store.loadFacts(id)) toast.error('加载记忆失败，请重试')
}, { immediate: true })
</script>

<template>
  <div class="memory-panel">
    <!-- Header -->
    <div class="panel-header">
      <div class="header-info">
        <span class="material-symbols-outlined icon-glow">psychology</span>
        <div class="header-text">
          <span class="header-title">{{ assistantId ? '助手专属记忆' : '全局记忆' }}</span>
          <span class="header-desc">{{ assistantId ? '仅当前助手使用。也会读取全局记忆。' : '仅启用记忆的助手会在对话时读取。不会清除助手专属记忆。' }}</span>
        </div>
      </div>
      <div class="header-stats">
        <span class="stat-badge">
          <span class="material-symbols-outlined">memory</span>
          {{ store.factCount }}
        </span>
      </div>
    </div>

    <!-- Actions Bar -->
    <div class="actions-bar">
      <button class="btn-action" @click="showAddForm = !showAddForm">
        <span class="material-symbols-outlined">add</span>
        添加记忆
      </button>
      <button v-if="store.factCount > 0" class="btn-action danger" @click="handleClearAll">
        <span class="material-symbols-outlined">delete_sweep</span>
        {{ assistantId ? '清空专属记忆' : '清空全局记忆' }}
      </button>
    </div>

    <!-- Add Form -->
    <div v-if="showAddForm" class="add-form">
      <div class="form-row">
        <select v-model="newCategory" class="category-select">
          <optgroup v-for="group in categoryGroups" :key="group.label" :label="group.label">
            <option v-for="cat in group.categories" :key="cat" :value="cat">
              {{ categoryLabels[cat] }}
            </option>
          </optgroup>
        </select>
        <input
          v-model="newContent"
          type="text"
          placeholder="Enter a fact or preference..."
          class="add-input"
          @keyup.enter="handleAdd"
        />
        <button class="btn-save" :disabled="!newContent.trim()" @click="handleAdd">
          <span class="material-symbols-outlined">check</span>
        </button>
      </div>
    </div>

    <!-- Facts List -->
    <div class="facts-container">
      <template v-if="store.factCount > 0">
        <div v-for="(facts, category) in groupedFacts" :key="category" class="fact-group">
          <div class="group-header">
            <span class="material-symbols-outlined">{{ categoryIcons[category] || 'info' }}</span>
            <span class="group-label">{{ categoryLabels[category] || category }}</span>
            <span class="group-count">{{ facts.length }}</span>
          </div>
          <div class="facts-list">
            <div v-for="fact in facts" :key="fact.id" class="fact-item">
              <span class="fact-content">{{ fact.content }}</span>
              <div class="fact-meta">
                <span class="confidence" :title="`Confidence: ${(fact.confidence * 100).toFixed(0)}%`">
                  {{ (fact.confidence * 100).toFixed(0) }}%
                </span>
                <button class="btn-delete" title="Delete" @click="handleDelete(fact)">
                  <span class="material-symbols-outlined">close</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      </template>

      <!-- Empty State with Examples -->
      <div v-else class="empty-state">
        <div class="empty-icon">
          <span class="material-symbols-outlined">psychology</span>
        </div>
        <h3>No memories yet</h3>
        <p>Memory facts are auto-extracted from conversations when Memory is enabled on an Assistant. You can also add facts manually.</p>

        <!-- Example Facts -->
        <div class="examples-section">
          <div class="examples-header">
            <span class="material-symbols-outlined">lightbulb</span>
            Quick Add Examples
          </div>
          <div class="examples-grid">
            <button
              v-for="(ex, idx) in exampleFacts" :key="idx"
              class="example-chip"
              @click="handleAddExample(ex)"
            >
              <span class="material-symbols-outlined">{{ categoryIcons[ex.category] }}</span>
              <span class="example-text">{{ ex.content }}</span>
              <span class="material-symbols-outlined add-icon">add_circle</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.memory-panel {
  display: flex;
  flex-direction: column;
  gap: 16px;
  height: 100%;
}

.panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 12px;
}

.header-info {
  display: flex;
  align-items: center;
  gap: 12px;
}

.icon-glow {
  font-size: 28px;
  color: var(--c-secondary);
  text-shadow: 0 0 8px var(--c-secondary);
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

/* Actions Bar */
.actions-bar {
  display: flex;
  gap: 8px;
}

.btn-action {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 14px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 8px;
  color: var(--c-text-muted);
  font-size: 12px;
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
  font-size: 16px;
}

/* Add Form */
.add-form {
  padding: 12px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 10px;
}

.form-row {
  display: flex;
  gap: 8px;
  align-items: center;
}

.category-select {
  width: 140px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  padding: 8px 10px;
  color: var(--c-text);
  font-size: 12px;
  cursor: pointer;
  outline: none;
}

.add-input {
  flex: 1;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  padding: 8px 12px;
  color: var(--c-text);
  font-size: 13px;
  outline: none;
}

.add-input:focus {
  border-color: var(--c-primary);
}

.btn-save {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  background: var(--c-primary-dim);
  border: 1px solid var(--c-primary);
  border-radius: 8px;
  color: var(--c-primary);
  cursor: pointer;
  transition: all 0.2s;
}

.btn-save:hover:not(:disabled) {
  background: var(--c-primary);
  color: var(--bg-main);
}

.btn-save:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

/* Facts Container */
.facts-container {
  flex: 1;
  overflow-y: auto;
}

.fact-group {
  margin-bottom: 16px;
}

.group-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 0;
  border-bottom: 1px solid var(--c-border);
  margin-bottom: 8px;
}

.group-header .material-symbols-outlined {
  font-size: 16px;
  color: var(--c-primary);
}

.group-label {
  font-size: 11px;
  color: var(--c-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.08em;
}

.group-count {
  font-size: 10px;
  padding: 1px 6px;
  background: var(--c-primary-dim);
  border-radius: 8px;
  color: var(--c-primary);
}

.facts-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.fact-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  background: var(--bg-panel);
  border: 1px solid transparent;
  border-radius: 8px;
  transition: all 0.2s;
}

.fact-item:hover {
  border-color: var(--c-border);
  background: var(--c-primary-dim);
}

.fact-content {
  flex: 1;
  font-size: 13px;
  color: var(--c-text);
  line-height: 1.4;
}

.fact-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  opacity: 0;
  transition: opacity 0.2s;
}

.fact-item:hover .fact-meta {
  opacity: 1;
}

.confidence {
  font-size: 10px;
  color: var(--c-text-muted);
  padding: 2px 6px;
  background: var(--c-primary-dim);
  border-radius: 4px;
}

.btn-delete {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  background: transparent;
  border: none;
  border-radius: 4px;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.15s;
}

.btn-delete:hover {
  background: rgba(255, 77, 77, 0.2);
  color: var(--c-alert);
}

.btn-delete .material-symbols-outlined {
  font-size: 16px;
}

/* Empty State */
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 32px 24px;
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
  max-width: 360px;
  line-height: 1.6;
  margin: 0 0 24px;
}

/* Examples Section */
.examples-section {
  width: 100%;
  text-align: left;
}

.examples-header {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: var(--c-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.08em;
  margin-bottom: 12px;
}

.examples-header .material-symbols-outlined {
  font-size: 16px;
  color: var(--c-secondary);
}

.examples-grid {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.example-chip {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 10px;
  cursor: pointer;
  transition: all 0.2s;
  text-align: left;
}

.example-chip:hover {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.example-chip .material-symbols-outlined {
  font-size: 16px;
  color: var(--c-primary);
}

.example-text {
  flex: 1;
  font-size: 12px;
  color: var(--c-text);
}

.add-icon {
  font-size: 18px !important;
  color: var(--c-text-muted) !important;
  opacity: 0;
  transition: opacity 0.2s;
}

.example-chip:hover .add-icon {
  opacity: 1;
  color: var(--c-primary) !important;
}
</style>
