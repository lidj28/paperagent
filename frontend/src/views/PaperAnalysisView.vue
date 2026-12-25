<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import HudCard from '@/components/common/HudCard.vue'
import AgentTimeline from '@/components/papers/AgentTimeline.vue'
import ReportBlock from '@/components/analysis/ReportBlock.vue'
import ScorePanel from '@/components/analysis/ScorePanel.vue'
import InnovationBlock from '@/components/analysis/InnovationBlock.vue'
import RigorBlock from '@/components/analysis/RigorBlock.vue'
import CriticBlock from '@/components/analysis/CriticBlock.vue'
import ComparisonBlock from '@/components/analysis/ComparisonBlock.vue'
import ExperimentBlock from '@/components/analysis/ExperimentBlock.vue'
import {
  getPaper,
  getPaperTraces,
  getSimilarPapers,
  getCitationGraph,
  analyzePaper,
  recordInteraction,
  getPaperUserState,
  updateUserState,
  importToPdfReader,
  type Paper,
  type StageTrace,
} from '@/api/paperFeed'
import {
  parseAnalysis,
  parsePageRef,
  getFinalScore,
  getRecommendationLevel,
  countIssues,
  type StructuredAnalysis,
} from '@/types/analysis'

const route = useRoute()
const router = useRouter()
const paperId = computed(() => route.params.paperId as string)

// ── State ──

const loading = ref(true)
const error = ref<string | null>(null)

const paper = ref<Paper | null>(null)
const traces = ref<StageTrace[]>([])
const similarPapers = ref<any[]>([])
const citationData = ref<any>(null)
const sa = ref<StructuredAnalysis>(parseAnalysis(null))

// User feedback
const userRating = ref(0)
const userNote = ref('')
const savingFeedback = ref(false)
const feedbackMessage = ref('')
let loadTicket = 0

// ── Computed ──

const authors = computed(() => {
  if (!paper.value) return ''
  const raw = paper.value.authors
  return Array.isArray(raw) ? raw.join(', ') : raw || ''
})

const topics = computed(() => {
  if (!paper.value) return []
  const raw = paper.value.topics
  return Array.isArray(raw) ? raw : (raw || '').split(',').map((s: string) => s.trim()).filter(Boolean)
})

const recLevel = computed(() => getRecommendationLevel(sa.value))
const recLabel = computed(() => {
  switch (recLevel.value) {
    case 'must_read': return 'MUST READ'
    case 'recommended': return 'RECOMMENDED'
    case 'optional': return 'OPTIONAL'
    case 'skip': return 'SKIP'
    default: return 'NOT RATED'
  }
})
const recClass = computed(() => {
  switch (recLevel.value) {
    case 'must_read': return 'rec-must-read'
    case 'recommended': return 'rec-recommended'
    case 'optional': return 'rec-optional'
    case 'skip': return 'rec-skip'
    default: return ''
  }
})
const finalScore = computed(() => getFinalScore(sa.value))
const criticIssues = computed(() => countIssues(sa.value))

const hasAnalysis = computed(() =>
  sa.value.technicalAnalysis != null ||
  !!sa.value.flat.summary ||
  !!sa.value.flat.technical_analysis_text ||
  sa.value.flat.innovation_score != null ||
  (sa.value.flat.strengths?.length ?? 0) > 0
)

// Strengths / weaknesses from nested or flat
const strengths = computed(() => {
  // nested reading note contributions as strengths proxy (not exact), or flat
  return sa.value.flat.strengths ?? []
})
const weaknesses = computed(() => sa.value.flat.weaknesses ?? [])

// Citation metrics
const citationCount = computed(() => citationData.value?.citationCount ?? paper.value?.citation_count ?? 0)
const fwci = computed(() => citationData.value?.fwci ?? null)
const influentialCount = computed(() => citationData.value?.influentialCitationCount ?? null)

// ── Data loading ──

