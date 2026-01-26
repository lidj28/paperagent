<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { Icon } from '@iconify/vue'
import { NSwitch, NInput, NButton, NTimePicker, NSelect, NSlider, NInputNumber, useMessage } from 'naive-ui'
import { settingsApi, type Settings } from '@/api/settings'
import AppCard from '@/components/common/AppCard.vue'
import AppLoading from '@/components/common/AppLoading.vue'
import {
  isTauri,
  storeApiKey,
  getApiKey,
  deleteApiKey,
  hasApiKey,
  getSettings as getTauriSettings,
  saveSettings as saveTauriSettings,
  sendNotification,
  exportDiagnostic,
  type AppSettings
} from '@/api/tauri'

const message = useMessage()

const loading = ref(true)
const saving = ref(false)
const exportingDiagnostic = ref(false)
const isInTauri = ref(false)

// Scheduler state
const schedulerTasks = ref<Array<{
  id: string
  name: string
  type: string
  enabled: boolean
  last_run: string | null
  next_run: string | null
  last_status: string | null
}>>([])
const schedulerLoading = ref(false)
const runningTaskId = ref<string | null>(null)

// Tauri-specific settings
const tauriSettings = ref<AppSettings>({
  provider: 'anthropic',
  model: 'claude-3-sonnet-20240229',
  api_key_stored: false,
  web_tools_enabled: true,
  notifications_enabled: true,
  top_n: 10,
  recommend_threshold: 70.0
})

const sources = ref<Record<string, boolean>>({
  arxiv: true,
  semantic_scholar: true,
  huggingface: true,
  dblp: true,
  openreview: true,
  acl_anthology: true,
  cvf: true,
  papers_with_code: false
})

const scheduler = ref({
  crawl_time: '08:00',
  report_time: '18:00',
  enabled: true
})

const notifications = ref({
  email: false,
  desktop: true,
  webhook: ''
})

const apiKey = ref('')
const apiKeyStored = ref(false)

// Provider options
const providerOptions = [
  { label: 'Anthropic (Claude)', value: 'anthropic' },
  { label: 'OpenAI (GPT)', value: 'openai' }
]

// Model options based on provider
const modelOptions = computed(() => {
  if (tauriSettings.value.provider === 'anthropic') {
    return [
      { label: 'Claude 3.5 Sonnet', value: 'claude-3-5-sonnet-20241022' },
      { label: 'Claude 3 Sonnet', value: 'claude-3-sonnet-20240229' },
      { label: 'Claude 3 Haiku', value: 'claude-3-haiku-20240307' }
    ]
  } else {
    return [
      { label: 'GPT-4o', value: 'gpt-4o' },
      { label: 'GPT-4o Mini', value: 'gpt-4o-mini' },
      { label: 'GPT-4 Turbo', value: 'gpt-4-turbo' }
    ]
  }
})

const sourceLabels: Record<string, string> = {
  arxiv: 'arXiv',
  semantic_scholar: 'Semantic Scholar',
  huggingface: 'HuggingFace Papers',
  dblp: 'DBLP',
  openreview: 'OpenReview',
  acl_anthology: 'ACL Anthology',
  cvf: 'CVF (CVPR/ICCV)',
  papers_with_code: 'Papers With Code'
}

async function loadSettings() {
  loading.value = true
  isInTauri.value = isTauri()

  try {
    // Load web settings
    const settings = await settingsApi.getSettings()
    if (settings.sources) sources.value = settings.sources
    if (settings.scheduler) scheduler.value = settings.scheduler
    if (settings.notifications) notifications.value = settings.notifications
    if (settings.api_key) apiKey.value = settings.api_key

    // Load Tauri-specific settings if in Tauri environment
    if (isInTauri.value) {
      const ts = await getTauriSettings()
      tauriSettings.value = ts
      apiKeyStored.value = await hasApiKey(ts.provider)
    }

    // Load scheduler tasks
    await loadSchedulerTasks()
  } catch (e) {
    // Use defaults if no settings saved
  } finally {
    loading.value = false
  }
}

async function loadSchedulerTasks() {
  schedulerLoading.value = true
  try {
    const status = await settingsApi.getSchedulerStatus()
    schedulerTasks.value = status.tasks || []
  } catch (e) {
    console.error('Failed to load scheduler tasks:', e)
  } finally {
    schedulerLoading.value = false
  }
}

