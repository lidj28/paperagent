<script setup lang="ts">
/**
 * Enhanced Markdown Renderer (v2)
 *
 * Features:
 * - marked v12 compatible API
 * - KaTeX math with code block protection
 * - Mermaid diagrams
 * - Syntax highlighting (highlight.js)
 * - GFM alerts
 * - Streaming support with cursor
 * - Code copy functionality
 * - Citation references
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

const containerRef = ref<HTMLElement | null>(null)

// ==================== Marked Configuration ====================

// Configure marked with custom renderer
marked.setOptions({
  breaks: true,
  gfm: true,
})

// Custom renderer for marked v12 (uses string-based callback API)
const renderer = new marked.Renderer()

// Code blocks - marked v12 uses (code, infostring, escaped) signature
renderer.code = function (code: string, infostring?: string): string {
  const language = infostring || 'plaintext'

  // Handle Mermaid diagrams
  if (language === 'mermaid') {
    const id = `mermaid-${Math.random().toString(36).slice(2, 11)}`
    return `<div class="mermaid-wrapper">
      <div class="mermaid-diagram" id="${id}" data-mermaid="${escapeAttr(code)}">${escapeHtml(code)}</div>
    </div>`
  }

  // Highlight code
  let highlighted: string
  try {
    if (infostring && hljs.getLanguage(infostring)) {
      highlighted = hljs.highlight(code, { language: infostring, ignoreIllegals: true }).value
    } else {
      highlighted = hljs.highlightAuto(code).value
    }
  } catch {
    highlighted = escapeHtml(code)
  }

  const escapedCode = escapeAttr(code)

  return `<div class="code-block-wrapper">
    <div class="code-header">
      <span class="lang-badge">${escapeHtml(language)}</span>
      <button class="copy-btn" data-code="${escapedCode}" title="复制代码">
        <span class="material-symbols-outlined">content_copy</span>
      </button>
    </div>
    <pre><code class="hljs language-${language}">${highlighted}</code></pre>
  </div>`
}

// Inline code
renderer.codespan = function (text: string): string {
  return `<code class="inline-code">${escapeHtml(text)}</code>`
}

// Links - open in new tab
renderer.link = function (href: string, title: string | null | undefined, text: string): string {
  const titleAttr = title ? ` title="${escapeAttr(title)}"` : ''
  return `<a href="${escapeAttr(href)}"${titleAttr} target="_blank" rel="noopener noreferrer">${text}</a>`
}

// Blockquote with GFM alert support
renderer.blockquote = function (quote: string): string {
  // Check for GFM alert syntax
  const alertMatch = quote.match(/^\s*<p>\s*\[!(NOTE|TIP|WARNING|IMPORTANT|CAUTION)\]\s*(?:<br\s*\/?>)?/i)
    || quote.match(/^\s*<p>\s*\[!(NOTE|TIP|WARNING|IMPORTANT|CAUTION)\]\s*<\/p>/i)

  if (alertMatch) {
    const type = alertMatch[1].toLowerCase()
    const content = quote.replace(alertMatch[0], '<p>').trim()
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

// Images with lazy loading
renderer.image = function (href: string, title: string | null, text: string): string {
  const titleAttr = title ? ` title="${escapeAttr(title)}"` : ''
  return `<img src="${escapeAttr(href)}" alt="${escapeAttr(text)}"${titleAttr} loading="lazy" />`
}

// Tables with wrapper for overflow
renderer.table = function (header: string, body: string): string {
  return `<div class="table-wrapper">
    <table>
      <thead>${header}</thead>
      <tbody>${body}</tbody>
    </table>
  </div>`
}

marked.use({ renderer })

// ==================== Math Processing ====================

// Extract code blocks to protect them from math processing
function protectCodeBlocks(text: string): { text: string; blocks: string[] } {
  const blocks: string[] = []
  const placeholder = '\u0000CODE_BLOCK_'

  // Protect fenced code blocks
  text = text.replace(/```[\s\S]*?```/g, (match) => {
    blocks.push(match)
    return `${placeholder}${blocks.length - 1}\u0000`
  })

  // Protect inline code
  text = text.replace(/`[^`\n]+`/g, (match) => {
    blocks.push(match)
    return `${placeholder}${blocks.length - 1}\u0000`
  })

  return { text, blocks }
}

// Restore protected code blocks
function restoreCodeBlocks(text: string, blocks: string[]): string {
  const placeholder = '\u0000CODE_BLOCK_'
  return text.replace(new RegExp(`${placeholder}(\\d+)\u0000`, 'g'), (_, index) => {
    return blocks[parseInt(index, 10)] || ''
  })
}

// Process math expressions (KaTeX)
function processMath(text: string): string {
  // Protect code blocks first
  const { text: safeText, blocks } = protectCodeBlocks(text)

  let processed = safeText

  // Block math: $$...$$ (multiline supported)
  processed = processed.replace(/\$\$([\s\S]+?)\$\$/g, (_, math) => {
    try {
      return `<div class="math-block">${katex.renderToString(math.trim(), {
        displayMode: true,
        throwOnError: false,
        output: 'html'
      })}</div>`
    } catch {
      return `<div class="math-error">Math error: ${escapeHtml(math)}</div>`
    }
  })

  // Also support \[...\] for display math
  processed = processed.replace(/\\\[([\s\S]+?)\\\]/g, (_, math) => {
    try {
      return `<div class="math-block">${katex.renderToString(math.trim(), {
        displayMode: true,
        throwOnError: false,
        output: 'html'
      })}</div>`
    } catch {
      return `<div class="math-error">Math error: ${escapeHtml(math)}</div>`
    }
  })

  // Inline math: $...$ (single line, no spaces at boundaries)
  // Be careful not to match currency like $5
  processed = processed.replace(/\$([^\s$][^$\n]*?[^\s$])\$/g, (_, math) => {
    try {
      return `<span class="math-inline">${katex.renderToString(math.trim(), {
        displayMode: false,
        throwOnError: false,
        output: 'html'
      })}</span>`
    } catch {
      return `<span class="math-error">${escapeHtml(math)}</span>`
    }
  })

  // Also support \(...\) for inline math
  processed = processed.replace(/\\\((.+?)\\\)/g, (_, math) => {
    try {
      return `<span class="math-inline">${katex.renderToString(math.trim(), {
        displayMode: false,
        throwOnError: false,
        output: 'html'
      })}</span>`
    } catch {
      return `<span class="math-error">${escapeHtml(math)}</span>`
    }
  })

  // Restore code blocks
  return restoreCodeBlocks(processed, blocks)
}

// Process citation references [1], [2], etc.
function processCitations(text: string): string {
  return text.replace(/\[(\d+)\]/g, (_, num) => {
    return `<span class="citation-ref" data-citation="${num}" title="来源 ${num}">[${num}]</span>`
  })
}

// ==================== Rendering ====================

const renderedContent = computed(() => {
  if (!props.content) return ''

  try {
    // 1. Process math first (with code block protection)
    let processed = processMath(props.content)

    // 2. Process citations
    processed = processCitations(processed)

    // 3. Render markdown
    return marked.parse(processed) as string
  } catch (e) {
    console.error('Markdown render error:', e)
    return escapeHtml(props.content)
  }
})

// ==================== Mermaid ====================

async function initMermaid() {
  if (!containerRef.value) return

  const mermaidElements = containerRef.value.querySelectorAll('.mermaid-diagram:not(.rendered)')
  if (mermaidElements.length === 0) return

  try {
    const mermaid = await import('mermaid')
    mermaid.default.initialize({
      startOnLoad: false,
      theme: 'dark',
      securityLevel: 'loose',
      fontFamily: 'inherit',
    })

    for (const el of mermaidElements) {
      const code = el.getAttribute('data-mermaid')
      if (!code) continue

      try {
        const id = el.id || `mermaid-${Math.random().toString(36).slice(2)}`
        const { svg } = await mermaid.default.render(`${id}-svg`, code)
        el.innerHTML = svg
        el.classList.add('rendered')
      } catch (e) {
        el.innerHTML = `<div class="mermaid-error">Diagram error: ${escapeHtml(String(e))}</div>`
        el.classList.add('rendered')
      }
    }
  } catch (e) {
    console.warn('Mermaid not available:', e)
  }
}

watch(
  () => renderedContent.value,
  async () => {
    await nextTick()
    initMermaid()
  }
)

onMounted(() => {
  nextTick(initMermaid)
})

// ==================== Helpers ====================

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

// ==================== Event Handlers ====================

function handleClick(e: MouseEvent) {
  const target = e.target as HTMLElement

  // Copy button click
  const copyBtn = target.closest('.copy-btn') as HTMLElement
  if (copyBtn) {
    e.preventDefault()
    const code = copyBtn.dataset.code
    if (code) {
      // Decode the escaped code
      const decoded = code
        .replace(/&lt;/g, '<')
        .replace(/&gt;/g, '>')
        .replace(/&quot;/g, '"')
        .replace(/&#39;/g, "'")
        .replace(/&amp;/g, '&')

      navigator.clipboard.writeText(decoded).then(() => {
        const icon = copyBtn.querySelector('.material-symbols-outlined')
        if (icon) {
          const original = icon.textContent
          icon.textContent = 'check'
          setTimeout(() => {
            icon.textContent = original || 'content_copy'
          }, 2000)
        }
      })
    }
    return
  }

  // Citation click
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
  line-height: 1.7;
  word-wrap: break-word;
  font-size: 0.95rem;
  color: var(--c-text-main);
}

/* Paragraphs */
.markdown-renderer :deep(p) {
  margin: 0 0 0.8em 0;
}

