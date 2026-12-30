<script setup lang="ts">
import { computed, onActivated, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import type { BatchKind, JobRequest, RetryPart } from '@/api/discovery'
import type { Paper, ReadingStatus, RecommendedPaper } from '@/api/paperFeed'
import ResearchFocus from '../research/ResearchFocus.vue'
import {
  asList,
  isRunning,
  jobNames,
  newFilters,
  readingLabels,
  sourceName,
  stages,
} from './discoveryState'
import { usePaperJobs } from './usePaperJobs'
import { usePaperLibrary } from './usePaperLibrary'
import BatchDialog from './BatchDialog.vue'
import CollectionDialog from './CollectionDialog.vue'
import JobDialog from './JobDialog.vue'
import LibraryFiltersDialog from './LibraryFiltersDialog.vue'
import PaperPreview from './PaperPreview.vue'
import ReadingPreferencesDialog from './ReadingPreferencesDialog.vue'
import './discovery.css'

const props = defineProps<{ recommended: boolean }>()
const emit = defineEmits<{ library: []; running: [value: boolean] }>()
const router = useRouter()
const focus = ref<InstanceType<typeof ResearchFocus>>()
const {
  papers,
  projectOnly,
  direction,
  directionLabel,
  changeFocus,
  current,
  selection,
  selectedId,
  filters,
  stats,
  search,
  loading,
  error,
  total,
  page,
  pages,
  checked,
  allChecked,
  list,
  showPreview,
  compact,
  working,
  advanced,
  filtered,
  choose,
  toggle,
  togglePage,
  refresh,
  changePage,
  stage,
  apply,
  reset,
  details,
  act,
} = usePaperLibrary(() => props.recommended)
const {
  jobs,
  detail,
  active,
  busy,
  model,
  offline,
  error: jobError,
  submit,
  stop,
  load,
  updateModel,
} = usePaperJobs(refresh)
const dialog = ref<'' | 'collect' | BatchKind | 'jobs' | 'filters' | 'prefs'>('')
const candidates = ref<Paper[]>([])
const topics = computed(() => stats.value.trending_topics?.map((t) => t.name) || [])
const draft = computed(() => ({
  ...filters,
  triage: filters.stage === 'pending' || filters.stage === 'worth' ? filters.stage : filters.triage,
  analyzed:
    filters.stage === 'reports'
      ? ('true' as const)
      : filters.stage === 'worth'
        ? ('false' as const)
        : filters.analyzed,
  reading: filters.stage === 'later' ? 'read-later' : filters.reading,
}))
const progress = computed(() => {
  const j = active.value
  if (!j) return ''
  if (j.status === 'stopping') return '正在停止后续任务'
  if (j.phase === 'collect')
    return (
      '正在采集 · ' +
      sourceName(j.sources.find((s) => s.status === 'running')?.source || '') +
      ' · 已新增 ' +
      j.counts.total +
      ' 篇'
    )
  const done = (j.counts.done || 0) + (j.counts.failed || 0) + (j.counts.skipped || 0)
  return (j.phase === 'triage' ? '批量快筛' : '批量深读') + ' · ' + done + ' / ' + j.counts.total
})
function present(name: typeof dialog.value) {
  jobError.value = ''
  dialog.value = name
  if (name === 'jobs') void load(active.value?.id, true)
  if (['deep', 'triage', 'collect'].includes(name)) void updateModel()
}
function batch(kind: BatchKind, single?: Paper) {
  candidates.value = single ? [single] : [...selection.values()]
  if (candidates.value.length) present(kind)
}
async function launch(request: JobRequest | string, part?: RetryPart) {
  if (await submit(request, part)) {
    selection.clear()
    dialog.value = 'jobs'
  }
}
function scope(value: {
  jobId?: string
  topic?: string
  subscriptionId?: string
  subscriptionName?: string
}) {
  dialog.value = ''
  showPreview.value = false
  search.value = ''
  Object.assign(filters, newFilters(), value)
  if (props.recommended) emit('library')
}
function openItem(id: string, runId?: string) {
  dialog.value = ''
  void details(id, runId)
}
function clearSubscription() {
  filters.subscriptionId = ''
  filters.subscriptionName = ''
}
function onPreferencesSaved() {
  dialog.value = ''
  refresh()
}
function recorded() {
  if (!props.recommended) return
  void focus.value?.reload()
  changeFocus(projectOnly.value)
}
function labelFor(p: RecommendedPaper) {
  if (p.recommendation_basis === 'research' && p.research_match?.kind === 'automatic') return '方向线索'
  if (p.recommendation_basis === 'research') return '课题线索'
  if (p.evidence_short) return '依据不足'
  if (p.is_analyzed) return p.score > 0 ? p.score.toFixed(1) + ' 分' : '已有报告'
  if (!p.triage || p.triage.failed) return '待快筛'
  return p.triage.worth_reading ? '值得深读' : '暂缓'
}
function authors(p: Paper) {
  const names = asList(p.authors)
  return names.slice(0, 3).join(', ') + (names.length > 3 ? ' 等' : '')
}
watch(active, (j) => emit('running', isRunning(j)), { immediate: true })
let first = true
onActivated(() => {
  if (!first) {
    // Another view can switch projects or change the list while this tab is cached.
    // A saved batch selection must not be submitted for the refreshed shortlist.
    if (props.recommended) selection.clear()
    refresh()
    void load(undefined, true)
    void updateModel()
  }
  first = false
})
defineExpose({
  collect: () => present('collect'),
  history: () => present('jobs'),
  subscription: (subscriptionId: string, subscriptionName: string) =>
    scope({ subscriptionId, subscriptionName }),
})
</script>

<template>
  <div class="discovery">
    <button v-if="active || offline" class="pw-task" aria-label="查看任务进度" @click="present('jobs')">
      <span class="material-symbols-outlined" aria-hidden="true">{{
        offline ? 'cloud_off' : 'pending'
      }}</span>
      {{ offline ? '暂时无法同步任务，点击重试' : progress }}
      <span class="material-symbols-outlined" aria-hidden="true">chevron_right</span>
    </button>
    <div class="pw-split" :class="{ compact, 'show-preview': compact && showPreview && current }">
      <section class="pw-browser" aria-label="论文列表">
        <div v-if="recommended" class="pw-between pw-rec-head">
          <div>
            <h2 class="pw-inline">
              推荐阅读 <small>{{ total }} 篇</small>
            </h2>
            <p>结合研究方向、论文分析和阅读偏好</p>
          </div>
          <button class="pw-btn" @click="present('prefs')">阅读偏好</button>
        </div>
        <div v-if="recommended && direction" class="pw-between direction-summary">
          <span>{{ directionLabel || (loading ? '正在匹配方向…' : '方向已更新') }}</span>
          <router-link
            class="pw-link"
            :to="{ name: 'papers', query: { tab: 'research', view: 'automatic', interest: direction } }"
            >返回自动方向</router-link
          >
        </div>
        <ResearchFocus v-else-if="recommended" ref="focus" :only="projectOnly" @changed="changeFocus" />
        <template v-else>
          <div class="pw-toolbar">
            <label class="pw-search">
              <span class="material-symbols-outlined" aria-hidden="true">search</span>
              <input
                type="search"
                v-model="search"
                aria-label="搜索论文"
                placeholder="搜索标题、作者或摘要"
              />
            </label>
            <select v-model="filters.source" aria-label="论文来源">
              <option value="">全部来源</option>
              <option v-for="(n, key) in stats.sources" :key="key" :value="key">
                {{ sourceName(String(key)) }} ({{ n }})
              </option>
            </select>
            <select v-model="filters.sort" aria-label="论文排序">
              <option value="newest">最近入库</option>
              <option value="published">最新发表</option>
              <option value="score_desc">评分从高到低</option>
              <option value="score_asc">评分从低到高</option>
              <option value="citations">被引次数</option>
            </select>
            <button class="pw-btn" :class="{ marked: advanced }" @click="present('filters')">
              <span class="material-symbols-outlined" aria-hidden="true">tune</span>筛选{{
                advanced ? ' · ' + advanced : ''
              }}
            </button>
          </div>
          <div class="pw-stages">
            <button
              v-for="[key, label, field] in stages"
              :key="key"
              :class="{ chosen: filters.stage === key }"
              :aria-pressed="filters.stage === key"
              @click="stage(key)"
            >
              {{ label }}<span v-if="stats[field] != null" title="全库数量">{{ stats[field] }}</span>
            </button>
          </div>
          <div v-if="filters.jobId || filters.subscriptionId || advanced" class="pw-chips">
            <button
              v-if="filters.subscriptionId"
              class="pw-chip"
              aria-label="清除订阅筛选"
              @click="clearSubscription"
            >
              订阅 · {{ filters.subscriptionName || '订阅论文' }} ×
            </button>
            <button
              v-if="filters.jobId"
              class="pw-chip"
              aria-label="清除批次"
              @click="filters.jobId = ''"
            >
              本批论文 ×
            </button>
            <button v-if="filters.topic" class="pw-chip" @click="filters.topic = ''">
              {{ filters.topic }} ×
            </button>
            <button v-if="filters.reading" class="pw-chip" @click="filters.reading = ''">
              {{ readingLabels[filters.reading as ReadingStatus] }} ×
            </button>
            <button v-if="filters.triage" class="pw-chip" @click="filters.triage = ''">
              {{ { worth: '建议深读', skip: '建议暂缓', pending: '未快筛' }[filters.triage] }} ×
            </button>
            <button v-if="filters.analyzed" class="pw-chip" @click="filters.analyzed = ''">
              {{ filters.analyzed === 'true' ? '已分析' : '未分析' }} ×
            </button>
            <button
              v-if="filters.from || filters.to"
              class="pw-chip"
              @click="filters.from = filters.to = ''"
            >
              {{ filters.from || '不限' }} 至 {{ filters.to || '不限' }} ×
            </button>
            <button v-if="filters.minScore" class="pw-chip" @click="filters.minScore = 0">
              评分 ≥ {{ filters.minScore }} ×
            </button>
            <button v-if="filters.pdfOnly" class="pw-chip" @click="filters.pdfOnly = false">
              含 PDF ×
            </button>
          </div>
        </template>
        <div class="pw-selection pw-between" :class="{ selected: selection.size }">
          <div class="pw-inline">
            <label class="pw-check">
              <input
                type="checkbox"
                aria-label="选择本页"
                :checked="allChecked"
                :indeterminate="!!checked && !allChecked"
                :disabled="!papers.length || loading"
                @change="togglePage"
              />
              {{ selection.size ? '已选 ' + selection.size + ' 篇' : '本页全选' }}
            </label>
            <button v-if="selection.size" class="pw-link" @click="selection.clear()">清空</button>
          </div>
          <div class="pw-inline">
            <button
              v-for="kind in ['triage', 'deep'] as const"
              :key="kind"
              class="pw-btn small"
              :aria-label="jobNames[kind]"
              :disabled="!selection.size || !!active || loading || busy"
              @click="batch(kind)"
            >
              <span class="material-symbols-outlined" aria-hidden="true">{{
                kind === 'triage' ? 'filter_alt' : 'biotech'
              }}</span
              >{{ jobNames[kind] }}
            </button>
          </div>
        </div>
        <div ref="list" class="pw-list" :aria-busy="loading">
          <div v-if="error" class="pw-empty">
            <span class="material-symbols-outlined">cloud_off</span><strong>论文加载失败</strong
            ><span>{{ error }}</span>
            <button class="pw-btn" @click="refresh">重新加载</button>
          </div>
          <div v-else-if="loading && !papers.length" class="pw-empty">正在读取论文…</div>
          <div v-else-if="!papers.length" class="pw-empty">
            <span class="material-symbols-outlined">{{
              recommended ? 'auto_awesome' : 'library_books'
            }}</span>
            <strong>{{
              recommended ? '还没有合适的推荐' : filtered ? '没有符合条件的论文' : '采集第一批论文'
            }}</strong>
            <span v-if="recommended && direction"
              >这个方向暂时没有匹配的未读论文。可以返回自动方向查看其他研究线索。</span
            >
            <span v-else-if="recommended && projectOnly"
              >暂无匹配论文。可以调整研究方向，或取消仅看匹配。</span
            >
            <span v-else-if="recommended">在论文库选几篇做快筛，或设置研究课题匹配新论文。</span>
            <span v-else-if="!filtered">设置来源和关键词，先收录标题与摘要。</span>
            <button v-if="recommended" class="pw-btn" @click="emit('library')">进入论文库</button>
            <button v-else-if="filtered" class="pw-btn" @click="reset">重置筛选</button>
            <button v-else class="pw-btn" @click="present('collect')">设置采集范围</button>
          </div>
          <div
            v-for="p in papers"
            :key="p.id"
            data-paper-row
            class="pw-row"
            :class="{ current: p.id === selectedId && !compact, selected: selection.has(p.id) }"
          >
            <input
              type="checkbox"
              :checked="selection.has(p.id)"
              :aria-label="'选择 ' + p.title"
              @change="toggle(p)"
            />
            <button class="pw-paper" :aria-pressed="p.id === selectedId" @click="choose(p)">
              <span class="pw-meta">
                <b>{{ sourceName(p.source) }}</b>
                <span v-if="p.published_date">{{ p.published_date.slice(0, 10) }}</span>
                <span v-if="p.reading_status && p.reading_status !== 'unread'" class="pw-state">{{
                  readingLabels[p.reading_status as ReadingStatus]
                }}</span>
                <span
                  class="pw-verdict"
                  :class="{ score: p.is_analyzed, worth: !p.is_analyzed && p.triage?.worth_reading }"
                  >{{ labelFor(p) }}</span
                >
              </span>
              <strong>{{ p.title }}</strong>
              <span class="pw-author">
                <span>{{ authors(p) || '作者未提供' }}</span>
                <small v-if="asList(p.topics).length">{{
                  asList(p.topics).slice(0, 2).join(' · ')
                }}</small>
              </span>
              <span v-if="recommended && p.recommendation_reasons" class="pw-explanation">{{
                p.research_match ? p.recommendation_reasons[1] : p.recommendation_reasons[0]
              }}</span>
            </button>
          </div>
        </div>
        <div class="pw-between pw-pagination">
          <div class="pw-inline">
            <span>{{ total }} 篇{{ filtered && !recommended ? '符合条件' : '' }}</span>
            <button v-if="!recommended && filtered" class="pw-link" @click="reset">重置</button>
            <button class="pw-icon" aria-label="刷新论文" :disabled="loading" @click="refresh">
              <span class="material-symbols-outlined">refresh</span>
            </button>
          </div>
          <div v-if="!recommended" class="pw-inline">
            <button
              class="pw-icon"
              aria-label="上一页"
              :disabled="loading || page === 1"
              @click="changePage(page - 1)"
            >
              <span class="material-symbols-outlined">chevron_left</span>
            </button>
            <span>{{ page }} / {{ pages }}</span>
            <button
              class="pw-icon"
              aria-label="下一页"
              :disabled="loading || page === pages"
              @click="changePage(page + 1)"
            >
              <span class="material-symbols-outlined">chevron_right</span>
            </button>
          </div>
        </div>
      </section>
      <PaperPreview
        v-if="current && (!compact || showPreview)"
        :paper="current"
        :compact="compact"
        :working="!!working"
        :blocked="!!active || busy"
        @close="showPreview = false"
        @details="details(current.id)"
        @run="router.push({ name: 'analysisRun', params: { paperId: current.id } })"
        @topic="(tag) => scope({ topic: tag })"
        @pdf="act(current, 'pdf')"
        @recorded="recorded"
        @status="(value) => act(current, value)"
        @dismiss="act(current, 'dismiss')"
        @triage="batch('triage', current)"
      />
      <div v-else-if="!compact" class="pw-empty pw-placeholder">
        <span class="material-symbols-outlined">article</span>选择一篇论文查看摘要和分析
      </div>
    </div>
    <CollectionDialog
      v-if="dialog === 'collect'"
      :busy="busy"
      :error="jobError"
      :model="model"
      @submit="(plan, auto) => launch({ kind: 'collect', plan, auto_triage: auto })"
      @close="dialog = ''"
    />
    <BatchDialog
      v-if="dialog === 'triage' || dialog === 'deep'"
      :busy="busy"
      :error="jobError"
      :model="model"
      :kind="dialog"
      :papers="candidates"
      @submit="launch"
      @close="dialog = ''"
    />
    <JobDialog
      v-if="dialog === 'jobs'"
      :busy="busy"
      :job="detail"
      :active="active"
      :jobs="jobs"
      :error="jobError"
      :offline="offline"
      @select="(id) => load(id, true)"
      @stop="stop"
      @retry="launch"
      @close="dialog = ''"
      @scope="(id) => scope({ jobId: id })"
      @open="openItem"
    />
    <LibraryFiltersDialog
      v-if="dialog === 'filters'"
      :topics="topics"
      :filters="draft"
      @apply="
        (f) => {
          apply(f)
          dialog = ''
        }
      "
      @close="dialog = ''"
    />
    <ReadingPreferencesDialog
      v-if="dialog === 'prefs'"
      @close="dialog = ''"
      @saved="onPreferencesSaved"
    />
  </div>
</template>

<style scoped>
.direction-summary {
  gap: 12px;
  padding: 0 18px 12px;
  font-size: 13px;
}
.direction-summary span {
  font-weight: 600;
  overflow-wrap: anywhere;
}
.direction-summary a {
  flex-shrink: 0;
}
</style>
