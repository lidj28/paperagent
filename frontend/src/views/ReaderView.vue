<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import HudCard from '@/components/common/HudCard.vue'
import { getPaper, analyzePaper, type Paper } from '@/api/papers'

const route = useRoute()
const paperId = route.params.paperId as string

const loading = ref(true)
const error = ref<string | null>(null)
const paper = ref<Paper | null>(null)
const analyzing = ref(false)

const chatMessages = ref<Array<{ role: string; content: string }>>([])
const userInput = ref('')

onMounted(async () => {
  try {
    loading.value = true
    paper.value = await getPaper(paperId)
    chatMessages.value = [
      { role: 'assistant', content: `Paper loaded: "${paper.value.title}". Ask me anything about it.` }
    ]
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'Failed to load paper'
  } finally {
    loading.value = false
  }
})

async function handleAnalyze() {
  try {
    analyzing.value = true
    const result = await analyzePaper(paperId)
    chatMessages.value.push({
      role: 'assistant',
      content: `Analysis started (task: ${result.task_id}). Check the Analysis page for results.`,
    })
  } catch (err) {
    chatMessages.value.push({
      role: 'assistant',
      content: `Analysis failed: ${err instanceof Error ? err.message : 'Unknown error'}`,
    })
  } finally {
    analyzing.value = false
  }
}

function sendMessage() {
  if (!userInput.value.trim()) return
  chatMessages.value.push({ role: 'user', content: userInput.value })
  // TODO: 接入 /api/pdf-chat 实际 SSE 流式对话
  chatMessages.value.push({
    role: 'assistant',
    content: 'PDF Chat requires a PDF upload session. Use the Upload button to start a chat session.',
  })
  userInput.value = ''
}
</script>

<template>
  <div>
    <!-- Loading -->
    <div v-if="loading" style="text-align: center; padding: 40px;">
      <span class="material-symbols-outlined text-cyan" style="font-size: 48px; animation: spin 1s linear infinite;">sync</span>
      <p class="text-muted" style="margin-top: 16px;">Loading paper...</p>
    </div>

    <!-- Error -->
    <HudCard v-else-if="error" style="text-align: center; padding: 40px;">
      <span class="material-symbols-outlined text-red" style="font-size: 48px;">error</span>
      <p style="margin-top: 16px;">{{ error }}</p>
    </HudCard>

    <!-- Reader Layout -->
    <div v-else-if="paper" class="reader-layout">
      <!-- PDF Viewer Area -->
      <div class="pdf-viewer">
        <HudCard style="height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center;">
          <span class="material-symbols-outlined" style="font-size: 64px; opacity: 0.5; color: var(--c-text-muted);">picture_as_pdf</span>
          <p class="text-muted" style="margin-top: 16px;">PDF Viewer</p>
          <p v-if="paper.pdf_url" style="font-size: 0.8rem; margin-top: 8px;">
            <a :href="paper.pdf_url" target="_blank" class="text-cyan">Open PDF in browser</a>
          </p>
          <button
            class="btn-cyber"
            style="margin-top: 20px;"
            :disabled="analyzing"
            @click="handleAnalyze"
          >
            {{ analyzing ? 'ANALYZING...' : 'RUN ANALYSIS' }}
          </button>
        </HudCard>
      </div>

      <!-- Intelligence Panel -->
      <div class="intel-panel">
        <HudCard style="height: 100%; display: flex; flex-direction: column;">
          <!-- Paper Info -->
          <div style="border-bottom: var(--border-base); padding-bottom: 16px; margin-bottom: 16px;">
            <h2 style="font-size: 1rem; margin-bottom: 8px; text-transform: none;">{{ paper.title }}</h2>
            <div class="text-muted" style="font-size: 0.85rem;">
              {{ paper.authors?.join(', ') }} · {{ paper.year }}
            </div>
            <div v-if="paper.abstract" class="text-muted" style="font-size: 0.8rem; margin-top: 8px; line-height: 1.5; max-height: 120px; overflow-y: auto;">
              {{ paper.abstract }}
            </div>
          </div>

          <!-- Chat Messages -->
          <div style="flex: 1; overflow-y: auto; margin-bottom: 16px;">
            <div
              v-for="(msg, index) in chatMessages"
              :key="index"
              :style="{
                marginBottom: '12px',
                padding: '12px',
                background: msg.role === 'user' ? 'var(--c-primary-dim)' : 'transparent',
                borderRadius: '8px',
              }"
            >
              <div style="font-size: 0.75rem; color: var(--c-text-muted); margin-bottom: 4px;">
                {{ msg.role === 'user' ? 'YOU' : 'AGENT' }}
              </div>
              <div style="font-size: 0.9rem;">{{ msg.content }}</div>
            </div>
          </div>

          <!-- Chat Input -->
          <div style="display: flex; gap: 10px;">
            <input
              v-model="userInput"
              type="text"
              class="search-input"
              placeholder="Ask about this paper..."
              style="flex: 1; padding-left: 12px;"
              @keyup.enter="sendMessage"
            />
            <button class="btn-cyber" @click="sendMessage">
              <span class="material-symbols-outlined">send</span>
            </button>
          </div>
        </HudCard>
      </div>
    </div>
  </div>
</template>

<style scoped>
.reader-layout {
  display: grid;
  grid-template-columns: 1fr 400px;
  gap: 16px;
  height: calc(100vh - 120px);
}

.pdf-viewer { min-height: 0; }
.intel-panel { min-height: 0; }

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
