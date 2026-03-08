/**
 * TypeScript interfaces mirroring backend Pydantic contracts (contracts.py)
 * + parseAnalysis() dual-format compatibility (nested contracts vs flat fields)
 */

// ── Enums ──

export type PaperType = 'method' | 'system' | 'empirical' | 'survey' | 'theory' | 'benchmark' | 'position'
export type InnovationType = 'paradigm_shift' | 'major_improvement' | 'incremental' | 'combination' | 'application'
export type IssueSeverity = 'critical' | 'major' | 'minor'
export type ClaimStatus = 'verified' | 'partially' | 'unverified' | 'contradicted'
export type RecommendationLevel = 'must_read' | 'recommended' | 'optional' | 'skip'
export type EvidenceType = 'text' | 'table' | 'figure' | 'formula' | 'code' | 'citation' | 'section'

// ── Evidence ──

export interface EvidenceLocation {
  page_index?: number | null
  section?: string | null
  bbox?: Record<string, number> | null
  element_id?: string | null
}

export interface Evidence {
  content: string
  evidence_type: EvidenceType
  location?: EvidenceLocation | null
  confidence: number
  snippet?: string | null
  source?: string | null
}

// ── Reader (ReadingNote) ──

export interface ExtractedClaim {
  claim: string
  location: string
  confidence: 'explicit' | 'inferred' | 'uncertain'
  evidence?: Evidence | null
}

export interface ExtractedMethod {
  name: string
  description: string
  components: string[]
  novelty_claims: ExtractedClaim[]
}

export interface ExtractedExperiment {
  datasets: string[]
  baselines: string[]
  metrics: string[]
  main_results: Record<string, any>
  ablation_studies: string[]
}

export interface ExtractedLimitation {
  description: string
  acknowledged_by_authors: boolean
  location: string
}

export interface FigureReference {
  figure_id: string
  page: number
  description: string
}

export interface ReadingNoteContract {
  paper_id: string
  paper_type: PaperType
  title: string
  authors: string[]
  venue: string
  problem_statement: string
  main_contributions: ExtractedClaim[]
  methodology: ExtractedMethod
  experiments?: ExtractedExperiment | null
  claimed_improvements: ExtractedClaim[]
  acknowledged_limitations: ExtractedLimitation[]
  future_work: string[]
  key_references: string[]
  compared_methods: string[]
  code_available: boolean
  code_url?: string | null
  data_available: boolean
  extraction_confidence: number
  figure_references?: FigureReference[]
}

// ── Analyst (TechnicalAnalysis) ──

export interface DimensionScore {
  dimension: 'innovation' | 'rigor' | 'clarity' | 'impact' | 'practicality'
  score: number
  reasoning: string
  evidence: (Evidence | string)[]
  confidence: number
}

export interface InnovationAnalysis {
  innovation_type: InnovationType
  novelty_description: string
  technical_novelty: string[]
  conceptual_novelty: string[]
  comparison_to_prior_work: string
}

export interface RigorAnalysis {
  experimental_design_quality: string
  baseline_fairness: boolean
  ablation_completeness: boolean
  statistical_validity: boolean
  reproducibility_assessment: string
  issues: string[]
}

export interface TechnicalAnalysisContract {
  paper_id: string
  paper_type: PaperType
  innovation: InnovationAnalysis
  rigor: RigorAnalysis
  technical_depth: string
  key_insights: string[]
  potential_issues: string[]
  scores: Record<string, DimensionScore>
  compared_to: Array<Record<string, any>>
  analysis_confidence: number
  needs_critic_review: boolean
}

// ── Critic (CriticReport) ──

export interface CriticIssue {
  dimension: string
  severity: IssueSeverity
  description: string
  evidence: Evidence | string
  suggestion?: string | null
}

export interface ClaimVerification {
  claim: string
  status: ClaimStatus
  verification_notes: string
  contradicting_evidence?: Evidence | string | null
  supporting_evidence?: Evidence[] | null
}

export interface ScoreAdjustment {
  dimension: string
  original_score: number
  suggested_score: number
  adjustment_reason: string
}

