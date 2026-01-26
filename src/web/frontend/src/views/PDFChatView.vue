<template>
  <div class="pdf-chat-page">
    <!-- 左侧：会话列表 -->
    <div class="session-sidebar" :class="{ collapsed: sidebarCollapsed }">
      <div class="sidebar-header">
        <h2 v-if="!sidebarCollapsed">PDF 问答</h2>
        <n-button quaternary circle @click="sidebarCollapsed = !sidebarCollapsed">
          <template #icon>
            <n-icon><menu-icon /></n-icon>
          </template>
        </n-button>
      </div>

      <template v-if="!sidebarCollapsed">
        <div class="sidebar-actions">
          <n-button type="primary" block @click="showUploadModal = true">
            <template #icon>
              <n-icon><upload-icon /></n-icon>
            </template>
            上传PDF
          </n-button>
        </div>

        <div class="session-list">
          <n-spin :show="store.isLoading && store.sessions.length === 0">
            <div v-if="store.sessions.length === 0 && !store.isLoading" class="empty-state">
              <n-empty size="small" description="暂无会话" />
            </div>

            <div
              v-for="session in store.sessions"
              :key="session.id"
              class="session-item"
              :class="{ active: store.currentSessionId === session.id }"
              @click="selectSession(session.id)"
            >
              <div class="session-info">
                <div class="session-title">{{ session.title }}</div>
                <div class="session-meta">{{ session.page_count }} 页</div>
              </div>
              <n-button text type="error" size="tiny" @click.stop="confirmDelete(session.id)">
                <n-icon size="14"><delete-icon /></n-icon>
              </n-button>
            </div>
          </n-spin>
        </div>
      </template>
    </div>

    <!-- 中间：PDF预览 -->
    <div class="pdf-panel" v-if="store.hasCurrentSession">
      <PDFViewer
        ref="pdfViewerRef"
        :pdf-url="pdfUrl"
        @selection="handleSelection"
        @page-change="handlePageChange"
      />
    </div>

    <!-- 右侧：聊天面板 -->
    <div class="chat-panel">
      <template v-if="store.hasCurrentSession">
        <!-- 会话头部 -->
        <div class="chat-header">
          <div class="chat-title">
            <h3>{{ store.currentSession?.title }}</h3>
            <n-tag size="small" type="info">
              {{ store.currentSession?.indexed_chunks }} 索引块
            </n-tag>
          </div>
          <n-button text size="small" @click="store.clearMessages">
            <n-icon><clear-icon /></n-icon>
            清空
          </n-button>
        </div>

        <!-- 消息列表 -->
        <div class="message-list" ref="messageListRef">
          <div
            v-for="msg in store.messages"
            :key="msg.id"
            class="message-item"
            :class="msg.role"
          >
            <div class="message-avatar">
              <n-avatar
                v-if="msg.role === 'user'"
                size="small"
                :style="{ backgroundColor: '#18a058' }"
              >U</n-avatar>
              <n-avatar v-else size="small" :style="{ backgroundColor: '#2080f0' }">AI</n-avatar>
            </div>
            <div class="message-content">
              <!-- 选区引用标签 -->
              <div v-if="msg.selection?.text" class="selection-badge">
                <n-tag size="small" type="info" @click="scrollToPdfPage(msg.selection.page_index)">
                  <template #icon><n-icon size="12"><quote-icon /></n-icon></template>
                  引用第 {{ (msg.selection.page_index || 0) + 1 }} 页
                </n-tag>
              </div>
              <div class="message-text" v-html="renderMarkdown(msg.content)"></div>

              <!-- Citations 引用标注 -->
              <div v-if="msg.citations && msg.citations.length > 0" class="message-citations">
                <div class="citations-header">
                  <n-icon size="14"><link-icon /></n-icon>
                  <span>引用来源</span>
                </div>
                <div class="citations-list">
                  <div
                    v-for="(citation, idx) in msg.citations"
                    :key="idx"
                    class="citation-item"
                    @click="scrollToPdfPage(citation.page_index)"
                  >
                    <n-tag size="small" :type="getCitationTagType(citation.confidence)">
                      第 {{ citation.page_index + 1 }} 页
                    </n-tag>
                    <span class="citation-snippet" v-if="citation.snippet">
                      {{ truncateText(citation.snippet, 50) }}
                    </span>
                  </div>
                </div>
              </div>

              <!-- Legacy references 兼容 -->
              <div v-if="msg.references?.length > 0 && !msg.citations?.length" class="message-references">
                <n-collapse>
                  <n-collapse-item title="参考内容" name="refs">
                    <div v-for="(ref, idx) in msg.references" :key="idx" class="reference-item">
                      {{ ref }}
                    </div>
                  </n-collapse-item>
                </n-collapse>
              </div>
            </div>
          </div>

          <!-- 流式响应 -->
          <div v-if="store.isStreaming" class="message-item assistant streaming">
            <div class="message-avatar">
              <n-avatar size="small" :style="{ backgroundColor: '#2080f0' }">AI</n-avatar>
            </div>
            <div class="message-content">
              <div class="message-text" v-html="renderMarkdown(store.streamingContent)"></div>
              <n-spin size="small" />
            </div>
          </div>
        </div>

        <!-- 选区提示 -->
        <div v-if="store.currentSelection" class="selection-context">
          <div class="selection-preview">
            <n-icon size="16" color="#0369a1"><quote-icon /></n-icon>
            <span class="selection-label">引用:</span>
            <span class="selection-text">{{ truncateText(store.currentSelection.text || '', 80) }}</span>
          </div>
          <n-button size="tiny" quaternary @click="store.clearSelection">
            <n-icon><close-icon /></n-icon>
          </n-button>
        </div>

        <!-- 输入区域 -->
        <div class="input-area">
          <n-input
            v-model:value="inputMessage"
            type="textarea"
            :placeholder="store.currentSelection ? '基于选中内容提问...' : '输入您的问题...'"
            :autosize="{ minRows: 1, maxRows: 4 }"
            :disabled="store.isStreaming"
            @keypress.enter.exact.prevent="handleSend"
          />
          <n-button
            type="primary"
            :disabled="!inputMessage.trim() || store.isStreaming"
            :loading="store.isStreaming"
            @click="handleSend"
          >
            发送
          </n-button>
        </div>
      </template>

      <!-- 未选择会话 -->
      <div v-else class="no-session">
        <n-empty description="选择或上传PDF开始问答">
          <template #extra>
            <n-button type="primary" @click="showUploadModal = true">
              上传PDF
            </n-button>
          </template>
        </n-empty>
      </div>
    </div>

    <!-- 上传弹窗 -->
    <n-modal
      v-model:show="showUploadModal"
      preset="dialog"
      title="上传PDF"
      positive-text="上传"
      negative-text="取消"
      :positive-button-props="{ disabled: !selectedFile || store.isUploading }"
      @positive-click="handleUpload"
    >
      <n-upload
        :max="1"
        accept=".pdf"
        :default-upload="false"
        @change="handleFileChange"
      >
        <n-upload-dragger>
          <div style="margin-bottom: 12px">
            <n-icon size="48" :depth="3"><upload-icon /></n-icon>
          </div>
          <n-text style="font-size: 16px">
            点击或拖拽文件到此区域上传
          </n-text>
          <n-p depth="3" style="margin: 8px 0 0 0">
            仅支持 PDF 格式，最大 50MB
          </n-p>
        </n-upload-dragger>
      </n-upload>

      <n-input
        v-model:value="uploadTitle"
        placeholder="可选：自定义标题"
        style="margin-top: 12px"
      />

      <n-progress
        v-if="store.isUploading"
        type="line"
        :percentage="store.uploadProgress"
        :indicator-placement="'inside'"
        processing
        style="margin-top: 12px"
      />
    </n-modal>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, nextTick, watch, h, computed } from 'vue'
