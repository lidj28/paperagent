<script setup lang="ts">
/**
 * PdfChatView - PDF Chat 主视图
 *
 * VSCode 风格布局：ActivityBar + SplitPane(PDF Viewer | Side Panel)
 */
import { ref, computed, onMounted, onActivated, onDeactivated, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

defineOptions({ name: 'PdfChatView' })

import ActivityBar, { type ActivityItem } from '@/components/pdf-chat/layout/ActivityBar.vue'
import SplitPane from '@/components/pdf-chat/layout/SplitPane.vue'
import PanelContainer from '@/components/pdf-chat/layout/PanelContainer.vue'
import PdfViewer from '@/components/pdf/PdfViewer.vue'
import ChatPanel from '@/components/pdf/ChatPanel.vue'
import DocumentList from '@/components/pdf-chat/document/DocumentList.vue'
import PromptTemplatePanel from '@/components/pdf-chat/chat/PromptTemplatePanel.vue'
import AnalysisPanel from '@/components/pdf-chat/analysis/AnalysisPanel.vue'

import { useLayoutStore, type SidePanel } from '@/stores/pdfChatLayout'
import { useMessagesStore } from '@/stores/messages'
import { getSessions, getSession, uploadPdf, renameSession, type SessionInfo, type SessionDetail, type SelectionContext } from '@/api/pdfChat'

const route = useRoute()
const router = useRouter()
const layout = useLayoutStore()
const messagesStore = useMessagesStore()

// ── Data ────────────────────────────────────────────────────────────────────
const loading = ref(true)
const error = ref<string | null>(null)
const sessions = ref<SessionInfo[]>([])
const currentSession = ref<SessionDetail | null>(null)
const currentSessionId = computed(() => route.params.sessionId as string | undefined)
const isViewActive = ref(true)  // KeepAlive 激活状态

const uploading = ref(false)
const isDragOver = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)

// ── Activity Bar Items ──────────────────────────────────────────────────────
const activityItems = computed<ActivityItem[]>(() => [
  { id: 'documents', icon: 'folder_open', label: '文档库' },
  { id: 'chat', icon: 'chat', label: '对话', disabled: !currentSession.value },
  { id: 'analysis', icon: 'auto_awesome', label: 'Agent 分析', disabled: !currentSession.value },
  { id: 'tools', icon: 'build', label: '工具', separator: true },
  { id: 'knowledge', icon: 'library_books', label: '知识库' },
  { id: 'search', icon: 'travel_explore', label: '网络搜索' },
  { id: 'prompts', icon: 'auto_fix_high', label: '提示模板', separator: true },
])

const bottomItems: ActivityItem[] = [
  { id: 'upload', icon: 'upload_file', label: 'Upload PDF' },
]

// ── Panel Visibility ────────────────────────────────────────────────────────
const isPanelOpen = computed(() => layout.sidePanel !== null)

const panelTitle = computed(() => {
  const titles: Record<string, string> = {
    documents: '文档库',
    chat: currentSession.value?.title || '对话',
    analysis: 'Agent 分析',
    tools: '工具',
    knowledge: '知识库',
    search: '网络搜索',
    prompts: '提示模板',
  }
  return titles[layout.sidePanel || ''] || ''
})

const panelIcon = computed(() => {
  const icons: Record<string, string> = {
    documents: 'folder_open',
    chat: 'chat',
    analysis: 'auto_awesome',
    tools: 'build',
    knowledge: 'library_books',
    search: 'travel_explore',
    prompts: 'auto_fix_high',
  }
  return icons[layout.sidePanel || ''] || ''
})

// Wait for the requested PDF to render before restoring an evidence link.
const pendingJump = ref<{ page: number; sessionId: string; excerpt?: string } | null>(null)

/** 把 query.page 收下并清掉：不清的话再次激活会跳回旧页，连点同一锚点也不触发 watch */
function captureQueryPage() {
  if (!route.path.startsWith('/pdf-reader')) return
  const raw = route.query.page
  if (!raw) return
  const page = parseInt(String(raw), 10)
  const sessionId = currentSessionId.value
  const excerpt = typeof route.query.excerpt === 'string' ? route.query.excerpt : undefined
  router.replace({ path: route.path, query: { ...route.query, page: undefined, excerpt: undefined } })
  if (page > 0 && sessionId) pendingJump.value = { page, sessionId, excerpt }
}