.markdown-renderer :deep(p:last-child) {
  margin-bottom: 0;
}

/* Headings */
.markdown-renderer :deep(h1),
.markdown-renderer :deep(h2),
.markdown-renderer :deep(h3),
.markdown-renderer :deep(h4),
.markdown-renderer :deep(h5),
.markdown-renderer :deep(h6) {
  margin: 1.2em 0 0.6em 0;
  font-weight: 600;
  line-height: 1.3;
  color: var(--c-text-main);
}

.markdown-renderer :deep(h1) { font-size: 1.5em; }
.markdown-renderer :deep(h2) { font-size: 1.35em; }
.markdown-renderer :deep(h3) { font-size: 1.2em; }
.markdown-renderer :deep(h4) { font-size: 1.1em; }
.markdown-renderer :deep(h5) { font-size: 1em; }
.markdown-renderer :deep(h6) { font-size: 0.95em; color: var(--c-text-muted); }

/* Lists */
.markdown-renderer :deep(ul),
.markdown-renderer :deep(ol) {
  margin: 0.6em 0;
  padding-left: 1.8em;
}

.markdown-renderer :deep(li) {
  margin: 0.3em 0;
}

.markdown-renderer :deep(li > p) {
  margin: 0.3em 0;
}

.markdown-renderer :deep(li > ul),
.markdown-renderer :deep(li > ol) {
  margin: 0.3em 0;
}

