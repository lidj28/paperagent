// Lecture Types - 论文精讲相关类型

export type DifficultyLevel = 'beginner' | 'intermediate' | 'advanced'
export type LectureStatus = 'pending' | 'generating' | 'completed' | 'failed'
export type LectureMode = 'quick' | 'deep'

// 引用 - 链接到文档元素
export interface Citation {
  element_id: string
  page_index: number
  bbox?: { x0: number; y0: number; x1: number; y1: number }
  snippet?: string
  snippet_hash?: string
}

// 术语表条目
export interface GlossaryTerm {
  term: string
  definition: string
  related_elements: string[]
}

// 精读概览
export interface LectureOverview {
  one_sentence: string
  who_should_read: string[]
  prerequisites: string[]
  risks: string[]
}

export interface MathConcept {
  name: string
  definition: string
  formula: string | null
  derivation: string | null
  intuition: string
  applications: string[]
  citations: Citation[]
}

export interface LectureSection {
  id: string
  title: string
  content: string
  bullets: string[]
  math_concepts: MathConcept[]
  key_points: string[]
  citations: Citation[]
  order: number
}

export interface LectureReport {
  id: string
  paper_id: string
  document_id?: string
  paper_title: string
  mode: LectureMode
  overview?: LectureOverview
  sections: LectureSection[]
  key_tables: string[]
  key_figures: string[]
  glossary: GlossaryTerm[]
  repro_checklist: string[]
  summary: string
  prerequisites: string[]
  difficulty_level: DifficultyLevel
  estimated_reading_time: number
  math_detail_enabled: boolean
  created_at: string
  status: LectureStatus
}

export interface QAMessage {
  role: 'user' | 'assistant'
  content: string
  timestamp: string
  references: string[]
}

export interface QASession {
  id: string
  lecture_id: string
  messages: QAMessage[]
  paper_context: string
}

// API Response Types
export interface LecturesResponse {
  success: boolean
  lectures: LectureReport[]
  total: number
}

export interface LectureResponse {
  success: boolean
  lecture: LectureReport
}

export interface UploadResponse {
  success: boolean
  paper_id: string
  title: string
  filename: string
  page_count: number
  text_length: number
  pdf_path: string
  task_id?: string
  auto_generate?: boolean
  error?: string
  // 去重相关
  is_duplicate?: boolean
  arxiv_id?: string | null
  message?: string
}

export interface GenerateResponse {
  status: string
  task_id: string
  paper_id: string
}

export interface QAResponse {
  success: boolean
  session_id: string
  answer: QAMessage
  error?: string
}

export interface TaskStatusResponse {
  status: 'running' | 'completed' | 'failed'
  progress: number
  message: string
  current_section?: string
  result?: {
    lecture_id: string
  }
  error?: string
}
