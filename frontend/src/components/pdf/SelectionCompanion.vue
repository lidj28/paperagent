<script setup lang="ts">
/**
 * SelectionCompanion - 选区速答伴随窗口
 *
 * 在 PDF 阅读器上就地回答选中内容（解释/翻译/总结/联网搜索），不打断主对话：
 * 临时消息仅转入对话时存档。启用研究方向后，速答会在本机提取关键词指纹。
 *
 * 渲染完全复用聊天体系（MessageContent → 思考块/工具块/Markdown/代码/公式），
 * 消息挂在一个虚拟 session（quickask-*）下，关闭时清理。
 */
import { ref, reactive, computed, onMounted, onBeforeUnmount, nextTick, watch } from 'vue'
import { useProvidersStore } from '@/stores/providers'
import { useMessagesStore } from '@/stores/messages'
import { createChatStream } from '@/composables/useChatStream'
import {
  streamQuickAsk,
  attachQuickAsk,
  type ChatEvent,
  type SelectionContext,
  type QuickAskAction,
} from '@/api/pdfChat'
import MessageContent from '@/components/chat/message/MessageContent.vue'
import { createTextBlock, type Message } from '@/types/message'

const props = defineProps<{
  sessionId: string
  /** 选中的原文与位置 */
  selection: SelectionContext
  /** 选区在视口中的矩形，用于决定窗口初始位置 */
  anchor?: { left: number; top: number; right: number; bottom: number } | null
  /** 打开时立即执行的动作 */
  action?: QuickAskAction
  /** 当前正在看的对话线程（用于"加入当前对话"） */
  currentThreadId?: string | null
}>()

const emit = defineEmits<{
  close: []
  /** 已转入对话：threadId 为落地的对话线程 */
  attached: [payload: { threadId: string; created: boolean }]
}>()

const providersStore = useProvidersStore()
const messagesStore = useMessagesStore()

/** 标签页：解释/翻译/总结/搜索各自独立一轮对话，互不覆盖 */
type TabId = Exclude<QuickAskAction, 'ask'>

const TABS: Array<{ id: TabId; label: string; icon: string }> = [
  { id: 'explain', label: '解释', icon: 'psychology' },
  { id: 'translate', label: '翻译', icon: 'translate' },
  { id: 'summarize', label: '总结', icon: 'summarize' },
  { id: 'search', label: '搜索', icon: 'travel_explore' },
]

interface TabState {
  contextUsed?: ChatEvent['context_used']
  /** 虚拟会话：让消息走 store 的块渲染流水线，又不污染任何真实对话 */
  sid: string
  /** 是否已经跑过（懒执行：切到才请求） */
  started: boolean
  streaming: boolean
  error: string | null
  followup: string
  /** 该标签下一次回答是否联网（search 标签后端强制联网） */
  webSearch: boolean
}

const uid = crypto.randomUUID()
const tabs = reactive({} as Record<TabId, TabState>)
for (const t of TABS) {
  tabs[t.id] = {
    sid: `quickask-${uid}-${t.id}`,
    started: false,
    streaming: false,
    error: null,
    followup: '',
    webSearch: t.id === 'search',
  }
}
/** AbortController 不放进响应式对象，避免被 Proxy 包装 */
const controllers: Record<string, AbortController | null> = {}

function initialTab(): TabId {
  const a = props.action
  return a && a !== 'ask' ? a : 'explain'
}

const activeTab = ref<TabId>(initialTab())
const cur = computed(() => tabs[activeTab.value])

const quoteExpanded = ref(false)
const attaching = ref(false)
const attachedHint = ref<string | null>(null)
const bodyRef = ref<HTMLElement | null>(null)
/** 每个标签各自的滚动位置，切回来不跳顶 */
const scrollMemo: Record<string, number> = {}

const messages = computed(() => messagesStore.getMessagesForSession(cur.value.sid))
const modelLabel = computed(() => providersStore.currentModel?.name || providersStore.currentModel?.id || '')
const actionLabel = computed(() => TABS.find(a => a.id === activeTab.value)?.label || '速答')
const lastAssistant = computed(() => [...messages.value].reverse().find(m => m.role === 'assistant'))
const canAttach = computed(() => !attaching.value && !cur.value.streaming
  && lastAssistant.value?.status === 'complete' && !!lastAssistant.value.content.trim())
