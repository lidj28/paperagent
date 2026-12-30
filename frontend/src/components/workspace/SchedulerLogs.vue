<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { getSchedulerLogs, getDailyDigest, type DailyDigest, type SchedulerLog, type SchedulerTask } from '@/api/scheduler'
import WorkspaceDialog from './WorkspaceDialog.vue'
import { failureReason } from './discoveryState'

const props = defineProps<{ tasks: SchedulerTask[]; revision: number }>()
const task = ref('')
const status = ref('')
const logs = ref<SchedulerLog[]>([])
const page = ref(1)
const total = ref(0)
const size = 8
const pages = computed(() => Math.max(1, Math.ceil(total.value / size)))
const error = ref('')
const busy = ref(false)
const digest = ref<DailyDigest>()
const opening = ref(false)
async function openDigest(id: string) {
  opening.value = true
  error.value = ''
  try {
    digest.value = await getDailyDigest(id)
  } catch (e) {
    error.value = failureReason(e)
  } finally {
    opening.value = false
  }
}
const labels = { success: '已完成', completed: '已完成', failed: '失败', running: '进行中' }
let version = 0
function summary(log: SchedulerLog) {
  const result = log.result
  if (log.error) return log.error
  if (!result) return log.status === 'running' ? '任务执行中' : '暂无详情'
  const details = []
  if (typeof result.total_fetched === 'number') details.push('获取 ' + result.total_fetched + ' 篇')
  if (typeof result.total_stored === 'number') details.push('新增 ' + result.total_stored + ' 篇')
  if (typeof result.triaged === 'number') details.push('快筛 ' + result.triaged + ' 篇')
  if (typeof result.worth_reading === 'number') details.push('值得深读 ' + result.worth_reading + ' 篇')
  if (result.triage_failed) details.push('快筛失败 ' + result.triage_failed + ' 篇')
  if (result.pending) details.push('待下次快筛 ' + result.pending + ' 篇')
  if (result.model_id) details.push('模型 ' + result.model_id)
  if (result.total_analyzed) details.push('已深读 ' + result.total_analyzed + ' 篇')
  if (typeof result.logs_cleaned === 'number') details.push('清理 ' + result.logs_cleaned + ' 条')
  if (Array.isArray(result.errors) && result.errors.length) details.push(result.errors.join(' / '))
  if (result.message) details.push(result.message)
  return details.join(' · ') || '执行完成'
}
async function load(target = page.value) {
  const id = ++version
  error.value = ''
  busy.value = true
  try {
    const result = await getSchedulerLogs({
      task_id: task.value || undefined,
      status: status.value || undefined,
      page: target,
      page_size: size,
    })
    if (version !== id) return
    total.value = result.total
    if (target > pages.value) {
      void load(pages.value)
      return
    }
    logs.value = result.logs
    page.value = target
  } catch (e) {
    if (version === id) error.value = failureReason(e)
  } finally {
    if (version === id) busy.value = false
  }
}
watch([task, status], () => load(1))
watch(
  () => props.revision,
  () => load(),
)
onMounted(() => load())
</script>
<template>
  <section>
    <header class="pw-between">
      <h2>
        执行记录 <small>{{ total }} 条</small>
      </h2>
      <div class="pw-inline">
        <select v-model="task" aria-label="按任务筛选">
          <option value="">全部任务</option>
          <option v-for="t in tasks" :key="t.id" :value="t.id">{{ t.name }}</option>
        </select>
        <select v-model="status" aria-label="按执行结果筛选">
          <option value="">全部状态</option>
          <option value="success">已完成</option>
          <option value="failed">失败</option>
          <option value="running">进行中</option>
        </select>
      </div>
    </header>
    <p v-if="error" class="pw-error">
      {{ error }} <button class="pw-link" @click="load()">重试</button>
    </p>
    <p v-else-if="!logs.length" class="empty">
      {{ busy ? '正在加载执行记录…' : '还没有符合条件的执行记录' }}
    </p>
    <article v-for="log in logs" v-else :key="log.id">
      <time>{{ new Date(log.startedAt).toLocaleString('zh-CN', { hour12: false }) }}</time>
      <strong>{{ log.taskName }}</strong>
      <span :class="log.status">{{ labels[log.status] }}</span>
      <span class="message">{{ summary(log) }}
        <button v-if="typeof log.result?.report_id === 'string'" class="pw-link"
          :disabled="opening" @click="openDigest(log.result.report_id)">查看摘要</button>
      </span>
      <small>{{ log.durationMs == null ? '' : (log.durationMs / 1000).toFixed(1) + ' 秒' }}</small>
    </article>
    <WorkspaceDialog v-if="digest" :title="digest.title" icon="summarize" wide @close="digest = undefined">
      <div class="digest">{{ digest.content }}</div>
    </WorkspaceDialog>
    <footer v-if="pages > 1" class="pw-inline">
      <button class="pw-btn small" :disabled="busy || page <= 1" @click="load(page - 1)">上一页</button>
      {{ page }} / {{ pages }}
      <button class="pw-btn small" :disabled="busy || page >= pages" @click="load(page + 1)">
        下一页
      </button>
    </footer>
  </section>
</template>
<style scoped>
.digest {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  line-height: 1.8;
  user-select: text;
}
article {
  display: grid;
  grid-template-columns: 155px minmax(95px, 1fr) 58px minmax(140px, 3fr) 68px;
  align-items: center;
  gap: 12px;
  padding: 13px 0;
  border-top: 1px solid var(--line);
  font-size: 13px;
  overflow-wrap: anywhere;
}
header,
.pw-inline {
  flex-wrap: wrap;
}
article strong {
  font-weight: 500;
}
time,
small,
footer,
.empty {
  font-size: 12px;
  color: var(--muted);
}
small {
  text-align: right;
  font-weight: 400;
}
.message {
  color: var(--body);
}
.success,
.completed {
  color: var(--good);
}
.failed {
  color: var(--c-alert);
}
.running {
  color: var(--accent);
}
.empty {
  padding: 20px 0;
  text-align: center;
}
footer {
  justify-content: flex-end;
}
@container (max-width:830px) {
  article {
    grid-template-columns: 1fr 72px;
  }
  article strong {
    grid-area: 1/1;
  }
  article span:not(.message) {
    grid-area: 1/2;
    text-align: right;
  }
  .message {
    grid-column: 1/-1;
  }
  select {
    max-width: 145px;
  }
}
</style>
