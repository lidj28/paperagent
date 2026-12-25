<script setup lang="ts">
import { computed } from 'vue'
import type { Paper, ReadingStatus } from '@/api/paperFeed'

const props = defineProps<{
  paper: Paper
  selected?: boolean
}>()

const emit = defineEmits<{
  select: [paperId: string]
  analyze: [paperId: string]
  favorite: [paperId: string]
  dismiss: [paperId: string]
  open: [paperId: string]
  importPdf: [paperId: string]
  setStatus: [paperId: string, status: ReadingStatus]
}>()

// ---------- computed ----------

const authors = computed(() => {
  const raw = props.paper.authors
  const list = Array.isArray(raw) ? raw : (raw || '').split(',').map(s => s.trim()).filter(Boolean)
  if (list.length <= 3) return list.join(', ')
  return `${list.slice(0, 3).join(', ')} +${list.length - 3}`
})

const topics = computed(() => {
  const raw = props.paper.topics
  if (!raw) return []
  const list = Array.isArray(raw) ? raw : raw.split(',').map(s => s.trim()).filter(Boolean)
  return list.slice(0, 4)
})

const year = computed(() => {
  if (!props.paper.published_date) return ''
  return props.paper.published_date.slice(0, 4)
})

const recommendation = computed(() => props.paper.recommendation || '')
const recClass = computed(() => {
  switch (recommendation.value) {
    case 'must_read': return 'rec-must-read'
    case 'recommended': return 'rec-recommended'
    case 'optional': return 'rec-optional'
    case 'skip': return 'rec-skip'
    default: return ''
  }
})
const recLabel = computed(() => {
  switch (recommendation.value) {
    case 'must_read': return 'MUST READ'
    case 'recommended': return 'RECOMMENDED'
    case 'optional': return 'OPTIONAL'
    case 'skip': return 'SKIP'
    default: return ''
  }
})

const scoreColor = computed(() => {
  const s = props.paper.score
  if (s >= 8) return 'var(--c-alert, #FF3E3E)'
  if (s >= 6.5) return 'var(--c-primary, #00F2FF)'
  if (s >= 5) return 'var(--c-text-muted, #94A3B8)'
  return 'var(--c-text-muted, #555)'
})

const scorePercent = computed(() => Math.min(100, Math.max(0, (props.paper.score / 10) * 100)))

const dimScores = computed(() => {
  const ds = props.paper.dimension_scores
  if (!ds || typeof ds !== 'object') return null
  const dims = [
    { key: 'innovation', label: 'Inn', color: '#00F2FF' },
    { key: 'rigor', label: 'Rig', color: '#00FF9D' },
    { key: 'clarity', label: 'Cla', color: '#A78BFA' },
    { key: 'impact', label: 'Imp', color: '#FFA500' },
    { key: 'practicality', label: 'Pra', color: '#FF6B9D' },
  ]
  const entries = dims
    .filter(d => ds[d.key] != null)
    .map(d => ({ ...d, score: ds[d.key] as number }))
  return entries.length >= 3 ? entries : null  // show only if enough data
})

const sourceIcon = computed(() => {
  const s = (props.paper.source || '').toLowerCase()
  if (s.includes('arxiv')) return 'science'
  if (s.includes('semantic') || s.includes('s2')) return 'neurology'
  if (s.includes('pwc') || s.includes('paperswith')) return 'code'
  if (s.includes('openreview')) return 'rate_review'
  return 'article'
})

const truncatedAbstract = computed(() => {
  const a = props.paper.abstract || ''
  return a.length > 220 ? a.slice(0, 220) + '...' : a
})

const analysisStatus = computed(() => {
  if (props.paper.is_analyzed) return 'completed'
  return 'pending'
})

const readingStatus = computed(() => props.paper.reading_status || 'unread')

const statusInfo = computed(() => {
  switch (readingStatus.value) {
    case 'favorite': return { icon: 'favorite', label: 'Favorite', cls: 'status-favorite' }
    case 'read': return { icon: 'check_circle', label: 'Read', cls: 'status-read' }
    case 'reading': return { icon: 'auto_stories', label: 'Reading', cls: 'status-reading' }
    case 'read-later': return { icon: 'bookmark', label: 'Later', cls: 'status-later' }
    default: return null
  }
})

function cycleStatus() {
  const order: ReadingStatus[] = ['unread', 'read-later', 'reading', 'read', 'favorite']
  const idx = order.indexOf(readingStatus.value as ReadingStatus)
  const next = order[(idx + 1) % order.length]
  emit('setStatus', props.paper.id, next)
}
</script>