const quoteText = computed(() => (props.selection.text || '').trim())
const quoteContext = computed(() => {
  const source = props.selection.context
  if (!source) return null
  const used = cur.value.contextUsed
  // 旧后端或仍在生成时，只把相邻原文作为预览，不声称已发送。
  if (!used) return { ...source, label: '同页原文预览' }
  const { before, after } = used
  return {
    before: before ? Array.from(source.before.trim()).slice(-before).join('') : '',
    after: Array.from(source.after.trim()).slice(0, after).join(''),
    label: before || after ? `本轮前文 ${before} 字 · 后文 ${after} 字` : '本轮仅选区原文',
  }
})
const pageLabel = computed(() =>
  props.selection.page != null ? `第 ${(props.selection.page ?? 0) + 1} 页` : ''
)


// ==================== 窗口位置与尺寸 ====================

const SIZE_KEY = 'pdf-companion-size'
const POS_KEY = 'pdf-companion-pos'
const MIN_W = 320
const MIN_H = 240
const EDGE = 8

function loadSize(): { w: number; h: number } {
  try {
    const raw = localStorage.getItem(SIZE_KEY)
    if (raw) {
      const v = JSON.parse(raw)
      if (v?.w && v?.h) return { w: Math.max(MIN_W, v.w), h: Math.max(MIN_H, v.h) }
    }
  } catch {}
  return { w: 420, h: 380 }
}

/** 上次摆放的位置：夹回视口内再用，没有记录就返回 null 交给首次定位 */
function loadPos(w: number, h: number): { x: number; y: number } | null {
  try {
    const raw = localStorage.getItem(POS_KEY)
    if (!raw) return null
    const v = JSON.parse(raw)
    if (typeof v?.x !== 'number' || typeof v?.y !== 'number') return null
    return {
      x: Math.min(Math.max(EDGE, v.x), Math.max(EDGE, window.innerWidth - w - EDGE)),
      y: Math.min(Math.max(EDGE, v.y), Math.max(EDGE, window.innerHeight - h - EDGE)),
    }
  } catch {
    return null
  }
}

const size = ref(loadSize())
const pos = ref({ x: 80, y: 80 })

function savePos() {
  try { localStorage.setItem(POS_KEY, JSON.stringify(pos.value)) } catch {}
}

function saveSize() {
  try { localStorage.setItem(SIZE_KEY, JSON.stringify(size.value)) } catch {}
}

/** 首次打开（没有历史位置时）才贴着选区放：放不下就翻到上方/贴边，留 12px 视口边距 */
function placeNearAnchor() {
  const margin = 12
  const vw = window.innerWidth
  const vh = window.innerHeight
  const a = props.anchor
  let x = vw - size.value.w - margin
  let y = margin

  if (a) {
    x = a.left + (a.right - a.left) / 2 - size.value.w / 2
    y = a.bottom + 12
    if (y + size.value.h > vh - margin) {
      const above = a.top - 12 - size.value.h
      y = above >= margin ? above : Math.max(margin, vh - size.value.h - margin)
    }
  }
  pos.value = {
    x: Math.min(Math.max(margin, x), Math.max(margin, vw - size.value.w - margin)),
    y: Math.min(Math.max(margin, y), Math.max(margin, vh - size.value.h - margin)),
  }
}

/** 打开时的落位：优先沿用上次拖到的位置，没有才贴选区 */
function restorePlacement() {
  const saved = loadPos(size.value.w, size.value.h)
  if (saved) pos.value = saved
  else placeNearAnchor()
}

/** 视口变小后别把窗口留在屏幕外 */
function clampIntoViewport() {
  size.value = {
    w: Math.max(MIN_W, Math.min(size.value.w, window.innerWidth - EDGE * 2)),
    h: Math.max(MIN_H, Math.min(size.value.h, window.innerHeight - EDGE * 2)),
  }
  pos.value = {
    x: Math.min(Math.max(EDGE, pos.value.x), Math.max(EDGE, window.innerWidth - size.value.w - EDGE)),
    y: Math.min(Math.max(EDGE, pos.value.y), Math.max(EDGE, window.innerHeight - size.value.h - EDGE)),
  }
}

let dragOffset = { x: 0, y: 0 }

function onDragStart(e: PointerEvent) {
  if ((e.target as HTMLElement).closest('button')) return
  dragOffset = { x: e.clientX - pos.value.x, y: e.clientY - pos.value.y }
  window.addEventListener('pointermove', onDragMove)
  window.addEventListener('pointerup', onDragEnd)
  e.preventDefault()
}

