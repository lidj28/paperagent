<script setup lang="ts">
import type {
  StructuredAnalysis,
  DimensionScore,
  AggregatedScore,
  Dimension,
} from '@/types/analysis'
import {
  DIMENSIONS,
  DIMENSION_LABELS,
  getDimensionScore,
  getAggregatedScore,
  getFinalScore,
  getRecommendationLevel,
} from '@/types/analysis'
import EvidenceChip from './EvidenceChip.vue'

const props = defineProps<{
  analysis: StructuredAnalysis
  paperId: string
}>()

const emit = defineEmits<{
  (e: 'navigate-page', page: number): void
}>()

// Track which dimension rows are expanded
const expanded = defineModel<Record<string, boolean>>('expanded', {
  default: () => ({}),
})

function toggle(dim: string) {
  expanded.value = { ...expanded.value, [dim]: !expanded.value[dim] }
}

function scoreColor(score: number): string {
  if (score >= 8) return 'var(--c-secondary, #00FF9D)'
  if (score >= 6) return 'var(--c-primary, #00F2FF)'
  if (score >= 4) return 'var(--c-warning, #FFA500)'
  return 'var(--c-alert, #FF3E3E)'
}

function barWidth(score: number): string {
  return `${(score / 10) * 100}%`
}

function getDimScore(dim: Dimension): DimensionScore | null {
  return props.analysis.technicalAnalysis?.scores?.[dim] ?? null
}

function getAgg(dim: Dimension): AggregatedScore | null {
  return getAggregatedScore(props.analysis, dim)
}

function adjText(agg: AggregatedScore): string {
  if (agg.critic_adjustment === 0) return ''
  const sign = agg.critic_adjustment > 0 ? '+' : ''
  return `${sign}${agg.critic_adjustment.toFixed(1)}`
}

const finalScore = getFinalScore(props.analysis)
const recLevel = getRecommendationLevel(props.analysis)
const criticAdj = props.analysis.evaluation?.score_breakdown?.critic_adjustment_total
</script>

<template>
  <div class="score-panel">
    <!-- Dimension rows (skip dimensions with no score) -->
    <template v-for="dim in DIMENSIONS" :key="dim">
    <div v-if="getDimensionScore(analysis, dim) != null" class="dim-row" :class="{ expanded: expanded[dim] }">
      <div class="dim-bar-row" @click="toggle(dim)">
        <span class="dim-label">{{ DIMENSION_LABELS[dim] }}</span>
        <span class="dim-score" :style="{ color: scoreColor(getDimensionScore(analysis, dim)!) }">
          {{ getDimensionScore(analysis, dim)!.toFixed(1) }}
        </span>
        <div class="bar-track">
          <div
            class="bar-fill"
            :style="{ width: barWidth(getDimensionScore(analysis, dim)!), background: scoreColor(getDimensionScore(analysis, dim)!) }"
          />
        </div>
        <span v-if="getAgg(dim) && getAgg(dim)!.critic_adjustment !== 0" class="adj-chip" :class="getAgg(dim)!.critic_adjustment > 0 ? 'adj-up' : 'adj-down'">
          {{ adjText(getAgg(dim)!) }}
        </span>
        <span class="expand-hint material-symbols-outlined">{{ expanded[dim] ? 'expand_less' : 'expand_more' }}</span>
      </div>

      <!-- Expanded detail -->
      <div v-if="expanded[dim]" class="dim-detail">
        <template v-if="getDimScore(dim)">
          <div class="detail-section">
            <span class="detail-label">Reasoning</span>
            <p>{{ getDimScore(dim)!.reasoning }}</p>
          </div>
          <div v-if="getDimScore(dim)!.evidence.length" class="detail-section">
            <span class="detail-label">Evidence</span>
            <ul>
              <li v-for="(ev, i) in getDimScore(dim)!.evidence" :key="i">
                <EvidenceChip :evidence="ev" :paper-id="paperId" @navigate-page="p => emit('navigate-page', p)" />
              </li>
            </ul>
          </div>
          <div class="detail-section detail-meta">
            <span>Confidence: {{ (getDimScore(dim)!.confidence * 100).toFixed(0) }}%</span>
            <span v-if="getAgg(dim)">
              Final: {{ getAgg(dim)!.final_score.toFixed(1) }}
              <template v-if="getAgg(dim)!.critic_adjustment !== 0">
                ({{ getAgg(dim)!.original_score.toFixed(1) }} {{ adjText(getAgg(dim)!) }})
              </template>
            </span>
          </div>
        </template>
        <p v-else class="text-muted">No detailed scoring data available for this dimension.</p>
      </div>
    </div>
    </template>

    <!-- Overall -->
    <div v-if="finalScore != null" class="overall-row">
      <span class="overall-label">OVERALL</span>
      <span class="overall-score" :style="{ color: scoreColor(finalScore) }">{{ finalScore.toFixed(1) }}</span>
      <span v-if="recLevel" class="rec-badge" :class="'rec-' + recLevel">{{ recLevel.replace('_', ' ') }}</span>
      <span v-if="criticAdj != null && criticAdj !== 0" class="adj-chip" :class="criticAdj > 0 ? 'adj-up' : 'adj-down'">
        Critic: {{ criticAdj > 0 ? '+' : '' }}{{ criticAdj.toFixed(1) }}
      </span>
    </div>
  </div>
