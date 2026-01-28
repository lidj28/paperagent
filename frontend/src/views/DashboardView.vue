<script setup lang="ts">
import { ref, onMounted } from 'vue'
import HudCard from '@/components/common/HudCard.vue'
import PaperCard from '@/components/papers/PaperCard.vue'
import { getStats, getPapers, type Paper, type StatsResponse } from '@/api/papers'

const loading = ref(true)
const error = ref<string | null>(null)

const stats = ref<StatsResponse>({
  total_papers: 0,
  analyzed_papers: 0,
  pending_papers: 0,
  favorite_papers: 0,
  avg_score: 0,
  papers_today: 0,
})

const recentPapers = ref<Paper[]>([])

onMounted(async () => {
  try {
    loading.value = true
    error.value = null

    // 并行请求统计和最近论文
    const [statsData, papersData] = await Promise.all([
      getStats(),
      getPapers({ limit: 6, sort: 'date' })
    ])

    stats.value = statsData
    recentPapers.value = papersData.papers
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'Failed to load data'
    console.error('Dashboard load error:', err)
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div>
    <!-- Page Header -->
    <div style="margin-bottom: 30px;">
      <h1 style="font-size: 2rem; margin-bottom: 8px;">DASHBOARD</h1>
      <p class="text-muted">System overview and recent activity</p>
    </div>

    <!-- Loading State -->
    <div v-if="loading" style="text-align: center; padding: 40px;">
      <span class="material-symbols-outlined text-cyan" style="font-size: 48px; animation: spin 1s linear infinite;">sync</span>
      <p class="text-muted" style="margin-top: 16px;">Loading...</p>
    </div>

    <!-- Error State -->
    <HudCard v-else-if="error" style="text-align: center; padding: 40px;">
      <span class="material-symbols-outlined text-red" style="font-size: 48px;">error</span>
      <p style="margin-top: 16px;">{{ error }}</p>
      <p class="text-muted" style="font-size: 0.85rem;">Make sure the backend is running on port 8100</p>
    </HudCard>

    <!-- Data -->
    <template v-else>
      <!-- Stats Grid -->
      <div class="score-grid" style="margin-bottom: 40px;">
        <HudCard>
          <div style="text-align: center;">
            <div class="text-muted" style="font-size: 0.8rem; margin-bottom: 8px;">TOTAL PAPERS</div>
            <div class="text-cyan" style="font-size: 2.5rem; font-weight: 700;">{{ stats.total_papers }}</div>
          </div>
        </HudCard>

        <HudCard>
          <div style="text-align: center;">
            <div class="text-muted" style="font-size: 0.8rem; margin-bottom: 8px;">ANALYZED TODAY</div>
            <div class="text-green" style="font-size: 2.5rem; font-weight: 700;">{{ stats.papers_today }}</div>
          </div>
        </HudCard>

        <HudCard>
          <div style="text-align: center;">
            <div class="text-muted" style="font-size: 0.8rem; margin-bottom: 8px;">PENDING ANALYSIS</div>
            <div style="font-size: 2.5rem; font-weight: 700; color: var(--c-alert);">{{ stats.pending_papers }}</div>
          </div>
        </HudCard>

        <HudCard>
          <div style="text-align: center;">
            <div class="text-muted" style="font-size: 0.8rem; margin-bottom: 8px;">AVG SCORE</div>
            <div style="font-size: 2.5rem; font-weight: 700;">{{ (stats.avg_score ?? 0).toFixed(1) }}</div>
          </div>
        </HudCard>
      </div>

      <!-- Recent Papers -->
      <div>
        <h2 style="font-size: 1.2rem; margin-bottom: 20px; display: flex; align-items: center; gap: 10px;">
          <span class="material-symbols-outlined text-cyan">schedule</span>
          RECENT PAPERS
        </h2>

        <div v-if="recentPapers.length === 0" class="text-muted" style="text-align: center; padding: 40px;">
          No papers yet. Start by crawling or uploading papers.
        </div>

        <div v-else class="paper-grid">
          <PaperCard
            v-for="paper in recentPapers"
            :key="paper.id"
            :paper="paper"
          />
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
