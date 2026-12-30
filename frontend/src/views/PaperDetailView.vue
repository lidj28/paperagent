<script setup lang="ts">
/**
 * 论文详情页
 *
 * 取代旧的 PaperAnalysisView —— 那一版把五阶段管线的中间产物（ReadingNote /
 * TechnicalAnalysis / CriticReport / Recommendation）摊开来渲染，管线删掉后
 * 那些块永远是空的。
 *
 * 现在这里只做「这篇论文是什么 + 我们对它知道什么」：
 * 元数据、摘要、快筛结论、最近一次深读的报告摘要、相似论文、我的评价。
 * 分析过程本身在运行中心（/papers/:id/run），报告全文与逐条证据也在那边看。
 */
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { canRead, failureReason } from '@/components/workspace/discoveryState'
import { useToast } from '@/composables/useToast'
import HudCard from '@/components/common/HudCard.vue'
import MarkdownRenderer from '@/components/chat/MarkdownRenderer.vue'
import ResearchEditor from '@/components/research/ResearchEditor.vue'
import {
  getPaper,
  getSimilarPapers,
  getCitationGraph,
  getPaperUserState,
  updateUserState,
  recordInteraction,
  importToPdfReader,
  type Paper,
} from '@/api/paperFeed'
import {
  getPaperReport,
  anchorPage,
  findingKindMeta,
  isSubstantiveKind,
  type AnalysisFinding,
  type AnalysisReport,
} from '@/api/analysis'

const route = useRoute()
const router = useRouter()
const toast = useToast()
const opening = ref(false)
const loadingRelated = ref(false)
const relatedHint = ref('')
const httpLink = (value?: string) => value && /^https?:\/\//i.test(value) ? value : undefined
const paperId = computed(() => route.params.paperId as string)

// ── State ──

const loading = ref(true)
const error = ref<string | null>(null)

const paper = ref<Paper | null>(null)
const savingMemory = ref(false)
const similarPapers = ref<any[]>([])
const citationData = ref<any>(null)

const report = ref<AnalysisReport | null>(null)
const findings = ref<AnalysisFinding[]>([])
const reportRunId = ref<string | null>(null)

// 我的评价
const userRating = ref(0)
const userNote = ref('')
const savingFeedback = ref(false)
const feedbackHint = ref('')

const DIMENSIONS: Array<{ key: string; label: string }> = [
  { key: 'innovation', label: '创新性' },
  { key: 'rigor', label: '严谨性' },
  { key: 'clarity', label: '清晰度' },
  { key: 'impact', label: '影响力' },
  { key: 'practicality', label: '实用性' },
]

// ── Computed ──

const authors = computed(() => {
  if (!paper.value) return ''
  const raw = paper.value.authors
  return Array.isArray(raw) ? raw.join(', ') : raw || ''
})

const topics = computed(() => {
  if (!paper.value) return []
  const raw = paper.value.topics
  return Array.isArray(raw) ? raw : (raw || '').split(',').map((s: string) => s.trim()).filter(Boolean)
})

const triage = computed(() => paper.value?.triage || null)

const scores = computed(() => {
  const raw = (report.value?.scores || {}) as Record<string, any>
  return DIMENSIONS.map(d => ({
    ...d,
    score: typeof raw[d.key]?.score === 'number' ? (raw[d.key].score as number) : null,
    reasoning: raw[d.key]?.reasoning || '',
  }))
})

/** 总分只由有证据的维度决定；拿不到证据的维度是 null，不能当 0 拉低均值 */
const overallScore = computed(() => {
  if (report.value?.legacy) return paper.value && paper.value.score > 0 ? paper.value.score : null
  const vals = scores.value.map(s => s.score).filter((v): v is number => v !== null)
  if (!vals.length) return null
  return vals.reduce((a, b) => a + b, 0) / vals.length
})

const anchoredCount = computed(() => findings.value.filter(f => f.anchors?.length).length)

const substantiveCount = computed(
  () => findings.value.filter(f => f.is_substantive ?? isSubstantiveKind(f.kind)).length
)

