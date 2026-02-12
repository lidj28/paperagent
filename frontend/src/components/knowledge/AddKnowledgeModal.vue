<script setup lang="ts">
/**
 * Add Knowledge Base Modal
 * 创建知识库弹窗 - 含高级分块设置
 */
import { ref, watch } from 'vue'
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

// Advanced settings
const chunkSize = ref(DEFAULT_KNOWLEDGE_CONFIG.chunkSize)
const chunkOverlap = ref(DEFAULT_KNOWLEDGE_CONFIG.chunkOverlap)
const topK = ref(DEFAULT_KNOWLEDGE_CONFIG.topK)
const threshold = ref(DEFAULT_KNOWLEDGE_CONFIG.threshold)

// Reset form when modal opens
watch(() => props.visible, (visible) => {
  if (visible) {
    name.value = ''
    description.value = ''
    nameError.value = ''
    showAdvanced.value = false
    chunkSize.value = DEFAULT_KNOWLEDGE_CONFIG.chunkSize
    chunkOverlap.value = DEFAULT_KNOWLEDGE_CONFIG.chunkOverlap
    topK.value = DEFAULT_KNOWLEDGE_CONFIG.topK
    threshold.value = DEFAULT_KNOWLEDGE_CONFIG.threshold
  }
})

function handleSubmit() {
  nameError.value = ''
  if (!name.value.trim()) {
    nameError.value = '请输入知识库名称'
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
    <div v-if="visible" class="modal-overlay" @click.self="emit('close')" @keydown="handleKeyDown">
      <div class="modal-content">
        <div class="modal-header">
          <h3>
            <span class="material-symbols-outlined">add_circle</span>
            新建知识库
          </h3>
          <button class="close-btn" @click="emit('close')">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>

        <div class="modal-body">
          <!-- Name -->
          <div class="form-group">
            <label for="kb-name">名称 <span class="required">*</span></label>
            <input
              id="kb-name"
              v-model="name"
              type="text"
              placeholder="输入知识库名称"
              :class="{ error: nameError }"
              autofocus
            />
            <span v-if="nameError" class="error-text">{{ nameError }}</span>
            <span v-else-if="serverError" class="error-text">{{ serverError }}</span>
          </div>

          <!-- Description -->
          <div class="form-group">
            <label for="kb-desc">描述</label>
            <textarea
              id="kb-desc"
              v-model="description"
              placeholder="描述这个知识库的用途（可选）"
              rows="3"
            />
          </div>

          <!-- Advanced Settings Toggle -->
          <button class="advanced-toggle" @click="showAdvanced = !showAdvanced">
            <span class="material-symbols-outlined" :class="{ rotated: showAdvanced }">expand_more</span>
            高级设置
          </button>

          <!-- Advanced Settings -->
          <div v-if="showAdvanced" class="advanced-settings">
            <div class="setting-row">
              <label>分块大小</label>
              <div class="slider-group">
                <input
                  v-model.number="chunkSize"
                  type="range"
                  min="100"
                  max="4000"
                  step="100"
                  class="slider"
                />
                <input
                  v-model.number="chunkSize"
                  type="number"
                  min="100"
                  max="4000"
                  step="100"
                  class="number-input"
                />
              </div>
              <span class="setting-hint">每个文本块的字符数</span>
            </div>

            <div class="setting-row">
              <label>重叠大小</label>
              <div class="slider-group">
                <input
                  v-model.number="chunkOverlap"
                  type="range"
                  min="0"
                  max="500"
                  step="10"
                  class="slider"
                />
                <input
                  v-model.number="chunkOverlap"
                  type="number"
                  min="0"
                  max="500"
                  step="10"
                  class="number-input"
                />
              </div>
              <span class="setting-hint">相邻块之间重叠的字符数</span>
            </div>

            <div class="setting-row">
              <label>Top K</label>
              <div class="slider-group">
                <input
                  v-model.number="topK"
                  type="range"
                  min="1"
                  max="20"
                  step="1"
                  class="slider"
                />
                <input
                  v-model.number="topK"
                  type="number"
                  min="1"
                  max="20"
                  class="number-input"
                />
              </div>
              <span class="setting-hint">检索时返回的最大结果数</span>
            </div>

            <div class="setting-row">
              <label>相似度阈值</label>
              <div class="slider-group">
                <input
                  v-model.number="threshold"
                  type="range"
                  min="0"
                  max="1"
                  step="0.05"
                  class="slider"
                />
                <input
                  v-model.number="threshold"
                  type="number"
                  min="0"
                  max="1"
                  step="0.05"
                  class="number-input"
                />
              </div>
              <span class="setting-hint">最低相似度分数 (0-1)</span>
            </div>
          </div>
        </div>

        <div class="modal-footer">
          <button class="cancel-btn" @click="emit('close')">取消</button>
          <button class="create-btn" @click="handleSubmit">
            <span class="material-symbols-outlined">add</span>
            创建
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.modal-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.7);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 9999;
}

