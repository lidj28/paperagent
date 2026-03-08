<script setup lang="ts">
import type { InnovationAnalysis, InnovationType } from '@/types/analysis'

defineProps<{
  innovation: InnovationAnalysis
}>()

const typeBadge: Record<InnovationType, { label: string; cls: string }> = {
  paradigm_shift: { label: 'Paradigm Shift', cls: 'badge-paradigm' },
  major_improvement: { label: 'Major Improvement', cls: 'badge-major' },
  incremental: { label: 'Incremental', cls: 'badge-incremental' },
  combination: { label: 'Combination', cls: 'badge-combination' },
  application: { label: 'Application', cls: 'badge-application' },
}
</script>

<template>
  <div class="innovation-block">
    <div class="inno-header">
      <span class="inno-type-badge" :class="typeBadge[innovation.innovation_type]?.cls">
        {{ typeBadge[innovation.innovation_type]?.label ?? innovation.innovation_type }}
      </span>
    </div>

    <div class="inno-section">
      <h5>Novelty</h5>
      <p>{{ innovation.novelty_description }}</p>
    </div>

    <div v-if="innovation.technical_novelty.length" class="inno-section">
      <h5>Technical Novelty</h5>
      <ul>
        <li v-for="(item, i) in innovation.technical_novelty" :key="i">{{ item }}</li>
      </ul>
    </div>

    <div v-if="innovation.conceptual_novelty.length" class="inno-section">
      <h5>Conceptual Novelty</h5>
      <ul>
        <li v-for="(item, i) in innovation.conceptual_novelty" :key="i">{{ item }}</li>
      </ul>
    </div>

    <div v-if="innovation.comparison_to_prior_work" class="inno-section">
      <h5>Comparison to Prior Work</h5>
      <p>{{ innovation.comparison_to_prior_work }}</p>
    </div>
  </div>
</template>

<style scoped>
.innovation-block { display: flex; flex-direction: column; gap: 12px; }
.inno-header { display: flex; align-items: center; gap: 8px; }
.inno-type-badge {
  font-size: 0.72rem;
  padding: 3px 10px;
  border-radius: 3px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}
.badge-paradigm { background: rgba(0, 255, 157, 0.15); color: var(--c-secondary, #00FF9D); }
.badge-major { background: rgba(0, 242, 255, 0.12); color: var(--c-primary, #00F2FF); }
.badge-incremental { background: rgba(148, 163, 184, 0.12); color: var(--c-text-muted, #94A3B8); }
.badge-combination { background: rgba(168, 130, 255, 0.12); color: #A882FF; }
.badge-application { background: rgba(255, 165, 0, 0.12); color: var(--c-warning, #FFA500); }

.inno-section h5 {
  font-size: 0.72rem;
  text-transform: uppercase;
  color: var(--c-text-muted, #94A3B8);
  margin: 0 0 4px;
  letter-spacing: 0.04em;
}
.inno-section p {
  margin: 0;
  font-size: 0.84rem;
  line-height: 1.6;
  color: var(--c-text-main, #fff);
}
.inno-section ul {
  margin: 0;
  padding-left: 16px;
  font-size: 0.82rem;
  line-height: 1.5;
  color: var(--c-text-main, #fff);
}
</style>