import {
  NButton,
  NIcon,
  NSpin,
  NEmpty,
  NTag,
  NAvatar,
  NInput,
  NModal,
  NUpload,
  NUploadDragger,
  NText,
  NP,
  NProgress,
  NCollapse,
  NCollapseItem,
  useMessage,
  useDialog
} from 'naive-ui'
import type { UploadFileInfo } from 'naive-ui'
import { Icon } from '@iconify/vue'
import { marked } from 'marked'
import { usePdfChatStore } from '@/stores/pdfChat'
import PDFViewer from '@/components/pdf/PDFViewer.vue'

// 图标组件
const UploadIcon = { render: () => h(Icon, { icon: 'lucide:upload' }) }
const DeleteIcon = { render: () => h(Icon, { icon: 'lucide:trash-2' }) }
const ClearIcon = { render: () => h(Icon, { icon: 'lucide:refresh-cw' }) }
const MenuIcon = { render: () => h(Icon, { icon: 'lucide:panel-left' }) }
const QuoteIcon = { render: () => h(Icon, { icon: 'lucide:quote' }) }
const CloseIcon = { render: () => h(Icon, { icon: 'lucide:x' }) }
const LinkIcon = { render: () => h(Icon, { icon: 'lucide:link' }) }

const store = usePdfChatStore()
const message = useMessage()
const dialog = useDialog()