function onDragMove(e: PointerEvent) {
  const margin = 8
  pos.value = {
    x: Math.min(Math.max(margin, e.clientX - dragOffset.x), window.innerWidth - size.value.w - margin),
    y: Math.min(Math.max(margin, e.clientY - dragOffset.y), window.innerHeight - 40),
  }
}

function onDragEnd() {
  window.removeEventListener('pointermove', onDragMove)
  window.removeEventListener('pointerup', onDragEnd)
  savePos()
}

/** 八向缩放：dir 由 n/s/e/w 组合而成 */
type ResizeDir = 'n' | 's' | 'e' | 'w' | 'ne' | 'nw' | 'se' | 'sw'

const RESIZE_HANDLES: Array<{ dir: ResizeDir }> = [
  { dir: 'n' }, { dir: 's' }, { dir: 'e' }, { dir: 'w' },
  { dir: 'ne' }, { dir: 'nw' }, { dir: 'se' }, { dir: 'sw' },
]

let resizeDir: ResizeDir = 'se'
let resizeStart = { x: 0, y: 0, w: 0, h: 0, px: 0, py: 0 }

function onResizeStart(e: PointerEvent, dir: ResizeDir) {
  resizeDir = dir
  resizeStart = {
    x: e.clientX,
    y: e.clientY,
    w: size.value.w,
    h: size.value.h,
    px: pos.value.x,
    py: pos.value.y,
  }
  window.addEventListener('pointermove', onResizeMove)
  window.addEventListener('pointerup', onResizeEnd)
  e.preventDefault()
  e.stopPropagation()
}

function onResizeMove(e: PointerEvent) {
  const dx = e.clientX - resizeStart.x
  const dy = e.clientY - resizeStart.y
  let w = resizeStart.w
  let h = resizeStart.h
  let x = resizeStart.px
  let y = resizeStart.py

  if (resizeDir.includes('e')) {
    w = Math.max(MIN_W, Math.min(resizeStart.w + dx, window.innerWidth - resizeStart.px - EDGE))
  }
  if (resizeDir.includes('w')) {
    const right = resizeStart.px + resizeStart.w
    w = Math.max(MIN_W, Math.min(resizeStart.w - dx, right - EDGE))
    x = right - w
  }
  if (resizeDir.includes('s')) {
    h = Math.max(MIN_H, Math.min(resizeStart.h + dy, window.innerHeight - resizeStart.py - EDGE))
  }
  if (resizeDir.includes('n')) {
    const bottom = resizeStart.py + resizeStart.h
    h = Math.max(MIN_H, Math.min(resizeStart.h - dy, bottom - EDGE))
    y = bottom - h
  }

  size.value = { w, h }
  pos.value = { x, y }
}

function onResizeEnd() {
  window.removeEventListener('pointermove', onResizeMove)
  window.removeEventListener('pointerup', onResizeEnd)
  saveSize()
  savePos()
}

// ==================== 速答流式 ====================

function providerConfig() {
  const provider = providersStore.currentProvider
  const model = providersStore.currentModel
  if (!provider) return undefined
  return {
    providerType: model?.endpointType === 'openai-response' ? 'openai-response' : provider.type,
    apiHost: provider.apiHost,
    apiKey: provider.apiKey,
    modelId: model?.id,
  }
}

/** 追问与转入对话都只使用已完整收到的问答对。 */
function completedPairs(tab: TabId) {
  const list = messagesStore.getMessagesForSession(tabs[tab].sid)
  const pairs: Array<[Message, Message]> = []
  for (let i = 1; i < list.length; i++) {
    const user = list[i - 1]
    const answer = list[i]
    if (user.role === 'user' && answer.role === 'assistant'
      && answer.status === 'complete' && answer.content.trim()) pairs.push([user, answer])
  }
  return pairs
}

/**
 * 在指定标签里跑一轮：action 为 'ask' 时是该标签内的追问，
 * 否则是该标签自身的动作（解释/翻译/总结/搜索）。
 */