// 依据不足的报告在运行中心会挂横幅；这里是同一份报告的另一个入口，
// 不把这条一起带过来就等于换个页面看它就变可信了
const substance = computed(() => report.value?.substance || null)
const substanceShort = computed(() => substance.value?.sufficient === false)

const citationCount = computed(() => citationData.value?.citationCount ?? paper.value?.citation_count ?? 0)
const fwci = computed(() => citationData.value?.fwci ?? null)
const influentialCount = computed(() => citationData.value?.influentialCitationCount ?? null)

// ── Data loading ──

let generation = 0
async function loadAll() {
  const id = paperId.value
  const current = ++generation
  loading.value = true
  error.value = null
  report.value = null
  findings.value = []
  reportRunId.value = null
  userRating.value = 0
  userNote.value = ''
  feedbackHint.value = ''
  similarPapers.value = []
  citationData.value = null
  loadingRelated.value = false
  relatedHint.value = ''
  try {
    const p = await getPaper(id)
    if (current !== generation) return
    paper.value = p
    void recordInteraction(id, 'view').catch(() => {})
    const [latest, user] = await Promise.all([
      p.is_analyzed ? getPaperReport(id) : null,
      getPaperUserState(id).catch(() => null),
    ])
    if (current !== generation) return
    if (latest) {
      report.value = latest.report
      findings.value = latest.findings || []
      reportRunId.value = latest.run_id
    }
    userRating.value = user?.user_rating ?? 0
    userNote.value = user?.notes || ''
  } catch (e) {
    if (current === generation) error.value = failureReason(e)
  } finally {
    if (current === generation) loading.value = false
  }
}

async function loadRelated() {
  const current = generation
  const id = paperId.value
  loadingRelated.value = true
  relatedHint.value = ''
  const [similar, citations] = await Promise.allSettled([
    getSimilarPapers(id, 8), getCitationGraph(id),
  ])
  if (current !== generation) return
  if (similar.status === 'fulfilled') similarPapers.value = similar.value.similar_papers || []
  if (citations.status === 'fulfilled') citationData.value = citations.value
  if (similar.status === 'rejected' || citations.status === 'rejected') relatedHint.value = '部分来源暂时不可用'
  else relatedHint.value = similarPapers.value.length ? '已更新' : '暂无相似论文'
  loadingRelated.value = false
}

// ── Actions ──

function openRunCenter() {
  router.push({ name: 'analysisRun', params: { paperId: paperId.value } })
}

async function openPdf(page?: number) {
  if (opening.value) return
  const id = paperId.value
  opening.value = true
  try {
    const resp = await importToPdfReader(id)
    if (id !== paperId.value) return
    if (resp.session_id) {
      router.push({
        path: `/pdf-reader/${resp.session_id}`,
        query: page ? { page: String(page) } : {},
      })
    }
  } catch (e) {
    toast.error(failureReason(e))
  } finally {
    opening.value = false
  }
}