export interface CriticReportContract {
  paper_id: string
  issues: CriticIssue[]
  claim_verifications: ClaimVerification[]
  score_adjustments: ScoreAdjustment[]
  analysis_quality: 'excellent' | 'good' | 'acceptable' | 'poor'
  major_concerns: string[]
  minor_concerns: string[]
  reproducibility_score: number
  reproducibility_notes: string
}

// ── Evaluator (FinalEvaluation) ──

export interface AggregatedScore {
  dimension: string
  original_score: number
  critic_adjustment: number
  user_weight: number
  final_score: number
  score_sources: string[]
}

export interface EvaluationContract {
  paper_id: string
  aggregated_scores: Record<string, AggregatedScore>
  final_score: number
  recommendation: RecommendationLevel
  score_breakdown: Record<string, any>
}

// ── Recommender (Recommendation) ──

export interface RecommendationContract {
  paper_id: string
  level: RecommendationLevel
  reasoning: string
  related_paper_ids: string[]
  research_directions: string[]
  personalization_factors: Record<string, string>
  novelty_assessment?: string | null
}

// ── Aggregated structured analysis ──

export interface StructuredAnalysis {
  readingNote: ReadingNoteContract | null
  technicalAnalysis: TechnicalAnalysisContract | null
  criticReport: CriticReportContract | null
  evaluation: EvaluationContract | null
  recommendation: RecommendationContract | null
  // flat-field fallbacks (for old data that lacks nested contracts)
  flat: FlatFields
}

export interface FlatFields {
  summary?: string
  methodology?: string
  key_findings?: string[]
  strengths?: string[]
  weaknesses?: string[]
  novelty_assessment?: string
  open_questions?: string[]
  technical_analysis_text?: string
  review?: string
  innovation_score?: number
  rigor_score?: number
  clarity_score?: number
  impact_score?: number
  practicality_score?: number
}

// ── Score dimensions config ──

export const DIMENSIONS = [
  'innovation', 'rigor', 'clarity', 'impact', 'practicality',
] as const
export type Dimension = (typeof DIMENSIONS)[number]

export const DIMENSION_LABELS: Record<Dimension, string> = {
  innovation: 'Innovation',
  rigor: 'Rigor',
  clarity: 'Clarity',
  impact: 'Impact',
  practicality: 'Practicality',
}

export const DIMENSION_WEIGHTS: Record<Dimension, number> = {
  innovation: 0.25,
  rigor: 0.25,
  clarity: 0.15,
  impact: 0.20,
  practicality: 0.15,
}

// ── Parser ──

function parseStringOrObj<T>(val: any): T | null {
  if (!val) return null
  if (typeof val === 'string') {
    try { return JSON.parse(val) as T } catch { return null }
  }
  if (typeof val === 'object') return val as T
  return null
}

// ── Format generation detection ──

type AnalysisGeneration = 1 | 2 | 3 | 4

function detectGeneration(raw: Record<string, any>): AnalysisGeneration {
  if (raw.reader || raw.analyst) return 4
  if (raw.reading_note) return 3
  if (raw._pipeline_version) return 1
  if (raw.one_sentence_summary !== undefined) return 2
  return 3 // fallback
}

/** Normalize Gen 1/2 into flat fields the rest of the parser expects */
function normalizeGen1(raw: Record<string, any>): Record<string, any> {
  const ev = raw.evaluation
  const da = raw.detailed_analysis
  const ca = raw.critical_analysis
  const meth = raw.methodology

  // Build a technical_analysis_text from detailed_analysis sub-fields
  let taText: string | undefined
  if (da && typeof da === 'object') {
    const parts = [da.problem_background, da.core_contribution, da.technical_approach, da.key_insights]
      .filter(v => v && !(Array.isArray(v) && v.length === 0))
      .map(p => typeof p === 'string' ? p : Array.isArray(p) ? p.join('\n') : '')
      .filter(Boolean)
    if (parts.length) taText = parts.join('\n\n')
  }

  return {
    ...raw,
    summary: raw.one_sentence_summary ?? raw.summary,
    methodology: typeof meth === 'object' ? meth?.summary : meth,
    key_findings: raw.key_takeaways ?? raw.key_findings,
    strengths: ca?.strengths ?? raw.strengths,
    weaknesses: ca?.weaknesses ?? raw.weaknesses,
    innovation_score: ev?.innovation_score,
    rigor_score: ev?.rigor_score,
    clarity_score: ev?.clarity_score,
    impact_score: ev?.impact_score,
    practicality_score: ev?.practicality_score,
    technical_analysis_text: taText,
    novelty_assessment: raw.novelty_assessment,
    open_questions: raw.open_questions,
    review: typeof raw.critic_review === 'string' ? raw.critic_review : undefined,
    // Prevent misshapen evaluation from being parsed as EvaluationContract
    evaluation: undefined,
  }
}