async function run(tab: TabId, action: QuickAskAction, followup?: string) {
  const state = tabs[tab]
  if (state.streaming) return
  state.started = true
  state.contextUsed = undefined
  state.error = null
  attachedHint.value = null

  if (quoteText.value.length > 12000) {
    state.error = '选区超过 12,000 字，请缩小范围或引用到正式对话。'
    return
  }
  const history = action === 'ask'
    ? completedPairs(tab).slice(-2).flat().map(m => ({ role: m.role, content: m.content.slice(0, 600) }))
    : undefined
  const userText = action === 'ask'
    ? (followup || '')
    : `${TABS.find(a => a.id === tab)?.label || '速答'}选中的内容`

  const sid = state.sid
  messagesStore.addMessage({
    id: crypto.randomUUID(),
    sessionId: sid,
    role: 'user',
    content: userText,
    blocks: [createTextBlock(userText)],
    status: 'complete',
    createdAt: new Date().toISOString(),
  })

  const assistantId = crypto.randomUUID()
  messagesStore.addMessage({
    id: assistantId,
    sessionId: sid,
    role: 'assistant',
    content: '',
    blocks: [],
    status: 'streaming',
    createdAt: new Date().toISOString(),
  })
  if (tab === activeTab.value) scrollToBottom()

  let done = false
  const stream = createChatStream(assistantId, {
    onDone: () => { done = true },
    onEvent: (event) => {
      if (event.type === 'error') {
        state.error = (event.content as string) || '速答失败'
        messagesStore.setMessageStatus(assistantId, 'error')
        return true
      }
      return false
    },
  })

  state.streaming = true
  const controller = new AbortController()
  controllers[tab] = controller
  try {
    const generator = streamQuickAsk(
      props.sessionId,
      {
        action,
        text: quoteText.value,
        context: props.selection.context,
        page: props.selection.page != null ? (props.selection.page ?? 0) + 1 : undefined,
        message: followup,
        history,
        providerConfig: providerConfig(),
        webSearch: state.webSearch,
      },
      controller.signal,
    )
    for await (const event of generator) {
      if (controller.signal.aborted || controllers[tab] !== controller) break
      if (event.type === 'done') state.contextUsed = event.context_used
      stream.handle(event)
      if (event.type === 'error' || done) break
    }
  } catch (e) {
    if (controllers[tab] === controller && (e as Error).name !== 'AbortError') {
      state.error = (e as Error).message || '请求失败'
    }
  } finally {
    if (!done) {
      messagesStore.setMessageStatus(assistantId, 'error')
      if (controllers[tab] === controller && !state.error) {
        state.error = controller.signal.aborted ? '已停止生成' : '回答中断，请重试。'
      }
    }
    stream.finish()
    // 旧请求的 finally 不能覆盖同标签中刚启动的新请求。
    if (controllers[tab] === controller) {
      state.streaming = false
      controllers[tab] = null
      if (tab === activeTab.value) scrollToBottom()
    }
  }
}

/** 切标签：记住上一个标签的滚动位置，首次进入才发请求 */
function switchTab(id: TabId) {
  if (id === activeTab.value) return
  if (bodyRef.value) scrollMemo[activeTab.value] = bodyRef.value.scrollTop
  activeTab.value = id
  attachedHint.value = null
  if (!tabs[id].started) {
    run(id, id)
  } else {
    nextTick(() => {
      if (bodyRef.value) bodyRef.value.scrollTop = scrollMemo[id] ?? bodyRef.value.scrollHeight
    })
  }
}

function stop() {
  controllers[activeTab.value]?.abort()
}

function sendFollowup() {
  const text = cur.value.followup.trim()
  if (!text || cur.value.streaming) return
  cur.value.followup = ''
  run(activeTab.value, 'ask', text)
}

/** 重跑当前标签的最后一次动作：先删掉上一轮问答，避免窗口里堆重复内容 */
function retry() {
  const tab = activeTab.value
  if (tabs[tab].streaming) return
  const list = messages.value
  const lastUser = [...list].reverse().find(m => m.role === 'user')
  const lastAsst = [...list].reverse().find(m => m.role === 'assistant')
  const followup = lastUser && lastUser.content !== `${actionLabel.value}选中的内容`
    ? lastUser.content
    : undefined
  if (lastAsst) messagesStore.deleteMessage(lastAsst.id)
  if (lastUser) messagesStore.deleteMessage(lastUser.id)
  run(tab, followup ? 'ask' : tab, followup)
}


async function copyAnswer() {
  const content = lastAssistant.value?.content || ''
  if (!content) return
  try {
    await navigator.clipboard.writeText(content)
    attachedHint.value = '已复制回答'
    setTimeout(() => { attachedHint.value = null }, 1500)
  } catch {}
}

