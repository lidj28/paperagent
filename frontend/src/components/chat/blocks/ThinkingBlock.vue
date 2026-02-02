<script setup lang="ts">
/**
 * Thinking Block Component
 * Collapsible AI reasoning/thinking process display
 * Enhanced with real-time timer and animations
 */
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import type { ThinkingBlock } from '@/types/message'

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

// Truncated preview for collapsed state
const preview = computed(() => {
  const text = props.block.content
  if (text.length <= 100) return text
  return text.slice(0, 100) + '...'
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
  <div class="thinking-block" :class="{ collapsed, streaming: isStreaming, thinking: isThinking }">
    <div class="thinking-header" @click="toggleCollapsed">
      <div class="header-left">
        <!-- Thinking animation -->
        <div class="thinking-icon" :class="{ active: isThinking }">
          <span class="material-symbols-outlined icon">psychology</span>
          <div v-if="isThinking" class="thinking-rings">
            <div class="ring ring-1"></div>
            <div class="ring ring-2"></div>
            <div class="ring ring-3"></div>
          </div>
        </div>
        <span class="label">{{ isThinking ? '思考中...' : '思考过程' }}</span>
        <span v-if="formattedDuration" class="duration" :class="{ active: isThinking }">
          {{ formattedDuration }}
        </span>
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

    <div v-if="collapsed && !isThinking" class="thinking-preview">
      {{ preview }}
    </div>

    <div v-else-if="!collapsed" class="thinking-content">
      <pre>{{ block.content }}</pre>
      <span v-if="isThinking" class="thinking-cursor"></span>
    </div>
  </div>
</template>

<style scoped>
.thinking-block {
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-left: 3px solid #9b59b6;
  margin: 0.75em 0;
  overflow: hidden;
  border-radius: 0 8px 8px 0;
  transition: border-color 0.3s ease;
}

.thinking-block.thinking {
  border-left-color: #a855f7;
  box-shadow: 0 0 20px rgba(168, 85, 247, 0.1);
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
  gap: 10px;
}

/* Thinking icon with animation rings */
.thinking-icon {
  position: relative;
  width: 24px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.icon {
  font-size: 20px;
  color: #9b59b6;
  z-index: 1;
  transition: color 0.3s ease;
}

.thinking-icon.active .icon {
  color: #a855f7;
  animation: iconPulse 2s ease-in-out infinite;
}

@keyframes iconPulse {
  0%, 100% { transform: scale(1); }
  50% { transform: scale(1.1); }
}

/* Animated rings around icon */
.thinking-rings {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: 100%;
  height: 100%;
}

.ring {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  border: 2px solid #a855f7;
  border-radius: 50%;
  opacity: 0;
}

.ring-1 {
  width: 100%;
  height: 100%;
  animation: ringExpand 2s ease-out infinite;
}

.ring-2 {
  width: 100%;
  height: 100%;
  animation: ringExpand 2s ease-out infinite 0.5s;
}

.ring-3 {
  width: 100%;
  height: 100%;
  animation: ringExpand 2s ease-out infinite 1s;
}

@keyframes ringExpand {
  0% {
    transform: translate(-50%, -50%) scale(0.8);
    opacity: 0.6;
  }
  100% {
    transform: translate(-50%, -50%) scale(2);
    opacity: 0;
  }
}

.label {
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-text-main);
}

.duration {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  padding: 2px 8px;
  background: var(--bg-main);
  border-radius: 10px;
  font-family: 'Fira Code', monospace;
  transition: all 0.3s ease;
}

.duration.active {
  background: rgba(168, 85, 247, 0.15);
  color: #a855f7;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 4px;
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
  font-size: 16px;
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
  padding: 0 14px 10px;
  font-size: 0.85rem;
  color: var(--c-text-muted);
  font-style: italic;
}

.thinking-content {
  padding: 12px 14px;
  border-top: 1px solid var(--c-border);
  background: var(--bg-main);
  max-height: 400px;
  overflow-y: auto;
}

.thinking-content pre {
  margin: 0;
  font-family: inherit;
  font-size: 0.85rem;
  line-height: 1.6;
  white-space: pre-wrap;
  word-wrap: break-word;
  color: var(--c-text-muted);
}

.thinking-cursor {
  display: inline-block;
  width: 2px;
  height: 1em;
  background: #a855f7;
  opacity: 0.6;
  margin-left: 2px;
  vertical-align: text-bottom;
  animation: thinkingPulse 1.5s ease-in-out infinite;
}

@keyframes thinkingPulse {
  0%, 100% { opacity: 0.6; }
  50% { opacity: 0.2; }
}

/* Scrollbar styling */
.thinking-content::-webkit-scrollbar {
  width: 6px;
}

.thinking-content::-webkit-scrollbar-track {
  background: transparent;
}

.thinking-content::-webkit-scrollbar-thumb {
  background: var(--c-border);
  border-radius: 3px;
}

.thinking-content::-webkit-scrollbar-thumb:hover {
  background: var(--c-text-muted);
}
</style>