watch(() => route.query.page, captureQueryPage)

// ── Lifecycle ───────────────────────────────────────────────────────────────
onMounted(async () => {
  await loadSessions()
  if (currentSessionId.value) {
    captureQueryPage()
    await loadSession(currentSessionId.value)
  } else if (layout.lastSessionId) {
    router.replace(`/pdf-reader/${layout.lastSessionId}`)
  }
  loading.value = false
})

// KeepAlive 重新激活时，恢复路由到最后的 session
onActivated(() => {
  isViewActive.value = true
  captureQueryPage()
  // 如果路由没有 sessionId，但上次有打开的 session，恢复路由
  if (!currentSessionId.value && layout.lastSessionId) {
    router.replace(`/pdf-reader/${layout.lastSessionId}`)
  }
  // 后台刷新 session 列表（不阻塞渲染）
  loadSessions()
})

onDeactivated(() => {
  isViewActive.value = false
})

watch(currentSessionId, async (newId, oldId) => {
  // KeepAlive 场景：导航离开 PdfChatView 时，route.path 不再是 /pdf-reader
  // 此时不要清除 currentSession，保持组件树（含 ChatPanel）存活
  if (!route.path.startsWith('/pdf-reader')) return

  // 切换 session 时保存/恢复引用（每个 session 独立）
  if (newId !== oldId) {
    // Save current quotes to cache before switching
    if (oldId && selectionContexts.value.length > 0) {
      selectionContextsCache.set(oldId, [...selectionContexts.value])
    }
    // Restore quotes from cache for new session, or start fresh
    if (newId && selectionContextsCache.has(newId)) {
      selectionContexts.value = [...selectionContextsCache.get(newId)!]
    } else {
      selectionContexts.value = []
    }
  }

  if (newId) {
    captureQueryPage()
    // 如果已经是同一个 session，不重复加载
    if (currentSession.value?.id === newId) return
    await loadSession(newId)
  } else {
    currentSession.value = null
  }
})

// ── Session Management ──────────────────────────────────────────────────────
async function loadSessions() {
  try {
    const result = await getSessions(50)
    sessions.value = result.sessions
  } catch (e) {
    console.error('Failed to load sessions:', e)
  }
}

async function loadSession(sessionId: string) {
  try {
    const result = await getSession(sessionId)
    currentSession.value = result.session
    layout.lastSessionId = sessionId
    // 自动切换到 chat 面板
    layout.sidePanel = 'chat'
  } catch (e) {
    error.value = 'Session not found'
    currentSession.value = null
  }
}

function selectSession(session: SessionInfo) {
  router.push(`/pdf-reader/${session.id}`)
}

function handleDocumentDeleted(documentId: string) {
  sessions.value = sessions.value.filter(s => s.id !== documentId)
  // Clean up cached quotes for deleted document
  selectionContextsCache.delete(documentId)
  if (currentSessionId.value === documentId) {
    router.push('/pdf-reader')
  }
}

async function handleDocumentRename(documentId: string, newTitle: string) {
  try {
    await renameSession(documentId, newTitle)
    // 更新本地数据
    const session = sessions.value.find(s => s.id === documentId)
    if (session) {
      session.title = newTitle
    }
    if (currentSession.value?.id === documentId) {
      currentSession.value.title = newTitle
    }
  } catch (e) {
    error.value = '重命名失败'
  }
}

// ── Activity Bar Handling ───────────────────────────────────────────────────
function handleActivitySelect(id: string) {
  if (id === 'upload') {
    triggerUpload()
    return
  }
  layout.togglePanel(id as SidePanel)
}

// ── File Upload ─────────────────────────────────────────────────────────────
function triggerUpload() {
  fileInput.value?.click()
}

async function handleFileUpload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  await processUpload(file)
  input.value = ''
}

