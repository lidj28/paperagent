<script setup lang="ts">
import { computed, onActivated, onBeforeUnmount, onDeactivated, ref } from 'vue'
import {
  getSubscriptions,
  createSubscription,
  updateSubscription,
  deleteSubscription,
  crawlSubscription,
  getSourcesHealth,
  type Subscription,
  type SubscriptionInput,
  type SourceHealth,
  type CrawlResult,
} from '@/api/subscriptions'
import {
  getSchedulerStatus,
  startScheduler,
  stopScheduler,
  updateTask,
  runTask,
  type SchedulerTask,
  type SchedulerStatus,
} from '@/api/scheduler'
import { useToast } from '@/composables/useToast'
import { getAgentProfiles, type AgentProfile } from '@/api/agentProfiles'
import { failureReason, formatTiming, sourceName } from './discoveryState'
import CollectionDialog from './CollectionDialog.vue'
import WorkspaceDialog from './WorkspaceDialog.vue'
import ScheduleDialog from './ScheduleDialog.vue'
import SchedulerLogs from './SchedulerLogs.vue'

const emit = defineEmits<{ viewSubscription: [id: string, name: string] }>()
const toast = useToast()
const subscriptions = ref<Subscription[]>([])
const tasks = ref<SchedulerTask[]>([])
const profiles = ref<AgentProfile[]>([])
const status = ref<SchedulerStatus>()
const health = ref<SourceHealth[]>([])
const healthError = ref('')
const loading = ref(true)
const failure = ref('')
const revision = ref(0)
const work = ref('')
const editing = ref<Subscription>()
const editOpen = ref(false)
const editError = ref('')
const timing = ref<SchedulerTask>()
const result = ref<CrawlResult>()
const confirmAction = ref<{
  title: string
  description: string
  label: string
  action: () => Promise<void>
}>()
const paid = (task: SchedulerTask) => ['crawl_and_analyze', 'daily_digest'].includes(task.task_type)
const hasScreening = computed(() =>
  tasks.value.some((t) => t.enabled && t.task_type === 'crawl_and_analyze'),
)
const hasCrawl = computed(() => tasks.value.some((t) => t.enabled && t.task_type === 'crawl'))
const terms: Record<string, string> = {
  manual: '仅手动',
  hourly: '每小时',
  twice_daily: '每 12 小时',
  daily: '每天',
  weekly: '每周',
}
const activeSubs = computed(() =>
  subscriptions.value.filter((s) => s.enabled && s.crawlFrequency !== 'manual' &&
    tasks.value.some(t => t.enabled && ['crawl', 'crawl_and_analyze'].includes(t.task_type)
      && (!t.subscription_id || t.subscription_id === s.id))),
)
const names = computed(() => new Map(subscriptions.value.map((s) => [s.id, s.name])))
const summary = computed(() => {
  if (!status.value?.running) return '调度已暂停，仍可手动采集'
  if (!hasCrawl.value && !hasScreening.value) return '没有启用定时采集任务'
  if (!activeSubs.value.length) return '当前没有参与定时采集的订阅'
  return activeSubs.value.length + ' 条订阅按频率参与定时采集'
})
function dateTime(input?: string) {
  if (!input) return '暂无'
  return new Date(input).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}
