/**
 * 深度分析 API —— 启动 / 续读 / 干预
 *
 * 事件流走 SSE 且**支持断点续读**：每条事件带 index，重连时带上 from_index
 * 就能补齐缺口。运行跑在后端后台任务里，关页面不中断分析。
 *
 * SSE 解析沿用 assistantChat.parseSSE 的形状（fetch + ReadableStream 按行解析），
 * 不用 EventSource —— 它不能带自定义头、也不能在断流时精确控制重连语义。
 */

import api from './client'
import type { TriageVerdict } from './paperFeed'

export type { TriageVerdict }

// ==================== 事件与状态类型 ====================

export type AnalysisEventType =
  | 'run_start'       // SSE 连接建立（非运行事件，无 index）
  | 'run_started'     // 运行真正开始
  | 'stage'
  | 'todos_updated'
  | 'finding'
  | 'finding_edited'
  | 'todo_rerun'
  | 'interjection_queued'
  | 'interjection_applied'
  | 'budget_exhausted'
  | 'budget_granted'
  | 'paused'
  | 'resumed'
  | 'tool_call'
  | 'tool_result'
  | 'pending_approval'
  | 'chunk'
  | 'thinking_start'
  | 'thinking_delta'
  | 'thinking_complete'
  | 'notice'
  | 'report'
  | 'run_finished'
  | 'replay_end'      // 库回放结束（该运行已不在内存）
  | 'ping'
  | 'error'

export interface AnalysisEvent {
  type: AnalysisEventType | string
  /** 事件序号；ping / run_start 无此字段 */
  index?: number
  content?: string
  // stage
  stage?: string
  round?: number
  // todos_updated
  todos?: AnalysisTodo[]
  // finding / finding_edited（信封即 finding 本体）
  id?: string
  claim?: string
  anchors?: string[]
  confidence?: string
  todo_id?: string
  detail?: string
  edited_by_user?: boolean
  kind?: string
  near_duplicate_of?: string
  is_substantive?: boolean
  // todo_rerun
  revoked_findings?: string[]
  revoked_count?: number
  // 工具
  tool?: string
  args?: Record<string, unknown>
  call_id?: string
  result?: unknown
  is_error?: boolean
  request_id?: string
  server_name?: string
  permission_tool?: string
  // 插话 / 预算
  message?: string
  extra_rounds?: number
  rounds_used?: number
  budget?: number
  // report
  markdown?: string
  scores?: Record<string, AnalysisScore | null>
  recommendation?: string
  // run_started / run_finished
  paper_id?: string
  page_count?: number
  tool_count?: number
  todo_count?: number
  finding_count?: number
  has_report?: boolean
}

export interface AnalysisTodo {
  id: string
  text: string
  status: 'pending' | 'doing' | 'done' | 'blocked' | string
  note?: string
  /** 这条待办打算产出哪类证据（取值同 FindingKind）；空串 = 模型没声明 */
  expect?: string
}

export type FindingKind = 'contradiction' | 'recompute' | 'external' | 'gap' | 'context'

export interface AnalysisFinding {
  id: string
  claim: string
  anchors: string[]
  confidence: string
  todo_id: string
  detail: string
  edited_by_user: boolean
  /** 模型声明它做了哪一类核查；老运行的结论没有这个字段，按 context 看待 */
  kind?: FindingKind | string
  /** 与哪条已有结论高度重复（后端只标记不拒收 —— 判重会误伤修正版） */
  near_duplicate_of?: string
  /** 后端算好的「是否计入实质核查」；缺失时用 isSubstantiveKind 兜底 */
  is_substantive?: boolean
}

/** 报告里的依据记账：实质核查够不够，不够也照样出报告但要如实标出 */
export interface AnalysisSubstance {
  count: number
  required: number
  sufficient: boolean
  by_kind?: Record<string, number>
}

export interface FindingKindMeta {
  label: string
  /** 徽章 tooltip：这类核查意味着做了什么 */
  hint: string
  /** 计入实质核查（与后端 SUBSTANTIVE_KINDS 一致：context 之外都算） */
  substantive: boolean
  /** 徽章前景色，边框取同色的低透明度版本；用 CSS 变量以跟随主题 */
  color: string
}

