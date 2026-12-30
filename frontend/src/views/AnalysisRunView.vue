<script setup lang="ts">
/**
 * 深度分析运行中心 —— 三栏 + 底部干预条
 *
 * 左：模型自己列的待办清单（勾选态实时更新，可重跑）
 * 中：完整运行流（思考 / 工具 / 证据卡 / 插话 / 审批）
 * 右：渐进成型的报告（结论带锚点，点击跳 pdf-reader 对应页）
 * 下：插话 / 暂停 / 终止 / 轮次预算
 *
 * 运行跑在后端后台任务里：关页面、刷新、断网都不中断，重进来按 index 续读。
 */
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useToast } from '@/composables/useToast'
import { getPaper, importToPdfReader, type Paper } from '@/api/paperFeed'
import {
  abortRun,
  anchorPage,
  finalizeRun,
  grantBudget,
  interveneRun,
  listPaperRuns,
  patchFinding,
  pauseRun,
  rerunTodo,
  resumeRun,
  startAnalysisRun,
  type AnalysisRunSummary,
  type StartRunOptions,
} from '@/api/analysis'
import { useAnalysisRun } from '@/components/analysis-run/useAnalysisRun'
import TodoList from '@/components/analysis-run/TodoList.vue'
import RunStream from '@/components/analysis-run/RunStream.vue'
import ReportPane from '@/components/analysis-run/ReportPane.vue'
import InterveneBar from '@/components/analysis-run/InterveneBar.vue'
import ProfilePickerModal from '@/components/workspace/ProfilePickerModal.vue'
import ResearchEditor from '@/components/research/ResearchEditor.vue'
import type { RecordSource } from '@/api/research'
import { getProfileAnalysisDefaults, type AgentProfile } from '@/api/agentProfiles'

const route = useRoute()
const router = useRouter()
const toast = useToast()
const run = useAnalysisRun()

const paperId = computed(() => String(route.params.paperId || ''))

const paper = ref<Paper | null>(null)
const researchSource = ref<RecordSource>()

function rememberFinding(finding: { id: string; claim: string }) {
  if (!run.runId.value) return
  researchSource.value = {
    title: paper.value?.title || paperId.value,
    run_id: run.runId.value,
    finding_id: finding.id,
    claim: finding.claim,
  }
}
const loadingPaper = ref(true)
const history = ref<AnalysisRunSummary[]>([])
const busy = ref(false)
const starting = ref(false)
/** finding id → 保存失败原因（锚点越界等），回灌给证据卡重开编辑框 */
const saveErrors = reactive<Record<string, string>>({})

// 启动配置：字段与后端 AnalysisConfig 一一对应，不做前端专属开关
const initialSwitches = {
  self_refute: true,
  web_search: true,
  skills: true,
  code_exec: true,
  history_search: true,
}
const launchConfig = reactive<StartRunOptions>({ ...initialSwitches })
let manualConfig: StartRunOptions | undefined
let loadId = 0
const loadingProfile = ref(false)
const validBudget = computed(() => {
  const n = launchConfig.budget
  return n === undefined || (Number.isInteger(n) && n >= 4 && n <= 200)
})

// ---------------------------------------------------------------- 已有方案
/**
 * profile 只提供默认值，请求里显式写了的字段以请求为准（routes/analysis.py 的
 * `{**defaults, **fields}`）。launchConfig 里那六个字段是永远显式发出去的，
 * 所以选了 profile 必须把它们**预填**到卡上 —— 否则 profile 等于点了没反应。
 */
const pickerOpen = ref(false)
const pickedProfile = ref<AgentProfile | null>(null)
/** profile 带来的、启动卡上没有对应控件的那些默认值，只读展示 */
const profileExtras = ref<{ label: string; value: string }[]>([])

const effortLabels: Record<string, string> = {
  low: '浮想', medium: '斟酌', high: '沉思', very_high: '穷究', xhigh: '穷究',
}

