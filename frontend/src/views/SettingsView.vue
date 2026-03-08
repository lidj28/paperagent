<script setup lang="ts">
import { ref, onMounted } from 'vue'
import HudCard from '@/components/common/HudCard.vue'
import ProviderList from '@/components/settings/ProviderList.vue'
import SearchSettings from '@/components/settings/SearchSettings.vue'
import { useTheme } from '@/composables/useTheme'
import { getSettings, saveSettings, type Settings } from '@/api/settings'
import { getPipelineConfig, type PipelineStageConfig } from '@/api/paperFeed'
import { getProviders } from '@/api/llmProviders'
import type { Provider } from '@/types/provider'
import api from '@/api/client'

const { isDark, toggleTheme } = useTheme()

// Active tab for settings sections
const activeTab = ref<'providers' | 'pipeline' | 'search' | 'general'>('providers')

const loading = ref(true)
const error = ref<string | null>(null)
const saving = ref(false)
const saveMessage = ref<string | null>(null)

// Pipeline config state (moved to /pipeline, kept for backward compat)
const pipelineStages = ref<PipelineStageConfig[]>([])
const pipelineLoading = ref(false)
const providers = ref<Provider[]>([])

// Health check state
const healthStatus = ref<'unknown' | 'checking' | 'healthy' | 'error'>('unknown')
const healthDetails = ref<Record<string, unknown> | null>(null)

// Data sources configuration
const DATA_SOURCES = [
  { key: 'arxiv', name: 'arXiv', icon: 'school', description: 'Open-access academic papers' },
  { key: 'semantic_scholar', name: 'Semantic Scholar', icon: 'hub', description: 'AI-powered research tool' },
  { key: 'huggingface', name: 'Hugging Face', icon: 'smart_toy', description: 'ML models & datasets' },
  { key: 'openreview', name: 'OpenReview', icon: 'rate_review', description: 'Open peer review' },
]

const settings = ref<Settings>({
  sources: Object.fromEntries(DATA_SOURCES.map(s => [s.key, true])),
  scheduler: { crawl_time: '08:00', report_time: '18:00', enabled: true },
  notifications: { email: false, desktop: true, webhook: '' },
  api_key: '',
  auto_analyze: true,
  analysis_depth: 'standard',
})

// Backend URL (local storage)
const backendUrl = ref(localStorage.getItem('backend_url') || 'http://localhost:8200')

onMounted(async () => {
  try {
    loading.value = true
    const data = await getSettings()
    settings.value = { ...settings.value, ...data }
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'Failed to load settings'
  } finally {
    loading.value = false
  }
  // Load pipeline config and providers in parallel
  loadPipelineConfig()
})

async function loadPipelineConfig() {
  pipelineLoading.value = true
  try {
    const [pipelineData, providerData] = await Promise.all([
      getPipelineConfig(),
      getProviders(),
    ])
    pipelineStages.value = pipelineData.stages
    providers.value = providerData.providers || []
  } catch (err) {
    console.error('Failed to load pipeline config:', err)
  } finally {
    pipelineLoading.value = false
  }
}

// Pipeline functions removed — config moved to /pipeline page

async function handleSave() {
  try {
    saving.value = true
    saveMessage.value = null
    localStorage.setItem('backend_url', backendUrl.value)
    const result = await saveSettings(settings.value)
    saveMessage.value = result.message || 'Settings saved'
    setTimeout(() => { saveMessage.value = null }, 3000)
  } catch (err) {
    saveMessage.value = 'Failed to save settings'
  } finally {
    saving.value = false
  }
}

async function checkHealth() {
  try {
    healthStatus.value = 'checking'
    healthDetails.value = null
    const response = await api.get('/health')
    healthDetails.value = response.data
    healthStatus.value = 'healthy'
  } catch {
    healthStatus.value = 'error'
  }
}

function toggleSource(key: string) {
  settings.value.sources[key] = !settings.value.sources[key]
}

function clearCache() {
  if (confirm('Clear all cached data? This cannot be undone.')) {
    localStorage.clear()
    sessionStorage.clear()
    alert('Cache cleared. Please refresh the page.')
    window.location.reload()
  }
}

function resetDurationWarning() {
  localStorage.removeItem('paperagent-no-duration-warn')
  alert('已重新启用耗时提醒')
}

async function exportData() {
  try {
    const response = await api.get('/export', { responseType: 'blob' })
    const blob = new Blob([response.data], { type: 'application/json' })
    const url = window.URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `paperagent-export-${new Date().toISOString().split('T')[0]}.json`
    a.click()
    window.URL.revokeObjectURL(url)
  } catch {
    alert('Export failed. Check if backend is running.')
  }
}
</script>