/**
 * 核查类型的展示元数据 —— FindingCard / TodoList / ReportPane 共用一份。
 * 文案与 `src/services/analysis/state.py` 的 FINDING_KINDS 对齐，
 * 改那边的定义时这里要跟着改。
 */
export const FINDING_KIND_META: Record<string, FindingKindMeta> = {
  contradiction: {
    label: '内部矛盾',
    hint: '论文内部对不上：两处说法/数字互相冲突',
    substantive: true,
    color: 'var(--c-alert)',
  },
  recompute: {
    label: '复算',
    hint: '从原始数值复算，与论文声称的不符或口径被放大',
    substantive: true,
    color: 'var(--c-warning)',
  },
  external: {
    label: '外部核对',
    hint: '与外部来源核对（被引原文 / 历史分析库 / 联网），一致或不一致都算实质核查',
    substantive: true,
    color: 'var(--c-primary)',
  },
  gap: {
    label: '缺口',
    hint: '消融缺了某变量、用到但未声明的前提、适用范围比叙述窄',
    substantive: true,
    color: 'var(--c-success)',
  },
  context: {
    label: '背景',
    hint: '背景信息，不构成判断，不计入实质核查',
    substantive: false,
    color: 'var(--c-text-muted)',
  },
}

/** 下拉框/图例的固定顺序：实质的在前，背景在末 */
export const FINDING_KIND_ORDER: FindingKind[] = [
  'contradiction',
  'recompute',
  'external',
  'gap',
  'context',
]

/** 取展示元数据；未声明或不认识的类型一律按 context（与后端迁移时的默认值一致） */
export function findingKindMeta(kind?: string): FindingKindMeta {
  return FINDING_KIND_META[kind || ''] || FINDING_KIND_META.context
}

export function isSubstantiveKind(kind?: string): boolean {
  return findingKindMeta(kind).substantive
}

export interface AnalysisScore {
  score: number | null
  reasoning?: string
  evidence?: string[]
}

export interface AnalysisReport {
  legacy?: boolean
  markdown?: string
  scores?: Record<string, AnalysisScore | null>
  recommendation?: string
  substance?: AnalysisSubstance
  [k: string]: unknown
}

export interface AnalysisRunStatus {
  success?: boolean
  /** false = 运行已不在内存，下面的数据来自库快照 */
  live: boolean
  run_id: string
  paper_id: string
  done: boolean
  error: string | null
  paused: boolean
  /** 已受理暂停但还没停在轮次边界（当前这一轮还在跑） */
  pause_requested?: boolean
  stage: string
  event_count?: number
  rounds_used: number
  budget: number
  awaiting_budget: boolean
  todos: AnalysisTodo[]
  findings: AnalysisFinding[]
  report: AnalysisReport | null
}

export interface StartRunOptions {
  profile_id?: string
  budget?: number
  /** 收尾前至少要有几条实质核查；不填由后端按 budget 推 */
  min_substantive?: number
  self_refute?: boolean
  web_search?: boolean
  skills?: boolean
  code_exec?: boolean
  history_search?: boolean
  knowledge_base_ids?: string[]
  mcp_mode?: string
  mcp_servers?: string[]
  reasoning_effort?: string
  provider_id?: string
  model_id?: string
}

export interface AnalysisRunSummary {
  id: string
  paper_id: string
  status: string
  stage: string
  budget: number
  rounds_used: number
  created_at: string
  updated_at?: string
  finished_at?: string
  error?: string | null
  report?: AnalysisReport | null
}

// ==================== 运行生命周期 ====================

export async function startAnalysisRun(
  paperId: string,
  options: StartRunOptions = {}
): Promise<{ success: boolean; run_id: string; reused: boolean }> {
  const { data } = await api.post('/analysis/runs', { paper_id: paperId, ...options })
  return data
}

export async function getAnalysisRun(runId: string): Promise<AnalysisRunStatus> {
  const { data } = await api.get(`/analysis/runs/${runId}`)
  return data
}

/** 该论文进行中（或刚结束仍在保留期内）的运行，用于打开页面时重连 */
export async function getActiveRunForPaper(
  paperId: string
): Promise<{ active: boolean } & Partial<AnalysisRunStatus>> {
  try {
    const { data } = await api.get(`/analysis/papers/${paperId}/active`)
    return data
  } catch {
    return { active: false }
  }
}

