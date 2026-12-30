<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import WorkspaceDialog from './WorkspaceDialog.vue'
import { getAgentProfiles, getProfileAnalysisDefaults, type AgentProfile } from '@/api/agentProfiles'
import type { BatchKind, JobRequest } from '@/api/discovery'
import type { Paper } from '@/api/paperFeed'
import { canRead, failureReason, jobNames, targets } from './discoveryState'

const props = defineProps<{
  kind: BatchKind
  papers: Paper[]
  model: string
  busy: boolean
  error: string
}>()
const emit = defineEmits<{ submit: [request: JobRequest]; close: [] }>()
const profiles = ref<AgentProfile[]>([])
const profile = ref('')
const loading = ref(false)
const force = ref(false)
const budget = ref(12)
const defaults = ref<Record<string, unknown>>({})
const issue = ref('')
const deep = computed(() => props.kind === 'deep')
const ids = computed(() => targets(props.papers, props.kind, force.value))
const available = computed(() => targets(props.papers, props.kind, false).length)
const modelName = computed(() => String(defaults.value.model_id || props.model || ''))
const missing = computed(
  () => props.papers.filter((p) => ids.value.includes(p.id) && !canRead(p)).length,
)
const reason = computed(() => {
  if (loading.value) return ''
  if (!ids.value.length) return '所选论文已处理，可选择重新执行'
  if (!modelName.value) return '请先在设置中选择模型，或选择已绑定模型的方案'
  if (deep.value && ids.value.length > 20) return '单次最多深读 20 篇，请减少选择'
  if (ids.value.length > 100) return '单次最多快筛 100 篇，请减少选择'
  if (deep.value && (!Number.isInteger(budget.value) || budget.value < 4 || budget.value > 100))
    return '每篇轮次应为 4 到 100 的整数'
  return issue.value
})
const capabilities = computed(() => {
  const d = defaults.value
  const labels = [
    d.web_search && '联网',
    d.history_search && '历史论文检索',
    d.skills && '技能',
    d.code_exec && '代码执行',
    d.mcp_mode && d.mcp_mode !== 'off' && 'MCP',
    Array.isArray(d.knowledge_base_ids) && d.knowledge_base_ids.length && '知识库',
  ]
  return labels.filter(Boolean).join('、')
})
watch(profile, async (id) => {
  loading.value = true
  issue.value = ''
  defaults.value = {}
  try {
    const data = id ? await getProfileAnalysisDefaults(id) : {}
    if (id !== profile.value) return
    defaults.value = data
    budget.value = Number(data.budget || 12)
  } catch (e) {
    if (id === profile.value) issue.value = failureReason(e)
  } finally {
    if (id === profile.value) loading.value = false
  }
})
onMounted(async () => {
  try {
    profiles.value = await getAgentProfiles()
  } catch {
    /* Global model remains available. */
  }
})
function submit() {
  if (reason.value || props.busy || loading.value) return
  emit('submit', {
    kind: props.kind,
    paper_ids: ids.value,
    profile_id: profile.value || undefined,
    budget: deep.value ? budget.value : 12,
    force: force.value,
  })
}
</script>

<template>
  <WorkspaceDialog
    :title="jobNames[kind]"
    :icon="deep ? 'biotech' : 'filter_alt'"
    @close="emit('close')"
  >
    <form id="batch-papers" class="pw-form" @submit.prevent="submit">
      <div class="pw-between">
        <strong>已选 {{ papers.length }} 篇 · 将处理 {{ ids.length }} 篇</strong>
        <label v-if="available < papers.length" class="pw-check">
          <input v-model="force" type="checkbox" />{{
            deep ? '重新分析已深读的' : '重筛已快筛或深读的'
          }}
          {{ papers.length - available }} 篇
        </label>
      </div>
      <ol class="batch-list">
        <li v-for="p in papers" :key="p.id" :class="{ muted: !ids.includes(p.id) }">
          <span>{{ p.title }}</span>
          <small v-if="!ids.includes(p.id)">跳过</small>
          <small v-else-if="deep && !canRead(p)">缺少全文</small>
        </li>
      </ol>
      <div class="pw-fields">
        <label
          >{{ deep ? '已有方案' : '模型来源' }}
          <select v-model="profile">
            <option value="">{{ deep ? '默认批量分析' : '当前模型' }}</option>
            <option v-for="p in profiles" :key="p.id" :value="p.id">{{ p.name }}</option>
          </select>
        </label>
        <label v-if="deep"
          >每篇轮次预算<input v-model.number="budget" type="number" required min="4" max="100"
        /></label>
      </div>
      <div class="pw-note">
        <strong>模型 · {{ loading ? '读取中' : modelName || '未配置' }}</strong>
        <template v-if="deep">
          <span
            >{{ ids.length }} 篇 × {{ budget || 0 }} 轮，逐篇获取 PDF
            并分析。最后一轮用于生成报告，未取得证据时停止。实际费用取决于模型、工具和重试。</span
          >
          <span
            >{{
              capabilities
                ? '配置允许使用' + capabilities
                : '默认关闭历史检索、外部搜索、代码执行、技能和 MCP'
            }}。可在任务记录中进入单篇分析。</span
          >
        </template>
        <span v-else
          >使用标题和摘要，每篇一次快筛，最多 4 篇同时处理。结果包含是否值得深读、理由和关注点。</span
        >
      </div>
      <small v-if="deep && missing" class="pw-warn"
        >{{ missing }} 篇缺少 PDF 链接和本地文件，可能无法深读。</small
      >
      <p v-if="reason || error" class="pw-error" role="alert">{{ reason || error }}</p>
    </form>
    <template #footer>
      <button class="pw-btn" @click="emit('close')">取消</button>
      <button class="pw-btn primary" form="batch-papers" :disabled="!!reason || loading || busy">
        开始{{ deep ? '深读' : '快筛' }}
      </button>
    </template>
  </WorkspaceDialog>
</template>
<style scoped>
.batch-list {
  margin: 0;
  padding: 0;
  list-style: none;
  max-height: 200px;
  overflow: auto;
  border: 1px solid var(--line);
  border-radius: 8px;
}
.batch-list li {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 11px 14px;
  font-size: 13px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.batch-list li + li {
  border-top: 1px solid var(--line);
}
.batch-list small {
  flex: none;
  margin-left: auto;
}
.muted {
  opacity: 0.6;
}
</style>