async function onPickProfile(p: AgentProfile) {
  pickerOpen.value = false
  const request = ++loadId
  loadingProfile.value = true
  try {
    const d = await getProfileAnalysisDefaults(p.id)
    if (request !== loadId) return
    if (!pickedProfile.value) manualConfig = { ...launchConfig }
    pickedProfile.value = p
    Object.assign(launchConfig, initialSwitches, { profile_id: p.id, budget: d.budget })
    for (const key of ['self_refute', 'web_search', 'skills', 'code_exec', 'history_search'] as const) {
      if (typeof d[key] === 'boolean') launchConfig[key] = d[key]
    }
    // 卡上没有控件的，如实列出来，别让它们悄悄生效
    const extras: { label: string; value: string }[] = []
    if (d.history_top_k != null && launchConfig.history_search) extras.push({ label: '历史召回', value: `${d.history_top_k} 篇` })
    if (d.reasoning_effort) {
      extras.push({ label: '思考强度', value: effortLabels[String(d.reasoning_effort)] || String(d.reasoning_effort) })
    }
    if (d.model_id) extras.push({ label: '模型', value: String(d.model_id) })
    if (d.mcp_mode && d.mcp_mode !== 'off') {
      extras.push({
        label: 'MCP',
        value: d.mcp_mode === 'auto' ? '全部已启用服务' : `${(d.mcp_servers || []).length} 个服务`,
      })
    }
    if (d.knowledge_base_ids?.length) extras.push({ label: '知识库', value: `${d.knowledge_base_ids.length} 个` })
    profileExtras.value = extras
  } catch (e: any) {
    if (request === loadId) toast.error(detail(e) || '读取配置失败')
  } finally {
    if (request === loadId) loadingProfile.value = false
  }
}

function clearProfile() {
  loadId++
  loadingProfile.value = false
  Object.assign(launchConfig, { budget: undefined }, manualConfig || initialSwitches)
  manualConfig = undefined
  pickedProfile.value = null
  profileExtras.value = []
  delete launchConfig.profile_id
}

const hasRun = computed(() => !!run.runId.value)

const authors = computed(() => {
  const raw = paper.value?.authors
  if (!raw) return ''
  const list = Array.isArray(raw) ? raw : String(raw).split(/[,;、]/)
  return list.slice(0, 4).map(a => a.trim()).filter(Boolean).join(', ') + (list.length > 4 ? ' 等' : '')
})

/** 库里存的是完整时间戳（2025-12-22 18:51:48+00:00），顶栏只要日期 */
const publishedDate = computed(() => (paper.value?.published_date || '').slice(0, 10))

// ---------------------------------------------------------------- 装载
onMounted(async () => {
  await Promise.all([loadPaper(), loadHistory()])
  const routeRunId = route.params.runId ? String(route.params.runId) : ''
  if (routeRunId) {
    await run.open(routeRunId)
  } else {
    const found = await run.openLatestForPaper(paperId.value)
    if (found) syncRouteRunId(run.runId.value)
  }
})

onBeforeUnmount(() => run.dispose())

async function loadPaper() {
  loadingPaper.value = true
  try {
    paper.value = await getPaper(paperId.value)
  } catch {
    toast.error('论文加载失败')
  } finally {
    loadingPaper.value = false
  }
}

async function loadHistory() {
  const { runs, default_budget } = await listPaperRuns(paperId.value, 20)
  history.value = runs
  // 历史记录可能在用户选择方案或手工填写轮次后才到达。
  if (manualConfig && manualConfig.budget == null) manualConfig.budget = default_budget
  if (launchConfig.budget == null && !launchConfig.profile_id) launchConfig.budget = default_budget
}

function syncRouteRunId(runId: string) {
  if (!runId || String(route.params.runId || '') === runId) return
  router.replace({ path: `/papers/${paperId.value}/run/${runId}` })
}

// ---------------------------------------------------------------- 启动
async function start() {
  if (starting.value || loadingProfile.value || !validBudget.value) return
  starting.value = true
  try {
    const res = await startAnalysisRun(paperId.value, { ...launchConfig })
    await run.open(res.run_id)
    syncRouteRunId(res.run_id)
    await loadHistory()
  } catch (e: any) {
    toast.error(detail(e) || '启动失败')
  } finally {
    starting.value = false
  }
}

