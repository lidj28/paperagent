<script setup lang="ts">
/**
 * 底部干预条 —— 插话 / 暂停 / 终止 / 轮次预算
 *
 * 四种干预都在**轮次边界**生效，不打断进行中的工具调用。这一点要让用户看见，
 * 否则点了暂停发现工具还在跑会以为按钮坏了。
 */
import { ref, computed } from 'vue'

const props = defineProps<{
  canIntervene: boolean
  paused: boolean
  /** 已请求暂停但还没走到轮次边界 */
  pauseRequested: boolean
  done: boolean
  historical: boolean
  awaitingBudget: boolean
  roundsUsed: number
  budget: number
  stage: string
  busy: boolean
}>()

const emit = defineEmits<{
  intervene: [message: string]
  pause: []
  resume: []
  abort: []
  grantBudget: [extra: number]
  finalize: []
  restart: []
}>()

const draft = ref('')
const extraRounds = ref(10)

const STAGE_LABEL: Record<string, string> = {
  plan: '规划',
  investigate: '执行',
  refute: '自我反驳',
  finalize: '收尾',
  done: '完成',
}

const stageText = computed(() => STAGE_LABEL[props.stage] || props.stage)

const statusText = computed(() => {
  if (props.historical) return '历史快照'
  if (props.done) return '已结束'
  if (props.awaitingBudget) return '等你决定'
  if (props.paused) return '已暂停'
  if (props.pauseRequested) return '暂停中'
  return '进行中'
})

const statusClass = computed(() => {
  if (props.historical || props.done) return 'st-done'
  if (props.awaitingBudget || props.paused || props.pauseRequested) return 'st-warn'
  return 'st-live'
})

function send() {
  const text = draft.value.trim()
  if (!text || !props.canIntervene) return
  emit('intervene', text)
  draft.value = ''
}

function onEnter(e: KeyboardEvent) {
  if (e.shiftKey) return
  e.preventDefault()
  send()
}
</script>

<template>
  <footer class="bar">
    <!-- 预算耗尽：优先级最高，盖住普通插话框 -->
    <div v-if="awaitingBudget && canIntervene" class="budget-prompt">
      <span class="bp-text">
        已用满 {{ budget }} 轮预算。加轮次让它继续查，还是让它用现有结论收尾？
      </span>
      <div class="bp-actions">
        <input v-model.number="extraRounds" class="bp-input" type="number" min="1" max="50" />
        <button class="btn primary" :disabled="busy" @click="emit('grantBudget', extraRounds)">
          加 {{ extraRounds }} 轮
        </button>
        <button class="btn" :disabled="busy" @click="emit('finalize')">就此收尾</button>
      </div>
    </div>

    <div class="row">
      <textarea
        v-model="draft"
        class="input"
        rows="1"
        :disabled="!canIntervene"
        :placeholder="
          canIntervene
            ? '插话给 agent（下一轮生效）… Enter 发送，Shift+Enter 换行'
            : historical ? '这是历史快照，不能再干预' : '运行已结束'
        "
        @keydown.enter="onEnter"
      />

      <button class="btn primary" :disabled="!canIntervene || !draft.trim() || busy" @click="send">
        发送
      </button>

      <div class="divider" />

      <template v-if="canIntervene">
        <button v-if="paused" class="btn primary" :disabled="busy" @click="emit('resume')">▶ 继续</button>
        <button v-else class="btn" :disabled="busy || pauseRequested" @click="emit('pause')">
          {{ pauseRequested ? '暂停中…' : '⏸ 暂停' }}
        </button>
        <!-- 终止不受 busy 闸门约束：别的干预请求卡住时，这恰恰是唯一该保底可用的动作 -->
        <button class="btn danger" @click="emit('abort')">⏹ 终止</button>
      </template>
      <!-- 历史快照同样要能重开一次分析，否则这一页没有任何发起入口 -->
      <button v-else class="btn primary" :disabled="busy" @click="emit('restart')">
        重新分析
      </button>

      <div class="status">
        <span class="st-dot" :class="statusClass" />
        <span class="st-text">{{ statusText }} · {{ stageText }}</span>
        <span class="rounds">轮次 {{ roundsUsed }}/{{ budget || '—' }}</span>
      </div>
    </div>

    <p v-if="canIntervene" class="hint">
      干预在轮次边界生效 —— 正在跑的工具调用会先跑完，不会被打断。
    </p>
  </footer>
</template>

<style scoped>
.bar {
  flex-shrink: 0;
  border-top: var(--border-base);
  background: var(--bg-panel);
  padding: 0.5rem 0.85rem 0.4rem;
}

.budget-prompt {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  flex-wrap: wrap;
  border: 1px solid rgba(250, 173, 20, 0.5);
  background: rgba(250, 173, 20, 0.1);
  border-radius: 8px;
  padding: 0.4rem 0.6rem;
  margin-bottom: 0.45rem;
}

.bp-text {
  font-size: 0.78rem;
  line-height: 1.5;
  color: var(--c-text-main);
  flex: 1;
  min-width: 14rem;
}

.bp-actions {
  display: flex;
  align-items: center;
  gap: 0.35rem;
}

.bp-input {
  width: 3.4rem;
  background: var(--bg-main);
  border: var(--border-base);
  border-radius: 5px;
  color: var(--c-text-main);
  font-family: var(--font-body);
  font-size: 0.75rem;
  padding: 0.2rem 0.35rem;
}

.row {
  display: flex;
  align-items: center;
  gap: 0.4rem;
}

.input {
  flex: 1;
  min-width: 0;
  background: var(--bg-main);
  border: var(--border-base);
  border-radius: 8px;
  color: var(--c-text-main);
  font-family: var(--font-body);
  font-size: 0.8rem;
  line-height: 1.5;
  padding: 0.4rem 0.55rem;
  resize: none;
  max-height: 6rem;
}

.input:focus {
  outline: none;
  border-color: var(--c-primary);
}

.input:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.btn {
  flex-shrink: 0;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-family: var(--font-body);
  font-size: 0.75rem;
  padding: 0.3rem 0.6rem;
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.15s;
  white-space: nowrap;
}

.btn:hover:not(:disabled) {
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.btn.primary {
  color: var(--c-primary);
  border-color: rgba(0, 242, 255, 0.4);
}

.btn.danger {
  color: var(--c-alert);
  border-color: rgba(255, 62, 62, 0.4);
}

.btn.danger:hover:not(:disabled) {
  color: var(--c-alert);
  border-color: var(--c-alert);
  background: rgba(255, 62, 62, 0.1);
}

.divider {
  width: 1px;
  height: 1.2rem;
  background: var(--c-border);
  flex-shrink: 0;
}

.status {
  display: flex;
  align-items: center;
  gap: 0.35rem;
  flex-shrink: 0;
  padding-left: 0.2rem;
}

.st-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--c-text-muted);
}

.st-dot.st-live {
  background: var(--c-success);
  box-shadow: 0 0 6px var(--c-success);
}

.st-dot.st-warn {
  background: var(--c-warning);
}

.st-text {
  font-size: 0.72rem;
  color: var(--c-text-muted);
}

.rounds {
  font-family: var(--font-head);
  font-size: 0.72rem;
  letter-spacing: 0.03em;
  color: var(--c-primary);
}

.hint {
  margin: 0.3rem 0 0;
  font-size: 0.66rem;
  color: var(--c-text-muted);
  opacity: 0.75;
}
</style>
