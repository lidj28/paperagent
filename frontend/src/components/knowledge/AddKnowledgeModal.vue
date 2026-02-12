<script setup lang="ts">
/**
 * Add Knowledge Base Modal
 * Professional modal with preset templates and validation
 */
import { ref, watch, computed } from 'vue'
import { DEFAULT_KNOWLEDGE_CONFIG } from '@/types/knowledge'

const props = defineProps<{
  visible: boolean
  serverError?: string
}>()

const emit = defineEmits<{
  close: []
  create: [data: {
    name: string
    description?: string
    chunkSize?: number
    chunkOverlap?: number
    topK?: number
    threshold?: number
  }]
}>()

const name = ref('')
const description = ref('')
const nameError = ref('')
const showAdvanced = ref(false)
const selectedTemplate = ref<string | null>(null)

// Advanced settings
const chunkSize = ref(DEFAULT_KNOWLEDGE_CONFIG.chunkSize)
const chunkOverlap = ref(DEFAULT_KNOWLEDGE_CONFIG.chunkOverlap)
const topK = ref(DEFAULT_KNOWLEDGE_CONFIG.topK)
const threshold = ref(DEFAULT_KNOWLEDGE_CONFIG.threshold)

// Templates
const templates = [
  {
    id: 'general',
    name: '通用',
    icon: 'auto_stories',
    desc: '适用于大多数文档类型',
    chunkSize: 1000,
    chunkOverlap: 200,
    topK: 5,
    threshold: 0.5,
  },
  {
    id: 'academic',
    name: '学术论文',
    icon: 'school',
    desc: '较大分块，保留论文段落完整性',
    chunkSize: 2000,
    chunkOverlap: 400,
    topK: 3,
    threshold: 0.6,
  },
  {
    id: 'code',
    name: '技术文档',
    icon: 'terminal',
    desc: '适合代码和 API 文档',
    chunkSize: 800,
    chunkOverlap: 100,
    topK: 8,
    threshold: 0.4,
  },
  {
    id: 'qa',
    name: 'FAQ / 问答',
    icon: 'quiz',
    desc: '小分块，精准匹配问答对',
    chunkSize: 500,
    chunkOverlap: 50,
    topK: 5,
    threshold: 0.7,
  },
]

const canSubmit = computed(() => name.value.trim().length > 0)

// Reset form when modal opens
watch(() => props.visible, (visible) => {
  if (visible) {
    name.value = ''
    description.value = ''
    nameError.value = ''
    showAdvanced.value = false
    selectedTemplate.value = null
    chunkSize.value = DEFAULT_KNOWLEDGE_CONFIG.chunkSize
    chunkOverlap.value = DEFAULT_KNOWLEDGE_CONFIG.chunkOverlap
    topK.value = DEFAULT_KNOWLEDGE_CONFIG.topK
    threshold.value = DEFAULT_KNOWLEDGE_CONFIG.threshold
  }
})

function selectTemplate(tpl: typeof templates[0]) {
  selectedTemplate.value = tpl.id
  chunkSize.value = tpl.chunkSize
  chunkOverlap.value = tpl.chunkOverlap
  topK.value = tpl.topK
  threshold.value = tpl.threshold
}

function handleSubmit() {
  nameError.value = ''
  if (!name.value.trim()) {
    nameError.value = '请输入知识库名称'
    return
  }
  if (name.value.trim().length > 50) {
    nameError.value = '名称不能超过 50 个字符'
    return
  }

  emit('create', {
    name: name.value.trim(),
    description: description.value.trim() || undefined,
    chunkSize: chunkSize.value,
    chunkOverlap: chunkOverlap.value,
    topK: topK.value,
    threshold: threshold.value,
  })
}

function handleKeyDown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    emit('close')
  } else if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    handleSubmit()
  }
}
</script>

