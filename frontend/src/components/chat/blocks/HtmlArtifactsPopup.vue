<script setup lang="ts">
/**
 * HTML Artifacts Popup Component
 * Full-screen editor with Monaco Editor and live preview
 */
import { ref, computed, watch, onMounted, onUnmounted, shallowRef } from 'vue'
import loader from '@monaco-editor/loader'

const props = defineProps<{
  html: string
  visible: boolean
}>()

const emit = defineEmits<{
  close: []
  save: [html: string]
}>()

type ViewMode = 'code' | 'preview' | 'split'

const viewMode = ref<ViewMode>('split')
const editedHtml = ref(props.html)
const iframeRef = ref<HTMLIFrameElement | null>(null)
const editorContainerRef = ref<HTMLDivElement | null>(null)
const copied = ref(false)

// Monaco editor instance
const monacoEditor = shallowRef<any>(null)
const monacoInstance = shallowRef<any>(null)

// Initialize Monaco Editor
async function initMonaco() {
  if (!editorContainerRef.value) return

  try {
    const monaco = await loader.init()
    monacoInstance.value = monaco

    // Define custom dark theme
    monaco.editor.defineTheme('paperagent-dark', {
      base: 'vs-dark',
      inherit: true,
      rules: [
        { token: 'comment', foreground: '5c6370', fontStyle: 'italic' },
        { token: 'keyword', foreground: 'c678dd' },
        { token: 'string', foreground: '98c379' },
        { token: 'number', foreground: 'd19a66' },
        { token: 'tag', foreground: 'e06c75' },
        { token: 'attribute.name', foreground: 'd19a66' },
        { token: 'attribute.value', foreground: '98c379' },
      ],
      colors: {
        'editor.background': '#0d0d1a',
        'editor.foreground': '#abb2bf',
        'editor.lineHighlightBackground': '#1a1a2e',
        'editorCursor.foreground': '#00f2ff',
        'editor.selectionBackground': '#264f78',
        'editorLineNumber.foreground': '#4a4a6a',
        'editorLineNumber.activeForeground': '#00f2ff',
      },
    })

    monacoEditor.value = monaco.editor.create(editorContainerRef.value, {
      value: editedHtml.value,
      language: 'html',
      theme: 'paperagent-dark',
      automaticLayout: true,
      minimap: { enabled: false },
      fontSize: 14,
      fontFamily: "'Fira Code', 'JetBrains Mono', 'Consolas', monospace",
      lineNumbers: 'on',
      wordWrap: 'on',
      scrollBeyondLastLine: false,
      renderWhitespace: 'selection',
      tabSize: 2,
      padding: { top: 16, bottom: 16 },
    })

    // Listen for content changes
    monacoEditor.value.onDidChangeModelContent(() => {
      editedHtml.value = monacoEditor.value.getValue()
    })
  } catch (err) {
    console.error('Failed to initialize Monaco:', err)
  }
}

// Dispose Monaco Editor
function disposeMonaco() {
  if (monacoEditor.value) {
    monacoEditor.value.dispose()
    monacoEditor.value = null
  }
}

// Watch for visibility changes
watch(() => props.visible, async (visible) => {
  if (visible) {
    editedHtml.value = props.html
    await new Promise(r => setTimeout(r, 100)) // Wait for DOM
    initMonaco()
  } else {
    disposeMonaco()
  }
})

// Watch for external html changes
watch(() => props.html, (newHtml) => {
  if (props.visible && monacoEditor.value) {
    const currentValue = monacoEditor.value.getValue()
    if (currentValue !== newHtml) {
      monacoEditor.value.setValue(newHtml)
    }
  }
  editedHtml.value = newHtml
})

// Generate safe HTML for preview
const safeHtml = computed(() => {
  const html = editedHtml.value
  if (!html.includes('<html') && !html.includes('<!DOCTYPE')) {
    return `<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <style>
    body {
      margin: 0;
      padding: 16px;
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
      background: #fff;
      color: #333;
    }
  </style>
</head>
<body>
${html}
</body>
</html>`
  }
  return html
})

// Close popup
function close() {
  emit('close')
}

// Save changes
function save() {
  emit('save', editedHtml.value)
  close()
}

// Copy HTML
async function copyHtml() {
  try {
    await navigator.clipboard.writeText(editedHtml.value)
    copied.value = true
    setTimeout(() => { copied.value = false }, 2000)
  } catch (err) {
    console.error('Failed to copy:', err)
  }
}

