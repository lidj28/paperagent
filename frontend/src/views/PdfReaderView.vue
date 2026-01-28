<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import HudCard from '@/components/common/HudCard.vue'
import PdfViewer from '@/components/pdf/PdfViewer.vue'
import ChatPanel from '@/components/pdf/ChatPanel.vue'
import SessionList from '@/components/pdf/SessionList.vue'
import { getSessions, getSession, uploadPdf, type SessionInfo, type SessionDetail } from '@/api/pdfChat'

const route = useRoute()
const router = useRouter()

// Panel state
const activePanel = ref<'chat' | 'sessions' | null>('sessions')
const isPanelOpen = computed(() => activePanel.value !== null)

// Session state
const loading = ref(true)
const error = ref<string | null>(null)
const sessions = ref<SessionInfo[]>([])
const currentSession = ref<SessionDetail | null>(null)
const currentSessionId = computed(() => route.params.sessionId as string | undefined)

// Upload state
const uploading = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)

// Load sessions on mount
onMounted(async () => {
  await loadSessions()
  if (currentSessionId.value) {
    await loadSession(currentSessionId.value)
  }
  loading.value = false
})

// Watch for session changes
watch(currentSessionId, async (newId) => {
  if (newId) {
    await loadSession(newId)
  } else {
    currentSession.value = null
  }
})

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
    // Auto-collapse panel when viewing PDF
    activePanel.value = null
  } catch (e) {
    error.value = 'Session not found'
    currentSession.value = null
  }
}

function selectSession(session: SessionInfo) {
  router.push(`/pdf-reader/${session.id}`)
}

function togglePanel(panel: 'chat' | 'sessions') {
  if (activePanel.value === panel) {
    activePanel.value = null
  } else {
    activePanel.value = panel
  }
}

function triggerUpload() {
  fileInput.value?.click()
}

async function handleFileUpload(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return

  uploading.value = true
  try {
    const result = await uploadPdf(file)
    await loadSessions()
    router.push(`/pdf-reader/${result.session_id}`)
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Upload failed'
  } finally {
    uploading.value = false
    input.value = ''
  }
}

function handleSessionDeleted(sessionId: string) {
  sessions.value = sessions.value.filter(s => s.id !== sessionId)
  if (currentSessionId.value === sessionId) {
    router.push('/pdf-reader')
  }
}
</script>

<template>
  <div class="pdf-reader-layout" :class="{ 'panel-open': isPanelOpen }">
    <!-- Icon Sidebar (VSCode style) -->
    <div class="icon-sidebar">
      <button
        class="icon-btn"
        :class="{ active: activePanel === 'sessions' }"
        title="Sessions"
        @click="togglePanel('sessions')"
      >
        <span class="material-symbols-outlined">folder_open</span>
      </button>
      <button
        class="icon-btn"
        :class="{ active: activePanel === 'chat' }"
        :disabled="!currentSession"
        title="Chat"
        @click="togglePanel('chat')"
      >
        <span class="material-symbols-outlined">chat</span>
      </button>

      <div style="flex: 1;"></div>

      <button
        class="icon-btn upload-btn"
        :disabled="uploading"
        title="Upload PDF"
        @click="triggerUpload"
      >
        <span v-if="uploading" class="material-symbols-outlined spinning">sync</span>
        <span v-else class="material-symbols-outlined">upload_file</span>
      </button>

      <input
        ref="fileInput"
        type="file"
        accept=".pdf"
        style="display: none;"
        @change="handleFileUpload"
      />
    </div>

    <!-- Main PDF Viewer Area -->
    <div class="pdf-viewer-area">
      <!-- Loading State -->
      <div v-if="loading" class="center-message">
        <span class="material-symbols-outlined spinning text-cyan" style="font-size: 48px;">sync</span>
        <p class="text-muted" style="margin-top: 16px;">Loading...</p>
      </div>

      <!-- No Session Selected -->
      <div v-else-if="!currentSession" class="center-message">
        <span class="material-symbols-outlined text-muted" style="font-size: 64px;">picture_as_pdf</span>
        <h2 style="margin-top: 16px;">PDF Reader</h2>
        <p class="text-muted" style="margin-bottom: 20px;">Select a session or upload a new PDF</p>
        <button class="btn-cyber" @click="triggerUpload">
          <span class="material-symbols-outlined">upload_file</span>
          UPLOAD PDF
        </button>
      </div>

      <!-- PDF Viewer -->
      <PdfViewer
        v-else
        :session="currentSession"
      />
    </div>

    <!-- Collapsible Side Panel -->
    <transition name="slide">
      <div v-if="isPanelOpen" class="side-panel">
        <div class="panel-header">
          <h3 v-if="activePanel === 'sessions'">PDF SESSIONS</h3>
          <h3 v-else-if="activePanel === 'chat'">{{ currentSession?.title || 'Chat' }}</h3>
          <button class="icon-btn" @click="activePanel = null">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>

        <!-- Sessions List -->
        <SessionList
          v-if="activePanel === 'sessions'"
          :sessions="sessions"
          :current-session-id="currentSessionId"
          @select="selectSession"
          @deleted="handleSessionDeleted"
        />

        <!-- Chat Panel -->
        <ChatPanel
          v-else-if="activePanel === 'chat' && currentSession"
          :session-id="currentSession.id"
        />
      </div>
    </transition>

    <!-- Error Toast -->
    <div v-if="error" class="error-toast" @click="error = null">
      <span class="material-symbols-outlined">error</span>
      {{ error }}
    </div>
  </div>
</template>

<style scoped>
.pdf-reader-layout {
  display: grid;
  grid-template-columns: 40px 1fr 0;
  height: calc(100vh - 48px);
  transition: grid-template-columns 0.2s ease;
}

.pdf-reader-layout.panel-open {
  grid-template-columns: 40px 1fr 300px;
}

/* Icon Sidebar */
.icon-sidebar {
  background: var(--bg-panel);
  border-right: var(--border-base);
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 8px 0;
  gap: 4px;
}

.icon-btn {
  width: 32px;
  height: 32px;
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

.icon-btn.active {
  color: var(--c-primary);
  background: var(--c-primary-dim);
  border-left: 2px solid var(--c-primary);
  border-radius: 0 4px 4px 0;
  margin-left: -2px;
  padding-left: 2px;
}

.icon-btn:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

.icon-btn .material-symbols-outlined {
  font-size: 20px;
}

.upload-btn:hover:not(:disabled) {
  color: var(--c-secondary);
  background: rgba(0, 255, 157, 0.15);
}

/* PDF Viewer Area */
.pdf-viewer-area {
  background: var(--bg-main);
  position: relative;
  overflow: hidden;
}

.center-message {
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
}

/* Side Panel */
.side-panel {
  background: var(--bg-panel);
  border-left: var(--border-base);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  border-bottom: var(--border-base);
}

.panel-header h3 {
  font-size: 0.75rem;
  margin: 0;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* Animations */
.slide-enter-active,
.slide-leave-active {
  transition: transform 0.2s ease, opacity 0.2s ease;
}

.slide-enter-from,
.slide-leave-to {
  transform: translateX(100%);
  opacity: 0;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* Error Toast */
.error-toast {
  position: fixed;
  bottom: 20px;
  left: 50%;
  transform: translateX(-50%);
  background: var(--c-alert);
  color: white;
  padding: 12px 20px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  z-index: 1000;
}
</style>
