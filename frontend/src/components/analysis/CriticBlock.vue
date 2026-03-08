<script setup lang="ts">
import type { CriticReportContract, IssueSeverity } from '@/types/analysis'

defineProps<{
  critic: CriticReportContract
}>()

const sevColors: Record<IssueSeverity, { bg: string; text: string }> = {
  critical: { bg: 'rgba(255, 62, 62, 0.08)', text: 'var(--c-alert, #FF3E3E)' },
  major: { bg: 'rgba(255, 165, 0, 0.08)', text: 'var(--c-warning, #FFA500)' },
  minor: { bg: 'rgba(148, 163, 184, 0.08)', text: 'var(--c-text-muted, #94A3B8)' },
}

const statusIcons: Record<string, string> = {
  verified: 'verified',
  partially: 'help',
  unverified: 'pending',
  contradicted: 'dangerous',
}
const statusColors: Record<string, string> = {
  verified: 'var(--c-secondary, #00FF9D)',
  partially: 'var(--c-warning, #FFA500)',
  unverified: 'var(--c-text-muted, #94A3B8)',
  contradicted: 'var(--c-alert, #FF3E3E)',
}
</script>

<template>
  <div class="critic-block">
    <!-- Quality badge -->
    <div class="quality-bar">
      <span class="quality-label">Analysis Quality:</span>
      <span class="quality-badge" :class="'q-' + critic.analysis_quality">{{ critic.analysis_quality }}</span>
      <span v-if="critic.reproducibility_score != null" class="repro-chip">
        Reproducibility: {{ (critic.reproducibility_score * 100).toFixed(0) }}%
      </span>
    </div>

    <!-- Issues -->
    <div v-if="critic.issues.length" class="critic-section">
      <h5>Issues ({{ critic.issues.length }})</h5>
      <div v-for="(issue, i) in critic.issues" :key="i" class="issue-card" :style="{ background: sevColors[issue.severity].bg, borderLeftColor: sevColors[issue.severity].text }">
        <div class="issue-header">
          <span class="severity-tag" :style="{ color: sevColors[issue.severity].text }">{{ issue.severity }}</span>
          <span class="issue-dim">{{ issue.dimension }}</span>
        </div>
        <p class="issue-desc">{{ issue.description }}</p>
        <p v-if="issue.suggestion" class="issue-suggestion">
          <span class="material-symbols-outlined" style="font-size: 14px;">lightbulb</span>
          {{ issue.suggestion }}
        </p>
      </div>
    </div>

    <!-- Claim verifications -->
    <div v-if="critic.claim_verifications.length" class="critic-section">
      <h5>Claim Verifications ({{ critic.claim_verifications.length }})</h5>
      <div v-for="(cv, i) in critic.claim_verifications" :key="i" class="claim-row">
        <span class="material-symbols-outlined" :style="{ color: statusColors[cv.status], fontSize: '18px' }">{{ statusIcons[cv.status] || 'help' }}</span>
        <div class="claim-content">
          <span class="claim-text">{{ cv.claim }}</span>
          <span class="claim-status" :style="{ color: statusColors[cv.status] }">{{ cv.status }}</span>
          <p v-if="cv.verification_notes" class="claim-notes">{{ cv.verification_notes }}</p>
        </div>
      </div>
    </div>

    <!-- Score adjustments -->
    <div v-if="critic.score_adjustments.length" class="critic-section">
      <h5>Score Adjustments</h5>
      <div v-for="(adj, i) in critic.score_adjustments" :key="i" class="adj-row">
        <span class="adj-dim">{{ adj.dimension }}</span>
        <span class="adj-orig">{{ adj.original_score.toFixed(1) }}</span>
        <span class="material-symbols-outlined" style="font-size: 16px; color: var(--c-text-muted);">arrow_forward</span>
        <span class="adj-new" :class="adj.suggested_score > adj.original_score ? 'text-green' : 'text-red'">{{ adj.suggested_score.toFixed(1) }}</span>
        <span class="adj-reason">{{ adj.adjustment_reason }}</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.critic-block { display: flex; flex-direction: column; gap: 14px; }

.quality-bar { display: flex; align-items: center; gap: 10px; }
.quality-label { font-size: 0.75rem; color: var(--c-text-muted, #94A3B8); }
.quality-badge {
  font-size: 0.7rem; padding: 2px 8px; border-radius: 3px;
  font-weight: 700; text-transform: uppercase;
}
.q-excellent { background: rgba(0, 255, 157, 0.12); color: var(--c-secondary, #00FF9D); }
.q-good { background: rgba(0, 242, 255, 0.1); color: var(--c-primary, #00F2FF); }
.q-acceptable { background: rgba(148, 163, 184, 0.1); color: var(--c-text-muted, #94A3B8); }
.q-poor { background: rgba(255, 62, 62, 0.08); color: var(--c-alert, #FF3E3E); }
.repro-chip {
  margin-left: auto;
  font-size: 0.72rem;
  padding: 2px 8px;
  border-radius: 3px;
  background: rgba(0, 242, 255, 0.06);
  color: var(--c-text-muted, #94A3B8);
}

.critic-section h5 {
  font-size: 0.72rem; text-transform: uppercase;
  color: var(--c-text-muted, #94A3B8); margin: 0 0 8px;
  letter-spacing: 0.04em;
}

/* Issue cards */
.issue-card {
  padding: 10px 14px;
  border-left: 3px solid;
  border-radius: 0 4px 4px 0;
  margin-bottom: 6px;
}
.issue-header { display: flex; align-items: center; gap: 8px; margin-bottom: 4px; }
.severity-tag {
  font-size: 0.68rem; font-weight: 700;
  text-transform: uppercase; letter-spacing: 0.05em;
}
.issue-dim { font-size: 0.72rem; color: var(--c-text-muted, #94A3B8); }
.issue-desc { margin: 0; font-size: 0.82rem; line-height: 1.5; color: var(--c-text-main, #fff); }
.issue-suggestion {
  margin: 6px 0 0;
  font-size: 0.78rem;
  color: var(--c-text-muted, #94A3B8);
  display: flex; align-items: center; gap: 4px;
}

/* Claim verifications */
.claim-row {
  display: flex; align-items: flex-start; gap: 8px;
  padding: 6px 0; border-bottom: 1px solid rgba(148, 163, 184, 0.06);
}
.claim-content { flex: 1; }
.claim-text { font-size: 0.82rem; color: var(--c-text-main, #fff); }
.claim-status {
  font-size: 0.68rem; font-weight: 600; text-transform: uppercase;
  margin-left: 6px;
}
.claim-notes {
  margin: 2px 0 0; font-size: 0.78rem;
  color: var(--c-text-muted, #94A3B8); line-height: 1.4;
}

/* Score adjustments */
.adj-row {
  display: flex; align-items: center; gap: 8px;
  padding: 4px 0; font-size: 0.82rem;
}
.adj-dim { font-weight: 600; width: 90px; color: var(--c-text-main, #fff); }
.adj-orig { color: var(--c-text-muted, #94A3B8); }
.adj-new { font-weight: 700; }
.text-green { color: var(--c-secondary, #00FF9D); }
.text-red { color: var(--c-alert, #FF3E3E); }
.adj-reason { font-size: 0.76rem; color: var(--c-text-muted, #94A3B8); flex: 1; }
</style>
