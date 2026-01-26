<script setup lang="ts">
import { ref, onMounted, onUnmounted, h, computed } from 'vue'
import { Icon } from '@iconify/vue'
import {
  NDataTable,
  NButton,
  NTag,
  NTabs,
  NTabPane,
  NSwitch,
  NCollapse,
  NCollapseItem,
  useMessage,
} from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import { useAgentsStore } from '@/stores/agents'
import { toolsApi } from '@/api/tools'
import type { Tool, AuditRecord, GovernanceConfig } from '@/api/tools'
import type { Agent } from '@/types'
import AppCard from '@/components/common/AppCard.vue'

const message = useMessage()
const agentsStore = useAgentsStore()

// Tools state
const tools = ref<Tool[]>([])
const auditRecords = ref<AuditRecord[]>([])
const governance = ref<GovernanceConfig | null>(null)
const domainWhitelist = ref<string[]>([])
const permissions = ref<Record<string, { categories: string[]; security_levels: string[] }>>({})
const toolsLoading = ref(false)
const auditLoading = ref(false)

// Category labels
const categoryLabels: Record<string, string> = {
  search: '搜索',
  knowledge: '知识库',
  code: '代码执行',
  web: '网络',
  data: '数据处理',
}

// Security level labels
const securityLabels: Record<string, { text: string; type: 'success' | 'warning' | 'error' | 'info' }> = {
  safe: { text: '安全', type: 'success' },
  local_write: { text: '本地写入', type: 'warning' },
  network: { text: '联网', type: 'info' },
  code_exec: { text: '代码执行', type: 'warning' },
  sensitive: { text: '敏感', type: 'error' },
}

const columns: DataTableColumns<Agent> = [
  {
    title: 'Agent',
    key: 'name',
    render(row) {
      return h('div', { class: 'flex items-center gap-3' }, [
        h('div', {
          class: [
            'w-10 h-10 rounded-xl flex items-center justify-center',
            row.status === 'working' ? 'bg-green-50' : row.status === 'error' ? 'bg-red-50' : 'bg-slate-50'
          ]
        }, [
          h(Icon, {
            icon: 'lucide:bot',
            class: [
              'w-5 h-5',
              row.status === 'working' ? 'text-green-500' : row.status === 'error' ? 'text-red-500' : 'text-slate-400'
            ]
          })
        ]),
        h('div', {}, [
          h('div', { class: 'font-medium text-slate-800' }, row.name),
          h('div', { class: 'text-sm text-slate-500' }, row.role)
        ])
      ])
    }
  },
  {
    title: '状态',
    key: 'status',
    width: 120,
    render(row) {
      const statusMap = {
        idle: { type: 'default', text: '空闲' },
        working: { type: 'success', text: '工作中' },
        error: { type: 'error', text: '错误' }
      }
      const status = statusMap[row.status] || statusMap.idle
      return h(NTag, { type: status.type as 'default' | 'success' | 'error', size: 'small' }, () => status.text)
    }
  },
  {
    title: '已完成任务',
    key: 'tasks_completed',
    width: 120,
    render(row) {
      return h('span', { class: 'font-medium' }, row.tasks_completed)
    }
  },
  {
    title: '当前任务',
    key: 'current_task',
    render(row) {
      return row.current_task
        ? h('span', { class: 'text-slate-600' }, row.current_task)
        : h('span', { class: 'text-slate-400' }, '-')
    }
  },
  {
    title: '最后活动',
    key: 'last_active',
    width: 160,
    render(row) {
      return row.last_active
        ? h('span', { class: 'text-sm text-slate-500' }, row.last_active)
        : h('span', { class: 'text-slate-400' }, '-')
    }
  },
  {
    title: '操作',
    key: 'actions',
    width: 100,
    render(row) {
      return h(NButton, {
        size: 'small',
        type: 'warning',
        secondary: true,
        onClick: () => handleRestart(row.id)
      }, () => '重启')
    }
  }
]

async function handleRestart(agentId: string) {
  try {
    await agentsStore.restartAgent(agentId)
    message.success('重启成功')
  } catch (e) {
    message.error('重启失败')
  }
}

