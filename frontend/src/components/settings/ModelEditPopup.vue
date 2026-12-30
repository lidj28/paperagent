<script setup lang="ts">
/**
 * 模型编辑/新增弹窗
 *
 * - 编辑模式（传入 model）：修改显示名称/分组/端点类型/上下文/能力，模型 ID 只读
 * - 新增模式（model 为空）：手动录入模型 ID 等全部字段
 * 保存直接走 providers store（updateModel / addCustomModel），错误内联展示。
 */
import { ref, computed, watch } from 'vue'
import { useProvidersStore } from '@/stores/providers'
import { getDefaultGroupName } from '@/utils/modelUtils'
import type { LLMProvider, LLMModel, EndpointType } from '@/types/llm'

const props = defineProps<{
  provider: LLMProvider
  model?: LLMModel | null
  isOpen: boolean
}>()

const emit = defineEmits<{
  close: []
  saved: []
}>()

const store = useProvidersStore()

const isEditing = computed(() => !!props.model)
const errorMsg = ref<string | null>(null)
const saving = ref(false)

const ENDPOINT_TYPES: Array<{ value: EndpointType | ''; label: string }> = [
  { value: '', label: '自动（跟随提供商）' },
  { value: 'openai', label: 'OpenAI' },
  { value: 'openai-response', label: 'OpenAI Responses' },
  { value: 'anthropic', label: 'Anthropic' },
  { value: 'gemini', label: 'Gemini' },
  { value: 'ollama', label: 'Ollama' },
]

const CAPABILITY_OPTIONS = [
  { key: 'functionCall', label: '原生工具调用', icon: 'build' },
  { key: 'vision', label: '视觉', icon: 'visibility' },
  { key: 'reasoning', label: '推理', icon: 'psychology' },
  { key: 'embedding', label: '嵌入标记', icon: 'grid_on' },
] as const

const form = ref({
  id: '',
  name: '',
  group: '',
  endpointType: '' as EndpointType | '',
  contextLength: 128000,
  maxOutputTokens: undefined as number | undefined,
  capabilities: {
    vision: false,
    functionCall: false,
    reasoning: false,
    embedding: false,
  },
})

// 已有分组作为输入建议
const existingGroups = computed(() => {
  const groups = new Set<string>()
  for (const m of props.provider.models) {
    if (m.group) groups.add(m.group)
  }
  return [...groups].sort()
})

watch(
  () => props.isOpen,
  (open) => {
    if (!open) return
    errorMsg.value = null
    if (props.model) {
      form.value = {
        id: props.model.id,
        name: props.model.name,
        group: props.model.group || '',
        endpointType: props.model.endpointType || '',
        contextLength: props.model.contextLength || 128000,
        maxOutputTokens: props.model.maxOutputTokens,
        capabilities: {
          vision: props.model.capabilities?.vision ?? false,
          functionCall: props.model.capabilities?.functionCall ?? false,
          reasoning: props.model.capabilities?.reasoning ?? false,
          embedding: props.model.capabilities?.embedding ?? false,
        },
      }
    } else {
      form.value = {
        id: '',
        name: '',
        group: '',
        endpointType: '',
        contextLength: 128000,
        maxOutputTokens: undefined,
        capabilities: { vision: false, functionCall: true, reasoning: false, embedding: false },
      }
    }
  },
  { immediate: true }
)

function toggleCapability(key: keyof typeof form.value.capabilities) {
  form.value.capabilities[key] = !form.value.capabilities[key]
}