/* Blockquote */
.markdown-renderer :deep(blockquote) {
  margin: 0.8em 0;
  padding: 0.6em 1em;
  border-left: 4px solid var(--c-primary);
  background: rgba(0, 242, 255, 0.05);
  color: var(--c-text-muted);
  border-radius: 0 4px 4px 0;
}

.markdown-renderer :deep(blockquote p:last-child) {
  margin-bottom: 0;
}

/* Links */
.markdown-renderer :deep(a) {
  color: var(--c-primary);
  text-decoration: none;
  transition: all 0.2s;
}

.markdown-renderer :deep(a:hover) {
  text-decoration: underline;
  opacity: 0.85;
}

/* Inline code */
.markdown-renderer :deep(.inline-code) {
  background: rgba(0, 242, 255, 0.1);
  color: var(--c-primary);
  padding: 0.2em 0.45em;
  border-radius: 4px;
  font-family: 'Fira Code', 'JetBrains Mono', 'Consolas', monospace;
  font-size: 0.88em;
}

/* Code block wrapper */
.markdown-renderer :deep(.code-block-wrapper) {
  margin: 1em 0;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  overflow: hidden;
}

.markdown-renderer :deep(.code-header) {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 12px;
  background: rgba(0, 0, 0, 0.3);
  border-bottom: 1px solid var(--c-border);
}

