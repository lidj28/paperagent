<script setup lang="ts">
/**
 * 报告栏 —— 渐进成型的产出
 *
 * 报告没写出来之前这里不是空的：结论会一条条堆进来，用户随时能看到
 * 「目前查到了什么」。评分维度拿不到 finding 证据时后端返回 null，
 * 这里如实显示「未评分」，不用 0 或 — 糊过去。
 */
import { computed, ref } from 'vue'
import MarkdownRenderer from '@/components/chat/MarkdownRenderer.vue'
import FindingCard from './FindingCard.vue'
import { isSubstantiveKind, type AnalysisFinding, type AnalysisReport } from '@/api/analysis'

const props = defineProps<{
  findings: AnalysisFinding[]
  report: AnalysisReport | null
  editable: boolean
  /** finding id → 保存失败原因 */
  saveErrors: Record<string, string>
}>()

const emit = defineEmits<{
  remember: [finding: AnalysisFinding]
  anchor: [anchor: string]
  saveFinding: [findingId: string, updates: Record<string, unknown>]
  openPdf: []
}>()

const DIMENSIONS: Array<{ key: string; label: string }> = [
  { key: 'innovation', label: '创新性' },
  { key: 'rigor', label: '严谨性' },
  { key: 'clarity', label: '清晰度' },
  { key: 'impact', label: '影响力' },
  { key: 'practicality', label: '实用性' },
]

const tab = ref<'report' | 'findings'>('findings')

const scores = computed(() => {
  const raw = (props.report?.scores || {}) as Record<string, any>
  return DIMENSIONS.map(d => ({
    ...d,
    score: raw[d.key]?.score ?? null,
    reasoning: raw[d.key]?.reasoning || '',
    evidence: (raw[d.key]?.evidence || []) as string[],
  }))
})

const scoredCount = computed(() => scores.value.filter(s => s.score !== null).length)

const anchoredCount = computed(() => props.findings.filter(f => f.anchors?.length).length)

// 实质核查条数：优先用后端算好的 is_substantive，老快照没有这个字段时按 kind 现推
const substantiveCount = computed(
  () => props.findings.filter(f => f.is_substantive ?? isSubstantiveKind(f.kind)).length
)

/**
 * 依据够不够 —— 后端在 write_report 里如实记的账。
 *
 * 烧过 85% 预算仍凑不满实质核查时报告照样产出（用户要的是结论，不是空手），
 * 但这里必须挂横幅说清楚：这份报告没有足够的核查撑着。
 */
const substance = computed(() => props.report?.substance || null)
const substanceShort = computed(() => substance.value?.sufficient === false)

// 报告一到就把默认页签切过去
const autoSwitched = ref(false)
const activeTab = computed<'report' | 'findings'>(() => {
  if (props.report && !autoSwitched.value) return 'report'
  return tab.value
})

function switchTo(t: 'report' | 'findings') {
  autoSwitched.value = true
  tab.value = t
}

const expandedScore = ref<string | null>(null)
</script>

<template>
  <div class="report-col">
    <header class="col-head">
      <span class="col-title">报告</span>
      <div class="tabs">
        <button
          class="tab"
          :class="{ active: activeTab === 'findings' }"
          @click="switchTo('findings')"
        >
          结论 {{ findings.length }}
        </button>
        <button
          class="tab"
          :class="{ active: activeTab === 'report' }"
          :disabled="!report"
          @click="switchTo('report')"
        >
          报告
        </button>
      </div>
    </header>

    <div class="report-body">
      <!-- 结论页签 -->
      <template v-if="activeTab === 'findings'">
        <p v-if="!findings.length" class="empty">
          还没有结论。每条结论都要挂可追回的锚点，模型查到一条提交一条。
        </p>
        <template v-else>
          <p class="meta-line">
            {{ anchoredCount }}/{{ findings.length }} 条带锚点 ·
            {{ substantiveCount }} 条实质核查<template v-if="substance">（要求 {{ substance.required }}）</template>
          </p>
          <div class="finding-list">
            <FindingCard
              v-for="f in findings"
              :key="f.id"
              :finding="f"
              :editable="editable"
              :save-error="saveErrors[f.id]"
              @remember="emit('remember',$event)"
              @anchor="a => emit('anchor', a)"
              @save="(id, updates) => emit('saveFinding', id, updates)"
            />
          </div>
        </template>
      </template>

      <!-- 报告页签 -->
      <template v-else-if="report">
        <div v-if="substanceShort" class="substance-warn">
          <strong>依据不足</strong>
          本次只产出 {{ substance?.count ?? 0 }} 条实质核查（要求 {{ substance?.required ?? 0 }} 条）。
          预算烧完前没能凑够，报告仍按现有结论产出 —— 下面的评分和结论请按「线索」看，别当定论。
        </div>

        <div v-if="report.recommendation" class="reco">
          {{ report.recommendation }}
        </div>

        <section class="score-card">
          <div class="score-head">
            <span class="score-title">评分</span>
            <span class="score-sub">{{ scoredCount }}/{{ DIMENSIONS.length }} 维有证据支撑</span>
          </div>
          <div
            v-for="s in scores"
            :key="s.key"
            class="score-row"
            :class="{ unscored: s.score === null }"
            @click="expandedScore = expandedScore === s.key ? null : s.key"
          >
            <span class="score-label">{{ s.label }}</span>
            <div class="score-bar">
              <div
                v-if="s.score !== null"
                class="score-fill"
                :style="{ width: `${(s.score / 10) * 100}%` }"
              />
            </div>
            <span class="score-value">{{ s.score === null ? '未评分' : s.score }}</span>
          </div>
          <div v-if="expandedScore" class="score-detail">
            <p class="score-reason">
              {{ scores.find(s => s.key === expandedScore)?.reasoning || '（无说明）' }}
            </p>
            <div class="score-evidence">
              <span
                v-for="e in scores.find(s => s.key === expandedScore)?.evidence || []"
                :key="e"
                class="ev-chip"
              >{{ e }}</span>
            </div>
          </div>
        </section>

        <div class="markdown-wrap">
          <MarkdownRenderer :content="String(report.markdown || '')" />
        </div>

        <button class="open-pdf" @click="emit('openPdf')">在 PDF 阅读器里打开这篇</button>
      </template>
    </div>
  </div>
