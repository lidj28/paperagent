<script setup lang="ts">
/**
 * Skill Editor Component
 * Full-featured skill creation and editing
 * 对标 Cherry-Studio 助手编辑器
 */
import { ref, computed, watch } from 'vue'
import type { Skill, SkillCategory, PromptVariable } from '@/types/skill'
import { SKILL_CATEGORIES, createSkill, extractVariables } from '@/types/skill'

const props = defineProps<{
  skill?: Skill | null
  isOpen: boolean
}>()

const emit = defineEmits<{
  close: []
  save: [skill: Skill]
}>()

// Form state
const form = ref<Partial<Skill>>({})
const activeTab = ref<'basic' | 'prompt' | 'model' | 'tools'>('basic')
const showVariableEditor = ref(false)
const editingVariable = ref<PromptVariable | null>(null)

// Reset form when modal opens
watch(() => props.isOpen, (open) => {
  if (open) {
    if (props.skill) {
      form.value = { ...props.skill }
    } else {
      form.value = createSkill({})
    }
    activeTab.value = 'basic'
  }
})

// Computed
const isEditing = computed(() => !!props.skill)
const detectedVariables = computed(() => {
  const vars = extractVariables(form.value.systemPrompt || '')
  return vars.filter(v => !form.value.promptVariables?.some(pv => pv.name === v))
})

// Handlers
function handleSave() {
  const skill = createSkill({
    ...form.value,
    updatedAt: new Date().toISOString(),
  })
  emit('save', skill)
  emit('close')
}

function addVariable(name?: string) {
  const newVar: PromptVariable = {
    name: name || '',
    label: name || '',
    type: 'text',
    required: false,
  }
  editingVariable.value = newVar
  showVariableEditor.value = true
}

function saveVariable() {
  if (!editingVariable.value) return

  const vars = form.value.promptVariables || []
  const existingIndex = vars.findIndex(v => v.name === editingVariable.value!.name)

  if (existingIndex >= 0) {
    vars[existingIndex] = editingVariable.value
  } else {
    vars.push(editingVariable.value)
  }

  form.value.promptVariables = [...vars]
  showVariableEditor.value = false
  editingVariable.value = null
}

function removeVariable(name: string) {
  form.value.promptVariables = form.value.promptVariables?.filter(v => v.name !== name)
}

function editVariable(variable: PromptVariable) {
  editingVariable.value = { ...variable }
  showVariableEditor.value = true
}

// Category icon
function getCategoryIcon(category: SkillCategory): string {
  return SKILL_CATEGORIES.find(c => c.id === category)?.icon || 'psychology'
}
</script>

