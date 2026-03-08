<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import HudCard from '@/components/common/HudCard.vue'
import PaperCardEnhanced from '@/components/papers/PaperCardEnhanced.vue'
import ProfilePickerModal from './ProfilePickerModal.vue'
import {
  getPapers,
  getStats,
  analyzePaper,
  batchAnalyze,
  recordInteraction,
  importToPdfReader,
  getSources,
  getOnboardingQuestions,
  submitOnboarding,
  updateReadingStatus,
  getRecommendations,
  type Paper,
  type RecommendedPaper,
  type ReadingStatus,
  type OnboardingQuestion,
} from '@/api/paperFeed'
import type { AgentProfile } from '@/api/agentProfiles'

const router = useRouter()

// State
const loading = ref(true)
const error = ref<string | null>(null)

const papers = ref<Paper[]>([])
const totalPapers = ref(0)
const currentPage = ref(1)
const pageSize = 24

const filterSource = ref('')
const filterSort = ref('newest')
const filterMinScore = ref(0)
const filterStatus = ref('')
const filterTopic = ref('')
const searchQuery = ref('')
let _searchDebounce: ReturnType<typeof setTimeout> | null = null

const stats = ref<Record<string, any>>({})

const selectedIds = ref<Set<string>>(new Set())
const selectAll = ref(false)

const availableSources = ref<string[]>([])

// Onboarding
const showOnboarding = ref(false)
const onboardingQuestions = ref<OnboardingQuestion[]>([])
const onboardingAnswers = ref<Record<string, boolean>>({})
const onboardingLoading = ref(false)

// Crawl & Analyze
const crawling = ref(false)
const analyzing = ref(false)
const autoAnalyze = ref(false)
const crawlLimit = ref(20)
const crawlToast = ref<{ message: string; type: 'success' | 'info' } | null>(null)

// Recommendations
const recs = ref<RecommendedPaper[]>([])
const recsMethod = ref('')

// Profile picker
const showProfilePicker = ref(false)
const pendingAnalyzeAction = ref<{ type: 'single' | 'batch'; paperId?: string } | null>(null)

let pollTimer: ReturnType<typeof setInterval> | null = null
let _recsDebounce: ReturnType<typeof setTimeout> | null = null

/** 用户反馈后延迟刷新推荐（防抖 2s，避免快速操作多次请求） */
function recsRefreshTimer() {
  if (_recsDebounce) clearTimeout(_recsDebounce)
  _recsDebounce = setTimeout(() => { loadRecs() }, 2000)
}

// Computed
const totalPages = computed(() => Math.max(1, Math.ceil(totalPapers.value / pageSize)))

const topicTags = computed(() => {
  const tags = new Map<string, number>()
  papers.value.forEach(p => {
    const list = Array.isArray(p.topics) ? p.topics : (p.topics || '').split(',').map(s => s.trim()).filter(Boolean)
    list.forEach(t => tags.set(t, (tags.get(t) || 0) + 1))
  })
  return Array.from(tags.entries())
    .sort((a, b) => b[1] - a[1])
    .slice(0, 12)
    .map(([tag]) => tag)
})

const selectedCount = computed(() => selectedIds.value.size)

// Data loading
async function loadPapers() {
  try {
    const readingStatusFilters = ['favorite', 'read-later', 'reading', 'read', 'unread']
    const isReadingFilter = readingStatusFilters.includes(filterStatus.value)

    const params: Record<string, any> = {
      limit: isReadingFilter ? 200 : pageSize,  // 获取更多以供客户端过滤
      offset: isReadingFilter ? 0 : (currentPage.value - 1) * pageSize,
    }
    if (filterSource.value) params.source = filterSource.value
    if (filterSort.value) params.sort = filterSort.value
    if (filterMinScore.value > 0) params.filter = `score_gte:${filterMinScore.value}`
    if (filterStatus.value === 'analyzed') params.filter = (params.filter ? params.filter + ',' : '') + 'analyzed:true'
    else if (filterStatus.value === 'pending') params.filter = (params.filter ? params.filter + ',' : '') + 'analyzed:false'
    if (searchQuery.value.trim()) params.search = searchQuery.value.trim()

    const resp = await getPapers(params)
    let result = resp.papers

    // 客户端 topic 过滤（topics 不在 DB 中单独存储）
    if (filterTopic.value) {
      result = result.filter(p => {
        const list = Array.isArray(p.topics) ? p.topics : (p.topics || '').split(',').map(s => s.trim()).filter(Boolean)
        return list.includes(filterTopic.value)
      })
    }

    // 客户端 reading_status 过滤
    if (isReadingFilter) {
      result = result.filter(p => (p.reading_status || 'unread') === filterStatus.value)
      totalPapers.value = result.length
      const start = (currentPage.value - 1) * pageSize
      papers.value = result.slice(start, start + pageSize)
    } else {
      papers.value = result
      totalPapers.value = filterTopic.value ? result.length : resp.total
    }
  } catch (e) {
    console.error('Failed to load papers', e)
  }
}