<template>
  <div class="settings-view">
    <!-- Page Header -->
    <div class="view-header">
      <div>
        <h1>SETTINGS</h1>
        <p class="text-muted">Configure system preferences</p>
      </div>
      <div class="header-actions">
        <span v-if="saveMessage" :class="saveMessage.includes('Failed') ? 'text-red' : 'text-green'">
          {{ saveMessage }}
        </span>
        <button v-if="activeTab === 'general'" class="btn-cyber" :disabled="saving" @click="handleSave">
          <span v-if="saving" class="material-symbols-outlined spinning">sync</span>
          {{ saving ? 'SAVING...' : 'SAVE ALL' }}
        </button>
      </div>
    </div>

    <!-- Tab Navigation -->
    <div class="settings-tabs">
      <button
        class="tab-btn"
        :class="{ active: activeTab === 'providers' }"
        @click="activeTab = 'providers'"
      >
        <span class="material-symbols-outlined">smart_toy</span>
        模型提供商
      </button>
      <router-link
        class="tab-btn"
        to="/pipeline"
      >
        <span class="material-symbols-outlined">account_tree</span>
        分析管线 →
      </router-link>
      <button
        class="tab-btn"
        :class="{ active: activeTab === 'search' }"
        @click="activeTab = 'search'"
      >
        <span class="material-symbols-outlined">search</span>
        搜索设置
      </button>
      <button
        class="tab-btn"
        :class="{ active: activeTab === 'general' }"
        @click="activeTab = 'general'"
      >
        <span class="material-symbols-outlined">settings</span>
        通用设置
      </button>
    </div>

    <!-- Tab Content: Providers -->
    <div v-if="activeTab === 'providers'" class="tab-content">
      <HudCard class="full-width">
        <h3 class="section-title">
          <span class="material-symbols-outlined text-cyan">smart_toy</span>
          LLM 提供商配置
        </h3>
        <p class="section-desc">配置 AI 模型提供商，支持 OpenAI、Anthropic、Gemini 等多种服务</p>
        <ProviderList />
      </HudCard>
    </div>

    <!-- Tab Content: Analysis Pipeline (moved to /pipeline) -->
    <div v-else-if="activeTab === 'pipeline'" class="tab-content">
      <HudCard class="full-width" style="text-align: center; padding: 40px;">
        <span class="material-symbols-outlined text-cyan" style="font-size: 48px;">account_tree</span>
        <p>Pipeline configuration has moved to a dedicated page.</p>
        <router-link to="/pipeline" class="btn-cyber" style="display: inline-flex; margin-top: 12px;">
          <span class="material-symbols-outlined">open_in_new</span>
          GO TO PIPELINE CONFIG
        </router-link>
      </HudCard>
    </div>

    <!-- Tab Content: Search Settings -->
    <div v-else-if="activeTab === 'search'" class="tab-content">
      <HudCard class="full-width">
        <SearchSettings />
      </HudCard>
    </div>

    <!-- Tab Content: General Settings -->
    <div v-else-if="activeTab === 'general'" class="tab-content">
      <!-- Loading State -->
      <div v-if="loading" class="loading-state">
        <span class="material-symbols-outlined spinning text-cyan">sync</span>
        <p class="text-muted">Loading settings...</p>
      </div>

      <div v-else class="settings-grid">
      <!-- API Configuration -->
      <HudCard>
        <h3 class="section-title">
          <span class="material-symbols-outlined text-cyan">key</span>
          API CONFIGURATION
        </h3>

        <div class="form-group">
          <label>ANTHROPIC API KEY</label>
          <input
            v-model="settings.api_key"
            type="password"
            class="form-input"
            placeholder="sk-ant-..."
          />
        </div>

        <div class="form-group">
          <label>ANALYSIS DEPTH</label>
          <select v-model="settings.analysis_depth" class="form-input">
            <option value="quick">Quick - Basic summary</option>
            <option value="standard">Standard - Full analysis</option>
            <option value="deep">Deep - Comprehensive review</option>
          </select>
        </div>
      </HudCard>

      <!-- Data Sources -->
      <HudCard class="span-2">
        <h3 class="section-title">
          <span class="material-symbols-outlined text-cyan">source</span>
          DATA SOURCES
        </h3>

        <div class="sources-grid">
          <div
            v-for="source in DATA_SOURCES"
            :key="source.key"
            class="source-item"
            :class="{ enabled: settings.sources[source.key] }"
            @click="toggleSource(source.key)"
          >
            <span class="material-symbols-outlined source-icon">{{ source.icon }}</span>
            <div class="source-info">
              <span class="source-name">{{ source.name }}</span>
              <span class="source-desc">{{ source.description }}</span>
            </div>
            <span class="source-toggle material-symbols-outlined">
              {{ settings.sources[source.key] ? 'toggle_on' : 'toggle_off' }}
            </span>
          </div>
        </div>
      </HudCard>

      <!-- Appearance -->
      <HudCard>
        <h3 class="section-title">
          <span class="material-symbols-outlined text-cyan">palette</span>
          APPEARANCE
        </h3>

        <div class="toggle-row">
          <div>
            <div class="toggle-label">Dark Mode</div>
            <div class="toggle-desc">Use dark theme</div>
          </div>
          <button class="toggle-btn" :class="{ active: isDark }" @click="toggleTheme">
            {{ isDark ? 'ON' : 'OFF' }}
          </button>
        </div>
      </HudCard>

      <!-- Analysis Settings -->
      <HudCard>
        <h3 class="section-title">
          <span class="material-symbols-outlined text-cyan">analytics</span>
          ANALYSIS
        </h3>

        <div class="toggle-row">
          <div>
            <div class="toggle-label">Auto Analyze</div>
            <div class="toggle-desc">Analyze papers on import</div>
          </div>
          <button
            class="toggle-btn"
            :class="{ active: settings.auto_analyze }"
            @click="settings.auto_analyze = !settings.auto_analyze"
          >
            {{ settings.auto_analyze ? 'ON' : 'OFF' }}
          </button>
        </div>
      </HudCard>

      <!-- Notifications -->
      <HudCard>
        <h3 class="section-title">
          <span class="material-symbols-outlined text-cyan">notifications</span>
          NOTIFICATIONS
        </h3>

        <div class="toggle-row">
          <div>
            <div class="toggle-label">Desktop Notifications</div>
            <div class="toggle-desc">Browser push notifications</div>
          </div>
          <button
            class="toggle-btn"
            :class="{ active: settings.notifications.desktop }"
            @click="settings.notifications.desktop = !settings.notifications.desktop"
          >
            {{ settings.notifications.desktop ? 'ON' : 'OFF' }}
          </button>
        </div>

        <div class="toggle-row">
          <div>
            <div class="toggle-label">Email Notifications</div>
            <div class="toggle-desc">Daily digest emails</div>
          </div>
          <button
            class="toggle-btn"
            :class="{ active: settings.notifications.email }"
            @click="settings.notifications.email = !settings.notifications.email"
          >
            {{ settings.notifications.email ? 'ON' : 'OFF' }}
          </button>
        </div>

        <div class="form-group" style="margin-top: 16px;">
          <label>WEBHOOK URL (OPTIONAL)</label>
          <input
            v-model="settings.notifications.webhook"
            type="url"
            class="form-input"
            placeholder="https://hooks.slack.com/..."
          />
        </div>
      </HudCard>

      <!-- Scheduler -->
      <HudCard>
        <h3 class="section-title">
          <span class="material-symbols-outlined text-cyan">schedule</span>
          SCHEDULER
        </h3>

        <div class="toggle-row">
          <div>
            <div class="toggle-label">Scheduler Enabled</div>
            <div class="toggle-desc">Automatic daily tasks</div>
          </div>
          <button
            class="toggle-btn"
            :class="{ active: settings.scheduler.enabled }"
            @click="settings.scheduler.enabled = !settings.scheduler.enabled"
          >
            {{ settings.scheduler.enabled ? 'ON' : 'OFF' }}
          </button>
        </div>

        <div class="form-row">
          <div class="form-group">
            <label>CRAWL TIME</label>
            <input
              v-model="settings.scheduler.crawl_time"
              type="time"
              class="form-input"
            />
          </div>
          <div class="form-group">
            <label>REPORT TIME</label>
            <input
              v-model="settings.scheduler.report_time"
              type="time"
              class="form-input"
            />
          </div>
        </div>
      </HudCard>

      <!-- Backend Configuration -->
      <HudCard>
        <h3 class="section-title">
          <span class="material-symbols-outlined text-cyan">dns</span>
          BACKEND
        </h3>

        <div class="form-group">
          <label>BACKEND URL</label>
          <input
            v-model="backendUrl"
            type="url"
            class="form-input"
            placeholder="http://localhost:8200"
          />
        </div>

        <div class="health-check">
          <button class="btn-ghost" @click="checkHealth">
            <span v-if="healthStatus === 'checking'" class="material-symbols-outlined spinning">sync</span>
            <span v-else class="material-symbols-outlined">monitor_heart</span>
            CHECK HEALTH
          </button>
          <span v-if="healthStatus === 'healthy'" class="health-status healthy">
            <span class="material-symbols-outlined">check_circle</span>
            Connected
          </span>
          <span v-else-if="healthStatus === 'error'" class="health-status error">
            <span class="material-symbols-outlined">error</span>
            Disconnected
          </span>
        </div>

        <div v-if="healthDetails" class="health-details">
          <div v-for="(value, key) in healthDetails" :key="key" class="health-item">
            <span class="health-key">{{ key }}:</span>
            <span class="health-value">{{ value }}</span>
          </div>
        </div>
      </HudCard>

      <!-- Data Management -->
      <HudCard>
        <h3 class="section-title">
          <span class="material-symbols-outlined text-cyan">storage</span>
          DATA MANAGEMENT
        </h3>

        <div class="data-actions">
          <button class="btn-ghost" @click="exportData">
            <span class="material-symbols-outlined">download</span>
            EXPORT DATA
          </button>
          <button class="btn-ghost danger" @click="clearCache">
            <span class="material-symbols-outlined">delete_sweep</span>
            CLEAR CACHE
          </button>
        </div>

        <p class="text-muted" style="font-size: 0.75rem; margin-top: 12px;">
          Export includes papers, analyses, and settings. Cache includes local storage data.
        </p>
      </HudCard>

      <!-- PDF Parse Settings -->
      <HudCard>
        <h3 class="section-title">
          <span class="material-symbols-outlined text-cyan">picture_as_pdf</span>
          PDF 解析
        </h3>
        <div class="form-group">
          <label>耗时提醒</label>
          <p class="text-muted" style="font-size: 0.75rem; margin-bottom: 8px;">
            使用标准/高级模式解析时是否显示耗时确认对话框
          </p>
          <button class="btn-ghost" @click="resetDurationWarning">
            <span class="material-symbols-outlined">notifications_active</span>
            重新启用耗时提醒
          </button>
        </div>
      </HudCard>
      </div>
    </div>
  </div>