</template>

<style scoped>
.score-panel {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

/* Dimension bar row */
.dim-bar-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  cursor: pointer;
  border-radius: 4px;
  transition: background 0.15s;
}
.dim-bar-row:hover { background: rgba(0, 242, 255, 0.03); }
.dim-label {
  width: 100px;
  font-size: 0.82rem;
  font-weight: 600;
  color: var(--c-text-main, #fff);
}
.dim-score {
  width: 32px;
  text-align: right;
  font-family: var(--font-head, monospace);
  font-weight: 700;
  font-size: 0.88rem;
}
.bar-track {
  flex: 1;
  height: 6px;
  background: rgba(148, 163, 184, 0.1);
  border-radius: 3px;
  overflow: hidden;
}
.bar-fill {
  height: 100%;
  border-radius: 3px;
  transition: width 0.4s ease;
}
.expand-hint {
  font-size: 18px;
  color: var(--c-text-muted, #94A3B8);
  transition: transform 0.2s;
}

/* Adjustment chips */
.adj-chip {
  font-size: 0.68rem;
  padding: 1px 6px;
  border-radius: 3px;
  font-weight: 600;
}
.adj-up { background: rgba(0, 255, 157, 0.1); color: var(--c-secondary, #00FF9D); }
.adj-down { background: rgba(255, 62, 62, 0.08); color: var(--c-alert, #FF3E3E); }

/* Expanded detail */
.dim-detail {
  padding: 8px 12px 12px 124px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.detail-section .detail-label {
  font-size: 0.7rem;
  text-transform: uppercase;
  color: var(--c-text-muted, #94A3B8);
  letter-spacing: 0.04em;
  display: block;
  margin-bottom: 3px;
}
.detail-section p {
  margin: 0;
  font-size: 0.82rem;
  line-height: 1.6;
  color: var(--c-text-main, #fff);
}
.detail-section ul {
  margin: 0;
  padding-left: 16px;
  font-size: 0.8rem;
  line-height: 1.5;
  color: var(--c-text-main, #fff);
}
.detail-meta {
  display: flex;
  gap: 16px;
  font-size: 0.72rem;
  color: var(--c-text-muted, #94A3B8);
}

/* Overall row */
.overall-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 12px 6px;
  border-top: 1px solid var(--c-border, rgba(0, 242, 255, 0.08));
  margin-top: 6px;
}
.overall-label {
  width: 100px;
  font-size: 0.78rem;
  font-weight: 700;
  letter-spacing: 0.1em;
  color: var(--c-text-muted, #94A3B8);
}
.overall-score {
  font-family: var(--font-head, monospace);
  font-size: 1.2rem;
  font-weight: 700;
}
.rec-badge {
  font-size: 0.68rem;
  padding: 2px 8px;
  border-radius: 3px;
  font-weight: 600;
  text-transform: uppercase;
}
.rec-must_read { background: rgba(0, 255, 157, 0.12); color: var(--c-secondary, #00FF9D); }
.rec-recommended { background: rgba(0, 242, 255, 0.1); color: var(--c-primary, #00F2FF); }
.rec-optional { background: rgba(148, 163, 184, 0.1); color: var(--c-text-muted, #94A3B8); }
.rec-skip { background: rgba(255, 62, 62, 0.08); color: var(--c-alert, #FF3E3E); }
</style>
