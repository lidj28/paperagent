<script setup lang="ts">
/**
 * Syntax Theme Selector Component
 * Allows users to select code highlighting theme
 * 对标 Cherry-Studio 代码主题选择
 */
import { computed } from 'vue'
import { useSettingsStore, SYNTAX_THEMES, type SyntaxTheme } from '@/stores/settings'

const settingsStore = useSettingsStore()

// Group themes by dark/light
const darkThemes = computed(() => SYNTAX_THEMES.filter(t => t.isDark))
const lightThemes = computed(() => SYNTAX_THEMES.filter(t => !t.isDark))

// Current theme info
const currentTheme = computed(() =>
  SYNTAX_THEMES.find(t => t.id === settingsStore.effectiveSyntaxTheme)
)

function selectTheme(themeId: SyntaxTheme) {
  settingsStore.setSyntaxTheme(themeId)
}

// Sample code for preview
const sampleCode = `function greet(name: string) {
  // Say hello
  const message = \`Hello, \${name}!\`
  console.log(message)
  return { success: true, count: 42 }
}`
</script>

<template>
  <div class="syntax-theme-selector">
    <div class="selector-header">
      <h3 class="selector-title">代码高亮主题</h3>
      <div class="auto-toggle">
        <label class="toggle-label">
          <input
            type="checkbox"
            :checked="settingsStore.codeBlock.autoSyntaxTheme"
            @change="settingsStore.toggleAutoSyntaxTheme()"
          />
          <span>自动匹配应用主题</span>
        </label>
      </div>
    </div>

    <!-- Current theme preview -->
    <div class="theme-preview" :data-syntax-theme="settingsStore.effectiveSyntaxTheme">
      <div class="preview-header">
        <span class="preview-label">当前主题: {{ currentTheme?.name }}</span>
      </div>
      <pre class="preview-code code-content"><code>{{ sampleCode }}</code></pre>
    </div>

    <!-- Theme groups -->
    <div class="theme-groups">
      <!-- Dark themes -->
      <div class="theme-group">
        <h4 class="group-title">深色主题</h4>
        <div class="theme-grid">
          <button
            v-for="theme in darkThemes"
            :key="theme.id"
            class="theme-btn"
            :class="{ active: settingsStore.codeBlock.syntaxTheme === theme.id }"
            @click="selectTheme(theme.id)"
          >
            <span class="theme-name">{{ theme.name }}</span>
            <span v-if="settingsStore.codeBlock.syntaxTheme === theme.id" class="check-icon">
              <span class="material-symbols-outlined">check</span>
            </span>
          </button>
        </div>
      </div>

      <!-- Light themes -->
      <div class="theme-group">
        <h4 class="group-title">浅色主题</h4>
        <div class="theme-grid">
          <button
            v-for="theme in lightThemes"
            :key="theme.id"
            class="theme-btn"
            :class="{ active: settingsStore.codeBlock.syntaxTheme === theme.id }"
            @click="selectTheme(theme.id)"
          >
            <span class="theme-name">{{ theme.name }}</span>
            <span v-if="settingsStore.codeBlock.syntaxTheme === theme.id" class="check-icon">
              <span class="material-symbols-outlined">check</span>
            </span>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.syntax-theme-selector {
  padding: 16px;
}

.selector-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}

.selector-title {
  margin: 0;
  font-size: 1rem;
  font-weight: 600;
  color: var(--c-text-main);
}

.auto-toggle {
  display: flex;
  align-items: center;
}

.toggle-label {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.85rem;
  color: var(--c-text-muted);
  cursor: pointer;
}

.toggle-label input[type="checkbox"] {
  width: 16px;
  height: 16px;
  accent-color: var(--c-primary);
}

/* Theme preview */
.theme-preview {
  margin-bottom: 20px;
  border: var(--border-base);
  border-radius: 8px;
  overflow: hidden;
}

.preview-header {
  padding: 8px 12px;
  background: var(--bg-card);
  border-bottom: var(--border-base);
}

.preview-label {
  font-size: 0.8rem;
  color: var(--c-text-muted);
}

.preview-code {
  margin: 0;
  padding: 12px 16px;
  font-family: 'Fira Code', 'Consolas', 'Monaco', monospace;
  font-size: 0.85rem;
  line-height: 1.5;
  background: var(--bg-main);
  overflow-x: auto;
}

/* Theme groups */
.theme-groups {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.theme-group {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.group-title {
  margin: 0;
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-text-muted);
}

.theme-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
  gap: 8px;
}

.theme-btn {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 12px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 6px;
  color: var(--c-text-main);
  font-size: 0.85rem;
  cursor: pointer;
  transition: all 0.15s ease;
}

.theme-btn:hover {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.theme-btn.active {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.theme-name {
  flex: 1;
  text-align: left;
}

.check-icon {
  display: flex;
  align-items: center;
  color: var(--c-primary);
}

.check-icon .material-symbols-outlined {
  font-size: 16px;
}
</style>
