<script setup lang="ts">
/**
 * AnalysisPanel - 论文 Agent 分析侧边栏
 *
 * 当 PDF session 关联了论文时，展示 agent 分析结果：
 * 评分、推荐等级、摘要、关键发现、优缺点等。
 */
import { ref, watch, computed, onUnmounted } from 'vue'
import { getSessionPaperAnalysis, type SessionPaperAnalysis } from '@/api/pdfChat'
import { recordInteraction } from '@/api/paperFeed'

const props = defineProps<{
  sessionId: string | undefined
}>()

const loading = ref(false)
const data = ref<SessionPaperAnalysis | null>(null)
const error = ref<string | null>(null)

// 展开/收起各卡片
const expandedSections = ref<Record<string, boolean>>({
  summary: true,
  scores: true,
  strengths: false,
  weaknesses: false,
  methodology: false,
  contributions: false,
  collaboration: false,
})

function toggle(key: string) {
  expandedSections.value[key] = !expandedSections.value[key]
}

const recClass = computed(() => {
  switch (data.value?.recommendation) {
    case 'must_read': return 'rec-must-read'
    case 'recommended': return 'rec-recommended'
    case 'optional': return 'rec-optional'
    case 'skip': return 'rec-skip'
    default: return ''
  }
})
const recLabel = computed(() => {
  switch (data.value?.recommendation) {
    case 'must_read': return 'MUST READ'
    case 'recommended': return 'RECOMMENDED'
    case 'optional': return 'OPTIONAL'
    case 'skip': return 'SKIP'
    default: return ''
  }
})

const scoreBreakdown = computed(() => {
  const a = data.value?.analysis || {}
  return [
    { label: 'Innovation', value: a.innovation_score ?? a.novelty_score ?? null, icon: 'lightbulb' },
    { label: 'Rigor', value: a.rigor_score ?? a.methodology_score ?? null, icon: 'science' },
    { label: 'Clarity', value: a.clarity_score ?? null, icon: 'visibility' },
    { label: 'Impact', value: a.impact_score ?? a.significance_score ?? null, icon: 'trending_up' },
  ].filter(s => s.value != null)
})

const authors = computed(() => {
  if (!data.value?.authors) return ''
  const raw = data.value.authors
  return Array.isArray(raw) ? raw.join(', ') : raw
})

const topics = computed(() => {
  if (!data.value?.topics) return []
  const raw = data.value.topics
  return Array.isArray(raw) ? raw : String(raw).split(',').map(s => s.trim()).filter(Boolean)
})