async function processUpload(file: File) {
  if (!file.name.toLowerCase().endsWith('.pdf')) {
    error.value = 'Only PDF files are supported'
    return
  }

  uploading.value = true
  try {
    const result = await uploadPdf(file)
    // Navigate immediately to new session for faster UX
    router.push(`/pdf-reader/${result.session_id}`)
    // Refresh sessions list in background (non-blocking)
    loadSessions()
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Upload failed'
  } finally {
    uploading.value = false
  }
}

// ── Drag & Drop ─────────────────────────────────────────────────────────────
function handleDragOver(e: DragEvent) {
  e.preventDefault()
  isDragOver.value = true
}

function handleDragLeave(e: DragEvent) {
  e.preventDefault()
  isDragOver.value = false
}

async function handleDrop(e: DragEvent) {
  e.preventDefault()
  isDragOver.value = false
  const files = e.dataTransfer?.files
  if (files && files.length > 0) {
    await processUpload(files[0])
  }
}

// ── Quick Actions from PDF Viewer ──────────────────────────────────────────
const pendingPrompt = ref<string | null>(null)
const selectionContexts = ref<SelectionContext[]>([])
const pdfViewerRef = ref<InstanceType<typeof PdfViewer> | null>(null)

// ── Quote/Selection Persistence per Session ─────────────────────────────────
// Cache selectionContexts per session_id so they persist when switching sessions
const selectionContextsCache = new Map<string, SelectionContext[]>()

function handleQuickAction(_type: string, prompt?: string) {
  if (!prompt || !currentSession.value) return
  // Switch to chat panel and set the prompt
  layout.sidePanel = 'chat'
  pendingPrompt.value = prompt
}

function handleSelectionChange(selection: SelectionContext | null) {
  if (selection) {
    // Deduplicate: skip if same text on same page already quoted
    const isDuplicate = selectionContexts.value.some(
      ctx => ctx.text === selection.text && ctx.page === selection.page
    )
    if (!isDuplicate) {
      selectionContexts.value = [...selectionContexts.value, selection]
      // Update cache for current session
      if (currentSessionId.value) {
        selectionContextsCache.set(currentSessionId.value, [...selectionContexts.value])
      }
    }
  }
}

function handleRemoveSelection(index: number) {
  selectionContexts.value = selectionContexts.value.filter((_, i) => i !== index)
  // Update cache for current session
  if (currentSessionId.value) {
    if (selectionContexts.value.length > 0) {
      selectionContextsCache.set(currentSessionId.value, [...selectionContexts.value])
    } else {
      selectionContextsCache.delete(currentSessionId.value)
    }
  }
}

function handleClearSelections() {
  selectionContexts.value = []
  // Also clear from cache for current session
  if (currentSessionId.value) {
    selectionContextsCache.delete(currentSessionId.value)
  }
}

function handleUpdateSelection(index: number, text: string) {
  const updated = [...selectionContexts.value]
  if (updated[index]) {
    updated[index] = { ...updated[index], text }
    selectionContexts.value = updated
    // Update cache for current session
    if (currentSessionId.value) {
      selectionContextsCache.set(currentSessionId.value, [...selectionContexts.value])
    }
  }
}

function handleLocateSelection(ctx: SelectionContext) {
  if (ctx.page == null) return
  pdfViewerRef.value?.scrollToHighlight(ctx.page, ctx.highlightRects, ctx.captureScale)
}

function handleAddQuote(ctx: SelectionContext) {
  // Deduplicate: skip if same text already quoted
  const isDuplicate = selectionContexts.value.some(
    existing => existing.text === ctx.text && existing.elementType === 'message_quote'
  )
  if (!isDuplicate) {
    selectionContexts.value = [...selectionContexts.value, ctx]
    if (currentSessionId.value) {
      selectionContextsCache.set(currentSessionId.value, [...selectionContexts.value])
    }
  }
}

// ── History Highlights ──────────────────────────────────────────────────────
const showHistoryHighlights = ref(false)