function onAnchor(anchor: string) {
  const page = anchorPage(anchor)
  if (page !== null) return openPdf(page)
  if (/^https?:\/\//i.test(anchor)) window.open(anchor, '_blank', 'noopener')
}

async function saveFeedback() {
  const current = generation
  savingFeedback.value = true
  feedbackHint.value = ''
  try {
    await updateUserState(paperId.value, {
      user_rating: userRating.value,
      notes: userNote.value.trim(),
    })
    if (current === generation) feedbackHint.value = '已保存'
  } catch (e) {
    if (current === generation) feedbackHint.value = failureReason(e)
  } finally {
    savingFeedback.value = false
    setTimeout(() => { feedbackHint.value = '' }, 3000)
  }
}

function goBack() {
  router.push({ name: 'papers', query: route.query.from === 'recommended' ? { tab: 'recommended' } : {} })
}

onMounted(loadAll)
watch(paperId, id => { if (id) loadAll() })
</script>

<template>
  <div class="paper-detail-view">
    <!-- Loading Skeleton -->
    <div v-if="loading" class="detail-skeleton">
      <div class="skel-block" style="width: 60px; height: 32px;"></div>
      <div class="skel-block" style="width: 100%; height: 96px;"></div>
      <div class="skel-block" style="width: 100%; height: 160px;"></div>
      <div class="skel-block" style="width: 100%; height: 120px;"></div>
    </div>

    <!-- Error -->
    <HudCard v-else-if="error" class="center-state">
      <span class="material-symbols-outlined text-red" style="font-size: 48px;">error</span>
      <p>{{ error }}</p>
      <button class="btn-cyber btn-sm" @click="loadAll">重试</button>
    </HudCard>

    <!-- Content -->
    <template v-else-if="paper">
      <ResearchEditor v-if="savingMemory" :key="paper.id"
        :source="{paper_id:paper.id,title:paper.title,body:userNote}"
        @saved="savingMemory=false" @close="savingMemory=false" />
      <div class="view-header">
        <button class="btn-ghost btn-sm" @click="goBack">
          <span class="material-symbols-outlined">arrow_back</span>
          论文
        </button>
        <div class="header-actions">
          <button class="btn-cyber btn-sm" @click="openRunCenter">
            <span class="material-symbols-outlined">travel_explore</span>
            {{ reportRunId ? '运行中心' : report?.legacy ? '重新深度分析' : '深度分析' }}
          </button>
          <button v-if="canRead(paper)" :disabled="opening" class="btn-cyber btn-sm btn-secondary" @click="openPdf()">
            <span class="material-symbols-outlined">picture_as_pdf</span> PDF 阅读器
          </button>
          <a v-if="httpLink(paper.url)" :href="httpLink(paper.url)" target="_blank" rel="noopener noreferrer" class="btn-ghost btn-sm">
            <span class="material-symbols-outlined">open_in_new</span> 原文
          </a>
        </div>
      </div>

      <!-- 标题卡 -->
      <div class="title-card">
        <div class="title-row">
          <div class="title-badges">
            <span
              v-if="overallScore != null"
              class="score-big"
              :style="{ color: overallScore >= 7 ? 'var(--c-secondary)' : overallScore >= 5 ? 'var(--c-primary)' : 'var(--c-alert)' }"
            >{{ overallScore.toFixed(1) }}</span>
            <span v-if="triage" class="triage-badge" :class="triage.worth_reading ? 'worth' : 'skip'">
              {{ triage.failed ? '快筛未完成' : triage.worth_reading ? '值得深读' : '可略读' }}
            </span>
          </div>
          <span v-if="paper.source" class="source-tag text-muted">{{ paper.source }}</span>
        </div>
        <h1 class="paper-title">{{ paper.title }}</h1>
        <p class="paper-authors">{{ authors }}</p>
        <p v-if="paper.published_date" class="text-muted" style="font-size: 0.78rem;">
          发表于 {{ paper.published_date.slice(0, 10) }}
        </p>
        <div v-if="topics.length" class="topics-row">
          <span v-for="t in topics" :key="t" class="topic-tag">{{ t }}</span>
        </div>
      </div>

      <!-- 快筛结论 -->
      <section v-if="triage && !triage.failed" class="panel">
        <h4 class="panel-title">
          <span class="material-symbols-outlined">filter_alt</span>
          快筛结论
          <span class="panel-sub">{{ triage.model }} · 置信度 {{ (triage.confidence * 100).toFixed(0) }}%</span>
        </h4>
        <p class="triage-reason">{{ triage.reason }}</p>
        <p v-if="triage.focus" class="triage-focus">建议关注：{{ triage.focus }}</p>
        <p class="panel-note">
          快筛只依据标题和摘要，供安排阅读顺序时参考。
        </p>
      </section>

      <!-- 深读产出 -->
      <section v-if="report || findings.length" class="panel">
        <h4 class="panel-title">
          <span class="material-symbols-outlined">travel_explore</span>
          {{ report?.legacy ? '历史分析' : '深度分析' }}
          <span v-if="report?.legacy" class="panel-sub">历史版本未记录逐页证据</span>
          <span v-else class="panel-sub">
            {{ anchoredCount }}/{{ findings.length }} 条结论带页码锚点 · {{ substantiveCount }} 条实质核查
          </span>
        </h4>

        <div v-if="substanceShort" class="substance-warn">
          <strong>依据不足</strong>
          本次只产出 {{ substance?.count ?? 0 }} 条实质核查（要求 {{ substance?.required ?? 0 }} 条），
          下面的评分与结论请按「线索」看。
        </div>

        <p v-if="report?.legacy && !report.markdown" class="panel-note">这条历史记录未保留分析正文，可重新深读以生成带页码的报告。</p>
        <div v-if="report && (!report.legacy || scores.some(s => s.score !== null))" class="score-grid">
          <div v-for="s in scores" :key="s.key" class="score-row" :class="{ unscored: s.score === null }" :title="s.reasoning">
            <span class="score-label">{{ s.label }}</span>
            <div class="score-bar">
              <div v-if="s.score !== null" class="score-fill" :style="{ width: `${(s.score / 10) * 100}%` }" />
            </div>
            <span class="score-value">{{ s.score === null ? '未评分' : s.score }}</span>
          </div>
        </div>

        <p v-if="report?.recommendation" class="reco">{{ report.recommendation }}</p>

        <div v-if="report?.markdown" class="markdown-wrap">
          <MarkdownRenderer :content="String(report.markdown)" />
        </div>

        <div v-if="findings.length" class="finding-list">
          <div v-for="f in findings" :key="f.id" class="finding-row">
            <p class="finding-claim">{{ f.claim }}</p>
            <div class="finding-anchors">
              <span
                class="kind-tag"
                :style="{ color: findingKindMeta(f.kind).color }"
                :title="findingKindMeta(f.kind).hint"
              >{{ findingKindMeta(f.kind).label }}</span>
              <button
                v-for="a in f.anchors"
                :key="a"
                class="anchor-chip"
                :title="`跳到 ${a}`"
                @click="onAnchor(a)"
              >{{ a }}</button>
              <span v-if="!f.anchors?.length" class="anchor-none">无锚点</span>
              <span v-if="f.edited_by_user" class="edited-tag">已人工修改</span>
            </div>
          </div>
        </div>

        <button v-if="reportRunId" class="btn-ghost btn-sm" style="margin-top: 10px;" @click="openRunCenter">
          <span class="material-symbols-outlined">open_in_new</span>
          在运行中心查看全过程
        </button>
      </section>

      <HudCard v-else-if="paper.is_analyzed" class="center-state">
        <p class="text-muted">报告暂时无法加载，原有分析记录仍保留。</p>
        <button class="btn-cyber btn-sm" @click="loadAll">重新加载报告</button>
      </HudCard>
      <!-- 还没深读 -->
      <HudCard v-else class="center-state">
        <span class="material-symbols-outlined text-muted" style="font-size: 44px;">travel_explore</span>
        <p class="text-muted" style="max-width: 460px; line-height: 1.7;">
          还没有深读报告。可在运行中心按页核对原文、查看分析过程和证据。
        </p>
        <button class="btn-cyber" @click="openRunCenter">启动深度分析</button>
      </HudCard>

      <!-- 摘要 -->
      <section v-if="paper.abstract" class="panel">
        <h4 class="panel-title">
          <span class="material-symbols-outlined">description</span>
          摘要
        </h4>
        <p class="abstract-text">{{ paper.abstract }}</p>
      </section>

      <div class="related-actions">
        <button type="button" :disabled="loadingRelated" class="btn-ghost btn-sm" @click="loadRelated">
          <span class="material-symbols-outlined">hub</span>
          {{ loadingRelated ? '查询中…' : '查询相似论文和引用' }}
        </button>
        <span class="panel-sub">{{ relatedHint || '按需查询外部数据源' }}</span>
      </div>
      <!-- 相似论文 -->
      <section v-if="similarPapers.length" class="panel">
        <h4 class="panel-title">
          <span class="material-symbols-outlined">hub</span>
          相似论文
          <span class="panel-sub">SPECTER2 向量相似度</span>
        </h4>
        <ul class="similar-list">
          <li v-for="sp in similarPapers" :key="sp.id" @click="router.push({ name: 'paperDetail', params: { paperId: sp.id } })">
            <span class="sim-score">{{ ((sp.similarity ?? 0) * 100).toFixed(0) }}%</span>
            <span class="sim-title">{{ sp.title }}</span>
          </li>
        </ul>
      </section>

      <!-- 底部：我的评价 + 元数据 -->
      <div class="footer-grid">
        <div class="footer-card">
          <h4 class="footer-title">
            <span class="material-symbols-outlined">rate_review</span>
            我的评价
          </h4>
          <div class="rating-row">
            <button
              v-for="n in 5" :key="n"
              class="star-btn" :class="{ active: n <= userRating }"
              :title="`${n} 星`"
              @click="userRating = userRating === n ? 0 : n"
            >★</button>
          </div>
          <textarea v-model="userNote" class="note-input" placeholder="写点笔记…" rows="3" />
          <div class="feedback-row">
            <button class="btn-cyber btn-sm" :disabled="savingFeedback" @click="saveFeedback">
              {{ savingFeedback ? '保存中…' : '保存' }}
            </button>
            <button class="btn-ghost btn-sm" aria-label="将笔记存入课题" @click="savingMemory=true">存入课题</button>
            <span v-if="feedbackHint" class="feedback-hint">{{ feedbackHint }}</span>
          </div>
        </div>

        <div class="footer-card">
          <h4 class="footer-title">
            <span class="material-symbols-outlined">school</span>
            元数据
          </h4>
          <div class="meta-chips">
            <span class="meta-chip">被引 {{ citationCount }}</span>
            <span v-if="fwci != null" class="meta-chip">FWCI {{ fwci.toFixed(2) }}</span>
            <span v-if="influentialCount != null" class="meta-chip">高影响引用 {{ influentialCount }}</span>
            <span class="meta-chip" :class="paper.has_code ? 'chip-green' : ''">
              代码 {{ paper.has_code ? '有' : '无' }}
            </span>
            <span class="meta-chip">来源 {{ paper.source }}</span>
          </div>
          <a v-if="httpLink(paper.code_url)" :href="httpLink(paper.code_url)" target="_blank" rel="noopener noreferrer" class="code-link">
            <span class="material-symbols-outlined">code</span> {{ paper.code_url }}
          </a>
          <div class="meta-id text-muted">ID: {{ paper.id }}</div>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.paper-detail-view {
  max-width: 900px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

/* Header */
.view-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}
.header-actions { display: flex; gap: 8px; flex-wrap: wrap; }

/* 标题卡 */
.title-card {
  background: var(--bg-panel);
  border: var(--border-base);
  border-radius: 10px;
  padding: 20px 24px;
}
.title-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
}
.title-badges { display: flex; align-items: center; gap: 10px; }
.score-big {
  font-family: var(--font-head);
  font-size: 2rem;
  font-weight: 700;
  line-height: 1;
}
.triage-badge {
  font-size: 0.7rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  padding: 3px 10px;
  border-radius: 3px;
}
.triage-badge.worth { background: rgba(0, 255, 157, 0.14); color: var(--c-secondary); }
.triage-badge.skip { background: rgba(148, 163, 184, 0.12); color: var(--c-text-muted); }
.source-tag { font-size: 0.72rem; text-transform: uppercase; }
.paper-title {
  font-family: var(--font-serif, 'Merriweather', serif);
  font-size: 1.3rem;
  font-weight: 700;
  line-height: 1.4;
  text-transform: none;
  letter-spacing: normal;
  margin-bottom: 6px;
}
.paper-authors { font-size: 0.85rem; color: var(--c-text-muted); margin: 0 0 4px; }
.topics-row { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 10px; }
.topic-tag {
  font-size: 0.7rem;
  padding: 2px 8px;
  border-radius: 2px;
  background: rgba(0, 242, 255, 0.06);
  color: var(--c-primary);
  border: 1px solid rgba(0, 242, 255, 0.15);
}