async function loadStats() {
  try { stats.value = await getStats() } catch (e) { console.warn('Failed to load stats', e) }
}

async function loadAll() {
  loading.value = true
  error.value = null
  try {
    await Promise.all([loadPapers(), loadStats(), loadRecs()])
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Failed to load data'
  } finally {
    loading.value = false
  }
}

async function loadRecs() {
  try {
    const resp = await getRecommendations(6)
    recs.value = resp.papers
    recsMethod.value = resp.method
  } catch (e) {
    console.error('Failed to load recommendations:', e)
  }
}

function getRecLevel(p: RecommendedPaper): string {
  const s = p.recommendation_score ?? (p.score ?? 0) / 10
  if (s >= 0.75) return 'must_read'
  if (s >= 0.5) return 'recommended'
  return 'optional'
}

function getRecLabel(level: string): string {
  if (level === 'must_read') return 'MUST READ'
  if (level === 'recommended') return 'RECOMMENDED'
  return 'OPTIONAL'
}

// Onboarding
async function checkOnboarding() {
  try {
    const resp = await getOnboardingQuestions(5)
    if (resp.needed && resp.questions?.length) {
      onboardingQuestions.value = resp.questions
      showOnboarding.value = true
    }
  } catch (e) { console.warn('Onboarding check failed', e) }
}

async function submitOnboardingAnswers() {
  onboardingLoading.value = true
  try {
    const answers = Object.entries(onboardingAnswers.value).map(([paper_id, interested]) => ({ paper_id, interested }))
    if (answers.length) await submitOnboarding(answers)
    showOnboarding.value = false
    await Promise.all([loadPapers(), loadRecs()])
  } catch (e) {
    console.error('Onboarding submit failed', e)
  } finally {
    onboardingLoading.value = false
  }
}

// Actions
function openPaper(paperId: string) {
  recordInteraction(paperId, 'view').catch(() => {})
  router.push({ name: 'paperAnalysis', params: { paperId } })
}

function requestAnalyze(paperId: string) {
  pendingAnalyzeAction.value = { type: 'single', paperId }
  showProfilePicker.value = true
}

function requestBatchAnalyze() {
  if (!selectedIds.value.size) return
  pendingAnalyzeAction.value = { type: 'batch' }
  showProfilePicker.value = true
}

async function onProfileSelected(profile: AgentProfile) {
  showProfilePicker.value = false
  const action = pendingAnalyzeAction.value
  pendingAnalyzeAction.value = null
  if (!action) return

  analyzing.value = true
  crawlToast.value = { message: '正在分析论文…', type: 'info' }
  try {
    if (action.type === 'single' && action.paperId) {
      const complexityLabel = { quick: '快速', standard: '标准', deep: '深度', research: '科研' }[profile.complexity_level] || profile.complexity_level
      await analyzePaper(action.paperId, profile.complexity_level, profile.id, (evt) => {
        if (evt.type === 'started') {
          crawlToast.value = { message: `[${complexityLabel}] 分析启动…`, type: 'info' }
        } else if (evt.type === 'stage_started') {
          const stageNames: Record<string, string> = { read: '阅读论文', analyze: '技术分析', critique: '评审', evaluate: '评分', recommend: '推荐' }
          crawlToast.value = { message: `[${complexityLabel}] ${stageNames[evt.stage] || evt.stage}（${evt.index + 1}/${evt.total}）…`, type: 'info' }
        } else if (evt.type === 'stage_completed') {
          crawlToast.value = { message: `[${complexityLabel}] 已完成 ${evt.index + 1}/${evt.total} 阶段`, type: 'info' }
        }
      })
      crawlToast.value = { message: '分析完成', type: 'success' }
    } else if (action.type === 'batch') {
      const ids = Array.from(selectedIds.value)
      await batchAnalyze(ids, profile.complexity_level, profile.id, (evt) => {
        if (evt.type === 'progress') {
          crawlToast.value = { message: `正在分析（${evt.index + 1}/${evt.total}）…`, type: 'info' }
        } else if (evt.type === 'paper_done') {
          crawlToast.value = { message: `已完成 ${evt.index + 1}/${evt.total}`, type: 'info' }
        }
      })
      selectedIds.value.clear()
      selectAll.value = false
      crawlToast.value = { message: '批量分析完成', type: 'success' }
    }
    await Promise.all([loadPapers(), loadRecs(), loadStats()])
  } catch (e: any) {
    console.error('Analyze failed', e)
    crawlToast.value = { message: e.message || '分析失败', type: 'info' }
  } finally {
    analyzing.value = false
  }
}

async function handleFavorite(paperId: string) {
  try {
    await recordInteraction(paperId, 'favorite')
    recsRefreshTimer()
  } catch (e) { console.warn('Failed to record favorite', e) }
}