function describe(task: SchedulerTask) {
  const scope = task.subscription_id
    ? names.value.get(task.subscription_id) || '关联订阅已移除'
    : '全部到期订阅'
  if (task.task_type === 'crawl') return scope + ' · 只保存论文信息'
  if (task.task_type === 'crawl_and_analyze') {
    const profile = task.profile_id
      ? profiles.value.find(p => p.id === task.profile_id)?.name || '关联方案不可用'
      : '全局活跃模型'
    const concurrency = Number(task.params?.concurrency || 1)
    return scope + ' · ' + profile + ' · 每次最多快筛 ' + (task.params?.max_papers || 50) + ' 篇 · ' +
      (concurrency === 1 ? '逐篇处理' : concurrency + ' 篇并发')
  }
  if (task.task_type === 'daily_digest') return '根据近期已分析论文生成研究摘要'
  if (task.task_type === 'cleanup') return '清理 ' + (task.params?.days || 30) + ' 天前的执行日志'
  return task.description
}
let sequence = 0
let timer: ReturnType<typeof setTimeout> | undefined
let online = false
async function refresh() {
  clearTimeout(timer)
  const n = ++sequence
  failure.value = ''
  try {
    const [subs, states, sources, choices] = await Promise.allSettled([
      getSubscriptions(),
      getSchedulerStatus(),
      getSourcesHealth(),
      getAgentProfiles(),
    ])
    if (n !== sequence) return
    if (subs.status === 'fulfilled') subscriptions.value = subs.value.subscriptions
    if (choices.status === 'fulfilled') profiles.value = choices.value
    if (states.status === 'fulfilled') {
      tasks.value = states.value.tasks
      status.value = states.value.status
    }
    if (sources.status === 'fulfilled') {
      health.value = sources.value.sources
      healthError.value = ''
    } else healthError.value = failureReason(sources.reason)
    if (subs.status === 'rejected') failure.value = failureReason(subs.reason)
    else if (states.status === 'rejected') failure.value = failureReason(states.reason)
    else if (choices.status === 'rejected') failure.value = failureReason(choices.reason)
    revision.value++
  } finally {
    if (n === sequence) {
      loading.value = false
      if (online) timer = setTimeout(refresh, status.value?.tasks_running ? 3500 : 30000)
    }
  }
}
onActivated(() => {
  online = true
  void refresh()
})
function pause() {
  online = false
  clearTimeout(timer)
}
onDeactivated(pause)
onBeforeUnmount(pause)

async function perform(key: string, action: () => Promise<string>) {
  if (work.value) return
  work.value = key
  try {
    const message = await action()
    if (message) toast.success(message)
  } catch (e) {
    toast.error(failureReason(e))
  } finally {
    await refresh()
    work.value = ''
  }
}
function ask(title: string, description: string, label: string, action: () => Promise<void>) {
  confirmAction.value = { title, description, label, action }
}
function accept() {
  const action = confirmAction.value?.action
  confirmAction.value = undefined
  if (action) void action()
}
function edit(s?: Subscription) {
  editing.value = s
  editError.value = ''
  editOpen.value = true
}
async function save(input: SubscriptionInput) {
  if (work.value) return
  editError.value = ''
  work.value = 'save'
  try {
    if (editing.value) await updateSubscription(editing.value.id, input)
    else await createSubscription(input)
    editOpen.value = false
    await refresh()
    toast.success('订阅已保存')
  } catch (e) {
    editError.value = failureReason(e)
  } finally {
    work.value = ''
  }
}
function remove(s: Subscription) {
  ask(
    '删除订阅',
    '将删除「' + s.name + '」及其关联关系。已收录论文、评分和阅读记录会保留。',
    '删除订阅',
    () =>
      perform(s.id, async () => {
        await deleteSubscription(s.id)
        return '订阅已删除'
      }),
  )
}
function collect(s: Subscription) {
  result.value = undefined
  return perform(s.id, async () => {
    const response = await crawlSubscription(s.id)
    result.value = response.result
    if (!response.success) throw new Error(response.result.errors[0] || '订阅来源均未采集成功')
    return ''
  })
}
function switchScheduler() {
  const start = !status.value?.running
  const action = () =>
    perform('scheduler', async () => {
      if (start) await startScheduler()
      else await stopScheduler()
      return start ? '调度已开启' : '调度已暂停'
    })
  if (start && tasks.value.some((t) => t.enabled && paid(t)))
    ask('开启调度', '已启用的快筛或摘要任务会按计划调用模型，可能消耗额度。', '开启调度', action)
  else if (!start)
    ask('暂停调度', '所有定时任务将暂停。已保存的订阅与执行时间会保留。', '暂停调度', action)
  else void action()
}
function toggle(task: SchedulerTask) {
  const action = () =>
    perform(task.id, async () => {
      await updateTask(task.id, { enabled: !task.enabled })
      return task.enabled ? '已关闭任务' : '已启用任务'
    })
  if (!task.enabled && paid(task))
    ask(
      '启用「' + task.name + '」',
      describe(task) + '。将按计划调用模型并消耗额度。',
      '启用任务',
      action,
    )
  else void action()
}
function run(task: SchedulerTask) {
  const action = () =>
    perform(task.id, async () => {
      const response = await runTask(task.id)
      if (response.result?.error) throw new Error(response.result.error)
      return response.result?.message || '执行完成，结果见执行记录'
    })
  if (paid(task) || task.task_type === 'cleanup') {
    ask(
      '执行「' + task.name + '」',
      describe(task) + (paid(task) ? '。本次执行可能消耗模型额度。' : '。清理后无法恢复。'),
      '立即执行',
      action,
    )
  } else void action()
}
function timingSaved() {
  timing.value = undefined
  toast.success('已更新定时设置')
  void refresh()
}
</script>

