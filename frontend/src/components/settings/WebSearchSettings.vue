<script setup lang="ts">
/**
 * 联网搜索设置 — 搜索提供商 / API Key / 网页抓取 / 域名白名单 / 实测
 * 后端配置存 DB（保存即生效），聊天与分析管道的 web_search/fetch_url 走同一配置。
 */
import { ref, computed, onMounted } from 'vue'
import { failureReason } from '@/components/workspace/discoveryState'
import {
  getWebSearchConfig,
  saveWebSearchConfig,
  testWebSearch,
  type WebSearchConfig,
  type WebSearchProviderMeta,
  type WebSearchTestResult,
} from '@/api/webSearch'

const loading = ref(true)
const loadError = ref<string | null>(null)
const saving = ref(false)
const saveFlash = ref(false)
const saveError = ref('')
const keyDrafts = ref<Record<string, string>>({})
let confirmed: WebSearchConfig
let writes = Promise.resolve()
let pending = 0
let flashTimer: ReturnType<typeof setTimeout>

const config = ref<WebSearchConfig | null>(null)
const providers = ref<WebSearchProviderMeta[]>([])
const builtinWhitelist = ref<string[]>([])

const KEY_PROVIDERS: Array<{ id: 'tavily' | 'brave' | 'bing'; name: string; helpUrl: string; placeholder: string }> = [
  { id: 'tavily', name: 'Tavily', helpUrl: 'https://app.tavily.com/home', placeholder: 'tvly-...' },
  { id: 'brave', name: 'Brave Search', helpUrl: 'https://api-dashboard.search.brave.com/', placeholder: 'BSA...' },
  { id: 'bing', name: 'Bing', helpUrl: 'https://portal.azure.com/', placeholder: 'Azure 订阅密钥' },
]

const PROVIDER_OPTIONS = computed(() => [
  { id: 'auto', label: '自动（优先已配 Key 的提供商，否则 DuckDuckGo）' },
  ...providers.value.map((p) => ({
    id: p.id,
    label: p.requiresKey ? `${p.name}${p.hasKey ? '' : '（未配 Key）'}` : p.name,
  })),
])

const showKey = ref<Record<string, boolean>>({})

onMounted(loadConfig)

async function loadConfig() {
  loading.value = true
  loadError.value = null
  try {
    const data = await getWebSearchConfig()
    confirmed = data.config
    config.value = { ...confirmed }
    providers.value = data.providers
    builtinWhitelist.value = data.builtinWhitelist
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : '加载配置失败'
  } finally {
    loading.value = false
  }
}

function persist(patch: Partial<WebSearchConfig>) {
  if (!config.value) return
  if (!pending) saveError.value = ''
  clearTimeout(flashTimer)
  saveFlash.value = false
  testResult.value = null
  pending++
  saving.value = true
  // A key blur and a select change may occur on the same click. Persist them in
  // order, and only reconcile visible controls when all queued patches settle.
  config.value = { ...config.value, ...patch, api_keys: {} }
  writes = writes.then(async () => {
    try {
      const data = await saveWebSearchConfig(patch)
      if (!data.success) throw new Error('服务器未保存配置')
      confirmed = data.config
      providers.value = data.providers
      for (const [id, key] of Object.entries(patch.api_keys || {})) {
        if (keyDrafts.value[id]?.trim() === key || !key) keyDrafts.value[id] = ''
      }
    } catch (e) {
      saveError.value = '保存失败，' + failureReason(e)
    } finally {
      if (--pending === 0) {
        config.value = { ...confirmed }
        saving.value = false
        saveFlash.value = !saveError.value
        flashTimer = setTimeout(() => (saveFlash.value = false), 1500)
      }
    }
  })
}

function handleProviderChange(e: Event) {
  const value = (e.target as HTMLSelectElement).value as WebSearchConfig['provider']
  persist({ provider: value })
}

function handleKeyBlur(providerId: string) {
  const key = keyDrafts.value[providerId]?.trim()
  if (key) persist({ api_keys: { [providerId]: key } })
}

function hasKey(id: string) {
  return providers.value.some(p => p.id === id && p.hasKey)
}

function handleMaxResultsChange() {
  if (!config.value) return
  persist({ max_results: config.value.max_results })
}

