<script setup lang="ts">
/**
 * ChatArea - 助手聊天区（三栏主界面右栏）
 *
 * 消息列表（BlockRenderer/MarkdownRenderer 复用）+ 输入区（InputbarTools）+
 * 会话级临时覆盖（模型/联网/知识库/MCP/思考强度）。SSE 逻辑在 useAssistantChat。
 */
import { ref, computed, watch, nextTick, onMounted, onUnmounted } from 'vue'
import { useAssistantsStore } from '@/stores/assistants'
import { useMessagesStore } from '@/stores/messages'
import * as assistantsApi from '@/api/assistants'
import type { TopicChatOverrides } from '@/api/assistantChat'
import type { ReasoningEffort } from '@/types/llm'
import type { Message } from '@/types/message'
import MessageContent from '@/components/chat/message/MessageContent.vue'
import MessageVersions from '@/components/chat/message/MessageVersions.vue'
import MessageActions from '@/components/chat/message/MessageActions.vue'
import MessageEditor from '@/components/chat/message/MessageEditor.vue'
import InputbarTools from '@/components/chat/InputbarTools.vue'
import ChatInputbar from '@/components/chat/ChatInputbar.vue'
import SkillCommandPalette from '@/components/chat/SkillCommandPalette.vue'
import { useSkillCommand, parseSkillCommand } from '@/composables/useSkillCommand'
import ToolApprovalDialog from '@/components/mcp/ToolApprovalDialog.vue'
import type { McpMode } from '@/components/chat/tools/McpToolsButton.vue'
import type { SkillsMode } from '@/components/chat/tools/SkillsButton.vue'
import AssistantModelPicker, { type ModelOverride } from './AssistantModelPicker.vue'
import { useAssistantChat, CONTEXT_CLEAR_MARK, COMPACT_MARK } from './useAssistantChat'

const store = useAssistantsStore()
const messagesStore = useMessagesStore()
const chat = useAssistantChat()

const props = defineProps<{
  /** 左侧栏（助手列表 + 话题列表）是否已隐藏 */
  sidebarHidden?: boolean
}>()
const emit = defineEmits<{
  (e: 'toggle-sidebar'): void
}>()

// ==================== 会话级覆盖状态 ====================

const inputText = ref('')
const modelOverride = ref<ModelOverride | null>(null)
const webSearchEnabled = ref(false)
const knowledgeEnabled = ref(false)
const selectedKnowledgeBases = ref<string[]>([])
const thinkingEffort = ref<ReasoningEffort>('off')
const mcpMode = ref<McpMode>('off')
const selectedMcpServers = ref<string[]>([])
// 技能包默认常驻（'all'）；开关只用于缩小范围或关闭
const skillsMode = ref<SkillsMode>('all')
const selectedSkills = ref<string[]>([])
const editingMessageId = ref<string | null>(null)
const compacting = ref(false)
const expandedCompacts = ref<Record<string, boolean>>({})

// 助手切换 → 会话开关回到助手默认配置
watch(() => store.currentAssistant, (assistant) => {
  modelOverride.value = null
  const s = assistant?.settings
  webSearchEnabled.value = s?.webSearchEnabled ?? false
  selectedKnowledgeBases.value = [...(s?.knowledgeBaseIds ?? [])]
  knowledgeEnabled.value = selectedKnowledgeBases.value.length > 0
  thinkingEffort.value = (s?.reasoningEffort as ReasoningEffort) || 'off'
  mcpMode.value = (assistant?.mcpMode as McpMode) || 'off'
  selectedMcpServers.value = [...(assistant?.mcpServers ?? [])]
}, { immediate: true })

// 话题切换 → 断开旧连接（后端继续生成）、加载历史、若仍在生成则重连续读
watch(() => store.currentTopicId, (topicId) => {
  editingMessageId.value = null
  chat.detach()
  if (topicId) {
    chat.loadMessages(topicId).then(() => {
      scrollToBottom(true)
      if (store.currentTopicId === topicId) {
        chat.resumeIfActive(topicId).catch(() => {})
      }
    })
  }
}, { immediate: true })

