<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { type Paper } from '@/api/papers'

const props = defineProps<{
  paper: Paper
}>()

const emit = defineEmits<{
  read: [id: string]
  download: [id: string]
}>()

const router = useRouter()

// Extract year from published_date or use year field
const displayYear = computed(() => {
  if (props.paper.year) return props.paper.year
  if (props.paper.published_date) {
    return new Date(props.paper.published_date).getFullYear()
  }
  return ''
})

// Get category from topics or source
const displayCategory = computed(() => {
  if (props.paper.category) return props.paper.category
  if (props.paper.topics && props.paper.topics.length > 0) {
    return props.paper.topics[0]
  }
  if (props.paper.source) return props.paper.source.toUpperCase()
  return ''
})

// Get category color based on source/recommendation
const categoryColor = computed(() => {
  if (props.paper.recommendation === 'must_read') return 'var(--c-secondary)'
  if (props.paper.recommendation === 'recommended') return 'var(--c-primary)'
  if (props.paper.source === 'arxiv') return '#B31B1B'
  if (props.paper.source === 'huggingface') return '#FFD21E'
  return 'var(--c-tag-bg)'
})

function handleRead() {
  emit('read', props.paper.id)
  router.push(`/reader/${props.paper.id}`)
}

function handleDownload() {
  emit('download', props.paper.id)
  // If PDF URL available, open it
  if (props.paper.pdf_url) {
    window.open(props.paper.pdf_url, '_blank')
  }
}

function handleAnalysis() {
  router.push(`/analysis/${props.paper.id}`)
}
</script>

<template>
  <div class="hud-card paper-card" :class="{ analyzed: paper.is_analyzed }">
    <!-- Header: Category Tag + Status -->
    <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 16px;">
      <div style="display: flex; gap: 6px; flex-wrap: wrap;">
        <span
          v-if="displayCategory"
          class="tag-badge"
          :style="{ background: categoryColor, color: categoryColor === '#FFD21E' ? '#000' : '#fff' }"
        >
          {{ displayCategory }}
        </span>
        <span
          v-if="paper.is_analyzed"
          class="tag-badge"
          style="background: var(--c-secondary); color: #000; font-size: 0.65rem;"
        >
          ANALYZED
        </span>
        <span
          v-if="paper.score && paper.score >= 8"
          class="tag-badge"
          style="background: var(--c-alert); color: #fff; font-size: 0.65rem;"
        >
          HOT
        </span>
      </div>
      <button class="theme-switch" style="padding: 4px;">
        <span class="material-symbols-outlined" style="font-size: 18px;">more_vert</span>
      </button>
    </div>

    <!-- Title -->
    <h3 style="font-family: var(--font-serif); font-size: 1.1rem; font-weight: 400; text-transform: none; letter-spacing: 0; line-height: 1.4; margin-bottom: 16px; min-height: 60px;">
      {{ paper.title }}
    </h3>

    <!-- Authors & Year -->
    <div class="text-muted" style="font-size: 0.85rem; margin-bottom: 12px;">
      {{ paper.authors?.slice(0, 3).join(', ') }}{{ paper.authors?.length > 3 ? ' et al.' : '' }}
      <span v-if="displayYear"> · {{ displayYear }}</span>
    </div>

    <!-- Score (if analyzed) -->
    <div v-if="paper.score" style="margin-bottom: 12px;">
      <div style="display: flex; align-items: center; gap: 8px;">
        <div class="score-bar-bg">
          <div
            class="score-bar-fill"
            :style="{
              width: (paper.score * 10) + '%',
              background: paper.score >= 8 ? 'var(--c-secondary)' : paper.score >= 6 ? 'var(--c-primary)' : 'var(--c-alert)',
            }"
          ></div>
        </div>
        <span style="font-size: 0.75rem; font-weight: 600;">{{ paper.score.toFixed(1) }}</span>
      </div>
    </div>

    <!-- Actions -->
    <div style="display: flex; gap: 10px; margin-top: auto;">
      <button class="btn-cyber" style="flex: 1;" @click="handleRead">
        READ
      </button>
      <button
        v-if="paper.is_analyzed"
        class="btn-report"
        @click="handleAnalysis"
      >
        <span class="material-symbols-outlined">analytics</span>
        VIEW REPORT
      </button>
      <button
        v-else-if="paper.pdf_url"
        class="btn-cyber btn-sm"
        style="padding: 10px;"
        title="Download PDF"
        @click="handleDownload"
      >
        <span class="material-symbols-outlined" style="font-size: 18px;">download</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.paper-card {
  display: flex;
  flex-direction: column;
  transition: all 0.2s ease;
}

.paper-card.analyzed {
  border-color: var(--c-secondary);
  box-shadow: 0 0 20px rgba(0, 255, 150, 0.1);
}

.tag-badge {
  padding: 2px 8px;
  border-radius: 3px;
  font-size: 0.7rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.score-bar-bg {
  flex: 1;
  height: 4px;
  background: var(--c-primary-dim);
  border-radius: 2px;
  overflow: hidden;
}

.score-bar-fill {
  height: 100%;
}

.btn-report {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 10px 16px;
  background: var(--c-secondary);
  border: none;
  color: #000;
  font-size: 0.75rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-report:hover {
  background: #00ff96;
  box-shadow: 0 0 20px rgba(0, 255, 150, 0.3);
}

.btn-report .material-symbols-outlined {
  font-size: 16px;
}
</style>