<template>
  <Teleport to="body">
    <div v-if="isOpen" class="modal-overlay" @click.self="emit('close')">
      <div class="modal-content">
        <!-- Header -->
        <div class="modal-header">
          <h2>{{ isEditing ? '编辑技能' : '新建技能' }}</h2>
          <button class="close-btn" @click="emit('close')">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>

        <!-- Tabs -->
        <div class="modal-tabs">
          <button
            class="tab"
            :class="{ active: activeTab === 'basic' }"
            @click="activeTab = 'basic'"
          >
            <span class="material-symbols-outlined">info</span>
            基本信息
          </button>
          <button
            class="tab"
            :class="{ active: activeTab === 'prompt' }"
            @click="activeTab = 'prompt'"
          >
            <span class="material-symbols-outlined">edit_note</span>
            提示词
          </button>
          <button
            class="tab"
            :class="{ active: activeTab === 'model' }"
            @click="activeTab = 'model'"
          >
            <span class="material-symbols-outlined">tune</span>
            模型设置
          </button>
          <button
            class="tab"
            :class="{ active: activeTab === 'tools' }"
            @click="activeTab = 'tools'"
          >
            <span class="material-symbols-outlined">build</span>
            工具集成
          </button>
        </div>

        <!-- Body -->
        <div class="modal-body">
          <!-- Basic Info Tab -->
          <div v-if="activeTab === 'basic'" class="tab-content">
            <div class="form-group">
              <label>技能名称 <span class="required">*</span></label>
              <input
                v-model="form.name"
                type="text"
                class="form-input"
                placeholder="输入技能名称..."
              />
            </div>

            <div class="form-group">
              <label>描述</label>
              <textarea
                v-model="form.description"
                class="form-textarea"
                rows="3"
                placeholder="描述这个技能的用途..."
              />
            </div>

            <div class="form-row">
              <div class="form-group">
                <label>分类</label>
                <select v-model="form.category" class="form-select">
                  <option v-for="cat in SKILL_CATEGORIES" :key="cat.id" :value="cat.id">
                    {{ cat.name }}
                  </option>
                </select>
              </div>

              <div class="form-group">
                <label>图标</label>
                <div class="icon-selector">
                  <div class="current-icon">
                    <span class="material-symbols-outlined">
                      {{ form.avatar || getCategoryIcon(form.category as SkillCategory) }}
                    </span>
                  </div>
                  <input
                    v-model="form.avatar"
                    type="text"
                    class="form-input"
                    placeholder="Material icon name"
                  />
                </div>
              </div>
            </div>

            <div class="form-group">
              <label>标签</label>
              <input
                :value="form.tags?.join(', ')"
                type="text"
                class="form-input"
                placeholder="用逗号分隔多个标签"
                @input="form.tags = ($event.target as HTMLInputElement).value.split(',').map(t => t.trim()).filter(Boolean)"
              />
            </div>
          </div>

          <!-- Prompt Tab -->
          <div v-if="activeTab === 'prompt'" class="tab-content">
            <div class="form-group">
              <label>
                系统提示词 <span class="required">*</span>
                <span class="hint">使用 {{ '{{变量名}}' }} 插入变量</span>
              </label>
              <textarea
                v-model="form.systemPrompt"
                class="form-textarea code"
                rows="12"
                placeholder="输入系统提示词..."
              />
            </div>

            <!-- Detected Variables -->
            <div v-if="detectedVariables.length > 0" class="detected-vars">
              <span class="label">检测到的变量:</span>
              <button
                v-for="varName in detectedVariables"
                :key="varName"
                class="var-chip"
                @click="addVariable(varName)"
              >
                {{ varName }}
                <span class="material-symbols-outlined">add</span>
              </button>
            </div>

            <!-- Variables List -->
            <div class="variables-section">
              <div class="section-header">
                <h4>提示词变量</h4>
                <button class="btn-ghost small" @click="addVariable()">
                  <span class="material-symbols-outlined">add</span>
                  添加变量
                </button>
              </div>

              <div v-if="form.promptVariables?.length" class="variables-list">
                <div
                  v-for="variable in form.promptVariables"
                  :key="variable.name"
                  class="variable-item"
                >
                  <div class="var-info">
                    <span class="var-name">{{ '{{' + variable.name + '}}' }}</span>
                    <span class="var-label">{{ variable.label }}</span>
                    <span class="var-type">{{ variable.type }}</span>
                  </div>
                  <div class="var-actions">
                    <button class="icon-btn" @click="editVariable(variable)">
                      <span class="material-symbols-outlined">edit</span>
                    </button>
                    <button class="icon-btn danger" @click="removeVariable(variable.name)">
                      <span class="material-symbols-outlined">delete</span>
                    </button>
                  </div>
                </div>
              </div>
              <div v-else class="empty-vars">
                <span class="material-symbols-outlined">data_object</span>
                <span>暂无变量</span>
              </div>
            </div>
          </div>

          <!-- Model Tab -->
          <div v-if="activeTab === 'model'" class="tab-content">
            <div class="form-group">
              <label>温度 (Temperature)</label>
              <div class="slider-group">
                <input
                  v-model.number="form.temperature"
                  type="range"
                  min="0"
                  max="2"
                  step="0.1"
                  class="form-range"
                />
                <span class="range-value">{{ form.temperature ?? 1 }}</span>
              </div>
              <span class="hint">较低值更确定，较高值更随机</span>
            </div>

            <div class="form-group">
              <label>最大 Token 数</label>
              <input
                v-model.number="form.maxTokens"
                type="number"
                class="form-input"
                placeholder="默认由模型决定"
              />
            </div>

            <div class="form-group">
              <label>Top P</label>
              <div class="slider-group">
                <input
                  v-model.number="form.topP"
                  type="range"
                  min="0"
                  max="1"
                  step="0.1"
                  class="form-range"
                />
                <span class="range-value">{{ form.topP ?? 1 }}</span>
              </div>
            </div>

            <div class="form-row">
              <div class="form-group">
                <label>频率惩罚</label>
                <input
                  v-model.number="form.frequencyPenalty"
                  type="number"
                  min="-2"
                  max="2"
                  step="0.1"
                  class="form-input"
                />
              </div>
              <div class="form-group">
                <label>存在惩罚</label>
                <input
                  v-model.number="form.presencePenalty"
                  type="number"
                  min="-2"
                  max="2"
                  step="0.1"
                  class="form-input"
                />
              </div>
            </div>

            <div class="form-group">
              <label class="checkbox-label">
                <input v-model="form.streamEnabled" type="checkbox" />
                启用流式输出
              </label>
            </div>

            <div class="form-group">
              <label class="checkbox-label">
                <input v-model="form.showThinking" type="checkbox" />
                显示思考过程
              </label>
            </div>
          </div>

          <!-- Tools Tab -->
          <div v-if="activeTab === 'tools'" class="tab-content">
            <div class="form-group">
              <label class="checkbox-label">
                <input v-model="form.webSearchEnabled" type="checkbox" />
                启用网络搜索
              </label>
              <span class="hint">允许技能搜索网络获取最新信息</span>
            </div>

            <div class="form-group">
              <label class="checkbox-label">
                <input v-model="form.includeDateTime" type="checkbox" />
                包含日期时间
              </label>
              <span class="hint">在上下文中包含当前日期和时间</span>
            </div>

            <div class="form-group">
              <label class="checkbox-label">
                <input v-model="form.includeSummary" type="checkbox" />
                包含对话摘要
              </label>
              <span class="hint">在长对话中自动生成摘要</span>
            </div>

            <div class="form-group">
              <label>最大上下文消息数</label>
              <input
                v-model.number="form.maxContextMessages"
                type="number"
                min="1"
                max="100"
                class="form-input"
                placeholder="默认无限制"
              />
            </div>

            <div class="form-group">
              <label>上下文策略</label>
              <select v-model="form.contextStrategy" class="form-select">
                <option value="none">无压缩</option>
                <option value="summarize">自动摘要</option>
                <option value="sliding_window">滑动窗口</option>
              </select>
            </div>
          </div>
        </div>

        <!-- Footer -->
        <div class="modal-footer">
          <button class="btn-ghost" @click="emit('close')">取消</button>
          <button class="btn-primary" :disabled="!form.name" @click="handleSave">
            {{ isEditing ? '保存更改' : '创建技能' }}
          </button>
        </div>

        <!-- Variable Editor Modal -->
        <div v-if="showVariableEditor" class="variable-editor-overlay" @click.self="showVariableEditor = false">
          <div class="variable-editor">
            <div class="editor-header">
              <h3>{{ editingVariable?.name ? '编辑变量' : '添加变量' }}</h3>
              <button class="close-btn" @click="showVariableEditor = false">
                <span class="material-symbols-outlined">close</span>
              </button>
            </div>
            <div class="editor-body">
              <div class="form-group">
                <label>变量名 <span class="required">*</span></label>
                <input
                  v-model="editingVariable!.name"
                  type="text"
                  class="form-input"
                  placeholder="变量名（英文）"
                />
              </div>
              <div class="form-group">
                <label>显示标签</label>
                <input
                  v-model="editingVariable!.label"
                  type="text"
                  class="form-input"
                  placeholder="用户看到的标签"
                />
              </div>
              <div class="form-group">
                <label>类型</label>
                <select v-model="editingVariable!.type" class="form-select">
                  <option value="text">文本</option>
                  <option value="multiline">多行文本</option>
                  <option value="number">数字</option>
                  <option value="select">下拉选择</option>
                  <option value="date">日期</option>
                </select>
              </div>
              <div v-if="editingVariable?.type === 'select'" class="form-group">
                <label>选项（每行一个）</label>
                <textarea
                  :value="editingVariable.options?.join('\n')"
                  class="form-textarea"
                  rows="4"
                  @input="editingVariable!.options = ($event.target as HTMLTextAreaElement).value.split('\n').filter(Boolean)"
                />
              </div>
              <div class="form-group">
                <label>默认值</label>
                <input
                  v-model="editingVariable!.default"
                  type="text"
                  class="form-input"
                  placeholder="可选"
                />
              </div>
              <div class="form-group">
                <label class="checkbox-label">
                  <input v-model="editingVariable!.required" type="checkbox" />
                  必填
                </label>
              </div>
            </div>
            <div class="editor-footer">
              <button class="btn-ghost" @click="showVariableEditor = false">取消</button>
              <button class="btn-primary" :disabled="!editingVariable?.name" @click="saveVariable">
                保存
              </button>
            </div>
          </div>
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
  z-index: 1000;
}

