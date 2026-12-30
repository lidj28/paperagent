/**
 * useAnalysisRun —— 深度分析运行的前端状态机
 *
 * 后端事件流是「一次运行发生了什么」的完整流水；这里做三件事：
 * 1. 归约成可渲染的块（思考 / 正文 / 工具 / 证据卡 / 提示），流式文本合帧写入
 * 2. 维护派生状态（待办、结论、报告、暂停、轮次预算），供三栏各自订阅
 * 3. 断线自动续读 —— 运行跑在后端后台任务里，关页面/刷新都不中断，
 *    重连按 nextIndex 补齐缺口即可
 */

import { computed, reactive, ref, shallowRef } from 'vue'
import {
  getActiveRunForPaper,
  getAnalysisRun,
  isSubstantiveKind,
  streamAnalysisEvents,
  type AnalysisEvent,
  type AnalysisFinding,
  type AnalysisReport,
  type AnalysisTodo,
} from '@/api/analysis'

export type RunBlockKind =
  | 'stage'
  | 'thinking'
  | 'text'
  | 'tool'
  | 'finding'
  | 'notice'
  | 'interject'

export interface RunBlock {
  id: string
  kind: RunBlockKind
  // stage
  stage?: string
  round?: number
  // thinking / text
  content?: string
  streaming?: boolean
  // tool
  callId?: string
  tool?: string
  args?: Record<string, unknown>
  result?: unknown
  toolStatus?: 'running' | 'done' | 'error' | 'pending'
  requestId?: string
  // finding
  findingId?: string
  // notice
  level?: 'info' | 'warn' | 'error' | 'good'
  // interject
  applied?: boolean
}

export interface PendingApproval {
  requestId: string
  toolName: string
  serverName: string
  permissionTool: string
  arguments: Record<string, unknown>
  callId: string
}

/** 合帧间隔：逐字增量直接写响应式数组会把渲染压垮 */
const FLUSH_MS = 120
/** 断线重连退避 */
const RECONNECT_MS = 1500