/* 通用面板 */
.panel {
  background: var(--bg-panel);
  border: var(--border-base);
  border-radius: 10px;
  padding: 14px 18px 16px;
}
.panel-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-family: var(--font-head);
  font-size: 0.85rem;
  letter-spacing: 0.04em;
  margin: 0 0 10px;
  color: var(--c-text-main);
  text-transform: none;
}
.panel-title .material-symbols-outlined { font-size: 18px; color: var(--c-primary); }
.panel-sub {
  margin-left: auto;
  font-family: var(--font-body);
  font-size: 0.68rem;
  font-weight: 400;
  color: var(--c-text-muted);
  letter-spacing: 0;
}
.panel-note {
  margin: 8px 0 0;
  font-size: 0.7rem;
  line-height: 1.6;
  color: var(--c-text-muted);
}

/* 快筛 */
.triage-reason {
  margin: 0;
  font-size: 0.82rem;
  line-height: 1.7;
  color: var(--c-text-main);
}
.triage-focus {
  margin: 6px 0 0;
  font-size: 0.78rem;
  line-height: 1.6;
  color: var(--c-primary);
}

/* 评分 */
.score-grid { display: flex; flex-direction: column; gap: 2px; margin-bottom: 10px; }
.score-row { display: flex; align-items: center; gap: 8px; padding: 2px 0; }
.score-label { font-size: 0.74rem; color: var(--c-text-muted); width: 3.8rem; flex-shrink: 0; }
.score-bar {
  flex: 1;
  height: 4px;
  border-radius: 2px;
  background: var(--c-border);
  overflow: hidden;
}
.score-fill { height: 100%; background: var(--c-primary); }
.score-value {
  font-family: var(--font-head);
  font-size: 0.76rem;
  color: var(--c-primary);
  width: 3rem;
  text-align: right;
  flex-shrink: 0;
}
.score-row.unscored .score-value { color: var(--c-text-muted); font-size: 0.66rem; }

