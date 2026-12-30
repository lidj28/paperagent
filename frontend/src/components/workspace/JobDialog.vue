<script setup lang="ts">
import { computed } from 'vue'
import WorkspaceDialog from './WorkspaceDialog.vue'
import type { JobDetail, JobSummary, RetryPart } from '@/api/discovery'
import { isRunning, jobNames, jobStatus, sourceName } from './discoveryState'

const props = defineProps<{
  job?: JobDetail
  jobs: JobSummary[]
  active?: JobSummary
  error: string
  offline: boolean
  busy: boolean
}>()
const emit = defineEmits<{
  close: []
  select: [id?: string]
  retry: [id: string, part: RetryPart]
  stop: [id: string]
  scope: [id: string]
  open: [paperId: string, runId?: string]
}>()
const done = computed(
  () => props.job?.items.filter((i) => !['pending', 'running'].includes(i.status)).length || 0,
)
const sourceWork = computed(
  () => props.job?.sources.filter((s) => ['failed', 'done'].includes(s.status)).length || 0,
)
const failedSources = computed(
  () =>
    props.job?.sources.filter((s) => ['failed', 'cancelled', 'interrupted'].includes(s.status)).length ||
    0,
)
const failedItems = computed(
  () =>
    props.job?.items.filter((s) => ['failed', 'cancelled', 'interrupted'].includes(s.status)).length ||
    0,
)
const stageNames: Record<string, string> = {
  plan: '规划',
  investigate: '取证',
  refute: '反驳核查',
  finalize: '撰写报告',
  done: '收尾',
}
function when(s: string) {
  return new Date(s).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}
</script>
<template>
  <WorkspaceDialog title="任务记录" icon="history" wide @close="emit('close')">
    <div v-if="offline" class="pw-error">
      进度读取失败，后台任务可能仍在继续。<button class="pw-link" @click="emit('select')">
        重新连接
      </button>
    </div>
    <div v-if="error" class="pw-error">{{ error }}</div>
    <div v-if="!jobs.length && !offline" class="pw-empty">
      <span class="material-symbols-outlined" aria-hidden="true">history</span>
      <strong>暂无任务记录</strong>
      <span>采集论文或选中论文进行批量分析后，可在这里查看进度。</span>
    </div>
    <div v-else class="jobs-grid">
      <nav>
        <button
          v-for="j in jobs"
          :key="j.id"
          :class="{ chosen: j.id === job?.id }"
          @click="emit('select', j.id)"
        >
          <strong>{{ jobNames[j.kind] }}</strong>
          <span>{{ when(j.created_at) }}</span>
          <span :class="j.status">{{ jobStatus[j.status] }}</span>
        </button>
      </nav>
      <div v-if="job" class="job-detail">
        <div class="pw-between">
          <h3>{{ jobNames[job.kind] }}</h3>
          <strong :class="job.status">{{ jobStatus[job.status] }}</strong>
        </div>
        <small v-if="job.options.plan" class="job-plan">
          每源 {{ job.options.plan.max_results }} 篇 ·
          {{ job.options.plan.keywords?.join(' / ') || '最新论文' }}
          {{ job.options.auto_triage ? ' · 自动快筛' : '' }}
        </small>
        <small v-if="job.model_id" class="job-plan">
          {{ job.model_id
          }}<template v-if="job.kind === 'deep'"> · 每篇最多 {{ job.options.budget }} 轮</template>
        </small>
        <div v-if="job.sources.length" class="source-results">
          <div v-for="s in job.sources" :key="s.source">
            <strong>{{ sourceName(s.source) }}</strong>
            <span v-if="s.fetched !== undefined"
              >获取 {{ s.fetched }} · 排除 {{ s.filtered }} · 重复 {{ s.duplicated }} · 新增
              {{ s.stored }}</span
            >
            <span v-else>{{ jobStatus[s.status] }}</span>
            <span v-if="s.error" class="pw-error">{{ s.error }}</span>
          </div>
        </div>
        <div v-if="job.error" class="pw-error">{{ job.error }}</div>
        <div class="progress">
          <div class="pw-between">
            <span v-if="job.phase === 'collect'"
              >来源 {{ sourceWork }}/{{ job.sources.length }} · 新增 {{ job.counts.total }} 篇</span
            >
            <span v-else
              >{{ job.phase === 'triage' ? '快筛' : '深读' }}进度 {{ done }}/{{ job.counts.total }}
              <template v-if="job.phase === 'triage'"> · 值得深读 {{ job.counts.worth }}</template>
            </span>
            <small v-if="job.counts.failed" class="pw-error">{{ job.counts.failed }} 篇失败</small>
          </div>
          <progress
            :max="job.phase === 'collect' ? job.sources.length : job.counts.total || 1"
            :value="job.phase === 'collect' ? sourceWork : done"
          ></progress>
        </div>
        <p v-if="isRunning(job)" class="pw-hint">
          {{
            job.status === 'stopping'
              ? '已停止分发，正在处理的项目结束后停止。'
              : '关闭此窗口不影响后台执行。停止后续任务会保留正在处理的项目。'
          }}
        </p>
        <ol class="job-items">
          <li v-for="item in job.items" :key="item.paper_id">
            <button @click="emit('open', item.paper_id, item.run_id)">
              <span>{{ item.title }}</span>
              <small v-if="item.reason">{{ item.reason }}</small>
              <small v-if="item.run_id" class="run"
                >{{ item.paused ? '已暂停 · ' : ''
                }}{{
                  item.stage
                    ? (stageNames[item.stage] || item.stage) + ' · ' + (item.rounds || 0) + ' 轮 · '
                    : ''
                }}查看运行 ↗</small
              >
            </button>
            <small :class="item.status">{{
              item.worth_reading === true
                ? '值得深读'
                : item.worth_reading === false
                  ? '暂缓'
                  : jobStatus[item.status]
            }}</small>
          </li>
        </ol>
      </div>
      <div v-else-if="!offline" class="pw-empty">正在读取任务…</div>
    </div>
    <template #footer>
      <button
        v-if="job && isRunning(job)"
        class="pw-btn danger"
        :disabled="busy || job.status === 'stopping'"
        @click="emit('stop', job.id)"
      >
        停止后续任务
      </button>
      <template v-else-if="job">
        <button
          v-if="failedSources"
          class="pw-btn"
          :disabled="!!active || busy"
          @click="emit('retry', job.id, 'sources')"
        >
          重试 {{ failedSources }} 个来源
        </button>
        <button
          v-if="failedItems"
          class="pw-btn"
          :disabled="!!active || busy"
          @click="emit('retry', job.id, 'items')"
        >
          重试 {{ failedItems }} 篇论文
        </button>
      </template>
      <button class="pw-btn" @click="emit('close')">返回</button>
      <button
        v-if="job && job.items.length && !isRunning(job)"
        class="pw-btn primary"
        @click="emit('scope', job.id)"
      >
        查看本批论文
      </button>
    </template>
  </WorkspaceDialog>