</template>

<style scoped>
.settings-view {
  max-width: 1200px;
}

.view-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 20px;
}

.view-header h1 {
  font-size: 1.8rem;
  margin-bottom: 4px;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 0.85rem;
}

/* Tab Navigation */
.settings-tabs {
  display: flex;
  gap: 4px;
  margin-bottom: 24px;
  border-bottom: var(--border-base);
  padding-bottom: 0;
}

.tab-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 20px;
  background: transparent;
  border: none;
  border-bottom: 2px solid transparent;
  color: var(--c-text-muted);
  font-size: 0.9rem;
  cursor: pointer;
  transition: all 0.2s ease;
  margin-bottom: -1px;
}

.tab-btn:hover {
  color: var(--c-text-main);
}

.tab-btn.active {
  color: var(--c-primary);
  border-bottom-color: var(--c-primary);
}

.tab-btn .material-symbols-outlined {
  font-size: 20px;
}

.tab-content {
  animation: fadeIn 0.2s ease;
}

@keyframes fadeIn {
  from { opacity: 0; transform: translateY(4px); }
  to { opacity: 1; transform: translateY(0); }
}

.full-width {
  width: 100%;
}

.section-desc {
  font-size: 0.85rem;
  color: var(--c-text-muted);
  margin-bottom: 20px;
}