<template>
  <div class="discovery schedules">
    <div v-if="failure" class="pw-error" role="alert">
      {{ failure }} <button class="pw-link" @click="refresh">重试</button>
    </div>
    <section>
      <header class="pw-between">
        <div>
          <h2>
            论文订阅 <small>{{ subscriptions.length }} 条</small>
          </h2>
          <p>保存来源和筛选条件。立即采集只更新论文库，不调用模型。</p>
        </div>
        <div class="pw-inline">
          <button class="pw-icon" aria-label="刷新订阅与任务" title="刷新" @click="refresh">
            <span class="material-symbols-outlined">refresh</span>
          </button>
          <button class="pw-btn primary" aria-label="新建订阅" :disabled="!!work" @click="edit()">
            <span class="material-symbols-outlined" aria-hidden="true">add</span>新建订阅
          </button>
        </div>
      </header>
      <div v-if="!subscriptions.length" class="empty">
        <span class="material-symbols-outlined" aria-hidden="true">rss_feed</span>
        {{ loading ? '正在加载订阅…' : '还没有订阅。可以从一个研究方向开始，先手动采集一次。' }}
      </div>
      <div v-else class="subscriptions">
        <article v-for="s in subscriptions" :key="s.id" class="sub">
          <div class="pw-between">
            <h3>{{ s.name }}</h3>
            <span class="tag" :class="{ highlight: s.enabled && s.crawlFrequency !== 'manual' }">{{
              s.enabled ? terms[s.crawlFrequency] || s.crawlFrequency : '已停用'
            }}</span>
          </div>
          <p v-if="s.description">{{ s.description }}</p>
          <div class="tags">
            <span v-for="source in s.sources" :key="source" class="tag">{{ sourceName(source) }}</span>
            <span v-if="s.pdfOnly" class="tag">需有 PDF</span>
            <small>每源最多 {{ s.maxResultsPerSource }} 篇</small>
          </div>
          <p class="query">
            {{ s.keywords?.join(' · ') || '最新论文' }}
            <span v-if="s.arxivCategories?.length"> · {{ s.arxivCategories.join(' / ') }}</span>
          </p>
          <p v-if="s.exclude?.length">排除 {{ s.exclude.join('、') }}</p>
          <div class="sub-meta pw-between">
            <button
              class="pw-link"
              aria-label="查看订阅论文"
              @click="emit('viewSubscription', s.id, s.name)"
            >
              收录 {{ s.paperCount || 0 }} 篇
            </button>
            <small>{{ s.lastCrawlAt ? '上次采集 ' + dateTime(s.lastCrawlAt) : '尚未采集' }}</small>
          </div>
          <div v-if="result?.subscription_id === s.id" class="pw-note" role="status">
            <span
              >新增 {{ result.papers_stored }} 篇 · 已有 {{ result.papers_duplicated }} 篇 · 已过滤
              {{ result.papers_filtered || 0 }} 篇</span
            >
            <span v-for="issue in result.errors" :key="issue" class="alert">{{ issue }}</span>
          </div>
          <div class="sub-actions pw-inline">
            <button class="pw-btn small" :disabled="!!work" @click="collect(s)">
              {{ work === s.id ? '处理中…' : '立即采集' }}
            </button>
            <button class="pw-btn small" aria-label="编辑订阅" :disabled="!!work" @click="edit(s)">
              编辑
            </button>
            <button
              class="pw-icon"
              aria-label="删除订阅"
              title="删除订阅"
              :disabled="!!work"
              @click="remove(s)"
            >
              <span class="material-symbols-outlined">delete</span>
            </button>
          </div>
        </article>
      </div>
    </section>

    <section v-if="status">
      <header class="pw-between">
        <div>
          <h2>
            定时任务
            <small :class="{ active: status.running }">{{ status.running ? '运行中' : '已暂停' }}</small>
          </h2>
          <p>{{ summary }} · 已启用 {{ status.tasks_enabled }} / {{ status.tasks_total }} 项</p>
        </div>
        <button class="pw-btn" :disabled="!!work" @click="switchScheduler">
          {{ status.running ? '暂停调度' : '开启调度' }}
        </button>
      </header>
      <p v-if="hasCrawl && hasScreening" class="notice">
        普通采集的定时新增论文也会进入已启用且范围匹配的快筛任务。已快筛或已深读的论文会跳过。
      </p>
      <article v-for="task in tasks" :key="task.id" class="schedule-row">
        <div>
          <h3>
            {{ task.name }}
            <span v-if="paid(task)" class="tag cost">调用模型</span>
            <span v-if="task.status === 'running'" class="tag highlight">执行中</span>
          </h3>
          <p>{{ describe(task) }}</p>
          <p v-if="task.task_type === 'crawl_and_analyze' && task.enabled" class="pending-count">
            待快筛 {{ task.pending_count ?? 0 }} 篇
          </p>
          <p v-if="task.last_error" class="alert">{{ task.last_error }}</p>
        </div>
        <div class="timing">
          <span>{{ formatTiming(task.schedule, task.interval_hours) }}</span>
          <p v-if="task.next_run">下次 {{ dateTime(task.next_run) }}</p>
          <p v-else>
            {{ !task.enabled ? '已关闭' : !status.running ? '等待调度开启' : '暂无下次执行时间' }}
          </p>
        </div>
        <div class="pw-inline actions">
          <button
            class="pw-btn small"
            :disabled="!!work || task.status === 'running'"
            :aria-label="'执行' + task.name"
            @click="run(task)"
          >
            {{ work === task.id ? '处理中…' : '执行一次' }}
          </button>
          <button
            class="pw-icon"
            :disabled="!!work"
            :aria-label="'编辑' + task.name"
            title="定时设置"
            @click="timing = task"
          >
            <span class="material-symbols-outlined">edit_calendar</span>
          </button>
          <button
            class="toggle"
            role="switch"
            :aria-checked="task.enabled"
            :aria-label="task.name"
            :disabled="!!work"
            @click="toggle(task)"
          >
            <i />
          </button>
        </div>
      </article>
    </section>
    <SchedulerLogs v-if="!loading" :tasks="tasks" :revision="revision" />

    <section>
      <header class="pw-between">
        <h2>来源状态</h2>
        <small>本次服务启动以来</small>
      </header>
      <p v-if="healthError" class="alert">{{ healthError }}</p>
      <div class="health">
        <article v-for="source in health" :key="source.source">
          <div class="pw-between">
            <strong>{{ source.display_name || sourceName(source.source) }}</strong>
            <small v-if="!source.is_available">未启用</small>
            <small v-else-if="source.retry_after_seconds" class="alert"
              >限流 · {{ source.retry_after_seconds }} 秒后重试</small
            >
            <small v-else-if="source.circuit_state === 'open'" class="alert">暂时熔断</small>
            <small v-else-if="source.circuit_state === 'half_open'">恢复中</small>
            <small v-else-if="source.consecutive_failures" class="alert"
              >连续失败 {{ source.consecutive_failures }} 次</small
            >
            <small v-else :class="{ active: source.request_count }">{{
              source.request_count ? '可用' : '尚未请求'
            }}</small>
          </div>
          <p>请求 {{ source.request_count || 0 }} 次 · 失败 {{ source.error_count || 0 }} 次</p>
        </article>
      </div>
    </section>
    <CollectionDialog
      v-if="editOpen"
      editing
      :subscription="editing"
      :busy="!!work"
      :error="editError"
      :paid-schedule="hasScreening"
      @close="editOpen = false"
      @save="save"
    />
    <ScheduleDialog v-if="timing" :task="timing" :subscriptions="subscriptions" :profiles="profiles"
      @close="timing = undefined" @saved="timingSaved" />
    <WorkspaceDialog
      v-if="confirmAction"
      :title="confirmAction.title"
      icon="info"
      @close="confirmAction = undefined"
    >
      <div>{{ confirmAction.description }}</div>
      <template #footer>
        <button class="pw-btn" @click="confirmAction = undefined">取消</button>
        <button class="pw-btn primary" @click="accept">{{ confirmAction.label }}</button>
      </template>
    </WorkspaceDialog>
  </div>