</template>

<style scoped>
.report-col {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  background: var(--bg-panel);
  border-left: var(--border-base);
}

.col-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  padding: 0.6rem 0.75rem;
  border-bottom: var(--border-base);
  flex-shrink: 0;
}

.col-title {
  font-family: var(--font-head);
  font-size: 0.95rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--c-text-main);
}

.tabs {
  display: flex;
  gap: 0.25rem;
}

.tab {
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.7rem;
  font-family: var(--font-body);
  padding: 0.15rem 0.45rem;
  border-radius: 5px;
  cursor: pointer;
  transition: all 0.15s;
}

.tab.active {
  color: var(--c-primary);
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.tab:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.report-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 0.6rem 0.7rem 1.2rem;
}

.empty {
  font-size: 0.78rem;
  line-height: 1.6;
  color: var(--c-text-muted);
  margin: 0;
}

.meta-line {
  margin: 0 0 0.45rem;
  font-size: 0.7rem;
  color: var(--c-text-muted);
}

.finding-list {
  display: flex;
  flex-direction: column;
  gap: 0.45rem;
}

.reco {
  border: var(--border-accent);
  border-radius: 8px;
  background: var(--c-primary-dim);
  color: var(--c-text-main);
  font-size: 0.8rem;
  line-height: 1.6;
  padding: 0.45rem 0.6rem;
  margin-bottom: 0.6rem;
}

/* 挂在推荐语之上：先看到「这份报告依据不足」，再看结论 */
.substance-warn {
  border: 1px solid color-mix(in srgb, var(--c-warning) 45%, transparent);
  border-left: 3px solid var(--c-warning);
  border-radius: 8px;
  background: color-mix(in srgb, var(--c-warning) 10%, transparent);
  color: var(--c-text-main);
  font-size: 0.76rem;
  line-height: 1.6;
  padding: 0.45rem 0.6rem;
  margin-bottom: 0.6rem;
}

.substance-warn strong {
  color: var(--c-warning);
  margin-right: 0.35rem;
}

.score-card {
  border: var(--border-base);
  border-radius: 8px;
  background: var(--bg-card);
  padding: 0.5rem 0.6rem;
  margin-bottom: 0.7rem;
}

.score-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 0.4rem;
}

.score-title {
  font-family: var(--font-head);
  font-size: 0.8rem;
  letter-spacing: 0.04em;
  color: var(--c-text-main);
}

.score-sub {
  font-size: 0.66rem;
  color: var(--c-text-muted);
}

.score-row {
  display: flex;
  align-items: center;
  gap: 0.45rem;
  padding: 0.15rem 0;
  cursor: pointer;
}

.score-label {
  font-size: 0.73rem;
  color: var(--c-text-muted);
  width: 3.6rem;
  flex-shrink: 0;
}

.score-bar {
  flex: 1;
  height: 4px;
  border-radius: 2px;
  background: var(--c-border);
  overflow: hidden;
}

.score-fill {
  height: 100%;
  background: var(--c-primary);
}

.score-value {
  font-family: var(--font-head);
  font-size: 0.75rem;
  color: var(--c-primary);
  width: 2.6rem;
  text-align: right;
  flex-shrink: 0;
}

.score-row.unscored .score-value {
  color: var(--c-text-muted);
  font-size: 0.66rem;
}

.score-detail {
  border-top: var(--border-base);
  margin-top: 0.4rem;
  padding-top: 0.35rem;
}

.score-reason {
  margin: 0;
  font-size: 0.72rem;
  line-height: 1.55;
  color: var(--c-text-muted);
}

.score-evidence {
  display: flex;
  flex-wrap: wrap;
  gap: 0.2rem;
  margin-top: 0.3rem;
}

.ev-chip {
  font-family: var(--font-head);
  font-size: 0.66rem;
  color: var(--c-primary);
  border: 1px solid rgba(0, 242, 255, 0.35);
  border-radius: 4px;
  padding: 0 0.25rem;
}

.markdown-wrap {
  font-size: 0.8rem;
  line-height: 1.7;
  color: var(--c-text-main);
}

/* base.css 对 h1~h4 统一 uppercase，报告是模型写的正文，
   「关键结论」这类中英混排小标题被全大写会变成 KEY CONCLUSIONS */
.markdown-wrap :deep(h1),
.markdown-wrap :deep(h2),
.markdown-wrap :deep(h3),
.markdown-wrap :deep(h4),
.markdown-wrap :deep(h5),
.markdown-wrap :deep(h6) {
  text-transform: none;
}

.open-pdf {
  width: 100%;
  margin-top: 0.8rem;
  background: transparent;
  border: var(--border-accent);
  color: var(--c-primary);
  font-family: var(--font-body);
  font-size: 0.75rem;
  padding: 0.35rem;
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.15s;
}

.open-pdf:hover {
  background: var(--c-primary-dim);
}
</style>
