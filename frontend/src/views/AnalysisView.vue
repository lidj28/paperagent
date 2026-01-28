<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import HudCard from '@/components/common/HudCard.vue'
import { getPaper, type Paper } from '@/api/papers'

const route = useRoute()
const router = useRouter()
const paperId = route.params.paperId as string

const loading = ref(true)
const error = ref<string | null>(null)
const paper = ref<Paper | null>(null)

onMounted(async () => {
  try {
    loading.value = true
    paper.value = await getPaper(paperId)
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'Failed to load analysis'
  } finally {
    loading.value = false
  }
})

// Computed analysis data
const hasAnalysis = computed(() => paper.value?.is_analyzed && paper.value?.analysis)

const overallGrade = computed(() => {
  const score = paper.value?.score ?? 0
  if (score >= 9) return 'A+'
  if (score >= 8) return 'A'
  if (score >= 7) return 'B+'
  if (score >= 6) return 'B'
  if (score >= 5) return 'C'
  return 'D'
})

const overallScore = computed(() => {
  const score = paper.value?.score ?? 0
  return Math.round(score * 10)
})

const noveltyLabel = computed(() => {
  const score = paper.value?.analysis?.scores?.innovation ?? 0
  if (score >= 8) return 'High'
  if (score >= 6) return 'Medium'
  return 'Low'
})

const validityLabel = computed(() => {
  const score = paper.value?.analysis?.scores?.rigor ?? 0
  if (score >= 8) return 'Strong'
  if (score >= 6) return 'Moderate'
  return 'Weak'
})

const clarityLabel = computed(() => {
  const score = paper.value?.analysis?.scores?.clarity ?? 0
  if (score >= 8) return 'Exc.'
  if (score >= 6) return 'Good'
  return 'Fair'
})

const strengths = computed(() => {
  return paper.value?.analysis?.critic_review?.strengths ??
    paper.value?.analysis?.key_innovations?.map(i => `Innovation: ${i}`) ?? []
})

const weaknesses = computed(() => {
  return paper.value?.analysis?.critic_review?.weaknesses ?? []
})

const questions = computed(() => {
  return paper.value?.analysis?.critic_review?.questions ?? []
})

const analyzedTime = computed(() => {
  const time = paper.value?.analyzed_at
  if (!time) return 'Not analyzed yet'
  const date = new Date(time)
  const now = new Date()
  const diff = now.getTime() - date.getTime()
  if (diff < 3600000) return `${Math.floor(diff / 60000)} min ago`
  if (diff < 86400000) return `${Math.floor(diff / 3600000)} hours ago`
  return date.toLocaleDateString()
})

function goToReader() {
  router.push(`/reader/${paperId}`)
}
</script>