.reco {
  border: var(--border-accent);
  border-radius: 8px;
  background: var(--c-primary-dim);
  font-size: 0.8rem;
  line-height: 1.6;
  padding: 8px 10px;
  margin: 0 0 10px;
  color: var(--c-text-main);
}

.substance-warn {
  border: 1px solid color-mix(in srgb, var(--c-warning) 45%, transparent);
  border-left: 3px solid var(--c-warning);
  border-radius: 8px;
  background: color-mix(in srgb, var(--c-warning) 10%, transparent);
  font-size: 0.76rem;
  line-height: 1.6;
  padding: 8px 10px;
  margin: 0 0 10px;
  color: var(--c-text-main);
}

.substance-warn strong { color: var(--c-warning); margin-right: 5px; }

.markdown-wrap {
  font-size: 0.82rem;
  line-height: 1.75;
  color: var(--c-text-main);
}
/* base.css 对 h1~h4 统一 uppercase，报告是模型写的中英混排正文 */
.markdown-wrap :deep(h1),
.markdown-wrap :deep(h2),
.markdown-wrap :deep(h3),
.markdown-wrap :deep(h4),
.markdown-wrap :deep(h5),
.markdown-wrap :deep(h6) { text-transform: none; }

/* 结论列表 */
.finding-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
  border-top: var(--border-base);
  padding-top: 10px;
}
.finding-row { display: flex; flex-direction: column; gap: 4px; }
.finding-claim {
  margin: 0;
  font-size: 0.8rem;
  line-height: 1.6;
  color: var(--c-text-main);
}
.finding-anchors { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
.anchor-chip {
  font-family: var(--font-head);
  font-size: 0.66rem;
  color: var(--c-primary);
  background: rgba(0, 242, 255, 0.06);
  border: 1px solid rgba(0, 242, 255, 0.35);
  border-radius: 4px;
  padding: 0 5px;
  cursor: pointer;
  transition: background 0.15s;
}
.anchor-chip:hover { background: rgba(0, 242, 255, 0.16); }
.anchor-none, .edited-tag {
  font-size: 0.66rem;
  color: var(--c-text-muted);
  border: 1px dashed var(--c-border);
  border-radius: 4px;
  padding: 0 5px;
}

/* 颜色逐条来自 FINDING_KIND_META，与运行中心的证据卡同一套配色 */
.kind-tag {
  font-size: 0.64rem;
  border: 1px solid color-mix(in srgb, currentColor 35%, transparent);
  background: color-mix(in srgb, currentColor 8%, transparent);
  border-radius: 4px;
  padding: 0 5px;
  cursor: help;
  white-space: nowrap;
}

/* 摘要 */
.abstract-text {
  font-size: 0.85rem;
  line-height: 1.75;
  color: var(--c-text-main);
  margin: 0;
}

/* 相似论文 */
.related-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.similar-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px; }
.similar-list li {
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 5px 6px;
  border-radius: 5px;
  cursor: pointer;
  transition: background 0.15s;
}
.similar-list li:hover { background: rgba(0, 242, 255, 0.06); }
.sim-score {
  font-family: var(--font-head);
  font-size: 0.7rem;
  color: var(--c-primary);
  width: 2.6rem;
  flex-shrink: 0;
}
.sim-title { font-size: 0.78rem; line-height: 1.5; color: var(--c-text-main); }