// ==================== 消息列表 ====================

const messages = computed<Message[]>(() =>
  store.currentTopicId ? messagesStore.getMessagesForSession(store.currentTopicId) : []
)

function isContextClear(msg: Message): boolean {
  return msg.role === 'system' && msg.content === CONTEXT_CLEAR_MARK
}

function isCompactMarker(msg: Message): boolean {
  return msg.role === 'system' && msg.content.startsWith(COMPACT_MARK)
}

function compactSummary(msg: Message): string {
  return msg.content.slice(COMPACT_MARK.length).trim()
}

function toggleCompact(id: string) {
  expandedCompacts.value[id] = !expandedCompacts.value[id]
}

const messagesContainer = ref<HTMLElement | null>(null)
let stickToBottom = true

function onScroll() {
  const el = messagesContainer.value
  if (!el) return
  stickToBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 80
}

function scrollToBottom(force = false) {
  nextTick(() => {
    const el = messagesContainer.value
    if (el && (force || stickToBottom)) el.scrollTop = el.scrollHeight
  })
}

watch(() => messages.value.length, () => scrollToBottom())
let offChunk: (() => void) | null = null
onMounted(() => {
  offChunk = messagesStore.onThinkingChunk(() => scrollToBottom())
})
onUnmounted(() => {
  offChunk?.()
  // 只断开本地 SSE，后端生成继续；回到本页时自动重连续读
  chat.detach()
})

function formatTime(timestamp?: string): string {
  if (!timestamp) return ''
  return new Date(timestamp).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
}

// ==================== 发送 ====================

const canSend = computed(() =>
  // 剥掉 `/技能名` 后仍要有正文，否则只打了个命令不算能发
  !!parseSkillCommand(inputText.value).message && !chat.isStreaming.value && !compacting.value && !!store.currentAssistantId
)

// ==================== `/技能名` 命令 ====================

const skillCmd = useSkillCommand()

function onInputbarInput(e: Event) {
  const el = e.target as HTMLTextAreaElement
  skillCmd.onInput(el.value, el.selectionStart ?? undefined)
}

function onInputbarKeydown(e: KeyboardEvent) {
  skillCmd.onKeydown(e, pickSkill)
}

function pickSkill(name: string) {
  inputText.value = skillCmd.applySkill(inputText.value, name)
  skillCmd.close()
}

function buildOverrides(cmdSkills: string[]): TopicChatOverrides {
  return {
    providerId: modelOverride.value?.providerId,
    modelId: modelOverride.value?.modelId,
    // 工具栏已从助手默认值初始化，省略字段会让后端重新启用刚关闭的工具。
    webSearchEnabled: webSearchEnabled.value,
    knowledgeBaseIds: knowledgeEnabled.value ? [...selectedKnowledgeBases.value] : [],
    mcpMode: mcpMode.value,
    mcpServers: mcpMode.value === 'manual' ? [...selectedMcpServers.value] : [],
    reasoningEffort: thinkingEffort.value,
    // 'all' 时不传字段，走后端默认（全部技能常驻）
    // 命令点名时强制开启并只留这几个技能，覆盖工具栏档位
    skillsEnabled: cmdSkills.length ? true : (skillsMode.value === 'off' ? false : undefined),
    skillNames: cmdSkills.length
      ? cmdSkills
      : (skillsMode.value === 'manual' ? selectedSkills.value : undefined),
  }
}

async function handleSend() {
  const { message: text, skillNames: cmdSkills } = parseSkillCommand(inputText.value)
  if (!text || chat.isStreaming.value || compacting.value || !store.currentAssistantId) return
  skillCmd.close()
  // 无话题时先建一个再发
  let topicId = store.currentTopicId
  if (!topicId) {
    const topic = await store.createTopic()
    if (!topic) return
    topicId = topic.id
  }
  inputText.value = ''
  await chat.send(topicId, text, buildOverrides(cmdSkills))
}