<template>
  <div
    class="paper-card-enhanced"
    :class="{ selected, 'is-analyzed': paper.is_analyzed }"
    @click="emit('open', paper.id)"
  >
    <!-- Top row: select checkbox + source + score -->
    <div class="card-top">
      <label class="select-check" @click.stop>
        <input
          type="checkbox"
          :checked="selected"
          @change="emit('select', paper.id)"
        />
        <span class="checkmark"></span>
      </label>

      <span class="source-badge">
        <span class="material-symbols-outlined">{{ sourceIcon }}</span>
        {{ paper.source }}
      </span>

      <span v-if="recLabel" class="rec-badge" :class="recClass">{{ recLabel }}</span>

      <span v-if="statusInfo" class="status-badge" :class="statusInfo.cls">
        <span class="material-symbols-outlined">{{ statusInfo.icon }}</span>
        {{ statusInfo.label }}
      </span>

      <span class="score-pill" :style="{ borderColor: scoreColor, color: scoreColor }">
        {{ paper.score > 0 ? paper.score.toFixed(1) : '—' }}
      </span>
    </div>

    <!-- Title -->
    <h3 class="card-title">{{ paper.title }}</h3>

    <!-- Authors + year -->
    <p class="card-meta">
      {{ authors }}
      <span v-if="year" class="meta-year">{{ year }}</span>
    </p>

    <!-- Abstract -->
    <p class="card-abstract">{{ truncatedAbstract }}</p>

    <!-- Topics -->
    <div v-if="topics.length" class="card-topics">
      <span v-for="t in topics" :key="t" class="topic-tag">{{ t }}</span>
    </div>

    <!-- Metrics row -->
    <div class="card-metrics">
      <span v-if="paper.citation_count > 0" class="metric" title="Citations">
        <span class="material-symbols-outlined">format_quote</span>
        {{ paper.citation_count }}
      </span>
      <span v-if="paper.has_code" class="metric metric-code" title="Has code">
        <span class="material-symbols-outlined">code</span>
        Code
      </span>
      <span class="metric" :class="{ 'text-green': analysisStatus === 'completed' }" :title="analysisStatus">
        <span class="material-symbols-outlined">{{ analysisStatus === 'completed' ? 'check_circle' : 'pending' }}</span>
        {{ analysisStatus === 'completed' ? 'Analyzed' : 'Pending' }}
      </span>
    </div>

    <!-- Dimension scores or simple score bar -->
    <div v-if="dimScores" class="dim-bars">
      <div v-for="d in dimScores" :key="d.key" class="dim-mini" :title="`${d.label}: ${d.score.toFixed(1)}`">
        <span class="dim-mini-label">{{ d.label }}</span>
        <div class="dim-mini-track">
          <div class="dim-mini-fill" :style="{ width: (d.score / 10 * 100) + '%', background: d.color }"></div>
        </div>
        <span class="dim-mini-val" :style="{ color: d.color }">{{ d.score.toFixed(1) }}</span>
      </div>
    </div>
    <div v-else-if="paper.score > 0" class="score-bar-wrap">
      <div class="score-bar" :style="{ width: scorePercent + '%', background: scoreColor }"></div>
    </div>

    <!-- Actions -->
    <div class="card-actions" @click.stop>
      <button class="btn-icon" :class="{ 'is-fav': readingStatus === 'favorite' }" title="Cycle reading status" @click="cycleStatus">
        <span class="material-symbols-outlined">{{ readingStatus === 'favorite' ? 'favorite' : readingStatus === 'read-later' ? 'bookmark' : readingStatus === 'read' ? 'check_circle' : readingStatus === 'reading' ? 'auto_stories' : 'radio_button_unchecked' }}</span>
      </button>
      <button class="btn-icon" title="Dismiss" @click="emit('dismiss', paper.id)">
        <span class="material-symbols-outlined">block</span>
      </button>
      <button
        v-if="!paper.is_analyzed"
        class="btn-cyber btn-sm"
        @click="emit('analyze', paper.id)"
      >
        <span class="material-symbols-outlined">auto_awesome</span>
        ANALYZE
      </button>
      <button
        v-else
        class="btn-cyber btn-sm btn-secondary"
        @click="emit('open', paper.id)"
      >
        <span class="material-symbols-outlined">visibility</span>
        READ
      </button>
      <button
        v-if="paper.pdf_url || paper.pdf_downloaded"
        class="btn-icon"
        title="Import to PDF Reader"
        @click="emit('importPdf', paper.id)"
      >
        <span class="material-symbols-outlined">picture_as_pdf</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.paper-card-enhanced {
  background: var(--bg-panel, rgba(20, 26, 35, 0.7));
  border: 1px solid rgba(0, 242, 255, 0.08);
  border-radius: 4px;
  padding: 18px;
  cursor: pointer;
  transition: border-color 0.2s, transform 0.15s, background 0.2s;
  display: flex;
  flex-direction: column;
  gap: 10px;
  clip-path: polygon(12px 0, 100% 0, 100% calc(100% - 12px), calc(100% - 12px) 100%, 0 100%, 0 12px);
}
.paper-card-enhanced:hover {
  border-color: var(--c-primary, #00F2FF);
  transform: translateY(-2px);
}
.paper-card-enhanced.selected {
  border-color: var(--c-primary, #00F2FF);
  background: rgba(0, 242, 255, 0.04);
}

/* Top row */
.card-top {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.select-check {
  display: flex;
  align-items: center;
  cursor: pointer;
}
.select-check input {
  accent-color: var(--c-primary, #00F2FF);
  width: 16px;
  height: 16px;
}
.source-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 0.72rem;
  text-transform: uppercase;
  color: var(--c-text-muted, #94A3B8);
  letter-spacing: 0.04em;
}
.source-badge .material-symbols-outlined {
  font-size: 16px;
}
.score-pill {
  margin-left: auto;
  font-family: var(--font-head, 'Rajdhani', sans-serif);
  font-weight: 700;
  font-size: 1.15rem;
  border: 1px solid;
  border-radius: 4px;
  padding: 1px 8px;
  line-height: 1.3;
}

/* Recommendation badge */
.rec-badge {
  font-size: 0.65rem;
  font-weight: 700;
  letter-spacing: 0.06em;
  padding: 2px 8px;
  border-radius: 2px;
  text-transform: uppercase;
}
.rec-must-read { background: rgba(255, 62, 62, 0.18); color: #FF3E3E; border: 1px solid rgba(255, 62, 62, 0.3); }
.rec-recommended { background: rgba(0, 242, 255, 0.12); color: #00F2FF; border: 1px solid rgba(0, 242, 255, 0.3); }
.rec-optional { background: rgba(148, 163, 184, 0.12); color: #94A3B8; border: 1px solid rgba(148, 163, 184, 0.2); }
.rec-skip { background: rgba(100, 100, 100, 0.12); color: #666; border: 1px solid rgba(100, 100, 100, 0.2); }

/* Reading status badge */
.status-badge {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 0.62rem;
  font-weight: 600;
  padding: 2px 6px;
  border-radius: 2px;
  text-transform: uppercase;
  letter-spacing: 0.03em;
}
.status-badge .material-symbols-outlined { font-size: 12px; }
.status-favorite { background: rgba(255, 62, 96, 0.15); color: #FF3E60; }
.status-read { background: rgba(0, 255, 157, 0.12); color: #00FF9D; }
.status-reading { background: rgba(0, 242, 255, 0.12); color: #00F2FF; }
.status-later { background: rgba(255, 193, 7, 0.15); color: #FFC107; }

/* Title */
.card-title {
  font-family: var(--font-serif, 'Merriweather', serif);
  font-size: 0.98rem;
  font-weight: 700;
  line-height: 1.4;
  color: var(--c-text-main, #fff);
  text-transform: none;
  letter-spacing: normal;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

/* Meta */
.card-meta {
  font-size: 0.78rem;
  color: var(--c-text-muted, #94A3B8);
  margin: 0;
}
.meta-year {
  margin-left: 6px;
  opacity: 0.7;
}

/* Abstract */
.card-abstract {
  font-size: 0.8rem;
  line-height: 1.5;
  color: var(--c-text-muted, #94A3B8);
  margin: 0;
}

/* Topics */
.card-topics {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}
.topic-tag {
  font-size: 0.68rem;
  padding: 2px 8px;
  border-radius: 2px;
  background: rgba(0, 242, 255, 0.06);
  color: var(--c-primary, #00F2FF);
  border: 1px solid rgba(0, 242, 255, 0.15);
}

/* Metrics */
.card-metrics {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.metric {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 0.72rem;
  color: var(--c-text-muted, #94A3B8);
}
.metric .material-symbols-outlined { font-size: 15px; }
.metric-code { color: var(--c-secondary, #00FF9D); }

/* Score bar */
.score-bar-wrap {
  height: 3px;
  background: rgba(255, 255, 255, 0.06);
  border-radius: 2px;
  overflow: hidden;
}
.score-bar {
  height: 100%;
  border-radius: 2px;
  transition: width 0.4s;
}

/* Dimension mini-bars */
.dim-bars {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.dim-mini {
  display: flex;
  align-items: center;
  gap: 5px;
}
.dim-mini-label {
  width: 24px;
  font-size: 0.58rem;
  font-weight: 600;
  color: var(--c-text-muted, #94A3B8);
  text-transform: uppercase;
  letter-spacing: 0.02em;
}
.dim-mini-track {
  flex: 1;
  height: 3px;
  background: rgba(255, 255, 255, 0.06);
  border-radius: 1.5px;
  overflow: hidden;
}
.dim-mini-fill {
  height: 100%;
  border-radius: 1.5px;
  transition: width 0.4s ease;
}
.dim-mini-val {
  width: 24px;
  font-size: 0.6rem;
  font-weight: 700;
  text-align: right;
  font-family: var(--font-mono, monospace);
}

/* Actions */
.card-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: auto;
  padding-top: 4px;
}
.btn-icon {
  background: none;
  border: 1px solid transparent;
  color: var(--c-text-muted, #94A3B8);
  cursor: pointer;
  padding: 4px;
  border-radius: 4px;
  display: flex;
  align-items: center;
  transition: color 0.15s, border-color 0.15s;
}
.btn-icon .material-symbols-outlined { font-size: 18px; }
.btn-icon:hover {
  color: var(--c-primary, #00F2FF);
  border-color: rgba(0, 242, 255, 0.2);
}
.btn-icon.is-fav {
  color: #FF3E60;
}
.card-actions .btn-cyber { margin-left: auto; }
</style>
