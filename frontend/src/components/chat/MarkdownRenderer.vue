<script setup lang="ts">
/**
 * Enhanced Markdown Renderer
 * With KaTeX math, Mermaid diagrams, syntax highlighting, and streaming support
 */
import { computed, ref, watch, onMounted, nextTick } from 'vue'
import { marked } from 'marked'
import hljs from 'highlight.js'
import katex from 'katex'

const props = defineProps<{
  content: string
  isStreaming?: boolean
}>()

const emit = defineEmits<{
  citationClick: [index: number]
}>()

// Reference to the rendered content container
const containerRef = ref<HTMLElement | null>(null)

// Configure marked
const renderer = new marked.Renderer()

// Custom code block renderer with syntax highlighting and Mermaid
renderer.code = (code: string, language: string | undefined) => {
  const lang = language || 'plaintext'

  // Handle Mermaid diagrams
  if (lang === 'mermaid') {
    const id = `mermaid-${Math.random().toString(36).slice(2, 11)}`
    return `<div class="mermaid-wrapper">
      <div class="mermaid-diagram" id="${id}" data-mermaid="${escapeAttr(code)}">${escapeHtml(code)}</div>
    </div>`
  }

  let highlighted: string

  try {
    if (lang && hljs.getLanguage(lang)) {
      highlighted = hljs.highlight(code, { language: lang }).value
    } else {
      highlighted = hljs.highlightAuto(code).value
    }
  } catch {
    highlighted = escapeHtml(code)
  }

  return `<div class="code-block-wrapper">
    <div class="code-header">
      <span class="lang-badge">${lang}</span>
      <button class="copy-btn" data-code="${escapeAttr(code)}">
        <span class="material-symbols-outlined">content_copy</span>
      </button>
    </div>
    <pre><code class="hljs language-${lang}">${highlighted}</code></pre>
  </div>`
}

// Custom inline code
renderer.codespan = (code: string) => {
  return `<code class="inline-code">${escapeHtml(code)}</code>`
}

// Custom link renderer (open in new tab)
renderer.link = (href: string, title: string | null, text: string) => {
  const titleAttr = title ? ` title="${escapeAttr(title)}"` : ''
  return `<a href="${escapeAttr(href)}"${titleAttr} target="_blank" rel="noopener noreferrer">${text}</a>`
}

// Custom blockquote for GFM alerts
renderer.blockquote = (quote: string) => {
  // Check for GFM alert syntax: [!NOTE], [!TIP], [!WARNING], [!IMPORTANT], [!CAUTION]
  const alertMatch = quote.match(/^\s*<p>\s*\[!(NOTE|TIP|WARNING|IMPORTANT|CAUTION)\]\s*<\/p>/i)
  if (alertMatch) {
    const type = alertMatch[1].toLowerCase()
    const content = quote.replace(alertMatch[0], '').trim()
    const icons: Record<string, string> = {
      note: 'info',
      tip: 'lightbulb',
      warning: 'warning',
      important: 'priority_high',
      caution: 'error',
    }
    const icon = icons[type] || 'info'
    return `<div class="gfm-alert gfm-alert-${type}">
      <div class="gfm-alert-title">
        <span class="material-symbols-outlined">${icon}</span>
        <span>${type.charAt(0).toUpperCase() + type.slice(1)}</span>
      </div>
      <div class="gfm-alert-content">${content}</div>
    </div>`
  }
  return `<blockquote>${quote}</blockquote>`
}

marked.setOptions({
  renderer,
  breaks: true,
  gfm: true,
})

// Process math expressions before markdown
function processMath(text: string): string {
  // Block math: $$...$$
  text = text.replace(/\$\$([\s\S]+?)\$\$/g, (_, math) => {
    try {
      return `<div class="math-block">${katex.renderToString(math.trim(), { displayMode: true })}</div>`
    } catch (e) {
      return `<div class="math-error">Math error: ${escapeHtml(math)}</div>`
    }
  })

  // Inline math: $...$
  text = text.replace(/\$([^\$\n]+?)\$/g, (_, math) => {
    try {
      return `<span class="math-inline">${katex.renderToString(math.trim(), { displayMode: false })}</span>`
    } catch (e) {
      return `<span class="math-error">${escapeHtml(math)}</span>`
    }
  })

  return text
}