:global([data-theme="light"]) .modal-overlay {
  background: transparent;
}

.modal-content {
  width: 90%;
  max-width: 520px;
  max-height: 85vh;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  overflow: hidden;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.4);
  display: flex;
  flex-direction: column;
}

:global([data-theme="light"]) .modal-content {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.15), 0 2px 10px rgba(0, 0, 0, 0.1);
}

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 20px;
  border-bottom: 1px solid var(--c-border);
}

.modal-header h3 {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 1.1rem;
  font-weight: 600;
  margin: 0;
  color: var(--c-text-main);
}

.modal-header h3 .material-symbols-outlined {
  font-size: 24px;
  color: var(--c-primary);
}

.close-btn {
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
  transition: all 0.2s ease;
}

.close-btn:hover {
  background: rgba(255, 62, 62, 0.1);
  color: var(--c-alert);
}

.close-btn .material-symbols-outlined { font-size: 20px; }

.modal-body {
  padding: 20px;
  overflow-y: auto;
  flex: 1;
}

.form-group { margin-bottom: 20px; }
.form-group:last-child { margin-bottom: 0; }

.form-group label {
  display: block;
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-text-main);
  margin-bottom: 8px;
}

.required { color: var(--c-alert); }

.form-group input,
.form-group textarea {
  width: 100%;
  padding: 12px 14px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  color: var(--c-text-main);
  font-size: 0.9rem;
  font-family: inherit;
  transition: border-color 0.2s ease;
}

.form-group input:focus,
.form-group textarea:focus {
  outline: none;
  border-color: var(--c-primary);
}

.form-group input.error { border-color: var(--c-alert); }
.form-group textarea { resize: none; }

.error-text {
  display: block;
  font-size: 0.75rem;
  color: var(--c-alert);
  margin-top: 6px;
}

/* Advanced Toggle */
.advanced-toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 0;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  font-size: 0.85rem;
  cursor: pointer;
  transition: color 0.2s;
  margin-top: 4px;
}

.advanced-toggle:hover { color: var(--c-primary); }

.advanced-toggle .material-symbols-outlined {
  font-size: 20px;
  transition: transform 0.2s;
}

.advanced-toggle .material-symbols-outlined.rotated {
  transform: rotate(180deg);
}

/* Advanced Settings */
.advanced-settings {
  margin-top: 16px;
  padding: 16px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
}

.setting-row {
  margin-bottom: 20px;
}

.setting-row:last-child { margin-bottom: 0; }

.setting-row label {
  display: block;
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-text-main);
  margin-bottom: 8px;
}

.slider-group {
  display: flex;
  align-items: center;
  gap: 12px;
}

.slider {
  flex: 1;
  height: 4px;
  -webkit-appearance: none;
  appearance: none;
  background: var(--c-border);
  border-radius: 2px;
  outline: none;
}

.slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  width: 16px;
  height: 16px;
  background: var(--c-primary);
  border-radius: 50%;
  cursor: pointer;
}

.number-input {
  width: 80px;
  padding: 6px 10px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-main);
  font-size: 0.85rem;
  text-align: center;
}

.setting-hint {
  display: block;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  margin-top: 6px;
}

/* Footer */
.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  padding: 16px 20px;
  border-top: 1px solid var(--c-border);
  background: var(--bg-main);
}

.cancel-btn, .create-btn {
  padding: 10px 20px;
  border-radius: 8px;
  font-size: 0.9rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s ease;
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
  gap: 8px;
  background: var(--c-primary);
  border: none;
  color: var(--bg-main);
}

.create-btn:hover {
  transform: translateY(-1px);
  box-shadow: 0 4px 12px rgba(0, 242, 255, 0.3);
}

.create-btn .material-symbols-outlined { font-size: 18px; }
</style>