function scrollToBottom() {
  nextTick(() => {
    const el = bodyRef.value
    if (el) el.scrollTop = el.scrollHeight
  })
}

// 跟随合帧后实际显示的内容，读者向上滚动时保留阅读位置。
watch(() => lastAssistant.value?.content, () => {
  const el = bodyRef.value
  if (el && el.scrollHeight - el.scrollTop - el.clientHeight < 48) scrollToBottom()
})

// ==================== 转入正式对话 ====================

/** 一次请求转入全部已完成问答，保留首轮原文。 */
async function attach(toCurrent: boolean) {
  if (!canAttach.value) return
  const tab = activeTab.value
  const state = tabs[tab]
  const selection = props.selection
  const [first, ...followups] = completedPairs(tab).map(([user, answer]) => ({
    question: user.content, answer: answer.content, blocks: answer.blocks,
  }))
  if (!first) return

  attaching.value = true
  state.error = null
  try {
    const res = await attachQuickAsk(props.sessionId, {
      ...first,
      followups,
      selection,
      threadId: toCurrent ? props.currentThreadId : undefined,
      title: `${actionLabel.value}：${quoteText.value.slice(0, 14)}`,
    })
    if (props.selection === selection && activeTab.value === tab) {
      emit('attached', { threadId: res.thread_id, created: res.created })
    }
  } catch (e) {
    if (props.selection === selection) state.error = (e as Error).message || '转入对话失败'
  } finally {
    attaching.value = false
  }
}

// ==================== 生命周期 ====================

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    e.stopPropagation()
    emit('close')
  }
}

onMounted(() => {
  restorePlacement()
  clampIntoViewport()
  window.addEventListener('keydown', onKeydown)
  window.addEventListener('resize', clampIntoViewport)
  run(activeTab.value, activeTab.value)
})

onBeforeUnmount(() => {
  for (const t of TABS) {
    controllers[t.id]?.abort()
    messagesStore.clearSessionMessages(tabs[t.id].sid)
  }
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('resize', clampIntoViewport)
  window.removeEventListener('pointermove', onDragMove)
  window.removeEventListener('pointerup', onDragEnd)
  window.removeEventListener('pointermove', onResizeMove)
  window.removeEventListener('pointerup', onResizeEnd)
})

// 选区变了（用户又选了一段并点动作）：所有标签作废重开，但窗口留在原地不动
watch([
  () => props.sessionId,
  () => props.selection.page,
  () => props.selection.text,
  () => props.selection.context?.before,
  () => props.selection.context?.after,
  () => props.selection.highlightRects?.[0]?.top,
  () => props.selection.highlightRects?.[0]?.left,
], () => {
  quoteExpanded.value = false
  for (const tab of TABS) {
    controllers[tab.id]?.abort()
    controllers[tab.id] = null
    messagesStore.clearSessionMessages(tabs[tab.id].sid)
    const s = tabs[tab.id]
    s.started = false
    s.contextUsed = undefined
    s.streaming = false
    s.error = null
    s.followup = ''
    s.webSearch = tab.id === 'search'
    delete scrollMemo[tab.id]
  }
  activeTab.value = initialTab()
  run(activeTab.value, activeTab.value)
})

// 同一段选区上点了另一个动作：切到对应标签（已有结果则直接复用）
watch(() => props.action, (a) => {
  if (a && a !== 'ask') switchTab(a)
})

</script>