// Process citation references [1], [2], etc.
function processCitations(text: string): string {
  return text.replace(/\[(\d+)\]/g, (match, num) => {
    return `<span class="citation-ref" data-citation="${num}" title="来源 ${num}">[${num}]</span>`
  })
}

// Render markdown with math support
const renderedContent = computed(() => {
  if (!props.content) return ''

  try {
    // Process math first
    let processed = processMath(props.content)
    // Process citations
    processed = processCitations(processed)
    // Then render markdown
    return marked.parse(processed) as string
  } catch (e) {
    console.error('Markdown render error:', e)
    return escapeHtml(props.content)
  }
})

// Initialize Mermaid diagrams after render
async function initMermaid() {
  if (!containerRef.value) return

  const mermaidElements = containerRef.value.querySelectorAll('.mermaid-diagram')
  if (mermaidElements.length === 0) return

  try {
    // Dynamically import mermaid
    const mermaid = await import('mermaid')
    mermaid.default.initialize({
      startOnLoad: false,
      theme: 'dark',
      securityLevel: 'loose',
    })

    for (const el of mermaidElements) {
      const code = el.getAttribute('data-mermaid')
      if (code && !el.classList.contains('rendered')) {
        try {
          const id = el.id || `mermaid-${Math.random().toString(36).slice(2)}`
          const { svg } = await mermaid.default.render(id + '-svg', code)
          el.innerHTML = svg
          el.classList.add('rendered')
        } catch (e) {
          el.innerHTML = `<div class="mermaid-error">Diagram error: ${escapeHtml(String(e))}</div>`
          el.classList.add('rendered')
        }
      }
    }
  } catch (e) {
    console.warn('Mermaid not available:', e)
  }
}

// Watch for content changes to re-render Mermaid
watch(
  () => renderedContent.value,
  async () => {
    await nextTick()
    initMermaid()
  }
)

onMounted(() => {
  initMermaid()
})

// Helper functions
function escapeHtml(text: string): string {
  const div = document.createElement('div')
  div.textContent = text
  return div.innerHTML
}

function escapeAttr(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
}

// Handle copy button clicks and citation clicks
function handleClick(e: MouseEvent) {
  const target = e.target as HTMLElement

  // Copy button
  const copyBtn = target.closest('.copy-btn') as HTMLElement
  if (copyBtn) {
    const code = copyBtn.dataset.code
    if (code) {
      navigator.clipboard.writeText(code).then(() => {
        const icon = copyBtn.querySelector('.material-symbols-outlined')
        if (icon) {
          icon.textContent = 'check'
          setTimeout(() => {
            icon.textContent = 'content_copy'
          }, 2000)
        }
      })
    }
    return
  }

  // Citation reference
  const citationRef = target.closest('.citation-ref') as HTMLElement
  if (citationRef) {
    const num = parseInt(citationRef.dataset.citation || '0', 10)
    if (num > 0) {
      emit('citationClick', num)
    }
  }
}
</script>

<template>
  <div
    ref="containerRef"
    class="markdown-renderer"
    :class="{ streaming: isStreaming }"
    @click="handleClick"
    v-html="renderedContent"
  />
</template>

<style scoped>
.markdown-renderer {
  line-height: 1.6;
  word-wrap: break-word;
  font-size: 0.95rem;
}

/* Paragraphs */
.markdown-renderer :deep(p) {
  margin: 0 0 0.75em 0;
}

.markdown-renderer :deep(p:last-child) {
  margin-bottom: 0;
}

/* Headings */
.markdown-renderer :deep(h1),
.markdown-renderer :deep(h2),
.markdown-renderer :deep(h3),
.markdown-renderer :deep(h4) {
  margin: 1em 0 0.5em 0;
  font-weight: 600;
  line-height: 1.3;
}

