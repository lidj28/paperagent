<script setup lang="ts">
/**
 * Web Search Settings Panel
 * Configuration for search providers, API keys, and search behavior
 * 对标 Cherry-Studio 搜索设置
 */
import { ref, computed, watch, onMounted } from 'vue'
import {
  type SearchProviderType,
  type SearchProviderConfig,
  type WebSearchConfig,
  type CompressionMode,
  DEFAULT_SEARCH_CONFIG,
  SEARCH_PROVIDER_INFO,
} from '@/types/websearch'
import { getWebSearchService } from '@/services/websearch'

// State
const config = ref<WebSearchConfig>({ ...DEFAULT_SEARCH_CONFIG })
const testingProvider = ref<SearchProviderType | null>(null)
const testResults = ref<Record<string, { success: boolean; error?: string }>>({})
const showAdvanced = ref(false)

// Load config on mount
onMounted(() => {
  const service = getWebSearchService()
  config.value = service.getConfig()
})

// Save config when changed
watch(config, (newConfig) => {
  const service = getWebSearchService()
  service.setConfig(newConfig)
  localStorage.setItem('websearch-config', JSON.stringify(newConfig))
}, { deep: true })

// Provider helpers
function getProviderConfig(type: SearchProviderType): SearchProviderConfig {
  return config.value.providers.find(p => p.type === type) || {
    type,
    name: SEARCH_PROVIDER_INFO[type].name,
    enabled: false,
    maxResults: 5,
  }
}

function updateProviderConfig(type: SearchProviderType, updates: Partial<SearchProviderConfig>) {
  const index = config.value.providers.findIndex(p => p.type === type)
  if (index >= 0) {
    config.value.providers[index] = { ...config.value.providers[index], ...updates }
  }
}

function toggleProvider(type: SearchProviderType) {
  const providerConfig = getProviderConfig(type)
  const info = SEARCH_PROVIDER_INFO[type]

  // If enabling and API key required but not set, don't enable
  if (!providerConfig.enabled && info.apiKeyRequired && !providerConfig.apiKey) {
    return
  }

  updateProviderConfig(type, { enabled: !providerConfig.enabled })

  // If enabling, set as default
  if (!providerConfig.enabled) {
    config.value.defaultProvider = type
  }
}

function setDefaultProvider(type: SearchProviderType) {
  const providerConfig = getProviderConfig(type)
  if (providerConfig.enabled) {
    config.value.defaultProvider = type
  }
}

// Test connection
async function testProvider(type: SearchProviderType) {
  testingProvider.value = type
  testResults.value[type] = { success: false }

  try {
    const service = getWebSearchService()
    const response = await service.search({
      query: 'test',
      provider: type,
      count: 1,
      skipIntentAnalysis: true,
    })

    if (response.error) {
      testResults.value[type] = { success: false, error: response.error }
    } else {
      testResults.value[type] = { success: true }
    }
  } catch (error) {
    testResults.value[type] = {
      success: false,
      error: error instanceof Error ? error.message : 'Test failed',
    }
  }

  testingProvider.value = null
}

// Provider icon mapping
function getProviderIcon(type: SearchProviderType): string {
  const icons: Record<SearchProviderType, string> = {
    tavily: 'auto_awesome',
    brave: 'shield',
    bing: 'search',
    google: 'search',
    duckduckgo: 'visibility_off',
    searxng: 'hub',
    exa: 'psychology',
    bocha: 'translate',
    perplexity: 'lightbulb',
  }
  return icons[type] || 'search'
}

// Compression mode options
const compressionModes: { value: CompressionMode; label: string; description: string }[] = [
  { value: 'none', label: '不压缩', description: '返回完整搜索结果' },
  { value: 'truncate', label: '截断', description: '截断到指定长度' },
  { value: 'rag', label: 'RAG 压缩', description: '使用 LLM 智能压缩' },
]

