<script setup lang="ts">
/**
 * MCP Settings Panel Component
 * Configuration for MCP server management
 * 对标 Cherry-Studio MCP 设置
 */
import { ref, onMounted, computed } from 'vue'
import { useMcpStore } from '@/stores/mcp'
import { useToast } from '@/composables/useToast'

const mcpStore = useMcpStore()
const toast = useToast()

// Local settings state (synced with store)
const settings = ref({
  // Connection settings
  defaultTimeout: 30,
  maxRetries: 3,
  retryDelay: 1000,

  // Trust settings
  trustMode: 'prompt' as 'always' | 'prompt' | 'never',
  trustedServers: [] as string[],

  // Logging settings
  logLevel: 'info' as 'debug' | 'info' | 'warn' | 'error',
  maxLogEntries: 1000,
  persistLogs: false,

  // Performance settings
  maxConcurrentCalls: 5,
  cacheToolResults: true,
  cacheTTL: 300,

  // Auto-start settings
  autoStartEnabled: true,
  autoStartServers: [] as string[],
})

const loading = ref(false)
const saving = ref(false)
const hasChanges = ref(false)

const emit = defineEmits<{
  save: [settings: typeof settings.value]
  close: []
}>()

// Trust mode options
const trustModeOptions = [
  { value: 'always', label: '始终信任', description: '自动批准所有工具调用' },
  { value: 'prompt', label: '询问确认', description: '每次调用前询问用户' },
  { value: 'never', label: '从不信任', description: '拒绝所有工具调用' },
]

// Log level options
const logLevelOptions = [
  { value: 'debug', label: 'Debug', description: '详细调试信息' },
  { value: 'info', label: 'Info', description: '一般信息' },
  { value: 'warn', label: 'Warning', description: '警告信息' },
  { value: 'error', label: 'Error', description: '仅错误信息' },
]

// Load settings from backend on mount
onMounted(async () => {
  loading.value = true
  try {
    const loaded = await mcpStore.loadSettings()
    // Sync to local state
    Object.assign(settings.value, loaded)
  } catch (e) {
    console.error('Failed to load settings:', e)
    toast.error('加载设置失败')
  } finally {
    loading.value = false
  }
})

// Mark as changed when settings are modified
function markChanged() {
  hasChanges.value = true
}

async function handleSave() {
  saving.value = true
  try {
    const success = await mcpStore.saveSettings(settings.value)
    if (success) {
      hasChanges.value = false
      toast.success('设置已保存')
      emit('save', settings.value)
    } else {
      toast.error('保存设置失败')
    }
  } catch (e) {
    console.error('Failed to save settings:', e)
    toast.error('保存设置失败')
  } finally {
    saving.value = false
  }
}