function toggleFetchUrl() {
  if (!config.value) return
  persist({ fetch_url_enabled: !config.value.fetch_url_enabled })
}

// ==================== 域名准入 ====================

const newDomain = ref('')
const newBlockedDomain = ref('')
const showBuiltinList = ref(false)

function normalizeDomain(raw: string): string {
  return raw.trim().toLowerCase().replace(/^https?:\/\//, '').split('/')[0].split(':')[0]
}

function setPolicy(policy: 'open' | 'whitelist') {
  if (!config.value || config.value.domain_policy === policy) return
  persist({ domain_policy: policy })
}

function addDomain() {
  if (!config.value) return
  const domain = normalizeDomain(newDomain.value)
  if (!domain) return
  if (config.value.custom_whitelist.includes(domain) || builtinWhitelist.value.includes(domain)) {
    newDomain.value = ''
    return
  }
  persist({ custom_whitelist: [...config.value.custom_whitelist, domain] })
  newDomain.value = ''
}

function removeDomain(domain: string) {
  if (!config.value) return
  persist({ custom_whitelist: config.value.custom_whitelist.filter((d) => d !== domain) })
}

function addBlockedDomain() {
  if (!config.value) return
  const domain = normalizeDomain(newBlockedDomain.value)
  if (!domain) return
  if (config.value.domain_blacklist.includes(domain)) {
    newBlockedDomain.value = ''
    return
  }
  persist({ domain_blacklist: [...config.value.domain_blacklist, domain] })
  newBlockedDomain.value = ''
}

function removeBlockedDomain(domain: string) {
  if (!config.value) return
  persist({ domain_blacklist: config.value.domain_blacklist.filter((d) => d !== domain) })
}

// ==================== 测试搜索 ====================

const testQuery = ref('大语言模型 最新进展')
const testing = ref(false)
const testResult = ref<WebSearchTestResult | null>(null)

async function handleTest() {
  if (!config.value || testing.value) return
  testing.value = true
  testResult.value = null
  try {
    await writes
    if (saveError.value) return
    testResult.value = await testWebSearch({
      provider: config.value.provider,
      query: testQuery.value || undefined,
    })
  } catch (e) {
    testResult.value = { success: false, error: e instanceof Error ? e.message : '测试请求失败' }
  } finally {
    testing.value = false
  }
}

const providerDisplayName = computed(() => {
  const id = testResult.value?.provider
  if (!id) return ''
  return providers.value.find((p) => p.id === id)?.name || id
})
</script>

<template>
  <div class="websearch-settings">
    <!-- 加载/错误态 -->
    <div v-if="loading" class="state-block">
      <span class="material-symbols-outlined spinning">sync</span>
      <p>加载配置中...</p>
    </div>
    <div v-else-if="loadError || !config" class="state-block error">
      <span class="material-symbols-outlined">error</span>
      <p>{{ loadError || '配置加载失败' }}</p>
      <button class="btn-ghost" @click="loadConfig">重试</button>
    </div>

    <template v-else>
      <div v-if="saveError" role="alert" class="save-error">{{ saveError }}</div>
      <div v-else class="save-indicator" role="status" :class="{ visible: saveFlash || saving }">
        <span class="material-symbols-outlined">{{ saving ? 'sync' : 'check_circle' }}</span>
        {{ saving ? '保存中…' : saveFlash ? '已保存' : '' }}
      </div>

      <!-- 搜索提供商 -->
      <section class="setting-section">
        <h4 class="section-heading">搜索提供商</h4>
        <p class="section-hint">聊天联网开关与分析 Agent 的 web_search 工具都使用此配置；付费提供商失败时自动降级 DuckDuckGo</p>
        <select class="form-input" :value="config.provider" @change="handleProviderChange">
          <option v-for="opt in PROVIDER_OPTIONS" :key="opt.id" :value="opt.id">{{ opt.label }}</option>
        </select>

        <div class="key-list">
          <div v-for="kp in KEY_PROVIDERS" :key="kp.id" class="key-row">
            <label class="key-label">{{ kp.name }}</label>
            <div class="key-input-wrap">
              <input
                v-model="keyDrafts[kp.id]"
                :aria-label="kp.name + ' API Key'"
                :type="showKey[kp.id] ? 'text' : 'password'"
                class="form-input"
                :placeholder="hasKey(kp.id) ? '已配置，输入新密钥可替换' : kp.placeholder"
                @blur="handleKeyBlur(kp.id)"
              />
              <button
                class="icon-btn"
                :title="showKey[kp.id] ? '隐藏' : '显示'"
                @click="showKey[kp.id] = !showKey[kp.id]"
              >
                <span class="material-symbols-outlined">{{ showKey[kp.id] ? 'visibility_off' : 'visibility' }}</span>
              </button>
            </div>
            <button v-if="hasKey(kp.id)" class="help-link" :disabled="saving"
              @click="persist({ api_keys: { [kp.id]: '' } })">清除密钥</button>
            <a v-else :href="kp.helpUrl" target="_blank" class="help-link">获取 Key →</a>
          </div>
        </div>

        <div class="inline-field">
          <label for="web-results-limit">每次搜索结果上限</label>
          <input
            id="web-results-limit"
            v-model.number="config.max_results"
            type="number"
            min="1"
            max="10"
            class="form-input small"
            @change="handleMaxResultsChange"
          />
        </div>
      </section>

      <!-- 网页抓取 -->
      <section class="setting-section">
        <div class="toggle-row">
          <div>
            <h4 class="section-heading">网页抓取（fetch_url）</h4>
            <p class="section-hint">允许 AI 读取网页正文（搜索结果页、项目主页、博客等）；私网/环回地址始终禁止</p>
          </div>
          <button class="toggle-btn" :class="{ active: config.fetch_url_enabled }" @click="toggleFetchUrl">
            {{ config.fetch_url_enabled ? '已启用' : '已禁用' }}
          </button>
        </div>
      </section>

      <!-- 域名准入 -->
      <section class="setting-section">
        <h4 class="section-heading">域名准入策略</h4>
        <p class="section-hint">被拦截的访问会在聊天里以红色工具块 + 提示行显示，不会静默失败</p>

        <div class="policy-row">
          <button
            class="policy-option"
            :class="{ active: config.domain_policy === 'open' }"
            @click="setPolicy('open')"
          >
            <span class="policy-title">开放（推荐）</span>
            <span class="policy-desc">公网域名默认放行，仅拦黑名单</span>
          </button>
          <button
            class="policy-option"
            :class="{ active: config.domain_policy === 'whitelist' }"
            @click="setPolicy('whitelist')"
          >
            <span class="policy-title">严格</span>
            <span class="policy-desc">仅放行白名单（内置 + 自定义）</span>
          </button>
        </div>

        <!-- 黑名单 -->
        <h5 class="sub-heading">黑名单（两种策略下都拦截）</h5>
        <div class="domain-add">
          <input
            v-model="newBlockedDomain"
            class="form-input"
            placeholder="禁止访问的域名，如 example.com"
            @keydown.enter="addBlockedDomain"
          />
          <button class="btn-ghost" :disabled="!newBlockedDomain.trim()" @click="addBlockedDomain">
            <span class="material-symbols-outlined">block</span> 添加
          </button>
        </div>
        <div v-if="config.domain_blacklist.length" class="domain-chips">
          <span v-for="domain in config.domain_blacklist" :key="domain" class="domain-chip blocked">
            {{ domain }}
            <button class="chip-remove" :title="`移除 ${domain}`" @click="removeBlockedDomain(domain)">
              <span class="material-symbols-outlined">close</span>
            </button>
          </span>
        </div>
        <p v-else class="empty-hint">黑名单为空</p>

        <!-- 白名单（严格模式生效） -->
        <h5 class="sub-heading">
          白名单
          <span class="sub-tag">{{ config.domain_policy === 'whitelist' ? '生效中' : '仅严格模式生效' }}</span>
        </h5>
        <div class="domain-add">
          <input
            v-model="newDomain"
            class="form-input"
            placeholder="追加域名，如 openai.com"
            @keydown.enter="addDomain"
          />
          <button class="btn-ghost" :disabled="!newDomain.trim()" @click="addDomain">
            <span class="material-symbols-outlined">add</span> 添加
          </button>
        </div>

        <div v-if="config.custom_whitelist.length" class="domain-chips">
          <span v-for="domain in config.custom_whitelist" :key="domain" class="domain-chip custom">
            {{ domain }}
            <button class="chip-remove" :title="`移除 ${domain}`" @click="removeDomain(domain)">
              <span class="material-symbols-outlined">close</span>
            </button>
          </span>
        </div>
        <p v-else class="empty-hint">还没有自定义域名</p>

        <button class="builtin-toggle" @click="showBuiltinList = !showBuiltinList">
          <span class="material-symbols-outlined">{{ showBuiltinList ? 'expand_less' : 'expand_more' }}</span>
          内置白名单（{{ builtinWhitelist.length }} 个）
        </button>
        <div v-if="showBuiltinList" class="domain-chips">
          <span v-for="domain in builtinWhitelist" :key="domain" class="domain-chip">{{ domain }}</span>
        </div>
      </section>

      <!-- 测试搜索 -->
      <section class="setting-section">
        <h4 class="section-heading">测试搜索</h4>
        <div class="test-row">
          <input v-model="testQuery" class="form-input" placeholder="测试关键词" @keydown.enter="handleTest" />
          <button class="btn-cyber" :disabled="testing" @click="handleTest">
            <span class="material-symbols-outlined" :class="{ spinning: testing }">
              {{ testing ? 'sync' : 'travel_explore' }}
            </span>
            {{ testing ? '搜索中...' : '测试' }}
          </button>
        </div>

        <div v-if="testResult" class="test-outcome" :class="{ success: testResult.success }">
          <template v-if="testResult.success">
            <div class="outcome-meta">
              <span class="material-symbols-outlined">check_circle</span>
              {{ providerDisplayName }} 搜索成功（{{ testResult.latency_ms }}ms）
            </div>
            <div v-for="(r, i) in testResult.results" :key="i" class="result-item">
              <a :href="r.url" target="_blank" class="result-title">{{ r.title || r.url }}</a>
              <p v-if="r.snippet" class="result-snippet">{{ r.snippet }}</p>
            </div>
          </template>
          <template v-else>
            <div class="outcome-meta">
              <span class="material-symbols-outlined">error</span>
              {{ providerDisplayName ? providerDisplayName + '：' : '' }}{{ testResult.error }}
            </div>
          </template>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.save-error {
  color: var(--c-alert);
  font-size: 13px;
  margin-bottom: 10px;
}
.websearch-settings {
  position: relative;
  max-width: 720px;
}

.state-block {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 50px 0;
  color: var(--c-text-muted);
}

.state-block .material-symbols-outlined {
  font-size: 40px;
}

.state-block.error .material-symbols-outlined {
  color: var(--c-alert);
}

.save-indicator {
  position: absolute;
  top: -6px;
  right: 0;
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 0.8rem;
  color: var(--c-secondary);
  opacity: 0;
  transition: opacity 0.3s ease;
  pointer-events: none;
}

.save-indicator.visible {
  opacity: 1;
}

.save-indicator .material-symbols-outlined {
  font-size: 16px;
}

.setting-section {
  padding: 18px 0;
  border-bottom: var(--border-base);
}

.setting-section:last-child {
  border-bottom: none;
}

.section-heading {
  font-size: 0.9rem;
  font-weight: 600;
  margin: 0 0 4px;
}

.section-hint {
  font-size: 0.75rem;
  color: var(--c-text-muted);
  margin: 0 0 12px;
  line-height: 1.5;
}

.form-input {
  width: 100%;
  padding: 9px 12px;
  background: var(--bg-main);
  border: var(--border-base);
  color: var(--c-text-main);
  font-size: 0.85rem;
}

.form-input:focus {
  outline: none;
  border-color: var(--c-primary);
}

.form-input.small {
  width: 90px;
}

/* Key 列表 */
.key-list {
  margin-top: 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.key-row {
  display: grid;
  grid-template-columns: 110px 1fr auto;
  align-items: center;
  gap: 10px;
}

.key-label {
  font-size: 0.82rem;
  color: var(--c-text-main);
}

.key-input-wrap {
  display: flex;
  align-items: center;
  gap: 6px;
}

.icon-btn {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  padding: 4px;
  display: flex;
}

.icon-btn:hover {
  color: var(--c-primary);
}

.icon-btn .material-symbols-outlined {
  font-size: 18px;
}

.help-link {
  font-size: 0.75rem;
  color: var(--c-primary);
  text-decoration: none;
  white-space: nowrap;
}

.help-link:hover {
  text-decoration: underline;
}

.inline-field {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 14px;
}

.inline-field label {
  font-size: 0.82rem;
  color: var(--c-text-main);
}

/* 开关行 */
.toggle-row {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
}

.toggle-row .section-hint {
  margin-bottom: 0;
}

.toggle-btn {
  flex-shrink: 0;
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

/* 白名单 */
.policy-row {
  display: flex;
  gap: 10px;
  margin-bottom: 6px;
}

.policy-option {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 10px 12px;
  text-align: left;
  background: var(--bg-main);
  border: var(--border-base);
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s ease;
}

.policy-option:hover {
  border-color: var(--c-primary);
}

.policy-option.active {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
  color: var(--c-text-main);
}

.policy-title {
  font-size: 0.83rem;
  font-weight: 600;
}

.policy-desc {
  font-size: 0.72rem;
  color: var(--c-text-muted);
}

.sub-heading {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.8rem;
  font-weight: 600;
  margin: 18px 0 8px;
}

.sub-tag {
  font-size: 0.68rem;
  font-weight: 400;
  color: var(--c-text-muted);
  border: var(--border-base);
  padding: 1px 6px;
  border-radius: 3px;
}

.domain-chip.blocked {
  border-color: rgba(255, 100, 100, 0.4);
  color: var(--c-alert);
}

.domain-add {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}

.domain-add .form-input {
  flex: 1;
}

.domain-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 10px;
}

.domain-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 10px;
  font-size: 0.75rem;
  background: var(--bg-main);
  border: var(--border-base);
  color: var(--c-text-muted);
  border-radius: 3px;
}

.domain-chip.custom {
  border-color: var(--c-primary-dim);
  color: var(--c-text-main);
}

.chip-remove {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  padding: 0;
  display: flex;
}

.chip-remove:hover {
  color: var(--c-alert);
}

.chip-remove .material-symbols-outlined {
  font-size: 14px;
}

.empty-hint {
  font-size: 0.78rem;
  color: var(--c-text-muted);
  margin: 0 0 10px;
}

.builtin-toggle {
  display: flex;
  align-items: center;
  gap: 4px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  font-size: 0.78rem;
  cursor: pointer;
  padding: 4px 0;
  margin-bottom: 8px;
}

.builtin-toggle:hover {
  color: var(--c-primary);
}

.builtin-toggle .material-symbols-outlined {
  font-size: 18px;
}

/* 测试搜索 */
.test-row {
  display: flex;
  gap: 8px;
}

.test-row .form-input {
  flex: 1;
}

.btn-ghost {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 14px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.8rem;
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

.btn-ghost .material-symbols-outlined {
  font-size: 16px;
}

.btn-cyber {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 18px;
  background: var(--c-primary);
  border: 1px solid var(--c-primary);
  color: var(--bg-main);
  font-size: 0.8rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-cyber:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn-cyber .material-symbols-outlined {
  font-size: 16px;
}

.test-outcome {
  margin-top: 14px;
  padding: 12px 14px;
  background: rgba(255, 100, 100, 0.08);
  border: 1px solid rgba(255, 100, 100, 0.3);
  font-size: 0.82rem;
}

.test-outcome.success {
  background: rgba(100, 255, 150, 0.06);
  border-color: rgba(100, 255, 150, 0.25);
}

.outcome-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--c-alert);
  margin-bottom: 4px;
}

.test-outcome.success .outcome-meta {
  color: var(--c-secondary);
}

.outcome-meta .material-symbols-outlined {
  font-size: 18px;
}

.result-item {
  padding: 8px 0 0;
}

.result-title {
  color: var(--c-primary);
  text-decoration: none;
  font-size: 0.83rem;
}

.result-title:hover {
  text-decoration: underline;
}

.result-snippet {
  margin: 2px 0 0;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