async function handleToggleTask(taskId: string, enabled: boolean) {
  try {
    await settingsApi.toggleTask(taskId, enabled)
    // Update local state
    const task = schedulerTasks.value.find(t => t.id === taskId)
    if (task) {
      task.enabled = enabled
    }
    message.success(enabled ? '任务已启用' : '任务已禁用')
    // Refresh to get updated next_run
    await loadSchedulerTasks()
  } catch (e) {
    message.error('操作失败')
  }
}

async function handleRunTask(taskId: string) {
  runningTaskId.value = taskId
  try {
    const result = await settingsApi.runTask(taskId)
    message.success('任务执行完成')
    // Refresh to get updated last_run
    await loadSchedulerTasks()
  } catch (e) {
    message.error('任务执行失败')
  } finally {
    runningTaskId.value = null
  }
}

function formatTaskTime(isoString: string | null): string {
  if (!isoString) return '-'
  try {
    const date = new Date(isoString)
    return date.toLocaleString('zh-CN', {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit'
    })
  } catch {
    return isoString
  }
}

const taskStatusBadge: Record<string, { type: 'success' | 'warning' | 'error' | 'default'; text: string }> = {
  completed: { type: 'success', text: '成功' },
  failed: { type: 'error', text: '失败' },
  running: { type: 'warning', text: '运行中' },
  pending: { type: 'default', text: '待运行' }
}

async function handleSave() {
  saving.value = true
  try {
    // Save web settings
    await settingsApi.saveSettings({
      sources: sources.value,
      scheduler: scheduler.value,
      notifications: notifications.value,
      api_key: isInTauri.value ? undefined : (apiKey.value || undefined)
    })

    // Save Tauri-specific settings
    if (isInTauri.value) {
      // Store API key securely if provided
      if (apiKey.value) {
        await storeApiKey(tauriSettings.value.provider, apiKey.value)
        tauriSettings.value.api_key_stored = true
        apiKeyStored.value = true
        apiKey.value = '' // Clear from memory
      }

      await saveTauriSettings(tauriSettings.value)
    }

    message.success('设置已保存')
  } catch (e) {
    message.error('保存失败')
  } finally {
    saving.value = false
  }
}

async function handleDeleteApiKey() {
  if (!isInTauri.value) return

  try {
    await deleteApiKey(tauriSettings.value.provider)
    tauriSettings.value.api_key_stored = false
    apiKeyStored.value = false
    await saveTauriSettings(tauriSettings.value)
    message.success('API Key 已删除')
  } catch (e) {
    message.error('删除失败')
  }
}

async function handleExportDiagnostic() {
  if (!isInTauri.value) return

  exportingDiagnostic.value = true
  try {
    const path = await exportDiagnostic()
    message.success(`诊断包已导出: ${path}`)
  } catch (e) {
    message.error('导出失败')
  } finally {
    exportingDiagnostic.value = false
  }
}

async function handleTestNotification() {
  if (!isInTauri.value) return

  try {
    await sendNotification('PaperAgent', '通知测试成功!')
    message.success('通知已发送')
  } catch (e) {
    message.error('发送失败')
  }
}

function handleReset() {
  sources.value = {
    arxiv: true,
    semantic_scholar: true,
    huggingface: true,
    dblp: true,
    openreview: true,
    acl_anthology: true,
    cvf: true,
    papers_with_code: false
  }
  scheduler.value = {
    crawl_time: '08:00',
    report_time: '18:00',
    enabled: true
  }
  notifications.value = {
    email: false,
    desktop: true,
    webhook: ''
  }
  apiKey.value = ''

  if (isInTauri.value) {
    tauriSettings.value = {
      provider: 'anthropic',
      model: 'claude-3-sonnet-20240229',
      api_key_stored: false,
      web_tools_enabled: true,
      notifications_enabled: true,
      top_n: 10,
      recommend_threshold: 70.0
    }
  }

  message.info('已重置为默认值')
}

onMounted(loadSettings)
</script>