function normalizeGen2(raw: Record<string, any>): Record<string, any> {
  const ev = raw.evaluation
  const cr = raw.critic_review
  const meth = raw.methodology

  return {
    ...raw,
    summary: raw.one_sentence_summary ?? raw.summary,
    methodology: typeof meth === 'object' ? meth?.core_method : meth,
    key_findings: raw.key_takeaways ?? raw.key_findings,
    strengths: cr?.strengths ?? raw.strengths,
    weaknesses: cr?.weaknesses ?? raw.weaknesses,
    innovation_score: ev?.innovation_score,
    rigor_score: ev?.rigor_score,
    clarity_score: ev?.clarity_score,
    impact_score: ev?.impact_score,
    practicality_score: ev?.practicality_score,
    novelty_assessment: raw.novelty_assessment,
    open_questions: raw.open_questions,
    review: typeof cr === 'object' ? undefined : cr,
    // Prevent misshapen evaluation from being parsed as EvaluationContract
    evaluation: undefined,
  }
}

function normalizeGen4(raw: Record<string, any>): Record<string, any> {
  const reader = raw.reader
  const analyst = raw.analyst
  const critic = raw.critic?.review ?? raw.critic

  return {
    ...raw,
    summary: reader?.summary,
    technical_analysis_text: analyst?.analysis,
    strengths: critic?.strengths,
    weaknesses: critic?.weaknesses,
    review: critic?.reproducibility_score != null
      ? `Reproducibility: ${critic.reproducibility_score}/10`
      : undefined,
    // Gen 4 has no scores or nested contracts
    evaluation: undefined,
    reading_note: undefined,
    critic_report: undefined,
    recommendation_detail: undefined,
  }
}

/**
 * Parse raw analysis data (from GET /api/paper/:id) into structured form.
 * Handles 4 historical format generations + nested contract format.
 */
export function parseAnalysis(raw: Record<string, any> | null | undefined): StructuredAnalysis {
  if (!raw) {
    return { readingNote: null, technicalAnalysis: null, criticReport: null, evaluation: null, recommendation: null, flat: {} }
  }

  // Detect format generation and normalize to a common key layout
  const gen = detectGeneration(raw)
  const norm = gen === 1 ? normalizeGen1(raw)
             : gen === 2 ? normalizeGen2(raw)
             : gen === 4 ? normalizeGen4(raw)
             : raw // Gen 3: use as-is

  // Nested contracts (Gen 3 pipeline — keys written by _persist_analysis_result)
  const readingNote = parseStringOrObj<ReadingNoteContract>(norm.reading_note)
  const technicalAnalysis = parseStringOrObj<TechnicalAnalysisContract>(norm.technical_analysis)
  const criticReport = parseStringOrObj<CriticReportContract>(norm.critic_report)
  // Only parse evaluation if it has the contract shape (aggregated_scores + final_score)
  const rawEval = norm.evaluation
  const evaluation = (rawEval && typeof rawEval === 'object' && rawEval.aggregated_scores)
    ? parseStringOrObj<EvaluationContract>(rawEval)
    : null
  const recommendation = parseStringOrObj<RecommendationContract>(norm.recommendation_detail)

  // Flat fields (from normalized data — works for all generations)
  const flat: FlatFields = {
    summary: norm.summary ?? norm.executive_summary,
    methodology: typeof norm.methodology === 'string' ? norm.methodology : undefined,
    key_findings: asArray(norm.key_findings),
    strengths: asArray(norm.strengths),
    weaknesses: asArray(norm.weaknesses),
    novelty_assessment: norm.novelty_assessment,
    open_questions: asArray(norm.open_questions),
    technical_analysis_text: norm.technical_analysis_text ?? (typeof norm.technical_analysis === 'string' ? norm.technical_analysis : undefined),
    review: norm.review,
    innovation_score: asNum(norm.innovation_score),
    rigor_score: asNum(norm.rigor_score),
    clarity_score: asNum(norm.clarity_score),
    impact_score: asNum(norm.impact_score),
    practicality_score: asNum(norm.practicality_score),
  }

  return { readingNote, technicalAnalysis, criticReport, evaluation, recommendation, flat }
}