async function loadTools() {
  toolsLoading.value = true
  try {
    const [toolsRes, permRes, govRes] = await Promise.all([
      toolsApi.listTools(),
      toolsApi.getPermissions(),
      toolsApi.getGovernance(),
    ])

    if (toolsRes.success) {
      tools.value = toolsRes.tools
    }
    if (permRes.success) {
      permissions.value = permRes.permissions
    }
    if (govRes.success) {
      governance.value = govRes.config
      domainWhitelist.value = govRes.domain_whitelist
    }
  } catch (e) {
    console.error('Failed to load tools:', e)
  } finally {
    toolsLoading.value = false
  }
}

async function loadAuditLogs() {
  auditLoading.value = true
  try {
    const res = await toolsApi.getAuditLogs({ hours: 24, limit: 50 })
    if (res.success) {
      auditRecords.value = res.records
    }
  } catch (e) {
    console.error('Failed to load audit logs:', e)
  } finally {
    auditLoading.value = false
  }
}

async function toggleWebTools(enabled: boolean) {
  try {
    const res = await toolsApi.toggleWebTools(enabled)
    if (res.success && governance.value) {
      governance.value.web_tools_enabled = res.web_tools_enabled
      message.success(enabled ? '已启用网络工具' : '已禁用网络工具')
    }
  } catch (e) {
    message.error('操作失败')
  }
}

function formatTime(isoString: string): string {
  try {
    const date = new Date(isoString)
    return date.toLocaleString('zh-CN', {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    })
  } catch {
    return isoString
  }
}

// Group tools by category
const toolsByCategory = computed(() => {
  const grouped: Record<string, Tool[]> = {}
  for (const tool of tools.value) {
    const cat = tool.category
    if (!grouped[cat]) {
      grouped[cat] = []
    }
    grouped[cat].push(tool)
  }
  return grouped
})

let refreshTimer: ReturnType<typeof setInterval> | null = null

onMounted(() => {
  agentsStore.fetchAgents()
  loadTools()
  loadAuditLogs()

  // 每5秒刷新Agent状态
  refreshTimer = setInterval(() => {
    agentsStore.fetchAgents()
  }, 5000)
})

onUnmounted(() => {
  if (refreshTimer) {
    clearInterval(refreshTimer)
  }
})
</script>