// Download HTML
function downloadHtml() {
  const blob = new Blob([editedHtml.value], { type: 'text/html' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = 'artifact.html'
  a.click()
  URL.revokeObjectURL(url)
}

// Screenshot state
const isCapturing = ref(false)

// Take screenshot of preview using unified canvas export service
async function takeScreenshot() {
  if (!iframeRef.value || isCapturing.value) return

  isCapturing.value = true
  try {
    const { canvasExport } = await import('@/utils/canvas-export')

    const result = await canvasExport.capture({
      target: { type: 'iframe', iframe: iframeRef.value },
      pixelRatio: 2,
      backgroundColor: '#ffffff',
      format: 'dataURL'
    })

    if (result.success && result.data) {
      // Download the image
      const link = document.createElement('a')
      link.download = 'screenshot.png'
      link.href = result.data as string
      link.click()

      // Show warnings if any
      if (result.warnings?.length) {
        console.warn('Screenshot warnings:', result.warnings)
      }
    } else {
      console.error('Screenshot failed:', result.error)
      alert(`Screenshot failed: ${result.error?.message || 'Unknown error'}`)
    }
  } catch (err) {
    console.error('Screenshot failed:', err)
    alert('Screenshot failed. Please try again.')
  } finally {
    isCapturing.value = false
  }
}

// Copy screenshot to clipboard
async function copyScreenshot() {
  if (!iframeRef.value || isCapturing.value) return

  isCapturing.value = true
  try {
    const { canvasExport } = await import('@/utils/canvas-export')

    const success = await canvasExport.captureToClipboard(
      { type: 'iframe', iframe: iframeRef.value },
      { pixelRatio: 2, backgroundColor: '#ffffff' }
    )

    if (success) {
      copied.value = true
      setTimeout(() => { copied.value = false }, 2000)
    } else {
      alert('Failed to copy screenshot to clipboard')
    }
  } catch (err) {
    console.error('Copy screenshot failed:', err)
    alert('Failed to copy screenshot to clipboard')
  } finally {
    isCapturing.value = false
  }
}

// Format code
function formatCode() {
  if (monacoEditor.value) {
    monacoEditor.value.getAction('editor.action.formatDocument')?.run()
  }
}

// Handle keyboard shortcuts
function handleKeyDown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    close()
  } else if ((e.ctrlKey || e.metaKey) && e.key === 's') {
    e.preventDefault()
    save()
  }
}

onMounted(() => {
  document.addEventListener('keydown', handleKeyDown)
  if (props.visible) {
    initMonaco()
  }
})

onUnmounted(() => {
  document.removeEventListener('keydown', handleKeyDown)
  disposeMonaco()
})
</script>

<template>
  <Teleport to="body">
    <div v-if="visible" class="html-artifacts-popup">
      <!-- Backdrop -->
      <div class="backdrop" @click="close" />

      <!-- Popup Content -->
      <div class="popup-content">
        <!-- Header -->
        <div class="popup-header">
          <div class="header-left">
            <span class="material-symbols-outlined icon">code</span>
            <span class="title">HTML Editor</span>
          </div>

          <!-- View Mode Toggle -->
          <div class="view-toggle">
            <button
              class="toggle-btn"
              :class="{ active: viewMode === 'code' }"
              @click="viewMode = 'code'"
              title="Code Only"
            >
              <span class="material-symbols-outlined">code</span>
            </button>
            <button
              class="toggle-btn"
              :class="{ active: viewMode === 'split' }"
              @click="viewMode = 'split'"
              title="Split View"
            >
              <span class="material-symbols-outlined">vertical_split</span>
            </button>
            <button
              class="toggle-btn"
              :class="{ active: viewMode === 'preview' }"
              @click="viewMode = 'preview'"
              title="Preview Only"
            >
              <span class="material-symbols-outlined">preview</span>
            </button>
          </div>

          <!-- Actions -->
          <div class="header-actions">
            <button class="action-btn" title="Format Code" @click="formatCode">
              <span class="material-symbols-outlined">format_align_left</span>
            </button>
            <button class="action-btn" :title="copied ? 'Copied!' : 'Copy'" @click="copyHtml">
              <span class="material-symbols-outlined">{{ copied ? 'check' : 'content_copy' }}</span>
            </button>
            <button class="action-btn" title="Download" @click="downloadHtml">
              <span class="material-symbols-outlined">download</span>
            </button>
            <button class="action-btn" :title="isCapturing ? 'Capturing...' : 'Screenshot'" @click="takeScreenshot" :disabled="isCapturing">
              <span class="material-symbols-outlined">{{ isCapturing ? 'hourglass_empty' : 'photo_camera' }}</span>
            </button>
            <button class="action-btn" title="Copy Screenshot" @click="copyScreenshot" :disabled="isCapturing">
              <span class="material-symbols-outlined">content_copy</span>
            </button>
            <button class="action-btn save" title="Save (Ctrl+S)" @click="save">
              <span class="material-symbols-outlined">save</span>
              Save
            </button>
            <button class="close-btn" title="Close (Esc)" @click="close">
              <span class="material-symbols-outlined">close</span>
            </button>
          </div>
        </div>

        <!-- Editor Area -->
        <div class="editor-area" :class="viewMode">
          <!-- Code Editor -->
          <div v-show="viewMode !== 'preview'" class="code-panel">
            <div ref="editorContainerRef" class="monaco-container" />
          </div>

          <!-- Preview Panel -->
          <div v-show="viewMode !== 'code'" class="preview-panel">
            <div class="preview-header">
              <span class="material-symbols-outlined">preview</span>
              <span>Live Preview</span>
            </div>
            <iframe
              ref="iframeRef"
              :srcdoc="safeHtml"
              sandbox="allow-scripts allow-same-origin"
              class="preview-iframe"
            />
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.html-artifacts-popup {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 9999;
  display: flex;
  align-items: center;
  justify-content: center;
}

