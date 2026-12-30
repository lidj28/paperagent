<script setup lang="ts">
import { computed, ref } from 'vue'
import { updateTask, type SchedulerTask } from '@/api/scheduler'
import type { Subscription } from '@/api/subscriptions'
import type { AgentProfile } from '@/api/agentProfiles'
import { failureReason, readTiming, toCron } from './discoveryState'
import WorkspaceDialog from './WorkspaceDialog.vue'

const props = defineProps<{ task: SchedulerTask; subscriptions: Subscription[]; profiles: AgentProfile[] }>()
const emit = defineEmits<{ close: []; saved: [] }>()
const start = readTiming(props.task.schedule)
const mode = ref(!props.task.schedule && props.task.interval_hours ? 'interval' : start.mode)
const time = ref(start.time)
const cron = ref(props.task.schedule)
const interval = ref(props.task.interval_hours || 1)
const scope = ref(props.task.subscription_id || '')
const profile = ref(props.task.profile_id || '')
const collecting = computed(() => ['crawl', 'crawl_and_analyze'].includes(props.task.task_type))
const active = computed(() => props.subscriptions.filter(s => s.enabled && s.crawlFrequency !== 'manual'))
const selected = computed(() => props.profiles.find(p => p.id === profile.value))
const maximum = ref(Number(props.task.params?.max_papers ?? 50))
const concurrency = ref(Number(props.task.params?.concurrency ?? 1))
const screening = computed(() => props.task.task_type === 'crawl_and_analyze')
const days = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']
const busy = ref(false)
const error = ref('')
async function save() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const timing = mode.value === 'interval'
      ? { intervalHours: interval.value }
      : { cron: toCron(mode.value, time.value, cron.value) }
    await updateTask(props.task.id, {
      ...timing,
      ...(collecting.value && { subscriptionId: scope.value || null }),
      ...(screening.value && {
        params: { ...props.task.params, max_papers: maximum.value, concurrency: concurrency.value },
        profileId: profile.value || null,
      }),
    })
    emit('saved')
  } catch (e) {
    error.value = failureReason(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <WorkspaceDialog title="定时设置" icon="schedule" @close="emit('close')">
    <form id="task-timing" class="pw-form" @submit.prevent="save">
      <h3>{{ task.name }}</h3>
      <div class="pw-fields">
        <label
          >重复周期
          <select v-model="mode">
            <option value="daily">每天</option>
            <option value="interval">每隔数小时</option>
            <option v-for="(day, i) in days" :key="day" :value="day">
              每周{{ '一二三四五六日'[i] }}
            </option>
            <option value="custom">自定义 Cron</option>
          </select>
        </label>
        <label v-if="mode === 'custom'"
          >Cron 表达式<input v-model="cron" required placeholder="0 8 * * mon-fri"
        /></label>
        <label v-else-if="mode === 'interval'"
          >间隔小时数<input v-model.number="interval" type="number" min="1" max="8760" step="1" required
        /></label>
        <label v-else
          >执行时间<input v-model="time" type="time" required
        /></label>
      </div>
      <small class="pw-hint"
        >按服务所在时区执行。<template v-if="mode === 'custom'"
          >依次填写分、时、日、月、星期，周一为 0，周日为 6。</template
        ></small
      >
      <label v-if="collecting">订阅范围
        <select v-model="scope">
          <option value="">全部到期订阅</option>
          <option v-if="scope && !active.some(s => s.id === scope)" :value="scope" disabled>原订阅已移除或不参与定时</option>
          <option v-for="s in active" :key="s.id" :value="s.id">{{ s.name }}</option>
        </select>
      </label>
      <small v-if="collecting" class="pw-hint">任务触发时只采集已到期的订阅。要按小时采集，请同时设置订阅频率和任务间隔。</small>
      <label v-if="screening">快筛方案
        <select v-model="profile">
          <option value="">使用全局活跃模型</option>
          <option v-if="profile && !selected" :value="profile" disabled>原方案不可用</option>
          <option v-for="p in profiles" :key="p.id" :value="p.id">{{ p.name }}</option>
        </select>
      </label>
      <small v-if="screening" class="pw-hint">快筛只使用方案绑定的模型，未绑定时使用全局活跃模型。不会启动深读工具。</small>
      <div v-if="screening" class="pw-fields">
        <label>每次快筛上限<input v-model.number="maximum" type="number" min="1" max="100" step="1" required /></label>
        <label>快筛并发数
          <select v-model.number="concurrency">
            <option v-for="n in 4" :key="n" :value="n">{{ n === 1 ? '1（逐篇）' : n }}</option>
          </select>
        </label>
      </div>
      <div class="pw-note">
        <strong>{{ task.enabled ? '保存后更新下次触发时间' : '保存后任务仍保持关闭' }}</strong>
        <span v-if="screening"
          >启用后每次最多快筛 {{ maximum || 0 }} 篇定时新增论文，超出上限或受限流影响的论文留到下次。关闭任务或更换范围会清空本任务待办。关闭时单次执行仅快筛当次新增。</span
        >
        <span v-else-if="task.task_type === 'crawl'"
          >仅采集到期订阅，保存标题、摘要和来源。不会调用模型。</span
        >
        <span v-else-if="task.task_type === 'daily_digest'">生成摘要可能调用模型并消耗额度。</span>
      </div>
      <p v-if="error" class="pw-error" role="alert">{{ error }}</p>
    </form>
    <template #footer>
      <button class="pw-btn" @click="emit('close')">取消</button>
      <button type="submit" class="pw-btn primary" form="task-timing" :disabled="busy">
        保存定时设置
      </button>
    </template>
  </WorkspaceDialog>
</template>
