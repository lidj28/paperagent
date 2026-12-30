<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import ResearchEditor from '../research/ResearchEditor.vue'
import { getPaper, type Paper, type RecommendedPaper, type ReadingStatus } from '@/api/paperFeed'
import { asList, canRead, readingLabels, sourceName } from './discoveryState'

const props = defineProps<{
  paper: RecommendedPaper
  compact: boolean
  working: boolean
  blocked: boolean
}>()
const emit = defineEmits<{
  close: []
  details: []
  run: []
  pdf: []
  status: [value: ReadingStatus | 'unfavorite']
  recorded: []
  dismiss: []
  triage: []
  topic: [value: string]
}>()
const extra = ref<Paper>()
const router = useRouter()
const recording = ref(false)
function recorded() {
  recording.value = false
  emit('recorded')
}
function showResearch() {
  const hit = props.paper.research_match
  if (hit?.kind === 'automatic') {
    void router.push({
      name: 'papers',
      query: { tab: 'research', view: 'automatic', interest: hit.source_id },
    })
    return
  }
  if (hit)
    void router.push({
      name: 'papers',
      query: { tab: 'research', project: hit.project_id, memory: hit.memory_id || undefined },
    })
}
const loading = ref(false)
const body = ref<HTMLElement>()
const fields: Record<string, string> = {
  innovation: '创新性',
  rigor: '严谨性',
  clarity: '清晰度',
  practicality: '实用性',
  impact: '影响力',
  novelty: '新颖性',
  soundness: '可靠性',
  significance: '重要性',
  reproducibility: '可复现性',
}
const dims = computed(
  () =>
    Object.entries(props.paper.dimension_scores || extra.value?.dimension_scores || {}).filter(
      ([, v]) => typeof v === 'number',
    ) as [string, number][],
)
const status = computed(() => (props.paper.reading_status || 'unread') as ReadingStatus)
const safeUrl = computed(() => (/^https?:\/\//i.test(props.paper.url || '') ? props.paper.url : ''))
watch(
  () => props.paper.id,
  async (id, _, cleanup) => {
    let current = true
    cleanup(() => {
      current = false
    })
    body.value?.scrollTo(0, 0)
    recording.value = false
    extra.value = undefined
    loading.value = false
    if (props.paper.abstract != null) return
    loading.value = true
    try {
      const loaded = await getPaper(id)
      if (current) extra.value = loaded
    } catch {
      /* Metadata and recommendation remain readable. */
    } finally {
      if (current) loading.value = false
    }
  },
  { immediate: true },
)
</script>

<template>
  <aside class="preview" aria-label="论文预览">
    <ResearchEditor
      v-if="recording"
      :source="{ paper_id: paper.id, title: paper.title }"
      @close="recording = false"
      @saved="recorded"
    />
    <div class="pw-between preview-head">
      <strong class="pw-inline">
        <button v-if="compact" class="pw-icon" aria-label="关闭预览" @click="emit('close')">
          <span class="material-symbols-outlined">arrow_back</span>
        </button>
        <span v-else class="material-symbols-outlined" aria-hidden="true">article</span>论文预览
      </strong>
      <button class="pw-link" aria-label="论文详情" @click="emit('details')">
        论文详情<span class="material-symbols-outlined" aria-hidden="true">arrow_outward</span>
      </button>
    </div>
    <article ref="body">
      <div class="identity">
        <b>{{ sourceName(paper.source) }}</b>
        <span v-if="paper.published_date">{{ paper.published_date.slice(0, 10) }}</span>
        <span v-if="paper.citation_count">被引 {{ paper.citation_count }}</span>
        <a v-if="safeUrl" :href="safeUrl" target="_blank" rel="noopener noreferrer" class="pw-link">
          原文<span class="material-symbols-outlined" aria-hidden="true">open_in_new</span>
        </a>
      </div>
      <h2>{{ paper.title }}</h2>
      <p v-if="asList(paper.authors).length" class="authors">{{ asList(paper.authors).join(', ') }}</p>
      <div class="preview-topics">
        <button
          v-for="tag in asList(paper.topics)"
          :key="tag"
          :title="'按主题筛选 ' + tag"
          @click="emit('topic', tag)"
        >
          {{ tag }}
        </button>
      </div>
      <div class="pw-inline actions">
        <button class="pw-btn" aria-label="记录到课题" title="记录到课题" @click="recording = true">
          <span class="material-symbols-outlined">note_add</span>记笔记
        </button>
        <button
          class="pw-btn"
          :class="{ marked: status === 'read-later' }"
          :disabled="working"
          :aria-label="status === 'read-later' ? '取消稍后读' : '稍后读'"
          @click="emit('status', status === 'read-later' ? 'unread' : 'read-later')"
        >
          <span class="material-symbols-outlined">bookmark</span
          >{{ status === 'read-later' ? '已存稍后' : '稍后读' }}
        </button>
        <button
          class="pw-btn"
          :class="{ marked: status === 'favorite' }"
          :disabled="working"
          :aria-label="status === 'favorite' ? '取消收藏' : '收藏'"
          @click="emit('status', status === 'favorite' ? 'unfavorite' : 'favorite')"
        >
          <span class="material-symbols-outlined">star</span
          >{{ status === 'favorite' ? '已收藏' : '收藏' }}
        </button>
        <select
          aria-label="阅读状态"
          :value="status"
          :disabled="working"
          @change="emit('status', ($event.target as HTMLSelectElement).value as ReadingStatus)"
        >
          <option v-for="(label, key) in readingLabels" :key="key" :value="key">{{ label }}</option>
        </select>
      </div>
      <section v-if="paper.recommendation_reasons?.length" class="pw-note">
        <strong class="pw-inline"
          ><span class="material-symbols-outlined">auto_awesome</span>推荐依据</strong
        >
        <span v-for="r in paper.recommendation_reasons" :key="r">{{ r }}</span>
        <button v-if="paper.research_match" class="pw-link" @click="showResearch">
          {{
            paper.research_match.kind === 'automatic'
              ? '查看方向依据'
              : paper.research_match.memory_id
                ? '查看关联记忆'
                : '查看关联课题'
          }}
        </button>
        <router-link
          v-if="paper.research_match?.session_id && paper.research_match.page"
          class="pw-link"
          :to="{
            name: 'pdfSession',
            params: { sessionId: paper.research_match.session_id },
            query: { page: String(paper.research_match.page) },
          }"
          >回到依据页 · 第 {{ paper.research_match.page }} 页</router-link
        >
        <button class="pw-link" @click="emit('dismiss')">不再推荐这篇</button>
      </section>
      <section v-if="paper.is_analyzed" class="evaluation">
        <h3 class="pw-between">
          分析结果<span v-if="paper.score > 0">{{ paper.score.toFixed(1) }} <small>/ 10</small></span>
        </h3>
        <p v-if="paper.evidence_short" class="pw-error">核查依据不足，请结合原文判断。</p>
        <p
          v-if="
            paper.recommendation &&
            !paper.recommendation_reasons &&
            !/^[a-z_]+$/i.test(paper.recommendation)
          "
        >
          {{ paper.recommendation }}
        </p>
        <div v-for="[key, score] in dims" :key="key" class="dimension">
          <span>{{ fields[key] || key }}</span
          ><i><b :style="{ width: Math.max(0, Math.min(score * 10, 100)) + '%' }" /></i
          >{{ score.toFixed(1) }}
        </div>
        <button class="pw-link" @click="emit('run')">
          查看运行或重新分析<span class="material-symbols-outlined">chevron_right</span>
        </button>
      </section>
      <section v-else-if="paper.triage && !paper.triage.failed" class="triage">
        <h3 class="pw-between">
          {{ paper.triage.worth_reading ? '快筛建议深读' : '快筛建议暂缓' }}
          <small>置信度 {{ Math.round(paper.triage.confidence * 100) }}%</small>
        </h3>
        <p v-if="!paper.recommendation_reasons">{{ paper.triage.reason }}</p>
        <p v-if="paper.triage.focus">建议关注 {{ paper.triage.focus }}</p>
        <small v-if="paper.triage.model">{{ paper.triage.model }} · 仅依据标题和摘要</small>
      </section>
      <section class="abstract">
        <h3 class="pw-between">
          摘要
          <button
            v-if="!paper.is_analyzed && !paper.triage"
            class="pw-link"
            :disabled="blocked"
            @click="emit('triage')"
          >
            <span class="material-symbols-outlined">filter_alt</span>快筛这篇
          </button>
        </h3>
        <p>{{ paper.abstract || extra?.abstract || (loading ? '正在读取摘要…' : '来源未提供摘要') }}</p>
      </section>
    </article>
    <footer>
      <button
        class="pw-btn"
        :disabled="working || !(canRead(paper) || (extra && canRead(extra)))"
        @click="emit('pdf')"
      >
        <span class="material-symbols-outlined">picture_as_pdf</span
        >{{
          working ? '处理中…' : canRead(paper) || (extra && canRead(extra)) ? '打开 PDF' : '暂无 PDF'
        }}
      </button>
      <button class="pw-btn primary" @click="paper.is_analyzed ? emit('details') : emit('run')">
        <span class="material-symbols-outlined">{{ paper.is_analyzed ? 'summarize' : 'biotech' }}</span
        >{{ paper.is_analyzed ? '查看报告' : '深度分析' }}
      </button>
    </footer>
  </aside>
</template>

<style scoped>
.preview {
  background: var(--surface);
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  overflow-wrap: anywhere;
}
.preview-head,
footer {
  flex: none;
  padding: 15px 21px;
}
.preview-head {
  border-bottom: 1px solid var(--line);
  font-size: 14px;
  height: 56px;
}
.preview-head strong span {
  color: var(--muted);
}
.preview article {
  padding: 22px 22px 26px;
  min-height: 0;
  flex: 1;
  overflow: auto;
  scrollbar-gutter: stable;
}
.identity,
.preview-topics {
  display: flex;
  gap: 8px 12px;
  align-items: center;
  flex-wrap: wrap;
  color: var(--muted);
  font-size: 12px;
}
.identity b {
  color: var(--accent);
}
.identity a {
  margin-left: auto;
}
.preview h2 {
  font: 700 clamp(17px, 1.72cqw, 22px) / 1.39 var(--font-body);
  margin: 13px 0 10px;
  letter-spacing: -0.02em;
}
.authors {
  font-size: 13px;
  line-height: 1.65;
  color: var(--muted);
  margin: 7px 0 14px;
}
.preview-topics {
  gap: 6px;
}
.preview-topics button {
  border: none;
  color: var(--muted);
  background: var(--surface-alt);
  border-radius: 5px;
  font-size: 12px;
  padding: 4px 7px;
  overflow-wrap: anywhere;
  max-width: 100%;
}
.preview-topics button:hover {
  color: var(--accent);
}
.actions {
  padding: 18px 0 0;
  gap: 7px;
  flex-wrap: wrap;
}
.actions button,
.actions select {
  font-size: 12px;
  height: 32px;
  min-height: 32px;
  padding: 0 10px;
}
.actions select {
  margin-left: auto;
  max-width: 105px;
}
.actions .marked {
  color: var(--accent);
  border-color: var(--accent);
}
.marked span {
  font-variation-settings: 'FILL' 1;
}
section {
  border-top: 1px solid var(--line);
  margin-top: 21px;
  padding-top: 18px;
}
section h3 {
  font-size: 14px;
  letter-spacing: 0;
  line-height: 1.6;
  margin-bottom: 10px;
}
section h3 span {
  color: var(--accent);
  font-size: 20px;
}
section p {
  margin: 0 0 8px;
  font-size: 14px;
  line-height: 1.75;
  color: var(--body);
}
section small {
  color: var(--muted);
  font-size: 12px;
  font-weight: 400;
}
section.pw-note .pw-link {
  justify-self: start;
  margin-top: 2px;
}
.abstract p {
  white-space: pre-line;
}
.dimension {
  display: grid;
  grid-template-columns: minmax(56px, auto) 1fr 26px;
  gap: 10px;
  align-items: center;
  color: var(--muted);
  font-size: 12px;
  line-height: 2;
}
.dimension i,
.dimension b {
  height: 5px;
  border-radius: 3px;
  display: block;
  background: var(--line);
}
.dimension b {
  background: var(--accent);
}
.evaluation .pw-link {
  margin-top: 12px;
}
footer {
  border-top: 1px solid var(--line);
  display: grid;
  gap: 10px;
  grid-template-columns: 1fr 1fr;
}
footer .pw-btn {
  padding: 0 8px;
  min-height: 39px;
}
</style>