function handleStop() {
  if (store.currentTopicId) chat.stop(store.currentTopicId)
}

// ==================== 消息操作 ====================

async function handleRegenerate() {
  if (chat.isStreaming.value || compacting.value) return
  if (store.currentTopicId) {
    await chat.regenerate(store.currentTopicId, buildOverrides([]))
  }
}

/** 切换某条回复展示的版本 */
async function handleSwitchVersion(messageId: string, index: number) {
  const topicId = store.currentTopicId
  if (!topicId || chat.isStreaming.value || compacting.value) return
  try {
    await chat.switchVersion(topicId, messageId, index)
  } catch (err) {
    console.error('Failed to switch version:', err)
  }
}

/** 删除该消息及其后所有消息（后端仅提供 from 级删除） */
async function handleDeleteMessage(messageId: string) {
  const topicId = store.currentTopicId
  if (!topicId || chat.isStreaming.value || compacting.value) return
  try {
    await assistantsApi.deleteMessagesFrom(topicId, messageId)
    await chat.loadMessages(topicId)
  } catch (err) {
    console.error('Failed to delete messages:', err)
  }
}

function startEditing(messageId: string) {
  if (chat.isStreaming.value || compacting.value) return
  editingMessageId.value = messageId
}

function cancelEditing() {
  editingMessageId.value = null
}

/** 编辑用户消息并重发：删除该消息起的所有消息，再发送新内容 */
async function saveAndResend(newContent: string) {
  const messageId = editingMessageId.value
  const topicId = store.currentTopicId
  editingMessageId.value = null
  if (!messageId || !topicId || !newContent.trim()) return
  if (chat.isStreaming.value || compacting.value) return
  try {
    await assistantsApi.deleteMessagesFrom(topicId, messageId)
    await chat.loadMessages(topicId)
    await chat.send(topicId, newContent.trim(), buildOverrides([]))
  } catch (err) {
    console.error('Failed to edit and resend:', err)
  }
}

/** 用户消息重试：删除其后的回复并重新生成 */
async function handleRetry(messageId: string) {
  const topicId = store.currentTopicId
  if (!topicId || chat.isStreaming.value || compacting.value) return
  const msg = messagesStore.getMessage(messageId)
  if (!msg) return
  try {
    await chat.regenerate(topicId, buildOverrides([]))
  } catch (err) {
    console.error('Failed to retry:', err)
  }
}

/** 清除上下文：插入 CONTEXT_CLEAR 标记 */
async function handleClearContext() {
  const topicId = store.currentTopicId
  if (!topicId || chat.isStreaming.value || compacting.value) return
  try {
    await assistantsApi.insertContextClear(topicId)
    await chat.loadMessages(topicId)
    scrollToBottom(true)
  } catch (err) {
    console.error('Failed to insert context clear:', err)
  }
}

/** 当前上下文边界之后需有 ≥2 条对话消息才可压缩 */
const canCompact = computed(() => {
  if (!store.currentTopicId || chat.isStreaming.value || compacting.value) return false
  let count = 0
  for (let i = messages.value.length - 1; i >= 0; i--) {
    const msg = messages.value[i]
    if (isContextClear(msg) || isCompactMarker(msg)) break
    if (msg.role === 'user' || msg.role === 'assistant') count++
    if (count >= 2) return true
  }
  return count >= 2
})

/** 压缩上下文：历史总结为摘要，插入 __COMPACT__ 边界消息 */
async function handleCompact() {
  const topicId = store.currentTopicId
  if (!topicId || !canCompact.value) return
  compacting.value = true
  try {
    await assistantsApi.compactTopic(topicId, modelOverride.value ?? undefined)
    await chat.loadMessages(topicId)
    // 压缩期间可能已切走话题：不打扰当前视图
    if (store.currentTopicId === topicId) scrollToBottom(true)
  } catch (err) {
    console.error('Failed to compact topic:', err)
    if (store.currentTopicId === topicId) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      chat.error.value = detail || '上下文压缩失败'
    }
  } finally {
    compacting.value = false
  }
}

