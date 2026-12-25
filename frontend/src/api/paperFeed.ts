/**
 * 论文发现平台 API 模块
 *
 * 整合论文、管道、偏好、学术数据库相关的 API 调用
 */
import api from './client'

// =========================================================================
// 类型定义
// =========================================================================

export interface TriageVerdict {
  paper_id: string
  worth_reading: boolean
  confidence: number
  reason: string
  focus: string
  model: string
  created_at?: string
  triaged_at?: string
  /** 调用失败时为 true —— 这条不是判断，是「没筛成」，不能读成「不值得读」 */
  failed?: boolean
}

export interface Paper {
  id: string
  title: string
  authors: string | string[]
  abstract: string
  source: string
  url: string
  pdf_url?: string
  pdf_downloaded?: boolean
  pdf_local_path?: string
  venue?: string
  published_date: string
  score: number
  recommendation: string
  topics: string | string[]
  has_code: boolean
  code_url?: string
  citation_count: number
  is_analyzed: boolean
  analysis?: Record<string, any>
  dimension_scores?: Record<string, number> | null
  evidence_short?: boolean
  analyzed_at?: string
  created_at: string
  reading_status?: string  // unread | reading | read | favorite | read-later
  /** 快筛结论；null 表示还没筛过（与「筛过、判定不值得」是两回事） */
  triage?: TriageVerdict | null
}

export interface PaperListResponse {
  papers: Paper[]
  total: number
  offset: number
  limit: number
}

export interface PipelineStageConfig {
  stage_key: string
  stage_name: string
  description: string
  stage_order: number
  provider_id?: string
  model_id?: string
  assistant_id?: string
  enabled: boolean
  max_tokens: number
  temperature: number
  system_prompt?: string
}

export interface PipelineGlobalConfig {
  enable_triage: boolean
  triage_threshold: number
  enable_critic: boolean
  critic_threshold: number
  enable_recommendation: boolean
  enable_quality_gates: boolean
  enable_reflexion: boolean
  reflexion_max_rounds: number
  specter_similarity_weight: number
  stage_timeout: number
  max_retries: number
  max_parallel: number
}

export interface PipelineConfig {
  stages: PipelineStageConfig[]
  global_config: PipelineGlobalConfig
  tool_allowlist: Record<string, string[]>
}

export interface PipelineRun {
  id: string
  paper_id: string
  complexity: string
  status: string
  stages_completed: number
  stages_total: number
  started_at: string
  completed_at?: string
  total_tokens: number
  total_duration_ms: number
  error?: string
  result_json?: string
  traces?: StageTrace[]
}

export interface StageTrace {
  id: string
  run_id: string
  paper_id: string
  stage_key: string
  stage_name: string
  agent_role?: string
  provider_id?: string
  model_id?: string
  status: string
  input_summary?: string
  output_summary?: string
  tool_calls_json?: string
  tokens_used: number
  duration_ms: number
  confidence?: number
  error?: string
  created_at: string
}

export interface PreferenceProfile {
  topic_weights: Record<string, number>
  venue_prefs: Record<string, number>
  quality_thresholds: {
    min_score: number
    target_score: number
    mean: number
    count: number
  }
  interaction_stats: {
    total: number
    by_type: Record<string, number>
    favorite_count: number
    dismiss_count: number
  }
}

export interface OnboardingQuestion {
  id: string
  title: string
  abstract: string
  source: string
  topics: string[]
}

export interface Subscription {
  id: string
  name: string
  description: string
  keywords: string | string[]
  sources: string | string[]
  arxiv_categories?: string[]
  crawl_frequency: string
  max_results_per_source: number
  enabled: boolean
  last_crawl_at?: string
  total_papers_found: number
  created_at?: string
  updated_at?: string
}

// =========================================================================
// 论文 API
// =========================================================================

export async function getPapers(params: {
  limit?: number
  offset?: number
  reading_status?: ReadingStatus
  filter?: string
  sort?: string
  source?: string
} = {}): Promise<PaperListResponse> {
  const { data } = await api.get('/papers', { params })
  return data
}