.markdown-renderer :deep(.lang-badge) {
  font-size: 0.72rem;
  font-weight: 600;
  text-transform: uppercase;
  color: var(--c-primary);
  letter-spacing: 0.05em;
  opacity: 0.9;
}

.markdown-renderer :deep(.copy-btn) {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 6px;
  transition: all 0.2s ease;
}

.markdown-renderer :deep(.copy-btn:hover) {
  color: var(--c-primary);
  background: rgba(0, 242, 255, 0.15);
}

.markdown-renderer :deep(.copy-btn .material-symbols-outlined) {
  font-size: 18px;
}

.markdown-renderer :deep(pre) {
  margin: 0;
  padding: 14px 16px;
  overflow-x: auto;
  background: transparent;
}

.markdown-renderer :deep(pre code) {
  font-family: 'Fira Code', 'JetBrains Mono', 'Consolas', monospace;
  font-size: 0.85rem;
  line-height: 1.6;
  background: transparent;
}

/* Table wrapper */
.markdown-renderer :deep(.table-wrapper) {
  margin: 1em 0;
  overflow-x: auto;
  border: 1px solid var(--c-border);
  border-radius: 8px;
}

.markdown-renderer :deep(table) {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.9em;
}

.markdown-renderer :deep(th),
.markdown-renderer :deep(td) {
  padding: 10px 14px;
  border: 1px solid var(--c-border);
}

.markdown-renderer :deep(th) {
  background: rgba(0, 0, 0, 0.2);
  font-weight: 600;
  text-align: left;
}

.markdown-renderer :deep(tr:nth-child(even)) {
  background: rgba(0, 0, 0, 0.1);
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
  border-radius: 6px;
  margin: 0.5em 0;
}

/* Strong & Em */
.markdown-renderer :deep(strong) {
  font-weight: 600;
  color: var(--c-text-main);
}

.markdown-renderer :deep(em) {
  font-style: italic;
}

/* Math blocks */
.markdown-renderer :deep(.math-block) {
  margin: 1em 0;
  padding: 1em;
  background: rgba(0, 0, 0, 0.2);
  border-radius: 8px;
  overflow-x: auto;
  text-align: center;
}

.markdown-renderer :deep(.math-inline) {
  padding: 0 0.15em;
}

.markdown-renderer :deep(.math-error) {
  color: #ff6b6b;
  font-family: monospace;
  font-size: 0.85em;
  background: rgba(255, 107, 107, 0.1);
  padding: 0.2em 0.4em;
  border-radius: 4px;
}

/* Mermaid diagrams */
.markdown-renderer :deep(.mermaid-wrapper) {
  margin: 1em 0;
  padding: 1em;
  background: rgba(0, 0, 0, 0.2);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  overflow-x: auto;
}

.markdown-renderer :deep(.mermaid-diagram) {
  display: flex;
  justify-content: center;
  align-items: center;
  min-height: 50px;
}

.markdown-renderer :deep(.mermaid-diagram:not(.rendered)) {
  font-family: monospace;
  font-size: 0.8em;
  color: var(--c-text-muted);
  white-space: pre-wrap;
}

