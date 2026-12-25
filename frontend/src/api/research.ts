import api from './client'
import type { HighlightRect } from './pdfChat'

export type Kind = 'excerpt' | 'note' | 'question' | 'finding'
export const labels: Record<Kind, string> = {
  excerpt: '原文摘录',
  note: '我的笔记',
  question: '待验证问题',
  finding: '分析结论',
}
export interface ProjectInput {
  name: string
  question: string
  keywords: string[]
  active: boolean
}
export interface Project extends ProjectInput {
  id: string
  memory_count: number
  updated_at: string
}
export interface RecordInput {
  project_id: string
  kind: Kind
  paper_id?: string | null
  session_id?: string | null
  page?: number | null
  run_id?: string | null
  finding_id?: string | null
  quote?: string
  rects?: HighlightRect[]
  body: string
}
export interface RecordSource {
  title: string
  paper_id?: string
  session_id?: string
  page?: number
  quote?: string
  rects?: HighlightRect[]
  body?: string
  run_id?: string
  finding_id?: string
  claim?: string
}
export interface Memory extends RecordInput {
  id: string
  title: string
  quote: string
  resolved: boolean
  anchors: string[]
  created_at: string
  updated_at: string
  source_status: 'available' | 'changed' | 'missing' | 'revoked'
}
export interface ResearchMatch {
  project_id: string | null
  memory_id: string | null
  kind: Kind | 'project' | 'automatic'
  source_id?: string
  session_id?: string | null
  terms: string[]
  page: number | null
}
export type Progress = {
  session_id: string
  paper_id: string | null
  finished: boolean
  page: number | null
  page_count: number
}
export type HistoryItem = {
  session_id: string | null
  paper_id: string | null
  title: string
  page: number | null
  page_count: number | null
  finished: boolean
  opened_at: string
}
export type History = { items: HistoryItem[]; total: number; read_count: number; reading_count: number }

const root = '/research'
export async function getProgress(id: string) {
  return (await api.get<Progress>(root + '/reading/' + encodeURIComponent(id), { timeout: 3500 })).data
}
export async function putProgress(id: string, page: number, finished?: boolean) {
  return (await api.put<Progress>(root + '/reading/' + encodeURIComponent(id), { page, finished })).data
}
export async function getHistory(state: 'all' | 'read' | 'reading' = 'all', limit = 20, offset = 0) {
  return (await api.get<History>(root + '/history', { params: { state, limit, offset } })).data
}
export async function listProjects() {
  return (
    await api.get<{
      projects: Project[]
      active_project_id: string | null
      automatic: boolean
      automatic_enabled: boolean
    }>(root + '/projects')
  ).data
}
export async function saveProject(input: ProjectInput, id?: string): Promise<Project> {
  const result = id
    ? await api.put(root + '/projects/' + id, input)
    : await api.post(root + '/projects', input)
  return result.data.project
}
export async function removeProject(id: string) {
  await api.delete(root + '/projects/' + id)
}
export async function focusProject(projectId: string | null, automatic = false) {
  await api.put(root + '/focus', { project_id: projectId, automatic })
}

export interface InterestSource {
  id: string
  title: string
  paper_id: string | null
  session_id: string | null
  page: number | null
  status: string
  selections: number
  notes: number
}
export interface Direction {
  label: string
  terms: string[]
  sources: InterestSource[]
}
export interface Interests {
  enabled: boolean
  automatic: boolean
  ignored: number
  saved_selections: number
  counts: { read: number; notes: number; selections: number }
  directions: Direction[]
}
export async function getInterests() {
  return (await api.get<Interests>(root + '/interests')).data
}
export async function changeInterests(changes: {
  enabled?: boolean
  ignore?: string
  restore?: boolean
}) {
  await api.put(root + '/interests', changes)
}
export async function forgetSelections() {
  await api.delete(root + '/interests/quick-ask')
}
export async function getMemories(
  projectId: string,
  kind: Kind | '',
  search: string,
  limit = 20,
  offset = 0,
) {
  return (
    await api.get<{ items: Memory[]; total: number }>(root + '/memories', {
      params: {
        project_id: projectId,
        kind: kind || undefined,
        search: search || undefined,
        limit,
        offset,
      },
    })
  ).data
}
export async function getMemory(id: string): Promise<Memory> {
  return (await api.get(root + '/memories/' + encodeURIComponent(id))).data.memory
}
export async function addMemory(input: RecordInput): Promise<Memory> {
  return (await api.post(root + '/memories', input)).data.memory
}
export async function reviseMemory(
  id: string,
  input: { body?: string; resolved?: boolean },
): Promise<Memory> {
  return (await api.patch(root + '/memories/' + id, input)).data.memory
}
export async function removeMemory(id: string) {
  await api.delete(root + '/memories/' + id)
}