<template>
  <div class="space-y-6">
    <!-- Stats Cards -->
    <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
      <AppCard>
        <div class="flex items-center gap-4">
          <div class="w-12 h-12 rounded-xl bg-green-50 flex items-center justify-center">
            <Icon icon="lucide:play-circle" class="w-6 h-6 text-green-500" />
          </div>
          <div>
            <div class="text-2xl font-bold text-slate-800">
              {{ agentsStore.agents.filter(a => a.status === 'working').length }}
            </div>
            <div class="text-sm text-slate-500">工作中</div>
          </div>
        </div>
      </AppCard>

      <AppCard>
        <div class="flex items-center gap-4">
          <div class="w-12 h-12 rounded-xl bg-slate-100 flex items-center justify-center">
            <Icon icon="lucide:pause-circle" class="w-6 h-6 text-slate-500" />
          </div>
          <div>
            <div class="text-2xl font-bold text-slate-800">
              {{ agentsStore.agents.filter(a => a.status === 'idle').length }}
            </div>
            <div class="text-sm text-slate-500">空闲</div>
          </div>
        </div>
      </AppCard>

      <AppCard>
        <div class="flex items-center gap-4">
          <div class="w-12 h-12 rounded-xl bg-red-50 flex items-center justify-center">
            <Icon icon="lucide:alert-circle" class="w-6 h-6 text-red-500" />
          </div>
          <div>
            <div class="text-2xl font-bold text-slate-800">
              {{ agentsStore.agents.filter(a => a.status === 'error').length }}
            </div>
            <div class="text-sm text-slate-500">错误</div>
          </div>
        </div>
      </AppCard>
    </div>

    <!-- Tabs for Agents and Tools -->
    <NTabs type="line" animated>
      <NTabPane name="agents" tab="Agent 列表">
        <AppCard>
          <NDataTable
            :columns="columns"
            :data="agentsStore.agents"
            :loading="agentsStore.loading"
            :bordered="false"
          />
        </AppCard>
      </NTabPane>

      <NTabPane name="tools" tab="工具配置">
        <div class="space-y-4">
          <!-- Governance Settings -->
          <AppCard title="治理配置" icon="lucide:shield">
            <div v-if="governance" class="space-y-4">
              <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                <div class="p-3 bg-slate-50 rounded-xl">
                  <div class="text-sm text-slate-500">最大工具轮数</div>
                  <div class="text-xl font-bold text-slate-800">{{ governance.max_tool_rounds }}</div>
                </div>
                <div class="p-3 bg-slate-50 rounded-xl">
                  <div class="text-sm text-slate-500">最大执行时间</div>
                  <div class="text-xl font-bold text-slate-800">{{ governance.max_total_tool_time }}s</div>
                </div>
                <div class="p-3 bg-slate-50 rounded-xl">
                  <div class="text-sm text-slate-500">重复调用阈值</div>
                  <div class="text-xl font-bold text-slate-800">{{ governance.duplicate_threshold }}</div>
                </div>
                <div class="p-3 bg-slate-50 rounded-xl">
                  <div class="text-sm text-slate-500">代码执行超时</div>
                  <div class="text-xl font-bold text-slate-800">{{ governance.code_timeout }}s</div>
                </div>
              </div>

              <div class="flex items-center justify-between p-3 bg-slate-50 rounded-xl">
                <div>
                  <div class="font-medium text-slate-700">网络工具</div>
                  <div class="text-sm text-slate-500">允许Agent使用网络搜索工具</div>
                </div>
                <NSwitch
                  :value="governance.web_tools_enabled"
                  @update:value="toggleWebTools"
                />
              </div>

              <!-- Domain Whitelist -->
              <div>
                <h4 class="font-medium text-slate-700 mb-2">域名白名单</h4>
                <div class="flex flex-wrap gap-2">
                  <NTag v-for="domain in domainWhitelist" :key="domain" size="small" round>
                    {{ domain }}
                  </NTag>
                </div>
              </div>
            </div>
            <div v-else class="py-4 text-center text-slate-400">
              加载中...
            </div>
          </AppCard>

          <!-- Tools List -->
          <AppCard title="可用工具" icon="lucide:wrench">
            <div v-if="toolsLoading" class="py-4 text-center text-slate-400">
              加载中...
            </div>
            <div v-else-if="tools.length === 0" class="py-4 text-center text-slate-400">
              暂无工具
            </div>
            <NCollapse v-else>
              <NCollapseItem
                v-for="(categoryTools, category) in toolsByCategory"
                :key="category"
                :title="categoryLabels[category] || category"
                :name="category"
              >
                <template #header-extra>
                  <NTag size="small">{{ categoryTools.length }} 个工具</NTag>
                </template>
                <div class="space-y-3">
                  <div
                    v-for="tool in categoryTools"
                    :key="tool.name"
                    class="p-3 bg-slate-50 rounded-xl"
                  >
                    <div class="flex items-center justify-between mb-2">
                      <div class="flex items-center gap-2">
                        <span class="font-medium text-slate-800">{{ tool.name }}</span>
                        <NTag
                          :type="securityLabels[tool.security_level]?.type || 'default'"
                          size="tiny"
                        >
                          {{ securityLabels[tool.security_level]?.text || tool.security_level }}
                        </NTag>
                      </div>
                      <div class="text-xs text-slate-500">
                        调用 {{ tool.stats.call_count }} 次
                      </div>
                    </div>
                    <p class="text-sm text-slate-600 mb-2">{{ tool.description }}</p>
                    <div class="flex flex-wrap gap-1">
                      <NTag
                        v-for="param in tool.parameters"
                        :key="param.name"
                        size="tiny"
                        :type="param.required ? 'info' : 'default'"
                      >
                        {{ param.name }}: {{ param.type }}
                      </NTag>
                    </div>
                  </div>
                </div>
              </NCollapseItem>
            </NCollapse>
          </AppCard>

          <!-- Role Permissions -->
          <AppCard title="角色权限" icon="lucide:key">
            <div class="overflow-x-auto">
              <table class="w-full text-sm">
                <thead>
                  <tr class="border-b border-slate-200">
                    <th class="text-left py-2 px-3 font-medium text-slate-700">角色</th>
                    <th class="text-left py-2 px-3 font-medium text-slate-700">允许类别</th>
                    <th class="text-left py-2 px-3 font-medium text-slate-700">安全级别</th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="(perms, role) in permissions"
                    :key="role"
                    class="border-b border-slate-100"
                  >
                    <td class="py-2 px-3 font-medium text-slate-800">{{ role }}</td>
                    <td class="py-2 px-3">
                      <div class="flex flex-wrap gap-1">
                        <NTag
                          v-for="cat in perms.categories"
                          :key="cat"
                          size="tiny"
                        >
                          {{ categoryLabels[cat] || cat }}
                        </NTag>
                      </div>
                    </td>
                    <td class="py-2 px-3">
                      <div class="flex flex-wrap gap-1">
                        <NTag
                          v-for="level in perms.security_levels"
                          :key="level"
                          size="tiny"
                          :type="securityLabels[level]?.type || 'default'"
                        >
                          {{ securityLabels[level]?.text || level }}
                        </NTag>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </AppCard>
        </div>
      </NTabPane>

      <NTabPane name="audit" tab="审计日志">
        <AppCard>
          <template #header-extra>
            <NButton size="small" text :loading="auditLoading" @click="loadAuditLogs">
              <template #icon>
                <Icon icon="lucide:refresh-cw" />
              </template>
              刷新
            </NButton>
          </template>

          <div v-if="auditLoading" class="py-4 text-center text-slate-400">
            加载中...
          </div>
          <div v-else-if="auditRecords.length === 0" class="py-4 text-center text-slate-400">
            暂无审计记录
          </div>
          <div v-else class="space-y-2 max-h-96 overflow-y-auto">
            <div
              v-for="record in auditRecords"
              :key="record.call_id"
              class="p-3 bg-slate-50 rounded-lg text-sm"
            >
              <div class="flex items-center justify-between mb-1">
                <div class="flex items-center gap-2">
                  <span class="font-medium text-slate-800">{{ record.tool_name }}</span>
                  <NTag :type="record.success ? 'success' : 'error'" size="tiny">
                    {{ record.success ? '成功' : '失败' }}
                  </NTag>
                  <NTag v-if="record.is_network_call" type="info" size="tiny">
                    网络调用
                  </NTag>
                </div>
                <span class="text-xs text-slate-500">{{ formatTime(record.timestamp) }}</span>
              </div>
              <div class="text-xs text-slate-500 mb-1">
                角色: {{ record.agent_role }} | 耗时: {{ record.execution_time.toFixed(2) }}s
              </div>
              <div v-if="record.error" class="text-xs text-red-600">
                错误: {{ record.error }}
              </div>
              <div v-if="record.accessed_domains.length > 0" class="text-xs text-slate-500">
                访问域名: {{ record.accessed_domains.join(', ') }}
              </div>
            </div>
          </div>
        </AppCard>
      </NTabPane>

      <NTabPane name="architecture" tab="系统架构">
        <AppCard>
          <div class="bg-slate-50 rounded-xl p-6 overflow-x-auto">
            <pre class="text-sm text-slate-600 font-mono whitespace-pre">
┌─────────────────────────────────────────────────────────────┐
│                        Coordinator                          │
│                      (工作流调度中心)                        │
└─────────────────────────────────────────────────────────────┘
                              │
        ┌─────────────────────┼─────────────────────┐
        │                     │                     │
        ▼                     ▼                     ▼
┌───────────────┐     ┌───────────────┐     ┌───────────────┐
│    Crawler    │     │    Reader     │     │   Analyst     │
│  (数据采集)   │ ──▶ │  (论文阅读)   │ ──▶ │  (技术分析)   │
└───────────────┘     └───────────────┘     └───────────────┘
                                                    │
                              ┌─────────────────────┤
                              │                     │
                              ▼                     ▼
                      ┌───────────────┐     ┌───────────────┐
                      │    Critic     │     │   Evaluator   │
                      │  (批判评审)   │ ──▶ │  (综合评估)   │
                      └───────────────┘     └───────────────┘
                                                    │
                                                    ▼
                                            ┌───────────────┐
                                            │   Reporter    │
                                            │  (报告生成)   │
                                            └───────────────┘
            </pre>
          </div>
        </AppCard>
      </NTabPane>
    </NTabs>
  </div>
</template>