<template>
  <Teleport to="body">
    <div
      class="companion"
      :style="{
        left: `${pos.x}px`,
        top: `${pos.y}px`,
        width: `${size.w}px`,
        height: `${size.h}px`,
      }"
    >
      <!-- 标题栏（拖拽区） -->
      <div class="cmp-header" @pointerdown="onDragStart">
        <span class="material-symbols-outlined hdr-icon">
          {{ TABS.find(a => a.id === activeTab)?.icon || 'auto_awesome' }}
        </span>
        <span class="hdr-title">{{ actionLabel }}</span>
        <span v-if="pageLabel" class="hdr-page">{{ pageLabel }}</span>
        <span v-if="modelLabel" class="hdr-model" :title="modelLabel">{{ modelLabel }}</span>
        <div class="hdr-spacer" />
        <router-link class="icon-btn" title="管理自动研究方向" aria-label="管理自动研究方向"
          :to="{name:'papers',query:{tab:'research',view:'automatic'}}" @pointerdown.stop>
          <span class="material-symbols-outlined">manage_search</span>
        </router-link>
        <button class="icon-btn" title="关闭 (Esc)" @click="emit('close')">
          <span class="material-symbols-outlined">close</span>
        </button>
      </div>

      <!-- 引用原文 -->
      <div class="cmp-quote" :class="{ expanded: quoteExpanded }"
        role="button" tabindex="0" :aria-expanded="quoteExpanded"
        @click="quoteExpanded = !quoteExpanded"
        @keydown.enter.prevent="quoteExpanded = !quoteExpanded"
        @keydown.space.prevent="quoteExpanded = !quoteExpanded"
        :title="quoteExpanded ? '收起原文' : (quoteContext?.label || '查看原文')">
        <span class="material-symbols-outlined quote-icon">format_quote</span>
        <span class="quote-text">
          <template v-if="quoteExpanded && quoteContext">
            <span class="quote-scope">{{ quoteContext.label }}</span>
            {{ quoteContext.before }} <strong>{{ quoteText }}</strong> {{ quoteContext.after }}
          </template>
          <template v-else>{{ quoteText }}</template>
        </span>
        <span class="material-symbols-outlined quote-toggle">
          {{ quoteExpanded ? 'unfold_less' : 'unfold_more' }}
        </span>
      </div>

      <!-- 标签页：每个动作一份独立结果 -->
      <div class="cmp-tabs">
        <button
          v-for="a in TABS"
          :key="a.id"
          class="cmp-tab"
          :class="{ active: activeTab === a.id }"
          :title="a.label"
          @click="switchTab(a.id)"
        >
          <span class="material-symbols-outlined">{{ a.icon }}</span>
          <span class="tab-label">{{ a.label }}</span>
          <span v-if="tabs[a.id].streaming" class="tab-dot" />
        </button>
      </div>

      <!-- 对话体 -->
      <div ref="bodyRef" class="cmp-body">
        <div
          v-for="m in messages"
          :key="m.id"
          class="cmp-msg"
          :class="m.role"
        >
          <MessageContent :message="m" />
          <div v-if="m.status === 'streaming' && !m.content && !m.blocks?.length" class="typing">
            <span /><span /><span />
          </div>
        </div>

        <div v-if="cur.error" class="cmp-error">
          <span class="material-symbols-outlined">error</span>
          {{ cur.error }}
        </div>
      </div>

      <!-- 追问 -->
      <div class="cmp-input">
        <textarea
          v-model="cur.followup"
          maxlength="2000"
          class="followup"
          rows="1"
          :placeholder="`在「${actionLabel}」里继续追问…`"
          @keydown.enter.exact.prevent="sendFollowup"
        />
        <button
          v-if="cur.streaming"
          class="icon-btn stop"
          title="停止生成"
          @click="stop"
        >
          <span class="material-symbols-outlined">stop_circle</span>
        </button>
        <button
          v-else
          class="icon-btn send"
          :disabled="!cur.followup.trim()"
          title="发送 (Enter)"
          @click="sendFollowup"
        >
          <span class="material-symbols-outlined">arrow_upward</span>
        </button>
      </div>

      <!-- 底栏 -->
      <div class="cmp-footer">
        <button
          class="foot-btn"
          :class="{ on: cur.webSearch }"
          title="下一次回答启用联网搜索"
          @click="cur.webSearch = !cur.webSearch"
        >
          <span class="material-symbols-outlined">travel_explore</span>
          联网
        </button>
        <button class="foot-btn" :disabled="cur.streaming || !lastAssistant" title="重新生成" @click="retry">
          <span class="material-symbols-outlined">refresh</span>
          重试
        </button>
        <button class="foot-btn" :disabled="!lastAssistant?.content" title="复制回答" @click="copyAnswer">
          <span class="material-symbols-outlined">content_copy</span>
          复制
        </button>
        <div class="foot-spacer" />
        <span v-if="attachedHint" class="foot-hint">{{ attachedHint }}</span>
        <button
          v-if="currentThreadId"
          class="foot-btn"
          :disabled="!canAttach"
          title="把当前标签的问答追加到当前对话"
          @click="attach(true)"
        >
          <span class="material-symbols-outlined">playlist_add</span>
          加入当前
        </button>
        <button
          class="foot-btn primary"
          :disabled="!canAttach"
          title="用当前标签的问答新建一个对话"
          @click="attach(false)"
        >
          <span class="material-symbols-outlined">add_comment</span>
          转入新对话
        </button>
      </div>

      <!-- 八向缩放：四边 + 四角 -->
      <div
        v-for="h in RESIZE_HANDLES"
        :key="h.dir"
        class="rz"
        :class="`rz-${h.dir}`"
        @pointerdown="onResizeStart($event, h.dir)"
      />
      <div class="cmp-grip">
        <span class="material-symbols-outlined">drag_handle</span>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.companion {
  position: fixed;
  z-index: 3000;
  display: flex;
  flex-direction: column;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 14px;
  box-shadow: 0 18px 48px rgba(0, 0, 0, 0.45), 0 0 0 1px rgba(0, 242, 255, 0.06);
  overflow: hidden;
  animation: cmp-in 0.16s ease-out;
}