function handleApprovalDone() {
  chat.clearApproval()
}
</script>

<template>
  <div class="chat-area">
    <!-- 头部 -->
    <div class="chat-header">
      <div class="header-left">
        <button
          class="icon-btn"
          :title="props.sidebarHidden ? '显示侧边栏' : '隐藏侧边栏'"
          @click="emit('toggle-sidebar')"
        >
          <span class="material-symbols-outlined">
            {{ props.sidebarHidden ? 'left_panel_open' : 'left_panel_close' }}
          </span>
        </button>
        <span v-if="store.currentAssistant" class="header-emoji">{{ store.currentAssistant.emoji || '🤖' }}</span>
        <div class="header-titles">
          <span class="header-topic">{{ store.currentTopic?.name || '新对话' }}</span>
          <span v-if="store.currentAssistant" class="header-assistant">{{ store.currentAssistant.name }}</span>
        </div>
      </div>
      <div class="header-right">
        <button
          class="icon-btn"
          title="清除上下文（保留历史，仅截断记忆范围）"
          :disabled="!store.currentTopicId || chat.isStreaming.value || compacting"
          @click="handleClearContext"
        >
          <span class="material-symbols-outlined">mop</span>
        </button>
        <button
          class="icon-btn"
          :class="{ spinning: compacting }"
          title="压缩上下文（将历史对话总结为摘要，摘要之前的消息不再计入上下文）"
          :disabled="!canCompact"
          @click="handleCompact"
        >
          <span class="material-symbols-outlined">{{ compacting ? 'progress_activity' : 'compress' }}</span>
        </button>
        <AssistantModelPicker v-model="modelOverride" :assistant="store.currentAssistant" />
      </div>
    </div>

    <!-- 消息列表 -->
    <div ref="messagesContainer" class="messages-container" @scroll.passive="onScroll">
      <div v-if="!store.currentAssistantId" class="chat-empty">
        <span class="material-symbols-outlined empty-icon">smart_toy</span>
        <p>在左侧选择或新建一个助手开始对话</p>
      </div>
      <div v-else-if="chat.messagesLoading.value" class="chat-empty">
        <p>加载中…</p>
      </div>
      <div v-else-if="!messages.length" class="chat-empty">
        <span class="empty-emoji">{{ store.currentAssistant?.emoji || '🤖' }}</span>
        <p class="empty-name">{{ store.currentAssistant?.name }}</p>
        <p v-if="store.currentAssistant?.description" class="empty-desc">{{ store.currentAssistant.description }}</p>
      </div>

      <template v-for="msg in messages" :key="msg.id">
        <!-- 上下文清除分隔线 -->
        <div v-if="isContextClear(msg)" class="context-clear-divider">
          <span>上下文已清除</span>
        </div>

        <!-- 压缩摘要分隔线（可展开查看摘要正文） -->
        <div v-else-if="isCompactMarker(msg)" class="compact-divider">
          <div class="compact-line" @click="toggleCompact(msg.id)">
            <span class="material-symbols-outlined">compress</span>
            <span>上下文已压缩为摘要</span>
            <span class="material-symbols-outlined">{{ expandedCompacts[msg.id] ? 'expand_less' : 'expand_more' }}</span>
          </div>
          <div v-if="expandedCompacts[msg.id]" class="compact-summary">{{ compactSummary(msg) }}</div>
        </div>

        <div
          v-else-if="msg.role !== 'system'"
          v-memo="[msg.status, msg.content, msg.blocks.length, msg.versionCount, msg.activeVersion, editingMessageId === msg.id, chat.isStreaming.value, msg.id === messages[messages.length - 1]?.id]"
          class="message"
          :class="[msg.role, { streaming: msg.status === 'streaming' }]"
        >
          <div class="message-avatar">
            <span v-if="msg.role === 'assistant'" class="avatar-emoji">{{ store.currentAssistant?.emoji || '🤖' }}</span>
            <span v-else class="material-symbols-outlined">person</span>
          </div>
          <div class="message-body">
            <div class="message-header">
              <span class="role-name">{{ msg.role === 'user' ? '你' : store.currentAssistant?.name || 'AI' }}</span>
              <span class="message-time">{{ formatTime(msg.createdAt) }}</span>
              <span v-if="msg.status === 'streaming'" class="streaming-indicator">
                <span class="dot"></span><span class="dot"></span><span class="dot"></span>
              </span>
            </div>

            <MessageEditor
              v-if="editingMessageId === msg.id && msg.role === 'user'"
              :content="msg.content"
              :message-id="msg.id"
              @save="saveAndResend"
              @cancel="cancelEditing"
            />

            <MessageContent v-else :message="msg" />

            <MessageVersions
              v-if="msg.role === 'assistant' && msg.status !== 'streaming'"
              :count="msg.versionCount || 0"
              :active="msg.activeVersion || 0"
              :disabled="chat.isStreaming.value"
              @switch="(i: number) => handleSwitchVersion(msg.id, i)"
            />

            <MessageActions
              v-if="editingMessageId !== msg.id && msg.status !== 'streaming'"
              :message="msg"
              :is-last="msg.id === messages[messages.length - 1]?.id"
              :can-regenerate="msg.id === messages[messages.length - 1]?.id"
              :is-streaming="chat.isStreaming.value"
              @edit="startEditing"
              @delete="handleDeleteMessage"
              @regenerate="handleRegenerate"
              @retry="handleRetry"
            />
          </div>
        </div>
      </template>
    </div>

    <!-- 错误条 -->
    <div v-if="chat.error.value" class="error-bar">
      <span class="material-symbols-outlined">error</span>
      {{ chat.error.value }}
    </div>

    <!-- MCP 工具审批 -->
    <Transition name="approval-expand">
      <div v-if="chat.pendingApproval.value" class="approval-inline">
        <ToolApprovalDialog
          :request-id="chat.pendingApproval.value.requestId"
          :tool-name="chat.pendingApproval.value.toolName"
          :server-name="chat.pendingApproval.value.serverName"
          :permission-tool="chat.pendingApproval.value.permissionTool"
          :arguments="chat.pendingApproval.value.arguments"
          :timeout="60"
          @approved="handleApprovalDone"
          @rejected="handleApprovalDone"
          @expired="handleApprovalDone"
        />
      </div>
    </Transition>

    <!-- 输入区（与 PDF 阅读共用 ChatInputbar） -->
    <ChatInputbar
      v-model="inputText"
      :placeholder="store.currentAssistantId ? '输入消息，Enter 发送，Shift+Enter 换行' : '先选择一个助手'"
      :disabled="!store.currentAssistantId"
      :is-streaming="chat.isStreaming.value"
      :can-send="canSend"
      @send="handleSend"
      @stop="handleStop"
      @input="onInputbarInput"
      @keydown="onInputbarKeydown"
    >
      <template #above>
        <SkillCommandPalette
          v-if="skillCmd.open.value"
          :matches="skillCmd.matches.value"
          :active-index="skillCmd.activeIndex.value"
          @pick="pickSkill"
          @hover="(i: number) => (skillCmd.activeIndex.value = i)"
        />
      </template>

      <template #tools>
        <InputbarTools
          v-model:web-search-enabled="webSearchEnabled"
          v-model:knowledge-enabled="knowledgeEnabled"
          v-model:thinking-effort="thinkingEffort"
          v-model:selected-knowledge-bases="selectedKnowledgeBases"
          v-model:mcp-mode="mcpMode"
          v-model:selected-mcp-servers="selectedMcpServers"
          v-model:skills-mode="skillsMode"
          v-model:selected-skills="selectedSkills"
          :disabled="chat.isStreaming.value || compacting"
        />
      </template>
    </ChatInputbar>
  </div>