export async function getPaper(paperId: string): Promise<Paper> {
  const { data } = await api.get(`/paper/${paperId}`)
  return data
}

export async function getStats(): Promise<Record<string, any>> {
  const { data } = await api.get('/stats')
  return data
}

export async function getPaperTraces(paperId: string) {
  const { data } = await api.get(`/paper/${paperId}/traces`)
  return data
}

export async function getSimilarPapers(paperId: string, limit = 10) {
  const { data } = await api.get(`/paper/${paperId}/similar`, { params: { limit } })
  return data
}

export async function getCitationGraph(paperId: string, limit = 20) {
  const { data } = await api.get(`/paper/${paperId}/citation-graph`, { params: { limit } })
  return data
}

export async function importToPdfReader(paperId: string) {
  // 首次导入需要下载 PDF 和建立索引，避免超时重试创建重复会话。
  const { data } = await api.post(`/paper/${paperId}/import-to-pdf`, undefined, {
    timeout: 120000,
    _noRetry: true,
  } as any)
  return data
}

export async function getSources() {
  const { data } = await api.get('/sources')
  return data
}

export async function manualCrawl(sources: string[], maxResults = 20) {
  const { data } = await api.post('/crawl/manual', { sources, maxResults })
  return data
}

// =========================================================================
// 管道 API
// =========================================================================

export async function getPipelineConfig(): Promise<PipelineConfig> {
  const { data } = await api.get('/pipeline/config')
  return data
}

export async function updatePipelineGlobalConfig(config: Partial<PipelineGlobalConfig>) {
  const { data } = await api.put('/pipeline/config', config)
  return data
}

export async function updateStageConfig(stageKey: string, config: Partial<PipelineStageConfig>) {
  const { data } = await api.put(`/pipeline/config/stages/${stageKey}`, config)
  return data
}

