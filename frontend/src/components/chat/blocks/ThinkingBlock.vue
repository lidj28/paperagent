<script setup lang="ts">
/**
 * Thinking Block Component
 * Collapsible AI reasoning/thinking process display
 * Enhanced with real-time timer, Markdown rendering, and Cherry Studio-style UI
 */
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import type { ThinkingBlock } from '@/types/message'
import MarkdownRenderer from '@/components/chat/MarkdownRenderer.vue'

const props = defineProps<{
  block: ThinkingBlock
  isStreaming?: boolean
  autoCollapse?: boolean
}>()

const collapsed = ref(props.block.collapsed ?? false)
const copied = ref(false)

// Real-time timer state
const startTime = ref<number | null>(null)
const elapsedTime = ref(0)
let timerInterval: ReturnType<typeof setInterval> | null = null

// Start/stop timer based on streaming state
watch(() => props.isStreaming, (streaming) => {
  if (streaming && props.block.status === 'streaming') {
    startTimer()
  } else {
    stopTimer()
    // Auto-collapse when done if setting enabled
    if (props.autoCollapse && !streaming) {
      collapsed.value = true
    }
  }
}, { immediate: true })

function startTimer() {
  if (timerInterval) return
  startTime.value = Date.now() - (props.block.duration || 0)
  timerInterval = setInterval(() => {
    elapsedTime.value = Date.now() - (startTime.value || Date.now())
  }, 100)
}

function stopTimer() {
  if (timerInterval) {
    clearInterval(timerInterval)
    timerInterval = null
  }
  // Use final duration from block if available
  if (props.block.duration) {
    elapsedTime.value = props.block.duration
  }
}

// Format duration for display
const formattedDuration = computed(() => {
  const duration = props.isStreaming ? elapsedTime.value : (props.block.duration || elapsedTime.value)
  if (!duration) return null

  const seconds = duration / 1000
  if (seconds < 1) {
    return `${Math.round(duration)}ms`
  } else if (seconds < 60) {
    return `${seconds.toFixed(1)}s`
  } else {
    const mins = Math.floor(seconds / 60)
    const secs = Math.round(seconds % 60)
    return `${mins}m ${secs}s`
  }
})

// Truncated preview for collapsed state — first line or first 120 chars
const preview = computed(() => {
  const text = props.block.content.replace(/^\*\*.*?\*\*\s*/, '').trim()
  const firstLine = text.split('\n')[0]
  if (firstLine.length <= 120) return firstLine
  return firstLine.slice(0, 120) + '...'
})

// Status label
const statusLabel = computed(() => {
  if (isThinking.value) return '思考中...'
  if (formattedDuration.value) return `已深度思考 (用时 ${formattedDuration.value})`
  return '思考过程'
})

// Check if currently thinking (streaming with no content yet or actively streaming)
const isThinking = computed(() => {
  return props.isStreaming && props.block.status === 'streaming'
})

// Copy thinking content to clipboard
async function copyContent() {
  try {
    await navigator.clipboard.writeText(props.block.content)
    copied.value = true
    setTimeout(() => { copied.value = false }, 2000)
  } catch (err) {
    console.error('Failed to copy:', err)
  }
}

// Toggle collapsed state
function toggleCollapsed() {
  collapsed.value = !collapsed.value
}

onMounted(() => {
  if (props.isStreaming && props.block.status === 'streaming') {
    startTimer()
  }
})

onUnmounted(() => {
  stopTimer()
})
</script>

<template>
  <!-- Cherry Studio: 空内容的思考块不显示 -->
  <div v-if="block.content || isThinking" class="thinking-block" :class="{ collapsed, streaming: isStreaming, thinking: isThinking }">
    <div class="thinking-header" @click="toggleCollapsed">
      <div class="header-left">
        <!-- Thinking animation -->
        <div class="thinking-icon" :class="{ active: isThinking }">
          <span class="material-symbols-outlined icon">psychology</span>
          <div v-if="isThinking" class="thinking-dots">
            <span class="dot"></span>
            <span class="dot"></span>
            <span class="dot"></span>
          </div>
        </div>
        <span class="label">{{ statusLabel }}</span>
      </div>
      <div class="header-actions">
        <button
          v-if="!isThinking && block.content"
          class="action-btn"
          :title="copied ? 'Copied!' : 'Copy'"
          @click.stop="copyContent"
        >
          <span class="material-symbols-outlined">{{ copied ? 'check' : 'content_copy' }}</span>
        </button>
        <button class="toggle-btn">
          <span class="material-symbols-outlined">
            {{ collapsed ? 'expand_more' : 'expand_less' }}
          </span>
        </button>
      </div>
    </div>

    <div v-if="collapsed && !isThinking && preview" class="thinking-preview">
      {{ preview }}
    </div>

    <div v-else-if="!collapsed" class="thinking-content">
      <!-- 流式期间纯文本渲染（文本节点增量更新，避免整块 v-html 重排 + markdown 重解析）；完成后再渲染 markdown -->
      <div v-if="block.status === 'streaming'" class="thinking-plain">{{ block.content }}</div>
      <MarkdownRenderer v-else :content="block.content" class="thinking-markdown" />
      <span v-if="isThinking" class="thinking-cursor"></span>
    </div>
  </div>