async function loadAnalysis() {
  if (!props.sessionId) return
  loading.value = true
  error.value = null
  try {
    data.value = await getSessionPaperAnalysis(props.sessionId)
    // 有关联论文且已分析时，记录 "read" 交互
    if (data.value?.paper_id && data.value.has_analysis) {
      recordInteraction(data.value.paper_id, 'read').catch(() => {})
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Failed to load analysis'
  } finally {
    loading.value = false
  }
}

watch(() => props.sessionId, loadAnalysis, { immediate: true })

// ── User Feedback ──────────────────────────────────────────────────
const userRating = ref(0)
const userNote = ref('')
const feedbackSaved = ref(false)

async function submitFeedback() {
  if (!data.value?.paper_id) return
  feedbackSaved.value = false
  try {
    if (userRating.value > 0) {
      await recordInteraction(data.value.paper_id, 'rate', String(userRating.value))
    }
    if (userNote.value.trim()) {
      await recordInteraction(data.value.paper_id, 'note', userNote.value.trim())
      userNote.value = ''
    }
    feedbackSaved.value = true
    setTimeout(() => { feedbackSaved.value = false }, 2000)
  } catch (e) {
    console.error('Failed to submit feedback', e)
  }
}

// ── Reading Time Tracking ──────────────────────────────────────────
const readStartTime = ref<number | null>(null)

watch(() => data.value?.paper_id, (paperId) => {
  if (paperId) {
    readStartTime.value = Date.now()
  }
})

onUnmounted(() => {
  // 记录阅读时长
  if (data.value?.paper_id && readStartTime.value) {
    const seconds = Math.round((Date.now() - readStartTime.value) / 1000)
    if (seconds > 10) {
      recordInteraction(data.value.paper_id, 'read', undefined).catch(() => {})
    }
  }
})
</script>

<template>
  <div class="analysis-panel">
    <!-- Loading -->
    <div v-if="loading" class="panel-state">
      <span class="material-symbols-outlined spin">progress_activity</span>
      <span class="text-muted">Loading analysis...</span>
    </div>

    <!-- Error -->
    <div v-else-if="error" class="panel-state">
      <span class="material-symbols-outlined text-red">error</span>
      <span class="text-muted">{{ error }}</span>
      <button class="btn-sm" @click="loadAnalysis">Retry</button>
    </div>

    <!-- No linked paper -->
    <div v-else-if="!data || !data.paper_id" class="panel-state">
      <span class="material-symbols-outlined text-muted">link_off</span>
      <p class="text-muted hint">This PDF is not linked to a paper in the system.</p>
      <p class="text-muted hint">Import a paper via the Papers tab to see agent analysis here.</p>
    </div>

    <!-- Not analyzed -->
    <div v-else-if="!data.has_analysis" class="panel-state">
      <span class="material-symbols-outlined text-muted">auto_awesome</span>
      <p class="text-muted hint">This paper has not been analyzed yet.</p>
      <a :href="`/papers/${data.paper_id}`" class="btn-link">
        <span class="material-symbols-outlined" style="font-size: 16px;">open_in_new</span>
        View in Papers &amp; Analyze
      </a>
    </div>

    <!-- Analysis content -->
    <template v-else>
      <!-- Header: Score + Recommendation -->
      <div class="analysis-header">
        <div class="header-top">
          <span class="score-big">{{ (data.score ?? 0).toFixed(1) }}</span>
          <span v-if="recLabel" class="rec-badge" :class="recClass">{{ recLabel }}</span>
        </div>
        <h3 class="paper-title-sm">{{ data.title }}</h3>
        <p v-if="authors" class="text-muted authors-line">{{ authors }}</p>
        <div v-if="topics.length" class="topics-row">
          <span v-for="t in topics" :key="t" class="topic-chip">{{ t }}</span>
        </div>
      </div>

      <!-- Score Breakdown -->
      <div v-if="scoreBreakdown.length" class="section-card">
        <div class="section-header" @click="toggle('scores')">
          <span class="material-symbols-outlined sec-icon">analytics</span>
          <span>Score Breakdown</span>
          <span class="material-symbols-outlined chevron" :class="{ open: expandedSections.scores }">expand_more</span>
        </div>
        <div v-if="expandedSections.scores" class="section-body">
          <div v-for="s in scoreBreakdown" :key="s.label" class="score-row">
            <span class="score-label">
              <span class="material-symbols-outlined" style="font-size: 14px;">{{ s.icon }}</span>
              {{ s.label }}
            </span>
            <div class="score-bar-track">
              <div class="score-bar-fill" :style="{ width: ((s.value ?? 0) / 10 * 100) + '%' }"></div>
            </div>
            <span class="score-val">{{ (s.value ?? 0).toFixed(1) }}</span>
          </div>
        </div>
      </div>

      <!-- Summary -->
      <div v-if="data.analysis?.summary || data.analysis?.executive_summary" class="section-card">
        <div class="section-header" @click="toggle('summary')">
          <span class="material-symbols-outlined sec-icon">summarize</span>
          <span>Summary</span>
          <span class="material-symbols-outlined chevron" :class="{ open: expandedSections.summary }">expand_more</span>
        </div>
        <div v-if="expandedSections.summary" class="section-body">
          <p class="analysis-text">{{ data.analysis.executive_summary || data.analysis.summary }}</p>
        </div>
      </div>

      <!-- Key Findings -->
      <div v-if="data.analysis?.key_findings" class="section-card">
        <div class="section-header" @click="toggle('contributions')">
          <span class="material-symbols-outlined sec-icon">emoji_objects</span>
          <span>Key Findings</span>
          <span class="material-symbols-outlined chevron" :class="{ open: expandedSections.contributions }">expand_more</span>
        </div>
        <div v-if="expandedSections.contributions" class="section-body">
          <p class="analysis-text">{{ data.analysis.key_findings }}</p>
        </div>
      </div>

      <!-- Methodology -->
      <div v-if="data.analysis?.methodology" class="section-card">
        <div class="section-header" @click="toggle('methodology')">
          <span class="material-symbols-outlined sec-icon">science</span>
          <span>Methodology</span>
          <span class="material-symbols-outlined chevron" :class="{ open: expandedSections.methodology }">expand_more</span>
        </div>
        <div v-if="expandedSections.methodology" class="section-body">
          <p class="analysis-text">{{ data.analysis.methodology }}</p>
        </div>
      </div>

      <!-- Strengths -->
      <div v-if="data.analysis?.strengths" class="section-card">
        <div class="section-header" @click="toggle('strengths')">
          <span class="material-symbols-outlined sec-icon text-green">thumb_up</span>
          <span>Strengths</span>
          <span class="material-symbols-outlined chevron" :class="{ open: expandedSections.strengths }">expand_more</span>
        </div>
        <div v-if="expandedSections.strengths" class="section-body">
          <p class="analysis-text">{{ data.analysis.strengths }}</p>
        </div>
      </div>

      <!-- Weaknesses -->
      <div v-if="data.analysis?.weaknesses" class="section-card">
        <div class="section-header" @click="toggle('weaknesses')">
          <span class="material-symbols-outlined sec-icon text-red">thumb_down</span>
          <span>Weaknesses</span>
          <span class="material-symbols-outlined chevron" :class="{ open: expandedSections.weaknesses }">expand_more</span>
        </div>
        <div v-if="expandedSections.weaknesses" class="section-body">
          <p class="analysis-text">{{ data.analysis.weaknesses }}</p>
        </div>
      </div>

      <!-- Collaboration Review -->
      <div v-if="data.analysis?.collaboration_review" class="section-card">
        <div class="section-header" @click="toggle('collaboration')">
          <span class="material-symbols-outlined sec-icon">groups</span>
          <span>Multi-Agent Discussion</span>
          <span class="material-symbols-outlined chevron" :class="{ open: expandedSections.collaboration }">expand_more</span>
        </div>
        <div v-if="expandedSections.collaboration" class="section-body">
          <p v-if="data.analysis.collaboration_review.consensus" class="analysis-text">
            <strong>Consensus:</strong> {{ data.analysis.collaboration_review.consensus }}
          </p>
          <div v-if="data.analysis.collaboration_review.messages?.length" class="collab-messages">
            <div
              v-for="(msg, i) in data.analysis.collaboration_review.messages.slice(0, 6)"
              :key="i"
              class="collab-msg"
            >
              <span class="collab-role">{{ msg.agent || msg.role }}</span>
              <span class="collab-content">{{ msg.content?.slice(0, 200) }}{{ (msg.content?.length ?? 0) > 200 ? '...' : '' }}</span>
            </div>
          </div>
        </div>
      </div>

      <!-- Academic Metrics -->
      <div class="section-card metrics-row">
        <div v-if="data.citation_count" class="metric-item">
          <span class="material-symbols-outlined">format_quote</span>
          <span>{{ data.citation_count }} citations</span>
        </div>
        <div v-if="data.has_code" class="metric-item text-green">
          <span class="material-symbols-outlined">code</span>
          <span>Code available</span>
        </div>
        <div v-if="data.source" class="metric-item">
          <span class="material-symbols-outlined">public</span>
          <span>{{ data.source }}</span>
        </div>
      </div>

      <!-- My Feedback -->
      <div class="section-card feedback-section">
        <div class="section-header" style="cursor: default;">
          <span class="material-symbols-outlined sec-icon">rate_review</span>
          <span>My Feedback</span>
        </div>
        <div class="section-body">
          <div class="rating-row">
            <button
              v-for="n in 5"
              :key="n"
              class="star-btn"
              :class="{ active: n <= userRating }"
              @click="userRating = n"
            >&#9733;</button>
          </div>
          <textarea
            v-model="userNote"
            class="note-input"
            placeholder="Add a reading note..."
            rows="3"
          ></textarea>
          <div class="feedback-actions">
            <button
              class="btn-sm"
              :disabled="userRating === 0 && !userNote.trim()"
              @click="submitFeedback"
            >Save Feedback</button>
            <span v-if="feedbackSaved" class="saved-indicator">
              <span class="material-symbols-outlined" style="font-size: 14px;">check</span>
              Saved
            </span>
          </div>
        </div>
      </div>

      <!-- Link to full analysis -->
      <a :href="`/papers/${data.paper_id}`" class="view-full-link">
        <span class="material-symbols-outlined" style="font-size: 16px;">open_in_new</span>
        View Full Analysis
      </a>
    </template>
  </div>
</template>

<style scoped>
.analysis-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  height: 100%;
  overflow-y: auto;
}

