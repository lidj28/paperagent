<script setup lang="ts">
import { computed, onActivated, onDeactivated, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  getRecommendations,
  importToPdfReader,
  recordInteraction,
  toggleFavorite,
  updateReadingStatus,
  type Paper,
  type ReadingStatus,
  type RecommendedPaper,
} from '@/api/paperFeed'
import { useToast } from '@/composables/useToast'
import ResearchFocus from '../research/ResearchFocus.vue'
import PaperPreview from './PaperPreview.vue'
import { asList, failureReason, readingLabels, sourceName } from './discoveryState'

const router = useRouter()
const route = useRoute()
const toast = useToast()
const panel = ref<HTMLElement>()
const focus = ref<InstanceType<typeof ResearchFocus>>()
const papers = ref<RecommendedPaper[]>([])
const selectedId = ref('')
const current = computed(() => papers.value.find(p => p.id === selectedId.value))
const total = ref(0)
const loading = ref(false)
const working = ref(false)
const error = ref('')
const compact = ref(false)
const showPreview = ref(false)
const projectOnly = computed(() => route.query.matched === '1')
const direction = computed(() => typeof route.query.direction === 'string' ? route.query.direction : undefined)
const directionLabel = ref('')
let visible = false
let requestId = 0
let observer: ResizeObserver | undefined

async function refresh() {
  if (!visible) return
  const ticket = ++requestId
  loading.value = true
  error.value = ''
  try {
    const result = await getRecommendations(30, projectOnly.value, direction.value)
    if (ticket !== requestId) return
    papers.value = result.papers
    directionLabel.value = result.direction_label || ''
    total.value = result.total
    if (!current.value) {
      selectedId.value = papers.value[0]?.id || ''
      showPreview.value = false
    }
  } catch (err) {
    if (ticket !== requestId) return
    papers.value = []
    total.value = 0
    error.value = failureReason(err)
  } finally {
    if (ticket === requestId) loading.value = false
  }
}

function changeFocus(only: boolean) {
  if (only === projectOnly.value) return refresh()
  void router.replace({ query: { ...route.query, matched: only ? '1' : undefined } })
}
function choose(paper: Paper) {
  selectedId.value = paper.id
  showPreview.value = true
}
function recorded() {
  void focus.value?.reload()
  void refresh()
}

async function act(paper: Paper, action: ReadingStatus | 'unfavorite' | 'pdf' | 'dismiss') {
  if (working.value) return
  working.value = true
  try {
    if (action === 'pdf') {
      const result = await importToPdfReader(paper.id)
      if (!result.session_id) throw new Error('无法打开这篇论文的 PDF')
      await router.push({ name: 'pdfSession', params: { sessionId: result.session_id } })
      return
    }
    if (action === 'dismiss') await recordInteraction(paper.id, 'dismiss')
    else if (action === 'unfavorite') await toggleFavorite(paper.id)
    else await updateReadingStatus(paper.id, action)
    await refresh()
  } catch (err) {
    toast.error(failureReason(err))
  } finally {
    working.value = false
  }
}

watch([projectOnly, direction], () => {
  if (route.query.tab !== 'recommended') return
  directionLabel.value = ''
  showPreview.value = false
  void refresh()
})
onActivated(() => {
  visible = true
  observer = new ResizeObserver(([entry]) => { compact.value = entry.contentRect.width < 760 })
  if (panel.value) observer.observe(panel.value)
  void refresh()
})
onDeactivated(() => {
  visible = false
  ++requestId
  observer?.disconnect()
})
function labelFor(p: RecommendedPaper) {
  if (p.recommendation_basis === 'research' && p.research_match?.kind === 'automatic') return '方向线索'
  if (p.recommendation_basis === 'research') return '课题线索'
  if (p.evidence_short) return '依据不足'
  if (p.is_analyzed) return p.score > 0 ? p.score.toFixed(1) + ' 分' : '已有报告'
  if (!p.triage || p.triage.failed) return '未分析'
  return p.triage.worth_reading ? '值得深读' : '暂缓'
}
function authors(p: Paper) {
  const names = asList(p.authors)
  return names.slice(0, 3).join(', ') + (names.length > 3 ? ' 等' : '')
}
</script>

<template>
  <div ref="panel" class="discovery">
    <div class="pw-split" :class="{ compact, 'show-preview': compact && showPreview && current }">
      <section class="pw-browser" aria-label="论文列表">
        <div class="pw-between pw-rec-head">
          <div>
            <h2 class="pw-inline">
              推荐阅读 <small>{{ total }} 篇</small>
            </h2>
            <p>结合研究方向、论文分析和阅读偏好</p>
          </div>
          <router-link class="pw-link" :to="{ name: 'papers', query: { tab: 'research' } }">我的研究</router-link>
        </div>
        <div v-if="direction" class="pw-between direction-summary">
          <span>{{ directionLabel || (loading ? '正在匹配方向…' : '方向已更新') }}</span>
          <router-link
            class="pw-link"
            :to="{ name: 'papers', query: { tab: 'research', view: 'automatic', interest: direction } }"
            >返回自动方向</router-link
          >
        </div>
        <ResearchFocus v-else ref="focus" :only="projectOnly" @changed="changeFocus" />
        <div class="pw-list" :aria-busy="loading">
          <div v-if="error" class="pw-empty">
            <span class="material-symbols-outlined">cloud_off</span><strong>论文加载失败</strong
            ><span>{{ error }}</span>
            <button class="pw-btn" @click="refresh">重新加载</button>
          </div>
          <div v-else-if="loading && !papers.length" class="pw-empty">正在读取论文…</div>
          <div v-else-if="!papers.length" class="pw-empty">
            <span class="material-symbols-outlined">auto_awesome</span>
            <strong>还没有合适的推荐</strong>
            <span v-if="direction"
              >这个方向暂时没有匹配的未读论文。可以返回自动方向查看其他研究线索。</span
            >
            <span v-else-if="projectOnly"
              >暂无匹配论文。可以调整研究方向，或取消仅看匹配。</span
            >
            <span v-else>在论文库阅读、记笔记或分析论文，也可以先设置研究课题。</span>
            <router-link class="pw-btn" :to="{ name: 'papers' }">进入论文库</router-link>
          </div>
          <div
            v-for="p in papers"
            :key="p.id"
            data-paper-row
            class="pw-row"
            :class="{ current: p.id === selectedId && !compact }"
          >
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
              <span v-if="p.recommendation_reasons" class="pw-explanation">{{
                p.research_match ? p.recommendation_reasons[1] || p.recommendation_reasons[0] : p.recommendation_reasons[0]
              }}</span>
            </button>
          </div>
        </div>
        <div class="pw-between pw-pagination">
          <span>{{ total > papers.length ? '显示前 ' + papers.length + ' 篇，共 ' : '' }}{{ total }} 篇</span>
          <button class="pw-icon" aria-label="刷新论文" :disabled="loading" @click="refresh">
            <span class="material-symbols-outlined">refresh</span>
          </button>
        </div>
      </section>
      <PaperPreview
        v-if="current && (!compact || showPreview)"
        :paper="current"
        :compact="compact"
        :working="working || loading"
        @close="showPreview = false"
        @details="router.push({ name: 'paperAnalysis', params: { paperId: current.id } })"
        @pdf="act(current, 'pdf')"
        @recorded="recorded"
        @status="(value) => current && act(current, value)"
        @dismiss="act(current, 'dismiss')"
      />
      <div v-else-if="!compact" class="pw-empty pw-placeholder">
        <span class="material-symbols-outlined">article</span>选择一篇论文查看摘要和分析
      </div>
    </div>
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
