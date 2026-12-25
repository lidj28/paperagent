import type { Paper, ReadingStatus } from '@/api/paperFeed'

export const readingLabels: Record<ReadingStatus, string> = {
  unread: '未读',
  reading: '在读',
  read: '已读',
  'read-later': '稍后读',
  favorite: '收藏',
}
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
export const canRead = (p: Paper) => !!(p.pdf_url || p.pdf_downloaded)

export function failureReason(e: unknown) {
  const err = e as { response?: { data?: { detail?: string | { msg: string }[] } }; message?: string }
  const detail = err.response?.data?.detail
  return (Array.isArray(detail) ? detail[0]?.msg : detail) || err.message || '请求失败，请重试'
}
