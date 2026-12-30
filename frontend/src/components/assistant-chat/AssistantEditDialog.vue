<script setup lang="ts">
/**
 * AssistantEditDialog - 助手创建/编辑弹窗
 *
 * 分区：基本信息 / 模型绑定（provider+model 级联）/ 系统提示词 /
 * 参数（temperature/contextCount/maxTokens/流式）/
 * 能力（联网/知识库多选/MCP 模式）/ 记忆。
 * 弹窗结构沿用 ProviderEditModal 约定（Teleport + modal-overlay）。
 */
import { ref, computed, watch, onMounted } from 'vue'
import { useAssistantsStore } from '@/stores/assistants'
import { useProvidersStore } from '@/stores/providers'
import { useKnowledgeStore } from '@/stores/knowledge'
import MemoryPanel from '@/components/memory/MemoryPanel.vue'
import type { Assistant, AssistantSettings } from '@/types/assistant'
import { DEFAULT_ASSISTANT_SETTINGS } from '@/types/assistant'

const props = defineProps<{
  /** null = 新建 */
  assistant?: Assistant | null
}>()

const emit = defineEmits<{
  close: []
  saved: [assistant: Assistant]
}>()

const store = useAssistantsStore()
const providersStore = useProvidersStore()
const knowledgeStore = useKnowledgeStore()

const isEdit = computed(() => !!props.assistant)
const activeTab = ref<'config' | 'memory'>('config')
const saving = ref(false)
const errorMsg = ref('')

// ==================== 表单状态 ====================

const form = ref({
  name: '',
  emoji: '🤖',
  description: '',
  tags: '' as string, // 逗号分隔输入
  systemPrompt: '',
  modelProviderId: '' as string,
  modelId: '' as string,
  mcpMode: 'off',
  mcpServers: [] as string[],
  memoryEnabled: false,
})

const settings = ref<AssistantSettings>({ ...DEFAULT_ASSISTANT_SETTINGS })
const webSearchEnabled = ref(false)
const knowledgeBaseIds = ref<string[]>([])

const EMOJI_CHOICES = ['🤖', '📖', '✍️', '🔬', '🧠', '💡', '🗂️', '🌐', '🏴‍☠️', '🎓', '📊', '🧪']

watch(() => props.assistant, (a) => {
  if (a) {
    form.value = {
      name: a.name,
      emoji: a.emoji || '🤖',
      description: a.description || '',
      tags: (a.tags || []).join(', '),
      systemPrompt: a.systemPrompt || '',
      modelProviderId: a.modelProviderId || '',
      modelId: a.modelId || '',
      mcpMode: a.mcpMode || 'off',
      mcpServers: [...(a.mcpServers || [])],
      memoryEnabled: a.memoryEnabled,
    }
    settings.value = { ...DEFAULT_ASSISTANT_SETTINGS, ...a.settings }
    webSearchEnabled.value = a.settings?.webSearchEnabled ?? false
    knowledgeBaseIds.value = [...(a.settings?.knowledgeBaseIds ?? [])]
  } else {
    form.value = {
      name: '', emoji: '🤖', description: '', tags: '',
      systemPrompt: '', modelProviderId: '', modelId: '',
      mcpMode: 'off', mcpServers: [], memoryEnabled: false,
    }
    settings.value = { ...DEFAULT_ASSISTANT_SETTINGS }
    webSearchEnabled.value = false
    knowledgeBaseIds.value = []
  }
  activeTab.value = 'config'
  errorMsg.value = ''
}, { immediate: true })

// 模型级联：provider 变化后清空不属于它的 model
const selectedProviderModels = computed(() => {
  const p = providersStore.providers.find(p => p.id === form.value.modelProviderId)
  return p?.models ?? []
})

watch(() => form.value.modelProviderId, () => {
  if (form.value.modelId && !selectedProviderModels.value.some(m => m.id === form.value.modelId)) {
    form.value.modelId = ''
  }
})

const knowledgeBases = computed(() => Array.from(knowledgeStore.bases.values()))

function toggleKb(id: string) {
  const idx = knowledgeBaseIds.value.indexOf(id)
  if (idx >= 0) knowledgeBaseIds.value.splice(idx, 1)
  else knowledgeBaseIds.value.push(id)
}

onMounted(() => {
  if (!knowledgeBases.value.length) knowledgeStore.fetchBases()
})

// ==================== 保存 ====================