<template>
  <Teleport to="body">
    <Transition name="modal">
      <div v-if="visible" class="modal-overlay" @click.self="emit('close')" @keydown="handleKeyDown">
        <div class="modal-content">
          <div class="modal-header">
            <div class="modal-title">
              <span class="material-symbols-outlined title-icon">add_circle</span>
              <h3>新建知识库</h3>
            </div>
            <button class="close-btn" @click="emit('close')">
              <span class="material-symbols-outlined">close</span>
            </button>
          </div>

          <div class="modal-body">
            <!-- Name -->
            <div class="form-group">
              <label for="kb-name">
                名称
                <span class="required">*</span>
              </label>
              <input
                id="kb-name"
                v-model="name"
                type="text"
                placeholder="例如：项目文档库"
                :class="{ error: nameError || serverError }"
                autofocus
                maxlength="50"
              />
              <div class="input-footer">
                <span v-if="nameError" class="error-text">{{ nameError }}</span>
                <span v-else-if="serverError" class="error-text">{{ serverError }}</span>
                <span v-else class="char-count">{{ name.length }}/50</span>
              </div>
            </div>

            <!-- Description -->
            <div class="form-group">
              <label for="kb-desc">描述</label>
              <textarea
                id="kb-desc"
                v-model="description"
                placeholder="描述这个知识库的用途（可选）"
                rows="2"
              />
            </div>

            <!-- Preset Templates -->
            <div class="form-group">
              <label>预设模板</label>
              <div class="templates-grid">
                <div
                  v-for="tpl in templates"
                  :key="tpl.id"
                  class="template-card"
                  :class="{ selected: selectedTemplate === tpl.id }"
                  @click="selectTemplate(tpl)"
                >
                  <span class="material-symbols-outlined tpl-icon">{{ tpl.icon }}</span>
                  <div class="tpl-info">
                    <span class="tpl-name">{{ tpl.name }}</span>
                    <span class="tpl-desc">{{ tpl.desc }}</span>
                  </div>
                  <span v-if="selectedTemplate === tpl.id" class="material-symbols-outlined check-icon">check_circle</span>
                </div>
              </div>
            </div>

            <!-- Advanced Settings Toggle -->
            <button class="advanced-toggle" @click="showAdvanced = !showAdvanced">
              <span class="material-symbols-outlined" :class="{ rotated: showAdvanced }">expand_more</span>
              高级设置
            </button>

            <!-- Advanced Settings -->
            <Transition name="expand">
              <div v-if="showAdvanced" class="advanced-settings">
                <div class="setting-row">
                  <div class="setting-head">
                    <label>分块大小</label>
                    <span class="setting-val">{{ chunkSize }}</span>
                  </div>
                  <input
                    v-model.number="chunkSize"
                    type="range"
                    min="100"
                    max="4000"
                    step="100"
                    class="slider"
                  />
                  <span class="setting-hint">每个文本块的字符数</span>
                </div>

                <div class="setting-row">
                  <div class="setting-head">
                    <label>重叠大小</label>
                    <span class="setting-val">{{ chunkOverlap }}</span>
                  </div>
                  <input
                    v-model.number="chunkOverlap"
                    type="range"
                    min="0"
                    max="500"
                    step="10"
                    class="slider"
                  />
                  <span class="setting-hint">相邻块之间重叠的字符数</span>
                </div>

                <div class="setting-row">
                  <div class="setting-head">
                    <label>Top K</label>
                    <span class="setting-val">{{ topK }}</span>
                  </div>
                  <input
                    v-model.number="topK"
                    type="range"
                    min="1"
                    max="20"
                    step="1"
                    class="slider"
                  />
                  <span class="setting-hint">检索时返回的最大结果数</span>
                </div>

                <div class="setting-row">
                  <div class="setting-head">
                    <label>相似度阈值</label>
                    <span class="setting-val">{{ threshold }}</span>
                  </div>
                  <input
                    v-model.number="threshold"
                    type="range"
                    min="0"
                    max="1"
                    step="0.05"
                    class="slider"
                  />
                  <span class="setting-hint">最低相似度分数 (0-1)</span>
                </div>
              </div>
            </Transition>
          </div>

          <div class="modal-footer">
            <button class="cancel-btn" @click="emit('close')">取消</button>
            <button class="create-btn" @click="handleSubmit" :disabled="!canSubmit">
              <span class="material-symbols-outlined">add</span>
              创建
            </button>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
/* Modal transition */
.modal-enter-active,
.modal-leave-active {
  transition: opacity 0.2s ease;
}
.modal-enter-active .modal-content,
.modal-leave-active .modal-content {
  transition: transform 0.2s ease, opacity 0.2s ease;
}
.modal-enter-from,
.modal-leave-to {
  opacity: 0;
}
.modal-enter-from .modal-content {
  transform: scale(0.95) translateY(10px);
  opacity: 0;
}
.modal-leave-to .modal-content {
  transform: scale(0.95);
  opacity: 0;
}

.modal-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.6);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 9999;
  backdrop-filter: blur(4px);
}

:global([data-theme="light"]) .modal-overlay {
  background: rgba(0, 0, 0, 0.3);
}

.modal-content {
  width: 90%;
  max-width: 520px;
  max-height: 85vh;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 16px;
  overflow: hidden;
  box-shadow: 0 24px 48px rgba(0, 0, 0, 0.3);
  display: flex;
  flex-direction: column;
}

:global([data-theme="light"]) .modal-content {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  box-shadow: 0 16px 48px rgba(0, 0, 0, 0.12);
}

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 18px 22px;
  border-bottom: 1px solid var(--c-border);
}

.modal-title {
  display: flex;
  align-items: center;
  gap: 10px;
}

.title-icon {
  font-size: 24px;
  color: var(--c-primary);
}

