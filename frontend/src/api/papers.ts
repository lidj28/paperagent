import api from './client'

export interface Paper {
  id: string
  title: string
  authors: string[]
  year?: number
  abstract?: string
  source?: string
  pdf_url?: string
  url?: string
  category?: string
  tags?: string[]
  topics?: string[]
  score?: number
  recommendation?: 'must_read' | 'recommended' | 'optional' | 'skip'
  is_favorite?: boolean
  is_analyzed?: boolean
  has_code?: boolean
  code_url?: string
  citation_count?: number
  published_date?: string
  created_at?: string
  analyzed_at?: string
  // Analysis results
  analysis?: PaperAnalysis
}

export interface QualityScore {
  innovation: number
  rigor: number
  clarity: number
  impact: number
}

export interface CriticReview {
  assumption_validity?: string
  experimental_rigor?: string
  conclusion_reliability?: string
  reproducibility?: string
  strengths: string[]
  weaknesses: string[]
  questions: string[]
  reproducibility_score?: number
  confidence?: number
  needs_human_review?: boolean
}

export interface PaperAnalysis {
  executive_summary?: string
  detailed_summary?: string
  problem_statement?: string
  methodology?: string
  key_innovations?: string[]
  technical_details?: string
  datasets?: string[]
  baselines?: string[]
  main_results?: string
  ablation_summary?: string
  scores?: QualityScore
  critic_review?: CriticReview
  recommendation?: string
  analysis_time?: number
  tokens_used?: number
  analyzed_at?: string
  is_complete?: boolean
}

export interface PapersResponse {
  papers: Paper[]
  total: number
  offset: number
  limit: number
  filter: string
  source: string
  sort: string
}

export interface StatsResponse {
  total_papers: number
  analyzed_papers: number
  pending_papers: number
  favorite_papers: number
  avg_score: number
  papers_today: number
}

// 获取统计数据
export async function getStats(): Promise<StatsResponse> {
  const response = await api.get('/stats')
  return response.data
}

// 获取论文列表
export async function getPapers(params?: {
  limit?: number
  offset?: number
  filter?: 'all' | 'analyzed' | 'unanalyzed' | 'favorite' | 'recommended'
  source?: string
  sort?: 'date' | 'score' | 'citations'
}): Promise<PapersResponse> {
  const response = await api.get('/papers', { params })
  return response.data
}

// 获取单篇论文详情
export async function getPaper(paperId: string): Promise<Paper> {
  const response = await api.get(`/paper/${paperId}`)
  return response.data
}

// 切换收藏状态
export async function toggleFavorite(paperId: string): Promise<{ success: boolean; is_favorite: boolean }> {
  const response = await api.post(`/paper/${paperId}/favorite`)
  return response.data
}

// 触发论文分析
export async function analyzePaper(paperId: string): Promise<{ status: string; task_id: string }> {
  const response = await api.post(`/analyze/${paperId}`)
  return response.data
}

// 获取任务状态
export async function getTaskStatus(taskId: string): Promise<{
  status: string
  progress?: number
  message?: string
  result?: unknown
  error?: string
}> {
  const response = await api.get(`/task/${taskId}`)
  return response.data
}