async function loadAll() {
  const ticket = ++loadTicket
  feedbackMessage.value = ''
  loading.value = true
  error.value = null
  try {
    const [paperResp, tracesResp, state] = await Promise.all([
      getPaper(paperId.value),
      getPaperTraces(paperId.value).catch(() => ({ latest_traces: [] })),
      getPaperUserState(paperId.value),
    ])
    if (ticket !== loadTicket) return
    userRating.value = state.user_rating ?? 0
    userNote.value = state.notes || ''
    paper.value = paperResp
    traces.value = tracesResp.latest_traces || []

    // Parse analysis into structured form
    sa.value = parseAnalysis(paperResp.analysis)

    // Record view interaction
    recordInteraction(paperId.value, 'view').catch(() => {})

    // Load secondary data in parallel
    Promise.all([
      getSimilarPapers(paperId.value, 8).then(r => { if (ticket === loadTicket) similarPapers.value = r.similar_papers || [] }).catch(() => {}),
      getCitationGraph(paperId.value).then(r => { if (ticket === loadTicket) citationData.value = r }).catch(() => {}),
    ])
  } catch (e) {
    if (ticket !== loadTicket) return
    error.value = e instanceof Error ? e.message : 'Failed to load paper'
  } finally {
    if (ticket === loadTicket) loading.value = false
  }
}

// ── Actions ──

async function handleAnalyze(complexity = 'standard') {
  try {
    await analyzePaper(paperId.value, complexity)
    await loadAll()
  } catch (e) {
    console.error('Analyze failed', e)
  }
}

async function handleImportPdf() {
  try {
    const resp = await importToPdfReader(paperId.value)
    if (resp.session_id) {
      router.push({ path: `/pdf-reader/${resp.session_id}` })
    }
  } catch (e) {
    console.error('Import failed', e)
  }
}

async function handleNavigatePage(page: number) {
  try {
    const resp = await importToPdfReader(paperId.value)
    if (resp.session_id) {
      router.push({ path: `/pdf-reader/${resp.session_id}`, query: { page: String(page) } })
    }
  } catch (e) {
    console.error('Navigate to page failed', e)
  }
}

async function submitRating() {
  if (savingFeedback.value) return
  const id = paperId.value
  savingFeedback.value = true
  feedbackMessage.value = ''
  try {
    await updateUserState(id, { user_rating: userRating.value || undefined, notes: userNote.value.trim() })
    if (id === paperId.value) feedbackMessage.value = '已保存'
  } catch {
    if (id === paperId.value) feedbackMessage.value = '保存失败，请重试'
  } finally {
    savingFeedback.value = false
  }
}

function goBack() {
  router.push({ name: 'papers' })
}

watch(paperId, loadAll, { immediate: true })
</script>