async function openRun(runId: string) {
  if (!runId || runId === run.runId.value) return
  await run.open(runId)
  syncRouteRunId(runId)
}

/** 重新分析：后端对同一篇进行中的运行会直接复用，所以这里必然是新的一次 */
async function restart() {
  run.reset()
  await start()
}

// ---------------------------------------------------------------- 干预
function detail(e: any): string {
  return e?.response?.data?.detail || e?.message || ''
}

async function guarded(fn: () => Promise<unknown>, okMessage?: string) {
  // 静默 return 会让没接 busy 的按钮（如待办的「重跑」）点了像没反应，给个交代
  if (busy.value) {
    toast.info('上一个操作还没完成，稍等一下')
    return
  }
  busy.value = true
  try {
    await fn()
    if (okMessage) toast.success(okMessage)
  } catch (e: any) {
    toast.error(detail(e) || '操作失败')
    // 409/404 多半是前端状态过期了，拉一次快照对齐
    await run.refreshStatus()
  } finally {
    busy.value = false
  }
}

const onIntervene = (message: string) =>
  guarded(() => interveneRun(run.runId.value, message))

const onPause = () => guarded(() => pauseRun(run.runId.value))
const onResume = () => guarded(() => resumeRun(run.runId.value))

/** 终止刻意不走 busy 闸门：别的干预卡住时，这是唯一该保底可用的动作 */
async function onAbort() {
  try {
    await abortRun(run.runId.value)
    run.pushNotice('已请求终止 —— 当前这一轮工具调用跑完后停止', 'warn')
  } catch (e: any) {
    toast.error(detail(e) || '终止失败')
    await run.refreshStatus()
  }
}

const onGrantBudget = (extra: number) => guarded(() => grantBudget(run.runId.value, extra))
const onFinalize = () => guarded(() => finalizeRun(run.runId.value))

const onRerunTodo = (todoId: string, note: string) =>
  guarded(() => rerunTodo(run.runId.value, todoId, note))

/** 加一条待办没有独立接口 —— 清单归模型维护，这里如实走插话 */
const onAddTodo = (text: string) =>
  guarded(
    () => interveneRun(run.runId.value, `请往调查清单里加一条待办：${text}。用 update_todos 提交。`),
    '已发给模型'
  )

async function onSaveFinding(findingId: string, updates: Record<string, unknown>) {
  delete saveErrors[findingId]
  try {
    await patchFinding(run.runId.value, findingId, updates as any)
  } catch (e: any) {
    saveErrors[findingId] = detail(e) || '保存失败'
    toast.error(saveErrors[findingId])
  }
}