const historyHighlights = computed<SelectionContext[]>(() => {
  if (!showHistoryHighlights.value || !currentSessionId.value) return []
  const msgs = messagesStore.getMessagesForSession(currentSessionId.value)
  const result: SelectionContext[] = []
  for (const msg of msgs) {
    if (msg.role !== 'user' || !msg.selections) continue
    for (const sel of msg.selections) {
      if (sel.highlightRects && sel.highlightRects.length > 0) {
        result.push(sel as SelectionContext)
      }
    }
  }
  return result
})

function handleToggleHistoryHighlights() {
  showHistoryHighlights.value = !showHistoryHighlights.value
}

// ── Prompt Template Selection ───────────────────────────────────────────────
function handlePromptTemplateUse(prompt: string) {
  if (!currentSession.value) return
  layout.sidePanel = 'chat'
  pendingPrompt.value = prompt
}
</script>

<template>
  <div
    class="pdf-chat-layout"
    :class="{ 'drag-over': isDragOver }"
    @dragover="handleDragOver"
    @dragleave="handleDragLeave"
    @drop="handleDrop"
  >
    <!-- Hidden file input -->
    <input
      ref="fileInput"
      type="file"
      accept=".pdf"
      style="display: none;"
      @change="handleFileUpload"
    />

    <!-- Left Activity Bar -->
    <ActivityBar
      :items="activityItems"
      :active-id="layout.sidePanel"
      position="left"
      @select="handleActivitySelect"
    />

    <!-- Bottom actions in activity bar area -->
    <div class="activity-bottom">
      <button
        v-for="item in bottomItems"
        :key="item.id"
        class="bottom-btn"
        :title="item.label"
        :disabled="uploading"
        @click="handleActivitySelect(item.id)"
      >
        <span v-if="uploading && item.id === 'upload'" class="material-symbols-outlined spinning">sync</span>
        <span v-else class="material-symbols-outlined">{{ item.icon }}</span>
      </button>
    </div>

    <!-- Main Content Area -->
    <div class="main-area">
      <!-- 有侧面板时用 SplitPane -->
      <SplitPane
        v-if="isPanelOpen"
        direction="horizontal"
        :initial-size="layout.splitSize"
        :min-size="25"
        :max-size="75"
        :reversed="layout.panelPosition === 'left'"
        storage-key="pdf-chat-main"
        @resize-end="layout.setSplitSize($event)"
      >
        <template #first>
          <!-- PDF Viewer -->
          <div class="viewer-area">
            <!-- Drag overlay -->
            <div v-if="isDragOver" class="drag-overlay">
              <span class="material-symbols-outlined" style="font-size: 56px; color: var(--c-primary);">upload_file</span>
              <p>拖放 PDF 到此处</p>
            </div>

            <!-- Loading -->
            <div v-if="loading" class="center-placeholder">
              <span class="material-symbols-outlined spinning" style="font-size: 40px; color: var(--c-primary);">sync</span>
              <p class="text-muted">加载中...</p>
            </div>

            <!-- No session -->
            <div v-else-if="!currentSession" class="center-placeholder">
              <span class="material-symbols-outlined" style="font-size: 56px; opacity: 0.3;">picture_as_pdf</span>
              <h2>PDF 阅读器</h2>
              <p class="text-muted">拖放 PDF 文件或点击上传</p>
              <button class="btn-primary" @click="triggerUpload">
                <span class="material-symbols-outlined">upload_file</span>
                上传 PDF
              </button>
            </div>

            <!-- PDF Viewer -->
            <PdfViewer ref="pdfViewerRef" v-else :key="currentSession.id" :session="currentSession"
              :jump-page="pendingJump?.sessionId === currentSession.id ? pendingJump.page : undefined"
              :jump-excerpt="pendingJump?.sessionId === currentSession.id ? pendingJump.excerpt : undefined"
              @jumped="pendingJump = null" :selection-contexts="selectionContexts" :history-highlights="historyHighlights" @quick-action="handleQuickAction" @selection-change="handleSelectionChange" />
          </div>
        </template>

        <template #second>
          <!-- Side Panel -->
          <PanelContainer
            :title="panelTitle"
            :icon="panelIcon"
            :show-position-toggle="true"
            :position="layout.panelPosition"
            @close="layout.sidePanel = null"
            @toggle-position="layout.togglePanelPosition"
          >
            <template #actions>
              <!-- Panel-specific actions -->
              <button
                v-if="layout.sidePanel === 'documents'"
                class="hdr-btn"
                title="上传 PDF"
                @click="triggerUpload"
              >
                <span class="material-symbols-outlined">add</span>
              </button>
            </template>

            <!-- Documents Panel (文件管理) -->
            <DocumentList
              v-if="layout.sidePanel === 'documents'"
              :documents="sessions"
              :current-document-id="currentSessionId"
              @select="selectSession"
              @deleted="handleDocumentDeleted"
              @rename="handleDocumentRename"
            />

            <!-- Chat Panel -->
            <ChatPanel
              v-else-if="layout.sidePanel === 'chat' && currentSession"
              :session-id="currentSession.id"
              :pending-prompt="pendingPrompt"
              :selection-contexts="selectionContexts"
              :show-history-highlights="showHistoryHighlights"
              @prompt-consumed="pendingPrompt = null"
              @remove-selection="handleRemoveSelection"
              @clear-selections="handleClearSelections"
              @update-selection="handleUpdateSelection"
              @locate-selection="handleLocateSelection"
              @toggle-history-highlights="handleToggleHistoryHighlights"
              @add-quote="handleAddQuote"
            />

            <!-- Analysis Panel (Agent 分析) -->
            <AnalysisPanel
              v-else-if="layout.sidePanel === 'analysis'"
              :session-id="currentSessionId"
            />

            <!-- Tools Panel (placeholder) -->
            <div v-else-if="layout.sidePanel === 'tools'" class="placeholder-panel">
              <span class="material-symbols-outlined" style="font-size: 40px; opacity: 0.3;">build</span>
              <p class="text-muted">MCP 服务器 & 技能</p>
              <p class="text-muted" style="font-size: 0.8rem;">即将推出</p>
            </div>

            <!-- Knowledge Panel (placeholder) -->
            <div v-else-if="layout.sidePanel === 'knowledge'" class="placeholder-panel">
              <span class="material-symbols-outlined" style="font-size: 40px; opacity: 0.3;">library_books</span>
              <p class="text-muted">知识库</p>
              <p class="text-muted" style="font-size: 0.8rem;">即将推出</p>
            </div>

            <!-- Search Panel (placeholder) -->
            <div v-else-if="layout.sidePanel === 'search'" class="placeholder-panel">
              <span class="material-symbols-outlined" style="font-size: 40px; opacity: 0.3;">travel_explore</span>
              <p class="text-muted">网络搜索</p>
              <p class="text-muted" style="font-size: 0.8rem;">即将推出</p>
            </div>

            <!-- Prompts Panel -->
            <PromptTemplatePanel
              v-else-if="layout.sidePanel === 'prompts'"
              :session-id="currentSession?.id"
              @use="handlePromptTemplateUse"
            />
          </PanelContainer>
        </template>
      </SplitPane>

      <!-- 无侧面板时，PDF 全屏 -->
      <div v-else class="viewer-area">
        <div v-if="isDragOver" class="drag-overlay">
          <span class="material-symbols-outlined" style="font-size: 56px; color: var(--c-primary);">upload_file</span>
          <p>Drop PDF here</p>
        </div>

        <div v-if="loading" class="center-placeholder">
          <span class="material-symbols-outlined spinning" style="font-size: 40px; color: var(--c-primary);">sync</span>
          <p class="text-muted">Loading...</p>
        </div>

        <div v-else-if="!currentSession" class="center-placeholder">
          <span class="material-symbols-outlined" style="font-size: 56px; opacity: 0.3;">picture_as_pdf</span>
          <h2>PDF Reader</h2>
          <p class="text-muted">Drag & drop a PDF or click upload</p>
          <button class="btn-primary" @click="triggerUpload">
            <span class="material-symbols-outlined">upload_file</span>
            Upload PDF
          </button>
        </div>

        <PdfViewer ref="pdfViewerRef" v-else :key="currentSession.id" :session="currentSession"
              :jump-page="pendingJump?.sessionId === currentSession.id ? pendingJump.page : undefined"
              :jump-excerpt="pendingJump?.sessionId === currentSession.id ? pendingJump.excerpt : undefined"
              @jumped="pendingJump = null" @quick-action="handleQuickAction" @selection-change="handleSelectionChange" />
      </div>
    </div>

    <!-- Error Toast -->
    <Transition name="toast">
      <div v-if="error" class="error-toast" @click="error = null">
        <span class="material-symbols-outlined">error</span>
        {{ error }}
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.pdf-chat-layout {
  display: flex;
  /* Fill parent container and negate main-view padding */
  height: calc(100% + 32px);
  width: calc(100% + 32px);
  margin: -16px;
  position: relative;
  overflow: hidden;
}