:global([data-theme="light"]) .modal-overlay {
  background: transparent;
}

.modal-content {
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  width: 90%;
  max-width: 700px;
  max-height: 85vh;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

:global([data-theme="light"]) .modal-content {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.15), 0 2px 10px rgba(0, 0, 0, 0.1);
}

/* Header */
.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 20px;
  border-bottom: 1px solid var(--c-border);
}

.modal-header h2 {
  margin: 0;
  font-size: 1.1rem;
  font-weight: 600;
  color: var(--c-text-main);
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
}

.close-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

/* Tabs */
.modal-tabs {
  display: flex;
  gap: 4px;
  padding: 0 20px;
  border-bottom: 1px solid var(--c-border);
}

.tab {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 12px 16px;
  background: transparent;
  border: none;
  border-bottom: 2px solid transparent;
  color: var(--c-text-muted);
  font-size: 0.85rem;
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

/* Body */
.modal-body {
  flex: 1;
  overflow-y: auto;
  padding: 20px;
}

.tab-content {
  animation: fadeIn 0.2s ease;
}

@keyframes fadeIn {
  from { opacity: 0; }
  to { opacity: 1; }
}

/* Form */
.form-group {
  margin-bottom: 20px;
}

.form-group label {
  display: block;
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-text-main);
  margin-bottom: 8px;
}