// ── Helpers used by components ──

/** Get dimension score — prefers nested contract, falls back to flat */
export function getDimensionScore(sa: StructuredAnalysis, dim: Dimension): number | null {
  const nested = sa.technicalAnalysis?.scores?.[dim]
  if (nested) return nested.score
  const flatKey = `${dim}_score` as keyof FlatFields
  return (sa.flat[flatKey] as number) ?? null
}

/** Get aggregated final score for a dimension (with critic adjustment) */
export function getAggregatedScore(sa: StructuredAnalysis, dim: Dimension): AggregatedScore | null {
  return sa.evaluation?.aggregated_scores?.[dim] ?? null
}

/** Get the overall final score */
export function getFinalScore(sa: StructuredAnalysis): number | null {
  if (sa.evaluation?.final_score != null) return sa.evaluation.final_score
  // fallback: compute weighted average from flat scores
  let sum = 0, w = 0
  for (const dim of DIMENSIONS) {
    const s = getDimensionScore(sa, dim)
    if (s != null) {
      const dw = DIMENSION_WEIGHTS[dim]
      sum += s * dw
      w += dw
    }
  }
  return w > 0 ? Math.round((sum / w) * 10) / 10 : null
}

/** Get recommendation level */
export function getRecommendationLevel(sa: StructuredAnalysis): RecommendationLevel | null {
  return sa.evaluation?.recommendation ?? sa.recommendation?.level ?? null
}

/** Count critic issues by severity */
export function countIssues(sa: StructuredAnalysis): { critical: number; major: number; minor: number; total: number } {
  const issues = sa.criticReport?.issues ?? []
  const critical = issues.filter(i => i.severity === 'critical').length
  const major = issues.filter(i => i.severity === 'major').length
  const minor = issues.filter(i => i.severity === 'minor').length
  return { critical, major, minor, total: issues.length }
}

/** Normalize evidence to string */
export function evidenceToString(e: Evidence | string): string {
  if (typeof e === 'string') return e
  let s = e.content
  if (e.location?.section) s += ` [${e.location.section}]`
  else if (e.location?.page_index != null) s += ` [p.${e.location.page_index + 1}]`
  return s
}

/** Extract page number from a "p.N" reference in an evidence string.
 *  Returns 1-based page number or null. */
export function parsePageRef(text: string): number | null {
  // Match patterns: "p.3", "p3", "Page 3", "page 3", "p.3,"
  const m = text.match(/\bp\.?\s*(\d+)/i) || text.match(/\bpage\s+(\d+)/i)
  return m ? parseInt(m[1], 10) : null
}

/** Build page image URL for a paper */
export function pageImageUrl(paperId: string, page: number, dpi = 150): string {
  return `/api/pipeline/papers/${paperId}/page-image/${page}?dpi=${dpi}`
}

// ── Internal utilities ──

function asArray(val: any): string[] | undefined {
  if (Array.isArray(val)) return val
  if (typeof val === 'string') {
    try {
      const p = JSON.parse(val)
      if (Array.isArray(p)) return p
    } catch { /* not json */ }
    return val.split('\n').map((s: string) => s.replace(/^[-•*]\s*/, '').trim()).filter(Boolean)
  }
  return undefined
}

function asNum(val: any): number | undefined {
  if (typeof val === 'number') return val
  if (typeof val === 'string') {
    const n = parseFloat(val)
    return isNaN(n) ? undefined : n
  }
  return undefined
}
