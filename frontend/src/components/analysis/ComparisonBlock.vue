<script setup lang="ts">
defineProps<{
  comparedTo: Array<Record<string, any>>
  similarPapers: Array<Record<string, any>>
}>()
</script>

<template>
  <div class="comparison-block">
    <!-- Cross-paper comparisons from analysis -->
    <div v-if="comparedTo.length" class="cmp-section">
      <h5>Analyst Comparisons</h5>
      <div v-for="(cmp, i) in comparedTo" :key="i" class="cmp-card">
        <div class="cmp-title">{{ cmp.paper_title || cmp.title || cmp.paper_id || `Paper ${i + 1}` }}</div>
        <p v-if="cmp.comparison || cmp.description">{{ cmp.comparison || cmp.description }}</p>
        <div v-if="cmp.advantages" class="cmp-field">
          <span class="cmp-label">Advantages:</span>
          {{ Array.isArray(cmp.advantages) ? cmp.advantages.join(', ') : cmp.advantages }}
        </div>
        <div v-if="cmp.disadvantages" class="cmp-field">
          <span class="cmp-label">Disadvantages:</span>
          {{ Array.isArray(cmp.disadvantages) ? cmp.disadvantages.join(', ') : cmp.disadvantages }}
        </div>
      </div>
    </div>

    <!-- Similar papers from SPECTER2 -->
    <div v-if="similarPapers.length" class="cmp-section">
      <h5>Similar Papers (SPECTER2)</h5>
      <div v-for="(p, i) in similarPapers" :key="i" class="similar-card">
        <span class="similar-score">{{ ((p.similarity ?? p.score ?? 0) * 100).toFixed(0) }}%</span>
        <div class="similar-info">
          <span class="similar-title">{{ p.title }}</span>
          <span v-if="p.score != null" class="similar-rating">Score: {{ p.score.toFixed(1) }}</span>
        </div>
      </div>
    </div>

    <p v-if="!comparedTo.length && !similarPapers.length" class="text-muted">No comparison data available.</p>
  </div>
</template>

<style scoped>
.comparison-block { display: flex; flex-direction: column; gap: 14px; }
.cmp-section h5 {
  font-size: 0.72rem; text-transform: uppercase;
  color: var(--c-text-muted, #94A3B8); margin: 0 0 8px;
  letter-spacing: 0.04em;
}

.cmp-card {
  padding: 10px 14px;
  border-left: 2px solid var(--c-primary, #00F2FF);
  margin-bottom: 6px;
  background: rgba(0, 242, 255, 0.02);
  border-radius: 0 4px 4px 0;
}
.cmp-title {
  font-size: 0.84rem;
  font-weight: 600;
  color: var(--c-text-main, #fff);
  margin-bottom: 4px;
}
.cmp-card p {
  margin: 0;
  font-size: 0.82rem;
  line-height: 1.5;
  color: var(--c-text-main, #fff);
}
.cmp-field {
  font-size: 0.78rem;
  color: var(--c-text-muted, #94A3B8);
  margin-top: 4px;
}
.cmp-label { font-weight: 600; }

.similar-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px solid rgba(148, 163, 184, 0.06);
}
.similar-score {
  font-family: var(--font-head, monospace);
  font-size: 0.82rem;
  font-weight: 700;
  color: var(--c-primary, #00F2FF);
  min-width: 40px;
}
.similar-info { display: flex; flex-direction: column; gap: 2px; }
.similar-title { font-size: 0.82rem; color: var(--c-text-main, #fff); }
.similar-rating { font-size: 0.72rem; color: var(--c-text-muted, #94A3B8); }

.text-muted { font-size: 0.82rem; color: var(--c-text-muted, #94A3B8); }
</style>