.backdrop {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.8);
}

.popup-content {
  position: relative;
  width: 95vw;
  height: 90vh;
  max-width: 1600px;
  background: var(--bg-main, #0a0a1a);
  border: 1px solid var(--c-border, #2a2a4a);
  border-radius: 12px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.5);
}

/* Header */
.popup-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px;
  background: var(--bg-panel, #0d0d1a);
  border-bottom: 1px solid var(--c-border, #2a2a4a);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 10px;
}

.icon {
  font-size: 22px;
  color: var(--c-primary, #00f2ff);
}

.title {
  font-size: 1rem;
  font-weight: 600;
  color: var(--c-text-main, #e0e0e0);
}

/* View Toggle */
.view-toggle {
  display: flex;
  gap: 2px;
  background: rgba(0, 0, 0, 0.3);
  padding: 3px;
  border-radius: 6px;
}

.toggle-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 28px;
  background: transparent;
  border: none;
  color: var(--c-text-muted, #888);
  cursor: pointer;
  border-radius: 4px;
  transition: all 0.2s ease;
}

.toggle-btn:hover {
  color: var(--c-text-main, #e0e0e0);
}

.toggle-btn.active {
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.15));
  color: var(--c-primary, #00f2ff);
}

.toggle-btn .material-symbols-outlined {
  font-size: 18px;
}

/* Header Actions */
.header-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}

.action-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 10px;
  background: transparent;
  border: 1px solid var(--c-border, #2a2a4a);
  color: var(--c-text-muted, #888);
  cursor: pointer;
  border-radius: 6px;
  font-size: 0.8rem;
  transition: all 0.2s ease;
}

.action-btn:hover {
  background: rgba(255, 255, 255, 0.05);
  color: var(--c-text-main, #e0e0e0);
  border-color: var(--c-text-muted, #888);
}

.action-btn.save {
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.15));
  border-color: var(--c-primary, #00f2ff);
  color: var(--c-primary, #00f2ff);
}

.action-btn.save:hover {
  background: var(--c-primary, #00f2ff);
  color: var(--bg-main, #0a0a1a);
}

.action-btn .material-symbols-outlined {
  font-size: 18px;
}

.close-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  background: transparent;
  border: none;
  color: var(--c-text-muted, #888);
  cursor: pointer;
  border-radius: 6px;
  margin-left: 8px;
  transition: all 0.2s ease;
}

.close-btn:hover {
  background: rgba(255, 62, 62, 0.2);
  color: var(--c-alert, #ff3e3e);
}

.close-btn .material-symbols-outlined {
  font-size: 20px;
}

/* Editor Area */
.editor-area {
  flex: 1;
  display: flex;
  overflow: hidden;
}

.editor-area.code .code-panel {
  flex: 1;
}

.editor-area.preview .preview-panel {
  flex: 1;
}

.editor-area.split .code-panel,
.editor-area.split .preview-panel {
  flex: 1;
}

/* Code Panel */
.code-panel {
  display: flex;
  flex-direction: column;
  border-right: 1px solid var(--c-border, #2a2a4a);
  min-width: 0;
}

.monaco-container {
  flex: 1;
  min-height: 0;
}

/* Preview Panel */
.preview-panel {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.preview-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 14px;
  background: rgba(0, 0, 0, 0.2);
  border-bottom: 1px solid var(--c-border, #2a2a4a);
  font-size: 0.8rem;
  color: var(--c-text-muted, #888);
}

.preview-header .material-symbols-outlined {
  font-size: 16px;
}

.preview-iframe {
  flex: 1;
  width: 100%;
  border: none;
  background: #fff;
}
</style>