</template>

<style scoped>
.chat-area {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: var(--bg-main);
  min-width: 0;
}

.chat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 14px;
  border-bottom: 1px solid var(--c-border);
  background: var(--bg-panel);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.header-emoji {
  font-size: 20px;
}

.header-titles {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.header-topic {
  font-size: 0.88rem;
  font-weight: 600;
  color: var(--c-text-main);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.header-assistant {
  font-size: 0.7rem;
  color: var(--c-text-muted);
}

.header-right {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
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
  transition: all 0.15s ease;
}

.icon-btn:hover:not(:disabled) {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.icon-btn:disabled {
  opacity: 0.4;
  cursor: default;
}

.icon-btn .material-symbols-outlined {
  font-size: 18px;
}

.messages-container {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.chat-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  color: var(--c-text-muted);
  font-size: 0.85rem;
}

.empty-icon {
  font-size: 42px;
  opacity: 0.5;
}

.empty-emoji {
  font-size: 42px;
}

.empty-name {
  font-size: 1rem;
  font-weight: 600;
  color: var(--c-text-main);
}

.empty-desc {
  max-width: 420px;
  text-align: center;
  line-height: 1.6;
}

.context-clear-divider {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--c-text-muted);
  font-size: 0.72rem;
  margin: 4px 0;
}

.context-clear-divider::before,
.context-clear-divider::after {
  content: '';
  flex: 1;
  height: 1px;
  background: var(--c-border);
}

.compact-divider {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 4px 0;
}

.compact-line {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--c-text-muted);
  font-size: 0.72rem;
  cursor: pointer;
  user-select: none;
}

.compact-line:hover {
  color: var(--c-primary);
}

.compact-line::before,
.compact-line::after {
  content: '';
  flex: 1;
  height: 1px;
  background: var(--c-border);
}

.compact-line .material-symbols-outlined {
  font-size: 14px;
}

.compact-summary {
  margin: 0 24px;
  padding: 10px 12px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  color: var(--c-text-muted);
  font-size: 0.78rem;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}

.icon-btn.spinning .material-symbols-outlined {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

.message {
  display: flex;
  gap: 10px;
}

.message-avatar {
  width: 30px;
  height: 30px;
  border-radius: 6px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  font-size: 16px;
}

.message-avatar .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-text-muted);
}