<template>
  <div class="paper-analysis-view">
    <!-- Loading Skeleton -->
    <div v-if="loading" class="analysis-skeleton">
      <div class="skel-block" style="width: 60px; height: 32px;"></div>
      <div class="skel-block" style="width: 100%; height: 80px;"></div>
      <div class="skel-block" style="width: 100%; height: 140px;"></div>
      <div class="skel-block" style="width: 100%; height: 200px;"></div>
      <div class="skel-block" style="width: 100%; height: 100px;"></div>
    </div>

    <!-- Error -->
    <HudCard v-else-if="error" class="center-state">
      <span class="material-symbols-outlined text-red" style="font-size: 48px;">error</span>
      <p>{{ error }}</p>
      <button class="btn-cyber btn-sm" @click="loadAll">RETRY</button>
    </HudCard>

    <!-- Content -->
    <template v-else-if="paper">
      <!-- Header row -->
      <div class="view-header">
        <button class="btn-ghost btn-sm" @click="goBack">
          <span class="material-symbols-outlined">arrow_back</span>
          PAPERS
        </button>
        <div class="header-actions">
          <button v-if="!paper.is_analyzed" class="btn-cyber btn-sm" @click="handleAnalyze('standard')">
            <span class="material-symbols-outlined">auto_awesome</span> ANALYZE
          </button>
          <button v-if="!paper.is_analyzed" class="btn-ghost btn-sm" @click="handleAnalyze('deep')">
            <span class="material-symbols-outlined">biotech</span> DEEP
          </button>
          <button v-if="paper.pdf_url || paper.pdf_downloaded" class="btn-cyber btn-sm btn-secondary" @click="handleImportPdf">
            <span class="material-symbols-outlined">picture_as_pdf</span> PDF READER
          </button>
          <a v-if="paper.url" :href="paper.url" target="_blank" class="btn-ghost btn-sm">
            <span class="material-symbols-outlined">open_in_new</span> SOURCE
          </a>
        </div>
      </div>

      <!-- Title card -->
      <div class="title-card">
        <div class="title-row">
          <div class="title-badges">
            <span v-if="finalScore != null" class="score-big" :style="{ color: finalScore >= 7 ? 'var(--c-secondary)' : finalScore >= 5 ? 'var(--c-primary)' : 'var(--c-alert)' }">{{ finalScore.toFixed(1) }}</span>
            <span class="rec-badge" :class="recClass">{{ recLabel }}</span>
            <span v-if="sa.readingNote?.paper_type" class="type-badge">
              {{ sa.readingNote.paper_type }}
            </span>
          </div>
          <span v-if="paper.source" class="source-tag text-muted">{{ paper.source }}</span>
        </div>
        <h1 class="paper-title">{{ paper.title }}</h1>
        <p class="paper-authors">{{ authors }}</p>
        <p v-if="paper.published_date" class="text-muted" style="font-size: 0.82rem;">
          Published: {{ paper.published_date.slice(0, 10) }}
        </p>
        <div v-if="topics.length" class="topics-row">
          <span v-for="t in topics" :key="t" class="topic-tag">{{ t }}</span>
        </div>
      </div>

      <!-- Not analyzed prompt -->
      <HudCard v-if="!paper.is_analyzed && !hasAnalysis && !traces.length" class="center-state">
        <span class="material-symbols-outlined text-muted" style="font-size: 48px;">auto_awesome</span>
        <p class="text-muted">This paper has not been analyzed yet.</p>
        <div style="display: flex; gap: 8px;">
          <button class="btn-cyber" @click="handleAnalyze('standard')">STANDARD ANALYSIS</button>
          <button class="btn-ghost" @click="handleAnalyze('deep')">DEEP ANALYSIS</button>
        </div>
      </HudCard>

      <!-- ═════════════════════════════════════════════════ -->
      <!-- INTERACTIVE REPORT BLOCKS                        -->
      <!-- ═════════════════════════════════════════════════ -->
      <!-- Abstract (always visible, before analysis blocks) -->
      <ReportBlock v-if="paper.abstract" title="Abstract" icon="description" :default-open="!hasAnalysis">
        <p class="abstract-text">{{ paper.abstract }}</p>
      </ReportBlock>

      <template v-if="hasAnalysis">

        <!-- 1. Score Overview (default open, hidden when no scores) -->
        <ReportBlock v-if="finalScore != null" title="Score Overview" icon="analytics" :default-open="true">
          <ScorePanel :analysis="sa" :paper-id="paperId" @navigate-page="handleNavigatePage" />
        </ReportBlock>

        <!-- 2. Technical Analysis (default open) -->
        <ReportBlock title="Technical Analysis" icon="biotech" :default-open="true">
          <div class="ta-body">
            <div v-if="sa.flat.summary" class="ta-section">
              <h5>Summary</h5>
              <p>{{ sa.flat.summary }}</p>
            </div>
            <div v-if="sa.readingNote?.main_contributions?.length" class="ta-section">
              <h5>Core Contributions</h5>
              <ul>
                <li v-for="(c, i) in sa.readingNote.main_contributions" :key="i">
                  {{ c.claim }}
                  <button v-if="parsePageRef(c.location)" class="page-ref-btn" @click="handleNavigatePage(parsePageRef(c.location)!)" :title="`Go to ${c.location}`">
                    <span class="material-symbols-outlined">description</span>{{ c.location }}
                  </button>
                </li>
              </ul>
            </div>
            <div v-if="sa.flat.methodology || sa.readingNote?.methodology" class="ta-section">
              <h5>Methodology</h5>
              <p v-if="sa.flat.methodology">{{ sa.flat.methodology }}</p>
              <p v-else-if="sa.readingNote?.methodology">
                <strong>{{ sa.readingNote.methodology.name }}</strong> — {{ sa.readingNote.methodology.description }}
              </p>
            </div>
            <!-- Key Findings: only show if no Core Contributions (avoids duplicate) -->
            <div v-if="sa.flat.key_findings?.length && !sa.readingNote?.main_contributions?.length" class="ta-section">
              <h5>Key Findings</h5>
              <ul>
                <li v-for="(f, i) in sa.flat.key_findings" :key="i">{{ f }}</li>
              </ul>
            </div>
            <div v-if="sa.technicalAnalysis?.key_insights?.length" class="ta-section">
              <h5>Key Insights</h5>
              <ul>
                <li v-for="(ins, i) in sa.technicalAnalysis.key_insights" :key="i">{{ ins }}</li>
              </ul>
            </div>
            <div v-if="sa.technicalAnalysis?.technical_depth || sa.flat.technical_analysis_text" class="ta-section">
              <h5>Technical Depth</h5>
              <p>{{ sa.technicalAnalysis?.technical_depth ?? sa.flat.technical_analysis_text }}</p>
            </div>
          </div>
        </ReportBlock>

        <!-- 3. Innovation Assessment -->
        <ReportBlock
          v-if="sa.technicalAnalysis?.innovation"
          title="Innovation Assessment"
          icon="lightbulb"
          :badge="sa.technicalAnalysis.innovation.innovation_type.replace('_', ' ')"
        >
          <InnovationBlock :innovation="sa.technicalAnalysis.innovation" />
        </ReportBlock>

        <!-- 4. Rigor Checklist -->
        <ReportBlock
          v-if="sa.technicalAnalysis?.rigor"
          title="Rigor Checklist"
          icon="science"
          :count="sa.technicalAnalysis.rigor.issues.length || null"
        >
          <RigorBlock :rigor="sa.technicalAnalysis.rigor" />
        </ReportBlock>

        <!-- 5. Strengths & Weaknesses -->
        <ReportBlock
          v-if="strengths.length || weaknesses.length"
          title="Strengths & Weaknesses"
          icon="balance"
          :count="strengths.length + weaknesses.length"
        >
          <div class="sw-grid">
            <div v-if="strengths.length" class="sw-col">
              <h5 class="text-green">Strengths</h5>
              <ul>
                <li v-for="(s, i) in strengths" :key="'s'+i">{{ s }}</li>
              </ul>
            </div>
            <div v-if="weaknesses.length" class="sw-col">
              <h5 class="text-red">Weaknesses</h5>
              <ul>
                <li v-for="(w, i) in weaknesses" :key="'w'+i">{{ w }}</li>
              </ul>
            </div>
          </div>
        </ReportBlock>

        <!-- 6. Critic Findings -->
        <ReportBlock
          v-if="sa.criticReport"
          title="Critic Findings"
          icon="rate_review"
          :count="criticIssues.total || null"
          :badge="criticIssues.critical > 0 ? `${criticIssues.critical} critical` : null"
        >
          <CriticBlock :critic="sa.criticReport" />
        </ReportBlock>

        <!-- 7. Experiments & Data -->
        <ReportBlock
          v-if="sa.readingNote?.experiments"
          title="Experiments & Data"
          icon="science"
        >
          <ExperimentBlock :experiments="sa.readingNote.experiments" />
        </ReportBlock>

        <!-- 8. Figures & Tables (from LLM extraction) -->
        <ReportBlock
          v-if="sa.readingNote?.figure_references?.length"
          title="Figures & Tables"
          icon="image"
          :count="sa.readingNote.figure_references.length"
        >
          <div class="figures-grid">
            <div
              v-for="(fig, i) in sa.readingNote.figure_references"
              :key="i"
              class="figure-card"
              @click="handleNavigatePage(fig.page)"
            >
              <img
                :src="`/api/pipeline/papers/${paperId}/page-image/${fig.page}?dpi=100`"
                :alt="fig.figure_id"
                class="figure-thumb"
                loading="lazy"
              />
              <div class="figure-info">
                <span class="figure-id">{{ fig.figure_id }}</span>
                <span class="figure-page">p.{{ fig.page }}</span>
              </div>
              <p class="figure-desc">{{ fig.description }}</p>
            </div>
          </div>
        </ReportBlock>

        <!-- 9. Cross-Paper Comparisons -->
        <ReportBlock
          v-if="(sa.technicalAnalysis?.compared_to?.length ?? 0) > 0 || similarPapers.length > 0"
          title="Cross-Paper Comparisons"
          icon="hub"
          :count="(sa.technicalAnalysis?.compared_to?.length ?? 0) + similarPapers.length"
        >
          <ComparisonBlock
            :compared-to="sa.technicalAnalysis?.compared_to ?? []"
            :similar-papers="similarPapers"
          />
        </ReportBlock>

        <!-- 9. Recommendation Reasoning -->
        <ReportBlock
          v-if="sa.recommendation"
          title="Recommendation Reasoning"
          icon="recommend"
        >
          <div class="rec-body">
            <p>{{ sa.recommendation.reasoning }}</p>
            <div v-if="sa.recommendation.research_directions.length" class="rec-section">
              <h5>Suggested Research Directions</h5>
              <ul>
                <li v-for="(d, i) in sa.recommendation.research_directions" :key="i">{{ d }}</li>
              </ul>
            </div>
            <div v-if="Object.keys(sa.recommendation.personalization_factors).length" class="rec-section">
              <h5>Personalization Factors</h5>
              <div class="pf-grid">
                <div v-for="(val, key) in sa.recommendation.personalization_factors" :key="key" class="pf-item">
                  <span class="pf-key">{{ key }}</span>
                  <span class="pf-val">{{ val }}</span>
                </div>
              </div>
            </div>
          </div>
        </ReportBlock>
      </template>

      <!-- Agent Pipeline Trace -->
      <ReportBlock v-if="traces.length" title="Agent Pipeline Trace" icon="account_tree">
        <AgentTimeline :traces="traces" />
      </ReportBlock>

      <!-- ═════════════════════════════════════════════════ -->
      <!-- FOOTER: Feedback + Metadata                      -->
      <!-- ═════════════════════════════════════════════════ -->

      <div class="footer-grid">
        <!-- 评分与笔记 -->
        <div class="footer-card">
          <h4 class="footer-title">
            <span class="material-symbols-outlined">rate_review</span>
            评分与笔记
          </h4>
          <div class="rating-row">
            <button
              v-for="n in 5" :key="n"
              class="star-btn" :class="{ active: n <= userRating }"
              :disabled="savingFeedback" @click="userRating = n; feedbackMessage = ''"
            >★</button>
          </div>
          <textarea v-model="userNote" class="note-input" aria-label="论文笔记" placeholder="记录关心的方法、研究问题或结论" :disabled="savingFeedback" @input="feedbackMessage = ''" rows="3" />
          <button class="btn-cyber btn-sm" style="margin-top: 8px;" :disabled="savingFeedback" @click="submitRating">保存笔记</button>
          <span role="status">{{ feedbackMessage }}</span>
        </div>

        <!-- Academic Metrics + Metadata -->
        <div class="footer-card">
          <h4 class="footer-title">
            <span class="material-symbols-outlined">school</span>
            Metadata
          </h4>
          <div class="meta-chips">
            <span class="meta-chip">Citations: {{ citationCount }}</span>
            <span v-if="fwci != null" class="meta-chip">FWCI: {{ fwci.toFixed(2) }}</span>
            <span v-if="influentialCount != null" class="meta-chip">Influential: {{ influentialCount }}</span>
            <span class="meta-chip" :class="paper.has_code ? 'chip-green' : ''">
              Code: {{ paper.has_code ? '✓' : '✗' }}
            </span>
            <span class="meta-chip">Source: {{ paper.source }}</span>
          </div>
          <a v-if="paper.code_url" :href="paper.code_url" target="_blank" class="code-link">
            <span class="material-symbols-outlined">code</span> {{ paper.code_url }}
          </a>
          <div class="meta-id text-muted">ID: {{ paper.id }}</div>
        </div>
      </div>

    </template>
  </div>
