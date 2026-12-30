import type { Paper, ReadingStatus } from '@/api/paperFeed'
import type { BatchKind, CollectionPlan, JobSummary } from '@/api/discovery'

export const pageSize = 20
export const stages = [
  ['all', '全部', 'total_papers'],
  ['pending', '待快筛', 'triage_pending'],
  ['worth', '值得深读', 'worth_pending'],
  ['reports', '已分析', 'analyzed_count'],
  ['later', '稍后读', 'read_later'],
] as const
export const readingLabels: Record<ReadingStatus, string> = {
  unread: '未读',
  reading: '在读',
  read: '已读',
  'read-later': '稍后读',
  favorite: '收藏',
}
export const jobNames = { collect: '采集论文', triage: '批量快筛', deep: '批量深读' }
export const jobStatus: Record<string, string> = {
  pending: '等待中',
  running: '进行中',
  stopping: '停止中',
  stopped: '已停止',
  done: '已完成',
  partial: '部分失败',
  failed: '失败',
  skipped: '已跳过',
  cancelled: '已取消',
  interrupted: '已中断',
}
export const isRunning = (job?: JobSummary) => job?.status === 'running' || job?.status === 'stopping'
export const sourceName = (key: string) =>
  (
    ({
      arxiv: 'arXiv',
      semantic_scholar: 'Semantic Scholar',
      huggingface: 'Hugging Face',
      acl_anthology: 'ACL Anthology',
      dblp: 'DBLP',
      openreview: 'OpenReview',
      cvf: 'CVF',
      upload: '本地导入',
    }) as Record<string, string>
  )[key] || key
export const asList = (field: string[] | string) =>
  Array.isArray(field)
    ? field
    : (field || '')
        .split(',')
        .map((v) => v.trim())
        .filter(Boolean)
export const canRead = (p: Paper) => !!(p.pdf_url || p.pdf_downloaded || p.pdf_local_path)
export function newFilters() {
  return {
    stage: 'all' as (typeof stages)[number][0],
    source: '',
    search: '',
    sort: 'newest',
    minScore: 0,
    topic: '',
    reading: '',
    from: '',
    to: '',
    pdfOnly: false,
    jobId: '',
    subscriptionId: '',
    subscriptionName: '',
    triage: '' as '' | 'pending' | 'worth' | 'skip',
    analyzed: '' as '' | 'true' | 'false',
  }
}
export type LibraryFilters = ReturnType<typeof newFilters>
export function listParams(f: LibraryFilters, page: number) {
  const triage = f.stage === 'worth' || f.stage === 'pending' ? f.stage : f.triage
  const analyzed = f.stage === 'worth' ? 'false' : f.stage === 'reports' ? 'true' : f.analyzed
  const reading = f.stage === 'later' ? 'read-later' : f.reading
  const filter = [analyzed && 'analyzed:' + analyzed, f.minScore > 0 && 'score_gte:' + f.minScore]
    .filter(Boolean)
    .join(',')
  return {
    offset: (page - 1) * pageSize,
    limit: pageSize,
    sort: f.sort,
    ...(f.search.trim() && { search: f.search.trim() }),
    ...(f.source && { source: f.source }),
    ...(f.from && { published_from: f.from }),
    ...(f.to && { published_to: f.to }),
    ...(f.pdfOnly && { has_pdf: true }),
    ...(f.jobId && { job_id: f.jobId }),
    ...(f.subscriptionId && { subscription_id: f.subscriptionId }),
    ...(f.topic.trim() && { topic: f.topic.trim() }),
    ...(reading && { reading_status: reading }),
    ...(triage && { triage }),
    ...(filter && { filter }),
  }
}
export function selectPage(set: Map<string, Paper>, papers: Paper[], checked: boolean) {
  for (const p of papers) {
    if (checked) set.set(p.id, p)
    else set.delete(p.id)
  }
}
export function splitTerms(value: string) {
  const result = new Map<string, string>()
  for (const part of value.split(/[,，;；\n]/)) {
    const word = part.trim().replace(/\s+/g, ' ')
    if (word && !result.has(word.toLowerCase())) result.set(word.toLowerCase(), word)
  }
  return [...result.values()]
}
export const targets = (papers: Paper[], kind: BatchKind, force: boolean) =>
  papers.filter((p) => force || (!p.is_analyzed && (kind === 'deep' || !p.triage))).map((p) => p.id)
export function validatePlan(p: CollectionPlan, auto: boolean) {
  if (!p.sources.length) return '至少选择一个可用来源'
  if (!Number.isInteger(p.max_results) || p.max_results < 1 || p.max_results > 100)
    return '每源上限需为 1 到 100 的整数'
  if (p.published_from && p.published_to && p.published_from > p.published_to)
    return '起始日期不能晚于结束日期'
  if (auto && p.sources.length * p.max_results > 100) return '自动快筛最多 100 篇，请调低每源上限'
  if (
    [p.keywords, p.exclude].some(
      (terms) => terms && (terms.length > 10 || terms.some((t) => t.length > 100)),
    )
  )
    return '每组最多 10 个词，每词不超过 100 个字符'
  if (
    p.arxiv_categories?.some((c) => !/^[A-Za-z][a-zA-Z0-9-]{0,20}(\.[A-Za-z]{2,5})?$/.test(c)) ||
    (p.arxiv_categories?.length || 0) > 30
  )
    return '请检查 arXiv 分类，例如 cs.CV、cs.AI，最多 30 项'
  return ''
}
export function failureReason(e: unknown) {
  const err = e as { response?: { data?: { detail?: string | { msg: string }[] } }; message?: string }
  const detail = err.response?.data?.detail
  return (Array.isArray(detail) ? detail[0]?.msg : detail) || err.message || '请求失败，请重试'
}

// APScheduler numbers weekdays from Monday (0) to Sunday (6).
const weekdays = ['一', '二', '三', '四', '五', '六', '日']
const dayKeys = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']
export function readTiming(cron: string) {
  const parts = (cron || '').trim().split(/\s+/)
  const [minute, hour, day, month, weekday] = parts
  if (
    parts.length === 5 &&
    day === '*' &&
    month === '*' &&
    /^\d{1,2}$/.test(minute) &&
    /^\d{1,2}$/.test(hour)
  ) {
    const time = hour.padStart(2, '0') + ':' + minute.padStart(2, '0')
    if (weekday === '*') return { mode: 'daily', time }
    const index = /^[0-6]$/.test(weekday) ? Number(weekday) : dayKeys.indexOf(weekday.toLowerCase())
    if (index >= 0) return { mode: dayKeys[index], time }
  }
  return { mode: 'custom', time: '08:00' }
}
export function formatTiming(cron: string, interval?: number) {
  if (!cron) return interval ? '每 ' + interval + ' 小时' : '未设置'
  const { mode, time } = readTiming(cron)
  if (mode === 'custom') return cron
  if (mode === 'daily') return '每天 ' + time
  return '每周' + weekdays[dayKeys.indexOf(mode)] + ' ' + time
}
export function toCron(mode: string, time: string, custom: string) {
  if (mode === 'custom') return custom.trim()
  const [hour, minute] = time.split(':').map(Number)
  return [minute, hour, '*', '*', mode === 'daily' ? '*' : mode].join(' ')
}