.panel-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 32px 16px;
  text-align: center;
}
.panel-state .material-symbols-outlined { font-size: 36px; }
.hint { font-size: 0.8rem; margin: 0; }

@keyframes spin { to { transform: rotate(360deg); } }
.spin { animation: spin 1s linear infinite; }

/* Header */
.analysis-header {
  padding: 10px 12px;
  background: var(--panel-bg, rgba(0, 0, 0, 0.2));
  border-radius: 6px;
  border: 1px solid var(--c-border, rgba(0, 242, 255, 0.08));
}
.header-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}
.score-big {
  font-family: var(--font-head, 'Rajdhani', sans-serif);
  font-size: 1.8rem;
  font-weight: 700;
  color: var(--c-primary, #00F2FF);
  line-height: 1;
}
.rec-badge {
  font-size: 0.65rem;
  font-weight: 700;
  letter-spacing: 0.06em;
  padding: 2px 8px;
  border-radius: 2px;
}
.rec-must-read { background: rgba(255, 62, 62, 0.18); color: #FF3E3E; }
.rec-recommended { background: rgba(0, 242, 255, 0.12); color: #00F2FF; }
.rec-optional { background: rgba(148, 163, 184, 0.12); color: #94A3B8; }
.rec-skip { background: rgba(100, 100, 100, 0.12); color: #666; }

.paper-title-sm {
  font-size: 0.85rem;
  font-weight: 600;
  line-height: 1.35;
  margin: 0;
  text-transform: none;
  letter-spacing: normal;
}
.authors-line {
  font-size: 0.75rem;
  margin: 4px 0 0;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.topics-row {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 6px;
}
.topic-chip {
  font-size: 0.65rem;
  padding: 1px 6px;
  border-radius: 2px;
  background: rgba(0, 242, 255, 0.06);
  color: var(--c-primary, #00F2FF);
  border: 1px solid rgba(0, 242, 255, 0.12);
}

/* Section cards */
.section-card {
  background: var(--panel-bg, rgba(0, 0, 0, 0.2));
  border-radius: 6px;
  border: 1px solid var(--c-border, rgba(0, 242, 255, 0.08));
  overflow: hidden;
}
.section-header {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 10px;
  cursor: pointer;
  font-size: 0.8rem;
  font-weight: 600;
  user-select: none;
  transition: background 0.15s;
}
.section-header:hover { background: rgba(0, 242, 255, 0.04); }
.sec-icon { font-size: 16px; color: var(--c-primary, #00F2FF); }
.chevron {
  margin-left: auto;
  font-size: 18px;
  transition: transform 0.2s;
  color: var(--c-text-muted, #94A3B8);
}
.chevron.open { transform: rotate(180deg); }

.section-body {
  padding: 0 10px 10px;
}
.analysis-text {
  font-size: 0.78rem;
  line-height: 1.6;
  color: var(--c-text-main, #fff);
  margin: 0;
  white-space: pre-wrap;
}

/* Score breakdown */
.score-row {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 6px;
}
.score-label {
  display: flex;
  align-items: center;
  gap: 3px;
  font-size: 0.72rem;
  width: 80px;
  color: var(--c-text-muted, #94A3B8);
  flex-shrink: 0;
}
.score-bar-track {
  flex: 1;
  height: 4px;
  background: rgba(255, 255, 255, 0.06);
  border-radius: 2px;
  overflow: hidden;
}
.score-bar-fill {
  height: 100%;
  background: var(--c-primary, #00F2FF);
  border-radius: 2px;
  transition: width 0.4s;
}
.score-val {
  font-family: var(--font-head, 'Rajdhani', sans-serif);
  font-weight: 700;
  font-size: 0.82rem;
  width: 28px;
  text-align: right;
}

/* Collaboration messages */
.collab-messages {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 8px;
}
.collab-msg {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 6px 8px;
  background: rgba(0, 0, 0, 0.15);
  border-radius: 4px;
  border-left: 2px solid var(--c-primary, #00F2FF);
}
.collab-role {
  font-size: 0.68rem;
  font-weight: 700;
  color: var(--c-primary, #00F2FF);
  text-transform: uppercase;
}
.collab-content {
  font-size: 0.75rem;
  line-height: 1.5;
  color: var(--c-text-main, #fff);
}

/* Metrics row */
.metrics-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 8px 10px;
}
.metric-item {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 0.72rem;
  color: var(--c-text-muted, #94A3B8);
}
.metric-item .material-symbols-outlined { font-size: 14px; }

/* Links */
.btn-link, .view-full-link {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 0.78rem;
  color: var(--c-primary, #00F2FF);
  text-decoration: none;
  padding: 6px 10px;
  border-radius: 4px;
  transition: background 0.15s;
}
.btn-link:hover, .view-full-link:hover {
  background: rgba(0, 242, 255, 0.06);
  text-decoration: underline;
}
.view-full-link {
  justify-content: center;
  margin-top: 4px;
}

.btn-sm {
  font-size: 0.75rem;
  padding: 4px 12px;
  border: 1px solid var(--c-primary, #00F2FF);
  background: transparent;
  color: var(--c-primary, #00F2FF);
  border-radius: 3px;
  cursor: pointer;
}
.btn-sm:hover { background: rgba(0, 242, 255, 0.08); }

/* Feedback section */
.rating-row {
  display: flex;
  gap: 2px;
  margin-bottom: 8px;
}
.star-btn {
  background: none;
  border: none;
  font-size: 1.2rem;
  color: rgba(148, 163, 184, 0.3);
  cursor: pointer;
  padding: 0 2px;
  transition: color 0.15s;
}
.star-btn:hover, .star-btn.active { color: #FFD700; }
.note-input {
  width: 100%;
  background: rgba(0, 0, 0, 0.3);
  border: 1px solid rgba(0, 242, 255, 0.12);
  color: var(--c-text-main, #fff);
  font-size: 0.78rem;
  padding: 6px 8px;
  border-radius: 4px;
  resize: vertical;
  font-family: var(--font-body, 'Inter', sans-serif);
  box-sizing: border-box;
}
.note-input:focus {
  outline: none;
  border-color: var(--c-primary, #00F2FF);
}
.feedback-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 6px;
}
.feedback-actions .btn-sm:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}
.saved-indicator {
  display: flex;
  align-items: center;
  gap: 3px;
  font-size: 0.72rem;
  color: #00FF9D;
}

/* Utility */
.text-muted { color: var(--c-text-muted, #94A3B8); }
.text-red { color: #FF3E3E; }
.text-green { color: #00FF9D; }
</style>