@keyframes cmp-in {
  from { opacity: 0; transform: translateY(-6px) scale(0.98); }
  to { opacity: 1; transform: none; }
}

/* 标题栏 */
.cmp-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 8px 8px 12px;
  border-bottom: 1px solid var(--c-border);
  background: var(--bg-panel);
  cursor: grab;
  user-select: none;
  flex-shrink: 0;
}

.cmp-header:active { cursor: grabbing; }

.hdr-icon {
  font-size: 18px;
  color: var(--c-primary);
}

.hdr-title {
  font-size: 0.85rem;
  font-weight: 600;
  color: var(--c-text-main);
}

.hdr-page,
.hdr-model {
  font-size: 0.68rem;
  color: var(--c-text-muted);
  padding: 1px 6px;
  border-radius: 5px;
  background: rgba(127, 127, 127, 0.12);
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.hdr-spacer { flex: 1; }

.icon-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease;
  flex-shrink: 0;
}

.icon-btn:hover:not(:disabled) {
  background: rgba(127, 127, 127, 0.16);
  color: var(--c-text-main);
}

.icon-btn:disabled { opacity: 0.35; cursor: not-allowed; }
.icon-btn .material-symbols-outlined { font-size: 18px; }
.icon-btn.send { color: var(--c-primary); }
.icon-btn.stop { color: var(--c-alert); }

/* 引用原文 */
.cmp-quote {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  padding: 8px 10px 8px 12px;
  border-bottom: 1px solid var(--c-border);
  border-left: 3px solid var(--c-primary);
  background: var(--c-primary-dim);
  font-size: 0.75rem;
  line-height: 1.5;
  color: var(--c-text-muted);
  cursor: pointer;
  flex-shrink: 0;
}

.quote-icon,
.quote-toggle {
  font-size: 15px;
  opacity: 0.6;
  flex-shrink: 0;
}

.quote-text {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.quote-scope {
  display: block;
  margin-bottom: 3px;
  color: var(--c-primary);
  font-size: 0.7rem;
}

.quote-text strong { color: var(--c-text-main); }

.cmp-quote.expanded .quote-text {
  -webkit-line-clamp: unset;
  line-clamp: unset;
  max-height: 120px;
  overflow-y: auto;
}

/* 标签页 */
.cmp-tabs {
  display: flex;
  border-bottom: 1px solid var(--c-border);
  background: var(--bg-panel);
  flex-shrink: 0;
}

.cmp-tab {
  flex: 1;
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  padding: 7px 4px;
  border: none;
  background: transparent;
  color: var(--c-text-muted);
  font-size: 0.72rem;
  cursor: pointer;
  transition: color 0.15s ease, background 0.15s ease;
}

.cmp-tab .material-symbols-outlined { font-size: 15px; }

.cmp-tab:hover:not(.active) {
  background: rgba(127, 127, 127, 0.1);
  color: var(--c-text-main);
}

.cmp-tab.active {
  color: var(--c-primary);
  background: var(--c-primary-soft);
}

.cmp-tab.active::after {
  content: '';
  position: absolute;
  left: 16%;
  right: 16%;
  bottom: 0;
  height: 2px;
  border-radius: 2px 2px 0 0;
  background: var(--c-primary);
}

.tab-dot {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--c-primary);
  animation: tab-pulse 1s infinite ease-in-out;
}

@keyframes tab-pulse {
  0%, 100% { opacity: 0.25; }
  50% { opacity: 1; }
}

/* 对话体 */
.cmp-body {
  flex: 1;
  overflow-y: auto;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-height: 0;
}