.loading-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 60px;
}

.loading-state .material-symbols-outlined {
  font-size: 48px;
}

.settings-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 20px;
}

.span-2 {
  grid-column: span 2;
}

.section-title {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 0.95rem;
  margin-bottom: 20px;
  padding-bottom: 12px;
  border-bottom: var(--border-base);
}

.section-title .material-symbols-outlined {
  font-size: 20px;
}

.form-group {
  margin-bottom: 16px;
}

.form-group label {
  display: block;
  font-size: 0.7rem;
  color: var(--c-text-muted);
  margin-bottom: 6px;
  letter-spacing: 0.05em;
}

.form-input {
  width: 100%;
  padding: 10px 12px;
  background: var(--bg-main);
  border: var(--border-base);
  color: var(--c-text-main);
  font-size: 0.9rem;
}

.form-input:focus {
  outline: none;
  border-color: var(--c-primary);
}

.form-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.toggle-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.05);
}

.toggle-row:last-of-type {
  border-bottom: none;
}

.toggle-label {
  font-weight: 500;
  font-size: 0.9rem;
}

.toggle-desc {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  margin-top: 2px;
}

.toggle-btn {
  padding: 6px 16px;
  font-size: 0.75rem;
  background: transparent;
  border: 1px solid var(--c-primary);
  color: var(--c-primary);
  cursor: pointer;
  transition: all 0.2s ease;
}