</template>
<style scoped>
.discovery.schedules {
  height: auto;
  max-width: 1300px;
  margin: auto;
  gap: 16px;
}
.schedules > section {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 20px 22px;
}
.schedules :deep(section > header) {
  margin-bottom: 17px;
  flex-wrap: wrap;
  gap: 12px;
}
.schedules :deep(h2) {
  font-size: 17px;
  line-height: 1.5;
  font-weight: 650;
  margin: 0;
}
h3 {
  font-size: 14px;
  line-height: 1.5;
  font-weight: 600;
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
  margin: 0;
}
small,
p {
  font-size: 12px;
  font-weight: 400;
  color: var(--muted);
  line-height: 1.65;
}
h2 small {
  margin-left: 6px;
}
.active {
  color: var(--good);
}
.alert {
  color: var(--c-alert);
}
p {
  margin: 3px 0 0;
  overflow-wrap: anywhere;
}
.subscriptions,
.health {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(330px, 100%), 1fr));
  gap: 12px;
}
.sub {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 6px;
  padding: 17px 18px;
  border: 1px solid var(--line);
  border-radius: 9px;
  overflow-wrap: anywhere;
}
.sub h3 {
  font-size: 16px;
}
.tag {
  display: inline-block;
  flex: none;
  font-size: 12px;
  line-height: 1.55;
  font-weight: 400;
  padding: 2px 7px;
  border-radius: 5px;
  color: var(--muted);
  background: var(--surface-alt);
}
.tag.highlight {
  background: var(--tint);
  color: var(--accent);
}
.tags,
.sub-actions,
.sub-meta,
.empty {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.tags {
  margin: 4px 0;
}
.query {
  font-size: 13px;
  color: var(--body);
}
.sub-meta {
  margin-top: auto;
  padding: 8px 0;
}
.sub-actions {
  border-top: 1px solid var(--line);
  padding-top: 12px;
}
.sub-actions .pw-icon {
  margin-left: auto;
}
.sub-actions .pw-icon:hover {
  color: var(--c-alert);
}
.empty {
  padding: 24px 0 16px;
  justify-content: center;
  color: var(--muted);
  font-size: 13px;
}
.schedule-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(125px, 20%) auto;
  align-items: center;
  padding: 15px 0;
  border-top: 1px solid var(--line);
  gap: 15px;
  overflow-wrap: anywhere;
}
.schedule-row:last-child {
  padding-bottom: 0;
}
.timing {
  font-size: 13px;
  color: var(--body);
  font-variant-numeric: tabular-nums;
}
.actions {
  gap: 14px;
}
.toggle {
  display: flex;
  align-items: center;
  width: 35px;
  height: 21px;
  border: 1px solid var(--line);
  padding: 3px;
  background: var(--surface-alt);
  border-radius: 12px;
}
.toggle i {
  background: var(--muted);
  width: 13px;
  height: 13px;
  border-radius: 50%;
  display: block;
  transition: transform 0.16s;
}
.toggle[aria-checked='true'] {
  background: var(--accent);
  border-color: var(--accent);
}
.toggle[aria-checked='true'] i {
  background: var(--on-accent);
  transform: translateX(14px);
}
.cost,
.notice {
  color: var(--accent);
  background: var(--tint);
}
.notice {
  padding: 9px 12px;
  border-radius: 7px;
  margin-bottom: 12px;
}
.health {
  grid-template-columns: repeat(auto-fit, minmax(min(230px, 100%), 1fr));
}
.health article {
  border-top: 1px solid var(--line);
  padding: 10px 0 2px;
  font-size: 13px;
}
.health strong {
  font-weight: 500;
}
@container (min-width:950px) {
  .subscriptions:has(.sub:only-child) .sub {
    display: grid;
    grid-template-columns: 1fr auto;
    align-items: center;
    gap: 3px 25px;
  }
  .subscriptions:has(.sub:only-child) .sub > * {
    grid-column: 1;
  }
  .subscriptions:has(.sub:only-child) .sub > .sub-meta {
    grid-column: 2;
    grid-row: 1;
    gap: 19px;
  }
  .subscriptions:has(.sub:only-child) .sub > .sub-actions {
    grid-column: 2;
    grid-row: 2 / 4;
    border: none;
    justify-content: flex-end;
    padding: 0;
  }
  .subscriptions:has(.sub:only-child) .sub > .pw-note {
    grid-column: 1/-1;
    margin-top: 6px;
  }
  .subscriptions:has(.sub:only-child) .sub > .pw-between:first-child {
    justify-content: flex-start;
  }
  .sub-actions .pw-icon {
    margin: 0;
  }
}
@container (max-width:820px) {
  .schedules > section {
    padding: 15px;
  }
  .schedule-row {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 10px;
  }
  .schedule-row > div:first-child {
    grid-column: 1/-1;
  }
  .actions {
    gap: 8px;
  }
}
@container (max-width:400px) {
  .schedule-row {
    grid-template-columns: minmax(0, 1fr);
  }
  .sub {
    padding: 12px;
  }
}
</style>
