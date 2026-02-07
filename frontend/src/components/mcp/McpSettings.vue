<script setup lang="ts">
/**
 * MCP Settings Panel Component
 * Configuration for MCP server management
 * 只展示实际生效的设置项
 */
import { ref, onMounted } from 'vue'
import { useMcpStore } from '@/stores/mcp'
import { useToast } from '@/composables/useToast'

const mcpStore = useMcpStore()
const toast = useToast()

// Local settings state (synced with store)
const settings = ref({
  // Trust settings - 同步到 MCPPermissionManager.default_permission
  trustMode: 'prompt' as 'always' | 'prompt' | 'never',

  // Performance settings - 传给 ToolExecutionPipeline.concurrent_limit
  maxConcurrentCalls: 5,

  // Auto-start settings - 控制 MCPServerManager.initialize() 是否自动启动
  autoStartEnabled: true,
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
  { value: 'always', label: '始终信任', icon: 'check_circle', description: '自动批准所有工具调用，无需确认' },
  { value: 'prompt', label: '询问确认', icon: 'help', description: '每次工具调用前询问用户批准' },
  { value: 'never', label: '从不信任', icon: 'block', description: '拒绝所有未单独授权的工具调用' },
]

// Load settings from backend on mount
onMounted(async () => {
  loading.value = true
  try {
    const loaded = await mcpStore.loadSettings()
    // Sync to local state (only the fields we care about)
    if (loaded) {
      settings.value.trustMode = loaded.trustMode ?? 'prompt'
      settings.value.maxConcurrentCalls = loaded.maxConcurrentCalls ?? 5
      settings.value.autoStartEnabled = loaded.autoStartEnabled ?? true
    }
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
      const s = mcpStore.settings
      settings.value.trustMode = s.trustMode ?? 'prompt'
      settings.value.maxConcurrentCalls = s.maxConcurrentCalls ?? 5
      settings.value.autoStartEnabled = s.autoStartEnabled ?? true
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
      <p class="settings-desc">配置 MCP 工具调用行为</p>
    </div>

    <!-- Loading State -->
    <div v-if="loading" class="loading-state">
      <span class="material-symbols-outlined spinning">sync</span>
      <p>加载设置中...</p>
    </div>

    <div v-else class="settings-content">
      <!-- Trust Settings -->
      <section class="settings-section">
        <h3 class="section-title">
          <span class="material-symbols-outlined">security</span>
          工具信任模式
        </h3>
        <p class="section-desc">控制 LLM 调用工具时的默认权限策略。可在「权限」标签页中对单个工具单独设置。</p>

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
              <div class="option-header">
                <span class="material-symbols-outlined option-icon">{{ option.icon }}</span>
                <span class="option-label">{{ option.label }}</span>
              </div>
              <span class="option-desc">{{ option.description }}</span>
            </div>
          </label>
        </div>
      </section>

      <!-- Performance Settings -->
      <section class="settings-section">
        <h3 class="section-title">
          <span class="material-symbols-outlined">speed</span>
          执行设置
        </h3>

        <div class="setting-item">
          <div class="setting-info">
            <label>最大并发调用</label>
            <span class="setting-desc">LLM 批量调用工具时的最大并行数</span>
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
            <span class="setting-desc">后端启动时自动启动标记为「自动启动」的 MCP 服务器</span>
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
  margin: 0 0 8px 0;
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--c-text-main);
}

.section-title .material-symbols-outlined {
  font-size: 20px;
  color: var(--c-primary);
}

.section-desc {
  margin: 0 0 16px 0;
  font-size: 0.8rem;
  color: var(--c-text-muted);
  line-height: 1.5;
}

/* Setting Item */
.setting-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.05);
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

.option-header {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 2px;
}

.option-icon {
  font-size: 18px !important;
  color: var(--c-text-muted);
}

.trust-option.active .option-icon {
  color: var(--c-primary);
}

.option-label {
  font-size: 0.9rem;
  font-weight: 500;
  color: var(--c-text-main);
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
  align-items: center;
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