.toggle-btn.active {
  background: var(--c-primary);
  color: var(--bg-main);
}

/* Sources Grid */
.sources-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
}

.source-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px;
  background: var(--bg-main);
  border: var(--border-base);
  cursor: pointer;
  transition: all 0.2s ease;
}

.source-item:hover {
  border-color: var(--c-primary-dim);
}

.source-item.enabled {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.source-icon {
  font-size: 24px;
  color: var(--c-text-muted);
}

.source-item.enabled .source-icon {
  color: var(--c-primary);
}

.source-info {
  flex: 1;
  min-width: 0;
}

.source-name {
  display: block;
  font-size: 0.85rem;
  font-weight: 500;
}

.source-desc {
  display: block;
  font-size: 0.7rem;
  color: var(--c-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.source-toggle {
  font-size: 28px;
  color: var(--c-text-muted);
}

.source-item.enabled .source-toggle {
  color: var(--c-primary);
}

/* Health Check */
.health-check {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 16px;
}

.btn-ghost {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 12px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.75rem;
  cursor: pointer;
}

.btn-ghost:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.btn-ghost.danger:hover {
  background: rgba(255, 100, 100, 0.1);
  color: var(--c-alert);
  border-color: var(--c-alert);
}

.btn-ghost .material-symbols-outlined {
  font-size: 16px;
}

.health-status {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.8rem;
}

.health-status .material-symbols-outlined {
  font-size: 16px;
}

.health-status.healthy {
  color: var(--c-secondary);
}

.health-status.error {
  color: var(--c-alert);
}

.health-details {
  margin-top: 12px;
  padding: 12px;
  background: var(--bg-main);
  border: var(--border-base);
  font-size: 0.8rem;
}

.health-item {
  display: flex;
  gap: 8px;
  margin-bottom: 4px;
}

.health-key {
  color: var(--c-text-muted);
}

.health-value {
  color: var(--c-primary);
}

/* Data Actions */
.data-actions {
  display: flex;
  gap: 12px;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* Pipeline Stages */
.pipeline-stages {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.pipeline-stage-card {
  padding: 16px 20px;
  background: var(--bg-main);
  border: var(--border-base);
  border-left: 3px solid var(--c-primary);
  transition: all 0.2s ease;
}

.pipeline-stage-card:hover {
  border-color: var(--c-primary);
}

.pipeline-stage-card.disabled {
  opacity: 0.5;
  border-left-color: var(--c-text-muted);
}

.stage-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 12px;
}

.stage-info {
  display: flex;
  gap: 12px;
  align-items: flex-start;
}

.stage-order {
  font-size: 0.75rem;
  font-weight: 700;
  color: var(--c-primary);
  background: var(--c-primary-dim);
  padding: 2px 8px;
  border-radius: 2px;
  min-width: 28px;
  text-align: center;
}

.stage-name {
  font-weight: 600;
  font-size: 0.95rem;
  margin-bottom: 2px;
}

.stage-desc {
  font-size: 0.8rem;
  color: var(--c-text-muted);
}

.stage-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.toggle-btn-sm {
  padding: 4px 12px;
  font-size: 0.7rem;
  background: transparent;
  border: 1px solid var(--c-text-muted);
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s ease;
}

.toggle-btn-sm.active {
  border-color: var(--c-primary);
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.stage-model-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 10px;
}

.stage-label {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  white-space: nowrap;
  min-width: 60px;
}

.stage-select {
  flex: 1;
  padding: 6px 10px;
  font-size: 0.85rem;
}

.stage-meta {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
}

.meta-tag {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 0.7rem;
  color: var(--c-text-muted);
  background: rgba(255, 255, 255, 0.03);
  padding: 3px 8px;
  border-radius: 2px;
}

.meta-tag.current-model {
  color: var(--c-primary);
}

.empty-hint {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 30px;
  gap: 8px;
}

.empty-hint .material-symbols-outlined {
  font-size: 40px;
}
</style>
