<script setup lang="ts">
/**
 * Code Block Component
 * Syntax highlighted code with copy and actions
 * Enhanced with:
 * - Line numbers
 * - Auto-collapse for long code
 * - Copy feedback animation
 * - HTML Artifacts support
 * - Multiple syntax themes
 */
import { computed, ref, watch } from 'vue'
import hljs from 'highlight.js'
import type { CodeBlock } from '@/types/message'
import HtmlArtifactsCard from './HtmlArtifactsCard.vue'
import HtmlArtifactsPopup from './HtmlArtifactsPopup.vue'
import { useSettingsStore } from '@/stores/settings'

// Settings store for syntax theme
const settingsStore = useSettingsStore()

const props = defineProps<{
  block: CodeBlock
  isStreaming?: boolean
  /** Show line numbers */
  showLineNumbers?: boolean
  /** Auto-collapse threshold (lines) */
  collapseThreshold?: number
  /** Max visible lines when collapsed */
  collapsedLines?: number
}>()

const emit = defineEmits<{
  update: [content: string]
}>()

// Defaults
const LINE_NUMBER_DEFAULT = true
const COLLAPSE_THRESHOLD = 30
const COLLAPSED_LINES = 10

const copied = ref(false)
const expanded = ref(true)
const showEditor = ref(false)
const isCollapsed = ref(false)

// Detect language or use provided
const language = computed(() => {
  if (props.block.language) return props.block.language
  // Try to detect from content
  const result = hljs.highlightAuto(props.block.content)
  return result.language || 'plaintext'
})

// Check if this is an HTML/SVG artifact that should use the enhanced preview
const isHtmlArtifact = computed(() => {
  const lang = language.value.toLowerCase()
  return ['html', 'htm', 'svg'].includes(lang)
})

// View mode: 'source' | 'preview' | 'artifacts'
type ViewMode = 'source' | 'preview' | 'artifacts'
const viewMode = ref<ViewMode>(isHtmlArtifact.value ? 'artifacts' : 'source')

// Auto-switch to artifacts when language is detected as HTML
const hasAutoSwitched = ref(isHtmlArtifact.value)
watch(isHtmlArtifact, (val) => {
  if (val && !hasAutoSwitched.value) {
    viewMode.value = 'artifacts'
    hasAutoSwitched.value = true
  }
})

// Split content into lines
const codeLines = computed(() => {
  return props.block.content.split('\n')
})

// Line count for display
const lineCount = computed(() => codeLines.value.length)

// Should show line numbers
const shouldShowLineNumbers = computed(() => {
  return props.showLineNumbers ?? LINE_NUMBER_DEFAULT
})

// Should auto-collapse
const shouldAutoCollapse = computed(() => {
  const threshold = props.collapseThreshold ?? COLLAPSE_THRESHOLD
  return lineCount.value > threshold && !props.isStreaming
})

// Initialize collapse state
watch([lineCount, () => props.isStreaming], () => {
  if (shouldAutoCollapse.value && !props.isStreaming) {
    isCollapsed.value = true
  }
}, { immediate: true })

// Visible lines (when collapsed)
const visibleLines = computed(() => {
  if (!isCollapsed.value) return codeLines.value
  const maxLines = props.collapsedLines ?? COLLAPSED_LINES
  return codeLines.value.slice(0, maxLines)
})

// Hidden line count
const hiddenLineCount = computed(() => {
  if (!isCollapsed.value) return 0
  return lineCount.value - visibleLines.value.length
})

// Syntax highlighted HTML for each line
const highlightedLines = computed(() => {
  const content = visibleLines.value.join('\n')
  try {
    let highlighted: string
    if (language.value && hljs.getLanguage(language.value)) {
      highlighted = hljs.highlight(content, { language: language.value }).value
    } else {
      highlighted = hljs.highlightAuto(content).value
    }
    return highlighted.split('\n')
  } catch {
    return visibleLines.value.map(line => escapeHtml(line))
  }
})

// Full highlighted code (for non-line-number mode)
const highlightedCode = computed(() => {
  const content = isCollapsed.value ? visibleLines.value.join('\n') : props.block.content
  try {
    if (language.value && hljs.getLanguage(language.value)) {
      return hljs.highlight(content, { language: language.value }).value
    }
    return hljs.highlightAuto(content).value
  } catch {
    return escapeHtml(content)
  }
})