async function handleSave() {
  errorMsg.value = null
  const id = form.value.id.trim()
  if (!isEditing.value && !id) {
    errorMsg.value = '模型 ID 不能为空'
    return
  }
  const { contextLength, maxOutputTokens } = form.value
  if (!Number.isSafeInteger(contextLength) || contextLength < 1 ||
      (maxOutputTokens != null && String(maxOutputTokens) !== '' &&
        (!Number.isSafeInteger(maxOutputTokens) || maxOutputTokens < 1))) {
    errorMsg.value = '上下文长度和最大输出需为正整数，最大输出可留空'
    return
  }

  saving.value = true
  try {
    if (isEditing.value && props.model) {
      await store.updateModel(props.provider.id, props.model.id, {
        name: form.value.name.trim() || props.model.id,
        group: form.value.group.trim() || getDefaultGroupName(props.model.id),
        endpointType: form.value.endpointType || undefined,
        contextLength,
        maxOutputTokens: form.value.maxOutputTokens || undefined,
        capabilities: {
          ...props.model.capabilities,
          ...form.value.capabilities,
        },
      })
    } else {
      await store.addCustomModel(props.provider.id, {
        id,
        name: form.value.name.trim() || id,
        providerId: props.provider.id,
        group: form.value.group.trim() || getDefaultGroupName(id),
        endpointType: form.value.endpointType || undefined,
        contextLength,
        maxOutputTokens: form.value.maxOutputTokens || undefined,
        capabilities: {
          text: true,
          stream: true,
          ...form.value.capabilities,
        },
        isCustom: true,
      })
    }
    emit('saved')
    emit('close')
  } catch (e) {
    errorMsg.value = e instanceof Error ? e.message : '保存失败'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Teleport to="body">
    <div v-if="isOpen" class="modal-overlay" @click.self="emit('close')">
      <div class="modal-content">
        <div class="modal-header">
          <h2>{{ isEditing ? '编辑模型' : '添加模型' }}</h2>
          <button class="close-btn" @click="emit('close')">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>

        <div class="modal-body">
          <!-- 模型 ID -->
          <div class="form-group">
            <label><span v-if="!isEditing" class="required">*</span> 模型 ID</label>
            <input
              v-if="!isEditing"
              v-model="form.id"
              class="form-input"
              placeholder="例如 gpt-4o、claude-sonnet-4-5"
            />
            <div v-else class="readonly-id">
              <code>{{ form.id }}</code>
            </div>
          </div>

          <!-- 显示名称 -->
          <div class="form-group">
            <label>显示名称</label>
            <input v-model="form.name" class="form-input" :placeholder="form.id || '不填则使用模型 ID'" />
          </div>

          <!-- 分组 -->
          <div class="form-group">
            <label>分组</label>
            <input
              v-model="form.group"
              class="form-input"
              list="model-group-suggestions"
              :placeholder="form.id ? `默认: ${getDefaultGroupName(form.id)}` : '用于列表分组展示'"
            />
            <datalist id="model-group-suggestions">
              <option v-for="g in existingGroups" :key="g" :value="g" />
            </datalist>
          </div>

          <!-- 端点类型 -->
          <div class="form-group">
            <label>端点类型</label>
            <select v-model="form.endpointType" class="form-input">
              <option v-for="et in ENDPOINT_TYPES" :key="et.value" :value="et.value">{{ et.label }}</option>
            </select>
            <small v-if="form.endpointType === 'openai-response'">直连 OpenAI 时使用 Responses，代理地址沿用兼容协议。</small>
          </div>

          <!-- 上下文长度 / 最大输出 -->
          <div class="form-row">
            <div class="form-group">
              <label>上下文长度 (tokens)</label>
              <input v-model.number="form.contextLength" type="number" min="1" class="form-input" />
            </div>
            <div class="form-group">
              <label>最大输出 (可选)</label>
              <input v-model.number="form.maxOutputTokens" type="number" min="1" class="form-input" placeholder="默认" />
            </div>
          </div>

          <small>上下文按输入文本和工具内容估算。助手或任务的输出上限更小时，按较小值发送。</small>

          <!-- 能力开关 -->
          <div class="form-group">
            <label>模型能力</label>
            <div class="capability-chips">
              <button
                v-for="cap in CAPABILITY_OPTIONS"
                :key="cap.key"
                class="capability-chip"
                :class="{ active: form.capabilities[cap.key] }"
                :aria-pressed="form.capabilities[cap.key]"
                type="button"
                @click="toggleCapability(cap.key)"
              >
                <span class="material-symbols-outlined">{{ cap.icon }}</span>
                {{ cap.label }}
              </button>
            </div>
            <small>关闭原生工具调用后使用文本格式。嵌入标记用于识别模型，知识库单独选择嵌入服务。</small>
          </div>

          <!-- 错误提示 -->
          <div v-if="errorMsg" class="error-msg">
            <span class="material-symbols-outlined">error</span>
            {{ errorMsg }}
          </div>
        </div>

        <div class="modal-footer">
          <button class="btn-ghost" @click="emit('close')">取消</button>
          <button class="btn-cyber" :disabled="saving || (!isEditing && !form.id.trim())" @click="handleSave">
            {{ saving ? '保存中...' : '保存' }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.7);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1100;
}

:global([data-theme="light"]) .modal-overlay {
  background: rgba(0, 0, 0, 0.35);
}

.modal-content {
  background: var(--bg-card);
  border: var(--border-base);
  width: 90%;
  max-width: 480px;
  max-height: 85vh;
  overflow-y: auto;
}

:global([data-theme="light"]) .modal-content {
  background: #ffffff;
  border: 1px solid #e5e7eb;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.15);
}

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 20px;
  border-bottom: var(--border-base);
}

.modal-header h2 {
  font-size: 1rem;
  font-weight: 600;
  margin: 0;
}

.close-btn {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  padding: 4px;
}

.close-btn:hover {
  color: var(--c-primary);
}

.modal-body {
  padding: 20px;
}

.form-group {
  margin-bottom: 16px;
}

.form-group label {
  display: block;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  margin-bottom: 6px;
  letter-spacing: 0.05em;
}

.form-group .required {
  color: var(--c-alert);
  margin-right: 2px;
}

.form-input {
  width: 100%;
  padding: 10px 12px;
  background: var(--bg-main);
  border: var(--border-base);
  color: var(--c-text-main);
  font-size: 0.9rem;
}

.form-input:focus {
  outline: none;
  border-color: var(--c-primary);
}

.readonly-id {
  padding: 10px 12px;
  background: var(--bg-main);
  border: var(--border-base);
  opacity: 0.75;
}

.readonly-id code {
  font-size: 0.85rem;
  color: var(--c-text-main);
}

.form-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.modal-body small {
  display: block;
  color: var(--c-text-muted);
  line-height: 1.5;
}

.capability-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.capability-chip {
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 6px 12px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.capability-chip .material-symbols-outlined {
  font-size: 15px;
}

.capability-chip:hover {
  border-color: var(--c-primary);
}

.capability-chip.active {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.error-msg {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  font-size: 0.85rem;
  color: var(--c-alert);
  background: rgba(255, 100, 100, 0.1);
  border: 1px solid rgba(255, 100, 100, 0.3);
}

.error-msg .material-symbols-outlined {
  font-size: 18px;
}

.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  padding: 16px 20px;
  border-top: var(--border-base);
}

.btn-ghost {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 14px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-ghost:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.btn-cyber {
  padding: 8px 20px;
  background: var(--c-primary);
  border: 1px solid var(--c-primary);
  color: var(--bg-main);
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-cyber:hover:not(:disabled) {
  background: var(--c-primary-bright);
}

.btn-cyber:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
</style>
