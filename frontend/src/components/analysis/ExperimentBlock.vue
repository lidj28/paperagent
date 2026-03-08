<script setup lang="ts">
import type { ExtractedExperiment } from '@/types/analysis'

defineProps<{
  experiments: ExtractedExperiment
}>()
</script>

<template>
  <div class="experiment-block">
    <div v-if="experiments.datasets.length" class="exp-section">
      <h5>Datasets</h5>
      <div class="chip-list">
        <span v-for="(d, i) in experiments.datasets" :key="i" class="exp-chip">{{ d }}</span>
      </div>
    </div>

    <div v-if="experiments.baselines.length" class="exp-section">
      <h5>Baselines</h5>
      <div class="chip-list">
        <span v-for="(b, i) in experiments.baselines" :key="i" class="exp-chip">{{ b }}</span>
      </div>
    </div>

    <div v-if="experiments.metrics.length" class="exp-section">
      <h5>Metrics</h5>
      <div class="chip-list">
        <span v-for="(m, i) in experiments.metrics" :key="i" class="exp-chip chip-metric">{{ m }}</span>
      </div>
    </div>

    <div v-if="Object.keys(experiments.main_results).length" class="exp-section">
      <h5>Main Results</h5>
      <div class="results-grid">
        <template v-for="(val, key) in experiments.main_results" :key="key">
          <span class="result-key">{{ key }}</span>
          <span class="result-val">{{ typeof val === 'object' ? JSON.stringify(val) : val }}</span>
        </template>
      </div>
    </div>

    <div v-if="experiments.ablation_studies.length" class="exp-section">
      <h5>Ablation Studies</h5>
      <ul>
        <li v-for="(a, i) in experiments.ablation_studies" :key="i">{{ a }}</li>
      </ul>
    </div>
  </div>
</template>

<style scoped>
.experiment-block { display: flex; flex-direction: column; gap: 14px; }
.exp-section h5 {
  font-size: 0.72rem; text-transform: uppercase;
  color: var(--c-text-muted, #94A3B8); margin: 0 0 6px;
  letter-spacing: 0.04em;
}

.chip-list { display: flex; flex-wrap: wrap; gap: 6px; }
.exp-chip {
  font-size: 0.76rem;
  padding: 3px 10px;
  border-radius: 3px;
  background: rgba(0, 242, 255, 0.06);
  color: var(--c-text-main, #fff);
  border: 1px solid rgba(0, 242, 255, 0.1);
}
.chip-metric {
  background: rgba(0, 255, 157, 0.06);
  border-color: rgba(0, 255, 157, 0.1);
}

.results-grid {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 4px 16px;
  font-size: 0.82rem;
}
.result-key { font-weight: 600; color: var(--c-text-muted, #94A3B8); }
.result-val { color: var(--c-text-main, #fff); }

.exp-section ul {
  margin: 0;
  padding-left: 16px;
  font-size: 0.82rem;
  line-height: 1.5;
  color: var(--c-text-main, #fff);
}
</style>
