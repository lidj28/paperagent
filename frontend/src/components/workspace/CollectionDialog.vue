<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import WorkspaceDialog from './WorkspaceDialog.vue'
import {
  getSubscriptions,
  getSources,
  type SourceInfo,
  type Subscription,
  type SubscriptionInput,
} from '@/api/subscriptions'
import type { CollectionPlan } from '@/api/discovery'
import { failureReason, splitTerms, validatePlan } from './discoveryState'

const props = defineProps<{
  busy: boolean
  error: string
  model?: string
  editing?: boolean
  subscription?: Subscription
  paidSchedule?: boolean
}>()
const emit = defineEmits<{
  close: []
  submit: [plan: CollectionPlan, auto: boolean]
  save: [sub: SubscriptionInput]
}>()
const name = ref(props.subscription?.name || '')
const description = ref(props.subscription?.description || '')
const frequency = ref(props.subscription?.crawlFrequency || 'manual')
const active = ref(props.subscription?.enabled ?? true)
const sources = ref<SourceInfo[]>([])
const subscriptions = ref<Subscription[]>([])
const enabled = ref<string[]>([])
const keywords = ref('')
const exclude = ref('')
const categories = ref('')
const from = ref('')
const to = ref('')
const limit = ref(20)
const pdfOnly = ref(false)
const auto = ref(false)
const loading = ref(true)
const issue = ref('')
const selectedSub = ref('')
const storageKey = 'discovery:last-source-plan'
const plan = computed<CollectionPlan>(() => ({
  sources: enabled.value,
  max_results: limit.value,
  keywords: splitTerms(keywords.value),
  exclude: splitTerms(exclude.value),
  pdf_only: pdfOnly.value,
  arxiv_categories: enabled.value.includes('arxiv') ? splitTerms(categories.value) : [],
  published_from: from.value || undefined,
  published_to: to.value || undefined,
}))
const capacity = computed(() => enabled.value.length * limit.value)
const warning = computed(() =>
  loading.value
    ? ''
    : validatePlan(plan.value, auto.value) ||
      (auto.value && !props.model ? '请先在设置中选择快筛模型' : ''),
)
function fill(p: CollectionPlan) {
  enabled.value = props.editing
    ? [...p.sources]
    : p.sources.filter((name) => sources.value.some((s) => s.name === name && s.isAvailable))
  keywords.value = (p.keywords || []).join(', ')
  categories.value = (p.arxiv_categories || []).join(', ')
  limit.value = p.max_results
  exclude.value = (p.exclude || []).join(', ')
  pdfOnly.value = !!p.pdf_only
  from.value = p.published_from || ''
  to.value = p.published_to || ''
}
function useSub() {
  const s = props.subscription || subscriptions.value.find((x) => x.id === selectedSub.value)
  fill(
    s
      ? {
          sources: s.sources,
          keywords: s.keywords,
          exclude: s.exclude,
          pdf_only: s.pdfOnly,
          arxiv_categories: s.arxivCategories,
          max_results: s.maxResultsPerSource,
        }
      : { sources: ['arxiv'], max_results: 20 },
  )
}
function submit() {
  if (warning.value || props.busy || loading.value) return
  if (props.editing) {
    if (!name.value.trim()) return
    const p = plan.value
    emit('save', {
      name: name.value.trim(),
      description: description.value.trim(),
      enabled: active.value,
      crawlFrequency: frequency.value,
      sources: p.sources,
      keywords: p.keywords,
      exclude: p.exclude,
      pdfOnly: p.pdf_only,
      arxivCategories: p.arxiv_categories,
      maxResultsPerSource: p.max_results,
    })
    return
  }
  try {
    localStorage.setItem(storageKey, JSON.stringify(plan.value))
  } catch {
    /* storage disabled */
  }
  emit('submit', plan.value, auto.value)
}
async function load() {
  loading.value = true
  issue.value = ''
  try {
    const { sources: list, autoTriage = false } = await getSources()
    if (!props.editing) auto.value = autoTriage
    sources.value = list
    const first =
      list.find((s) => s.name === 'arxiv' && s.isAvailable) || list.find((s) => s.isAvailable)
    if (first && !props.subscription) enabled.value = [first.name]
    if (props.editing) {
      for (const name of enabled.value) {
        if (!list.some((source) => source.name === name))
          sources.value.push({ name, displayName: name, isAvailable: false })
      }
      return
    }
    try {
      const saved = localStorage.getItem(storageKey)
      if (saved) fill(JSON.parse(saved))
    } catch {
      /* ignore invalid saved plans */
    }
    subscriptions.value = (await getSubscriptions()).subscriptions
  } catch (e) {
    issue.value = failureReason(e)
  } finally {
    loading.value = false
  }
}
if (props.subscription) useSub()
onMounted(load)
</script>
<template>
  <WorkspaceDialog
    :title="editing ? (subscription ? '编辑订阅' : '新建订阅') : '采集论文'"
    :icon="editing ? 'rss_feed' : 'travel_explore'"
    @close="emit('close')"
  >
    <form id="collect-paper" class="pw-form" @submit.prevent="submit">
      <div v-if="editing" class="pw-fields">
        <label
          >订阅名称<input v-model="name" maxlength="100" required placeholder="例如 视觉推理"
        /></label>
        <label>备注<input v-model="description" placeholder="可选" /></label>
      </div>
      <div v-if="subscriptions.length" class="pw-between">
        <label for="subscription">从订阅填入</label>
        <select id="subscription" v-model="selectedSub" @change="useSub">
          <option value="">自定义采集</option>
          <option v-for="s in subscriptions" :key="s.id" :value="s.id">{{ s.name }}</option>
        </select>
      </div>
      <div v-if="issue" class="pw-error">
        {{ issue }} <button class="pw-link" type="button" @click="load">重试</button>
      </div>
      <fieldset>
        <legend>论文来源 <small>可多选</small></legend>
        <div class="source-options">
          <label
            v-for="source in sources"
            :key="source.name"
            :class="{ chosen: enabled.includes(source.name), off: !source.isAvailable }"
          >
            <input
              v-model="enabled"
              type="checkbox"
              :value="source.name"
              :disabled="!source.isAvailable && !enabled.includes(source.name)"
            />
            <span>{{ source.displayName }}</span>
            <small v-if="!source.isAvailable">未启用</small>
          </label>
        </div>
      </fieldset>
      <label
        >关键词 <small>标题或摘要命中任一项，留空取最新</small>
        <input
          v-model="keywords"
          aria-label="关键词"
          placeholder="例如 multimodal learning, vision transformer"
        />
      </label>
      <div class="pw-fields">
        <label>排除词<input v-model="exclude" placeholder="例如 survey, review" /></label>
        <label v-if="enabled.includes('arxiv')"
          >arXiv 分类<input v-model="categories" placeholder="cs.AI, cs.CV，留空按系统配置"
        /></label>
      </div>
      <div class="pw-fields" :class="{ dates: !editing }">
        <label v-if="editing"
          >采集频率<select v-model="frequency">
            <option value="manual">仅手动</option>
            <option value="hourly">每小时</option>
            <option value="twice_daily">每 12 小时</option>
            <option value="daily">每天</option>
            <option value="weekly">每周</option>
          </select></label
        >
        <label v-if="!editing"
          >发表起始日<input v-model="from" type="date" :max="to || undefined"
        /></label>
        <label v-if="!editing"
          >发表截止日<input v-model="to" type="date" :min="from || undefined"
        /></label>
        <label
          >每个来源上限<input v-model.number="limit" type="number" min="1" max="100" step="1" required
        /></label>
      </div>
      <small v-if="editing" class="pw-hint"
        >多个词用逗号分隔。频率限制最短间隔，实际采集时间取决于下方定时任务。</small
      >
      <small v-else class="pw-hint"
        >多项用逗号分隔。arXiv
        按指定日期查询，其他来源在返回的候选中筛选。日期不明的论文会被日期条件排除。</small
      >
      <div class="pw-inline toggles">
        <label class="pw-check"
          ><input v-model="pdfOnly" type="checkbox" />仅收录含 PDF 链接的论文</label
        >
        <label v-if="editing" class="pw-check"><input v-model="active" type="checkbox" />启用订阅</label>
        <label v-else class="pw-check"
          ><input v-model="auto" type="checkbox" aria-label="自动快筛" />自动快筛新增论文</label
        >
      </div>
      <div class="pw-note">
        <strong>最多采集 {{ capacity || 0 }} 篇</strong>
        <span v-if="editing">{{
          !active || frequency === 'manual'
            ? '不会自动采集。可随时手动采集，只保存论文信息。'
            : paidSchedule
              ? '已启用定时快筛，符合条件的新增论文可能调用模型并消耗额度。'
              : '保存订阅后，由启用的定时任务按条件采集。'
        }}</span>
        <span v-else-if="auto"
          >仅新增论文调用 {{ model || '未选择模型' }}，每篇一次快筛。不会自动深读。</span
        >
        <span v-else>只保存论文信息，打开 PDF 或深读时获取全文。本次不调用模型。</span>
      </div>
      <p v-if="warning || error" role="alert" class="pw-error">{{ warning || error }}</p>
    </form>
    <template #footer>
      <button class="pw-btn" @click="emit('close')">取消</button>
      <button
        class="pw-btn primary"
        type="submit"
        form="collect-paper"
        :disabled="!!warning || loading || busy || (editing && !name.trim())"
      >
        {{ editing ? '保存订阅' : '开始采集' }}
      </button>
    </template>
  </WorkspaceDialog>
</template>
<style scoped>
.source-options {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(148px, 1fr));
  gap: 8px;
}
.source-options label {
  display: flex;
  align-items: center;
  gap: 8px;
  border: 1px solid var(--line);
  border-radius: 7px;
  padding: 10px;
  cursor: pointer;
  font-size: 13px;
}
.source-options .chosen {
  background: var(--tint);
  border-color: var(--accent);
  color: var(--accent);
}
.source-options .off {
  opacity: 0.56;
  cursor: default;
}
.toggles {
  gap: 18px;
  flex-wrap: wrap;
}
#subscription {
  max-width: 65%;
  margin: 0;
}
</style>