<template>
  <div class="max-w-3xl mx-auto space-y-6">
    <div v-if="loading" class="py-8">
      <AppLoading message="加载设置..." />
    </div>

    <template v-else>
      <!-- LLM Provider Settings (Tauri only) -->
      <AppCard v-if="isInTauri" title="LLM 配置" icon="lucide:brain">
        <div class="space-y-4">
          <div>
            <label class="block text-sm font-medium text-slate-700 mb-2">
              Provider
            </label>
            <NSelect
              v-model:value="tauriSettings.provider"
              :options="providerOptions"
              placeholder="选择 Provider"
            />
          </div>

          <div>
            <label class="block text-sm font-medium text-slate-700 mb-2">
              模型
            </label>
            <NSelect
              v-model:value="tauriSettings.model"
              :options="modelOptions"
              placeholder="选择模型"
            />
          </div>

          <div>
            <label class="block text-sm font-medium text-slate-700 mb-2">
              API Key
              <span v-if="apiKeyStored" class="text-green-600 ml-2">(已安全存储)</span>
            </label>
            <div class="flex gap-2">
              <NInput
                v-model:value="apiKey"
                type="password"
                :placeholder="apiKeyStored ? '输入新 Key 以更新' : 'sk-...'"
                show-password-on="click"
                class="flex-1"
              />
              <NButton
                v-if="apiKeyStored"
                type="error"
                ghost
                @click="handleDeleteApiKey"
              >
                删除
              </NButton>
            </div>
            <p class="text-sm text-slate-500 mt-2">
              API Key 将安全存储在 Windows 凭据管理器中
            </p>
          </div>

          <div class="flex items-center justify-between p-3 bg-slate-50 rounded-xl">
            <div>
              <div class="font-medium text-slate-700">启用 Web 工具</div>
              <div class="text-sm text-slate-500">允许 Agent 搜索网络</div>
            </div>
            <NSwitch v-model:value="tauriSettings.web_tools_enabled" />
          </div>
        </div>
      </AppCard>

      <!-- Recommendation Settings (Tauri only) -->
      <AppCard v-if="isInTauri" title="推荐设置" icon="lucide:sparkles">
        <div class="space-y-4">
          <div>
            <label class="block text-sm font-medium text-slate-700 mb-2">
              每日推荐数量 (Top-N): {{ tauriSettings.top_n }}
            </label>
            <NSlider
              v-model:value="tauriSettings.top_n"
              :min="5"
              :max="50"
              :step="5"
            />
          </div>

          <div>
            <label class="block text-sm font-medium text-slate-700 mb-2">
              推荐阈值: {{ tauriSettings.recommend_threshold }}%
            </label>
            <NSlider
              v-model:value="tauriSettings.recommend_threshold"
              :min="50"
              :max="95"
              :step="5"
            />
            <p class="text-sm text-slate-500 mt-1">
              只推荐匹配度高于此阈值的论文
            </p>
          </div>
        </div>
      </AppCard>

      <!-- Data Sources -->
      <AppCard title="数据源" icon="lucide:database">
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div
            v-for="(enabled, key) in sources"
            :key="key"
            class="flex items-center justify-between p-3 bg-slate-50 rounded-xl"
          >
            <span class="font-medium text-slate-700">{{ sourceLabels[key] || key }}</span>
            <NSwitch v-model:value="sources[key]" />
          </div>
        </div>
      </AppCard>

      <!-- Scheduler -->
      <AppCard title="定时任务" icon="lucide:clock">
        <div class="space-y-4">
          <div class="flex items-center justify-between p-3 bg-slate-50 rounded-xl">
            <span class="font-medium text-slate-700">启用定时任务</span>
            <NSwitch v-model:value="scheduler.enabled" />
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label class="block text-sm font-medium text-slate-700 mb-2">
                每日爬取时间
              </label>
              <NTimePicker
                v-model:formatted-value="scheduler.crawl_time"
                format="HH:mm"
                :disabled="!scheduler.enabled"
                class="w-full"
              />
            </div>
            <div>
              <label class="block text-sm font-medium text-slate-700 mb-2">
                每日报告时间
              </label>
              <NTimePicker
                v-model:formatted-value="scheduler.report_time"
                format="HH:mm"
                :disabled="!scheduler.enabled"
                class="w-full"
              />
            </div>
          </div>

          <!-- Scheduler Tasks List -->
          <div class="border-t border-slate-200 pt-4 mt-4">
            <div class="flex items-center justify-between mb-3">
              <h4 class="font-medium text-slate-700">任务列表</h4>
              <NButton size="small" text :loading="schedulerLoading" @click="loadSchedulerTasks">
                <template #icon>
                  <Icon icon="lucide:refresh-cw" />
                </template>
                刷新
              </NButton>
            </div>

            <div v-if="schedulerLoading" class="py-4 text-center text-slate-400">
              加载中...
            </div>

            <div v-else-if="schedulerTasks.length === 0" class="py-4 text-center text-slate-400">
              暂无定时任务
            </div>

            <div v-else class="space-y-3">
              <div
                v-for="task in schedulerTasks"
                :key="task.id"
                class="p-3 bg-slate-50 rounded-xl"
              >
                <div class="flex items-center justify-between">
                  <div class="flex-1">
                    <div class="flex items-center gap-2">
                      <span class="font-medium text-slate-700">{{ task.name }}</span>
                      <NTag
                        v-if="task.last_status"
                        :type="taskStatusBadge[task.last_status]?.type || 'default'"
                        size="small"
                      >
                        {{ taskStatusBadge[task.last_status]?.text || task.last_status }}
                      </NTag>
                    </div>
                    <div class="mt-1 text-xs text-slate-500 flex flex-wrap gap-x-4">
                      <span v-if="task.last_run">
                        上次运行: {{ formatTaskTime(task.last_run) }}
                      </span>
                      <span v-if="task.next_run && task.enabled">
                        下次运行: {{ formatTaskTime(task.next_run) }}
                      </span>
                    </div>
                  </div>
                  <div class="flex items-center gap-2">
                    <NButton
                      size="small"
                      :loading="runningTaskId === task.id"
                      :disabled="runningTaskId !== null && runningTaskId !== task.id"
                      @click="handleRunTask(task.id)"
                    >
                      <template #icon>
                        <Icon icon="lucide:play" />
                      </template>
                      运行
                    </NButton>
                    <NSwitch
                      :value="task.enabled"
                      @update:value="handleToggleTask(task.id, $event)"
                    />
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </AppCard>

      <!-- Notifications -->
      <AppCard title="通知设置" icon="lucide:bell">
        <div class="space-y-4">
          <div class="flex items-center justify-between p-3 bg-slate-50 rounded-xl">
            <div>
              <div class="font-medium text-slate-700">邮件推送</div>
              <div class="text-sm text-slate-500">接收邮件通知</div>
            </div>
            <NSwitch v-model:value="notifications.email" />
          </div>

          <div class="flex items-center justify-between p-3 bg-slate-50 rounded-xl">
            <div>
              <div class="font-medium text-slate-700">桌面通知</div>
              <div class="text-sm text-slate-500">{{ isInTauri ? '系统托盘通知' : '浏览器桌面通知' }}</div>
            </div>
            <NSwitch v-if="isInTauri" v-model:value="tauriSettings.notifications_enabled" />
            <NSwitch v-else v-model:value="notifications.desktop" />
          </div>

          <!-- Test notification button (Tauri only) -->
          <div v-if="isInTauri" class="flex justify-end">
            <NButton size="small" @click="handleTestNotification">
              <template #icon>
                <Icon icon="lucide:bell-ring" />
              </template>
              测试通知
            </NButton>
          </div>

          <div>
            <label class="block text-sm font-medium text-slate-700 mb-2">
              Webhook URL（飞书/钉钉/Slack）
            </label>
            <NInput
              v-model:value="notifications.webhook"
              placeholder="https://..."
            />
          </div>
        </div>
      </AppCard>

      <!-- API Settings (Web only, not Tauri) -->
      <AppCard v-if="!isInTauri" title="API 配置" icon="lucide:key">
        <div>
          <label class="block text-sm font-medium text-slate-700 mb-2">
            Anthropic API Key
          </label>
          <NInput
            v-model:value="apiKey"
            type="password"
            placeholder="sk-ant-..."
            show-password-on="click"
          />
          <p class="text-sm text-slate-500 mt-2">
            用于 Claude API 调用。留空则使用环境变量。
          </p>
        </div>
      </AppCard>

      <!-- Diagnostic (Tauri only) -->
      <AppCard v-if="isInTauri" title="诊断与调试" icon="lucide:bug">
        <div class="space-y-4">
          <p class="text-sm text-slate-600">
            导出诊断包以便排查问题，包含日志、配置和系统信息。
          </p>
          <NButton
            :loading="exportingDiagnostic"
            @click="handleExportDiagnostic"
          >
            <template #icon>
              <Icon icon="lucide:download" />
            </template>
            导出诊断包
          </NButton>
        </div>
      </AppCard>

      <!-- Actions -->
      <div class="flex justify-end gap-3">
        <NButton @click="handleReset">
          重置
        </NButton>
        <NButton type="primary" :loading="saving" @click="handleSave">
          <template #icon>
            <Icon icon="lucide:save" />
          </template>
          保存设置
        </NButton>
      </div>
    </template>
  </div>
</template>
