<script setup lang="ts">
/**
 * Tool Approval Dialog Component
 * 在对话中显示工具调用审批弹窗
 */
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useToast } from '@/composables/useToast'
import * as mcpApi from '@/api/mcp'

const props = defineProps<{
  requestId: string
  toolName: string
  serverName: string
  arguments: Record<string, unknown>
  timeout?: number  // 超时时间（秒）
}>()

const emit = defineEmits<{
  approved: []
  rejected: [reason?: string]
  expired: []
}>()

const toast = useToast()

// State
const processing = ref(false)
const remainingTime = ref(props.timeout || 60)
const showArgs = ref(false)
const rememberChoice = ref(false)

// Timer
let countdownTimer: ReturnType<typeof setInterval> | null = null

// Computed
const formattedArgs = computed(() => {
  try {
    return JSON.stringify(props.arguments, null, 2)
  } catch {
    return String(props.arguments)
  }
})

const argsPreview = computed(() => {
  const keys = Object.keys(props.arguments)
  if (keys.length === 0) return '无参数'
  if (keys.length <= 3) {
    return keys.map(k => `${k}: ${truncate(String(props.arguments[k]), 30)}`).join(', ')
  }
  return `${keys.length} 个参数`
})

// Methods
function truncate(str: string, max: number): string {
  if (str.length <= max) return str
  return str.slice(0, max) + '...'
}

async function handleApprove() {
  processing.value = true
  try {
    await mcpApi.approveRequest(props.requestId)

    // 如果选择了"记住选择"，将权限改为 auto
    if (rememberChoice.value) {
      try {
        await mcpApi.setToolPermission(props.serverName, props.toolName, 'auto')
        toast.success('已记住选择，该工具将自动执行')
      } catch (e) {
        console.error('Failed to save permission:', e)
      }
    }

    emit('approved')
  } catch (e) {
    console.error('Failed to approve:', e)
    toast.error('批准失败')
  } finally {
    processing.value = false
  }
}

async function handleReject() {
  processing.value = true
  try {
    await mcpApi.rejectRequest(props.requestId, '用户拒绝')

    // 如果选择了"记住选择"，将权限改为 deny
    if (rememberChoice.value) {
      try {
        await mcpApi.setToolPermission(props.serverName, props.toolName, 'deny')
        toast.success('已记住选择，该工具将被禁止')
      } catch (e) {
        console.error('Failed to save permission:', e)
      }
    }

    emit('rejected', '用户拒绝')
  } catch (e) {
    console.error('Failed to reject:', e)
    toast.error('拒绝失败')
  } finally {
    processing.value = false
  }
}

function startCountdown() {
  countdownTimer = setInterval(() => {
    remainingTime.value--
    if (remainingTime.value <= 0) {
      stopCountdown()
      emit('expired')
    }
  }, 1000)
}

function stopCountdown() {
  if (countdownTimer) {
    clearInterval(countdownTimer)
    countdownTimer = null
  }
}

onMounted(() => {
  startCountdown()
})

onUnmounted(() => {
  stopCountdown()
})
</script>

<template>
  <div class="approval-dialog">
    <div class="dialog-header">
      <span class="material-symbols-outlined icon">security</span>
      <h3>工具调用审批</h3>
      <span class="countdown" :class="{ urgent: remainingTime <= 10 }">
        {{ remainingTime }}s
      </span>
    </div>

    <div class="dialog-content">
      <p class="description">以下工具请求您的批准后执行：</p>

      <div class="tool-info">
        <div class="info-row">
          <span class="label">工具</span>
          <span class="value tool-name">{{ toolName }}</span>
        </div>
        <div class="info-row">
          <span class="label">服务器</span>
          <span class="value server-name">{{ serverName }}</span>
        </div>
        <div class="info-row args-row">
          <span class="label">参数</span>
          <span class="value args-preview" @click="showArgs = !showArgs">
            {{ argsPreview }}
            <span class="material-symbols-outlined expand-icon">
              {{ showArgs ? 'expand_less' : 'expand_more' }}
            </span>
          </span>
        </div>
      </div>

      <!-- 展开的参数详情 -->
      <div v-if="showArgs" class="args-detail">
        <pre>{{ formattedArgs }}</pre>
      </div>

      <!-- 记住选择 -->
      <label class="remember-choice">
        <input type="checkbox" v-model="rememberChoice" />
        <span>记住此工具的选择</span>
      </label>
    </div>

    <div class="dialog-actions">
      <button
        class="btn-reject"
        @click="handleReject"
        :disabled="processing"
      >
        <span class="material-symbols-outlined">block</span>
        拒绝
      </button>
      <button
        class="btn-approve"
        @click="handleApprove"
        :disabled="processing"
      >
        <span class="material-symbols-outlined">check_circle</span>
        批准
      </button>
    </div>
  </div>
