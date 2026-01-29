<script setup lang="ts">
import { ref, onMounted, watch } from 'vue'
import PaperCard from '@/components/papers/PaperCard.vue'
import HudCard from '@/components/common/HudCard.vue'
import { getPapers, type Paper } from '@/api/papers'

const loading = ref(true)
const error = ref<string | null>(null)
const papers = ref<Paper[]>([])
const total = ref(0)

const sortBy = ref<'date' | 'score' | 'citations'>('date')
const filterCategory = ref<'all' | 'analyzed' | 'unanalyzed' | 'favorite'>('all')
const offset = ref(0)
const limit = 12

async function loadPapers() {
  try {
    loading.value = true
    error.value = null

    const data = await getPapers({
      limit,
      offset: offset.value,
      filter: filterCategory.value,
      sort: sortBy.value,
    })

    papers.value = data.papers
    total.value = data.total
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'Failed to load papers'
    console.error('Library load error:', err)
  } finally {
    loading.value = false
  }
}

onMounted(loadPapers)

// 当过滤器或排序改变时重新加载
watch([sortBy, filterCategory], () => {
  offset.value = 0
  loadPapers()
})

function nextPage() {
  if (offset.value + limit < total.value) {
    offset.value += limit
    loadPapers()
  }
}

function prevPage() {
  if (offset.value > 0) {
    offset.value = Math.max(0, offset.value - limit)
    loadPapers()
  }
}
</script>

<template>
  <div>
    <!-- Page Header -->
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 30px;">
      <div>
        <h1 style="font-size: 2rem; margin-bottom: 8px;">LIBRARY</h1>
        <p class="text-muted">{{ total }} papers in collection</p>
      </div>

      <div style="display: flex; gap: 12px;">
        <!-- Sort -->
        <select v-model="sortBy" class="search-input" style="width: auto; padding-left: 12px;">
          <option value="date">Sort by Date</option>
          <option value="score">Sort by Score</option>
          <option value="citations">Sort by Citations</option>
        </select>

        <!-- Filter -->
        <select v-model="filterCategory" class="search-input" style="width: auto; padding-left: 12px;">
          <option value="all">All Papers</option>
          <option value="analyzed">Analyzed</option>
          <option value="unanalyzed">Unanalyzed</option>
          <option value="favorite">Favorites</option>
        </select>
      </div>
    </div>

    <!-- Loading State -->
    <div v-if="loading" style="text-align: center; padding: 40px;">
      <span class="material-symbols-outlined text-cyan" style="font-size: 48px; animation: spin 1s linear infinite;">sync</span>
      <p class="text-muted" style="margin-top: 16px;">Loading papers...</p>
    </div>

    <!-- Error State -->
    <HudCard v-else-if="error" style="text-align: center; padding: 40px;">
      <span class="material-symbols-outlined text-red" style="font-size: 48px;">error</span>
      <p style="margin-top: 16px;">{{ error }}</p>
      <button class="btn-cyber" style="margin-top: 16px;" @click="loadPapers">Retry</button>
    </HudCard>

    <!-- Empty State -->
    <HudCard v-else-if="papers.length === 0" style="text-align: center; padding: 40px;">
      <span class="material-symbols-outlined text-muted" style="font-size: 64px;">library_books</span>
      <p style="margin-top: 16px;">No papers found</p>
      <p class="text-muted" style="font-size: 0.85rem;">Try adjusting your filters or crawl new papers</p>
    </HudCard>

    <!-- Paper Grid -->
    <template v-else>
      <div class="paper-grid">
        <PaperCard
          v-for="paper in papers"
          :key="paper.id"
          :paper="paper"
        />
      </div>

      <!-- Pagination -->
      <div v-if="total > limit" style="display: flex; justify-content: center; gap: 16px; margin-top: 30px;">
        <button class="btn-cyber" :disabled="offset === 0" @click="prevPage">
          <span class="material-symbols-outlined">chevron_left</span>
          PREV
        </button>
        <span class="text-muted" style="line-height: 40px;">
          {{ Math.floor(offset / limit) + 1 }} / {{ Math.ceil(total / limit) }}
        </span>
        <button class="btn-cyber" :disabled="offset + limit >= total" @click="nextPage">
          NEXT
          <span class="material-symbols-outlined">chevron_right</span>
        </button>
      </div>
    </template>
  </div>
</template>

<style scoped>
@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
</style>
