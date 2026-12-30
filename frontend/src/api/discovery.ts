import api from './client'

export interface CollectionPlan {
  sources: string[]
  max_results: number
  keywords?: string[]
  exclude?: string[]
  arxiv_categories?: string[]
  published_from?: string
  published_to?: string
  pdf_only?: boolean
}
export type BatchKind = 'triage' | 'deep'
export type JobRequest =
  | { kind: 'collect'; plan: CollectionPlan; auto_triage: boolean }
  | { kind: BatchKind; paper_ids: string[]; force: boolean; budget: number; profile_id?: string }

export interface SourceProgress {
  source: string
  status: string
  fetched?: number
  stored?: number
  duplicated?: number
  filtered?: number
  error?: string
}
export interface JobItem {
  paper_id: string
  title: string
  status: string
  run_id?: string
  stage?: string
  paused?: boolean
  reason?: string
  rounds?: number
  worth_reading?: boolean
}
export interface JobSummary {
  id: string
  model_id?: string
  kind: JobRequest['kind']
  created_at: string
  status: string
  phase: string
  error?: string
  sources: SourceProgress[]
  counts: Record<string, number>
  options: {
    plan?: CollectionPlan
    budget: number
    auto_triage: boolean
    profile_id?: string
  }
}
export interface JobDetail extends JobSummary {
  items: JobItem[]
}

const base = '/discovery/jobs'
// Stop, retry, and start must never be replayed by the HTTP client's retry policy.
const opts = { timeout: 15000, _noRetry: true }
export const listJobs = async () => (await api.get<{ jobs: JobSummary[] }>(base, opts)).data.jobs
export const getJob = async (id: string) => (await api.get<JobDetail>(base + '/' + id, opts)).data
export const startJob = async (body: JobRequest) =>
  (await api.post<{ id: string }>(base, body, opts)).data
export const stopJob = (id: string) => api.post(base + '/' + id + '/stop', {}, opts)
export type RetryPart = 'items' | 'sources'
export const retryJob = async (id: string, part?: RetryPart) =>
  (await api.post<{ id: string }>(base + '/' + id + '/retry', {}, { ...opts, params: { part } })).data