export function useAnalysisRun() {
  const runId = ref('')
  const paperId = ref('')

  const blocks = reactive<RunBlock[]>([])
  const todos = ref<AnalysisTodo[]>([])
  const findings = ref<AnalysisFinding[]>([])
  const report = shallowRef<AnalysisReport | null>(null)

  const stage = ref('plan')
  const roundsUsed = ref(0)
  const budget = ref(0)
  const pageCount = ref(0)
  const paused = ref(false)
  /** 已点暂停、但还没走到轮次边界真正停住 —— 这中间按钮要给个交代 */
  const pauseRequested = ref(false)
  const done = ref(false)
  const awaitingBudget = ref(false)
  const error = ref<string | null>(null)
  /** 运行已不在后端内存，看到的是库快照（不能再干预） */
  const historical = ref(false)
  const connected = ref(false)

  const pendingApproval = ref<PendingApproval | null>(null)

  /** 能干预的条件：有运行、还没结束、不是历史快照 */
  const canIntervene = computed(() => !!runId.value && !done.value && !historical.value)

  let seq = 0
  const nextId = (prefix: string) => `${prefix}-${++seq}`

  let nextIndex = 0
  let controller: AbortController | null = null
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null
  let stopped = false

  // ---------------------------------------------------------------- 合帧
  let flushTimer: ReturnType<typeof setTimeout> | null = null
  let textBuf = ''
  let thinkingBuf = ''

  function scheduleFlush() {
    if (flushTimer) return
    flushTimer = setTimeout(() => {
      flushTimer = null
      flushBuffers()
    }, FLUSH_MS)
  }

  function flushBuffers() {
    if (thinkingBuf) {
      const b = lastOfKind('thinking', true)
      if (b) b.content = (b.content || '') + thinkingBuf
      thinkingBuf = ''
    }
    if (textBuf) {
      const b = lastOfKind('text', true)
      if (b) b.content = (b.content || '') + textBuf
      textBuf = ''
    }
  }

  /** 取末尾同类块；create=true 时不存在就新建（保证块顺序不被增量打乱） */
  function lastOfKind(kind: RunBlockKind, create = false): RunBlock | null {
    const last = blocks[blocks.length - 1]
    if (last && last.kind === kind && last.streaming !== false) return last
    if (!create) return null
    const block: RunBlock = { id: nextId(kind), kind, content: '', streaming: true }
    blocks.push(block)
    return block
  }

  function pushNotice(content: string, level: RunBlock['level'] = 'info') {
    flushBuffers()
    blocks.push({ id: nextId('notice'), kind: 'notice', content, level })
  }

  function closeStreamingBlocks() {
    flushBuffers()
    for (let i = blocks.length - 1; i >= 0; i--) {
      const b = blocks[i]
      if (b.kind !== 'thinking' && b.kind !== 'text') break
      b.streaming = false
    }
  }

  // ---------------------------------------------------------------- 归约
  function apply(ev: AnalysisEvent) {
    const type = ev.type
    if (type === 'ping' || type === 'run_start') return
    if (typeof ev.index === 'number' && ev.index >= nextIndex) nextIndex = ev.index + 1

    switch (type) {
      case 'run_started':
        pageCount.value = ev.page_count || 0
        budget.value = ev.budget || budget.value
        pushNotice(
          `开始分析 · ${ev.page_count || '?'} 页 · ${ev.tool_count || 0} 个可用工具 · 预算 ${ev.budget || 0} 轮`,
          'good'
        )
        break

      case 'stage':
        closeStreamingBlocks()
        stage.value = ev.stage || stage.value
        if (typeof ev.round === 'number') roundsUsed.value = Math.max(roundsUsed.value, ev.round)
        blocks.push({ id: nextId('stage'), kind: 'stage', stage: ev.stage, round: ev.round })
        break

      case 'thinking_start':
        flushBuffers()
        blocks.push({ id: nextId('thinking'), kind: 'thinking', content: '', streaming: true })
        break
      case 'thinking_delta':
        thinkingBuf += ev.content || ''
        scheduleFlush()
        break
      case 'thinking_complete': {
        flushBuffers()
        const b = lastOfKind('thinking')
        if (b) b.streaming = false
        break
      }

      case 'chunk':
        textBuf += ev.content || ''
        scheduleFlush()
        break

      case 'tool_call':
        closeStreamingBlocks()
        blocks.push({
          id: nextId('tool'),
          kind: 'tool',
          callId: ev.call_id,
          tool: ev.tool,
          args: ev.args || {},
          toolStatus: 'running',
        })
        break

      case 'tool_result': {
        const b = findTool(ev.call_id)
        if (b) {
          b.result = ev.result
          b.toolStatus = ev.is_error ? 'error' : 'done'
          b.requestId = undefined
        }
        break
      }

      case 'pending_approval': {
        const b = findTool(ev.call_id)
        if (b) {
          b.toolStatus = 'pending'
          b.requestId = ev.request_id
        }
        if (ev.request_id) {
          pendingApproval.value = {
            requestId: ev.request_id,
            toolName: ev.tool || '',
            serverName: ev.server_name || 'builtin',
            permissionTool: ev.permission_tool || ev.tool || '',
            arguments: ev.args || {},
            callId: ev.call_id || '',
          }
        }
        break
      }

      case 'todos_updated':
        todos.value = (ev.todos || []).map(t => ({ ...t }))
        break

      case 'finding':
      case 'finding_edited': {
        const finding = eventToFinding(ev)
        const i = findings.value.findIndex(f => f.id === finding.id)
        if (i >= 0) findings.value.splice(i, 1, finding)
        else findings.value.push(finding)
        if (type === 'finding') {
          closeStreamingBlocks()
          blocks.push({ id: nextId('finding'), kind: 'finding', findingId: finding.id })
        } else {
          pushNotice(`结论 ${finding.id} 已按你的修改更新，并已告知模型`, 'good')
        }
        break
      }

      case 'todo_rerun': {
        const revoked = ev.revoked_findings || []
        findings.value = findings.value.filter(f => !revoked.includes(f.id))
        pushNotice(
          `待办 ${ev.todo_id} 已退回重做${revoked.length ? `，作废结论 ${revoked.join('、')}` : ''}`,
          'warn'
        )
        break
      }

      case 'interjection_queued':
        closeStreamingBlocks()
        blocks.push({
          id: nextId('interject'),
          kind: 'interject',
          content: ev.message || '',
          applied: false,
        })
        break

      case 'interjection_applied': {
        const b = [...blocks].reverse().find(x => x.kind === 'interject' && !x.applied)
        if (b) b.applied = true
        break
      }

      case 'budget_exhausted':
        awaitingBudget.value = true
        if (typeof ev.budget === 'number') budget.value = ev.budget
        pushNotice(`已用满 ${ev.budget || budget.value} 轮预算 —— 加轮次继续，还是就此收尾？`, 'warn')
        break

      case 'budget_granted':
        awaitingBudget.value = false
        budget.value += ev.extra_rounds || 0
        pushNotice(`追加 ${ev.extra_rounds || 0} 轮预算`, 'good')
        break

      case 'pause_requested':
        pauseRequested.value = true
        pushNotice(ev.content || '已请求暂停', 'warn')
        break

      case 'paused':
        paused.value = true
        pauseRequested.value = false
        pushNotice('已暂停（当前这一轮工具调用会跑完）', 'warn')
        break

      case 'resumed':
        paused.value = false
        pauseRequested.value = false
        pushNotice('已继续', 'good')
        break

      case 'notice':
        pushNotice(ev.content || '', 'info')
        break

      case 'report': {
        closeStreamingBlocks()
        const { type: _t, index: _i, ...body } = ev
        report.value = body as AnalysisReport
        stage.value = 'done'
        pushNotice('报告已生成', 'good')
        break
      }

      case 'run_finished':
        closeStreamingBlocks()
        roundsUsed.value = ev.rounds_used ?? roundsUsed.value
        done.value = true
        paused.value = false
        pauseRequested.value = false
        pushNotice(
          `分析结束 · ${ev.rounds_used || 0} 轮 · ${ev.finding_count || 0} 条结论`,
          'good'
        )
        break

      case 'error':
        closeStreamingBlocks()
        error.value = ev.content || '未知错误'
        pushNotice(ev.content || '未知错误', 'error')
        break

      case 'replay_end':
        historical.value = true
        done.value = true
        break
    }
  }

  function findTool(callId?: string): RunBlock | undefined {
    if (!callId) return undefined
    for (let i = blocks.length - 1; i >= 0; i--) {
      if (blocks[i].kind === 'tool' && blocks[i].callId === callId) return blocks[i]
    }
    return undefined
  }

  function eventToFinding(ev: AnalysisEvent): AnalysisFinding {
    return {
      id: ev.id || '',
      claim: ev.claim || '',
      anchors: ev.anchors || [],
      confidence: ev.confidence || 'medium',
      todo_id: ev.todo_id || '',
      detail: ev.detail || '',
      edited_by_user: !!ev.edited_by_user,
      // 核查类型必须一起带过来。这里漏一个字段不会报错，只会让流里每张卡
      // 都退到默认的「背景」—— 看着像模型一条实质核查都没做
      kind: ev.kind || 'context',
      near_duplicate_of: ev.near_duplicate_of || '',
      is_substantive: ev.is_substantive ?? isSubstantiveKind(ev.kind),
    }
  }

  // ---------------------------------------------------------------- 连接
  function applyStatus(s: {
    live?: boolean
    stage?: string
    rounds_used?: number
    budget?: number
    paused?: boolean
    pause_requested?: boolean
    done?: boolean
    awaiting_budget?: boolean
    error?: string | null
    todos?: AnalysisTodo[]
    findings?: AnalysisFinding[]
    report?: AnalysisReport | null
  }) {
    stage.value = s.stage || stage.value
    roundsUsed.value = s.rounds_used ?? roundsUsed.value
    budget.value = s.budget ?? budget.value
    paused.value = !!s.paused
    done.value = !!s.done
    // 后端把「已受理」和「真停住」分开报，这里照搬：刷新页面时若模型还在跑
    // 当前这一轮，界面该显示「暂停中…」而不是「已暂停 / ▶继续」
    pauseRequested.value = !done.value && !s.paused && !!s.pause_requested
    awaitingBudget.value = !!s.awaiting_budget
    error.value = s.error ?? null
    historical.value = s.live === false
    if (s.todos) todos.value = s.todos
    if (s.findings) findings.value = s.findings
    if (s.report) report.value = s.report
  }

  /** 打开该运行：先取快照定基线，再从 0 开始重放事件流（内存里保留着完整流水） */
  async function open(id: string) {
    reset()
    runId.value = id
    stopped = false
    try {
      const status = await getAnalysisRun(id)
      paperId.value = status.paper_id
      applyStatus(status)
    } catch (e: any) {
      error.value = e?.response?.data?.detail || '运行不存在或已过保留期'
      done.value = true
      return
    }
    void connect(0)
  }

  /** 打开该论文当前（或最近一次）的运行；没有则返回 false */
  async function openLatestForPaper(pid: string): Promise<boolean> {
    const active = await getActiveRunForPaper(pid)
    if (!active?.run_id) return false
    await open(active.run_id)
    return true
  }

  async function connect(fromIndex: number) {
    if (stopped || !runId.value) return
    controller?.abort()
    controller = new AbortController()
    const signal = controller.signal
    connected.value = true
    try {
      for await (const ev of streamAnalysisEvents(runId.value, fromIndex, signal)) {
        if (stopped) break
        apply(ev)
      }
    } catch (e) {
      if (!signal.aborted && !stopped) {
        // 网络抖动：不当失败处理，退避后按 nextIndex 续读
        console.warn('[analysis] 事件流中断，准备重连', e)
      }
    } finally {
      connected.value = false
      flushBuffers()
    }
    if (stopped || done.value || historical.value) return
    reconnectTimer = setTimeout(() => void connect(nextIndex), RECONNECT_MS)
  }

  function reset() {
    stopped = true
    controller?.abort()
    controller = null
    if (reconnectTimer) clearTimeout(reconnectTimer)
    if (flushTimer) clearTimeout(flushTimer)
    reconnectTimer = null
    flushTimer = null
    textBuf = ''
    thinkingBuf = ''
    nextIndex = 0
    blocks.splice(0, blocks.length)
    todos.value = []
    findings.value = []
    report.value = null
    pendingApproval.value = null
    runId.value = ''
    stage.value = 'plan'
    roundsUsed.value = 0
    budget.value = 0
    pageCount.value = 0
    paused.value = false
    pauseRequested.value = false
    done.value = false
    awaitingBudget.value = false
    error.value = null
    historical.value = false
    connected.value = false
  }

  function dispose() {
    stopped = true
    controller?.abort()
    if (reconnectTimer) clearTimeout(reconnectTimer)
    if (flushTimer) clearTimeout(flushTimer)
  }

  /** 刷新派生状态（干预后对齐后端，避免只靠事件推断） */
  async function refreshStatus() {
    if (!runId.value) return
    try {
      applyStatus(await getAnalysisRun(runId.value))
    } catch {
      /* 快照拉不到不影响事件流 */
    }
  }

  return {
    // 标识
    runId,
    paperId,
    // 流
    blocks,
    connected,
    // 派生
    todos,
    findings,
    report,
    stage,
    roundsUsed,
    budget,
    pageCount,
    paused,
    pauseRequested,
    done,
    awaitingBudget,
    error,
    historical,
    canIntervene,
    pendingApproval,
    // 动作
    open,
    openLatestForPaper,
    refreshStatus,
    reset,
    dispose,
    pushNotice,
  }
}