/* 底部 */
.footer-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
  margin-top: 4px;
}
@media (max-width: 600px) { .footer-grid { grid-template-columns: 1fr; } }
.footer-card {
  background: var(--bg-panel);
  border: var(--border-base);
  border-radius: 8px;
  padding: 16px 18px;
}
.footer-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.8rem;
  margin: 0 0 10px;
  color: var(--c-text-muted);
  text-transform: none;
}
.footer-title .material-symbols-outlined { font-size: 18px; }

.rating-row { display: flex; gap: 4px; margin-bottom: 10px; }
.star-btn {
  background: none; border: none;
  font-size: 1.4rem; color: rgba(148, 163, 184, 0.3);
  cursor: pointer; transition: color 0.15s;
}
.star-btn:hover, .star-btn.active { color: #FFD700; }
.note-input {
  width: 100%;
  background: rgba(0, 0, 0, 0.3);
  border: 1px solid rgba(0, 242, 255, 0.12);
  color: var(--c-text-main);
  font-size: 0.8rem;
  padding: 8px 10px;
  border-radius: 4px;
  resize: vertical;
  font-family: var(--font-body);
}
.note-input:focus { outline: none; border-color: var(--c-primary); }
.feedback-row { display: flex; align-items: center; gap: 8px; margin-top: 8px; }
.feedback-hint { font-size: 0.72rem; color: var(--c-text-muted); }

.meta-chips { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
.meta-chip {
  font-size: 0.72rem;
  padding: 2px 8px;
  border-radius: 3px;
  background: rgba(0, 242, 255, 0.06);
  color: var(--c-text-muted);
}
.chip-green { background: rgba(0, 255, 157, 0.08); color: var(--c-secondary); }
.code-link {
  display: flex; align-items: center; gap: 6px;
  font-size: 0.76rem; color: var(--c-secondary);
  text-decoration: none; word-break: break-all;
}
.code-link:hover { text-decoration: underline; }
.meta-id { font-size: 0.72rem; margin-top: 6px; word-break: break-all; }

/* 状态 */
.center-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  padding: 36px;
  text-align: center;
}
.text-red { color: var(--c-alert); }
.text-muted { color: var(--c-text-muted); }

/* 骨架屏 */
@keyframes detail-pulse {
  0%, 100% { opacity: 0.10; }
  50% { opacity: 0.20; }
}
.detail-skeleton { display: flex; flex-direction: column; gap: 14px; }
.skel-block {
  background: rgba(0, 242, 255, 0.12);
  border-radius: 6px;
  animation: detail-pulse 1.6s ease-in-out infinite;
}
</style>