.form-group label .hint {
  font-weight: 400;
  color: var(--c-text-muted);
  font-size: 0.75rem;
  margin-left: 8px;
}

.required {
  color: var(--c-alert);
}

.hint {
  display: block;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  margin-top: 6px;
}

.form-input,
.form-select,
.form-textarea {
  width: 100%;
  padding: 10px 14px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  color: var(--c-text-main);
  font-size: 0.9rem;
}

.form-input:focus,
.form-select:focus,
.form-textarea:focus {
  outline: none;
  border-color: var(--c-primary);
}

.form-textarea {
  resize: vertical;
  font-family: inherit;
}

.form-textarea.code {
  font-family: 'Fira Code', monospace;
  font-size: 0.85rem;
  line-height: 1.6;
}

.form-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}

.icon-selector {
  display: flex;
  gap: 12px;
  align-items: center;
}

.current-icon {
  width: 44px;
  height: 44px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--c-primary-dim);
  border-radius: 8px;
  flex-shrink: 0;
}

.current-icon .material-symbols-outlined {
  font-size: 24px;
  color: var(--c-primary);
}

.icon-selector .form-input {
  flex: 1;
}

/* Slider */
.slider-group {
  display: flex;
  align-items: center;
  gap: 12px;
}

.form-range {
  flex: 1;
  accent-color: var(--c-primary);
}