.markdown-renderer :deep(.mermaid-error) {
  color: #ff6b6b;
  font-family: monospace;
  font-size: 0.85em;
  padding: 1em;
}

/* GFM Alerts */
.markdown-renderer :deep(.gfm-alert) {
  margin: 1em 0;
  padding: 14px 18px;
  border-left: 4px solid;
  border-radius: 0 8px 8px 0;
  background: rgba(0, 0, 0, 0.15);
}

.markdown-renderer :deep(.gfm-alert-note) { border-left-color: #3498db; }
.markdown-renderer :deep(.gfm-alert-tip) { border-left-color: #27ae60; }
.markdown-renderer :deep(.gfm-alert-warning) { border-left-color: #f39c12; }
.markdown-renderer :deep(.gfm-alert-important) { border-left-color: #9b59b6; }
.markdown-renderer :deep(.gfm-alert-caution) { border-left-color: #e74c3c; }

.markdown-renderer :deep(.gfm-alert-title) {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  margin-bottom: 8px;
  font-size: 0.92rem;
}

.markdown-renderer :deep(.gfm-alert-note .gfm-alert-title) { color: #3498db; }
.markdown-renderer :deep(.gfm-alert-tip .gfm-alert-title) { color: #27ae60; }
.markdown-renderer :deep(.gfm-alert-warning .gfm-alert-title) { color: #f39c12; }
.markdown-renderer :deep(.gfm-alert-important .gfm-alert-title) { color: #9b59b6; }
.markdown-renderer :deep(.gfm-alert-caution .gfm-alert-title) { color: #e74c3c; }

.markdown-renderer :deep(.gfm-alert-title .material-symbols-outlined) {
  font-size: 20px;
}

.markdown-renderer :deep(.gfm-alert-content) {
  font-size: 0.92rem;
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
  font-size: 0.75em;
  cursor: pointer;
  transition: all 0.2s ease;
  vertical-align: super;
  line-height: 1;
  padding: 0 2px;
}

.markdown-renderer :deep(.citation-ref:hover) {
  text-decoration: underline;
  opacity: 0.8;
}

/* Syntax highlighting - One Dark Pro inspired */
.markdown-renderer :deep(.hljs) {
  color: #abb2bf;
  background: transparent;
}
.markdown-renderer :deep(.hljs-keyword) { color: #c678dd; }
.markdown-renderer :deep(.hljs-string) { color: #98c379; }
.markdown-renderer :deep(.hljs-number) { color: #d19a66; }
.markdown-renderer :deep(.hljs-comment) { color: #5c6370; font-style: italic; }
.markdown-renderer :deep(.hljs-function) { color: #61afef; }
.markdown-renderer :deep(.hljs-title) { color: #61afef; }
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
.markdown-renderer :deep(.hljs-params) { color: #abb2bf; }
.markdown-renderer :deep(.hljs-selector-tag) { color: #e06c75; }
.markdown-renderer :deep(.hljs-selector-class) { color: #d19a66; }
.markdown-renderer :deep(.hljs-selector-id) { color: #61afef; }
.markdown-renderer :deep(.hljs-property) { color: #e06c75; }
.markdown-renderer :deep(.hljs-regexp) { color: #98c379; }
.markdown-renderer :deep(.hljs-link) { color: #98c379; text-decoration: underline; }

/* Streaming cursor */
.markdown-renderer.streaming::after {
  content: '▊';
  color: var(--c-primary);
  animation: blink 1s step-end infinite;
  margin-left: 2px;
}

@keyframes blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0; }
}

/* KaTeX styles */
.markdown-renderer :deep(.katex) {
  font-size: 1.1em;
}

.markdown-renderer :deep(.katex-display) {
  margin: 0;
  overflow-x: auto;
  overflow-y: hidden;
}
</style>