export async function analyzePaper(
  paperId: string,
  complexity = 'standard',
  profileId?: string,
  onProgress?: (evt: { type: string; [k: string]: any }) => void,
) {
  const resp = await fetch(`/api/pipeline/analyze/${paperId}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ complexity, profile_id: profileId }),
  })

  const reader = resp.body?.getReader()
  const decoder = new TextDecoder()
  if (!reader) throw new Error('No stream')

  let buf = ''
  let finalResult: any = null
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buf += decoder.decode(value, { stream: true })
    const lines = buf.split('\n')
    buf = lines.pop() || ''
    for (const line of lines) {
      if (!line.startsWith('data: ') || line === 'data: [DONE]') continue
      try {
        const evt = JSON.parse(line.slice(6))
        if (evt.type === 'completed') finalResult = evt.result || evt
        if (evt.type === 'error') throw new Error(evt.error || 'Analysis failed')
        onProgress?.(evt)
      } catch (e: any) {
        if (e.message === 'Analysis failed') throw e
      }
    }
  }
  return finalResult
}

export async function batchAnalyze(
  paperIds: string[],
  complexity = 'standard',
  profileId?: string,
  onProgress?: (evt: { type: string; [k: string]: any }) => void,
) {
  const resp = await fetch('/api/pipeline/analyze/batch', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ paper_ids: paperIds, complexity, profile_id: profileId }),
  })

  const reader = resp.body?.getReader()
  const decoder = new TextDecoder()
  if (!reader) throw new Error('No stream')

  let buf = ''
  let finalResult: any = null
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buf += decoder.decode(value, { stream: true })
    const lines = buf.split('\n')
    buf = lines.pop() || ''
    for (const line of lines) {
      if (!line.startsWith('data: ') || line === 'data: [DONE]') continue
      try {
        const evt = JSON.parse(line.slice(6))
        if (evt.type === 'completed') finalResult = evt
        onProgress?.(evt)
      } catch { /* skip parse errors */ }
    }
  }
  return finalResult
}

export async function getPipelineRuns(params: {
  paper_id?: string
  status?: string
  limit?: number
  offset?: number
} = {}): Promise<{ runs: PipelineRun[] }> {
  const { data } = await api.get('/pipeline/runs', { params })
  return data
}

export async function getPipelineRun(runId: string): Promise<PipelineRun> {
  const { data } = await api.get(`/pipeline/runs/${runId}`)
  return data
}

// =========================================================================
// 偏好 API
// =========================================================================

export async function getPreferences() {
  const { data } = await api.get('/preferences')
  return data
}

export async function recordInteraction(paperId: string, interactionType: string, value?: string) {
  const { data } = await api.post('/preferences/interaction', {
    paper_id: paperId,
    interaction_type: interactionType,
    value,
  })
  return data
}

export async function getPreferenceStats() {
  const { data } = await api.get('/preferences/stats')
  return data
}

export async function getS2Recommendations(limit = 20) {
  const { data } = await api.get('/preferences/recommendations', { params: { limit } })
  return data
}

// 三信号融合推荐
export interface RecommendationSignals {
  analysis: number | null
  preference: number | null
  specter: number | null
  research?: number | null
}

export interface RecommendedPaper extends Paper {
  recommendation_score?: number
  recommendation_signals?: RecommendationSignals
  recommendation_basis?: 'report' | 'triage' | 'research'
  research_match?: import('./research').ResearchMatch
  recommendation_reasons?: string[]
}

export async function getRecommendations(limit = 6, projectOnly = false, direction?: string): Promise<{
  papers: RecommendedPaper[]
  total: number
  method: string
  direction_label?: string | null
}> {
  const { data } = await api.get('/recommendations', { params: { limit, project_only: projectOnly, direction } })
  return data
}

export async function getOnboardingQuestions(n = 5) {
  const { data } = await api.get('/preferences/onboarding', { params: { n } })
  return data
}


// =========================================================================
// 论文用户状态 API (Phase 6.3)
// =========================================================================

export type ReadingStatus = 'unread' | 'reading' | 'read' | 'favorite' | 'read-later'

export async function toggleFavorite(paperId: string) {
  await api.post(`/paper/${encodeURIComponent(paperId)}/favorite`, undefined, { _noRetry: true } as any)
}

export interface PaperUserState {
  paper_id: string
  reading_status: ReadingStatus
  is_read: boolean
  is_favorited: boolean
  user_rating: number | null
  tags: string[]
  notes: string | null
}

export async function getPaperUserState(paperId: string): Promise<PaperUserState> {
  const { data } = await api.get(`/paper/${paperId}/user-state`)
  return data
}

export async function updateReadingStatus(paperId: string, readingStatus: ReadingStatus) {
  const { data } = await api.patch(`/paper/${paperId}/status`, { reading_status: readingStatus })
  return data
}

/** 评分 / 笔记。两边都写：user_state 负责回显，interactions 喂推荐 */
export async function updateUserState(
  paperId: string,
  updates: { user_rating?: number; notes?: string },
) {
  const { data } = await api.patch(`/paper/${paperId}/user-state`, updates)
  return data
}

export async function submitOnboarding(answers: { paper_id: string; interested: boolean }[]) {
  const { data } = await api.post('/preferences/onboarding', { answers })
  return data
}

// =========================================================================
// 订阅 API
// =========================================================================

export async function getSubscriptions(): Promise<{ subscriptions: Subscription[] }> {
  const { data } = await api.get('/subscriptions')
  return data
}

export async function createSubscription(sub: Partial<Subscription>) {
  const { data } = await api.post('/subscriptions', sub)
  return data
}

export async function updateSubscription(id: string, sub: Partial<Subscription>) {
  const { data } = await api.put(`/subscriptions/${id}`, sub)
  return data
}

export async function deleteSubscription(id: string) {
  const { data } = await api.delete(`/subscriptions/${id}`)
  return data
}

export async function triggerCrawl(subscriptionId: string) {
  const { data } = await api.post(`/subscriptions/${subscriptionId}/crawl`)
  return data
}