.markdown-renderer :deep(h1) { font-size: 1.5em; }
.markdown-renderer :deep(h2) { font-size: 1.3em; }
.markdown-renderer :deep(h3) { font-size: 1.15em; }
.markdown-renderer :deep(h4) { font-size: 1em; }

/* Lists */
.markdown-renderer :deep(ul),
.markdown-renderer :deep(ol) {
  margin: 0.5em 0;
  padding-left: 1.5em;
}

.markdown-renderer :deep(li) {
  margin: 0.25em 0;
}

.markdown-renderer :deep(li > ul),
.markdown-renderer :deep(li > ol) {
  margin: 0.25em 0;
}

/* Blockquote */
.markdown-renderer :deep(blockquote) {
  margin: 0.75em 0;
  padding: 0.5em 1em;
  border-left: 3px solid var(--c-primary);
  background: var(--bg-card);
  color: var(--c-text-muted);
}

.markdown-renderer :deep(blockquote p:last-child) {
  margin-bottom: 0;
}

/* Links */
.markdown-renderer :deep(a) {
  color: var(--c-primary);
  text-decoration: none;
}

.markdown-renderer :deep(a:hover) {
  text-decoration: underline;
}

/* Inline code */
.markdown-renderer :deep(.inline-code) {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  padding: 0.15em 0.4em;
  border-radius: 3px;
  font-family: 'Fira Code', 'Consolas', monospace;
  font-size: 0.9em;
}

/* Code block wrapper */
.markdown-renderer :deep(.code-block-wrapper) {
  margin: 0.75em 0;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  overflow: hidden;
}

.markdown-renderer :deep(.code-header) {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 6px 12px;
  background: var(--bg-card);
  border-bottom: 1px solid var(--c-border);
}

.markdown-renderer :deep(.lang-badge) {
  font-size: 0.7rem;
  font-weight: 600;
  text-transform: uppercase;
  color: var(--c-primary);
  letter-spacing: 0.05em;
}

.markdown-renderer :deep(.copy-btn) {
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
}

.markdown-renderer :deep(.copy-btn:hover) {
  color: var(--c-primary);
  background: var(--c-primary-dim);
}

.markdown-renderer :deep(.copy-btn .material-symbols-outlined) {
  font-size: 16px;
}

.markdown-renderer :deep(pre) {
  margin: 0;
  padding: 12px 16px;
  overflow-x: auto;
}

.markdown-renderer :deep(pre code) {
  font-family: 'Fira Code', 'Consolas', monospace;
  font-size: 0.85rem;
  line-height: 1.5;
}

/* Tables */
.markdown-renderer :deep(table) {
  width: 100%;
  border-collapse: collapse;
  margin: 0.75em 0;
  font-size: 0.9em;
}

.markdown-renderer :deep(th),
.markdown-renderer :deep(td) {
  padding: 8px 12px;
  border: 1px solid var(--c-border);
  text-align: left;
}

.markdown-renderer :deep(th) {
  background: var(--bg-card);
  font-weight: 600;
}

.markdown-renderer :deep(tr:nth-child(even)) {
  background: var(--bg-card);
}

/* Horizontal rule */
.markdown-renderer :deep(hr) {
  border: none;
  border-top: 1px solid var(--c-border);
  margin: 1.5em 0;
}

/* Images */
.markdown-renderer :deep(img) {
  max-width: 100%;
  height: auto;
  border-radius: 4px;
}

/* Math blocks */
.markdown-renderer :deep(.math-block) {
  margin: 1em 0;
  padding: 1em;
  background: var(--bg-card);
  border-radius: 4px;
  overflow-x: auto;
  text-align: center;
}

.markdown-renderer :deep(.math-inline) {
  padding: 0 0.2em;
}

.markdown-renderer :deep(.math-error) {
  color: #e74c3c;
  font-family: monospace;
  font-size: 0.85em;
}

/* Mermaid diagrams */
.markdown-renderer :deep(.mermaid-wrapper) {
  margin: 1em 0;
  padding: 1em;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  overflow-x: auto;
}