// 状态
const inputMessage = ref('')
const showUploadModal = ref(false)
const selectedFile = ref<File | null>(null)
const uploadTitle = ref('')
const messageListRef = ref<HTMLElement | null>(null)
const pdfViewerRef = ref<InstanceType<typeof PDFViewer> | null>(null)
const sidebarCollapsed = ref(false)
const currentPdfPage = ref(1)

// 计算PDF URL
const pdfUrl = computed(() => {
  if (!store.currentSession?.pdf_path) return ''
  // 后端提供PDF文件服务
  return `/api/pdf-chat/sessions/${store.currentSession.id}/pdf`
})

// 初始化
onMounted(async () => {
  try {
    await store.fetchSessions()
  } catch (e) {
    message.error('加载会话列表失败')
  }
})

// 监听消息变化，自动滚动到底部
watch(
  () => store.messages.length,
  () => {
    nextTick(() => {
      scrollToBottom()
    })
  }
)

watch(
  () => store.streamingContent,
  () => {
    nextTick(() => {
      scrollToBottom()
    })
  }
)

// 选择会话
async function selectSession(sessionId: string) {
  try {
    await store.selectSession(sessionId)
  } catch (e) {
    message.error('加载会话失败')
  }
}

// 确认删除
function confirmDelete(sessionId: string) {
  dialog.warning({
    title: '删除确认',
    content: '确定要删除这个会话吗？所有消息将被清除。',
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await store.deleteSession(sessionId)
        message.success('会话已删除')
      } catch (e) {
        message.error('删除失败')
      }
    }
  })
}

// 文件选择
function handleFileChange({ fileList }: { fileList: UploadFileInfo[] }) {
  if (fileList.length > 0 && fileList[0].file) {
    selectedFile.value = fileList[0].file
  }
}

// 上传文件
async function handleUpload() {
  if (!selectedFile.value) return

  try {
    const sessionId = await store.uploadPdf(selectedFile.value, uploadTitle.value || undefined)
    message.success('上传成功')
    showUploadModal.value = false
    selectedFile.value = null
    uploadTitle.value = ''

    // 选择新创建的会话
    await store.selectSession(sessionId)
  } catch (e) {
    message.error('上传失败')
  }

  return false
}

// 处理PDF选区
function handleSelection(data: { text: string; pageIndex: number; bbox?: any }) {
  store.setSelection({
    type: 'text',
    text: data.text,
    page_index: data.pageIndex,
    bbox: data.bbox
  })
}

// 处理PDF页面变化
function handlePageChange(pageNum: number) {
  currentPdfPage.value = pageNum
}

// 跳转到PDF页面
function scrollToPdfPage(pageIndex?: number) {
  if (pageIndex !== undefined && pdfViewerRef.value) {
    pdfViewerRef.value.scrollToPage(pageIndex + 1)
  }
}

// 发送消息
async function handleSend() {
  const msg = inputMessage.value.trim()
  if (!msg || store.isStreaming) return

  inputMessage.value = ''

  try {
    await store.sendMessage(msg)
  } catch (e) {
    message.error('发送消息失败')
  }
}

// 渲染Markdown
function renderMarkdown(text: string): string {
  if (!text) return ''
  try {
    return marked(text) as string
  } catch {
    return text
  }
}

// 引用标注样式类型
function getCitationTagType(confidence: number): 'success' | 'warning' | 'info' {
  if (confidence >= 0.8) return 'success'
  if (confidence >= 0.5) return 'warning'
  return 'info'
}

// 截断文本
function truncateText(text: string, maxLen: number): string {
  if (text.length <= maxLen) return text
  return text.slice(0, maxLen) + '...'
}

// 滚动到底部
function scrollToBottom() {
  if (messageListRef.value) {
    messageListRef.value.scrollTop = messageListRef.value.scrollHeight
  }
}
</script>

<style scoped>
.pdf-chat-page {
  display: flex;
  height: 100vh;
  background: #f5f7fa;
}