.range-value {
  min-width: 40px;
  text-align: center;
  font-size: 0.9rem;
  color: var(--c-text-main);
}

/* Checkbox */
.checkbox-label {
  display: flex !important;
  align-items: center;
  gap: 10px;
  cursor: pointer;
}

.checkbox-label input {
  width: 18px;
  height: 18px;
  accent-color: var(--c-primary);
}

/* Detected Variables */
.detected-vars {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 12px;
  background: var(--c-primary-dim);
  border-radius: 8px;
  margin-bottom: 20px;
}

.detected-vars .label {
  font-size: 0.8rem;
  color: var(--c-text-muted);
}

.var-chip {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 16px;
  color: var(--c-primary);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.var-chip:hover {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.var-chip .material-symbols-outlined {
  font-size: 14px;
}

/* Variables Section */
.variables-section {
  border: 1px solid var(--c-border);
  border-radius: 8px;
  overflow: hidden;
}

.section-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  background: var(--bg-panel);
  border-bottom: 1px solid var(--c-border);
}

.section-header h4 {
  margin: 0;
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--c-text-main);
}

.variables-list {
  max-height: 200px;
  overflow-y: auto;
}

.variable-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.05);
}

.variable-item:last-child {
  border-bottom: none;
}

.var-info {
  display: flex;
  align-items: center;
  gap: 12px;
}

.var-name {
  font-family: 'Fira Code', monospace;
  font-size: 0.85rem;
  color: var(--c-primary);
}

.var-label {
  font-size: 0.85rem;
  color: var(--c-text-main);
}

.var-type {
  padding: 2px 8px;
  background: var(--bg-main);
  border-radius: 4px;
  font-size: 0.7rem;
  color: var(--c-text-muted);
}

.var-actions {
  display: flex;
  gap: 4px;
}

.icon-btn {
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
}

.icon-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.icon-btn.danger:hover {
  background: rgba(255, 62, 62, 0.1);
  color: var(--c-alert);
}

.icon-btn .material-symbols-outlined {
  font-size: 16px;
}

.empty-vars {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 24px;
  color: var(--c-text-muted);
}

.empty-vars .material-symbols-outlined {
  font-size: 32px;
  opacity: 0.3;
}

/* Footer */
.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  padding: 16px 20px;
  border-top: 1px solid var(--c-border);
}

.btn-ghost {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 10px 20px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 8px;
  color: var(--c-text-muted);
  font-size: 0.85rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-ghost:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.btn-ghost.small {
  padding: 6px 12px;
  font-size: 0.8rem;
}

.btn-ghost .material-symbols-outlined {
  font-size: 16px;
}

.btn-primary {
  padding: 10px 24px;
  background: var(--c-primary);
  border: none;
  border-radius: 8px;
  color: var(--bg-main);
  font-size: 0.85rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-primary:hover:not(:disabled) {
  opacity: 0.9;
}

.btn-primary:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

/* Variable Editor */
.variable-editor-overlay {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
}

.variable-editor {
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  width: 90%;
  max-width: 400px;
}

.editor-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 16px;
  border-bottom: 1px solid var(--c-border);
}

.editor-header h3 {
  margin: 0;
  font-size: 1rem;
  font-weight: 600;
}

.editor-body {
  padding: 16px;
}

.editor-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding: 12px 16px;
  border-top: 1px solid var(--c-border);
}
</style>