async function handleSetStatus(paperId: string, status: ReadingStatus) {
  try {
    await updateReadingStatus(paperId, status)
    // 更新本地状态
    const paper = papers.value.find(p => p.id === paperId)
    if (paper) paper.reading_status = status
    // 记录偏好交互（影响推荐算法）
    const interactionMap: Partial<Record<ReadingStatus, string>> = {
      favorite: 'favorite',
      read: 'read',
      'read-later': 'bookmark',
    }
    const interaction = interactionMap[status]
    if (interaction) {
      recordInteraction(paperId, interaction).catch(() => {})
      // 偏好变化 → 延迟刷新推荐
      recsRefreshTimer()
    }
  } catch (e) {
    console.error('Failed to update reading status', e)
  }
}

async function handleDismiss(paperId: string) {
  try {
    await recordInteraction(paperId, 'dismiss')
    papers.value = papers.value.filter(p => p.id !== paperId)
    recsRefreshTimer()
  } catch (e) { console.warn('Failed to dismiss paper', e) }
}

async function handleImportPdf(paperId: string) {
  try {
    const resp = await importToPdfReader(paperId)
    if (resp.session_id) router.push({ path: `/pdf-reader/${resp.session_id}` })
  } catch (e) {
    console.error('Import to PDF failed', e)
  }
}

function toggleSelect(paperId: string) {
  if (selectedIds.value.has(paperId)) selectedIds.value.delete(paperId)
  else selectedIds.value.add(paperId)
}

function toggleSelectAll() {
  if (selectAll.value) { selectedIds.value.clear(); selectAll.value = false }
  else { papers.value.forEach(p => selectedIds.value.add(p.id)); selectAll.value = true }
}

function setTopicFilter(topic: string) {
  filterTopic.value = filterTopic.value === topic ? '' : topic
  currentPage.value = 1
  loadPapers()
}

async function handleManualCrawl() {
  if (crawling.value) return
  crawling.value = true
  crawlToast.value = null
  const sources = availableSources.value.length ? availableSources.value.slice(0, 3) : ['arxiv']
  try {
    const resp = await fetch('/api/crawl/manual', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sources, maxResults: crawlLimit.value, auto_analyze: autoAnalyze.value }),
    })
    const reader = resp.body?.getReader()
    const decoder = new TextDecoder()
    if (!reader) throw new Error('No stream')

    let buf = ''
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buf += decoder.decode(value, { stream: true })
      const lines = buf.split('\n')
      buf = lines.pop() || ''
      for (const line of lines) {
        if (!line.startsWith('data: ')) continue
        try {
          const evt = JSON.parse(line.slice(6))
          if (evt.type === 'progress') {
            crawlToast.value = { message: `正在爬取 ${evt.source}（${evt.index + 1}/${evt.total_sources}）…`, type: 'info' }
          } else if (evt.type === 'source_done') {
            const msg = evt.error
              ? `${evt.source}：失败`
              : `${evt.source}：获取 ${evt.fetched} 篇，新增 ${evt.stored} 篇`
            crawlToast.value = { message: msg, type: evt.stored > 0 ? 'success' : 'info' }
          } else if (evt.type === 'done') {
            const { papers_stored: s, papers_fetched: f, papers_duplicated: d } = evt
            crawlToast.value = {
              message: s > 0 ? `爬取完成：新增 ${s} 篇，重复 ${d} 篇` : `爬取完成：获取 ${f} 篇，全部已存在`,
              type: s > 0 ? 'success' : 'info',
            }
          } else if (evt.type === 'analyze_started') {
            analyzing.value = true
            crawlToast.value = { message: `开始自动分析 ${evt.total} 篇论文…`, type: 'info' }
          } else if (evt.type === 'analyze_progress') {
            crawlToast.value = { message: `正在分析（${evt.index + 1}/${evt.total}）…`, type: 'info' }
          } else if (evt.type === 'analyze_paper_done') {
            const scoreText = evt.score ? `，评分 ${evt.score}` : ''
            crawlToast.value = {
              message: evt.status === 'completed'
                ? `分析完成（${evt.index + 1}/${evt.total}）${scoreText}`
                : `分析失败（${evt.index + 1}/${evt.total}）`,
              type: evt.status === 'completed' ? 'success' : 'info',
            }
          } else if (evt.type === 'analyze_done') {
            analyzing.value = false
            crawlToast.value = {
              message: `自动分析完成：成功 ${evt.completed} 篇，失败 ${evt.failed} 篇`,
              type: evt.completed > 0 ? 'success' : 'info',
            }
          }
        } catch { /* skip parse errors */ }
      }
    }
    await Promise.all([loadPapers(), loadRecs(), loadStats()])
  } catch (e) {
    crawlToast.value = { message: '爬取失败，请稍后重试', type: 'info' }
  } finally {
    crawling.value = false
    analyzing.value = false
    setTimeout(() => { crawlToast.value = null }, 4000)
  }
}