async function handleSave() {
  const name = form.value.name.trim()
  if (!name) {
    errorMsg.value = '请填写助手名称'
    return
  }
  const { contextCount, maxTokens } = settings.value
  if (!Number.isInteger(contextCount) || contextCount < 0 || contextCount > 50) {
    errorMsg.value = '上下文轮数应为 0 到 50 的整数'
    return
  }
  if (!Number.isInteger(maxTokens) || maxTokens < 256) {
    errorMsg.value = '最大回复应为不小于 256 的整数'
    return
  }
  saving.value = true
  errorMsg.value = ''
  const payload = {
    name,
    emoji: form.value.emoji,
    description: form.value.description.trim(),
    systemPrompt: form.value.systemPrompt,
    modelProviderId: form.value.modelProviderId || undefined,
    modelId: form.value.modelId || undefined,
    settings: {
      ...settings.value,
      webSearchEnabled: webSearchEnabled.value,
      knowledgeBaseIds: knowledgeBaseIds.value,
    },
    mcpMode: form.value.mcpMode,
    mcpServers: form.value.mcpServers,
    tags: form.value.tags.split(/[,，]/).map(t => t.trim()).filter(Boolean),
    memoryEnabled: form.value.memoryEnabled,
  }
  try {
    const result = props.assistant
      ? await store.updateAssistant(props.assistant.id, payload)
      : await store.createAssistant(payload)
    if (result) {
      emit('saved', result)
      emit('close')
    } else {
      errorMsg.value = '保存失败，请重试'
    }
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Teleport to="body">
    <div class="modal-overlay" @click.self="emit('close')">
      <div class="modal-content">
        <div class="modal-header">
          <h3>{{ isEdit ? '编辑助手' : '新建助手' }}</h3>
          <button class="close-btn" @click="emit('close')">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>

        <!-- Tab 切换（记忆 tab 仅编辑态可用） -->
        <div v-if="isEdit && form.memoryEnabled" class="dialog-tabs">
          <button class="tab-btn" :class="{ active: activeTab === 'config' }" @click="activeTab = 'config'">配置</button>
          <button class="tab-btn" :class="{ active: activeTab === 'memory' }" @click="activeTab = 'memory'">记忆</button>
        </div>

        <div class="modal-body">
          <template v-if="activeTab === 'config'">
            <!-- 基本信息 -->
            <div class="section-title">基本信息</div>
            <div class="form-row">
              <div class="form-group emoji-group">
                <label>图标</label>
                <div class="emoji-picker">
                  <button
                    v-for="e in EMOJI_CHOICES"
                    :key="e"
                    class="emoji-option"
                    :class="{ active: form.emoji === e }"
                    @click="form.emoji = e"
                  >{{ e }}</button>
                </div>
              </div>
            </div>
            <div class="form-group">
              <label>名称 *</label>
              <input v-model="form.name" class="form-input" placeholder="如：论文精读助手" />
            </div>
            <div class="form-group">
              <label>描述</label>
              <input v-model="form.description" class="form-input" placeholder="一句话描述用途" />
            </div>
            <div class="form-group">
              <label>标签（逗号分隔）</label>
              <input v-model="form.tags" class="form-input" placeholder="如：论文, 翻译" />
            </div>

            <!-- 模型绑定 -->
            <div class="section-title">模型绑定</div>
            <div class="form-row two-col">
              <div class="form-group">
                <label>服务商</label>
                <select v-model="form.modelProviderId" class="form-input">
                  <option value="">跟随全局默认</option>
                  <option v-for="p in providersStore.enabledProviders" :key="p.id" :value="p.id">{{ p.name }}</option>
                </select>
              </div>
              <div class="form-group">
                <label>模型</label>
                <select v-model="form.modelId" class="form-input" :disabled="!form.modelProviderId">
                  <option value="">未选择</option>
                  <option v-for="m in selectedProviderModels" :key="m.id" :value="m.id">{{ m.name || m.id }}</option>
                </select>
              </div>
            </div>

            <!-- 系统提示词 -->
            <div class="section-title">系统提示词</div>
            <div class="form-group">
              <textarea
                v-model="form.systemPrompt"
                class="form-input prompt-textarea"
                rows="6"
                placeholder="定义助手的角色、风格与行为约束"
              ></textarea>
            </div>

            <!-- 参数 -->
            <div class="section-title">参数</div>
            <div class="form-row two-col">
              <div class="form-group">
                <label>温度 temperature（{{ settings.temperature }}）</label>
                <input v-model.number="settings.temperature" type="range" min="0" max="2" step="0.1" class="form-range" />
              </div>
              <div class="form-group">
                <label>上下文轮数 contextCount</label>
                <input v-model.number="settings.contextCount" type="number" min="0" max="50" class="form-input" />
              </div>
            </div>
            <div class="form-row two-col">
              <div class="form-group">
                <label>最大回复 tokens</label>
                <input v-model.number="settings.maxTokens" type="number" min="256" step="256" class="form-input" />
              </div>
              <div class="form-group">
                <label>思考强度</label>
                <select v-model="settings.reasoningEffort" class="form-input">
                  <option :value="undefined">关闭</option>
                  <option value="low">低</option>
                  <option value="medium">中</option>
                  <option value="high">高</option>
                </select>
              </div>
            </div>
            <label class="check-row">
              <input v-model="settings.streamOutput" type="checkbox" />
              流式输出
            </label>
            <small class="text-muted">Anthropic 温度范围为 0 到 1，开启思考时使用模型默认温度，最大回复需大于 1024 tokens。工具执行期间可能暂缓显示正文。</small>

            <!-- 能力 -->
            <div class="section-title">能力</div>
            <label class="check-row">
              <input v-model="webSearchEnabled" type="checkbox" />
              默认启用联网搜索
            </label>
            <div class="form-group">
              <label>默认知识库</label>
              <div v-if="knowledgeBases.length" class="kb-list">
                <label v-for="kb in knowledgeBases" :key="kb.id" class="check-row kb-item">
                  <input
                    type="checkbox"
                    :checked="knowledgeBaseIds.includes(kb.id)"
                    @change="toggleKb(kb.id)"
                  />
                  {{ kb.name }}
                </label>
              </div>
              <div v-else class="muted-tip">暂无知识库</div>
            </div>
            <div class="form-group">
              <label>MCP 模式</label>
              <select v-model="form.mcpMode" class="form-input">
                <option value="off">关闭</option>
                <option value="auto">自动（全部启用的服务器）</option>
                <option value="manual">手动指定</option>
              </select>
            </div>

            <!-- 记忆 -->
            <div class="section-title">记忆</div>
            <label class="check-row">
              <input v-model="form.memoryEnabled" type="checkbox" />
              启用长期记忆（自动从对话中提取用户偏好与事实）
            </label>

            <div v-if="errorMsg" class="error-text">{{ errorMsg }}</div>
          </template>

          <template v-else>
            <MemoryPanel v-if="props.assistant" :assistant-id="props.assistant.id" />
          </template>
        </div>

        <div class="modal-footer">
          <button class="btn-ghost" @click="emit('close')">取消</button>
          <button v-if="activeTab === 'config'" class="btn-cyber" :disabled="saving" @click="handleSave">
            {{ saving ? '保存中…' : '保存' }}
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
  background: rgba(0, 0, 0, 0.55);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

.modal-content {
  width: 640px;
  max-width: calc(100vw - 40px);
  max-height: calc(100vh - 80px);
  display: flex;
  flex-direction: column;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 10px;
  overflow: hidden;
}

.modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 18px;
  border-bottom: 1px solid var(--c-border);
}

.modal-header h3 {
  margin: 0;
  font-size: 1rem;
  color: var(--c-text-main);
}

.close-btn {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  display: flex;
  padding: 2px;
  border-radius: 4px;
}

.close-btn:hover {
  color: var(--c-primary);
}

.dialog-tabs {
  display: flex;
  gap: 4px;
  padding: 8px 18px 0;
  border-bottom: 1px solid var(--c-border);
}

.tab-btn {
  padding: 6px 14px;
  background: transparent;
  border: none;
  border-bottom: 2px solid transparent;
  color: var(--c-text-muted);
  font-size: 0.85rem;
  cursor: pointer;
}

.tab-btn.active {
  color: var(--c-primary);
  border-bottom-color: var(--c-primary);
}

.modal-body {
  flex: 1;
  overflow-y: auto;
  padding: 14px 18px;
}

.section-title {
  font-size: 0.75rem;
  font-weight: 600;
  color: var(--c-primary);
  letter-spacing: 1px;
  margin: 14px 0 8px;
  padding-bottom: 4px;
  border-bottom: 1px dashed var(--c-border);
}

.section-title:first-child {
  margin-top: 0;
}

.form-group {
  margin-bottom: 10px;
}

.form-group label {
  display: block;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  margin-bottom: 4px;
}

.form-input {
  width: 100%;
  padding: 7px 10px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-main);
  font-size: 0.85rem;
  outline: none;
  transition: border-color 0.15s ease;
}

.form-input:focus {
  border-color: var(--c-primary);
}

.form-range {
  width: 100%;
}

.prompt-textarea {
  resize: vertical;
  font-family: inherit;
  line-height: 1.5;
}

.form-row.two-col {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.emoji-picker {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.emoji-option {
  width: 32px;
  height: 32px;
  font-size: 18px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.emoji-option:hover {
  border-color: var(--c-primary);
}

.emoji-option.active {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.check-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.82rem;
  color: var(--c-text-main);
  margin-bottom: 8px;
  cursor: pointer;
}

.kb-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 140px;
  overflow-y: auto;
  padding: 6px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 6px;
}

.kb-item {
  margin-bottom: 0;
  padding: 3px 4px;
}

.muted-tip {
  font-size: 0.78rem;
  color: var(--c-text-muted);
}

.error-text {
  margin-top: 8px;
  color: var(--c-alert);
  font-size: 0.8rem;
}

.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding: 12px 18px;
  border-top: 1px solid var(--c-border);
}
</style>