// ---------------------------------------------------------------- 锚点跳转
async function onAnchor(anchor: string) {
  const page = anchorPage(anchor)
  if (page === null) {
    // 外部证据：URL 开新标签，paper_id 之类的就复制出来
    if (/^https?:\/\//i.test(anchor)) window.open(anchor, '_blank', 'noopener')
    else toast.info(anchor)
    return
  }
  await openPdf(page)
}

async function openPdf(page?: number) {
  try {
    const resp = await importToPdfReader(paperId.value)
    if (!resp?.session_id) {
      toast.error('该论文还没有可读的 PDF')
      return
    }
    router.push({
      path: `/pdf-reader/${resp.session_id}`,
      query: page ? { page: String(page) } : {},
    })
  } catch (e: any) {
    toast.error(detail(e) || '打开 PDF 失败')
  }
}

// 审批弹窗处理完就清掉；结果本身会通过 tool_result 事件回来
function onApprovalResolved() {
  run.pendingApproval.value = null
}

// 运行结束后刷新历史列表，让下拉框能看到这一次
watch(
  () => run.done.value,
  done => {
    if (done) void loadHistory()
  }
)

function runLabel(r: AnalysisRunSummary): string {
  const time = (r.created_at || '').replace('T', ' ').slice(5, 16)
  const status =
    r.status === 'done' ? '完成' : r.status === 'failed' ? '失败' : r.status === 'paused' ? '暂停' : r.status === 'running' ? '进行中' : '中止'
  return `${time} · ${status} · ${r.rounds_used} 轮`
}
</script>

<template>
  <div class="run-view">
    <!-- 顶栏 -->
    <header class="top-bar">
      <button class="back-btn" @click="router.push('/papers')">←</button>
      <div class="paper-meta">
        <h1 class="paper-title">{{ paper?.title || (loadingPaper ? '加载中…' : paperId) }}</h1>
        <p class="paper-sub">
          <span v-if="authors">{{ authors }}</span>
          <span v-if="publishedDate"> · {{ publishedDate }}</span>
          <span v-if="run.pageCount.value"> · {{ run.pageCount.value }} 页</span>
        </p>
      </div>
      <div class="top-actions">
        <select
          v-if="history.length"
          class="run-select"
          :value="run.runId.value"
          @change="openRun(($event.target as HTMLSelectElement).value)"
        >
          <!-- 没打开任何运行时，浏览器会把第一项显示成选中态，像是已经开着某次运行 -->
          <option v-if="!run.runId.value" value="">历史运行…</option>
          <option v-for="r in history" :key="r.id" :value="r.id">{{ runLabel(r) }}</option>
        </select>
        <button class="ghost-btn" @click="openPdf()">PDF 阅读器</button>
      </div>
    </header>

    <!-- 未启动：启动面板 -->
    <div v-if="!hasRun" class="launch-wrap">
      <div class="launch-card">
        <h2 class="launch-title">深度分析</h2>
        <p class="launch-desc">
          agent 会先读大纲、自己列出这篇要查的问题，然后逐条取证 ——
          每条结论都挂可点回原文的页码锚点。过程全程可见，随时能插话、暂停、改结论、退回重跑。
        </p>

        <div class="cfg-grid">
          <!-- 选择方案后仍可逐项修改本次参数。 -->
          <div class="cfg-row profile-row">
            <span class="cfg-label">已有方案</span>
            <button class="profile-btn" @click="pickerOpen = true">
              {{ loadingProfile ? '读取中…' : pickedProfile ? pickedProfile.name : '选择…' }}
            </button>
            <button v-if="pickedProfile" class="profile-clear" title="不使用配置" @click="clearProfile">×</button>
            <span class="cfg-hint">
              {{ pickedProfile ? '已填入方案默认值，可继续调整' : '未选择时使用下方设置' }}
            </span>
          </div>
          <div v-if="profileExtras.length" class="profile-extras">
            <span class="extras-note">该配置另外带来（卡上无对应开关）：</span>
            <span v-for="ex in profileExtras" :key="ex.label" class="extra-chip">
              {{ ex.label }} · {{ ex.value }}
            </span>
          </div>

          <label class="cfg-row">
            <span class="cfg-label">轮次预算</span>
            <input v-model.number="launchConfig.budget" class="cfg-num" type="number" min="4" max="200" />
            <span class="cfg-hint">软上限，到点会停下来问你加不加</span>
          </label>
          <label class="cfg-row">
            <input v-model="launchConfig.self_refute" type="checkbox" />
            <span class="cfg-label">自我反驳</span>
            <span class="cfg-hint">写报告前先去找能推翻自己结论的证据</span>
          </label>
          <label class="cfg-row">
            <input v-model="launchConfig.web_search" type="checkbox" />
            <span class="cfg-label">联网搜索</span>
            <span class="cfg-hint">核对外部主张与前作</span>
          </label>
          <label class="cfg-row">
            <input v-model="launchConfig.history_search" type="checkbox" />
            <span class="cfg-label">检索历史分析</span>
            <span class="cfg-hint">与你读过的论文横向对齐</span>
          </label>
          <label class="cfg-row">
            <input v-model="launchConfig.skills" type="checkbox" />
            <span class="cfg-label">技能包</span>
            <span class="cfg-hint">同行评审、统计分析等，由它按需加载</span>
          </label>
          <label class="cfg-row">
            <input v-model="launchConfig.code_exec" type="checkbox" />
            <span class="cfg-label">代码执行</span>
            <span class="cfg-hint">复算论文里的数字，执行前需你批准</span>
          </label>
        </div>

        <p v-if="!validBudget" class="launch-error">轮次预算应为 4 到 200 的整数。</p>
        <button class="start-btn" :disabled="starting || loadingProfile || !validBudget" @click="start">
          {{ starting ? '启动中…' : '开始深读' }}
        </button>

        <p v-if="run.error.value" class="launch-error">{{ run.error.value }}</p>
      </div>

      <ProfilePickerModal
        v-if="pickerOpen"
        @select="onPickProfile"
        @close="pickerOpen = false"
      />
    </div>

    <!-- 三栏 -->
    <template v-else>
      <div class="columns">
        <TodoList
          class="col col-todo"
          :todos="run.todos.value"
          :can-intervene="run.canIntervene.value"
          @rerun="onRerunTodo"
          @add="onAddTodo"
        />
        <RunStream
          class="col col-stream"
          :blocks="run.blocks"
          :findings="run.findings.value"
          :pending-approval="run.pendingApproval.value"
          :connected="run.connected.value"
          :editable="run.canIntervene.value"
          :save-errors="saveErrors"
          @anchor="onAnchor"
          @save-finding="onSaveFinding"
          @approval-resolved="onApprovalResolved"
          @remember="rememberFinding"
        />
        <ReportPane
          class="col col-report"
          :findings="run.findings.value"
          :report="run.report.value"
          :editable="run.canIntervene.value"
          :save-errors="saveErrors"
          @anchor="onAnchor"
          @save-finding="onSaveFinding"
          @open-pdf="openPdf()"
          @remember="rememberFinding"
        />
      </div>

      <ResearchEditor v-if="researchSource" :source="researchSource"
        @saved="researchSource=undefined" @close="researchSource=undefined" />
      <InterveneBar
        :can-intervene="run.canIntervene.value"
        :paused="run.paused.value"
        :pause-requested="run.pauseRequested.value"
        :done="run.done.value"
        :historical="run.historical.value"
        :awaiting-budget="run.awaitingBudget.value"
        :rounds-used="run.roundsUsed.value"
        :budget="run.budget.value"
        :stage="run.stage.value"
        :busy="busy"
        @intervene="onIntervene"
        @pause="onPause"
        @resume="onResume"
        @abort="onAbort"
        @grant-budget="onGrantBudget"
        @finalize="onFinalize"
        @restart="restart"
      />
    </template>
  </div>
</template>

<style scoped>
.run-view {
  display: flex;
  flex-direction: column;
  height: 100vh;
  min-height: 0;
  background: var(--bg-main);
  color: var(--c-text-main);
}

/* 顶栏 */
.top-bar {
  display: flex;
  align-items: center;
  gap: 0.7rem;
  padding: 0.55rem 0.9rem;
  border-bottom: var(--border-base);
  background: var(--bg-panel);
  flex-shrink: 0;
}

.back-btn {
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.9rem;
  width: 1.8rem;
  height: 1.8rem;
  border-radius: 6px;
  cursor: pointer;
  flex-shrink: 0;
}

.back-btn:hover {
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.paper-meta {
  min-width: 0;
  flex: 1;
}

.paper-title {
  margin: 0;
  font-family: var(--font-head);
  font-size: 1.05rem;
  font-weight: 600;
  letter-spacing: 0.01em;
  line-height: 1.3;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  /* base.css 对 h1~h4 统一 uppercase，论文标题按原文大小写显示 */
  text-transform: none;
}

.paper-sub {
  margin: 0.1rem 0 0;
  font-size: 0.72rem;
  color: var(--c-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.top-actions {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  flex-shrink: 0;
}

.run-select {
  background: var(--bg-card);
  border: var(--border-base);
  border-radius: 6px;
  color: var(--c-text-main);
  font-family: var(--font-body);
  font-size: 0.72rem;
  padding: 0.22rem 0.4rem;
  max-width: 13rem;
}

.ghost-btn {
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-family: var(--font-body);
  font-size: 0.72rem;
  padding: 0.25rem 0.55rem;
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.15s;
}

.ghost-btn:hover {
  color: var(--c-primary);
  border-color: var(--c-primary);
}

/* 启动面板 */
.launch-wrap {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1.5rem;
  overflow-y: auto;
}

.launch-card {
  width: min(38rem, 100%);
  border: var(--border-base);
  border-radius: var(--radius-cut);
  background: var(--bg-panel);
  padding: 1.3rem 1.5rem;
}

.launch-title {
  margin: 0 0 0.4rem;
  font-family: var(--font-head);
  font-size: 1.15rem;
  letter-spacing: 0.03em;
}

.launch-desc {
  margin: 0 0 1rem;
  font-size: 0.8rem;
  line-height: 1.7;
  color: var(--c-text-muted);
}

.cfg-grid {
  display: flex;
  flex-direction: column;
  gap: 0.45rem;
  margin-bottom: 1.1rem;
}

.cfg-row {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  cursor: pointer;
}

.cfg-row input[type='checkbox'] {
  accent-color: var(--c-primary);
  width: 0.9rem;
  height: 0.9rem;
  cursor: pointer;
}

.cfg-label {
  font-size: 0.8rem;
  color: var(--c-text-main);
  min-width: 5.5rem;
}

.cfg-num {
  width: 4rem;
  background: var(--bg-main);
  border: var(--border-base);
  border-radius: 5px;
  color: var(--c-text-main);
  font-family: var(--font-body);
  font-size: 0.78rem;
  padding: 0.2rem 0.35rem;
}

.cfg-hint {
  font-size: 0.7rem;
  color: var(--c-text-muted);
}

/* 已有方案 */
.profile-row {
  cursor: default;
  padding-bottom: 0.2rem;
  border-bottom: 1px dashed var(--c-border);
  margin-bottom: 0.3rem;
}

.profile-btn {
  background: var(--bg-main);
  border: var(--border-base);
  border-radius: 5px;
  color: var(--c-text-main);
  font-family: var(--font-body);
  font-size: 0.76rem;
  padding: 0.2rem 0.55rem;
  cursor: pointer;
  transition: all 0.15s;
  max-width: 11rem;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.profile-btn:hover {
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.profile-clear {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  font-size: 0.9rem;
  line-height: 1;
  cursor: pointer;
  padding: 0 0.2rem;
}

.profile-clear:hover { color: var(--c-alert); }

.profile-extras {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.35rem;
  margin: -0.1rem 0 0.35rem;
}

.extras-note {
  font-size: 0.7rem;
  color: var(--c-text-muted);
}

.extra-chip {
  font-size: 0.68rem;
  padding: 0.08rem 0.4rem;
  border-radius: 8px;
  background: var(--c-primary-dim);
  border: 1px solid rgba(0, 242, 255, 0.18);
  color: var(--c-primary);
}

.start-btn {
  width: 100%;
  background: var(--c-primary-dim);
  border: var(--border-accent);
  color: var(--c-primary);
  font-family: var(--font-head);
  font-size: 0.9rem;
  letter-spacing: 0.05em;
  padding: 0.5rem;
  border-radius: 8px;
  cursor: pointer;
  transition: background 0.15s;
}

.start-btn:hover:not(:disabled) {
  background: rgba(0, 242, 255, 0.25);
}

.start-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.launch-error {
  margin: 0.6rem 0 0;
  font-size: 0.75rem;
  color: var(--c-alert);
}

/* 三栏 */
.columns {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(13rem, 17rem) minmax(0, 1fr) minmax(16rem, 23rem);
}

.col {
  min-height: 0;
  min-width: 0;
}

@media (max-width: 1180px) {
  .columns {
    grid-template-columns: minmax(9.5rem, 12rem) minmax(0, 1fr) minmax(13rem, 17rem);
  }
}
</style>