.modal-header h3 {
  font-size: 1.1rem;
  font-weight: 600;
  margin: 0;
  color: var(--c-text-main);
}

.close-btn {
  width: 30px;
  height: 30px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 6px;
  transition: all 0.15s;
}

.close-btn:hover {
  background: rgba(255, 62, 62, 0.1);
  color: var(--c-alert);
}

.close-btn .material-symbols-outlined { font-size: 20px; }

.modal-body {
  padding: 22px;
  overflow-y: auto;
  flex: 1;
}

.form-group { margin-bottom: 18px; }

.form-group label {
  display: block;
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-text-main);
  margin-bottom: 8px;
}

.required { color: var(--c-alert); margin-left: 2px; }

.form-group input,
.form-group textarea {
  width: 100%;
  padding: 10px 14px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  color: var(--c-text-main);
  font-size: 0.9rem;
  font-family: inherit;
  transition: border-color 0.15s;
  outline: none;
}

.form-group input:focus,
.form-group textarea:focus {
  border-color: var(--c-primary);
}

.form-group input.error { border-color: var(--c-alert); }
.form-group textarea { resize: none; }

.input-footer {
  display: flex;
  justify-content: space-between;
  margin-top: 6px;
  min-height: 18px;
}

.error-text {
  font-size: 0.75rem;
  color: var(--c-alert);
}

.char-count {
  font-size: 0.72rem;
  color: var(--c-text-muted);
  margin-left: auto;
}

/* Templates */
.templates-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.template-card {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 12px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 10px;
  cursor: pointer;
  transition: all 0.15s;
  position: relative;
}

.template-card:hover {
  border-color: var(--c-primary);
}

.template-card.selected {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.tpl-icon {
  font-size: 22px;
  color: var(--c-primary);
  margin-top: 1px;
}

.tpl-info {
  flex: 1;
  min-width: 0;
}

.tpl-name {
  display: block;
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-text-main);
  line-height: 1.3;
}

.tpl-desc {
  display: block;
  font-size: 0.72rem;
  color: var(--c-text-muted);
  margin-top: 2px;
  line-height: 1.3;
}

.check-icon {
  font-size: 18px;
  color: var(--c-primary);
  position: absolute;
  top: 8px;
  right: 8px;
}

/* Advanced Toggle */
.advanced-toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 0;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  font-size: 0.83rem;
  cursor: pointer;
  transition: color 0.15s;
}

.advanced-toggle:hover { color: var(--c-primary); }

.advanced-toggle .material-symbols-outlined {
  font-size: 20px;
  transition: transform 0.2s;
}

.advanced-toggle .material-symbols-outlined.rotated {
  transform: rotate(180deg);
}

/* Expand transition */
.expand-enter-active,
.expand-leave-active {
  transition: all 0.2s ease;
  overflow: hidden;
}
.expand-enter-from,
.expand-leave-to {
  opacity: 0;
  max-height: 0;
}

/* Advanced Settings */
.advanced-settings {
  margin-top: 12px;
  padding: 16px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 10px;
}

.setting-row {
  margin-bottom: 16px;
}

.setting-row:last-child { margin-bottom: 0; }

.setting-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}

.setting-head label {
  font-size: 0.83rem;
  font-weight: 500;
  color: var(--c-text-main);
}

.setting-val {
  font-size: 0.83rem;
  font-weight: 600;
  color: var(--c-primary);
  font-variant-numeric: tabular-nums;
}

.slider {
  width: 100%;
  height: 4px;
  -webkit-appearance: none;
  appearance: none;
  background: var(--c-border);
  border-radius: 2px;
  outline: none;
}

.slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  width: 14px;
  height: 14px;
  background: var(--c-primary);
  border-radius: 50%;
  cursor: pointer;
  transition: transform 0.15s;
}

.slider::-webkit-slider-thumb:hover {
  transform: scale(1.2);
}

.setting-hint {
  display: block;
  font-size: 0.72rem;
  color: var(--c-text-muted);
  margin-top: 6px;
}

/* Footer */
.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding: 16px 22px;
  border-top: 1px solid var(--c-border);
}

.cancel-btn, .create-btn {
  padding: 9px 20px;
  border-radius: 8px;
  font-size: 0.88rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s;
}

.cancel-btn {
  background: transparent;
  border: 1px solid var(--c-border);
  color: var(--c-text-muted);
}

.cancel-btn:hover {
  border-color: var(--c-text-muted);
  color: var(--c-text-main);
}

.create-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  background: var(--c-primary);
  border: none;
  color: var(--bg-main);
}

.create-btn:hover:not(:disabled) {
  opacity: 0.9;
  box-shadow: 0 2px 8px rgba(0, 242, 255, 0.25);
}

.create-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.create-btn .material-symbols-outlined { font-size: 18px; }
</style>