// Sorted providers (enabled first)
const sortedProviders = computed(() => {
  const providers = Object.keys(SEARCH_PROVIDER_INFO) as SearchProviderType[]
  return providers.sort((a, b) => {
    const aConfig = getProviderConfig(a)
    const bConfig = getProviderConfig(b)
    if (aConfig.enabled !== bConfig.enabled) {
      return aConfig.enabled ? -1 : 1
    }
    return SEARCH_PROVIDER_INFO[a].name.localeCompare(SEARCH_PROVIDER_INFO[b].name)
  })
})

// Enabled providers count
const enabledCount = computed(() => {
  return config.value.providers.filter(p => p.enabled).length
})
</script>

<template>
  <div class="search-settings">
    <div class="settings-header">
      <h2>搜索设置</h2>
      <p class="settings-desc">配置网络搜索提供商和搜索行为</p>
    </div>

    <div class="settings-content">
      <!-- Provider Selection -->
      <section class="settings-section">
        <div class="section-header">
          <h3 class="section-title">
            <span class="material-symbols-outlined">search</span>
            搜索提供商
          </h3>
          <span class="provider-count">{{ enabledCount }} 已启用</span>
        </div>

        <div class="providers-grid">
          <div
            v-for="type in sortedProviders"
            :key="type"
            class="provider-card"
            :class="{
              enabled: getProviderConfig(type).enabled,
              default: config.defaultProvider === type,
              testing: testingProvider === type,
            }"
          >
            <div class="provider-header">
              <div class="provider-icon">
                <span class="material-symbols-outlined">{{ getProviderIcon(type) }}</span>
              </div>
              <div class="provider-info">
                <span class="provider-name">{{ SEARCH_PROVIDER_INFO[type].name }}</span>
                <span class="provider-desc">{{ SEARCH_PROVIDER_INFO[type].description }}</span>
              </div>
              <button
                class="toggle-btn"
                :class="{ active: getProviderConfig(type).enabled }"
                :disabled="SEARCH_PROVIDER_INFO[type].apiKeyRequired && !getProviderConfig(type).apiKey"
                @click="toggleProvider(type)"
              >
                {{ getProviderConfig(type).enabled ? 'ON' : 'OFF' }}
              </button>
            </div>

            <!-- API Key Input -->
            <div v-if="SEARCH_PROVIDER_INFO[type].apiKeyRequired" class="api-key-section">
              <div class="input-group">
                <label>API Key</label>
                <input
                  :value="getProviderConfig(type).apiKey || ''"
                  type="password"
                  class="form-input"
                  placeholder="输入 API Key..."
                  @input="updateProviderConfig(type, { apiKey: ($event.target as HTMLInputElement).value })"
                />
              </div>
              <a
                :href="SEARCH_PROVIDER_INFO[type].helpUrl"
                target="_blank"
                class="help-link"
              >
                获取 API Key →
              </a>
            </div>

            <!-- Custom Host (for SearXNG) -->
            <div v-if="type === 'searxng'" class="api-key-section">
              <div class="input-group">
                <label>服务器地址</label>
                <input
                  :value="getProviderConfig(type).apiHost || ''"
                  type="text"
                  class="form-input"
                  placeholder="https://your-searxng-instance.com"
                  @input="updateProviderConfig(type, { apiHost: ($event.target as HTMLInputElement).value })"
                />
              </div>
            </div>

            <!-- Google Search Engine ID -->
            <div v-if="type === 'google'" class="api-key-section">
              <div class="input-group">
                <label>Search Engine ID</label>
                <input
                  :value="getProviderConfig(type).searchEngineId || ''"
                  type="text"
                  class="form-input"
                  placeholder="输入 Search Engine ID..."
                  @input="updateProviderConfig(type, { searchEngineId: ($event.target as HTMLInputElement).value })"
                />
              </div>
            </div>

            <!-- Test Result -->
            <div
              v-if="testResults[type]"
              class="test-result"
              :class="{ success: testResults[type].success }"
            >
              <span class="material-symbols-outlined">
                {{ testResults[type].success ? 'check_circle' : 'error' }}
              </span>
              <span>{{ testResults[type].success ? '连接成功' : testResults[type].error }}</span>
            </div>

            <!-- Actions -->
            <div class="provider-actions">
              <button
                v-if="getProviderConfig(type).enabled && config.defaultProvider !== type"
                class="btn-ghost small"
                @click="setDefaultProvider(type)"
              >
                设为默认
              </button>
              <span v-if="config.defaultProvider === type" class="default-badge">
                默认
              </span>
              <button
                class="btn-ghost small"
                :disabled="testingProvider === type"
                @click="testProvider(type)"
              >
                <span v-if="testingProvider === type" class="material-symbols-outlined spinning">sync</span>
                <span v-else class="material-symbols-outlined">network_check</span>
                测试
              </button>
            </div>
          </div>
        </div>
      </section>

      <!-- Search Behavior -->
      <section class="settings-section">
        <h3 class="section-title">
          <span class="material-symbols-outlined">tune</span>
          搜索行为
        </h3>

        <div class="setting-item">
          <div class="setting-info">
            <label>默认结果数量</label>
            <span class="setting-desc">每次搜索返回的结果数量</span>
          </div>
          <div class="setting-control">
            <input
              v-model.number="config.resultCount"
              type="number"
              min="1"
              max="20"
              class="number-input"
            />
          </div>
        </div>

        <div class="setting-item">
          <div class="setting-info">
            <label>包含时间上下文</label>
            <span class="setting-desc">在搜索查询中添加当前日期</span>
          </div>
          <div class="setting-control">
            <label class="toggle-switch">
              <input v-model="config.includeTime" type="checkbox" />
              <span class="slider"></span>
            </label>
          </div>
        </div>

        <div class="setting-item">
          <div class="setting-info">
            <label>启用意图分析</label>
            <span class="setting-desc">自动判断是否需要搜索</span>
          </div>
          <div class="setting-control">
            <label class="toggle-switch">
              <input v-model="config.enableIntentAnalysis" type="checkbox" />
              <span class="slider"></span>
            </label>
          </div>
        </div>

        <div v-if="config.enableIntentAnalysis" class="setting-item">
          <div class="setting-info">
            <label>意图置信度阈值</label>
            <span class="setting-desc">低于此值时仍执行搜索</span>
          </div>
          <div class="setting-control">
            <input
              v-model.number="config.intentThreshold"
              type="range"
              min="0"
              max="1"
              step="0.1"
              class="range-input"
            />
            <span class="range-value">{{ config.intentThreshold.toFixed(1) }}</span>
          </div>
        </div>
      </section>

      <!-- Advanced Settings -->
      <section class="settings-section">
        <button class="section-toggle" @click="showAdvanced = !showAdvanced">
          <h3 class="section-title">
            <span class="material-symbols-outlined">settings</span>
            高级设置
          </h3>
          <span class="material-symbols-outlined toggle-icon">
            {{ showAdvanced ? 'expand_less' : 'expand_more' }}
          </span>
        </button>

        <div v-if="showAdvanced" class="advanced-content">
          <!-- Compression Mode -->
          <div class="setting-item vertical">
            <div class="setting-info">
              <label>结果压缩模式</label>
              <span class="setting-desc">控制如何处理搜索结果</span>
            </div>
            <div class="compression-options">
              <label
                v-for="mode in compressionModes"
                :key="mode.value"
                class="compression-option"
                :class="{ active: config.compressionMode === mode.value }"
              >
                <input
                  v-model="config.compressionMode"
                  type="radio"
                  :value="mode.value"
                />
                <div class="option-content">
                  <span class="option-label">{{ mode.label }}</span>
                  <span class="option-desc">{{ mode.description }}</span>
                </div>
              </label>
            </div>
          </div>

          <!-- Truncate Length -->
          <div v-if="config.compressionMode === 'truncate'" class="setting-item">
            <div class="setting-info">
              <label>截断长度</label>
              <span class="setting-desc">最大字符数</span>
            </div>
            <div class="setting-control">
              <input
                v-model.number="config.truncateLength"
                type="number"
                min="1000"
                max="20000"
                step="500"
                class="number-input wide"
              />
              <span class="unit">字符</span>
            </div>
          </div>

          <!-- RAG Settings -->
          <div v-if="config.compressionMode === 'rag'" class="setting-item">
            <div class="setting-info">
              <label>RAG 最大 Token</label>
              <span class="setting-desc">压缩后的最大 Token 数</span>
            </div>
            <div class="setting-control">
              <input
                v-model.number="config.ragMaxTokens"
                type="number"
                min="500"
                max="8000"
                step="100"
                class="number-input wide"
              />
              <span class="unit">tokens</span>
            </div>
          </div>

          <!-- Excluded Domains -->
          <div class="setting-item vertical">
            <div class="setting-info">
              <label>排除域名</label>
              <span class="setting-desc">搜索结果中排除的网站（每行一个）</span>
            </div>
            <textarea
              :value="config.excludeDomains.join('\n')"
              class="form-textarea"
              rows="3"
              placeholder="example.com&#10;spam-site.net"
              @input="config.excludeDomains = ($event.target as HTMLTextAreaElement).value.split('\n').filter(d => d.trim())"
            ></textarea>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.search-settings {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.settings-header {
  padding: 20px 24px;
  border-bottom: 1px solid var(--c-border);
}

.settings-header h2 {
  margin: 0 0 6px 0;
  font-size: 1.2rem;
  font-weight: 600;
  color: var(--c-text-main);
}

.settings-desc {
  margin: 0;
  font-size: 0.85rem;
  color: var(--c-text-muted);
}

.settings-content {
  flex: 1;
  overflow-y: auto;
  padding: 20px 24px;
}

/* Section */
.settings-section {
  margin-bottom: 32px;
}

.section-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}