</template>

<style scoped>
.paper-analysis-view {
  max-width: 900px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

/* Header */
.view-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}
.header-actions { display: flex; gap: 8px; flex-wrap: wrap; }

/* Title card */
.title-card {
  background: var(--bg-panel);
  border: var(--border-base);
  border-radius: 10px;
  padding: 20px 24px;
}
.title-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
}
.title-badges { display: flex; align-items: center; gap: 10px; }
.score-big {
  font-family: var(--font-head, 'Rajdhani', sans-serif);
  font-size: 2rem;
  font-weight: 700;
  line-height: 1;
}
.rec-badge {
  font-size: 0.7rem;
  font-weight: 700;
  letter-spacing: 0.06em;
  padding: 3px 10px;
  border-radius: 3px;
  text-transform: uppercase;
}
.rec-must-read { background: rgba(0, 255, 157, 0.14); color: var(--c-secondary, #00FF9D); }
.rec-recommended { background: rgba(0, 242, 255, 0.12); color: var(--c-primary, #00F2FF); }
.rec-optional { background: rgba(148, 163, 184, 0.12); color: var(--c-text-muted, #94A3B8); }
.rec-skip { background: rgba(255, 62, 62, 0.1); color: var(--c-alert, #FF3E3E); }
.type-badge {
  font-size: 0.68rem;
  padding: 2px 8px;
  border-radius: 3px;
  background: rgba(168, 130, 255, 0.1);
  color: #A882FF;
  text-transform: uppercase;
  font-weight: 600;
}
.source-tag { font-size: 0.72rem; text-transform: uppercase; }
.paper-title {
  font-family: var(--font-serif, 'Merriweather', serif);
  font-size: 1.3rem;
  font-weight: 700;
  line-height: 1.4;
  text-transform: none;
  letter-spacing: normal;
  margin-bottom: 6px;
}
.paper-authors { font-size: 0.88rem; color: var(--c-text-muted); margin: 0 0 4px; }
.topics-row { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 10px; }
.topic-tag {
  font-size: 0.7rem;
  padding: 2px 8px;
  border-radius: 2px;
  background: rgba(0, 242, 255, 0.06);
  color: var(--c-primary, #00F2FF);
  border: 1px solid rgba(0, 242, 255, 0.15);
}

/* ── Technical Analysis body ── */
.ta-body { display: flex; flex-direction: column; gap: 14px; }
.ta-section h5 {
  font-size: 0.72rem;
  text-transform: uppercase;
  color: var(--c-text-muted, #94A3B8);
  margin: 0 0 4px;
  letter-spacing: 0.04em;
}
.ta-section p {
  margin: 0;
  font-size: 0.84rem;
  line-height: 1.7;
  color: var(--c-text-main, #fff);
  white-space: pre-wrap;
}
.ta-section ul {
  margin: 0;
  padding-left: 16px;
  font-size: 0.84rem;
  line-height: 1.6;
  color: var(--c-text-main, #fff);
}

/* ── Strengths & Weaknesses ── */
.sw-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 20px;
}
@media (max-width: 600px) { .sw-grid { grid-template-columns: 1fr; } }
.sw-col h5 {
  font-size: 0.72rem;
  text-transform: uppercase;
  margin: 0 0 6px;
  letter-spacing: 0.04em;
}
.sw-col ul {
  margin: 0;
  padding-left: 16px;
  font-size: 0.82rem;
  line-height: 1.5;
  color: var(--c-text-main, #fff);
}

/* ── Recommendation body ── */
.rec-body { display: flex; flex-direction: column; gap: 12px; }
.rec-body > p {
  margin: 0;
  font-size: 0.84rem;
  line-height: 1.7;
  white-space: pre-wrap;
  color: var(--c-text-main, #fff);
}
.rec-section h5 {
  font-size: 0.72rem;
  text-transform: uppercase;
  color: var(--c-text-muted, #94A3B8);
  margin: 0 0 4px;
  letter-spacing: 0.04em;
}
.rec-section ul {
  margin: 0;
  padding-left: 16px;
  font-size: 0.82rem;
  line-height: 1.5;
  color: var(--c-text-main, #fff);
}
.pf-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; }
@media (max-width: 600px) { .pf-grid { grid-template-columns: 1fr; } }
.pf-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 10px;
  border: 1px solid rgba(0, 242, 255, 0.08);
  border-radius: 4px;
  background: rgba(0, 0, 0, 0.15);
}
.pf-key {
  font-size: 0.7rem;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--c-primary, #00F2FF);
  font-weight: 600;
}
.pf-val { font-size: 0.78rem; line-height: 1.4; color: var(--c-text-main, #fff); }

/* ── Footer: Feedback + Metadata ── */
.footer-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
  margin-top: 4px;
}
@media (max-width: 600px) { .footer-grid { grid-template-columns: 1fr; } }
.footer-card {
  background: var(--bg-panel);
  border: 1px solid var(--c-border, rgba(0, 242, 255, 0.08));
  border-radius: 8px;
  padding: 16px 18px;
}
.footer-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.82rem;
  margin: 0 0 10px;
  color: var(--c-text-muted, #94A3B8);
}
.footer-title .material-symbols-outlined { font-size: 18px; }

/* Rating */
.rating-row { display: flex; gap: 4px; margin-bottom: 10px; }
.star-btn {
  background: none; border: none;
  font-size: 1.4rem; color: rgba(148, 163, 184, 0.3);
  cursor: pointer; transition: color 0.15s;
}
.star-btn:hover, .star-btn.active { color: #FFD700; }
.note-input {
  width: 100%;
  background: rgba(0, 0, 0, 0.3);
  border: 1px solid rgba(0, 242, 255, 0.12);
  color: var(--c-text-main, #fff);
  font-size: 0.82rem;
  padding: 8px 10px;
  border-radius: 4px;
  resize: vertical;
  font-family: var(--font-body, 'Inter', sans-serif);
}
.note-input:focus { outline: none; border-color: var(--c-primary, #00F2FF); }

/* Metadata */
.meta-chips { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
.meta-chip {
  font-size: 0.72rem;
  padding: 2px 8px;
  border-radius: 3px;
  background: rgba(0, 242, 255, 0.06);
  color: var(--c-text-muted, #94A3B8);
}
.chip-green { background: rgba(0, 255, 157, 0.08); color: var(--c-secondary, #00FF9D); }
.code-link {
  display: flex; align-items: center; gap: 6px;
  font-size: 0.78rem; color: var(--c-secondary, #00FF9D);
  text-decoration: none; word-break: break-all;
}
.code-link:hover { text-decoration: underline; }
.meta-id { font-size: 0.72rem; margin-top: 6px; word-break: break-all; }

/* ── States ── */
.center-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  padding: 40px;
  text-align: center;
}
.text-green { color: var(--c-secondary, #00FF9D); }
.text-red { color: var(--c-alert, #FF3E3E); }
.text-muted { color: var(--c-text-muted, #94A3B8); }

/* Abstract */
.abstract-text {
  font-size: 0.88rem;
  line-height: 1.7;
  color: var(--c-text-main, #fff);
  margin: 0;
}

/* ── Skeleton ── */
@keyframes analysis-pulse {
  0%, 100% { opacity: 0.10; }
  50% { opacity: 0.20; }
}
.analysis-skeleton {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.skel-block {
  background: rgba(0, 242, 255, 0.12);
  border-radius: 6px;
  animation: analysis-pulse 1.6s ease-in-out infinite;
}

/* Figures & Tables grid */
.figures-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 12px;
}
.figure-card {
  border: 1px solid var(--c-border, rgba(0, 242, 255, 0.08));
  border-radius: 8px;
  overflow: hidden;
  cursor: pointer;
  transition: border-color 0.2s, box-shadow 0.2s;
}
.figure-card:hover {
  border-color: var(--c-primary, #00F2FF);
  box-shadow: 0 0 12px rgba(0, 200, 255, 0.08);
}
.figure-thumb {
  width: 100%;
  height: 160px;
  object-fit: cover;
  object-position: top;
  background: rgba(0, 0, 0, 0.3);
}
.figure-info {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 6px 10px 2px;
}
.figure-id {
  font-size: 0.78rem;
  font-weight: 600;
  color: var(--c-primary, #00F2FF);
}
.figure-page {
  font-size: 0.68rem;
  font-family: var(--font-mono, monospace);
  color: var(--c-text-muted, #94A3B8);
  padding: 1px 5px;
  border: 1px solid var(--c-border);
  border-radius: 3px;
}
.figure-desc {
  padding: 0 10px 8px;
  margin: 0;
  font-size: 0.76rem;
  line-height: 1.4;
  color: var(--c-text-muted, #94A3B8);
}

/* Page reference inline button */
.page-ref-btn {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 0 5px;
  margin-left: 6px;
  border: 1px solid var(--c-primary, #00F2FF);
  border-radius: 3px;
  background: rgba(0, 242, 255, 0.06);
  color: var(--c-primary, #00F2FF);
  font-size: 0.68rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.15s;
  font-family: var(--font-mono, monospace);
  vertical-align: middle;
}
.page-ref-btn .material-symbols-outlined { font-size: 12px; }
.page-ref-btn:hover {
  background: rgba(0, 242, 255, 0.15);
  box-shadow: 0 0 6px rgba(0, 242, 255, 0.15);
}
</style>