export async function listPaperRuns(paperId: string, limit = 20): Promise<{
  runs: AnalysisRunSummary[]
  default_budget: number
}> {
  const { data } = await api.get(`/analysis/papers/${paperId}/runs`, { params: { limit } })
  return { runs: data.runs || [], default_budget: data.default_budget }
}

/** 该论文最近一次产出的报告；没有报告时返回 null（后端给 404） */
export async function getPaperReport(paperId: string): Promise<{
  run_id: string | null
  report: AnalysisReport | null
  created_at: string
  findings: AnalysisFinding[]
  todos: AnalysisTodo[]
} | null> {
  try {
    const { data } = await api.get(`/analysis/papers/${paperId}/report`)
    return data
  } catch {
    return null
  }
}

// ==================== 干预 ====================
// 后端对已结束的运行统一返回 409，不静默成功；这里把 detail 抛出去让页面提示

async function intervention(path: string, body?: unknown): Promise<any> {
  // 干预都是翻内存标志位的快路径，正常在毫秒级返回。不自动重试也不等满 30 秒：
  // 重试对「暂停」「加轮次」这类非幂等动作会重复生效，而长超时会把共享的 busy
  // 闸门连同「终止」一起锁死几十秒 —— 后端出问题时终止恰恰最该能点。
  const { data } = await api.post(path, body ?? {}, { timeout: 8000, _noRetry: true } as any)
  return data
}

export const pauseRun = (runId: string) => intervention(`/analysis/runs/${runId}/pause`)
export const resumeRun = (runId: string) => intervention(`/analysis/runs/${runId}/resume`)
export const abortRun = (runId: string, reason = '用户终止') =>
  intervention(`/analysis/runs/${runId}/abort`, { reason })
export const interveneRun = (runId: string, message: string) =>
  intervention(`/analysis/runs/${runId}/intervene`, { message })
export const grantBudget = (runId: string, extraRounds = 10) =>
  intervention(`/analysis/runs/${runId}/budget`, { extra_rounds: extraRounds })
/** 不加轮次，让它用现有结论收尾（仍然会写报告，和终止不同） */
export const finalizeRun = (runId: string) => intervention(`/analysis/runs/${runId}/finalize`)
export const rerunTodo = (runId: string, todoId: string, note = '') =>
  intervention(`/analysis/runs/${runId}/todos/${todoId}/rerun`, { note })

export async function patchFinding(
  runId: string,
  findingId: string,
  updates: Partial<Pick<AnalysisFinding, 'claim' | 'detail' | 'anchors' | 'confidence' | 'kind'>>
): Promise<AnalysisFinding> {
  const { data } = await api.patch(`/analysis/runs/${runId}/findings/${findingId}`, updates)
  return data.finding
}

// ==================== SSE ====================

/**
 * 订阅事件流。
 *
 * from_index 是**已收到的事件数**：重连时传 events.length 即可，
 * 后端从该序号开始补发。运行已不在内存时后端改为库回放，
 * 末尾发 replay_end 后正常结束。
 */
export async function* streamAnalysisEvents(
  runId: string,
  fromIndex = 0,
  signal?: AbortSignal
): AsyncGenerator<AnalysisEvent> {
  const params = new URLSearchParams({ from_index: String(fromIndex) })
  const response = await fetch(`/api/analysis/runs/${runId}/events?${params}`, {
    method: 'GET',
    headers: { Accept: 'text/event-stream' },
    signal,
  })
  if (!response.ok) {
    throw new Error(`订阅事件流失败: ${response.status}`)
  }

  const reader = response.body?.getReader()
  if (!reader) throw new Error('No response body')
  const decoder = new TextDecoder()
  let buffer = ''

  try {
    while (true) {
      if (signal?.aborted) break
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() || ''
      for (const line of lines) {
        if (!line.startsWith('data: ')) continue
        const data = line.slice(6)
        if (!data.trim()) continue
        try {
          yield JSON.parse(data) as AnalysisEvent
        } catch {
          // 跳过坏 JSON 行
        }
      }
    }
  } finally {
    reader.releaseLock()
  }
}

// ==================== 锚点 ====================

/** 从锚点串里取页码：[p.7] → 7；外部锚点（URL / paper_id）返回 null */
export function anchorPage(anchor: string): number | null {
  const m = /^\[?p\.(\d+)/i.exec(anchor.trim())
  return m ? parseInt(m[1], 10) : null
}