</template>

<style scoped>
.approval-dialog {
  background: var(--bg-card, #1a1a2e);
  border: 1px solid var(--c-border, rgba(255, 255, 255, 0.15));
  border-left: 3px solid var(--c-primary, #00f2ff);
  border-radius: 8px;
  padding: 14px 16px;
}

.dialog-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}

.dialog-header .icon {
  font-size: 20px;
  color: var(--c-primary, #00f2ff);
}

.dialog-header h3 {
  flex: 1;
  margin: 0;
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--c-text-main, #e6e6e6);
}

.countdown {
  font-size: 0.8rem;
  font-weight: 600;
  padding: 2px 8px;
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.15));
  color: var(--c-primary, #00f2ff);
  border-radius: 4px;
  font-variant-numeric: tabular-nums;
}

.countdown.urgent {
  background: rgba(239, 68, 68, 0.15);
  color: rgb(239, 68, 68);
  animation: pulse 1s infinite;
}

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.6; }
}

.dialog-content {
  margin-bottom: 12px;
}

.description {
  margin: 0 0 8px 0;
  font-size: 0.8rem;
  color: var(--c-text-muted, #94a3b8);
}

.tool-info {
  background: var(--bg-panel, rgba(20, 26, 35, 0.7));
  border-radius: 6px;
  padding: 8px 10px;
}

.info-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 3px 0;
}

.info-row .label {
  font-size: 0.75rem;
  color: var(--c-text-muted, #94a3b8);
  min-width: 40px;
}

.info-row .value {
  font-size: 0.85rem;
  color: var(--c-text-main, #e6e6e6);
}

.tool-name {
  font-weight: 600;
  color: var(--c-primary, #00f2ff) !important;
}

.server-name {
  font-size: 0.8rem !important;
  padding: 1px 6px;
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.15));
  border-radius: 3px;
}

.args-row .value {
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 4px;
}

.expand-icon {
  font-size: 16px;
  color: var(--c-text-muted, #94a3b8);
}

.args-detail {
  margin-top: 6px;
  background: var(--bg-panel, rgba(20, 26, 35, 0.7));
  border-radius: 6px;
  padding: 8px 10px;
  max-height: 120px;
  overflow: auto;
}

.args-detail pre {
  margin: 0;
  font-size: 0.75rem;
  color: var(--c-text-main, #e6e6e6);
  white-space: pre-wrap;
  word-break: break-all;
}

.remember-choice {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
  font-size: 0.8rem;
  color: var(--c-text-muted, #94a3b8);
  cursor: pointer;
}

.remember-choice input {
  accent-color: var(--c-primary, #00f2ff);
}

.dialog-actions {
  display: flex;
  gap: 8px;
}

.dialog-actions button {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 7px 12px;
  border: none;
  border-radius: 6px;
  font-size: 0.85rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s ease;
}

.dialog-actions button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.dialog-actions button .material-symbols-outlined {
  font-size: 16px;
}

.btn-reject {
  background: rgba(239, 68, 68, 0.12);
  color: var(--c-alert, rgb(239, 68, 68));
}

.btn-reject:hover:not(:disabled) {
  background: rgba(239, 68, 68, 0.22);
}

.btn-approve {
  background: var(--c-primary, #00f2ff);
  color: #fff;
}

.btn-approve:hover:not(:disabled) {
  filter: brightness(1.1);
}
</style>
