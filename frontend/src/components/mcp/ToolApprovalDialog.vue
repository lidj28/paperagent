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
  /** 权限键；「记住选择」写回的是它。内置工具可能带后缀（execute_code:network），
   *  与 toolName 不同 —— 缺省时退回 toolName（MCP 工具两者一致）。 */
  permissionTool?: string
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

/** 内置工具（伪 server "builtin"）= 本机代码执行，展示方式与 MCP 工具不同：
 *  代码要直接摊开给用户看，不能藏在「展开参数」后面。 */
const isBuiltin = computed(() => props.serverName === 'builtin')

/** 「记住选择」要写的权限键 */
const permissionKey = computed(() => props.permissionTool || props.toolName)

/** 要执行的代码正文：execute_code 给 code，run_skill_script 给脚本路径 */
const codeBody = computed(() => {
  const code = props.arguments.code
  return typeof code === 'string' ? code : ''
})

const scriptTarget = computed(() => {
  const { skill, script } = props.arguments as { skill?: unknown; script?: unknown }
  if (typeof skill === 'string' && typeof script === 'string') return `${skill}/${script}`
  return ''
})

/** 联网执行走独立权限键（execute_code:network），要单独标红 */
const allowsNetwork = computed(
  () => permissionKey.value.endsWith(':network') || props.arguments.allow_network === true
)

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
        await mcpApi.setToolPermission(props.serverName, permissionKey.value, 'auto')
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
        await mcpApi.setToolPermission(props.serverName, permissionKey.value, 'deny')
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
  <div class="approval-dialog" :class="{ builtin: isBuiltin }">
    <div class="dialog-header">
      <span class="material-symbols-outlined icon">{{ isBuiltin ? 'terminal' : 'security' }}</span>
      <h3>{{ isBuiltin ? '本地 Python 沙箱' : '工具调用审批' }}</h3>
      <span class="countdown" :class="{ urgent: remainingTime <= 10 }">
        {{ remainingTime }}s
      </span>
    </div>

    <div class="dialog-content">
      <p class="description">
        {{ isBuiltin ? '模型请求在你的电脑上执行以下代码：' : '以下工具请求您的批准后执行：' }}
      </p>

      <!-- 联网执行是独立的一次授权，单独标红 -->
      <div v-if="isBuiltin && allowsNetwork" class="network-warning">
        <span class="material-symbols-outlined">warning</span>
        此次执行将允许访问网络
      </div>

      <!-- 内置沙箱：代码直接摊开，不藏在折叠里 -->
      <template v-if="isBuiltin">
        <div v-if="scriptTarget" class="info-row script-row">
          <span class="label">脚本</span>
          <span class="value tool-name">{{ scriptTarget }}</span>
        </div>
        <pre v-if="codeBody" class="code-body">{{ codeBody }}</pre>
        <div class="info-row args-row">
          <span class="label">参数</span>
          <span class="value args-preview" @click="showArgs = !showArgs">
            {{ argsPreview }}
            <span class="material-symbols-outlined expand-icon">
              {{ showArgs ? 'expand_less' : 'expand_more' }}
            </span>
          </span>
        </div>
      </template>

      <div v-else class="tool-info">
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

/* ===== 内置 Python 沙箱专用 ===== */
.approval-dialog.builtin {
  border-left-color: var(--c-warning, #f59e0b);
}

.approval-dialog.builtin .dialog-header .icon {
  color: var(--c-warning, #f59e0b);
}

.network-warning {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 8px;
  padding: 6px 10px;
  border-radius: 6px;
  background: rgba(239, 68, 68, 0.12);
  color: var(--c-alert, rgb(239, 68, 68));
  font-size: 0.8rem;
  font-weight: 500;
}

.network-warning .material-symbols-outlined {
  font-size: 16px;
}

.script-row {
  padding-bottom: 6px;
}

.code-body {
  margin: 0 0 8px 0;
  padding: 8px 10px;
  max-height: 220px;
  overflow: auto;
  background: var(--bg-panel, rgba(20, 26, 35, 0.7));
  border: 1px solid var(--c-border, rgba(255, 255, 255, 0.1));
  border-radius: 6px;
  font-family: var(--font-mono, 'Consolas', 'Monaco', monospace);
  font-size: 0.75rem;
  line-height: 1.5;
  color: var(--c-text-main, #e6e6e6);
  white-space: pre;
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
