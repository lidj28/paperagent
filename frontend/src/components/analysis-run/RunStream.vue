<script setup lang="ts">
/**
 * 运行流 —— 中间过程的完整流水
 *
 * 归约后的块直接渲染：阶段分隔、思考、正文、工具调用、证据卡、插话、提示。
 * 工具调用默认折叠成一行（一次深读会有二三十次），出错或待审批时自动展开。
 * 审批弹窗复用 components/mcp/ToolApprovalDialog.vue，与聊天页同一套闸门。
 */
import { computed, nextTick, ref, watch } from 'vue'
import MarkdownRenderer from '@/components/chat/MarkdownRenderer.vue'
import ToolApprovalDialog from '@/components/mcp/ToolApprovalDialog.vue'
import FindingCard from './FindingCard.vue'
import type { AnalysisFinding } from '@/api/analysis'
import type { PendingApproval, RunBlock } from './useAnalysisRun'

const props = defineProps<{
  blocks: RunBlock[]
  findings: AnalysisFinding[]
  pendingApproval: PendingApproval | null
  connected: boolean
  editable: boolean
  /** finding id → 保存失败原因 */
  saveErrors: Record<string, string>
}>()

const emit = defineEmits<{
  remember: [finding: AnalysisFinding]
  anchor: [anchor: string]
  saveFinding: [findingId: string, updates: Record<string, unknown>]
  approvalResolved: []
}>()

const STAGE_LABEL: Record<string, string> = {
  plan: '规划 · 列调查清单',
  investigate: '执行 · 逐条取证',
  refute: '自我反驳 · 找能推翻自己的证据',
  finalize: '收尾 · 写报告与评分',
  done: '完成',
}

const findingMap = computed(() => {
  const m = new Map<string, AnalysisFinding>()
  for (const f of props.findings) m.set(f.id, f)
  return m
})

// ── 折叠态 ──（模板里 ref 会自动解包，所以两个集合各给一个开关函数）
const openTools = ref<Set<string>>(new Set())
const openThinking = ref<Set<string>>(new Set())

function toggleTool(id: string) {
  const next = new Set(openTools.value)
  next.has(id) ? next.delete(id) : next.add(id)
  openTools.value = next
}

function toggleThinking(id: string) {
  const next = new Set(openThinking.value)
  next.has(id) ? next.delete(id) : next.add(id)
  openThinking.value = next
}

function toolOpen(b: RunBlock): boolean {
  return openTools.value.has(b.id) || b.toolStatus === 'error' || b.toolStatus === 'pending'
}

function preview(value: unknown, limit = 400): string {
  if (value == null) return ''
  const text = typeof value === 'string' ? value : JSON.stringify(value, null, 2)
  return text.length > limit ? text.slice(0, limit) + `\n…（共 ${text.length} 字符）` : text
}

function argSummary(args?: Record<string, unknown>): string {
  if (!args) return ''
  const parts = Object.entries(args).map(([k, v]) => {
    const s = typeof v === 'string' ? v : JSON.stringify(v)
    return `${k}=${s.length > 28 ? s.slice(0, 28) + '…' : s}`
  })
  const line = parts.join(', ')
  return line.length > 80 ? line.slice(0, 80) + '…' : line
}

// ── 自动滚动：用户往上翻时不抢滚动条 ──
const scroller = ref<HTMLElement | null>(null)
const pinned = ref(true)

function onScroll() {
  const el = scroller.value
  if (!el) return
  pinned.value = el.scrollHeight - el.scrollTop - el.clientHeight < 80
}

watch(
  () => props.blocks.length,
  async () => {
    if (!pinned.value) return
    await nextTick()
    const el = scroller.value
    if (el) el.scrollTop = el.scrollHeight
  }
)

function scrollToBottom() {
  const el = scroller.value
  if (el) el.scrollTop = el.scrollHeight
  pinned.value = true
}

defineExpose({ scrollToBottom })
</script>