.markdown-renderer :deep(.mermaid-diagram) {
  display: flex;
  justify-content: center;
  align-items: center;
}

.markdown-renderer :deep(.mermaid-error) {
  color: #e74c3c;
  font-family: monospace;
  font-size: 0.85em;
  padding: 1em;
}

/* GFM Alerts */
.markdown-renderer :deep(.gfm-alert) {
  margin: 0.75em 0;
  padding: 12px 16px;
  border-left: 3px solid;
  background: var(--bg-card);
}

.markdown-renderer :deep(.gfm-alert-note) {
  border-left-color: #3498db;
}

.markdown-renderer :deep(.gfm-alert-tip) {
  border-left-color: #27ae60;
}

.markdown-renderer :deep(.gfm-alert-warning) {
  border-left-color: #f39c12;
}

.markdown-renderer :deep(.gfm-alert-important) {
  border-left-color: #9b59b6;
}

.markdown-renderer :deep(.gfm-alert-caution) {
  border-left-color: #e74c3c;
}

.markdown-renderer :deep(.gfm-alert-title) {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  margin-bottom: 6px;
  font-size: 0.9rem;
}

.markdown-renderer :deep(.gfm-alert-note .gfm-alert-title) {
  color: #3498db;
}

.markdown-renderer :deep(.gfm-alert-tip .gfm-alert-title) {
  color: #27ae60;
}

.markdown-renderer :deep(.gfm-alert-warning .gfm-alert-title) {
  color: #f39c12;
}

.markdown-renderer :deep(.gfm-alert-important .gfm-alert-title) {
  color: #9b59b6;
}

.markdown-renderer :deep(.gfm-alert-caution .gfm-alert-title) {
  color: #e74c3c;
}

.markdown-renderer :deep(.gfm-alert-title .material-symbols-outlined) {
  font-size: 18px;
}

.markdown-renderer :deep(.gfm-alert-content) {
  font-size: 0.9rem;
  line-height: 1.5;
}

.markdown-renderer :deep(.gfm-alert-content p:last-child) {
  margin-bottom: 0;
}

/* Citation references */
.markdown-renderer :deep(.citation-ref) {
  display: inline-block;
  color: var(--c-primary);
  font-weight: 600;
  font-size: 0.8em;
  cursor: pointer;
  transition: all 0.2s ease;
  vertical-align: super;
  line-height: 1;
}

.markdown-renderer :deep(.citation-ref:hover) {
  color: var(--c-primary);
  text-decoration: underline;
}

/* Syntax highlighting theme */
.markdown-renderer :deep(.hljs-keyword) { color: #c678dd; }
.markdown-renderer :deep(.hljs-string) { color: #98c379; }
.markdown-renderer :deep(.hljs-number) { color: #d19a66; }
.markdown-renderer :deep(.hljs-comment) { color: #5c6370; font-style: italic; }
.markdown-renderer :deep(.hljs-function) { color: #61afef; }
.markdown-renderer :deep(.hljs-class) { color: #e5c07b; }
.markdown-renderer :deep(.hljs-variable) { color: #e06c75; }
.markdown-renderer :deep(.hljs-attr) { color: #d19a66; }
.markdown-renderer :deep(.hljs-tag) { color: #e06c75; }
.markdown-renderer :deep(.hljs-name) { color: #e06c75; }
.markdown-renderer :deep(.hljs-attribute) { color: #d19a66; }
.markdown-renderer :deep(.hljs-built_in) { color: #e5c07b; }
.markdown-renderer :deep(.hljs-type) { color: #e5c07b; }
.markdown-renderer :deep(.hljs-literal) { color: #56b6c2; }
.markdown-renderer :deep(.hljs-meta) { color: #61afef; }

/* Streaming cursor */
.markdown-renderer.streaming::after {
  content: '▊';
  color: var(--c-primary);
  animation: blink 1s step-end infinite;
}

@keyframes blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0; }
}
</style>