</template>

<style scoped>
.thinking-block {
  background: var(--bg-card);
  border: 1px solid color-mix(in srgb, #a855f7 20%, var(--c-border));
  margin: 0.75em 0;
  overflow: hidden;
  border-radius: 10px;
  transition: all 0.3s ease;
}

.thinking-block.thinking {
  border-color: color-mix(in srgb, #a855f7 40%, var(--c-border));
  box-shadow: 0 0 16px rgba(168, 85, 247, 0.08);
}

.thinking-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 14px;
  cursor: pointer;
  user-select: none;
  transition: background 0.2s ease;
}

.thinking-header:hover {
  background: var(--bg-main);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 8px;
}

/* Thinking icon */
.thinking-icon {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
}

.icon {
  font-size: 18px;
  color: #a855f7;
  z-index: 1;
}

.thinking-icon.active .icon {
  animation: iconPulse 2s ease-in-out infinite;
}

@keyframes iconPulse {
  0%, 100% { transform: scale(1); }
  50% { transform: scale(1.15); }
}

/* Animated dots (Cherry Studio style) */
.thinking-dots {
  display: flex;
  gap: 3px;
  margin-left: 2px;
}

.thinking-dots .dot {
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: #a855f7;
  animation: dotBounce 1.4s ease-in-out infinite;
}

.thinking-dots .dot:nth-child(2) { animation-delay: 0.16s; }
.thinking-dots .dot:nth-child(3) { animation-delay: 0.32s; }

@keyframes dotBounce {
  0%, 80%, 100% { opacity: 0.3; transform: scale(0.8); }
  40% { opacity: 1; transform: scale(1.1); }
}

.label {
  font-size: 0.82rem;
  font-weight: 500;
  color: var(--c-text-muted);
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 2px;
}

.action-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.2s ease;
}

.action-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.action-btn .material-symbols-outlined {
  font-size: 15px;
}

.toggle-btn {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  padding: 4px;
  display: flex;
  align-items: center;
  border-radius: 4px;
  transition: all 0.2s ease;
}

.toggle-btn:hover {
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.thinking-preview {
  padding: 0 14px 10px 40px;
  font-size: 0.8rem;
  color: var(--c-text-muted);
  font-style: italic;
  line-height: 1.4;
  opacity: 0.7;
}

.thinking-content {
  padding: 8px 14px 12px;
  border-top: 1px solid color-mix(in srgb, #a855f7 10%, var(--c-border));
  max-height: 360px;
  overflow-y: auto;
}

/* 流式期间的纯文本渲染，视觉上与 markdown 版一致的灰度紧凑风格 */
.thinking-plain {
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 0.82rem;
  line-height: 1.6;
  color: var(--c-text-muted);
}

/* Markdown inside thinking block: muted, compact */
.thinking-content :deep(.thinking-markdown) {
  font-size: 0.82rem;
  line-height: 1.55;
  color: var(--c-text-muted);
}

.thinking-content :deep(.thinking-markdown p) {
  margin: 0.3em 0;
}

.thinking-content :deep(.thinking-markdown strong) {
  color: var(--c-text-main);
  font-weight: 600;
}

.thinking-content :deep(.thinking-markdown ul),
.thinking-content :deep(.thinking-markdown ol) {
  margin: 0.3em 0;
  padding-left: 1.2em;
}

.thinking-content :deep(.thinking-markdown code) {
  font-size: 0.78rem;
  padding: 1px 4px;
  background: var(--bg-main);
  border-radius: 3px;
}

.thinking-cursor {
  display: inline-block;
  width: 2px;
  height: 1em;
  background: #a855f7;
  opacity: 0.6;
  margin-left: 2px;
  vertical-align: text-bottom;
  animation: thinkingPulse 1.2s ease-in-out infinite;
}

@keyframes thinkingPulse {
  0%, 100% { opacity: 0.6; }
  50% { opacity: 0.15; }
}

/* Scrollbar styling */
.thinking-content::-webkit-scrollbar {
  width: 4px;
}

.thinking-content::-webkit-scrollbar-track {
  background: transparent;
}

.thinking-content::-webkit-scrollbar-thumb {
  background: var(--c-border);
  border-radius: 2px;
}

/* Light theme */
[data-theme="light"] .thinking-block {
  background: color-mix(in srgb, #a855f7 3%, white);
}

[data-theme="light"] .thinking-block.thinking {
  box-shadow: 0 0 12px rgba(168, 85, 247, 0.06);
}
</style>