<template>
  <div>
    <!-- Loading State -->
    <div v-if="loading" style="text-align: center; padding: 40px;">
      <span class="material-symbols-outlined text-cyan" style="font-size: 48px; animation: spin 1s linear infinite;">sync</span>
      <p class="text-muted" style="margin-top: 16px;">Loading analysis...</p>
    </div>

    <!-- Error State -->
    <HudCard v-else-if="error" style="text-align: center; padding: 40px;">
      <span class="material-symbols-outlined text-red" style="font-size: 48px;">error</span>
      <p style="margin-top: 16px;">{{ error }}</p>
      <button class="btn-cyber" style="margin-top: 16px;" @click="router.back()">Go Back</button>
    </HudCard>

    <!-- No Analysis Yet -->
    <HudCard v-else-if="paper && !hasAnalysis" style="text-align: center; padding: 40px;">
      <span class="material-symbols-outlined text-muted" style="font-size: 64px;">analytics</span>
      <h2 style="margin-top: 16px;">Analysis Not Available</h2>
      <p class="text-muted" style="margin-bottom: 20px;">This paper has not been analyzed yet.</p>
      <p style="font-size: 0.9rem; margin-bottom: 20px; max-width: 600px; margin-left: auto; margin-right: auto;">{{ paper.title }}</p>
      <button class="btn-cyber" @click="goToReader">
        <span class="material-symbols-outlined">play_arrow</span>
        RUN ANALYSIS
      </button>
    </HudCard>

    <!-- Analysis Content -->
    <template v-else-if="paper && hasAnalysis">
      <!-- Breadcrumb -->
      <nav class="breadcrumb">
        <router-link to="/library" class="breadcrumb-link">
          <span class="material-symbols-outlined">library_books</span>
          LIBRARY
        </router-link>
        <span class="breadcrumb-sep">/</span>
        <span class="breadcrumb-current">ANALYSIS REPORT</span>
      </nav>

      <!-- Header -->
      <div style="margin-bottom: 30px;">
        <div style="display: flex; align-items: center; gap: 10px; margin-bottom: 10px;">
          <span class="btn-cyber" style="padding: 4px 8px; font-size: 0.7rem;">REPORT #{{ paperId.slice(0, 8) }}</span>
          <span class="text-muted" style="font-size: 0.8rem;">GENERATED {{ analyzedTime.toUpperCase() }}</span>
          <span
            v-if="paper.recommendation"
            :style="{
              padding: '4px 8px',
              fontSize: '0.7rem',
              borderRadius: '4px',
              background: paper.recommendation === 'must_read' ? 'var(--c-secondary)' : 'var(--c-primary-dim)',
              color: paper.recommendation === 'must_read' ? 'var(--bg-main)' : 'var(--c-primary)',
            }"
          >
            {{ paper.recommendation?.toUpperCase().replace('_', ' ') }}
          </span>
        </div>
        <h1 style="font-size: 1.8rem;">ANALYSIS: "{{ paper.title }}"</h1>
        <p class="text-muted" style="margin-top: 8px; font-size: 0.9rem;">
          {{ paper.authors?.join(', ') }} · {{ paper.source?.toUpperCase() }}
        </p>
      </div>

      <!-- Score Overview -->
      <div class="score-grid" style="margin-bottom: 30px;">
        <HudCard>
          <div style="text-align: center;">
            <div class="text-muted" style="font-size: 0.8rem; margin-bottom: 10px;">OVERALL GRADE</div>
            <div class="text-green" style="font-size: 3rem; font-weight: 700; line-height: 1;">{{ overallGrade }}</div>
            <div style="font-size: 0.9rem; margin-top: 5px;">{{ overallScore }}/100</div>
          </div>
        </HudCard>

        <HudCard>
          <div style="text-align: center;">
            <div class="text-muted" style="font-size: 0.8rem; margin-bottom: 10px;">NOVELTY</div>
            <div class="text-cyan" style="font-size: 2.5rem; font-weight: 700; line-height: 1;">{{ noveltyLabel }}</div>
            <div style="font-size: 0.8rem; margin-top: 5px;">{{ paper.analysis?.scores?.innovation?.toFixed(1) ?? '-' }}/10</div>
          </div>
        </HudCard>

        <HudCard>
          <div style="text-align: center;">
            <div class="text-muted" style="font-size: 0.8rem; margin-bottom: 10px;">VALIDITY</div>
            <div style="font-size: 2.5rem; font-weight: 700; line-height: 1;">{{ validityLabel }}</div>
            <div style="font-size: 0.8rem; margin-top: 5px;">{{ paper.analysis?.scores?.rigor?.toFixed(1) ?? '-' }}/10</div>
          </div>
        </HudCard>

        <HudCard>
          <div style="text-align: center;">
            <div class="text-muted" style="font-size: 0.8rem; margin-bottom: 10px;">CLARITY</div>
            <div style="font-size: 2.5rem; font-weight: 700; line-height: 1;">{{ clarityLabel }}</div>
            <div style="font-size: 0.8rem; margin-top: 5px;">{{ paper.analysis?.scores?.clarity?.toFixed(1) ?? '-' }}/10</div>
          </div>
        </HudCard>
      </div>

      <!-- Summary Section -->
      <HudCard v-if="paper.analysis?.executive_summary || paper.analysis?.detailed_summary" style="margin-bottom: 20px;">
        <h3 style="margin-bottom: 15px; border-bottom: var(--border-base); padding-bottom: 10px;">
          <span class="material-symbols-outlined text-cyan" style="vertical-align: middle; margin-right: 8px;">summarize</span>
          EXECUTIVE SUMMARY
        </h3>
        <p v-if="paper.analysis.executive_summary" style="font-size: 1rem; line-height: 1.6; margin-bottom: 16px; color: var(--c-primary);">
          {{ paper.analysis.executive_summary }}
        </p>
        <p v-if="paper.analysis.detailed_summary" style="font-size: 0.95rem; line-height: 1.6; color: var(--c-text-muted);">
          {{ paper.analysis.detailed_summary }}
        </p>
      </HudCard>

      <!-- Detailed Review -->
      <div style="display: grid; grid-template-columns: 2fr 1fr; gap: 20px;">
        <div>
          <!-- Strengths & Weaknesses -->
          <HudCard style="margin-bottom: 20px;">
            <h3 style="margin-bottom: 20px; border-bottom: var(--border-base); padding-bottom: 10px;">
              <span class="material-symbols-outlined text-cyan" style="vertical-align: middle; margin-right: 8px;">rate_review</span>
              AUTOMATED REVIEW
            </h3>

            <div v-if="strengths.length" style="margin-bottom: 25px;">
              <h4 style="margin-bottom: 10px; color: var(--c-secondary);">
                <span class="material-symbols-outlined" style="font-size: 18px; vertical-align: middle;">thumb_up</span>
                STRENGTHS
              </h4>
              <ul style="color: var(--c-text-muted); font-size: 0.95rem; line-height: 1.6; padding-left: 20px;">
                <li v-for="(strength, i) in strengths" :key="i" style="margin-bottom: 8px;">{{ strength }}</li>
              </ul>
            </div>

            <div v-if="weaknesses.length" style="margin-bottom: 25px;">
              <h4 style="margin-bottom: 10px; color: var(--c-alert);">
                <span class="material-symbols-outlined" style="font-size: 18px; vertical-align: middle;">warning</span>
                WEAKNESSES / RISKS
              </h4>
              <ul style="color: var(--c-text-muted); font-size: 0.95rem; line-height: 1.6; padding-left: 20px;">
                <li v-for="(weakness, i) in weaknesses" :key="i" style="margin-bottom: 8px;">{{ weakness }}</li>
              </ul>
            </div>

            <div v-if="questions.length">
              <h4 style="margin-bottom: 10px; color: var(--c-primary);">
                <span class="material-symbols-outlined" style="font-size: 18px; vertical-align: middle;">help</span>
                OPEN QUESTIONS
              </h4>
              <ul style="color: var(--c-text-muted); font-size: 0.95rem; line-height: 1.6; padding-left: 20px;">
                <li v-for="(question, i) in questions" :key="i" style="margin-bottom: 8px;">{{ question }}</li>
              </ul>
            </div>

            <div v-if="!strengths.length && !weaknesses.length && !questions.length" class="text-muted" style="text-align: center; padding: 20px;">
              No detailed review available yet.
            </div>
          </HudCard>

          <!-- Methodology -->
          <HudCard v-if="paper.analysis?.methodology || paper.analysis?.problem_statement">
            <h3 style="margin-bottom: 15px; border-bottom: var(--border-base); padding-bottom: 10px;">
              <span class="material-symbols-outlined text-cyan" style="vertical-align: middle; margin-right: 8px;">science</span>
              METHODOLOGY
            </h3>
            <div v-if="paper.analysis.problem_statement" style="margin-bottom: 16px;">
              <h4 class="text-muted" style="font-size: 0.8rem; margin-bottom: 6px;">PROBLEM STATEMENT</h4>
              <p style="font-size: 0.95rem; line-height: 1.6;">{{ paper.analysis.problem_statement }}</p>
            </div>
            <div v-if="paper.analysis.methodology">
              <h4 class="text-muted" style="font-size: 0.8rem; margin-bottom: 6px;">APPROACH</h4>
              <p style="font-size: 0.95rem; line-height: 1.6;">{{ paper.analysis.methodology }}</p>
            </div>
          </HudCard>
        </div>

        <!-- Sidebar -->
        <div style="display: flex; flex-direction: column; gap: 20px;">
          <!-- Impact Chart -->
          <HudCard>
            <h4 style="margin-bottom: 15px;">
              <span class="material-symbols-outlined text-cyan" style="vertical-align: middle; margin-right: 6px;">trending_up</span>
              IMPACT SCORES
            </h4>
            <div style="display: flex; flex-direction: column; gap: 12px;">
              <div>
                <div style="display: flex; justify-content: space-between; font-size: 0.8rem; margin-bottom: 4px;">
                  <span>Innovation</span>
                  <span>{{ paper.analysis?.scores?.innovation?.toFixed(1) ?? '-' }}</span>
                </div>
                <div style="height: 8px; background: #333; border-radius: 4px; overflow: hidden;">
                  <div :style="{ width: ((paper.analysis?.scores?.innovation ?? 0) * 10) + '%', height: '100%', background: 'var(--c-primary)' }"></div>
                </div>
              </div>
              <div>
                <div style="display: flex; justify-content: space-between; font-size: 0.8rem; margin-bottom: 4px;">
                  <span>Rigor</span>
                  <span>{{ paper.analysis?.scores?.rigor?.toFixed(1) ?? '-' }}</span>
                </div>
                <div style="height: 8px; background: #333; border-radius: 4px; overflow: hidden;">
                  <div :style="{ width: ((paper.analysis?.scores?.rigor ?? 0) * 10) + '%', height: '100%', background: 'var(--c-secondary)' }"></div>
                </div>
              </div>
              <div>
                <div style="display: flex; justify-content: space-between; font-size: 0.8rem; margin-bottom: 4px;">
                  <span>Clarity</span>
                  <span>{{ paper.analysis?.scores?.clarity?.toFixed(1) ?? '-' }}</span>
                </div>
                <div style="height: 8px; background: #333; border-radius: 4px; overflow: hidden;">
                  <div :style="{ width: ((paper.analysis?.scores?.clarity ?? 0) * 10) + '%', height: '100%', background: '#FFD700' }"></div>
                </div>
              </div>
              <div>
                <div style="display: flex; justify-content: space-between; font-size: 0.8rem; margin-bottom: 4px;">
                  <span>Impact</span>
                  <span>{{ paper.analysis?.scores?.impact?.toFixed(1) ?? '-' }}</span>
                </div>
                <div style="height: 8px; background: #333; border-radius: 4px; overflow: hidden;">
                  <div :style="{ width: ((paper.analysis?.scores?.impact ?? 0) * 10) + '%', height: '100%', background: '#FF6B6B' }"></div>
                </div>
              </div>
            </div>
          </HudCard>

          <!-- Key Innovations -->
          <HudCard v-if="paper.analysis?.key_innovations?.length">
            <h4 style="margin-bottom: 15px;">
              <span class="material-symbols-outlined text-cyan" style="vertical-align: middle; margin-right: 6px;">lightbulb</span>
              KEY INNOVATIONS
            </h4>
            <ul style="padding-left: 16px; font-size: 0.85rem; line-height: 1.6;">
              <li v-for="(innovation, i) in paper.analysis.key_innovations" :key="i" style="margin-bottom: 8px;">
                {{ innovation }}
              </li>
            </ul>
          </HudCard>

          <!-- Paper Info -->
          <HudCard>
            <h4 style="margin-bottom: 15px;">
              <span class="material-symbols-outlined text-cyan" style="vertical-align: middle; margin-right: 6px;">info</span>
              PAPER INFO
            </h4>
            <div style="display: flex; flex-direction: column; gap: 10px; font-size: 0.85rem;">
              <div v-if="paper.citation_count">
                <span class="text-muted">Citations:</span> {{ paper.citation_count }}
              </div>
              <div v-if="paper.has_code">
                <span class="text-muted">Code:</span>
                <a v-if="paper.code_url" :href="paper.code_url" target="_blank" class="text-cyan">Available</a>
                <span v-else class="text-green">Yes</span>
              </div>
              <div v-if="paper.topics?.length">
                <span class="text-muted">Topics:</span>
                <div style="display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px;">
                  <span
                    v-for="topic in paper.topics"
                    :key="topic"
                    style="padding: 2px 6px; background: var(--c-primary-dim); border-radius: 3px; font-size: 0.75rem;"
                  >
                    {{ topic }}
                  </span>
                </div>
              </div>
              <div v-if="paper.pdf_url">
                <a :href="paper.pdf_url" target="_blank" class="text-cyan">
                  <span class="material-symbols-outlined" style="font-size: 14px; vertical-align: middle;">picture_as_pdf</span>
                  View PDF
                </a>
              </div>
            </div>
          </HudCard>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.breadcrumb {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 20px;
  font-size: 0.8rem;
}

.breadcrumb-link {
  display: flex;
  align-items: center;
  gap: 4px;
  color: var(--c-text-muted);
  text-decoration: none;
  transition: color 0.2s ease;
}

.breadcrumb-link:hover {
  color: var(--c-primary);
}

.breadcrumb-link .material-symbols-outlined {
  font-size: 16px;
}

.breadcrumb-sep {
  color: var(--c-text-muted);
}

.breadcrumb-current {
  color: var(--c-primary);
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