<template>
  <div class="stream-col">
    <header class="col-head">
      <span class="col-title">运行流</span>
      <span class="conn-dot" :class="{ live: connected }" :title="connected ? '事件流已连接' : '未连接'" />
    </header>

    <div ref="scroller" class="stream-body" @scroll="onScroll">
      <p v-if="!blocks.length" class="empty">等待分析开始…</p>

      <template v-for="b in blocks" :key="b.id">
        <!-- 阶段分隔 -->
        <div v-if="b.kind === 'stage'" class="stage-sep">
          <span class="stage-label">{{ STAGE_LABEL[b.stage || ''] || b.stage }}</span>
          <span v-if="b.round" class="stage-round">第 {{ b.round }} 轮</span>
        </div>

        <!-- 思考 -->
        <div v-else-if="b.kind === 'thinking'" class="think-block">
          <button class="think-head" @click="toggleThinking(b.id)">
            <span class="think-icon">◇</span>
            <span>思考{{ b.streaming ? '中…' : '' }}</span>
            <span class="think-toggle">{{ openThinking.has(b.id) ? '收起' : '展开' }}</span>
          </button>
          <pre v-if="openThinking.has(b.id)" class="think-body">{{ b.content }}</pre>
        </div>

        <!-- 正文 -->
        <div v-else-if="b.kind === 'text' && (b.content || '').trim()" class="text-block">
          <MarkdownRenderer :content="b.content || ''" :is-streaming="b.streaming" />
        </div>

        <!-- 工具调用 -->
        <div v-else-if="b.kind === 'tool'" class="tool-block" :class="`ts-${b.toolStatus}`">
          <button class="tool-head" @click="toggleTool(b.id)">
            <span class="tool-status-dot" />
            <span class="tool-name">{{ b.tool }}</span>
            <span class="tool-args">{{ argSummary(b.args) }}</span>
            <span class="tool-state">
              {{
                b.toolStatus === 'running' ? '执行中'
                : b.toolStatus === 'pending' ? '待批准'
                : b.toolStatus === 'error' ? '失败' : '完成'
              }}
            </span>
          </button>
          <div v-if="toolOpen(b)" class="tool-body">
            <div class="tool-sec">
              <span class="tool-sec-label">参数</span>
              <pre class="tool-pre">{{ preview(b.args, 600) }}</pre>
            </div>
            <div v-if="b.result !== undefined" class="tool-sec">
              <span class="tool-sec-label">结果</span>
              <pre class="tool-pre">{{ preview(b.result, 1200) }}</pre>
            </div>
          </div>
        </div>

        <!-- 证据卡 -->
        <div v-else-if="b.kind === 'finding' && findingMap.get(b.findingId || '')" class="finding-wrap">
          <FindingCard
            :finding="findingMap.get(b.findingId || '')!"
            :editable="editable"
            :save-error="saveErrors[b.findingId || '']"
            @remember="emit('remember',$event)"
            @anchor="a => emit('anchor', a)"
            @save="(id, updates) => emit('saveFinding', id, updates)"
          />
        </div>

        <!-- 插话 -->
        <div v-else-if="b.kind === 'interject'" class="interject-block">
          <span class="interject-tag">你的插话{{ b.applied ? ' · 已生效' : ' · 下一轮生效' }}</span>
          <p class="interject-text">{{ b.content }}</p>
        </div>

        <!-- 提示 -->
        <div v-else-if="b.kind === 'notice'" class="notice-block" :class="`lv-${b.level}`">
          {{ b.content }}
        </div>
      </template>

      <Transition name="approval-expand">
        <ToolApprovalDialog
          v-if="pendingApproval"
          :request-id="pendingApproval.requestId"
          :tool-name="pendingApproval.toolName"
          :server-name="pendingApproval.serverName"
          :permission-tool="pendingApproval.permissionTool"
          :arguments="pendingApproval.arguments"
          :timeout="60"
          @approved="emit('approvalResolved')"
          @rejected="emit('approvalResolved')"
          @expired="emit('approvalResolved')"
        />
      </Transition>
    </div>

    <button v-if="!pinned" class="jump-btn" @click="scrollToBottom">↓ 回到最新</button>
  </div>
</template>

<style scoped>
.stream-col {
  position: relative;
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  background: var(--bg-main);
}

.col-head {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  padding: 0.75rem 0.9rem;
  border-bottom: var(--border-base);
  flex-shrink: 0;
}

.col-title {
  font-family: var(--font-head);
  font-size: 0.95rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--c-text-main);
}

.conn-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--c-text-muted);
  opacity: 0.5;
}

.conn-dot.live {
  background: var(--c-success);
  opacity: 1;
  box-shadow: 0 0 6px var(--c-success);
}

.stream-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 0.7rem 0.9rem 1.5rem;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.empty {
  font-size: 0.8rem;
  color: var(--c-text-muted);
  margin: 0;
}

/* 阶段 */
.stage-sep {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin: 0.5rem 0 0.1rem;
}

.stage-sep::after {
  content: '';
  flex: 1;
  height: 1px;
  background: var(--c-border);
}

.stage-label {
  font-family: var(--font-head);
  font-size: 0.78rem;
  letter-spacing: 0.05em;
  color: var(--c-primary);
}