.section-title {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 0;
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--c-text-main);
}

.section-title .material-symbols-outlined {
  font-size: 20px;
  color: var(--c-primary);
}

.provider-count {
  font-size: 0.8rem;
  color: var(--c-text-muted);
}

/* Providers Grid */
.providers-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: 16px;
}

.provider-card {
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 10px;
  padding: 16px;
  transition: all 0.2s ease;
}

.provider-card:hover {
  border-color: var(--c-primary-dim);
}

.provider-card.enabled {
  border-color: var(--c-primary);
}

.provider-card.default {
  background: var(--c-primary-dim);
}

.provider-card.testing {
  opacity: 0.7;
}

.provider-header {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 12px;
}

.provider-icon {
  width: 40px;
  height: 40px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--bg-panel);
  border-radius: 8px;
  flex-shrink: 0;
}

.provider-icon .material-symbols-outlined {
  font-size: 22px;
  color: var(--c-text-muted);
}

.provider-card.enabled .provider-icon .material-symbols-outlined {
  color: var(--c-primary);
}

.provider-info {
  flex: 1;
  min-width: 0;
}

.provider-name {
  display: block;
  font-size: 0.95rem;
  font-weight: 600;
  color: var(--c-text-main);
  margin-bottom: 4px;
}

.provider-desc {
  display: block;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  line-height: 1.4;
}