/* 左侧边栏 */
.session-sidebar {
  width: 260px;
  background: #fff;
  border-right: 1px solid #e0e0e6;
  display: flex;
  flex-direction: column;
  transition: width 0.2s;
}

.session-sidebar.collapsed {
  width: 48px;
}

.sidebar-header {
  padding: 12px;
  border-bottom: 1px solid #e0e0e6;
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.sidebar-header h2 {
  margin: 0;
  font-size: 16px;
}

.sidebar-actions {
  padding: 12px;
}

.session-list {
  flex: 1;
  overflow-y: auto;
  padding: 8px;
}

.session-item {
  padding: 10px 12px;
  border-radius: 8px;
  cursor: pointer;
  display: flex;
  justify-content: space-between;
  align-items: center;
  transition: background 0.2s;
  margin-bottom: 4px;
}

.session-item:hover {
  background: #f5f5f5;
}

.session-item.active {
  background: #e8f4ff;
}

.session-info {
  flex: 1;
  overflow: hidden;
}

.session-title {
  font-size: 13px;
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.session-meta {
  font-size: 11px;
  color: #999;
  margin-top: 2px;
}

.empty-state {
  padding: 20px;
  text-align: center;
}

/* 中间PDF面板 */
.pdf-panel {
  flex: 1;
  min-width: 400px;
  border-right: 1px solid #e0e0e6;
}

/* 右侧聊天面板 */
.chat-panel {
  width: 400px;
  min-width: 320px;
  display: flex;
  flex-direction: column;
  background: #fff;
}

.chat-header {
  padding: 12px 16px;
  border-bottom: 1px solid #e0e0e6;
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.chat-title {
  display: flex;
  align-items: center;
  gap: 8px;
  overflow: hidden;
}

.chat-title h3 {
  margin: 0;
  font-size: 14px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* 消息列表 */
.message-list {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
}

.message-item {
  display: flex;
  gap: 10px;
  margin-bottom: 14px;
}

.message-item.user {
  flex-direction: row-reverse;
}

.message-item.user .message-content {
  background: #e8f4ff;
  border-radius: 12px 12px 0 12px;
}

.message-item.assistant .message-content {
  background: #f5f5f5;
  border-radius: 12px 12px 12px 0;
}

.message-content {
  max-width: 85%;
  padding: 10px 14px;
}

.selection-badge {
  margin-bottom: 6px;
}

.selection-badge .n-tag {
  cursor: pointer;
}

.message-text {
  font-size: 13px;
  line-height: 1.5;
}

.message-text :deep(p) {
  margin: 0 0 6px 0;
}

.message-text :deep(p:last-child) {
  margin: 0;
}

.message-text :deep(code) {
  background: rgba(0, 0, 0, 0.05);
  padding: 1px 4px;
  border-radius: 3px;
  font-family: monospace;
  font-size: 12px;
}

.message-text :deep(pre) {
  background: #282c34;
  color: #abb2bf;
  padding: 10px;
  border-radius: 6px;
  overflow-x: auto;
  font-size: 12px;
}

.message-references {
  margin-top: 10px;
  font-size: 12px;
}

.reference-item {
  padding: 6px 8px;
  background: rgba(0, 0, 0, 0.03);
  border-radius: 4px;
  margin-bottom: 6px;
  font-size: 12px;
  color: #666;
}

/* 引用标注 */
.message-citations {
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px solid rgba(0, 0, 0, 0.06);
}

.citations-header {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  color: #999;
  margin-bottom: 6px;
}

.citations-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.citation-item {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 8px;
  border-radius: 4px;
  cursor: pointer;
  transition: background 0.15s;
}

.citation-item:hover {
  background: rgba(0, 0, 0, 0.04);
}

.citation-snippet {
  font-size: 11px;
  color: #666;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.streaming .message-content {
  display: flex;
  align-items: flex-end;
  gap: 8px;
}

/* 选区上下文 */
.selection-context {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 16px;
  background: #f0f9ff;
  border-top: 1px solid #bae6fd;
}

.selection-preview {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 6px;
  overflow: hidden;
}

.selection-label {
  font-weight: 500;
  color: #0369a1;
  font-size: 12px;
  white-space: nowrap;
}

.selection-text {
  color: #475569;
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 输入区域 */
.input-area {
  padding: 12px 16px;
  border-top: 1px solid #e0e0e6;
  display: flex;
  gap: 10px;
}

.input-area .n-input {
  flex: 1;
}

/* 未选择会话 */
.no-session {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
}
</style>
