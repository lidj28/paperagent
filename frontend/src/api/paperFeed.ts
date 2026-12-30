/**
 * 论文发现平台 API 模块
 *
 * 整合论文、偏好、订阅、学术数据库相关的 API 调用。
 * 深度分析不在这里 —— 它走 api/analysis.ts（运行体 + 干预 + 报告）。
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

export interface OnboardingQuestion {
  id: string
  title: string
  abstract: string
  source: string
  topics: string[]
}

// =========================================================================
// 论文 API
// =========================================================================

export async function getPapers(params: {
  limit?: number
  offset?: number
  filter?: string
  sort?: string
  source?: string
  search?: string
  topic?: string
  reading_status?: string
  triage?: 'pending' | 'worth' | 'skip'
  published_from?: string
  published_to?: string
  has_pdf?: boolean
  job_id?: string
  subscription_id?: string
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

export async function getSimilarPapers(paperId: string, limit = 10) {
  const { data } = await api.get(`/paper/${paperId}/similar`, { params: { limit } })
  return data
}

export async function getCitationGraph(paperId: string, limit = 20) {
  const { data } = await api.get(`/paper/${paperId}/citation-graph`, { params: { limit } })
  return data
}

export async function importToPdfReader(paperId: string) {
  // 首次导入要下载整份 PDF 再抽文本建索引，30 秒的默认超时不够；超时重试还会
  // 让同一篇论文并发导入好几次。后端已按 paper_id 复用会话，这里只需给够时间。
  const { data } = await api.post(`/paper/${paperId}/import-to-pdf`, undefined, {
    timeout: 120000,
    _noRetry: true,
  } as any)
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

// 质量与研究相关性单列，课题线索没有分析分。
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
  await api.post(`/paper/${encodeURIComponent(paperId)}/favorite`)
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