async function resetToDefaults() {
  saving.value = true
  try {
    const success = await mcpStore.resetSettingsToDefaults()
    if (success) {
      // Sync reset settings to local state
      Object.assign(settings.value, mcpStore.settings)
      hasChanges.value = false
      toast.success('设置已恢复默认')
    } else {
      toast.error('恢复默认设置失败')
    }
  } catch (e) {
    console.error('Failed to reset settings:', e)
    toast.error('恢复默认设置失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="mcp-settings">
    <div class="settings-header">
      <h2>MCP 设置</h2>
      <p class="settings-desc">配置 MCP 服务器连接和行为</p>
    </div>

    <!-- Loading State -->
    <div v-if="loading" class="loading-state">
      <span class="material-symbols-outlined spinning">sync</span>
      <p>加载设置中...</p>
    </div>

    <div v-else class="settings-content">
      <!-- Connection Settings -->
      <section class="settings-section">
        <h3 class="section-title">
          <span class="material-symbols-outlined">link</span>
          连接设置
        </h3>

        <div class="setting-item">
          <div class="setting-info">
            <label>默认超时时间</label>
            <span class="setting-desc">服务器响应超时时间（秒）</span>
          </div>
          <div class="setting-control">
            <input
              v-model.number="settings.defaultTimeout"
              type="number"
              min="5"
              max="300"
              class="number-input"
              @input="markChanged"
            />
            <span class="unit">秒</span>
          </div>
        </div>

        <div class="setting-item">
          <div class="setting-info">
            <label>最大重试次数</label>
            <span class="setting-desc">连接失败后的重试次数</span>
          </div>
          <div class="setting-control">
            <input
              v-model.number="settings.maxRetries"
              type="number"
              min="0"
              max="10"
              class="number-input"
              @input="markChanged"
            />
            <span class="unit">次</span>
          </div>
        </div>

        <div class="setting-item">
          <div class="setting-info">
            <label>重试延迟</label>
            <span class="setting-desc">重试之间的等待时间</span>
          </div>
          <div class="setting-control">
            <input
              v-model.number="settings.retryDelay"
              type="number"
              min="100"
              max="10000"
              step="100"
              class="number-input"
              @input="markChanged"
            />
            <span class="unit">毫秒</span>
          </div>
        </div>
      </section>

      <!-- Trust Settings -->
      <section class="settings-section">
        <h3 class="section-title">
          <span class="material-symbols-outlined">security</span>
          信任设置
        </h3>

        <div class="setting-item vertical">
          <div class="setting-info">
            <label>工具调用信任模式</label>
            <span class="setting-desc">控制如何处理工具调用请求</span>
          </div>
          <div class="trust-options">
            <label
              v-for="option in trustModeOptions"
              :key="option.value"
              class="trust-option"
              :class="{ active: settings.trustMode === option.value }"
            >
              <input
                v-model="settings.trustMode"
                type="radio"
                :value="option.value"
                @change="markChanged"
              />
              <div class="option-content">
                <span class="option-label">{{ option.label }}</span>
                <span class="option-desc">{{ option.description }}</span>
              </div>
            </label>
          </div>
        </div>
      </section>

      <!-- Logging Settings -->
      <section class="settings-section">
        <h3 class="section-title">
          <span class="material-symbols-outlined">terminal</span>
          日志设置
        </h3>

        <div class="setting-item">
          <div class="setting-info">
            <label>日志级别</label>
            <span class="setting-desc">控制日志详细程度</span>
          </div>
          <div class="setting-control">
            <select v-model="settings.logLevel" class="select-input" @change="markChanged">
              <option v-for="opt in logLevelOptions" :key="opt.value" :value="opt.value">
                {{ opt.label }}
              </option>
            </select>
          </div>
        </div>

        <div class="setting-item">
          <div class="setting-info">
            <label>最大日志条数</label>
            <span class="setting-desc">内存中保留的最大日志数量</span>
          </div>
          <div class="setting-control">
            <input
              v-model.number="settings.maxLogEntries"
              type="number"
              min="100"
              max="10000"
              step="100"
              class="number-input"
              @input="markChanged"
            />
          </div>
        </div>

        <div class="setting-item">
          <div class="setting-info">
            <label>持久化日志</label>
            <span class="setting-desc">将日志保存到文件</span>
          </div>
          <div class="setting-control">
            <label class="toggle-switch">
              <input v-model="settings.persistLogs" type="checkbox" @change="markChanged" />
              <span class="slider"></span>
            </label>
          </div>
        </div>
      </section>

      <!-- Performance Settings -->
      <section class="settings-section">
        <h3 class="section-title">
          <span class="material-symbols-outlined">speed</span>
          性能设置
        </h3>

        <div class="setting-item">
          <div class="setting-info">
            <label>最大并发调用</label>
            <span class="setting-desc">同时执行的最大工具调用数</span>
          </div>
          <div class="setting-control">
            <input
              v-model.number="settings.maxConcurrentCalls"
              type="number"
              min="1"
              max="20"
              class="number-input"
              @input="markChanged"
            />
          </div>
        </div>

        <div class="setting-item">
          <div class="setting-info">
            <label>缓存工具结果</label>
            <span class="setting-desc">缓存相同参数的调用结果</span>
          </div>
          <div class="setting-control">
            <label class="toggle-switch">
              <input v-model="settings.cacheToolResults" type="checkbox" @change="markChanged" />
              <span class="slider"></span>
            </label>
          </div>
        </div>

        <div v-if="settings.cacheToolResults" class="setting-item">
          <div class="setting-info">
            <label>缓存有效期</label>
            <span class="setting-desc">缓存结果的有效时间</span>
          </div>
          <div class="setting-control">
            <input
              v-model.number="settings.cacheTTL"
              type="number"
              min="60"
              max="3600"
              step="60"
              class="number-input"
              @input="markChanged"
            />
            <span class="unit">秒</span>
          </div>
        </div>
      </section>

      <!-- Auto-start Settings -->
      <section class="settings-section">
        <h3 class="section-title">
          <span class="material-symbols-outlined">play_circle</span>
          自动启动
        </h3>

        <div class="setting-item">
          <div class="setting-info">
            <label>启用自动启动</label>
            <span class="setting-desc">应用启动时自动启动服务器</span>
          </div>
          <div class="setting-control">
            <label class="toggle-switch">
              <input v-model="settings.autoStartEnabled" type="checkbox" @change="markChanged" />
              <span class="slider"></span>
            </label>
          </div>
        </div>
      </section>
    </div>

    <!-- Footer -->
    <div class="settings-footer">
      <button class="btn-ghost" @click="resetToDefaults" :disabled="saving">
        <span class="material-symbols-outlined">restart_alt</span>
        恢复默认
      </button>
      <div class="footer-actions">
        <span v-if="hasChanges" class="unsaved-indicator">有未保存的更改</span>
        <button class="btn-ghost" @click="emit('close')">取消</button>
        <button class="btn-primary" @click="handleSave" :disabled="saving || !hasChanges">
          <span v-if="saving" class="material-symbols-outlined spinning">sync</span>
          {{ saving ? '保存中...' : '保存设置' }}
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.mcp-settings {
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

.settings-section:last-child {
  margin-bottom: 0;
}

.section-title {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 0 0 16px 0;
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--c-text-main);
}

.section-title .material-symbols-outlined {
  font-size: 20px;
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

.setting-desc {
  font-size: 0.8rem;
  color: var(--c-text-muted);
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

.number-input:focus {
  outline: none;
  border-color: var(--c-primary);
}

.select-input {
  padding: 8px 12px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-main);
  font-size: 0.9rem;
  min-width: 120px;
}

.select-input:focus {
  outline: none;
  border-color: var(--c-primary);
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

/* Trust Options */
.trust-options {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.trust-option {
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

.trust-option:hover {
  border-color: var(--c-primary-dim);
}

.trust-option.active {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.trust-option input {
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

/* Footer */
.settings-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 24px;
  border-top: 1px solid var(--c-border);
  background: var(--bg-panel);
}

.footer-actions {
  display: flex;
  gap: 12px;
}

.btn-ghost {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  background: transparent;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-muted);
  font-size: 0.85rem;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-ghost:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}

.btn-ghost .material-symbols-outlined {
  font-size: 18px;
}

.btn-primary {
  padding: 8px 20px;
  background: var(--c-primary);
  border: none;
  border-radius: 6px;
  color: var(--bg-main);
  font-size: 0.85rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
}

.btn-primary:hover {
  opacity: 0.9;
}

.btn-primary:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

/* Loading State */
.loading-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 60px 20px;
  color: var(--c-text-muted);
}

.loading-state .material-symbols-outlined {
  font-size: 32px;
  margin-bottom: 12px;
  color: var(--c-primary);
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* Unsaved Indicator */
.unsaved-indicator {
  font-size: 0.8rem;
  color: var(--c-warning, #f59e0b);
  margin-right: 12px;
}

/* Light theme */
[data-theme="light"] .setting-item {
  border-bottom-color: rgba(0, 0, 0, 0.05);
}
</style>