.toggle-btn {
  padding: 4px 12px;
  font-size: 0.7rem;
  font-weight: 600;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 4px;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s ease;
}

.toggle-btn:hover:not(:disabled) {
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.toggle-btn.active {
  background: var(--c-primary);
  border-color: var(--c-primary);
  color: var(--bg-main);
}

.toggle-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

/* API Key Section */
.api-key-section {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid rgba(255, 255, 255, 0.05);
}

.input-group {
  margin-bottom: 8px;
}

.input-group label {
  display: block;
  font-size: 0.7rem;
  color: var(--c-text-muted);
  margin-bottom: 6px;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.form-input {
  width: 100%;
  padding: 8px 12px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-main);
  font-size: 0.85rem;
}

.form-input:focus {
  outline: none;
  border-color: var(--c-primary);
}

.help-link {
  display: inline-block;
  font-size: 0.75rem;
  color: var(--c-primary);
  text-decoration: none;
}

.help-link:hover {
  text-decoration: underline;
}

/* Test Result */
.test-result {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 10px;
  margin-top: 12px;
  background: rgba(255, 100, 100, 0.1);
  border: 1px solid rgba(255, 100, 100, 0.3);
  border-radius: 6px;
  font-size: 0.8rem;
  color: var(--c-alert);
}

.test-result.success {
  background: rgba(100, 255, 150, 0.1);
  border-color: rgba(100, 255, 150, 0.3);
  color: var(--c-secondary);
}

.test-result .material-symbols-outlined {
  font-size: 16px;
}

/* Provider Actions */
.provider-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid rgba(255, 255, 255, 0.05);
}