.message.user .message-avatar {
  border-color: var(--c-primary);
}

.message-body {
  flex: 1;
  min-width: 0;
}

.message-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}

.role-name {
  font-size: 0.75rem;
  font-weight: 600;
  color: var(--c-text-main);
}

.message-time {
  font-size: 0.68rem;
  color: var(--c-text-muted);
}

.streaming-indicator {
  display: inline-flex;
  gap: 3px;
}

.streaming-indicator .dot {
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: var(--c-primary);
  animation: pulse-dot 1.2s ease-in-out infinite;
}

.streaming-indicator .dot:nth-child(2) { animation-delay: 0.2s; }
.streaming-indicator .dot:nth-child(3) { animation-delay: 0.4s; }

@keyframes pulse-dot {
  0%, 100% { opacity: 0.3; }
  50% { opacity: 1; }
}

.message-body :deep(.message-actions) {
  opacity: 0;
  transition: opacity 0.15s ease;
  margin-top: 4px;
}

.message:hover .message-body :deep(.message-actions) {
  opacity: 1;
}

.error-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 14px;
  background: rgba(255, 62, 62, 0.1);
  color: var(--c-alert);
  font-size: 0.8rem;
}

.error-bar .material-symbols-outlined {
  font-size: 16px;
}

.approval-inline {
  padding: 8px 14px 0;
}

.approval-expand-enter-active,
.approval-expand-leave-active {
  transition: all 0.2s ease;
}

.approval-expand-enter-from,
.approval-expand-leave-to {
  opacity: 0;
  transform: translateY(8px);
}

/* 输入区样式在 ChatInputbar.vue 内，这里只补边框 */
:deep(.input-area) {
  border-top: 1px solid var(--c-border);
}
</style>