// Copy to clipboard with animation
async function copyCode() {
  try {
    await navigator.clipboard.writeText(props.block.content)
    copied.value = true
    setTimeout(() => { copied.value = false }, 2000)
  } catch (err) {
    console.error('Failed to copy:', err)
  }
}

// Escape HTML for safe display
function escapeHtml(text: string): string {
  const div = document.createElement('div')
  div.textContent = text
  return div.innerHTML
}

// Toggle collapse state
function toggleCollapse() {
  isCollapsed.value = !isCollapsed.value
}

// Check if code is executable (HTML preview) - legacy
const isExecutable = computed(() => {
  return ['html', 'htm', 'svg'].includes(language.value.toLowerCase())
})

const showPreview = ref(false)

// Open HTML editor popup
function openEditor() {
  showEditor.value = true
}

// Handle save from editor
function handleSave(newContent: string) {
  emit('update', newContent)
  showEditor.value = false
}

// Toggle view mode for HTML artifacts
function toggleViewMode() {
  if (viewMode.value === 'source') {
    viewMode.value = 'artifacts'
  } else {
    viewMode.value = 'source'
  }
}
</script>

<template>
  <div
    class="code-block"
    :class="{ collapsed: !expanded, 'html-artifact': isHtmlArtifact }"
    :data-syntax-theme="settingsStore.effectiveSyntaxTheme"
  >
    <!-- Use HTML Artifacts Card for HTML/SVG content -->
    <template v-if="isHtmlArtifact && viewMode === 'artifacts'">
      <HtmlArtifactsCard
        :html="block.content"
        :is-streaming="isStreaming"
        :language="language"
        @open-editor="openEditor"
        @save="handleSave"
        @toggle-code="toggleViewMode"
      />
    </template>

    <!-- Standard code block view -->
    <template v-else>
      <!-- Header -->
      <div class="code-header">
        <div class="code-info">
          <span class="language-badge">{{ language }}</span>
          <span v-if="block.filename" class="filename">{{ block.filename }}</span>
          <span class="line-count">{{ lineCount }} lines</span>
        </div>
        <div class="code-actions">
          <!-- HTML Artifacts toggle -->
          <button
            v-if="isHtmlArtifact"
            class="action-btn"
            :class="{ active: viewMode === 'artifacts' }"
            @click="toggleViewMode"
            title="Toggle Artifacts View"
          >
            <span class="material-symbols-outlined">web</span>
          </button>
          <!-- Legacy preview toggle -->
          <button
            v-if="isExecutable && viewMode === 'source'"
            class="action-btn"
            :class="{ active: showPreview }"
            @click="showPreview = !showPreview"
            title="Preview"
          >
            <span class="material-symbols-outlined">{{ showPreview ? 'code' : 'preview' }}</span>
          </button>
          <!-- Open full editor -->
          <button
            v-if="isHtmlArtifact"
            class="action-btn"
            @click="openEditor"
            title="Open Editor"
          >
            <span class="material-symbols-outlined">open_in_full</span>
          </button>
          <button
            class="action-btn"
            @click="expanded = !expanded"
            :title="expanded ? 'Collapse' : 'Expand'"
          >
            <span class="material-symbols-outlined">{{ expanded ? 'expand_less' : 'expand_more' }}</span>
          </button>
          <button
            class="action-btn copy-btn"
            :class="{ copied }"
            @click="copyCode"
            :title="copied ? 'Copied!' : 'Copy'"
          >
            <span class="material-symbols-outlined">{{ copied ? 'check' : 'content_copy' }}</span>
          </button>
        </div>
      </div>

      <!-- Code Content with Line Numbers -->
      <div v-show="expanded && !showPreview" class="code-content" :class="{ 'with-line-numbers': shouldShowLineNumbers }">
        <!-- With line numbers -->
        <template v-if="shouldShowLineNumbers">
          <div class="line-numbers">
            <span v-for="(_, idx) in highlightedLines" :key="idx" class="line-number">{{ idx + 1 }}</span>
          </div>
          <pre class="code-lines"><code><span v-for="(line, idx) in highlightedLines" :key="idx" class="code-line" v-html="line + '\n'"></span></code></pre>
        </template>
        <!-- Without line numbers -->
        <template v-else>
          <pre><code v-html="highlightedCode"></code></pre>
        </template>

        <!-- Collapse indicator -->
        <div v-if="isCollapsed && hiddenLineCount > 0" class="collapse-indicator" @click="toggleCollapse">
          <span class="material-symbols-outlined">unfold_more</span>
          <span>Show {{ hiddenLineCount }} more lines</span>
        </div>
      </div>

      <!-- Expand button when collapsed -->
      <div v-if="!isCollapsed && shouldAutoCollapse && expanded" class="collapse-toggle" @click="toggleCollapse">
        <span class="material-symbols-outlined">unfold_less</span>
        <span>Collapse code</span>
      </div>

      <!-- HTML Preview (legacy inline) -->
      <div v-if="expanded && showPreview && isExecutable" class="code-preview">
        <iframe
          :srcdoc="block.content"
          sandbox="allow-scripts"
          class="preview-frame"
        />
      </div>
    </template>

    <!-- HTML Editor Popup -->
    <HtmlArtifactsPopup
      v-if="isHtmlArtifact"
      :html="block.content"
      :visible="showEditor"
      @close="showEditor = false"
      @save="handleSave"
    />
  </div>