/* Activity bar bottom section - overlaid at bottom of activity bar */
.activity-bottom {
  position: absolute;
  bottom: 0;
  left: 0;
  width: 44px;
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 6px 0;
  gap: 2px;
  z-index: 5;
}

.bottom-btn {
  width: 36px;
  height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted, #6b7280);
  cursor: pointer;
  border-radius: 6px;
  transition: all 0.15s ease;
}

.bottom-btn:hover:not(:disabled) {
  background: rgba(0, 255, 157, 0.15);
  color: var(--c-secondary, #00ff9d);
}

.bottom-btn:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

.bottom-btn .material-symbols-outlined {
  font-size: 22px;
}

/* Main content area */
.main-area {
  flex: 1;
  overflow: hidden;
  min-width: 0;
}

/* Viewer area */
.viewer-area {
  width: 100%;
  height: 100%;
  background: var(--bg-main, #0a0e14);
  position: relative;
  overflow: hidden;
}

/* Center placeholder */
.center-placeholder {
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  gap: 8px;
}

.center-placeholder h2 {
  margin: 8px 0 0;
  font-size: 1.2rem;
}

.btn-primary {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 10px 20px;
  margin-top: 8px;
  background: var(--c-primary, #00f2ff);
  color: var(--bg-main, #0a0e14);
  border: none;
  border-radius: 8px;
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.15s ease;
}

.btn-primary:hover {
  transform: translateY(-1px);
  box-shadow: 0 4px 12px rgba(0, 242, 255, 0.3);
}

.btn-primary .material-symbols-outlined {
  font-size: 18px;
}

/* Drag overlay */
.drag-overlay {
  position: absolute;
  inset: 0;
  background: rgba(0, 242, 255, 0.05);
  border: 2px dashed var(--c-primary, #00f2ff);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  z-index: 100;
  pointer-events: none;
}

.drag-overlay p {
  margin-top: 12px;
  font-size: 1rem;
  color: var(--c-primary, #00f2ff);
}

/* Placeholder panels */
.placeholder-panel {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  gap: 8px;
  text-align: center;
  padding: 20px;
}

/* Header button (used in PanelContainer slot) */
.hdr-btn {
  width: 24px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted, #6b7280);
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.12s ease;
}

.hdr-btn:hover {
  background: rgba(255, 255, 255, 0.08);
  color: var(--c-text-main, #e6e6e6);
}

.hdr-btn .material-symbols-outlined {
  font-size: 16px;
}

/* Error toast */
.error-toast {
  position: fixed;
  bottom: 20px;
  left: 50%;
  transform: translateX(-50%);
  background: var(--c-alert, #ff3e3e);
  color: #fff;
  padding: 10px 20px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.9rem;
  cursor: pointer;
  z-index: 1000;
  box-shadow: 0 4px 16px rgba(255, 62, 62, 0.3);
}

.toast-enter-active,
.toast-leave-active {
  transition: all 0.25s ease;
}

.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translateX(-50%) translateY(20px);
}

/* Utilities */
.text-muted {
  color: var(--c-text-muted, #6b7280);
  font-size: 0.9rem;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