// Sources
async function loadSources() {
  try {
    const resp = await getSources()
    const raw = resp.sources || resp || []
    availableSources.value = raw.map((s: any) => typeof s === 'string' ? s : s.name)
  } catch (e) { console.warn('Failed to load sources', e) }
}

// Watchers
watch([filterSource, filterSort, filterMinScore, filterStatus], () => {
  currentPage.value = 1
  loadPapers()
})
watch(searchQuery, () => {
  if (_searchDebounce) clearTimeout(_searchDebounce)
  _searchDebounce = setTimeout(() => {
    currentPage.value = 1
    loadPapers()
  }, 350)
})
watch(currentPage, () => { loadPapers() })

onMounted(async () => {
  await loadAll()
  await loadSources()
  checkOnboarding()
  pollTimer = setInterval(() => {
    if (!document.hidden) loadPapers()
  }, 30000)
})

onUnmounted(() => {
  if (pollTimer) clearInterval(pollTimer)
  if (_searchDebounce) clearTimeout(_searchDebounce)
  if (_recsDebounce) clearTimeout(_recsDebounce)
})
</script>

<template>
  <div class="papers-panel">

    <!-- Header -->
    <div class="view-header">
      <div>
        <h1>PAPER DISCOVERY</h1>
        <p class="text-muted">Intelligent paper feed with AI-powered analysis</p>
      </div>
      <div class="header-actions">
        <div class="crawl-group">
          <label class="auto-analyze-toggle" title="爬取后自动分析">
            <input type="checkbox" v-model="autoAnalyze" />
            <span class="toggle-label">自动分析</span>
          </label>
          <input type="number" v-model.number="crawlLimit" min="5" max="100" step="5" class="crawl-limit-input" title="每次爬取数量" />
          <button class="btn-cyber btn-sm" :disabled="crawling || analyzing" @click="handleManualCrawl">
            <span class="material-symbols-outlined" :class="{ spinning: crawling || analyzing }">{{ crawling ? 'sync' : analyzing ? 'auto_awesome' : 'download' }}</span>
            {{ crawling ? 'CRAWLING...' : analyzing ? 'ANALYZING...' : 'CRAWL NOW' }}
          </button>
        </div>
        <button v-if="selectedCount > 0" class="btn-cyber btn-sm btn-secondary" @click="requestBatchAnalyze">
          <span class="material-symbols-outlined">auto_awesome</span> ANALYZE ({{ selectedCount }})
        </button>
      </div>
    </div>

    <!-- Crawl toast -->
    <Transition name="toast-fade">
      <div v-if="crawlToast" class="crawl-toast" :class="crawlToast.type">
        <span class="material-symbols-outlined">{{ crawlToast.type === 'success' ? 'check_circle' : 'info' }}</span>
        {{ crawlToast.message }}
      </div>
    </Transition>

    <!-- Stats bar -->
    <div class="stats-bar-v">
      <div class="stat">
        <span class="stat-value text-cyan">{{ totalPapers }}</span>
        <span class="stat-label">TOTAL</span>
      </div>
      <div class="stat">
        <span class="stat-value text-green">{{ stats.analyzed_count || 0 }}</span>
        <span class="stat-label">ANALYZED</span>
      </div>
      <div class="stat">
        <span class="stat-value">{{ stats.today_count || 0 }}</span>
        <span class="stat-label">TODAY</span>
      </div>
      <div class="stat">
        <span class="stat-value">{{ (stats.avg_score || 0).toFixed(1) }}</span>
        <span class="stat-label">AVG SCORE</span>
      </div>
    </div>

    <!-- For You Recommendations -->
    <div v-if="recs.length > 0" class="recs-section rounded-card">
      <div class="recs-header">
        <div class="recs-title">
          <span class="material-symbols-outlined text-cyan">auto_awesome</span>
          <h3>FOR YOU</h3>
          <span class="recs-badge">{{ recs.length }}</span>
        </div>
        <span class="text-muted recs-method">{{ recsMethod === '3-signal' ? 'AI + Preference + Semantic' : 'Score-based' }}</span>
      </div>
      <p v-if="recsMethod === 'score-only'" class="recs-hint">
        <span class="material-symbols-outlined">tips_and_updates</span>
        Mark papers as <strong>Favorite</strong> or <strong>Read</strong> to unlock personalized recommendations
      </p>
      <div class="recs-grid">
        <div
          v-for="paper in recs"
          :key="paper.id"
          class="rec-card"
          :class="getRecLevel(paper)"
          @click="openPaper(paper.id)"
        >
          <div class="rec-level-row">
            <span class="rec-level-badge" :class="getRecLevel(paper)">{{ getRecLabel(getRecLevel(paper)) }}</span>
            <span class="rec-composite">{{ ((paper.recommendation_score ?? 0) * 100).toFixed(0) }}</span>
          </div>
          <h4 class="rec-title">{{ paper.title }}</h4>
          <p class="rec-authors text-muted">
            {{ (Array.isArray(paper.authors) ? paper.authors : [paper.authors]).slice(0, 2).join(', ') }}{{ (Array.isArray(paper.authors) ? paper.authors.length : 1) > 2 ? ' et al.' : '' }}
          </p>
          <div v-if="paper.recommendation_signals" class="rec-signals">
            <div class="signal-row"><span class="signal-label">Score</span><div class="signal-bar-bg"><div class="signal-bar-fill analysis-fill" :style="{ width: (paper.recommendation_signals.analysis * 100) + '%' }"></div></div></div>
            <div class="signal-row"><span class="signal-label">Pref</span><div class="signal-bar-bg"><div class="signal-bar-fill pref-fill" :style="{ width: (paper.recommendation_signals.preference * 100) + '%' }"></div></div></div>
            <div class="signal-row"><span class="signal-label">Sim</span><div class="signal-bar-bg"><div class="signal-bar-fill specter-fill" :style="{ width: (paper.recommendation_signals.specter * 100) + '%' }"></div></div></div>
          </div>
          <div v-else-if="paper.score" class="rec-score-only">
            <span class="rec-score-num">{{ paper.score.toFixed(1) }}</span>
            <span class="text-muted">/10</span>
          </div>
        </div>
      </div>
    </div>

    <!-- Filter bar -->
    <div class="filter-bar rounded-card">
      <div class="search-row">
        <span class="material-symbols-outlined search-icon">search</span>
        <input
          v-model="searchQuery"
          type="text"
          class="search-input"
          placeholder="Search papers by title or author..."
        />
        <button v-if="searchQuery" class="btn-icon search-clear" @click="searchQuery = ''">
          <span class="material-symbols-outlined">close</span>
        </button>
      </div>
      <div class="filters-row">
        <div class="form-group">
          <label>Source</label>
          <select v-model="filterSource" class="filter-select">
            <option value="">All Sources</option>
            <option v-for="s in availableSources" :key="s" :value="s">{{ s }}</option>
          </select>
        </div>
        <div class="form-group">
          <label>Sort</label>
          <select v-model="filterSort" class="filter-select">
            <option value="newest">Newest</option>
            <option value="score_desc">Highest Score</option>
            <option value="score_asc">Lowest Score</option>
            <option value="citations">Most Cited</option>
          </select>
        </div>
        <div class="form-group">
          <label>Status</label>
          <select v-model="filterStatus" class="filter-select">
            <option value="">All Status</option>
            <option value="analyzed">Analyzed</option>
            <option value="pending">Pending</option>
            <option value="favorite">Favorites</option>
            <option value="read-later">Read Later</option>
            <option value="reading">Reading</option>
            <option value="read">Read</option>
            <option value="unread">Unread</option>
          </select>
        </div>
        <div class="form-group">
          <label>Score ≥</label>
          <input v-model.number="filterMinScore" type="number" min="0" max="10" step="0.5" class="filter-input" />
        </div>
      </div>
      <div class="topic-row">
        <div v-if="topicTags.length" class="topic-bar">
          <button v-for="tag in topicTags" :key="tag" class="topic-chip" :class="{ active: filterTopic === tag }" @click="setTopicFilter(tag)">{{ tag }}</button>
        </div>
        <label class="select-all-check">
          <input type="checkbox" :checked="selectAll" @change="toggleSelectAll" />
          <span class="text-muted">Select All</span>
        </label>
      </div>
    </div>

    <!-- Loading skeleton -->
    <div v-if="loading" class="paper-grid">
      <div v-for="i in 6" :key="'skel-' + i" class="skeleton-card">
        <div class="skel-badge"></div>
        <div class="skel-title"></div>
        <div class="skel-line w80"></div>
        <div class="skel-line w60"></div>
        <div class="skel-line w90"></div>
        <div class="skel-tags"><div class="skel-tag"></div><div class="skel-tag"></div><div class="skel-tag"></div></div>
        <div class="skel-footer"><div class="skel-score"></div><div class="skel-actions"></div></div>
      </div>
    </div>

    <!-- Error -->
    <HudCard v-else-if="error" class="center-state">
      <span class="material-symbols-outlined text-red" style="font-size: 48px;">error</span>
      <p>{{ error }}</p>
      <button class="btn-cyber btn-sm" @click="loadAll">RETRY</button>
    </HudCard>

    <!-- Papers grid -->
    <template v-else>
      <div v-if="papers.length === 0" class="empty-hint">
        <span class="material-symbols-outlined text-muted" style="font-size: 56px;">library_books</span>
        <p class="text-muted">No papers found. Try adjusting filters or run a crawl.</p>
        <button class="btn-cyber btn-sm" @click="handleManualCrawl">
          <span class="material-symbols-outlined">download</span> CRAWL NOW
        </button>
      </div>

      <div v-else class="paper-grid">
        <PaperCardEnhanced
          v-for="p in papers" :key="p.id" :paper="p" :selected="selectedIds.has(p.id)"
          @select="toggleSelect" @analyze="requestAnalyze" @favorite="handleFavorite"
          @dismiss="handleDismiss" @open="openPaper" @import-pdf="handleImportPdf"
          @set-status="handleSetStatus"
        />
      </div>

      <div v-if="totalPages > 1" class="pagination">
        <button class="btn-icon-sq btn-sm" :disabled="currentPage <= 1" @click="currentPage--">
          <span class="material-symbols-outlined">chevron_left</span>
        </button>
        <span class="page-info text-muted">{{ currentPage }} / {{ totalPages }}</span>
        <button class="btn-icon-sq btn-sm" :disabled="currentPage >= totalPages" @click="currentPage++">
          <span class="material-symbols-outlined">chevron_right</span>
        </button>
      </div>
    </template>

    <!-- Profile picker modal -->
    <ProfilePickerModal v-if="showProfilePicker" @select="onProfileSelected" @close="showProfilePicker = false" />

    <!-- Onboarding modal -->
    <Teleport to="body">
      <div v-if="showOnboarding" class="drawer-overlay" @click.self="showOnboarding = false">
        <div class="onboarding-panel">
          <div class="drawer-header">
            <h2>RESEARCH INTERESTS</h2>
            <button class="btn-icon" @click="showOnboarding = false">
              <span class="material-symbols-outlined">close</span>
            </button>
          </div>
          <p class="text-muted" style="padding: 0 20px;">Help us understand your research interests. Mark papers you find interesting.</p>
          <div class="onboarding-list">
            <div v-for="q in onboardingQuestions" :key="q.id" class="onboarding-item"
              :class="{ interested: onboardingAnswers[q.id] === true, 'not-interested': onboardingAnswers[q.id] === false }">
              <h4>{{ q.title }}</h4>
              <p class="text-muted" style="font-size: 0.8rem; margin: 4px 0 8px;">{{ (q.abstract || '').slice(0, 160) }}...</p>
              <div class="onboarding-actions">
                <button class="btn-cyber btn-sm" :class="{ 'btn-secondary': onboardingAnswers[q.id] === true }" @click="onboardingAnswers[q.id] = true">
                  <span class="material-symbols-outlined">thumb_up</span> Interested
                </button>
                <button class="btn-ghost btn-sm" :class="{ active: onboardingAnswers[q.id] === false }" @click="onboardingAnswers[q.id] = false">
                  <span class="material-symbols-outlined">thumb_down</span> Not for me
                </button>
              </div>
            </div>
          </div>
          <div style="padding: 16px 20px;">
            <button class="btn-cyber" style="width: 100%;" :disabled="onboardingLoading" @click="submitOnboardingAnswers">
              <span v-if="onboardingLoading" class="material-symbols-outlined spinning">sync</span>
              <span v-else class="material-symbols-outlined">check</span> DONE
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.papers-panel { max-width: 1400px; display: flex; flex-direction: column; gap: 16px; }
.view-header { display: flex; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 12px; }
.header-actions { display: flex; gap: 8px; flex-wrap: wrap; }