</template>

<style scoped>
.code-block {
  background: var(--bg-main);
  border: var(--border-base);
  margin: 0.75em 0;
  overflow: hidden;
  border-radius: 8px;
}

.code-block.html-artifact {
  border-color: var(--c-primary-dim, rgba(0, 242, 255, 0.2));
}

.code-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 12px;
  background: var(--bg-card);
  border-bottom: var(--border-base);
}

.code-info {
  display: flex;
  align-items: center;
  gap: 10px;
}

.language-badge {
  padding: 2px 8px;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  font-size: 0.7rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  border-radius: 3px;
}

.filename {
  font-size: 0.8rem;
  color: var(--c-text-main);
  font-family: 'Fira Code', monospace;
}

.line-count {
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.code-actions {
  display: flex;
  gap: 4px;
}

.action-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s ease;
  border-radius: 4px;
}

.action-btn:hover {
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.action-btn.active {
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.action-btn .material-symbols-outlined {
  font-size: 18px;
}

.code-content {
  overflow-x: auto;
  max-height: 500px;
}

.code-content.with-line-numbers {
  display: flex;
}

.line-numbers {
  display: flex;
  flex-direction: column;
  padding: 12px 0;
  padding-left: 12px;
  padding-right: 8px;
  background: var(--bg-card);
  border-right: 1px solid var(--c-border);
  user-select: none;
  text-align: right;
  min-width: 40px;
}

.line-number {
  font-family: 'Fira Code', 'Consolas', 'Monaco', monospace;
  font-size: 0.8rem;
  line-height: 1.5;
  color: var(--c-text-muted);
  opacity: 0.6;
}

.code-lines {
  flex: 1;
  margin: 0;
  padding: 12px 16px;
  overflow-x: auto;
}

.code-line {
  display: block;
}

.code-content pre {
  margin: 0;
  padding: 12px 16px;
  font-family: 'Fira Code', 'Consolas', 'Monaco', monospace;
  font-size: 0.85rem;
  line-height: 1.5;
  tab-size: 2;
}

.code-content code {
  font-family: inherit;
}

/* Collapse indicator */
.collapse-indicator {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 8px 16px;
  background: linear-gradient(to bottom, transparent, var(--bg-card));
  color: var(--c-primary);
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
  border-top: 1px dashed var(--c-border);
}

.collapse-indicator:hover {
  background: var(--c-primary-dim);
}

.collapse-indicator .material-symbols-outlined {
  font-size: 18px;
}

.collapse-toggle {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 6px 16px;
  background: var(--bg-card);
  color: var(--c-text-muted);
  font-size: 0.75rem;
  cursor: pointer;
  transition: all 0.2s ease;
  border-top: var(--border-base);
}

.collapse-toggle:hover {
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.collapse-toggle .material-symbols-outlined {
  font-size: 16px;
}

/* Copy button animation */
.copy-btn.copied {
  color: var(--c-success);
}

.copy-btn.copied .material-symbols-outlined {
  animation: copy-success 0.3s ease;
}

/* Collapsed state */
.code-block.collapsed .code-content {
  display: none;
}

/* Preview frame */
.code-preview {
  padding: 12px;
  background: #fff;
}

.preview-frame {
  width: 100%;
  min-height: 200px;
  border: 1px solid #ddd;
  background: #fff;
}

/* Copy success animation */
@keyframes copy-success {
  0% { transform: scale(1); }
  50% { transform: scale(1.2); }
  100% { transform: scale(1); }
}
</style>
