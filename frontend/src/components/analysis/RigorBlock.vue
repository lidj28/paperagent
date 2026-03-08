<script setup lang="ts">
import type { RigorAnalysis } from '@/types/analysis'

defineProps<{
  rigor: RigorAnalysis
}>()

function checkIcon(val: boolean): string {
  return val ? 'check_circle' : 'cancel'
}
function checkClass(val: boolean): string {
  return val ? 'check-pass' : 'check-fail'
}
</script>

<template>
  <div class="rigor-block">
    <div class="rigor-checks">
      <div class="check-item" :class="checkClass(rigor.baseline_fairness)">
        <span class="material-symbols-outlined">{{ checkIcon(rigor.baseline_fairness) }}</span>
        <span>Baseline Fairness</span>
      </div>
      <div class="check-item" :class="checkClass(rigor.ablation_completeness)">
        <span class="material-symbols-outlined">{{ checkIcon(rigor.ablation_completeness) }}</span>
        <span>Ablation Completeness</span>
      </div>
      <div class="check-item" :class="checkClass(rigor.statistical_validity)">
        <span class="material-symbols-outlined">{{ checkIcon(rigor.statistical_validity) }}</span>
        <span>Statistical Validity</span>
      </div>
    </div>

    <div class="rigor-section">
      <h5>Experimental Design</h5>
      <p>{{ rigor.experimental_design_quality }}</p>
    </div>

    <div class="rigor-section">
      <h5>Reproducibility</h5>
      <p>{{ rigor.reproducibility_assessment }}</p>
    </div>

    <div v-if="rigor.issues.length" class="rigor-section">
      <h5>Issues ({{ rigor.issues.length }})</h5>
      <ul>
        <li v-for="(issue, i) in rigor.issues" :key="i">{{ issue }}</li>
      </ul>
    </div>
  </div>
</template>

<style scoped>
.rigor-block { display: flex; flex-direction: column; gap: 12px; }
.rigor-checks {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}
.check-item {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border-radius: 4px;
  font-size: 0.8rem;
  font-weight: 600;
}
.check-item .material-symbols-outlined { font-size: 18px; }
.check-pass {
  background: rgba(0, 255, 157, 0.06);
  color: var(--c-secondary, #00FF9D);
}
.check-fail {
  background: rgba(255, 62, 62, 0.06);
  color: var(--c-alert, #FF3E3E);
}
.rigor-section h5 {
  font-size: 0.72rem;
  text-transform: uppercase;
  color: var(--c-text-muted, #94A3B8);
  margin: 0 0 4px;
  letter-spacing: 0.04em;
}
.rigor-section p {
  margin: 0;
  font-size: 0.84rem;
  line-height: 1.6;
  color: var(--c-text-main, #fff);
}
.rigor-section ul {
  margin: 0;
  padding-left: 16px;
  font-size: 0.82rem;
  line-height: 1.5;
  color: var(--c-text-main, #fff);
}
</style>