.cmp-msg.user {
  align-self: flex-end;
  max-width: 85%;
  padding: 6px 10px;
  border-radius: 12px 12px 2px 12px;
  background: var(--c-primary-soft);
  color: var(--c-text-main);
  font-size: 0.8rem;
}

.cmp-msg.assistant {
  align-self: stretch;
}

.typing {
  display: flex;
  gap: 4px;
  padding: 4px 0;
}

.typing span {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--c-primary);
  animation: typing 1s infinite ease-in-out;
}

.typing span:nth-child(2) { animation-delay: 0.15s; }
.typing span:nth-child(3) { animation-delay: 0.3s; }

@keyframes typing {
  0%, 60%, 100% { opacity: 0.25; transform: translateY(0); }
  30% { opacity: 1; transform: translateY(-3px); }
}

.cmp-error {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 8px;
  border-radius: 8px;
  background: rgba(255, 62, 62, 0.12);
  color: var(--c-alert);
  font-size: 0.75rem;
}

.cmp-error .material-symbols-outlined { font-size: 16px; }

/* 追问输入 */
.cmp-input {
  display: flex;
  align-items: flex-end;
  gap: 6px;
  padding: 8px 10px;
  border-top: 1px solid var(--c-border);
  flex-shrink: 0;
}

.followup {
  flex: 1;
  resize: none;
  max-height: 80px;
  padding: 6px 10px;
  border: 1px solid var(--c-border);
  border-radius: 10px;
  background: transparent;
  color: var(--c-text-main);
  font-family: inherit;
  font-size: 0.8rem;
  line-height: 1.5;
  outline: none;
  transition: border-color 0.15s ease;
}

.followup:focus { border-color: var(--c-primary); }

/* 底栏 */
.cmp-footer {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 8px;
  border-top: 1px solid var(--c-border);
  background: var(--bg-panel);
  flex-shrink: 0;
}

.foot-spacer { flex: 1; }

.foot-hint {
  font-size: 0.68rem;
  color: var(--c-secondary);
  margin-right: 4px;
}

.foot-btn {
  display: flex;
  align-items: center;
  gap: 3px;
  padding: 4px 7px;
  border: none;
  border-radius: 7px;
  background: transparent;
  color: var(--c-text-muted);
  font-size: 0.7rem;
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease;
  white-space: nowrap;
}

.foot-btn .material-symbols-outlined { font-size: 15px; }

.foot-btn:hover:not(:disabled):not(.on):not(.primary) {
  background: rgba(127, 127, 127, 0.16);
  color: var(--c-text-main);
}

.foot-btn:disabled { opacity: 0.4; cursor: not-allowed; }

.foot-btn.on {
  color: var(--c-primary);
  background: var(--c-primary-soft);
}

.foot-btn.primary {
  color: var(--c-primary);
  border: 1px solid var(--c-primary);
}

.foot-btn.primary:hover:not(:disabled) {
  background: var(--c-primary-soft);
}

/* 缩放手柄：四边 + 四角，角优先（z-index 更高） */
.rz {
  position: absolute;
  z-index: 2;
  touch-action: none;
}

.rz-n, .rz-s { left: 10px; right: 10px; height: 6px; cursor: ns-resize; }
.rz-n { top: 0; }
.rz-s { bottom: 0; }

.rz-e, .rz-w { top: 10px; bottom: 10px; width: 6px; cursor: ew-resize; }
.rz-e { right: 0; }
.rz-w { left: 0; }

.rz-ne, .rz-nw, .rz-se, .rz-sw {
  width: 14px;
  height: 14px;
  z-index: 3;
}

.rz-ne { top: 0; right: 0; cursor: nesw-resize; }
.rz-nw { top: 0; left: 0; cursor: nwse-resize; }
.rz-se { bottom: 0; right: 0; cursor: nwse-resize; }
.rz-sw { bottom: 0; left: 0; cursor: nesw-resize; }

/* 右下角的视觉提示（不拦事件，由 .rz-se 接管） */
.cmp-grip {
  position: absolute;
  right: 0;
  bottom: 0;
  width: 18px;
  height: 18px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--c-text-muted);
  opacity: 0.5;
  pointer-events: none;
  z-index: 1;
}

.cmp-grip .material-symbols-outlined {
  font-size: 14px;
  transform: rotate(-45deg);
}

.cmp-body::-webkit-scrollbar { width: 6px; }
.cmp-body::-webkit-scrollbar-thumb {
  background: rgba(127, 127, 127, 0.35);
  border-radius: 3px;
}
</style>