.btn-ghost {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 12px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  font-size: 0.75rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-ghost:hover:not(:disabled) {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.btn-ghost:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.btn-ghost.small {
  padding: 4px 10px;
}

.btn-ghost .material-symbols-outlined {
  font-size: 16px;
}

.default-badge {
  padding: 4px 10px;
  background: var(--c-primary-dim);
  border-radius: 4px;
  font-size: 0.7rem;
  font-weight: 600;
  color: var(--c-primary);
}

/* Setting Item */
.setting-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.05);
}

.setting-item.vertical {
  flex-direction: column;
  align-items: stretch;
  gap: 12px;
}

.setting-item:last-child {
  border-bottom: none;
}

.setting-info {
  flex: 1;
}

.setting-info label {
  display: block;
  font-size: 0.9rem;
  font-weight: 500;
  color: var(--c-text-main);
  margin-bottom: 4px;
}

.setting-control {
  display: flex;
  align-items: center;
  gap: 8px;
}

/* Inputs */
.number-input {
  width: 80px;
  padding: 8px 12px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-main);
  font-size: 0.9rem;
  text-align: center;
}

.number-input.wide {
  width: 100px;
}

.number-input:focus {
  outline: none;
  border-color: var(--c-primary);
}

.range-input {
  width: 120px;
  accent-color: var(--c-primary);
}

.range-value {
  font-size: 0.85rem;
  color: var(--c-text-main);
  min-width: 30px;
}

.unit {
  font-size: 0.8rem;
  color: var(--c-text-muted);
}

/* Toggle Switch */
.toggle-switch {
  position: relative;
  display: inline-block;
  width: 44px;
  height: 24px;
}

.toggle-switch input {
  opacity: 0;
  width: 0;
  height: 0;
}

.slider {
  position: absolute;
  cursor: pointer;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: var(--c-border);
  border-radius: 24px;
  transition: 0.3s;
}

.slider::before {
  position: absolute;
  content: '';
  height: 18px;
  width: 18px;
  left: 3px;
  bottom: 3px;
  background: white;
  border-radius: 50%;
  transition: 0.3s;
}

.toggle-switch input:checked + .slider {
  background: var(--c-primary);
}

.toggle-switch input:checked + .slider::before {
  transform: translateX(20px);
}

/* Section Toggle */
.section-toggle {
  display: flex;
  justify-content: space-between;
  align-items: center;
  width: 100%;
  padding: 0;
  background: transparent;
  border: none;
  cursor: pointer;
  margin-bottom: 16px;
}

.section-toggle:hover .section-title {
  color: var(--c-primary);
}

.toggle-icon {
  font-size: 20px;
  color: var(--c-text-muted);
}

/* Compression Options */
.compression-options {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.compression-option {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 12px 14px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.2s ease;
}

.compression-option:hover {
  border-color: var(--c-primary-dim);
}

.compression-option.active {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.compression-option input {
  margin-top: 2px;
  accent-color: var(--c-primary);
}

.option-content {
  flex: 1;
}

.option-label {
  display: block;
  font-size: 0.9rem;
  font-weight: 500;
  color: var(--c-text-main);
  margin-bottom: 2px;
}

.option-desc {
  font-size: 0.8rem;
  color: var(--c-text-muted);
}

/* Textarea */
.form-textarea {
  width: 100%;
  padding: 10px 12px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-main);
  font-size: 0.85rem;
  font-family: inherit;
  resize: vertical;
}

.form-textarea:focus {
  outline: none;
  border-color: var(--c-primary);
}

/* Spinning animation */
.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* Light theme */
[data-theme="light"] .setting-item {
  border-bottom-color: rgba(0, 0, 0, 0.05);
}

[data-theme="light"] .api-key-section {
  border-top-color: rgba(0, 0, 0, 0.05);
}

[data-theme="light"] .provider-actions {
  border-top-color: rgba(0, 0, 0, 0.05);
}
</style>