.stage-round {
  font-size: 0.68rem;
  color: var(--c-text-muted);
}

/* 思考 */
.think-block {
  border: var(--border-base);
  border-radius: 8px;
  background: var(--bg-panel);
}

.think-head {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 0.4rem;
  background: none;
  border: none;
  color: var(--c-text-muted);
  font-family: var(--font-body);
  font-size: 0.75rem;
  padding: 0.4rem 0.55rem;
  cursor: pointer;
  text-align: left;
}

.think-icon {
  color: var(--c-primary);
}

.think-toggle {
  margin-left: auto;
  font-size: 0.68rem;
}

.think-body {
  margin: 0;
  padding: 0 0.55rem 0.5rem;
  font-size: 0.73rem;
  line-height: 1.6;
  color: var(--c-text-muted);
  white-space: pre-wrap;
  word-break: break-word;
  font-family: var(--font-body);
  max-height: 22rem;
  overflow-y: auto;
}

/* 正文 */
.text-block {
  font-size: 0.82rem;
  line-height: 1.7;
  color: var(--c-text-main);
}

/* 工具 */
.tool-block {
  border: var(--border-base);
  border-radius: 8px;
  background: var(--bg-panel);
  overflow: hidden;
}

.tool-head {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 0.45rem;
  background: none;
  border: none;
  padding: 0.35rem 0.55rem;
  cursor: pointer;
  text-align: left;
  color: var(--c-text-main);
  font-family: var(--font-body);
}

.tool-status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex-shrink: 0;
  background: var(--c-text-muted);
}

.ts-running .tool-status-dot {
  background: var(--c-primary);
  animation: pulse 1.2s ease-in-out infinite;
}

.ts-done .tool-status-dot {
  background: var(--c-success);
}

.ts-error .tool-status-dot {
  background: var(--c-alert);
}

.ts-pending .tool-status-dot {
  background: var(--c-warning);
}

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.25; }
}

.tool-name {
  font-family: var(--font-head);
  font-size: 0.78rem;
  letter-spacing: 0.03em;
  flex-shrink: 0;
}

.tool-args {
  font-size: 0.7rem;
  color: var(--c-text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
}

.tool-state {
  font-size: 0.68rem;
  color: var(--c-text-muted);
  flex-shrink: 0;
}

.ts-error .tool-state {
  color: var(--c-alert);
}

.ts-pending .tool-state {
  color: var(--c-warning);
}

.tool-body {
  border-top: var(--border-base);
  padding: 0.4rem 0.55rem;
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
}

.tool-sec-label {
  font-size: 0.68rem;
  color: var(--c-text-muted);
}

.tool-pre {
  margin: 0.15rem 0 0;
  font-size: 0.7rem;
  line-height: 1.5;
  color: var(--c-text-main);
  background: var(--bg-main);
  border-radius: 6px;
  padding: 0.35rem 0.45rem;
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 18rem;
  overflow-y: auto;
}

/* 插话 */
.interject-block {
  border: 1px solid rgba(0, 242, 255, 0.35);
  border-radius: 8px;
  background: var(--c-primary-dim);
  padding: 0.4rem 0.55rem;
}

.interject-tag {
  font-family: var(--font-head);
  font-size: 0.68rem;
  letter-spacing: 0.04em;
  color: var(--c-primary);
}

.interject-text {
  margin: 0.2rem 0 0;
  font-size: 0.78rem;
  line-height: 1.55;
  color: var(--c-text-main);
  word-break: break-word;
}

/* 提示 */
.notice-block {
  font-size: 0.73rem;
  line-height: 1.5;
  color: var(--c-text-muted);
  padding: 0.2rem 0.1rem;
}

.notice-block.lv-good {
  color: var(--c-success);
}

.notice-block.lv-warn {
  color: var(--c-warning);
}

.notice-block.lv-error {
  color: var(--c-alert);
}

.jump-btn {
  position: absolute;
  right: 1rem;
  bottom: 0.9rem;
  background: var(--bg-card);
  border: var(--border-accent);
  color: var(--c-primary);
  font-size: 0.72rem;
  font-family: var(--font-body);
  padding: 0.25rem 0.6rem;
  border-radius: 12px;
  cursor: pointer;
}

.approval-expand-enter-active,
.approval-expand-leave-active {
  transition: opacity 0.2s ease, transform 0.2s ease;
}

.approval-expand-enter-from,
.approval-expand-leave-to {
  opacity: 0;
  transform: translateY(6px);
}
</style>