</template>
<style scoped>
.jobs-grid {
  display: grid;
  grid-template-columns: 168px minmax(0, 1fr);
  gap: 20px;
  min-height: 320px;
}
.jobs-grid nav {
  display: flex;
  flex-direction: column;
  gap: 5px;
  max-height: 54vh;
  overflow: auto;
  padding-right: 4px;
}
.jobs-grid nav button {
  display: grid;
  gap: 5px;
  text-align: left;
  padding: 12px;
  background: transparent;
  color: var(--muted);
  border: 1px solid transparent;
  border-radius: 8px;
  font-size: 12px;
}
.jobs-grid nav button strong {
  color: var(--ink);
  font-size: 14px;
}
.jobs-grid nav button:hover,
.jobs-grid nav button.chosen {
  background: var(--tint);
  border-color: var(--line);
}
.job-detail {
  min-width: 0;
  overflow-wrap: anywhere;
}
.job-detail h3 {
  font-size: 16px;
}
.job-plan {
  display: block;
  color: var(--muted);
  margin-top: 8px;
}
.source-results {
  padding: 10px 13px;
  background: var(--surface-alt);
  border-radius: 8px;
  margin-top: 14px;
  font-size: 12px;
}
.source-results div {
  display: flex;
  justify-content: space-between;
  gap: 6px;
  flex-wrap: wrap;
  padding: 5px 0;
}
.source-results span {
  color: var(--muted);
}
.progress {
  font-size: 13px;
  margin: 19px 0 9px;
}
progress {
  width: 100%;
  height: 6px;
  border: none;
  appearance: none;
}
progress::-webkit-progress-bar {
  background: var(--line);
  border-radius: 8px;
}
progress::-webkit-progress-value {
  background: var(--accent);
  border-radius: 8px;
}
.jobs-grid .running,
.jobs-grid .run {
  color: var(--accent);
}
.jobs-grid .done {
  color: var(--good);
}
.jobs-grid .partial,
.jobs-grid .failed,
.jobs-grid .interrupted {
  color: var(--c-alert);
}
.job-items {
  max-height: 36vh;
  overflow: auto;
  margin: 0;
  padding: 0;
}
.job-items li {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 16px;
  padding: 12px 4px;
  border-bottom: 1px solid var(--line);
}
.job-items button {
  display: grid;
  gap: 5px;
  background: transparent;
  color: inherit;
  border: none;
  padding: 0;
  text-align: left;
  line-height: 1.45;
}
.job-items button:hover {
  color: var(--accent);
}
.job-items small {
  flex: none;
  color: var(--muted);
}
@media (max-width: 680px) {
  .jobs-grid {
    display: block;
  }
  .jobs-grid nav {
    flex-direction: row;
    margin-bottom: 16px;
  }
  .jobs-grid nav button {
    flex: none;
  }
}
</style>