.filter-bar { padding: 16px 20px; }
.search-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  position: relative;
}
.search-icon {
  position: absolute;
  left: 12px;
  font-size: 20px;
  color: var(--c-text-muted, #94A3B8);
  pointer-events: none;
}
.search-input {
  flex: 1;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  color: var(--c-text-main);
  font-size: 0.88rem;
  padding: 10px 36px 10px 40px;
  border-radius: 8px;
  outline: none;
  transition: border-color 0.2s, box-shadow 0.2s;
  font-family: inherit;
}
.search-input:focus {
  border-color: var(--c-primary);
  box-shadow: 0 0 0 2px rgba(0, 242, 255, 0.08);
}
.search-input::placeholder { color: var(--c-text-muted, #94A3B8); opacity: 0.6; }
.search-clear {
  position: absolute;
  right: 8px;
  background: none;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  padding: 4px;
}
.search-clear .material-symbols-outlined { font-size: 18px; }
.filters-row { display: grid; grid-template-columns: 1fr 1fr 1fr auto; gap: 12px; align-items: end; }
.filter-select, .filter-input {
  background: var(--bg-card); border: 1px solid var(--c-border);
  color: var(--c-text-main); font-size: 0.82rem; padding: 8px 12px;
  border-radius: 6px; outline: none; transition: border-color 0.2s; width: 100%;
}
.filter-select:focus, .filter-input:focus { border-color: var(--c-primary); }
.filter-input { width: 70px; text-align: center; }
.topic-row { display: flex; align-items: center; gap: 10px; margin-top: 12px; }
.select-all-check { display: flex; align-items: center; gap: 6px; font-size: 0.8rem; cursor: pointer; margin-left: auto; white-space: nowrap; }
.select-all-check input { accent-color: var(--c-primary); }

.topic-bar { display: flex; flex-wrap: wrap; gap: 6px; flex: 1; }
.topic-chip {
  background: var(--c-primary-dim); border: 1px solid var(--c-border);
  color: var(--c-text-muted); font-size: 0.78rem; padding: 5px 14px;
  border-radius: 6px; cursor: pointer; transition: all 0.15s;
}
.topic-chip:hover { border-color: var(--c-primary); color: var(--c-primary); }
.topic-chip.active { background: var(--c-primary-dim); border-color: var(--c-primary); color: var(--c-primary); }

.paper-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; }
@media (max-width: 1200px) { .paper-grid { grid-template-columns: repeat(2, 1fr); } }
@media (max-width: 768px) {
  .paper-grid { grid-template-columns: 1fr; }
  .filters-row { grid-template-columns: 1fr; }
  .filter-input { width: 100%; }
  .select-all-check { margin-left: 0; }
  .view-header { flex-direction: column; }
}

.pagination { display: flex; align-items: center; justify-content: center; gap: 12px; padding: 12px 0; }
.page-info { font-size: 0.85rem; }

.loading-state { display: flex; flex-direction: column; align-items: center; gap: 12px; padding: 60px 0; }
.center-state { display: flex; flex-direction: column; align-items: center; gap: 12px; padding: 40px; text-align: center; }
.empty-hint { display: flex; flex-direction: column; align-items: center; gap: 12px; padding: 60px 0; text-align: center; }

/* Drawer & onboarding */
.drawer-overlay { position: fixed; inset: 0; background: rgba(0,0,0,0.5); z-index: 1000; display: flex; justify-content: flex-end; }
.drawer-header { display: flex; justify-content: space-between; align-items: center; padding: 16px 20px; border-bottom: 1px solid var(--border-base); }
.drawer-header h2 { font-size: 1rem; margin: 0; }

.onboarding-panel {
  position: fixed; top: 50%; left: 50%; transform: translate(-50%, -50%);
  width: 540px; max-width: 92vw; max-height: 85vh; background: var(--bg-main);
  border: 1px solid var(--border-base); border-radius: 12px; display: flex; flex-direction: column; overflow: hidden;
}
.onboarding-list { flex: 1; overflow-y: auto; padding: 12px 20px; display: flex; flex-direction: column; gap: 12px; }
.onboarding-item { padding: 14px; border: 1px solid var(--border-base); border-radius: 10px; transition: border-color 0.2s; }
.onboarding-item h4 { font-family: var(--font-serif, 'Merriweather', serif); font-size: 0.92rem; text-transform: none; letter-spacing: normal; line-height: 1.4; }
.onboarding-item.interested { border-color: var(--c-secondary); background: var(--c-primary-dim); }
.onboarding-item.not-interested { border-color: var(--border-base); opacity: 0.6; }
.onboarding-actions { display: flex; gap: 8px; }

.btn-icon { background: none; border: 1px solid transparent; color: var(--c-text-muted); cursor: pointer; padding: 4px; border-radius: 4px; display: flex; align-items: center; transition: color 0.15s; }
.btn-icon:hover { color: var(--c-primary); }

@keyframes skel-pulse { 0%, 100% { opacity: 0.12; } 50% { opacity: 0.22; } }
.skeleton-card { background: var(--bg-panel); border: 1px solid var(--border-base); border-radius: 12px; padding: 18px; display: flex; flex-direction: column; gap: 10px; }
.skeleton-card > * { background: var(--c-primary-dim); border-radius: 3px; animation: skel-pulse 1.6s ease-in-out infinite; }
.skel-badge { width: 80px; height: 18px; }
.skel-title { width: 90%; height: 20px; }
.skel-line { height: 12px; }
.skel-line.w80 { width: 80%; animation-delay: 0.1s; }
.skel-line.w60 { width: 60%; animation-delay: 0.2s; }
.skel-line.w90 { width: 90%; animation-delay: 0.3s; }
.skel-tags { display: flex; gap: 6px; }
.skel-tag { width: 52px; height: 18px; border-radius: 2px; animation-delay: 0.15s; }
.skel-footer { display: flex; justify-content: space-between; align-items: center; }
.skel-score { width: 40px; height: 28px; border-radius: 4px; }
.skel-actions { width: 120px; height: 28px; border-radius: 4px; animation-delay: 0.2s; }

/* Crawl group */
.crawl-group { display: flex; align-items: center; gap: 6px; }
.crawl-limit-input {
  width: 52px; padding: 4px 6px; text-align: center; font-size: 0.8rem;
  background: var(--bg-panel); color: var(--c-text); border: 1px solid var(--c-border);
  border-radius: 6px; outline: none; font-family: var(--font-mono, monospace);
}
.crawl-limit-input:focus { border-color: var(--c-primary); }
.auto-analyze-toggle {
  display: flex; align-items: center; gap: 4px; cursor: pointer; font-size: 0.78rem;
  color: var(--c-text-secondary); user-select: none; white-space: nowrap;
}
.auto-analyze-toggle input[type="checkbox"] {
  accent-color: var(--c-primary); width: 14px; height: 14px; cursor: pointer;
}
.auto-analyze-toggle .toggle-label { opacity: 0.8; }

/* Crawl toast */
.crawl-toast {
  display: flex; align-items: center; gap: 8px;
  padding: 10px 16px; border-radius: 8px; font-size: 0.84rem;
  border: 1px solid var(--c-border);
  background: var(--bg-panel);
}
.crawl-toast.success { border-color: var(--c-secondary); color: var(--c-secondary); }
.crawl-toast.info { border-color: var(--c-primary); color: var(--c-text-muted); }
.crawl-toast .material-symbols-outlined { font-size: 18px; }

.toast-fade-enter-active, .toast-fade-leave-active { transition: opacity 0.3s, transform 0.3s; }
.toast-fade-enter-from, .toast-fade-leave-to { opacity: 0; transform: translateY(-8px); }

@keyframes spinning { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
.spinning { animation: spinning 1s linear infinite; }

/* ==================== For You Recommendations ==================== */
.recs-section { padding: 16px 20px; }

.recs-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
.recs-title { display: flex; align-items: center; gap: 8px; }
.recs-title h3 { font-size: 1rem; letter-spacing: 2px; margin: 0; }
.recs-title .material-symbols-outlined { font-size: 20px; }
.recs-badge {
  display: inline-flex; align-items: center; justify-content: center;
  width: 20px; height: 20px; border-radius: 50%;
  background: var(--c-primary-dim); color: var(--c-primary);
  font-size: 0.7rem; font-weight: 600;
}
.recs-method { font-size: 0.72rem; letter-spacing: 0.5px; }
.recs-hint {
  display: flex; align-items: center; gap: 6px;
  font-size: 0.78rem; color: var(--c-text-muted); margin: 0 0 10px;
  padding: 8px 12px; border-radius: 6px;
  background: rgba(0, 242, 255, 0.04); border: 1px dashed rgba(0, 242, 255, 0.15);
}
.recs-hint .material-symbols-outlined { font-size: 16px; color: var(--c-primary); }
.recs-hint strong { color: var(--c-primary); font-weight: 600; }
.recs-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 10px; }

.rec-card {
  padding: 12px; background: var(--bg-card); border: 1px solid var(--c-border);
  border-radius: 8px; cursor: pointer; transition: all 0.2s;
  display: flex; flex-direction: column; gap: 6px;
}
.rec-card:hover { border-color: var(--c-primary); box-shadow: 0 0 12px rgba(0, 200, 255, 0.06); transform: translateY(-1px); }
.rec-card.must_read { border-left: 3px solid var(--c-secondary); }
.rec-card.recommended { border-left: 3px solid var(--c-primary); }

.rec-level-row { display: flex; justify-content: space-between; align-items: center; }
.rec-level-badge {
  padding: 1px 6px; font-size: 0.58rem; font-weight: 700;
  letter-spacing: 0.5px; text-transform: uppercase; border-radius: 3px;
}
.rec-level-badge.must_read { background: var(--c-secondary); color: #000; }
.rec-level-badge.recommended { background: var(--c-primary); color: var(--bg-main); }
.rec-level-badge.optional { background: var(--c-primary-dim); color: var(--c-text-muted); }
.rec-composite { font-size: 0.68rem; font-weight: 700; color: var(--c-primary); font-family: var(--font-mono, monospace); }

.rec-title {
  font-family: var(--font-serif, 'Merriweather', serif); font-size: 0.85rem; font-weight: 400;
  line-height: 1.3; text-transform: none; letter-spacing: 0; margin: 0;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
}
.rec-authors { font-size: 0.72rem; margin: 0; }

.rec-signals { display: flex; flex-direction: column; gap: 3px; margin-top: auto; }
.signal-row { display: flex; align-items: center; gap: 5px; }
.signal-label { font-size: 0.58rem; color: var(--c-text-muted); width: 30px; text-transform: uppercase; letter-spacing: 0.3px; }
.signal-bar-bg { flex: 1; height: 3px; background: var(--c-primary-dim); border-radius: 1.5px; overflow: hidden; }
.signal-bar-fill { height: 100%; border-radius: 1.5px; transition: width 0.4s ease; }
.analysis-fill { background: var(--c-primary); }
.pref-fill { background: var(--c-secondary); }
.specter-fill { background: #a78bfa; }

.rec-score-only { margin-top: auto; display: flex; align-items: baseline; gap: 2px; }
.rec-score-num { font-size: 1.1rem; font-weight: 700; color: var(--c-primary); font-family: var(--font-mono, monospace); }
</style>
