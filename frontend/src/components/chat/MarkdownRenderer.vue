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
import { computed, ref, watch, onMounted, onUnmounted, nextTick } from 'vue'
import { marked } from 'marked'
import hljs from '@/utils/hljs'
import katex from 'katex'
import { parseAnsi, hasAnsiCodes } from '@/utils/ansi'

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

// Code blocks - marked v12 callback signature
renderer.code = function (code: string, infostring?: string): string {
  const language = infostring || 'plaintext'
  const langLower = language.toLowerCase()

  // Handle tex/latex/math code blocks as KaTeX math (display mode)
  if (['tex', 'latex', 'math', 'katex'].includes(langLower)) {
    try {
      return `<div class="math-block">${katex.renderToString(code.trim(), {
        displayMode: true,
        throwOnError: false,
        output: 'html'
      })}</div>`
    } catch {
      return `<div class="math-error">Math error: ${escapeHtml(code)}</div>`
    }
  }

  // Handle 电子单词书卡片（```wordcard，逐行 `字段: 值`，流式友好）
  if (['wordcard', 'word-card', 'vocab', 'wordbook'].includes(langLower)) {
    return renderWordCard(code)
  }

  // Handle Mermaid diagrams
  if (['mermaid', 'mmd', 'mermaid-js'].includes(langLower)) {
    const id = `mermaid-${Math.random().toString(36).slice(2, 11)}`
    return `<div class="diagram-wrapper mermaid-wrapper" data-diagram-type="mermaid">
      <div class="diagram-header">
        <span class="diagram-badge">
          <span class="material-symbols-outlined">schema</span>
          Mermaid
        </span>
        <span class="diagram-zoom-hint">拖拽移动 | Ctrl+滚轮缩放 | 双击重置</span>
        <div class="diagram-actions">
          <button class="diagram-btn copy-diagram-btn" data-code="${escapeAttr(code)}" title="复制源码">
            <span class="material-symbols-outlined">content_copy</span>
          </button>
          <button class="diagram-btn download-diagram-btn" data-diagram-id="${id}" data-filename="mermaid-diagram" title="下载 SVG">
            <span class="material-symbols-outlined">download</span>
          </button>
          <button class="diagram-btn popup-diagram-btn" data-code="${escapeAttr(code)}" data-diagram-id="${id}" data-diagram-type="mermaid" title="放大查看">
            <span class="material-symbols-outlined">open_in_new</span>
          </button>
        </div>
      </div>
      <div class="mermaid-diagram diagram-content" id="${id}" data-mermaid="${escapeAttr(code)}">${escapeHtml(code)}</div>
    </div>`
  }

  // Handle PlantUML diagrams
  if (['plantuml', 'puml', 'uml'].includes(langLower)) {
    const id = `plantuml-${Math.random().toString(36).slice(2, 11)}`
    return `<div class="diagram-wrapper plantuml-wrapper" data-diagram-type="plantuml">
      <div class="diagram-header">
        <span class="diagram-badge">
          <span class="material-symbols-outlined">account_tree</span>
          PlantUML
        </span>
        <span class="diagram-zoom-hint">拖拽移动 | Ctrl+滚轮缩放 | 双击重置</span>
        <div class="diagram-actions">
          <button class="diagram-btn copy-diagram-btn" data-code="${escapeAttr(code)}" title="复制源码">
            <span class="material-symbols-outlined">content_copy</span>
          </button>
          <button class="diagram-btn download-diagram-btn" data-diagram-id="${id}" data-filename="plantuml-diagram" title="下载 SVG">
            <span class="material-symbols-outlined">download</span>
          </button>
          <button class="diagram-btn popup-diagram-btn" data-code="${escapeAttr(code)}" data-diagram-id="${id}" data-diagram-type="plantuml" title="放大查看">
            <span class="material-symbols-outlined">open_in_new</span>
          </button>
        </div>
      </div>
      <div class="plantuml-diagram diagram-content" id="${id}" data-plantuml="${escapeAttr(code)}">
        <div class="plantuml-loading">
          <span class="material-symbols-outlined spinning">sync</span>
          <span>Rendering PlantUML...</span>
        </div>
      </div>
    </div>`
  }

  // Handle JSON - render as collapsible tree view
  if (langLower === 'json') {
    try {
      const jsonData = JSON.parse(code)
      const id = `json-${Math.random().toString(36).slice(2, 11)}`
      return `<div class="json-tree-wrapper">
        <div class="json-tree-header">
          <span class="lang-badge">JSON</span>
          <button class="copy-btn" data-code="${escapeAttr(code)}" title="复制">
            <span class="material-symbols-outlined">content_copy</span>
          </button>
        </div>
        <div class="json-tree-content" id="${id}" data-json="${escapeAttr(code)}">
          ${renderJsonTree(jsonData, 0, 2)}
        </div>
      </div>`
    } catch {
      // If not valid JSON, fall through to regular code highlighting
    }
  }

  // Handle terminal/shell output with ANSI codes
  if (['terminal', 'console', 'ansi', 'shell-output'].includes(langLower) ||
      (['sh', 'bash', 'shell', 'zsh', 'powershell', 'cmd'].includes(langLower) && hasAnsiCodes(code))) {
    const parsedHtml = parseAnsi(code)
    return `<div class="terminal-block-wrapper">
      <div class="terminal-header">
        <span class="material-symbols-outlined terminal-icon">terminal</span>
        <span class="terminal-title">${escapeHtml(language)}</span>
        <button class="copy-btn" data-code="${escapeAttr(code)}" title="复制">
          <span class="material-symbols-outlined">content_copy</span>
        </button>
      </div>
      <pre class="terminal-content">${parsedHtml}</pre>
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

  // HTML/SVG artifacts: show preview by default with code toggle
  if (['html', 'htm', 'svg'].includes(langLower)) {
    const previewId = `html-preview-${Math.random().toString(36).slice(2, 11)}`
    // Prepare safe HTML for iframe srcdoc
    let safeHtml = code
    if (!code.includes('<html') && !code.includes('<!DOCTYPE')) {
      safeHtml = `<!DOCTYPE html><html><head><meta charset="UTF-8"><style>body{margin:0;padding:16px;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;background:#fff;color:#333;}</style></head><body>${code}</body></html>`
    }
    const escapedSafeHtml = escapeAttr(safeHtml)

    return `<div class="code-block-wrapper html-artifact-wrapper" data-preview-id="${previewId}">
      <div class="code-header">
        <span class="lang-badge">${escapeHtml(language)}</span>
        <div class="code-header-actions">
          <button class="tab-btn" data-tab="preview" data-target="${previewId}" title="Preview">
            <span class="material-symbols-outlined">visibility</span>
          </button>
          <button class="tab-btn active" data-tab="code" data-target="${previewId}" title="Code">
            <span class="material-symbols-outlined">code</span>
          </button>
          <button class="copy-btn" data-code="${escapedCode}" title="Copy">
            <span class="material-symbols-outlined">content_copy</span>
          </button>
          <button class="popup-btn" data-html="${escapedSafeHtml}" data-code="${escapedCode}" data-lang="${escapeAttr(language)}" title="Open in new window">
            <span class="material-symbols-outlined">open_in_new</span>
          </button>
        </div>
      </div>
      <div class="html-preview-pane" id="${previewId}-preview" style="display:none;">
        <iframe srcdoc="${escapedSafeHtml}" sandbox="allow-scripts" class="html-preview-iframe" title="HTML Preview"></iframe>
      </div>
      <div class="html-code-pane" id="${previewId}-code">
        <pre><code class="hljs language-${language}">${highlighted}</code></pre>
      </div>
    </div>`
  }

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

// ==================== Math Processing (Cherry Studio Style) ====================

const PLACEHOLDER_PREFIX = '__MATH_PROTECTED_'
const containsLatexRegex = /\\\(.*?\\\)|\\\[.*?\\\]/s

/**
 * Find balanced LaTeX bracket match with proper escape handling
 * Handles nested brackets and escaped characters
 */
function findLatexMatch(
  text: string,
  openDelim: string,
  closeDelim: string
): { start: number; end: number; pre: string; body: string; post: string } | null {
  // Check if character at position is escaped (odd number of preceding backslashes)
  const isEscaped = (i: number): boolean => {
    let count = 0
    while (--i >= 0 && text[i] === '\\') count++
    return (count & 1) === 1
  }

  const n = text.length

  // Find first valid opening delimiter
  for (let i = 0; i <= n - openDelim.length; i++) {
    if (!text.startsWith(openDelim, i) || isEscaped(i)) continue

    // Track nesting depth
    for (let j = i + openDelim.length, depth = 1; j <= n - closeDelim.length && depth > 0; j++) {
      // Calculate depth change
      let delta = 0
      if (text.startsWith(openDelim, j) && !isEscaped(j)) {
        delta = 1
      } else if (text.startsWith(closeDelim, j) && !isEscaped(j)) {
        delta = -1
      }

      if (delta !== 0) {
        depth += delta
        // Found matching pair
        if (depth === 0) {
          return {
            start: i,
            end: j + closeDelim.length,
            pre: text.slice(0, i),
            body: text.slice(i + openDelim.length, j),
            post: text.slice(j + closeDelim.length)
          }
        }
        j += (delta > 0 ? openDelim : closeDelim).length - 1
      }
    }
  }
  return null
}

/**
 * Process LaTeX-style brackets and convert to dollar syntax
 * \[...\] → $$...$$ (block/display math)
 * \(...\) → $...$ (inline math)
 *
 * Protects code blocks and links from conversion
 */
function processLatexBrackets(text: string): string {
  // Quick check: skip if no LaTeX patterns
  if (!containsLatexRegex.test(text)) {
    return text
  }

  const protectedBlocks: string[] = []

  // Protect fenced code blocks (```...```)
  let protected_text = text.replace(/```[\s\S]*?```/g, (match) => {
    protectedBlocks.push(match)
    return `${PLACEHOLDER_PREFIX}${protectedBlocks.length - 1}__`
  })

  // Protect inline code (`...`)
  protected_text = protected_text.replace(/`[^`\n]+`/g, (match) => {
    protectedBlocks.push(match)
    return `${PLACEHOLDER_PREFIX}${protectedBlocks.length - 1}__`
  })

  // Protect markdown links [text](url) that may contain brackets
  protected_text = protected_text.replace(/\[([^\]]*)\]\(([^)]*)\)/g, (match) => {
    protectedBlocks.push(match)
    return `${PLACEHOLDER_PREFIX}${protectedBlocks.length - 1}__`
  })

  // Convert block math: \[...\] → $$...$$
  let result = protected_text
  let match = findLatexMatch(result, '\\[', '\\]')
  while (match) {
    result = match.pre + '$$' + match.body + '$$' + match.post
    match = findLatexMatch(result, '\\[', '\\]')
  }

  // Convert inline math: \(...\) → $...$
  match = findLatexMatch(result, '\\(', '\\)')
  while (match) {
    result = match.pre + '$' + match.body + '$' + match.post
    match = findLatexMatch(result, '\\(', '\\)')
  }

  // Restore protected blocks
  result = result.replace(new RegExp(`${PLACEHOLDER_PREFIX}(\\d+)__`, 'g'), (_, index) => {
    return protectedBlocks[parseInt(index, 10)] || ''
  })

  return result
}

/**
 * Render KaTeX math expression
 */
function renderKatex(math: string, displayMode: boolean): string {
  try {
    return katex.renderToString(math.trim(), {
      displayMode,
      throwOnError: false,
      output: 'html',
      trust: true,
      strict: false,
      macros: {
        '\\R': '\\mathbb{R}',
        '\\N': '\\mathbb{N}',
        '\\Z': '\\mathbb{Z}',
        '\\Q': '\\mathbb{Q}',
        '\\C': '\\mathbb{C}',
      }
    })
  } catch (e) {
    console.warn('KaTeX render error:', e)
    return `<span class="math-error">${escapeHtml(math)}</span>`
  }
}

/**
 * Process math inside a markdown code block content
 * Handles $$...$$ and $...$ within the markdown block, rendering them as KaTeX
 */
function processMarkdownMath(text: string): string {
  let result = processLatexBrackets(text)

  // Process block math $$...$$
  result = result.replace(/\$\$([\s\S]+?)\$\$/g, (_, math) => {
    return `<div class="math-block">${renderKatex(math, true)}</div>`
  })

  // Process inline math $...$
  result = result.replace(/\$([^\s$][^$]*?[^\s$]|\S)\$/g, (match, math) => {
    if (/^\d+\.?\d*$/.test(math)) return match
    return `<span class="math-inline">${renderKatex(math, false)}</span>`
  })

  return result
}

/**
 * Process math expressions in text
 * Supports: $$...$$, $...$, and ```tex/latex/math``` code blocks
 * Note: \[...\] and \(...\) are converted by processLatexBrackets first
 */
function processMath(text: string): string {
  // Step 1: Convert LaTeX brackets to dollar syntax
  let processed = processLatexBrackets(text)

  // Step 2: Protect code blocks from math processing
  const protectedBlocks: string[] = []

  // Protect fenced code blocks (but NOT tex/latex/math/markdown - those become math)
  processed = processed.replace(/```(\w*)\n?([\s\S]*?)```/g, (match, lang, code) => {
    const langLower = (lang || '').toLowerCase()
    // Convert tex/latex/math code blocks to display math
    if (['tex', 'latex', 'math', 'katex'].includes(langLower)) {
      return `<div class="math-block">${renderKatex(code, true)}</div>`
    }
    // Handle markdown/md code blocks - extract and render any math inside
    if (['markdown', 'md'].includes(langLower)) {
      // Process the markdown content for math, then render it
      const mathProcessed = processMarkdownMath(code)
      // Protect the processed result to avoid double-processing
      protectedBlocks.push(mathProcessed)
      return `${PLACEHOLDER_PREFIX}${protectedBlocks.length - 1}__`
    }
    // Protect other code blocks
    protectedBlocks.push(match)
    return `${PLACEHOLDER_PREFIX}${protectedBlocks.length - 1}__`
  })

  // Protect inline code
  processed = processed.replace(/`[^`\n]+`/g, (match) => {
    protectedBlocks.push(match)
    return `${PLACEHOLDER_PREFIX}${protectedBlocks.length - 1}__`
  })

  // Step 3: Process block math $$...$$
  // Use non-greedy match, handle multiline
  processed = processed.replace(/\$\$([\s\S]+?)\$\$/g, (_, math) => {
    return `<div class="math-block">${renderKatex(math, true)}</div>`
  })

  // Step 4: Process inline math $...$
  // More robust regex that:
  // - Requires non-whitespace after opening $ and before closing $
  // - Avoids matching $5 (currency) by requiring closing $
  // - Supports single char like $x$
  // - Handles complex expressions like $E = mc^2$
  processed = processed.replace(/\$([^\s$][^$]*?[^\s$]|\S)\$/g, (match, math) => {
    // Skip if it looks like currency (digit followed by no closing context)
    if (/^\d+\.?\d*$/.test(math)) {
      return match // Keep as-is, likely currency
    }
    return `<span class="math-inline">${renderKatex(math, false)}</span>`
  })

  // Step 5: Restore protected blocks
  processed = processed.replace(new RegExp(`${PLACEHOLDER_PREFIX}(\\d+)__`, 'g'), (_, index) => {
    return protectedBlocks[parseInt(index, 10)] || ''
  })

  return processed
}

// Process citation references [1], [2], etc.
// 代码内容里的 [1]（如 sys.argv[1]）不是引用，先挖坑保护再还原
function processCitations(text: string): string {
  const protectedBlocks: string[] = []
  const stash = (match: string) => {
    protectedBlocks.push(match)
    return `${PLACEHOLDER_PREFIX}${protectedBlocks.length - 1}__`
  }

  let processed = text.replace(/```[\s\S]*?```/g, stash).replace(/`[^`\n]+`/g, stash)

  processed = processed.replace(/\[(\d+)\]/g, (_, num) => {
    return `<span class="citation-ref" data-citation="${num}" title="来源 ${num}">[${num}]</span>`
  })

  return processed.replace(new RegExp(`${PLACEHOLDER_PREFIX}(\\d+)__`, 'g'), (_, index) => {
    return protectedBlocks[parseInt(index, 10)] || ''
  })
}

/**
 * Post-process rendered HTML to fix inline math inside code spans
 * When LLM wraps $...$ in backticks like `$\alpha$`, it becomes inline-code
 * This detects those patterns and converts them to proper KaTeX math
 */
function postProcessInlineCodeMath(html: string): string {
  // Match <code class="inline-code">$...$</code> or <code class="inline-code">$$...$$</code>
  return html.replace(
    /<code class="inline-code">(\${1,2})([^<]+?)\1<\/code>/g,
    (match, delim, math) => {
      // Decode HTML entities that might be in the math
      const decoded = math
        .replace(/&lt;/g, '<')
        .replace(/&gt;/g, '>')
        .replace(/&amp;/g, '&')
        .replace(/&quot;/g, '"')
        .replace(/&#39;/g, "'")

      const isBlock = delim === '$$'

      // Skip if it looks like currency
      if (!isBlock && /^\d+\.?\d*$/.test(decoded)) {
        return match
      }

      if (isBlock) {
        return `<div class="math-block">${renderKatex(decoded, true)}</div>`
      } else {
        return `<span class="math-inline">${renderKatex(decoded, false)}</span>`
      }
    }
  )
}

// ==================== Rendering ====================

/** 完整渲染管线（math + citations + marked + 后处理）——非流式路径，与历史行为一致 */
function renderFull(src: string): string {
  let processed = processMath(src)
  processed = processCitations(processed)
  let html = marked.parse(processed) as string
  return postProcessInlineCodeMath(html)
}

/**
 * 流式分段缓存：按空行把 markdown 切成块级段，已完成段的 HTML 按源文本缓存，
 * 每个 chunk 只重新解析最后一个"活动段"。围栏代码块/$$数学块内的空行不切分。
 */
const segmentCache = new Map<string, string>()

function splitSegments(src: string): string[] {
  const lines = src.split('\n')
  const segments: string[] = []
  let cur: string[] = []
  let inFence = false
  let inMath = false

  for (const line of lines) {
    if (!inMath && /^\s*(```|~~~)/.test(line)) {
      inFence = !inFence
    }
    if (!inFence) {
      const dollarPairs = (line.match(/\$\$/g) || []).length
      if (dollarPairs % 2 === 1) inMath = !inMath
    }
    if (!inFence && !inMath && line.trim() === '') {
      if (cur.length) { segments.push(cur.join('\n')); cur = [] }
      continue
    }
    cur.push(line)
  }
  if (cur.length) segments.push(cur.join('\n'))
  return segments
}

function renderSegmentCached(seg: string): string {
  let html = segmentCache.get(seg)
  if (html === undefined) {
    html = renderFull(seg)
    if (segmentCache.size > 500) segmentCache.clear()
    segmentCache.set(seg, html)
  }
  return html
}

const renderedContent = computed(() => {
  if (!props.content) return ''

  try {
    if (!props.isStreaming) {
      // 最终/历史渲染：整篇单次解析，输出与改动前完全一致
      return renderFull(props.content)
    }

    // 流式渲染：已完成段走缓存（含 KaTeX），活动尾段跳过 KaTeX 避免半截公式抖动
    const segs = splitSegments(props.content)
    if (segs.length === 0) return ''
    const head = segs.slice(0, -1).map(renderSegmentCached).join('\n')
    const tail = segs[segs.length - 1]
    let tailHtml: string
    try {
      tailHtml = marked.parse(processCitations(tail)) as string
    } catch {
      tailHtml = escapeHtml(tail)
    }
    return head ? head + '\n' + tailHtml : tailHtml
  } catch (e) {
    console.error('Markdown render error:', e)
    return escapeHtml(props.content)
  }
})

// ==================== Mermaid ====================

function getCurrentTheme(): 'dark' | 'default' {
  return document.documentElement.getAttribute('data-theme') === 'light' ? 'default' : 'dark'
}

async function initMermaid() {
  if (!containerRef.value) return

  const mermaidElements = containerRef.value.querySelectorAll('.mermaid-diagram:not(.rendered)')
  if (mermaidElements.length === 0) return

  try {
    const mermaid = await import('mermaid')
    mermaid.default.initialize({
      startOnLoad: false,
      theme: getCurrentTheme(),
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

// ==================== PlantUML ====================

/**
 * PlantUML encoding helper functions
 * Based on https://plantuml.com/zh/code-javascript-synchronous
 */
function encode6bit(b: number): string {
  if (b < 10) return String.fromCharCode(48 + b)
  b -= 10
  if (b < 26) return String.fromCharCode(65 + b)
  b -= 26
  if (b < 26) return String.fromCharCode(97 + b)
  b -= 26
  if (b === 0) return '-'
  if (b === 1) return '_'
  return '?'
}

function append3bytes(b1: number, b2: number, b3: number): string {
  const c1 = b1 >> 2
  const c2 = ((b1 & 0x3) << 4) | (b2 >> 4)
  const c3 = ((b2 & 0xf) << 2) | (b3 >> 6)
  const c4 = b3 & 0x3f
  return encode6bit(c1 & 0x3f) + encode6bit(c2 & 0x3f) + encode6bit(c3 & 0x3f) + encode6bit(c4 & 0x3f)
}

function encode64(data: Uint8Array): string {
  let r = ''
  for (let i = 0; i < data.length; i += 3) {
    if (i + 2 === data.length) {
      r += append3bytes(data[i], data[i + 1], 0)
    } else if (i + 1 === data.length) {
      r += append3bytes(data[i], 0, 0)
    } else {
      r += append3bytes(data[i], data[i + 1], data[i + 2])
    }
  }
  return r
}

/**
 * Encode PlantUML code for use with plantuml.com API
 * Uses deflate compression + PlantUML's custom base64 encoding
 */
async function encodePlantUML(uml: string): Promise<string> {
  // Convert to UTF-8 bytes
  const encoder = new TextEncoder()
  const data = encoder.encode(uml)

  // Try to use pako for deflate compression
  try {
    const pako = await import('pako')
    const compressed = pako.deflateRaw(data)
    return encode64(compressed)
  } catch {
    // Fallback: use hex encoding if pako not available
    console.warn('pako not available, using hex encoding for PlantUML')
    const hexEncoded = Array.from(data)
      .map(b => b.toString(16).padStart(2, '0'))
      .join('')
    return '~h' + hexEncoded
  }
}

// Cache for rendered PlantUML diagrams (content hash -> SVG)
const plantumlCache = new Map<string, string>()

/**
 * Simple hash function for caching
 */
function simpleHash(str: string): string {
  let hash = 0
  for (let i = 0; i < str.length; i++) {
    const char = str.charCodeAt(i)
    hash = ((hash << 5) - hash) + char
    hash = hash & hash // Convert to 32bit integer
  }
  return hash.toString(36)
}

/**
 * Inject dark theme skinparams into PlantUML code
 */
function injectPlantUMLTheme(code: string, theme: 'dark' | 'light'): string {
  if (theme === 'light') {
    return code // Use default light theme
  }

  // Comprehensive dark theme skinparams with high contrast
  // Using brighter colors for better readability
  const darkTheme = `
skinparam backgroundColor #1e1e2e
skinparam defaultFontColor #ffffff
skinparam defaultFontSize 14
skinparam defaultFontName "Segoe UI, Arial, sans-serif"
skinparam shadowing false
skinparam roundCorner 8
skinparam wrapWidth 200

' Global arrow and line settings
skinparam arrowColor #89dceb
skinparam arrowFontColor #ffffff
skinparam arrowFontSize 12
skinparam stereotypeFontColor #f5c2e7

' Actor (stick figure)
skinparam actorBorderColor #89b4fa
skinparam actorBackgroundColor #45475a
skinparam actorFontColor #ffffff
skinparam actorFontSize 14

' Participant (sequence diagram boxes)
skinparam participantBorderColor #89b4fa
skinparam participantBackgroundColor #45475a
skinparam participantFontColor #ffffff
skinparam participantFontSize 14
skinparam participantPadding 10

' Sequence diagram specific
skinparam sequenceArrowColor #89dceb
skinparam sequenceArrowFontColor #ffffff
skinparam sequenceLifeLineBorderColor #6c7086
skinparam sequenceLifeLineBackgroundColor #313244
skinparam sequenceDividerBackgroundColor #45475a
skinparam sequenceDividerFontColor #ffffff
skinparam sequenceGroupBackgroundColor #313244
skinparam sequenceGroupBorderColor #6c7086
skinparam sequenceGroupFontColor #ffffff
skinparam sequenceGroupHeaderFontColor #f9e2af
skinparam sequenceBoxBackgroundColor #313244
skinparam sequenceBoxBorderColor #6c7086
skinparam sequenceBoxFontColor #ffffff
skinparam sequenceMessageAlign center
skinparam sequenceParticipant underline

' Note styling
skinparam noteBorderColor #f5c2e7
skinparam noteBackgroundColor #45475a
skinparam noteFontColor #ffffff
skinparam noteFontSize 12

' Class diagram
skinparam classBorderColor #89b4fa
skinparam classBackgroundColor #45475a
skinparam classFontColor #ffffff
skinparam classAttributeFontColor #f5f5f5
skinparam classAttributeFontSize 12
skinparam classStereotypeFontColor #f5c2e7

' Package
skinparam packageBorderColor #6c7086
skinparam packageBackgroundColor #1e1e2e
skinparam packageFontColor #ffffff
skinparam packageTitleFontColor #f9e2af

' Object
skinparam objectBorderColor #89b4fa
skinparam objectBackgroundColor #45475a
skinparam objectFontColor #ffffff
skinparam objectAttributeFontColor #f5f5f5

' State diagram
skinparam stateBorderColor #89b4fa
skinparam stateBackgroundColor #45475a
skinparam stateFontColor #ffffff
skinparam stateArrowColor #89dceb
skinparam stateArrowFontColor #ffffff
skinparam stateStartColor #a6e3a1
skinparam stateEndColor #f38ba8
skinparam stateAttributeFontColor #f5f5f5

' Component diagram
skinparam componentBorderColor #89b4fa
skinparam componentBackgroundColor #45475a
skinparam componentFontColor #ffffff
skinparam componentStyle rectangle

' Interface
skinparam interfaceBorderColor #89b4fa
skinparam interfaceBackgroundColor #45475a
skinparam interfaceFontColor #ffffff

' Database
skinparam databaseBorderColor #89b4fa
skinparam databaseBackgroundColor #45475a
skinparam databaseFontColor #ffffff

' Storage, Cloud, Queue
skinparam storageBorderColor #89b4fa
skinparam storageBackgroundColor #45475a
skinparam storageFontColor #ffffff
skinparam cloudBorderColor #89b4fa
skinparam cloudBackgroundColor #45475a
skinparam cloudFontColor #ffffff
skinparam queueBorderColor #89b4fa
skinparam queueBackgroundColor #45475a
skinparam queueFontColor #ffffff

' Rectangle, Card, Frame
skinparam rectangleBorderColor #6c7086
skinparam rectangleBackgroundColor #45475a
skinparam rectangleFontColor #ffffff
skinparam cardBorderColor #6c7086
skinparam cardBackgroundColor #45475a
skinparam cardFontColor #ffffff
skinparam frameBorderColor #6c7086
skinparam frameBackgroundColor #1e1e2e
skinparam frameFontColor #ffffff

' Activity diagram
skinparam activityBorderColor #89b4fa
skinparam activityBackgroundColor #45475a
skinparam activityFontColor #ffffff
skinparam activityDiamondBorderColor #f9e2af
skinparam activityDiamondBackgroundColor #45475a
skinparam activityDiamondFontColor #ffffff
skinparam activityBarColor #89b4fa
skinparam activityStartColor #a6e3a1
skinparam activityEndColor #f38ba8
skinparam activityArrowColor #89dceb
skinparam activityArrowFontColor #ffffff

' Use case diagram
skinparam usecaseBorderColor #89b4fa
skinparam usecaseBackgroundColor #45475a
skinparam usecaseFontColor #ffffff
skinparam usecaseArrowColor #89dceb

' Entity (ER diagram)
skinparam entityBorderColor #89b4fa
skinparam entityBackgroundColor #45475a
skinparam entityFontColor #ffffff

' Boundary, Control, Collections
skinparam boundaryBorderColor #89b4fa
skinparam boundaryBackgroundColor #45475a
skinparam boundaryFontColor #ffffff
skinparam controlBorderColor #89b4fa
skinparam controlBackgroundColor #45475a
skinparam controlFontColor #ffffff
skinparam collectionsBorderColor #89b4fa
skinparam collectionsBackgroundColor #45475a
skinparam collectionsFontColor #ffffff

' Legend, Title, Header, Footer
skinparam legendBackgroundColor #45475a
skinparam legendBorderColor #6c7086
skinparam legendFontColor #ffffff
skinparam titleFontColor #ffffff
skinparam titleFontSize 16
skinparam headerFontColor #bac2de
skinparam footerFontColor #bac2de

' Swimlane
skinparam swimlaneBorderColor #6c7086
skinparam swimlaneTitleBackgroundColor #313244
skinparam swimlaneTitleFontColor #ffffff

' Partition
skinparam partitionBorderColor #6c7086
skinparam partitionBackgroundColor #1e1e2e
skinparam partitionFontColor #ffffff
`

  // Insert after @startuml
  if (code.includes('@startuml')) {
    return code.replace('@startuml', '@startuml\n' + darkTheme)
  }
  // If no @startuml, wrap the code
  return '@startuml\n' + darkTheme + '\n' + code + '\n@enduml'
}

/**
 * Retry a single PlantUML diagram render
 */
async function retryPlantUML(el: Element) {
  el.classList.remove('rendered')
  el.innerHTML = `<div class="plantuml-loading">
    <span class="material-symbols-outlined spinning">sync</span>
    <span>Retrying...</span>
  </div>`

  const code = el.getAttribute('data-plantuml')
  if (!code) return

  const isDark = getCurrentTheme() === 'dark'
  const themedCode = injectPlantUMLTheme(code, isDark ? 'dark' : 'light')
  const cacheKey = simpleHash(themedCode + (isDark ? '-dark' : '-light'))

  // Clear cache for this diagram
  plantumlCache.delete(cacheKey)

  try {
    const encoded = await encodePlantUML(themedCode)
    const response = await fetch(`https://www.plantuml.com/plantuml/svg/${encoded}`)

    if (!response.ok) {
      throw new Error(`PlantUML server error: ${response.status}`)
    }

    const svg = await response.text()

    if (!svg.includes('<svg') && !svg.includes('<?xml')) {
      throw new Error('Invalid SVG response')
    }

    plantumlCache.set(cacheKey, svg)
    el.innerHTML = svg
    el.classList.add('rendered')
  } catch (e) {
    showPlantUMLError(el, String(e))
  }
}

/**
 * Show PlantUML error with retry button
 */
function showPlantUMLError(el: Element, errorMsg: string) {
  const uniqueId = `plantuml-retry-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
  el.innerHTML = `<div class="plantuml-error">
    <span class="material-symbols-outlined">error</span>
    <span>PlantUML render failed: ${escapeHtml(errorMsg)}</span>
    <button class="plantuml-retry-btn" data-retry-id="${uniqueId}" title="Retry">
      <span class="material-symbols-outlined">refresh</span>
      Retry
    </button>
  </div>`
  el.classList.add('rendered')
  el.setAttribute('data-retry-id', uniqueId)
}

/**
 * Render PlantUML diagrams using plantuml.com public API
 * Includes automatic retry with exponential backoff
 */
async function initPlantUML() {
  if (!containerRef.value) return

  const plantumlElements = containerRef.value.querySelectorAll('.plantuml-diagram:not(.rendered)')
  if (plantumlElements.length === 0) return

  const isDark = getCurrentTheme() === 'dark'
  const MAX_RETRIES = 2
  const RETRY_DELAY = 1000

  for (const el of plantumlElements) {
    const code = el.getAttribute('data-plantuml')
    if (!code) continue

    // Apply theme to code
    const themedCode = injectPlantUMLTheme(code, isDark ? 'dark' : 'light')

    // Cache key includes theme
    const cacheKey = simpleHash(themedCode + (isDark ? '-dark' : '-light'))

    // Check cache first
    if (plantumlCache.has(cacheKey)) {
      el.innerHTML = plantumlCache.get(cacheKey)!
      el.classList.add('rendered')
      continue
    }

    let lastError: string = ''
    let success = false

    // Automatic retry loop
    for (let attempt = 0; attempt <= MAX_RETRIES; attempt++) {
      try {
        if (attempt > 0) {
          // Wait before retry with exponential backoff
          await new Promise(r => setTimeout(r, RETRY_DELAY * attempt))
        }

        const encoded = await encodePlantUML(themedCode)
        const response = await fetch(`https://www.plantuml.com/plantuml/svg/${encoded}`)

        if (!response.ok) {
          throw new Error(`Server error: ${response.status}`)
        }

        const svg = await response.text()

        if (!svg.includes('<svg') && !svg.includes('<?xml')) {
          throw new Error('Invalid SVG response')
        }

        // Success - cache and display
        plantumlCache.set(cacheKey, svg)
        el.innerHTML = svg
        el.classList.add('rendered')
        success = true
        break

      } catch (e) {
        lastError = String(e)
        console.warn(`PlantUML render attempt ${attempt + 1}/${MAX_RETRIES + 1} failed:`, e)
      }
    }

    // All retries failed - show error with retry button
    if (!success) {
      showPlantUMLError(el, lastError)
    }
  }
}

// Theme observer for re-rendering diagrams when theme changes
let themeObserver: MutationObserver | null = null

watch(
  () => renderedContent.value,
  async () => {
    await nextTick()
    if (props.isStreaming) {
      // During streaming: skip diagram rendering entirely to avoid flickering.
      // Diagrams will be rendered once streaming completes.
      return
    }
    // Not streaming: render diagrams immediately
    initMermaid()
    initPlantUML()
  }
)

// When streaming ends, render all pending diagrams
watch(
  () => props.isStreaming,
  async (streaming, wasStreaming) => {
    if (wasStreaming && !streaming) {
      segmentCache.clear() // 流式段缓存只在流式期间有用
      await nextTick()
      initMermaid()
      initPlantUML()
    }
  }
)

onMounted(() => {
  nextTick(() => {
    initMermaid()
    initPlantUML()
  })

  // Ctrl+Wheel zoom for diagram content
  if (containerRef.value) {
    containerRef.value.addEventListener('wheel', (e) => {
      // Only handle if Ctrl is pressed and target is inside diagram-content
      if (!e.ctrlKey) return

      const target = e.target as HTMLElement
      const diagramContent = target.closest('.diagram-content') as HTMLElement
      if (!diagramContent) return

      e.preventDefault()

      // Get current scale from transform or default to 1
      const currentTransform = diagramContent.style.transform
      const scaleMatch = currentTransform.match(/scale\(([^)]+)\)/)
      let currentScale = scaleMatch ? parseFloat(scaleMatch[1]) : 1

      // Zoom in/out based on scroll direction
      const delta = e.deltaY > 0 ? -0.1 : 0.1
      let newScale = currentScale + delta

      // Clamp scale between 0.3 and 3
      newScale = Math.max(0.3, Math.min(3, newScale))

      // Apply new scale
      diagramContent.style.transform = `scale(${newScale})`
      diagramContent.style.transformOrigin = 'center center'

      // Show zoom indicator
      let indicator = diagramContent.querySelector('.zoom-indicator') as HTMLElement
      if (!indicator) {
        indicator = document.createElement('div')
        indicator.className = 'zoom-indicator'
        diagramContent.appendChild(indicator)
      }
      indicator.textContent = `${Math.round(newScale * 100)}%`
      indicator.classList.add('visible')

      // Hide indicator after delay
      clearTimeout((diagramContent as any)._zoomTimeout)
      ;(diagramContent as any)._zoomTimeout = setTimeout(() => {
        indicator.classList.remove('visible')
      }, 1000)
    }, { passive: false })

    // Double-click to reset zoom and position
    containerRef.value.addEventListener('dblclick', (e) => {
      const target = e.target as HTMLElement
      const diagramContent = target.closest('.diagram-content') as HTMLElement
      if (!diagramContent) return

      // Reset scale and position
      diagramContent.style.transform = ''
      const svgEl = diagramContent.querySelector('svg') as SVGElement
      if (svgEl) {
        svgEl.style.transform = ''
      }

      // Show reset indicator
      let indicator = diagramContent.querySelector('.zoom-indicator') as HTMLElement
      if (!indicator) {
        indicator = document.createElement('div')
        indicator.className = 'zoom-indicator'
        diagramContent.appendChild(indicator)
      }
      indicator.textContent = '100%'
      indicator.classList.add('visible')

      clearTimeout((diagramContent as any)._zoomTimeout)
      ;(diagramContent as any)._zoomTimeout = setTimeout(() => {
        indicator.classList.remove('visible')
      }, 1000)
    })

    // Drag to pan diagram content
    let isDragging = false
    let dragStartX = 0
    let dragStartY = 0
    let currentX = 0
    let currentY = 0
    let activeDiagram: HTMLElement | null = null

    containerRef.value.addEventListener('mousedown', (e) => {
      const target = e.target as HTMLElement
      const diagramContent = target.closest('.diagram-content') as HTMLElement
      if (!diagramContent) return

      // Only start drag if clicking directly on the diagram area (not buttons)
      if (target.closest('button') || target.closest('.zoom-indicator')) return

      isDragging = true
      activeDiagram = diagramContent
      dragStartX = e.clientX
      dragStartY = e.clientY

      // Get current translation
      const svgEl = diagramContent.querySelector('svg') as SVGElement
      if (svgEl) {
        const transform = svgEl.style.transform
        const translateMatch = transform.match(/translate\(([^,]+)px,\s*([^)]+)px\)/)
        if (translateMatch) {
          currentX = parseFloat(translateMatch[1])
          currentY = parseFloat(translateMatch[2])
        } else {
          currentX = 0
          currentY = 0
        }
      }

      diagramContent.style.cursor = 'grabbing'
      e.preventDefault()
    })

    document.addEventListener('mousemove', (e) => {
      if (!isDragging || !activeDiagram) return

      const dx = e.clientX - dragStartX
      const dy = e.clientY - dragStartY

      const svgEl = activeDiagram.querySelector('svg') as SVGElement
      if (svgEl) {
        const newX = currentX + dx
        const newY = currentY + dy
        svgEl.style.transform = `translate(${newX}px, ${newY}px)`
      }
    })

    document.addEventListener('mouseup', () => {
      if (isDragging && activeDiagram) {
        activeDiagram.style.cursor = ''
        // Update stored position
        const svgEl = activeDiagram.querySelector('svg') as SVGElement
        if (svgEl) {
          const transform = svgEl.style.transform
          const translateMatch = transform.match(/translate\(([^,]+)px,\s*([^)]+)px\)/)
          if (translateMatch) {
            currentX = parseFloat(translateMatch[1])
            currentY = parseFloat(translateMatch[2])
          }
        }
      }
      isDragging = false
      activeDiagram = null
    })
  }

  // Event delegation for PlantUML retry button clicks
  if (containerRef.value) {
    containerRef.value.addEventListener('click', (e) => {
      const target = e.target as HTMLElement
      const retryBtn = target.closest('.plantuml-retry-btn')
      if (retryBtn) {
        e.preventDefault()
        e.stopPropagation()
        const retryId = retryBtn.getAttribute('data-retry-id')
        if (retryId) {
          const plantumlEl = containerRef.value?.querySelector(`[data-retry-id="${retryId}"]`)
          if (plantumlEl) {
            retryPlantUML(plantumlEl)
          }
        }
      }
    })
  }

  // Watch for theme changes to re-render diagrams
  themeObserver = new MutationObserver((mutations) => {
    for (const mutation of mutations) {
      if (mutation.attributeName === 'data-theme') {
        // Clear PlantUML cache to force re-fetch with new theme
        plantumlCache.clear()

        // Reset rendered diagrams
        if (containerRef.value) {
          // Remove rendered class so diagrams re-render
          const mermaidElements = containerRef.value.querySelectorAll('.mermaid-diagram.rendered')
          const plantumlElements = containerRef.value.querySelectorAll('.plantuml-diagram.rendered')

          mermaidElements.forEach(el => {
            el.classList.remove('rendered')
            const code = el.getAttribute('data-mermaid')
            if (code) el.textContent = code // Reset to source code
          })

          plantumlElements.forEach(el => {
            el.classList.remove('rendered')
            el.innerHTML = `<div class="plantuml-loading">
              <span class="material-symbols-outlined spinning">sync</span>
              <span>Loading diagram...</span>
            </div>`
          })

          // Re-initialize with new theme
          nextTick(() => {
            initMermaid()
            initPlantUML()
          })
        }
        break
      }
    }
  })

  themeObserver.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ['data-theme']
  })
})

onUnmounted(() => {
  if (themeObserver) {
    themeObserver.disconnect()
    themeObserver = null
  }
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

/**
 * 电子单词书卡片：```wordcard 代码块 → 词卡 HTML
 *
 * 块内逐行 `字段: 值`，字段可重复（sense / tag / example / example_zh）；
 * 一个块里可以放多张卡片，遇到新的 `word:` 就切一张。
 * 之所以用行格式而不是 JSON，是为了流式期间半截内容也能正常渲染。
 * 支持字段：word / phonetic(ipa) / pos / sense / tag / example / example_zh / note / related
 */
interface WordCard {
  word: string
  phonetic: string
  note: string
  senses: Array<{ pos: string; text: string }>
  tags: string[]
  examples: Array<{ en: string; zh: string }>
  related: string[]
}

function newWordCard(): WordCard {
  return { word: '', phonetic: '', note: '', senses: [], tags: [], examples: [], related: [] }
}

function isEmptyWordCard(c: WordCard): boolean {
  return !c.word && !c.senses.length && !c.examples.length && !c.note &&
    !c.phonetic && !c.tags.length && !c.related.length
}

function renderWordCard(raw: string): string {
  const cards: WordCard[] = []
  let card = newWordCard()
  let currentPos = ''

  for (const line of (raw || '').split('\n')) {
    const m = line.match(/^\s*([A-Za-z_][A-Za-z0-9_]*)\s*[:：]\s*(.*)$/)
    if (!m) continue
    const key = m[1].toLowerCase()
    const value = m[2].trim()
    if (!value) continue

    switch (key) {
      case 'word':
      case 'term':
        // 同一个块里的第二张卡：先收掉上一张
        if (!isEmptyWordCard(card)) {
          cards.push(card)
          card = newWordCard()
          currentPos = ''
        }
        card.word = value
        break
      case 'phonetic':
      case 'ipa':
      case 'pronunciation':
        card.phonetic = /^[/[]/.test(value) ? value : `/${value}/`
        break
      case 'pos':
      case 'part_of_speech':
        currentPos = value
        break
      case 'sense':
      case 'meaning':
      case 'definition':
        card.senses.push({ pos: currentPos, text: value })
        break
      case 'tag':
      case 'domain':
        card.tags.push(...value.split(/[|、,，/]/).map(s => s.trim()).filter(Boolean))
        break
      case 'example':
      case 'example_en':
        card.examples.push({ en: value, zh: '' })
        break
      case 'example_zh':
      case 'example_cn':
        if (card.examples.length && !card.examples[card.examples.length - 1].zh) {
          card.examples[card.examples.length - 1].zh = value
        } else {
          card.examples.push({ en: '', zh: value })
        }
        break
      case 'note':
      case 'context':
        card.note = value
        break
      case 'related':
      case 'synonym':
      case 'synonyms':
      case 'antonym':
      case 'antonyms':
        card.related.push(...value.split(/[|、,，;；]/).map(s => s.trim()).filter(Boolean))
        break
      default:
        break
    }
  }
  if (!isEmptyWordCard(card)) cards.push(card)

  // 一个字段都没解析出来（模型没按格式走）：退回纯文本，别丢内容
  if (!cards.length) {
    return `<pre class="wordcard-raw">${escapeHtml(raw)}</pre>`
  }

  return cards.map(renderOneWordCard).join('')
}

function renderOneWordCard(card: WordCard): string {
  const parts: string[] = []
  parts.push('<div class="wordcard">')

  parts.push('<div class="wc-head">')
  parts.push(`<span class="wc-word">${escapeHtml(card.word || '—')}</span>`)
  if (card.phonetic) parts.push(`<span class="wc-phonetic">${escapeHtml(card.phonetic)}</span>`)
  for (const tag of card.tags.slice(0, 2)) {
    parts.push(`<span class="wc-tag">${escapeHtml(tag)}</span>`)
  }
  parts.push('<span class="wc-spacer"></span>')
  parts.push(
    `<button class="copy-btn wc-copy" data-code="${escapeAttr(wordCardPlainText(card))}" title="复制词卡">` +
    '<span class="material-symbols-outlined">content_copy</span></button>'
  )
  parts.push('</div>')

  if (card.senses.length) {
    parts.push('<ol class="wc-senses">')
    for (const s of card.senses) {
      parts.push('<li class="wc-sense">')
      if (s.pos) parts.push(`<span class="wc-pos">${escapeHtml(s.pos)}</span>`)
      parts.push(`<span class="wc-sense-text">${escapeHtml(s.text)}</span>`)
      parts.push('</li>')
    }
    parts.push('</ol>')
  }

  if (card.note) {
    parts.push(
      '<div class="wc-note"><span class="material-symbols-outlined">bookmark</span>' +
      `<span>${escapeHtml(card.note)}</span></div>`
    )
  }

  for (const ex of card.examples) {
    parts.push('<div class="wc-example">')
    if (ex.en) parts.push(`<div class="wc-ex-en">${escapeHtml(ex.en)}</div>`)
    if (ex.zh) parts.push(`<div class="wc-ex-zh">${escapeHtml(ex.zh)}</div>`)
    parts.push('</div>')
  }

  if (card.related.length) {
    parts.push('<div class="wc-related">')
    for (const r of card.related.slice(0, 8)) {
      parts.push(`<span class="wc-chip">${escapeHtml(r)}</span>`)
    }
    parts.push('</div>')
  }

  parts.push('</div>')
  return parts.join('')
}

/** 词卡复制出去的纯文本形态 */
function wordCardPlainText(card: WordCard): string {

  const lines: string[] = []
  lines.push([card.word, card.phonetic].filter(Boolean).join('  '))
  if (card.tags.length) lines.push(`[${card.tags.join(' / ')}]`)
  card.senses.forEach((s, i) => lines.push(`${i + 1}. ${s.pos ? s.pos + ' ' : ''}${s.text}`))
  if (card.note) lines.push(`本文中：${card.note}`)
  for (const ex of card.examples) {
    if (ex.en) lines.push(`例：${ex.en}`)
    if (ex.zh) lines.push(`　　${ex.zh}`)
  }
  if (card.related.length) lines.push(`相关：${card.related.join(' | ')}`)
  return lines.join('\n')
}

/**
 * Render JSON data as a collapsible tree HTML using div-based rows
 */
function renderJsonTree(data: unknown, depth: number, maxDepth: number): string {
  const pad = depth * 16

  if (data === null) return `<span class="jt-null">null</span>`
  if (data === undefined) return `<span class="jt-null">undefined</span>`
  if (typeof data === 'string') return `<span class="jt-string">"${escapeHtml(data)}"</span>`
  if (typeof data === 'number') return `<span class="jt-number">${data}</span>`
  if (typeof data === 'boolean') return `<span class="jt-boolean">${data}</span>`

  if (Array.isArray(data)) {
    if (data.length === 0) return `<span class="jt-bracket">[]</span>`
    const expanded = depth < maxDepth
    const items = data.map((item, i) => {
      const comma = i < data.length - 1 ? ',' : ''
      const val = renderJsonTreeValue(item, depth + 1, maxDepth)
      return `<div class="jt-row" style="padding-left:${(depth + 1) * 16}px"><span class="jt-index">${i}:</span> ${val}${comma}</div>`
    }).join('')
    return `<div class="jt-node${expanded ? '' : ' jt-collapsed'}">` +
      `<div class="jt-row jt-toggle-row" style="padding-left:${pad}px"><span class="jt-arrow">${expanded ? '▼' : '▶'}</span><span class="jt-bracket">[</span><span class="jt-preview">${data.length} items</span><span class="jt-bracket jt-close-preview">]</span></div>` +
      `<div class="jt-children">${items}</div>` +
      `<div class="jt-row" style="padding-left:${pad}px"><span class="jt-bracket">]</span></div>` +
      `</div>`
  }

  if (typeof data === 'object') {
    const entries = Object.entries(data as Record<string, unknown>)
    if (entries.length === 0) return `<span class="jt-bracket">{}</span>`
    const expanded = depth < maxDepth
    const items = entries.map(([key, val], i) => {
      const comma = i < entries.length - 1 ? ',' : ''
      const rendered = renderJsonTreeValue(val, depth + 1, maxDepth)
      return `<div class="jt-row" style="padding-left:${(depth + 1) * 16}px"><span class="jt-key">"${escapeHtml(key)}"</span>: ${rendered}${comma}</div>`
    }).join('')
    return `<div class="jt-node${expanded ? '' : ' jt-collapsed'}">` +
      `<div class="jt-row jt-toggle-row" style="padding-left:${pad}px"><span class="jt-arrow">${expanded ? '▼' : '▶'}</span><span class="jt-bracket">{</span><span class="jt-preview">${entries.length} keys</span><span class="jt-bracket jt-close-preview">}</span></div>` +
      `<div class="jt-children">${items}</div>` +
      `<div class="jt-row" style="padding-left:${pad}px"><span class="jt-bracket">}</span></div>` +
      `</div>`
  }

  return escapeHtml(String(data))
}

/**
 * Render a JSON value - for inline values return span, for objects/arrays return the tree
 */
function renderJsonTreeValue(data: unknown, depth: number, maxDepth: number): string {
  if (data === null) return `<span class="jt-null">null</span>`
  if (data === undefined) return `<span class="jt-null">undefined</span>`
  if (typeof data === 'string') return `<span class="jt-string">"${escapeHtml(data)}"</span>`
  if (typeof data === 'number') return `<span class="jt-number">${data}</span>`
  if (typeof data === 'boolean') return `<span class="jt-boolean">${data}</span>`
  // For objects/arrays, close current row and render as nested block
  return `</div>${renderJsonTree(data, depth, maxDepth)}<div class="jt-row-cont" style="display:none">`
}

// Create modal overlay with dark theme and split/code/preview modes (no browser chrome)
function createModalOverlay(previewHtml: string, sourceCode: string, language: string) {
  // Remove any existing modal
  const existingModal = document.getElementById('md-popup-modal')
  if (existingModal) existingModal.remove()
  const existingBackdrop = document.getElementById('md-popup-backdrop')
  if (existingBackdrop) existingBackdrop.remove()
  const existingStyle = document.getElementById('md-popup-modal-style')
  if (existingStyle) existingStyle.remove()

  // Create style element
  const styleEl = document.createElement('style')
  styleEl.id = 'md-popup-modal-style'
  styleEl.textContent = `
    #md-popup-backdrop {
      position: fixed;
      top: 0;
      left: 0;
      right: 0;
      bottom: 0;
      z-index: 99998;
      background: rgba(0, 0, 0, 0.6);
      animation: mdBackdropFadeIn 0.2s ease;
    }
    @keyframes mdBackdropFadeIn {
      from { opacity: 0; }
      to { opacity: 1; }
    }
    #md-popup-modal {
      position: fixed;
      top: 50%;
      left: 50%;
      transform: translate(-50%, -50%);
      width: 90vw;
      height: 85vh;
      max-width: 1400px;
      z-index: 99999;
      display: flex;
      flex-direction: column;
      background: var(--bg-main);
      border: 1px solid var(--c-border);
      border-radius: 12px;
      box-shadow: 0 25px 60px rgba(0, 0, 0, 0.5), 0 0 0 1px var(--c-primary-dim);
      overflow: hidden;
      animation: mdModalPopIn 0.25s cubic-bezier(0.34, 1.56, 0.64, 1);
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
      color: var(--c-text-main);
    }
    @keyframes mdModalPopIn {
      from { opacity: 0; transform: translate(-50%, -50%) scale(0.92); }
      to { opacity: 1; transform: translate(-50%, -50%) scale(1); }
    }
    #md-popup-modal .modal-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 12px 20px;
      background: var(--bg-panel);
      border-bottom: 1px solid var(--c-border);
      cursor: move;
      user-select: none;
    }
    #md-popup-modal .modal-header-left {
      display: flex;
      align-items: center;
      gap: 12px;
    }
    #md-popup-modal .modal-logo {
      display: flex;
      align-items: center;
      gap: 8px;
      font-weight: 600;
      color: var(--c-primary);
    }
    #md-popup-modal .modal-logo .material-symbols-outlined {
      font-size: 24px;
    }
    #md-popup-modal .modal-lang-badge {
      padding: 4px 10px;
      background: var(--c-primary-dim);
      color: var(--c-primary);
      font-size: 0.75rem;
      font-weight: 600;
      text-transform: uppercase;
      border-radius: 4px;
    }
    #md-popup-modal .modal-tab-group {
      display: flex;
      gap: 4px;
      padding: 4px;
      background: var(--c-primary-dim);
      border-radius: 8px;
    }
    #md-popup-modal .modal-tab-btn {
      display: flex;
      align-items: center;
      gap: 6px;
      padding: 8px 16px;
      background: transparent;
      border: none;
      color: var(--c-text-muted);
      font-size: 0.85rem;
      cursor: pointer;
      border-radius: 6px;
      transition: all 0.2s ease;
      font-family: inherit;
    }
    #md-popup-modal .modal-tab-btn:hover {
      color: var(--c-text-main);
      background: var(--c-border);
    }
    #md-popup-modal .modal-tab-btn.active {
      color: var(--c-primary);
      background: var(--c-primary-dim);
    }
    #md-popup-modal .modal-tab-btn .material-symbols-outlined {
      font-size: 18px;
    }
    #md-popup-modal .modal-header-actions {
      display: flex;
      gap: 8px;
    }
    #md-popup-modal .modal-action-btn {
      display: flex;
      align-items: center;
      gap: 6px;
      padding: 8px 14px;
      background: transparent;
      border: 1px solid var(--c-border);
      color: var(--c-text-main);
      font-size: 0.85rem;
      cursor: pointer;
      border-radius: 6px;
      transition: all 0.2s ease;
      font-family: inherit;
    }
    #md-popup-modal .modal-action-btn:hover {
      background: var(--c-primary-dim);
      border-color: var(--c-primary);
    }
    #md-popup-modal .modal-action-btn .material-symbols-outlined {
      font-size: 18px;
    }
    #md-popup-modal .modal-close-btn {
      display: flex;
      align-items: center;
      justify-content: center;
      width: 36px;
      height: 36px;
      background: transparent;
      border: 1px solid var(--c-border);
      color: var(--c-text-main);
      cursor: pointer;
      border-radius: 6px;
      transition: all 0.2s ease;
    }
    #md-popup-modal .modal-close-btn:hover {
      background: rgba(255, 59, 59, 0.2);
      border-color: rgba(255, 59, 59, 0.4);
      color: var(--c-alert);
    }
    #md-popup-modal .modal-close-btn .material-symbols-outlined {
      font-size: 22px;
    }
    #md-popup-modal .modal-content {
      flex: 1;
      display: flex;
      overflow: hidden;
    }
    #md-popup-modal .modal-pane {
      flex: 1;
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }
    #md-popup-modal .modal-pane.hidden {
      display: none;
    }
    #md-popup-modal .modal-pane-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 10px 16px;
      background: var(--bg-panel);
      border-bottom: 1px solid var(--c-border);
      font-size: 0.8rem;
      color: var(--c-text-muted);
      text-transform: uppercase;
      letter-spacing: 0.05em;
    }
    #md-popup-modal .modal-pane-content {
      flex: 1;
      overflow: auto;
    }
    #md-popup-modal .modal-code-pane .modal-pane-content {
      background: var(--bg-card);
    }
    #md-popup-modal .modal-code-pane pre {
      margin: 0;
      padding: 16px;
      font-family: 'Fira Code', 'JetBrains Mono', Consolas, monospace;
      font-size: 0.9rem;
      line-height: 1.6;
      white-space: pre-wrap;
      word-break: break-all;
      color: var(--c-text-main);
    }
    #md-popup-modal .modal-preview-pane .modal-pane-content {
      background: #fff;
    }
    #md-popup-modal .modal-preview-pane iframe {
      width: 100%;
      height: 100%;
      border: none;
    }
    #md-popup-modal .modal-divider {
      width: 1px;
      background: var(--c-border);
    }
    #md-popup-modal .modal-toast {
      position: fixed;
      bottom: 20px;
      left: 50%;
      transform: translateX(-50%);
      padding: 12px 24px;
      background: var(--c-primary);
      color: var(--bg-main);
      font-weight: 500;
      border-radius: 8px;
      opacity: 0;
      transition: opacity 0.3s ease;
      pointer-events: none;
      z-index: 100000;
    }
    #md-popup-modal .modal-toast.show {
      opacity: 1;
    }
    #md-popup-modal.dragging,
    #md-popup-modal.resizing {
      transition: none !important;
      user-select: none;
    }
    #md-popup-modal .modal-header-actions button {
      cursor: pointer;
    }
    #md-popup-modal .modal-tab-group button {
      cursor: pointer;
    }
    #md-popup-modal .resize-handle {
      position: absolute;
      z-index: 10;
    }
    #md-popup-modal .resize-handle.rh-n { top: -4px; left: 14px; right: 14px; height: 8px; cursor: n-resize; }
    #md-popup-modal .resize-handle.rh-s { bottom: -4px; left: 14px; right: 14px; height: 8px; cursor: s-resize; }
    #md-popup-modal .resize-handle.rh-e { right: -4px; top: 14px; bottom: 14px; width: 8px; cursor: e-resize; }
    #md-popup-modal .resize-handle.rh-w { left: -4px; top: 14px; bottom: 14px; width: 8px; cursor: w-resize; }
    #md-popup-modal .resize-handle.rh-ne { top: -4px; right: -4px; width: 16px; height: 16px; cursor: ne-resize; }
    #md-popup-modal .resize-handle.rh-nw { top: -4px; left: -4px; width: 16px; height: 16px; cursor: nw-resize; }
    #md-popup-modal .resize-handle.rh-se { bottom: -4px; right: -4px; width: 16px; height: 16px; cursor: se-resize; }
    #md-popup-modal .resize-handle.rh-sw { bottom: -4px; left: -4px; width: 16px; height: 16px; cursor: sw-resize; }
    /* Syntax highlighting - theme aware */
    :root #md-popup-modal .hljs-keyword { color: #c678dd; }
    :root #md-popup-modal .hljs-string { color: #98c379; }
    :root #md-popup-modal .hljs-number { color: #d19a66; }
    :root #md-popup-modal .hljs-comment { color: #5c6370; font-style: italic; }
    :root #md-popup-modal .hljs-tag { color: #e06c75; }
    :root #md-popup-modal .hljs-name { color: #e06c75; }
    :root #md-popup-modal .hljs-attr { color: #d19a66; }
    :root #md-popup-modal .hljs-attribute { color: #d19a66; }
    :root #md-popup-modal .hljs-built_in { color: #e5c07b; }
    :root #md-popup-modal .hljs-type { color: #e5c07b; }
    :root #md-popup-modal .hljs-function { color: #61afef; }
    :root #md-popup-modal .hljs-title { color: #61afef; }
    :root #md-popup-modal .hljs-variable { color: #e06c75; }
    :root #md-popup-modal .hljs-literal { color: #56b6c2; }
    :root #md-popup-modal .hljs-meta { color: #61afef; }
    :root #md-popup-modal .hljs-params { color: #abb2bf; }
    :root #md-popup-modal .hljs-selector-tag { color: #e06c75; }
    :root #md-popup-modal .hljs-selector-class { color: #d19a66; }
    :root #md-popup-modal .hljs-property { color: #e06c75; }
    :root #md-popup-modal .hljs-regexp { color: #98c379; }
    /* Light theme syntax highlighting */
    [data-theme="light"] #md-popup-modal .hljs-keyword { color: #a626a4; }
    [data-theme="light"] #md-popup-modal .hljs-string { color: #50a14f; }
    [data-theme="light"] #md-popup-modal .hljs-number { color: #986801; }
    [data-theme="light"] #md-popup-modal .hljs-comment { color: #a0a1a7; font-style: italic; }
    [data-theme="light"] #md-popup-modal .hljs-tag { color: #e45649; }
    [data-theme="light"] #md-popup-modal .hljs-name { color: #e45649; }
    [data-theme="light"] #md-popup-modal .hljs-attr { color: #986801; }
    [data-theme="light"] #md-popup-modal .hljs-attribute { color: #986801; }
    [data-theme="light"] #md-popup-modal .hljs-built_in { color: #c18401; }
    [data-theme="light"] #md-popup-modal .hljs-type { color: #c18401; }
    [data-theme="light"] #md-popup-modal .hljs-function { color: #4078f2; }
    [data-theme="light"] #md-popup-modal .hljs-title { color: #4078f2; }
    [data-theme="light"] #md-popup-modal .hljs-variable { color: #e45649; }
    [data-theme="light"] #md-popup-modal .hljs-literal { color: #0184bc; }
    [data-theme="light"] #md-popup-modal .hljs-meta { color: #4078f2; }
    [data-theme="light"] #md-popup-modal .hljs-params { color: #383a42; }
    [data-theme="light"] #md-popup-modal .hljs-selector-tag { color: #e45649; }
    [data-theme="light"] #md-popup-modal .hljs-selector-class { color: #986801; }
    [data-theme="light"] #md-popup-modal .hljs-property { color: #e45649; }
    [data-theme="light"] #md-popup-modal .hljs-regexp { color: #50a14f; }
  `
  document.head.appendChild(styleEl)

  // Build backdrop
  const backdrop = document.createElement('div')
  backdrop.id = 'md-popup-backdrop'
  backdrop.addEventListener('click', closeModal)
  document.body.appendChild(backdrop)

  // Build modal DOM
  const modal = document.createElement('div')
  modal.id = 'md-popup-modal'

  // Header
  const header = document.createElement('div')
  header.className = 'modal-header'

  // Header left
  const headerLeft = document.createElement('div')
  headerLeft.className = 'modal-header-left'
  const logo = document.createElement('div')
  logo.className = 'modal-logo'
  const logoIcon = document.createElement('span')
  logoIcon.className = 'material-symbols-outlined'
  logoIcon.textContent = 'code'
  const logoText = document.createElement('span')
  logoText.textContent = 'HTML Artifact'
  logo.appendChild(logoIcon)
  logo.appendChild(logoText)
  const langBadge = document.createElement('span')
  langBadge.className = 'modal-lang-badge'
  langBadge.textContent = language
  headerLeft.appendChild(logo)
  headerLeft.appendChild(langBadge)

  // Tab group
  const tabGroup = document.createElement('div')
  tabGroup.className = 'modal-tab-group'
  const modes = [
    { mode: 'split', icon: 'vertical_split', label: 'Split' },
    { mode: 'code', icon: 'code', label: 'Code' },
    { mode: 'preview', icon: 'visibility', label: 'Preview' },
  ]
  modes.forEach(({ mode, icon, label }) => {
    const btn = document.createElement('button')
    btn.className = `modal-tab-btn${mode === 'split' ? ' active' : ''}`
    btn.dataset.mode = mode
    const btnIcon = document.createElement('span')
    btnIcon.className = 'material-symbols-outlined'
    btnIcon.textContent = icon
    btn.appendChild(btnIcon)
    btn.appendChild(document.createTextNode(label))
    btn.addEventListener('click', () => setViewMode(mode))
    tabGroup.appendChild(btn)
  })

  // Header actions
  const headerActions = document.createElement('div')
  headerActions.className = 'modal-header-actions'

  // Copy button
  const copyBtn = document.createElement('button')
  copyBtn.className = 'modal-action-btn'
  const copyIcon = document.createElement('span')
  copyIcon.className = 'material-symbols-outlined'
  copyIcon.textContent = 'content_copy'
  copyBtn.appendChild(copyIcon)
  copyBtn.appendChild(document.createTextNode('Copy Code'))
  copyBtn.addEventListener('click', () => {
    navigator.clipboard.writeText(sourceCode).then(() => {
      showToast('Copied to clipboard!')
    })
  })

  // Download button
  const downloadBtn = document.createElement('button')
  downloadBtn.className = 'modal-action-btn'
  const downloadIcon = document.createElement('span')
  downloadIcon.className = 'material-symbols-outlined'
  downloadIcon.textContent = 'download'
  downloadBtn.appendChild(downloadIcon)
  downloadBtn.appendChild(document.createTextNode('Download'))
  downloadBtn.addEventListener('click', () => {
    const blob = new Blob([sourceCode], { type: 'text/html' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'artifact.html'
    a.click()
    URL.revokeObjectURL(url)
    showToast('Download started!')
  })

  // Close button
  const closeBtn = document.createElement('button')
  closeBtn.className = 'modal-close-btn'
  const closeIcon = document.createElement('span')
  closeIcon.className = 'material-symbols-outlined'
  closeIcon.textContent = 'close'
  closeBtn.appendChild(closeIcon)
  closeBtn.addEventListener('click', closeModal)

  headerActions.appendChild(copyBtn)
  headerActions.appendChild(downloadBtn)
  headerActions.appendChild(closeBtn)

  header.appendChild(headerLeft)
  header.appendChild(tabGroup)
  header.appendChild(headerActions)

  // Content area
  const content = document.createElement('div')
  content.className = 'modal-content'

  // Code pane
  const codePane = document.createElement('div')
  codePane.className = 'modal-pane modal-code-pane'
  codePane.id = 'md-modal-code-pane'
  const codePaneHeader = document.createElement('div')
  codePaneHeader.className = 'modal-pane-header'
  const codePaneTitle = document.createElement('span')
  codePaneTitle.textContent = 'Source Code'
  codePaneHeader.appendChild(codePaneTitle)
  const codePaneContent = document.createElement('div')
  codePaneContent.className = 'modal-pane-content'
  const pre = document.createElement('pre')
  const codeEl = document.createElement('code')
  codeEl.className = `hljs language-${language}`
  try {
    if (hljs.getLanguage(language)) {
      codeEl.innerHTML = hljs.highlight(sourceCode, { language, ignoreIllegals: true }).value
    } else {
      codeEl.innerHTML = hljs.highlightAuto(sourceCode).value
    }
  } catch {
    codeEl.textContent = sourceCode
  }
  pre.appendChild(codeEl)
  codePaneContent.appendChild(pre)
  codePane.appendChild(codePaneHeader)
  codePane.appendChild(codePaneContent)

  // Divider
  const divider = document.createElement('div')
  divider.className = 'modal-divider'
  divider.id = 'md-modal-divider'

  // Preview pane
  const previewPane = document.createElement('div')
  previewPane.className = 'modal-pane modal-preview-pane'
  previewPane.id = 'md-modal-preview-pane'
  const previewPaneHeader = document.createElement('div')
  previewPaneHeader.className = 'modal-pane-header'
  const previewPaneTitle = document.createElement('span')
  previewPaneTitle.textContent = 'Preview'
  previewPaneHeader.appendChild(previewPaneTitle)
  const previewPaneContent = document.createElement('div')
  previewPaneContent.className = 'modal-pane-content'
  const iframe = document.createElement('iframe')
  iframe.srcdoc = previewHtml
  iframe.sandbox.add('allow-scripts')
  iframe.title = 'HTML Preview'
  previewPaneContent.appendChild(iframe)
  previewPane.appendChild(previewPaneHeader)
  previewPane.appendChild(previewPaneContent)

  content.appendChild(codePane)
  content.appendChild(divider)
  content.appendChild(previewPane)

  // Toast
  const toast = document.createElement('div')
  toast.className = 'modal-toast'
  toast.id = 'md-modal-toast'

  modal.appendChild(header)
  modal.appendChild(content)
  modal.appendChild(toast)

  // Resize handles
  const resizeDirs = ['n', 's', 'e', 'w', 'ne', 'nw', 'se', 'sw']
  resizeDirs.forEach(dir => {
    const handle = document.createElement('div')
    handle.className = `resize-handle rh-${dir}`
    handle.addEventListener('mousedown', (e) => startResize(dir, e))
    modal.appendChild(handle)
  })

  document.body.appendChild(modal)

  // ---- Initialize position for drag/resize ----
  const rect = modal.getBoundingClientRect()
  let modalX = rect.left
  let modalY = rect.top
  let modalW = rect.width
  let modalH = rect.height
  modal.style.top = modalY + 'px'
  modal.style.left = modalX + 'px'
  modal.style.width = modalW + 'px'
  modal.style.height = modalH + 'px'
  modal.style.transform = 'none'
  modal.style.animation = 'none'

  // ---- Drag logic ----
  let isDragging = false
  let dragStartX = 0
  let dragStartY = 0

  header.addEventListener('mousedown', (e: MouseEvent) => {
    // Don't drag if clicking on buttons/tabs
    if ((e.target as HTMLElement).closest('button')) return
    isDragging = true
    dragStartX = e.clientX - modalX
    dragStartY = e.clientY - modalY
    modal.classList.add('dragging')
    e.preventDefault()
  })

  // ---- Resize logic ----
  let isResizing = false
  let resizeDir = ''
  let resizeStartX = 0
  let resizeStartY = 0
  let resizeStartW = 0
  let resizeStartH = 0
  let resizeStartLeft = 0
  let resizeStartTop = 0

  function startResize(dir: string, e: MouseEvent) {
    isResizing = true
    resizeDir = dir
    resizeStartX = e.clientX
    resizeStartY = e.clientY
    resizeStartW = modalW
    resizeStartH = modalH
    resizeStartLeft = modalX
    resizeStartTop = modalY
    modal.classList.add('resizing')
    e.preventDefault()
    e.stopPropagation()
  }

  function onMouseMove(e: MouseEvent) {
    if (isDragging) {
      modalX = e.clientX - dragStartX
      modalY = e.clientY - dragStartY
      modalX = Math.max(0, Math.min(window.innerWidth - 100, modalX))
      modalY = Math.max(0, Math.min(window.innerHeight - 50, modalY))
      modal.style.left = modalX + 'px'
      modal.style.top = modalY + 'px'
    }
    if (isResizing) {
      const dx = e.clientX - resizeStartX
      const dy = e.clientY - resizeStartY
      const minW = 400
      const minH = 300

      if (resizeDir.includes('e')) {
        modalW = Math.max(minW, resizeStartW + dx)
      }
      if (resizeDir.includes('w')) {
        const newW = Math.max(minW, resizeStartW - dx)
        modalX = resizeStartLeft + (resizeStartW - newW)
        modalW = newW
      }
      if (resizeDir.includes('s')) {
        modalH = Math.max(minH, resizeStartH + dy)
      }
      if (resizeDir.includes('n')) {
        const newH = Math.max(minH, resizeStartH - dy)
        modalY = resizeStartTop + (resizeStartH - newH)
        modalH = newH
      }
      modal.style.left = modalX + 'px'
      modal.style.top = modalY + 'px'
      modal.style.width = modalW + 'px'
      modal.style.height = modalH + 'px'
    }
  }

  function onMouseUp() {
    if (isDragging || isResizing) {
      isDragging = false
      isResizing = false
      modal.classList.remove('dragging', 'resizing')
    }
  }

  document.addEventListener('mousemove', onMouseMove)
  document.addEventListener('mouseup', onMouseUp)

  // View mode switching
  function setViewMode(mode: string) {
    const tabs = tabGroup.querySelectorAll('.modal-tab-btn')
    tabs.forEach(btn => {
      const el = btn as HTMLElement
      el.classList.toggle('active', el.dataset.mode === mode)
    })
    switch (mode) {
      case 'split':
        codePane.classList.remove('hidden')
        previewPane.classList.remove('hidden')
        divider.style.display = 'block'
        break
      case 'code':
        codePane.classList.remove('hidden')
        previewPane.classList.add('hidden')
        divider.style.display = 'none'
        break
      case 'preview':
        codePane.classList.add('hidden')
        previewPane.classList.remove('hidden')
        divider.style.display = 'none'
        break
    }
  }

  // Toast notification
  function showToast(message: string) {
    toast.textContent = message
    toast.classList.add('show')
    setTimeout(() => toast.classList.remove('show'), 2000)
  }

  // Close modal
  function closeModal() {
    modal.style.opacity = '0'
    modal.style.transform = 'scale(0.95)'
    modal.style.transition = 'opacity 0.15s ease, transform 0.15s ease'
    backdrop.style.opacity = '0'
    backdrop.style.transition = 'opacity 0.15s ease'
    setTimeout(() => {
      modal.remove()
      backdrop.remove()
      styleEl.remove()
      document.removeEventListener('keydown', handleKeyDown)
      document.removeEventListener('mousemove', onMouseMove)
      document.removeEventListener('mouseup', onMouseUp)
    }, 150)
  }

  // Keyboard handler
  function handleKeyDown(e: KeyboardEvent) {
    if (e.key === 'Escape') {
      closeModal()
    }
  }
  document.addEventListener('keydown', handleKeyDown)
}

// Create modal overlay for diagram (split: SVG preview + source code)
function createDiagramModal(svgHtml: string, sourceCode: string, diagramType: string) {
  // Remove any existing modal
  const existingModal = document.getElementById('md-diagram-modal')
  if (existingModal) existingModal.remove()
  const existingBackdrop = document.getElementById('md-diagram-backdrop')
  if (existingBackdrop) existingBackdrop.remove()
  const existingStyle = document.getElementById('md-diagram-modal-style')
  if (existingStyle) existingStyle.remove()

  // Reuse the same styles as HTML modal (already injected or create new)
  const styleEl = document.createElement('style')
  styleEl.id = 'md-diagram-modal-style'
  styleEl.textContent = `
    #md-diagram-backdrop {
      position: fixed;
      top: 0; left: 0; right: 0; bottom: 0;
      z-index: 99998;
      background: rgba(0, 0, 0, 0.6);
      animation: mdBackdropFadeIn 0.2s ease;
    }
    @keyframes mdBackdropFadeIn { from { opacity: 0; } to { opacity: 1; } }
    #md-diagram-modal {
      position: fixed;
      top: 50%; left: 50%;
      transform: translate(-50%, -50%);
      width: 90vw; height: 85vh; max-width: 1400px;
      z-index: 99999;
      display: flex; flex-direction: column;
      background: var(--bg-main);
      border: 1px solid var(--c-border);
      border-radius: 12px;
      box-shadow: 0 25px 60px rgba(0, 0, 0, 0.5), 0 0 0 1px var(--c-primary-dim);
      overflow: hidden;
      animation: mdModalPopIn 0.25s cubic-bezier(0.34, 1.56, 0.64, 1);
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
      color: var(--c-text-main);
    }
    @keyframes mdModalPopIn { from { opacity: 0; transform: translate(-50%, -50%) scale(0.92); } to { opacity: 1; transform: translate(-50%, -50%) scale(1); } }
    #md-diagram-modal .modal-header {
      display: flex; justify-content: space-between; align-items: center;
      padding: 12px 20px; background: var(--bg-panel); border-bottom: 1px solid var(--c-border);
    }
    #md-diagram-modal .modal-header-left { display: flex; align-items: center; gap: 12px; }
    #md-diagram-modal .modal-logo { display: flex; align-items: center; gap: 8px; font-weight: 600; color: var(--c-primary); }
    #md-diagram-modal .modal-logo .material-symbols-outlined { font-size: 24px; }
    #md-diagram-modal .modal-lang-badge { padding: 4px 10px; background: var(--c-primary-dim); color: var(--c-primary); font-size: 0.75rem; font-weight: 600; text-transform: uppercase; border-radius: 4px; }
    #md-diagram-modal .modal-tab-group { display: flex; gap: 4px; padding: 4px; background: var(--c-primary-dim); border-radius: 8px; }
    #md-diagram-modal .modal-tab-btn { display: flex; align-items: center; gap: 6px; padding: 8px 16px; background: transparent; border: none; color: var(--c-text-muted); font-size: 0.85rem; cursor: pointer; border-radius: 6px; transition: all 0.2s ease; font-family: inherit; }
    #md-diagram-modal .modal-tab-btn:hover { color: var(--c-text-main); background: var(--c-border); }
    #md-diagram-modal .modal-tab-btn.active { color: var(--c-primary); background: var(--c-primary-dim); }
    #md-diagram-modal .modal-tab-btn .material-symbols-outlined { font-size: 18px; }
    #md-diagram-modal .modal-header-actions { display: flex; gap: 8px; }
    #md-diagram-modal .modal-action-btn { display: flex; align-items: center; gap: 6px; padding: 8px 14px; background: transparent; border: 1px solid var(--c-border); color: var(--c-text-main); font-size: 0.85rem; cursor: pointer; border-radius: 6px; transition: all 0.2s ease; font-family: inherit; }
    #md-diagram-modal .modal-action-btn:hover { background: var(--c-primary-dim); border-color: var(--c-primary); }
    #md-diagram-modal .modal-action-btn .material-symbols-outlined { font-size: 18px; }
    #md-diagram-modal .modal-close-btn { display: flex; align-items: center; justify-content: center; width: 36px; height: 36px; background: transparent; border: 1px solid var(--c-border); color: var(--c-text-main); cursor: pointer; border-radius: 6px; transition: all 0.2s ease; }
    #md-diagram-modal .modal-close-btn:hover { background: rgba(255, 59, 59, 0.2); border-color: rgba(255, 59, 59, 0.4); color: var(--c-alert); }
    #md-diagram-modal .modal-close-btn .material-symbols-outlined { font-size: 22px; }
    #md-diagram-modal .modal-content { flex: 1; display: flex; overflow: hidden; }
    #md-diagram-modal .modal-pane { flex: 1; display: flex; flex-direction: column; overflow: hidden; }
    #md-diagram-modal .modal-pane.hidden { display: none; }
    #md-diagram-modal .modal-pane-header { display: flex; justify-content: space-between; align-items: center; padding: 10px 16px; background: var(--bg-panel); border-bottom: 1px solid var(--c-border); font-size: 0.8rem; color: var(--c-text-muted); text-transform: uppercase; letter-spacing: 0.05em; }
    #md-diagram-modal .modal-pane-content { flex: 1; overflow: auto; }
    #md-diagram-modal .modal-code-pane .modal-pane-content { background: var(--bg-card); }
    #md-diagram-modal .modal-code-pane pre { margin: 0; padding: 16px; font-family: 'Fira Code', 'JetBrains Mono', Consolas, monospace; font-size: 0.9rem; line-height: 1.6; white-space: pre-wrap; word-break: break-all; color: var(--c-text-main); }
    #md-diagram-modal .modal-preview-pane .modal-pane-content { background: var(--bg-card); display: flex; align-items: center; justify-content: center; padding: 24px; }
    #md-diagram-modal .modal-preview-pane .modal-pane-content svg { max-width: 100%; max-height: 100%; height: auto; }
    #md-diagram-modal .modal-divider { width: 1px; background: var(--c-border); }
    #md-diagram-modal .modal-toast { position: fixed; bottom: 20px; left: 50%; transform: translateX(-50%); padding: 12px 24px; background: var(--c-primary); color: var(--bg-main); font-weight: 500; border-radius: 8px; opacity: 0; transition: opacity 0.3s ease; pointer-events: none; z-index: 100000; }
    #md-diagram-modal .modal-toast.show { opacity: 1; }
  `
  document.head.appendChild(styleEl)

  // Build backdrop
  const backdrop = document.createElement('div')
  backdrop.id = 'md-diagram-backdrop'
  backdrop.addEventListener('click', closeModal)
  document.body.appendChild(backdrop)

  // Build modal DOM
  const modal = document.createElement('div')
  modal.id = 'md-diagram-modal'

  // Header
  const header = document.createElement('div')
  header.className = 'modal-header'

  // Header left
  const headerLeft = document.createElement('div')
  headerLeft.className = 'modal-header-left'
  const logo = document.createElement('div')
  logo.className = 'modal-logo'
  const logoIcon = document.createElement('span')
  logoIcon.className = 'material-symbols-outlined'
  logoIcon.textContent = diagramType === 'mermaid' ? 'schema' : 'account_tree'
  const logoText = document.createElement('span')
  logoText.textContent = diagramType === 'mermaid' ? 'Mermaid Diagram' : 'PlantUML Diagram'
  logo.appendChild(logoIcon)
  logo.appendChild(logoText)
  const langBadge = document.createElement('span')
  langBadge.className = 'modal-lang-badge'
  langBadge.textContent = diagramType
  headerLeft.appendChild(logo)
  headerLeft.appendChild(langBadge)

  // Tab group
  const tabGroup = document.createElement('div')
  tabGroup.className = 'modal-tab-group'
  const modes = [
    { mode: 'split', icon: 'vertical_split', label: 'Split' },
    { mode: 'preview', icon: 'visibility', label: 'Preview' },
    { mode: 'code', icon: 'code', label: 'Code' },
  ]
  modes.forEach(({ mode, icon, label }) => {
    const btn = document.createElement('button')
    btn.className = `modal-tab-btn${mode === 'split' ? ' active' : ''}`
    btn.dataset.mode = mode
    const btnIcon = document.createElement('span')
    btnIcon.className = 'material-symbols-outlined'
    btnIcon.textContent = icon
    btn.appendChild(btnIcon)
    btn.appendChild(document.createTextNode(label))
    btn.addEventListener('click', () => setViewMode(mode))
    tabGroup.appendChild(btn)
  })

  // Header actions
  const headerActions = document.createElement('div')
  headerActions.className = 'modal-header-actions'

  // Copy button
  const copyBtn = document.createElement('button')
  copyBtn.className = 'modal-action-btn'
  const copyIcon = document.createElement('span')
  copyIcon.className = 'material-symbols-outlined'
  copyIcon.textContent = 'content_copy'
  copyBtn.appendChild(copyIcon)
  copyBtn.appendChild(document.createTextNode('Copy Code'))
  copyBtn.addEventListener('click', () => {
    navigator.clipboard.writeText(sourceCode).then(() => showToast('Copied to clipboard!'))
  })

  // Download SVG button
  const downloadSvgBtn = document.createElement('button')
  downloadSvgBtn.className = 'modal-action-btn'
  const downloadSvgIcon = document.createElement('span')
  downloadSvgIcon.className = 'material-symbols-outlined'
  downloadSvgIcon.textContent = 'download'
  downloadSvgBtn.appendChild(downloadSvgIcon)
  downloadSvgBtn.appendChild(document.createTextNode('Download SVG'))
  downloadSvgBtn.addEventListener('click', () => {
    if (svgHtml) {
      // Get current theme for background color
      const isDarkTheme = document.documentElement.getAttribute('data-theme') !== 'light'
      const bgColor = isDarkTheme ? '#1e1e2e' : '#ffffff'

      // Parse SVG and add background
      const parser = new DOMParser()
      const svgDoc = parser.parseFromString(svgHtml, 'image/svg+xml')
      const svgEl = svgDoc.querySelector('svg')

      if (svgEl) {
        // Add or update style for background
        const existingStyle = svgEl.querySelector('style')
        const bgStyle = `svg { background-color: ${bgColor}; } `
        if (existingStyle) {
          existingStyle.textContent = bgStyle + (existingStyle.textContent || '')
        } else {
          const newStyle = svgDoc.createElementNS('http://www.w3.org/2000/svg', 'style')
          newStyle.textContent = bgStyle
          svgEl.insertBefore(newStyle, svgEl.firstChild)
        }
      }

      const serializer = new XMLSerializer()
      const modifiedSvgHtml = svgEl ? serializer.serializeToString(svgEl) : svgHtml

      const blob = new Blob([modifiedSvgHtml], { type: 'image/svg+xml' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `${diagramType}-diagram.svg`
      a.click()
      URL.revokeObjectURL(url)
      showToast('Download started!')
    }
  })

  // Download PNG button
  const downloadPngBtn = document.createElement('button')
  downloadPngBtn.className = 'modal-action-btn'
  const downloadPngIcon = document.createElement('span')
  downloadPngIcon.className = 'material-symbols-outlined'
  downloadPngIcon.textContent = 'image'
  downloadPngBtn.appendChild(downloadPngIcon)
  downloadPngBtn.appendChild(document.createTextNode('Download PNG'))
  downloadPngBtn.addEventListener('click', () => {
    if (svgHtml) {
      // Get current theme for background color
      const isDarkTheme = document.documentElement.getAttribute('data-theme') !== 'light'
      const bgColor = isDarkTheme ? '#1e1e2e' : '#ffffff'

      // Parse SVG to get proper dimensions
      const parser = new DOMParser()
      const svgDoc = parser.parseFromString(svgHtml, 'image/svg+xml')
      const svgEl = svgDoc.querySelector('svg')

      let width = 800 // fallback
      let height = 600 // fallback

      if (svgEl) {
        // Try to get dimensions from width/height attributes
        const svgWidth = svgEl.getAttribute('width')
        const svgHeight = svgEl.getAttribute('height')

        if (svgWidth && svgHeight) {
          width = parseFloat(svgWidth) || width
          height = parseFloat(svgHeight) || height
        } else {
          // Try viewBox
          const viewBox = svgEl.getAttribute('viewBox')
          if (viewBox) {
            const parts = viewBox.split(/[\s,]+/)
            if (parts.length >= 4) {
              width = parseFloat(parts[2]) || width
              height = parseFloat(parts[3]) || height
            }
          }
        }

        // Ensure SVG has explicit dimensions for proper rendering
        if (!svgEl.getAttribute('width')) {
          svgEl.setAttribute('width', String(width))
        }
        if (!svgEl.getAttribute('height')) {
          svgEl.setAttribute('height', String(height))
        }
      }

      // Serialize the modified SVG
      const serializer = new XMLSerializer()
      const modifiedSvgHtml = svgEl ? serializer.serializeToString(svgEl) : svgHtml

      // Convert SVG to PNG using canvas
      const svgBlob = new Blob([modifiedSvgHtml], { type: 'image/svg+xml;charset=utf-8' })
      const url = URL.createObjectURL(svgBlob)
      const img = new Image()

      img.onload = () => {
        const canvas = document.createElement('canvas')
        const scale = 2 // Higher resolution

        // Use parsed dimensions or image natural dimensions
        const finalWidth = img.naturalWidth || img.width || width
        const finalHeight = img.naturalHeight || img.height || height

        canvas.width = finalWidth * scale
        canvas.height = finalHeight * scale
        const ctx = canvas.getContext('2d')
        if (ctx) {
          ctx.fillStyle = bgColor
          ctx.fillRect(0, 0, canvas.width, canvas.height)
          ctx.scale(scale, scale)
          ctx.drawImage(img, 0, 0, finalWidth, finalHeight)
          canvas.toBlob((blob) => {
            if (blob) {
              const pngUrl = URL.createObjectURL(blob)
              const a = document.createElement('a')
              a.href = pngUrl
              a.download = `${diagramType}-diagram.png`
              a.click()
              URL.revokeObjectURL(pngUrl)
              showToast('Download started!')
            }
          }, 'image/png')
        }
        URL.revokeObjectURL(url)
      }

      img.onerror = () => {
        console.error('Failed to load SVG for PNG conversion')
        URL.revokeObjectURL(url)
        showToast('Failed to convert to PNG')
      }

      img.src = url
    }
  })

  // Close button
  const closeBtn = document.createElement('button')
  closeBtn.className = 'modal-close-btn'
  const closeIcon = document.createElement('span')
  closeIcon.className = 'material-symbols-outlined'
  closeIcon.textContent = 'close'
  closeBtn.appendChild(closeIcon)
  closeBtn.addEventListener('click', closeModal)

  headerActions.appendChild(copyBtn)
  headerActions.appendChild(downloadSvgBtn)
  headerActions.appendChild(downloadPngBtn)
  headerActions.appendChild(closeBtn)

  header.appendChild(headerLeft)
  header.appendChild(tabGroup)
  header.appendChild(headerActions)

  // Content area
  const content = document.createElement('div')
  content.className = 'modal-content'

  // Preview pane (left for diagram)
  const previewPane = document.createElement('div')
  previewPane.className = 'modal-pane modal-preview-pane'
  previewPane.id = 'md-diagram-preview-pane'
  const previewPaneHeader = document.createElement('div')
  previewPaneHeader.className = 'modal-pane-header'
  const previewPaneTitle = document.createElement('span')
  previewPaneTitle.textContent = 'Preview'
  previewPaneHeader.appendChild(previewPaneTitle)
  const previewPaneContent = document.createElement('div')
  previewPaneContent.className = 'modal-pane-content'
  previewPaneContent.innerHTML = svgHtml || '<div style="color: var(--c-text-muted);">No diagram available</div>'
  previewPane.appendChild(previewPaneHeader)
  previewPane.appendChild(previewPaneContent)

  // Divider
  const divider = document.createElement('div')
  divider.className = 'modal-divider'
  divider.id = 'md-diagram-divider'

  // Code pane
  const codePane = document.createElement('div')
  codePane.className = 'modal-pane modal-code-pane'
  codePane.id = 'md-diagram-code-pane'
  const codePaneHeader = document.createElement('div')
  codePaneHeader.className = 'modal-pane-header'
  const codePaneTitle = document.createElement('span')
  codePaneTitle.textContent = 'Source Code'
  codePaneHeader.appendChild(codePaneTitle)
  const codePaneContent = document.createElement('div')
  codePaneContent.className = 'modal-pane-content'
  const pre = document.createElement('pre')
  pre.textContent = sourceCode
  codePaneContent.appendChild(pre)
  codePane.appendChild(codePaneHeader)
  codePane.appendChild(codePaneContent)

  content.appendChild(previewPane)
  content.appendChild(divider)
  content.appendChild(codePane)

  // Toast
  const toast = document.createElement('div')
  toast.className = 'modal-toast'
  toast.id = 'md-diagram-toast'

  modal.appendChild(header)
  modal.appendChild(content)
  modal.appendChild(toast)
  document.body.appendChild(modal)

  // Add zoom and pan functionality to preview pane
  let modalScale = 1
  let modalTranslateX = 0
  let modalTranslateY = 0
  let modalIsDragging = false
  let modalDragStartX = 0
  let modalDragStartY = 0

  const svgContainer = previewPaneContent.querySelector('svg') as SVGElement
  if (svgContainer) {
    // Add hint text
    const hint = document.createElement('div')
    hint.className = 'modal-zoom-hint'
    hint.textContent = '拖拽移动 | Ctrl+滚轮缩放 | 双击重置'
    previewPaneHeader.appendChild(hint)

    // Ctrl+Wheel zoom
    previewPaneContent.addEventListener('wheel', (e) => {
      if (!e.ctrlKey) return
      e.preventDefault()

      const delta = e.deltaY > 0 ? -0.1 : 0.1
      modalScale = Math.max(0.2, Math.min(5, modalScale + delta))
      svgContainer.style.transform = `translate(${modalTranslateX}px, ${modalTranslateY}px) scale(${modalScale})`

      // Show zoom indicator
      showToast(`${Math.round(modalScale * 100)}%`)
    }, { passive: false })

    // Double-click reset
    previewPaneContent.addEventListener('dblclick', () => {
      modalScale = 1
      modalTranslateX = 0
      modalTranslateY = 0
      svgContainer.style.transform = ''
      showToast('100%')
    })

    // Drag to pan
    previewPaneContent.addEventListener('mousedown', (e) => {
      if ((e.target as HTMLElement).closest('button')) return
      modalIsDragging = true
      modalDragStartX = e.clientX - modalTranslateX
      modalDragStartY = e.clientY - modalTranslateY
      previewPaneContent.style.cursor = 'grabbing'
      e.preventDefault()
    })

    previewPaneContent.addEventListener('mousemove', (e) => {
      if (!modalIsDragging) return
      modalTranslateX = e.clientX - modalDragStartX
      modalTranslateY = e.clientY - modalDragStartY
      svgContainer.style.transform = `translate(${modalTranslateX}px, ${modalTranslateY}px) scale(${modalScale})`
    })

    previewPaneContent.addEventListener('mouseup', () => {
      modalIsDragging = false
      previewPaneContent.style.cursor = 'grab'
    })

    previewPaneContent.addEventListener('mouseleave', () => {
      modalIsDragging = false
      previewPaneContent.style.cursor = 'grab'
    })

    previewPaneContent.style.cursor = 'grab'
    previewPaneContent.style.overflow = 'hidden'
  }

  // View mode switching
  function setViewMode(mode: string) {
    const tabs = tabGroup.querySelectorAll('.modal-tab-btn')
    tabs.forEach(btn => {
      const el = btn as HTMLElement
      el.classList.toggle('active', el.dataset.mode === mode)
    })
    switch (mode) {
      case 'split':
        previewPane.classList.remove('hidden')
        codePane.classList.remove('hidden')
        divider.style.display = 'block'
        break
      case 'preview':
        previewPane.classList.remove('hidden')
        codePane.classList.add('hidden')
        divider.style.display = 'none'
        break
      case 'code':
        previewPane.classList.add('hidden')
        codePane.classList.remove('hidden')
        divider.style.display = 'none'
        break
    }
  }

  // Toast notification
  function showToast(message: string) {
    toast.textContent = message
    toast.classList.add('show')
    setTimeout(() => toast.classList.remove('show'), 2000)
  }

  // Close modal
  function closeModal() {
    modal.style.opacity = '0'
    modal.style.transform = 'scale(0.95)'
    modal.style.transition = 'opacity 0.15s ease, transform 0.15s ease'
    backdrop.style.opacity = '0'
    backdrop.style.transition = 'opacity 0.15s ease'
    setTimeout(() => {
      modal.remove()
      backdrop.remove()
      styleEl.remove()
      document.removeEventListener('keydown', handleKeyDown)
    }, 150)
  }

  // Keyboard handler
  function handleKeyDown(e: KeyboardEvent) {
    if (e.key === 'Escape') {
      closeModal()
    }
  }
  document.addEventListener('keydown', handleKeyDown)
}

// ==================== Event Handlers ====================

function handleClick(e: MouseEvent) {
  const target = e.target as HTMLElement

  // Tab button click (HTML preview/code toggle)
  const tabBtn = target.closest('.tab-btn') as HTMLElement
  if (tabBtn) {
    e.preventDefault()
    const tab = tabBtn.dataset.tab
    const targetId = tabBtn.dataset.target
    if (!tab || !targetId) return

    const wrapper = tabBtn.closest('.html-artifact-wrapper')
    if (!wrapper) return

    // Update active tab button
    wrapper.querySelectorAll('.tab-btn').forEach(btn => btn.classList.remove('active'))
    tabBtn.classList.add('active')

    // Toggle panes
    const previewPane = document.getElementById(`${targetId}-preview`)
    const codePane = document.getElementById(`${targetId}-code`)
    if (previewPane && codePane) {
      if (tab === 'preview') {
        previewPane.style.display = 'block'
        codePane.style.display = 'none'
      } else {
        previewPane.style.display = 'none'
        codePane.style.display = 'block'
      }
    }
    return
  }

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

  // Popup button click (open HTML in modal overlay)
  const popupBtn = target.closest('.popup-btn') as HTMLElement
  if (popupBtn) {
    e.preventDefault()
    const htmlData = popupBtn.dataset.html
    const codeData = popupBtn.dataset.code
    const langData = popupBtn.dataset.lang || 'html'

    if (htmlData && codeData) {
      const decodedHtml = htmlData
        .replace(/&lt;/g, '<')
        .replace(/&gt;/g, '>')
        .replace(/&quot;/g, '"')
        .replace(/&#39;/g, "'")
        .replace(/&amp;/g, '&')

      const decodedCode = codeData
        .replace(/&lt;/g, '<')
        .replace(/&gt;/g, '>')
        .replace(/&quot;/g, '"')
        .replace(/&#39;/g, "'")
        .replace(/&amp;/g, '&')

      createModalOverlay(decodedHtml, decodedCode, langData)
    }
    return
  }

  // Diagram copy source button
  const copyDiagramBtn = target.closest('.copy-diagram-btn') as HTMLElement
  if (copyDiagramBtn) {
    e.preventDefault()
    const code = copyDiagramBtn.dataset.code
    if (code) {
      const decoded = code.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&')
      navigator.clipboard.writeText(decoded).then(() => {
        const icon = copyDiagramBtn.querySelector('.material-symbols-outlined')
        if (icon) {
          const original = icon.textContent
          icon.textContent = 'check'
          setTimeout(() => { icon.textContent = original || 'content_copy' }, 2000)
        }
      })
    }
    return
  }

  // Diagram download SVG button
  const downloadDiagramBtn = target.closest('.download-diagram-btn') as HTMLElement
  if (downloadDiagramBtn) {
    e.preventDefault()
    const diagramId = downloadDiagramBtn.dataset.diagramId
    const filename = downloadDiagramBtn.dataset.filename || 'diagram'
    if (diagramId) {
      const diagramEl = document.getElementById(diagramId)
      if (diagramEl) {
        const svgEl = diagramEl.querySelector('svg')
        if (svgEl) {
          // Get current theme for background color
          const isDarkTheme = document.documentElement.getAttribute('data-theme') !== 'light'
          const bgColor = isDarkTheme ? '#1e1e2e' : '#ffffff'

          // Clone SVG to avoid modifying the original
          const svgClone = svgEl.cloneNode(true) as SVGSVGElement

          // Add background style to cloned SVG
          const bgStyle = `svg { background-color: ${bgColor}; } `
          const existingStyle = svgClone.querySelector('style')
          if (existingStyle) {
            existingStyle.textContent = bgStyle + (existingStyle.textContent || '')
          } else {
            const newStyle = document.createElementNS('http://www.w3.org/2000/svg', 'style')
            newStyle.textContent = bgStyle
            svgClone.insertBefore(newStyle, svgClone.firstChild)
          }

          const svgData = new XMLSerializer().serializeToString(svgClone)
          const blob = new Blob([svgData], { type: 'image/svg+xml' })
          const url = URL.createObjectURL(blob)
          const a = document.createElement('a')
          a.href = url
          a.download = `${filename}.svg`
          a.click()
          URL.revokeObjectURL(url)
        }
      }
    }
    return
  }

  // Diagram popup button (split view)
  const popupDiagramBtn = target.closest('.popup-diagram-btn') as HTMLElement
  if (popupDiagramBtn) {
    e.preventDefault()
    const codeData = popupDiagramBtn.dataset.code
    const diagramId = popupDiagramBtn.dataset.diagramId
    const diagramType = popupDiagramBtn.dataset.diagramType || 'diagram'
    if (codeData && diagramId) {
      const decodedCode = codeData.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&')
      const diagramEl = document.getElementById(diagramId)
      let svgHtml = ''
      if (diagramEl) {
        const svgEl = diagramEl.querySelector('svg')
        if (svgEl) {
          svgHtml = new XMLSerializer().serializeToString(svgEl)
        }
      }
      createDiagramModal(svgHtml, decodedCode, diagramType)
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

  // JSON tree toggle click
  const toggleRow = target.closest('.jt-toggle-row') as HTMLElement
  if (toggleRow) {
    e.preventDefault()
    const node = toggleRow.closest('.jt-node')
    if (node) {
      node.classList.toggle('jt-collapsed')
      const arrow = toggleRow.querySelector('.jt-arrow')
      if (arrow) {
        arrow.textContent = node.classList.contains('jt-collapsed') ? '▶' : '▼'
      }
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

/* ==================== 电子单词书词卡 ==================== */
.markdown-renderer :deep(.wordcard) {
  position: relative;
  margin: 0.8em 0;
  padding: 12px 40px 14px 14px;
  border: 1px solid var(--c-border);
  border-left: 3px solid var(--c-primary);
  border-radius: 10px;
  background: var(--bg-panel);
}

.markdown-renderer :deep(.wc-head) {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px;
}

.markdown-renderer :deep(.wc-word) {
  font-size: 1.12em;
  font-weight: 700;
  color: var(--c-text-main);
  letter-spacing: 0.01em;
}

.markdown-renderer :deep(.wc-phonetic) {
  font-family: 'Consolas', 'Menlo', monospace;
  font-size: 0.85em;
  color: var(--c-text-muted);
}

.markdown-renderer :deep(.wc-tag) {
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 0.72em;
  color: var(--c-primary);
  background: var(--c-primary-soft);
  border: 1px solid var(--c-primary-dim);
  white-space: nowrap;
}

.markdown-renderer :deep(.wc-spacer) {
  flex: 1;
}

.markdown-renderer :deep(.wc-copy) {
  position: absolute;
  top: 8px;
  right: 8px;
  width: 24px;
  height: 24px;
  opacity: 0.45;
}

.markdown-renderer :deep(.wc-copy:hover) {
  opacity: 1;
}

.markdown-renderer :deep(.wc-copy .material-symbols-outlined) {
  font-size: 15px;
}

.markdown-renderer :deep(.wc-senses) {
  margin: 8px 0 0 0;
  padding-left: 1.2em;
}

.markdown-renderer :deep(.wc-sense) {
  margin: 3px 0;
  line-height: 1.6;
}

.markdown-renderer :deep(.wc-pos) {
  display: inline-block;
  margin-right: 6px;
  font-style: italic;
  font-size: 0.85em;
  color: var(--c-secondary);
}

.markdown-renderer :deep(.wc-note) {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  margin-top: 9px;
  padding: 7px 9px;
  border-radius: 7px;
  font-size: 0.88em;
  line-height: 1.6;
  color: var(--c-text-main);
  background: rgba(127, 127, 127, 0.08);
}

.markdown-renderer :deep(.wc-note .material-symbols-outlined) {
  font-size: 15px;
  line-height: 1.5;
  color: var(--c-primary);
}

.markdown-renderer :deep(.wc-example) {
  margin-top: 9px;
  padding-left: 9px;
  border-left: 2px solid var(--c-border);
}

.markdown-renderer :deep(.wc-ex-en) {
  font-size: 0.9em;
  line-height: 1.6;
  color: var(--c-text-main);
}

.markdown-renderer :deep(.wc-ex-zh) {
  margin-top: 2px;
  font-size: 0.85em;
  line-height: 1.6;
  color: var(--c-text-muted);
}

.markdown-renderer :deep(.wc-related) {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 10px;
  padding-top: 9px;
  border-top: 1px dashed var(--c-border);
}

.markdown-renderer :deep(.wc-chip) {
  padding: 2px 8px;
  border: 1px solid var(--c-border);
  border-radius: 6px;
  font-size: 0.78em;
  color: var(--c-text-muted);
}

.markdown-renderer :deep(.wordcard-raw) {
  margin: 0.8em 0;
  padding: 10px 12px;
  border: 1px dashed var(--c-border);
  border-radius: 8px;
  font-size: 0.85em;
  white-space: pre-wrap;
  color: var(--c-text-muted);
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

/* HTML Artifact wrapper */
.markdown-renderer :deep(.html-artifact-wrapper) {
  border-color: var(--c-primary-dim, rgba(0, 242, 255, 0.3));
}

.markdown-renderer :deep(.code-header-actions) {
  display: flex;
  align-items: center;
  gap: 4px;
}

.markdown-renderer :deep(.tab-btn) {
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

.markdown-renderer :deep(.tab-btn:hover) {
  color: var(--c-primary);
  background: rgba(0, 242, 255, 0.15);
}

.markdown-renderer :deep(.tab-btn.active) {
  color: var(--c-primary);
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.2));
}

.markdown-renderer :deep(.tab-btn .material-symbols-outlined) {
  font-size: 18px;
}

/* HTML Preview pane */
.markdown-renderer :deep(.html-preview-pane) {
  background: #fff;
  min-height: 200px;
  max-height: 600px;
  overflow: hidden;
}

.markdown-renderer :deep(.html-preview-iframe) {
  width: 100%;
  height: 420px;
  border: none;
  background: #fff;
}

.markdown-renderer :deep(.html-code-pane) {
  max-height: 400px;
  overflow: auto;
}

/* Popup button */
.markdown-renderer :deep(.popup-btn) {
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

.markdown-renderer :deep(.popup-btn:hover) {
  color: var(--c-primary);
  background: rgba(0, 242, 255, 0.15);
}

.markdown-renderer :deep(.popup-btn .material-symbols-outlined) {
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

/* Math blocks - clean styling without background */
.markdown-renderer :deep(.math-block) {
  margin: 1em 0;
  padding: 0.5em 0;
  overflow-x: auto;
  overflow-y: hidden;
  text-align: center;
}

.markdown-renderer :deep(.math-block .katex-display) {
  margin: 0;
  padding: 0;
}

.markdown-renderer :deep(.math-block .katex) {
  font-size: 1.15em;
  color: var(--c-text-main);
}

.markdown-renderer :deep(.math-inline) {
  padding: 0 0.1em;
}

.markdown-renderer :deep(.math-inline .katex) {
  font-size: 1.05em;
  color: var(--c-text-main);
}

.markdown-renderer :deep(.math-error) {
  color: #ff6b6b;
  font-family: 'Fira Code', monospace;
  font-size: 0.85em;
  background: rgba(255, 107, 107, 0.1);
  padding: 0.3em 0.6em;
  border-radius: 4px;
  border: 1px solid rgba(255, 107, 107, 0.2);
}

/* KaTeX specific styles */
.markdown-renderer :deep(.katex) {
  font-family: KaTeX_Main, 'Times New Roman', serif;
  text-rendering: auto;
}

.markdown-renderer :deep(.katex-display) {
  margin: 0;
  overflow-x: auto;
  overflow-y: hidden;
}

.markdown-renderer :deep(.katex .base) {
  display: inline-block;
}

/* Fix katex fraction, sqrt etc spacing */
.markdown-renderer :deep(.katex .frac-line) {
  border-bottom-width: 0.04em;
}

.markdown-renderer :deep(.katex .sqrt > .root) {
  margin-left: 0.27777778em;
  margin-right: -0.55555556em;
}

/* Diagram wrapper (Mermaid & PlantUML) */
.markdown-renderer :deep(.diagram-wrapper) {
  margin: 1em 0;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  overflow: hidden;
}

.markdown-renderer :deep(.diagram-header) {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 12px;
  background: rgba(0, 0, 0, 0.3);
  border-bottom: 1px solid var(--c-border);
}

.markdown-renderer :deep(.diagram-badge) {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.85rem;
  font-weight: 500;
  color: var(--c-primary);
}

.markdown-renderer :deep(.diagram-badge .material-symbols-outlined) {
  font-size: 18px;
}

.markdown-renderer :deep(.diagram-zoom-hint) {
  font-size: 0.7rem;
  color: var(--c-text-muted);
  opacity: 0.7;
  margin-left: auto;
  margin-right: 12px;
}

.markdown-renderer :deep(.diagram-actions) {
  display: flex;
  gap: 4px;
}

.markdown-renderer :deep(.diagram-btn) {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 6px;
  color: var(--c-text-muted);
  cursor: pointer;
  transition: all 0.2s;
}

.markdown-renderer :deep(.diagram-btn:hover) {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.markdown-renderer :deep(.diagram-btn .material-symbols-outlined) {
  font-size: 18px;
}

.markdown-renderer :deep(.diagram-content) {
  padding: 16px;
  display: flex;
  justify-content: center;
  align-items: center;
  min-height: 80px;
  overflow: hidden;
  /* Dark theme default: slightly lighter background for contrast */
  background: rgba(255, 255, 255, 0.03);
  border-radius: 0 0 8px 8px;
  /* Support Ctrl+Wheel zoom */
  transition: transform 0.1s ease-out;
  position: relative;
  cursor: grab;
  user-select: none;
}

.markdown-renderer :deep(.diagram-content:active) {
  cursor: grabbing;
}

.markdown-renderer :deep(.diagram-content svg) {
  max-width: none;
  height: auto;
  transition: transform 0.05s ease-out;
}

/* Zoom indicator */
.markdown-renderer :deep(.zoom-indicator) {
  position: absolute;
  top: 8px;
  right: 8px;
  background: var(--bg-card, rgba(0, 0, 0, 0.7));
  color: var(--c-text-main, #fff);
  padding: 4px 8px;
  border-radius: 4px;
  font-size: 12px;
  font-family: 'Fira Code', monospace;
  opacity: 0;
  transition: opacity 0.2s ease;
  pointer-events: none;
  z-index: 10;
}

.markdown-renderer :deep(.zoom-indicator.visible) {
  opacity: 1;
}

.markdown-renderer :deep(.diagram-content svg) {
  max-width: 100%;
  height: auto;
}

/* Mermaid diagrams */
.markdown-renderer :deep(.mermaid-wrapper) {
  /* Inherits from .diagram-wrapper */
}

.markdown-renderer :deep(.mermaid-diagram) {
  /* Inherits from .diagram-content */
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

/* PlantUML diagrams */
.markdown-renderer :deep(.plantuml-wrapper) {
  /* Inherits from .diagram-wrapper */
}

.markdown-renderer :deep(.plantuml-diagram) {
  /* Inherits from .diagram-content */
}

.markdown-renderer :deep(.plantuml-loading) {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--c-text-muted);
  font-size: 0.85rem;
}

.markdown-renderer :deep(.plantuml-loading .spinning) {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

.markdown-renderer :deep(.plantuml-error) {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #ff6b6b;
  font-family: monospace;
  font-size: 0.85em;
  padding: 1em;
  flex-wrap: wrap;
}

.markdown-renderer :deep(.plantuml-error .material-symbols-outlined) {
  font-size: 20px;
}

.markdown-renderer :deep(.plantuml-retry-btn) {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 12px;
  margin-left: auto;
  background: var(--c-primary);
  color: #fff;
  border: none;
  border-radius: 6px;
  font-size: 0.85em;
  cursor: pointer;
  transition: all 0.2s;
}

.markdown-renderer :deep(.plantuml-retry-btn:hover) {
  background: var(--c-primary-hover, var(--c-primary));
  transform: translateY(-1px);
}

.markdown-renderer :deep(.plantuml-retry-btn .material-symbols-outlined) {
  font-size: 16px;
  color: inherit;
}

/* JSON Tree */
.markdown-renderer :deep(.json-tree-wrapper) {
  margin: 1em 0;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  overflow: hidden;
}

.markdown-renderer :deep(.json-tree-header) {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 12px;
  background: rgba(0, 0, 0, 0.3);
  border-bottom: 1px solid var(--c-border);
}

.markdown-renderer :deep(.json-tree-content) {
  padding: 8px 0;
  font-family: 'Fira Code', 'JetBrains Mono', Consolas, monospace;
  font-size: 0.85rem;
  line-height: 1.5;
  overflow-x: auto;
}

.markdown-renderer :deep(.jt-row) {
  padding: 1px 12px;
  white-space: nowrap;
}

.markdown-renderer :deep(.jt-toggle-row) {
  cursor: pointer;
}

.markdown-renderer :deep(.jt-toggle-row:hover) {
  background: var(--c-primary-dim);
}

.markdown-renderer :deep(.jt-arrow) {
  display: inline-block;
  width: 1em;
  font-size: 0.7em;
  color: var(--c-text-muted);
  user-select: none;
  margin-right: 4px;
}

.markdown-renderer :deep(.jt-key) { color: var(--c-primary); }
.markdown-renderer :deep(.jt-string) { color: #98c379; }
.markdown-renderer :deep(.jt-number) { color: #d19a66; }
.markdown-renderer :deep(.jt-boolean) { color: #56b6c2; }
.markdown-renderer :deep(.jt-null) { color: var(--c-text-muted); font-style: italic; }
.markdown-renderer :deep(.jt-bracket) { color: var(--c-text-muted); font-weight: 600; }
.markdown-renderer :deep(.jt-index) { color: #6e7681; }
.markdown-renderer :deep(.jt-preview) { color: var(--c-text-muted); font-style: italic; font-size: 0.85em; margin: 0 4px; }
.markdown-renderer :deep(.jt-close-preview) { margin-left: 0; }

/* Collapsed state */
.markdown-renderer :deep(.jt-node.jt-collapsed > .jt-children) { display: none; }
.markdown-renderer :deep(.jt-node.jt-collapsed > .jt-row:last-child) { display: none; }
.markdown-renderer :deep(.jt-node:not(.jt-collapsed) > .jt-toggle-row .jt-preview) { display: none; }
.markdown-renderer :deep(.jt-node:not(.jt-collapsed) > .jt-toggle-row .jt-close-preview) { display: none; }

/* Light theme JSON */
[data-theme="light"] .markdown-renderer :deep(.json-tree-header) { background: rgba(0, 0, 0, 0.05); }
[data-theme="light"] .markdown-renderer :deep(.jt-string) { color: #50a14f; }
[data-theme="light"] .markdown-renderer :deep(.jt-number) { color: #986801; }
[data-theme="light"] .markdown-renderer :deep(.jt-boolean) { color: #0184bc; }

/* Terminal Block */
.markdown-renderer :deep(.terminal-block-wrapper) {
  margin: 1em 0;
  background: #0d1117;
  border: 1px solid var(--c-border);
  border-radius: 8px;
  overflow: hidden;
}

.markdown-renderer :deep(.terminal-header) {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: #161b22;
  border-bottom: 1px solid #30363d;
}

.markdown-renderer :deep(.terminal-icon) {
  font-size: 16px;
  color: #7ee787;
}

.markdown-renderer :deep(.terminal-title) {
  flex: 1;
  font-size: 0.85rem;
  font-weight: 500;
  color: #c9d1d9;
}

.markdown-renderer :deep(.terminal-content) {
  margin: 0;
  padding: 12px 14px;
  font-family: 'Fira Code', 'JetBrains Mono', Consolas, monospace;
  font-size: 0.85rem;
  line-height: 1.5;
  color: #c9d1d9;
  overflow: auto;
  white-space: pre-wrap;
  word-wrap: break-word;
}

/* Terminal ANSI colors (dark) */
.markdown-renderer :deep(.terminal-content .ansi-bold) { font-weight: bold; }
.markdown-renderer :deep(.terminal-content .ansi-dim) { opacity: 0.7; }
.markdown-renderer :deep(.terminal-content .ansi-italic) { font-style: italic; }
.markdown-renderer :deep(.terminal-content .ansi-underline) { text-decoration: underline; }
.markdown-renderer :deep(.terminal-content .ansi-black) { color: #484f58; }
.markdown-renderer :deep(.terminal-content .ansi-red) { color: #f85149; }
.markdown-renderer :deep(.terminal-content .ansi-green) { color: #7ee787; }
.markdown-renderer :deep(.terminal-content .ansi-yellow) { color: #d29922; }
.markdown-renderer :deep(.terminal-content .ansi-blue) { color: #58a6ff; }
.markdown-renderer :deep(.terminal-content .ansi-magenta) { color: #bc8cff; }
.markdown-renderer :deep(.terminal-content .ansi-cyan) { color: #39c5cf; }
.markdown-renderer :deep(.terminal-content .ansi-white) { color: #c9d1d9; }
.markdown-renderer :deep(.terminal-content .ansi-bright-black) { color: #6e7681; }
.markdown-renderer :deep(.terminal-content .ansi-bright-red) { color: #ff7b72; }
.markdown-renderer :deep(.terminal-content .ansi-bright-green) { color: #aff5b4; }
.markdown-renderer :deep(.terminal-content .ansi-bright-yellow) { color: #e3b341; }
.markdown-renderer :deep(.terminal-content .ansi-bright-blue) { color: #79c0ff; }
.markdown-renderer :deep(.terminal-content .ansi-bright-magenta) { color: #d2a8ff; }
.markdown-renderer :deep(.terminal-content .ansi-bright-cyan) { color: #56d4dd; }
.markdown-renderer :deep(.terminal-content .ansi-bright-white) { color: #f0f6fc; }
.markdown-renderer :deep(.terminal-content .ansi-bg-red) { background: #f85149; color: #0d1117; }
.markdown-renderer :deep(.terminal-content .ansi-bg-green) { background: #7ee787; color: #0d1117; }
.markdown-renderer :deep(.terminal-content .ansi-bg-yellow) { background: #d29922; color: #0d1117; }
.markdown-renderer :deep(.terminal-content .ansi-bg-blue) { background: #58a6ff; color: #0d1117; }

/* Light theme terminal */
[data-theme="light"] .markdown-renderer :deep(.terminal-block-wrapper) { background: #f6f8fa; }
[data-theme="light"] .markdown-renderer :deep(.terminal-header) { background: #f0f3f6; border-bottom-color: #d0d7de; }
[data-theme="light"] .markdown-renderer :deep(.terminal-icon) { color: #1a7f37; }
[data-theme="light"] .markdown-renderer :deep(.terminal-title) { color: #24292f; }
[data-theme="light"] .markdown-renderer :deep(.terminal-content) { color: #24292f; }
[data-theme="light"] .markdown-renderer :deep(.terminal-content .ansi-black) { color: #24292f; }
[data-theme="light"] .markdown-renderer :deep(.terminal-content .ansi-red) { color: #cf222e; }
[data-theme="light"] .markdown-renderer :deep(.terminal-content .ansi-green) { color: #1a7f37; }
[data-theme="light"] .markdown-renderer :deep(.terminal-content .ansi-yellow) { color: #9a6700; }
[data-theme="light"] .markdown-renderer :deep(.terminal-content .ansi-blue) { color: #0969da; }
[data-theme="light"] .markdown-renderer :deep(.terminal-content .ansi-magenta) { color: #8250df; }
[data-theme="light"] .markdown-renderer :deep(.terminal-content .ansi-cyan) { color: #1b7c83; }
[data-theme="light"] .markdown-renderer :deep(.terminal-content .ansi-white) { color: #6e7781; }
[data-theme="light"] .markdown-renderer :deep(.terminal-content .ansi-bright-black) { color: #57606a; }
[data-theme="light"] .markdown-renderer :deep(.terminal-content .ansi-bright-red) { color: #a40e26; }
[data-theme="light"] .markdown-renderer :deep(.terminal-content .ansi-bright-green) { color: #116329; }
[data-theme="light"] .markdown-renderer :deep(.terminal-content .ansi-bright-yellow) { color: #7d4e00; }
[data-theme="light"] .markdown-renderer :deep(.terminal-content .ansi-bright-blue) { color: #0550ae; }
[data-theme="light"] .markdown-renderer :deep(.terminal-content .ansi-bright-magenta) { color: #6639ba; }
[data-theme="light"] .markdown-renderer :deep(.terminal-content .ansi-bright-cyan) { color: #136061; }
[data-theme="light"] .markdown-renderer :deep(.terminal-content .ansi-bright-white) { color: #24292f; }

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

/* Syntax highlighting - One Light (light theme) */
[data-theme="light"] .markdown-renderer :deep(.hljs) {
  color: #383a42;
  background: transparent;
}
[data-theme="light"] .markdown-renderer :deep(.hljs-keyword) { color: #a626a4; }
[data-theme="light"] .markdown-renderer :deep(.hljs-string) { color: #50a14f; }
[data-theme="light"] .markdown-renderer :deep(.hljs-number) { color: #986801; }
[data-theme="light"] .markdown-renderer :deep(.hljs-comment) { color: #a0a1a7; font-style: italic; }
[data-theme="light"] .markdown-renderer :deep(.hljs-function) { color: #4078f2; }
[data-theme="light"] .markdown-renderer :deep(.hljs-title) { color: #4078f2; }
[data-theme="light"] .markdown-renderer :deep(.hljs-class) { color: #c18401; }
[data-theme="light"] .markdown-renderer :deep(.hljs-variable) { color: #e45649; }
[data-theme="light"] .markdown-renderer :deep(.hljs-attr) { color: #986801; }
[data-theme="light"] .markdown-renderer :deep(.hljs-tag) { color: #e45649; }
[data-theme="light"] .markdown-renderer :deep(.hljs-name) { color: #e45649; }
[data-theme="light"] .markdown-renderer :deep(.hljs-attribute) { color: #986801; }
[data-theme="light"] .markdown-renderer :deep(.hljs-built_in) { color: #c18401; }
[data-theme="light"] .markdown-renderer :deep(.hljs-type) { color: #c18401; }
[data-theme="light"] .markdown-renderer :deep(.hljs-literal) { color: #0184bc; }
[data-theme="light"] .markdown-renderer :deep(.hljs-meta) { color: #4078f2; }
[data-theme="light"] .markdown-renderer :deep(.hljs-params) { color: #383a42; }
[data-theme="light"] .markdown-renderer :deep(.hljs-selector-tag) { color: #e45649; }
[data-theme="light"] .markdown-renderer :deep(.hljs-selector-class) { color: #986801; }
[data-theme="light"] .markdown-renderer :deep(.hljs-selector-id) { color: #4078f2; }
[data-theme="light"] .markdown-renderer :deep(.hljs-property) { color: #e45649; }
[data-theme="light"] .markdown-renderer :deep(.hljs-regexp) { color: #50a14f; }
[data-theme="light"] .markdown-renderer :deep(.hljs-link) { color: #50a14f; text-decoration: underline; }

/* Light theme overrides for code blocks */
[data-theme="light"] .markdown-renderer :deep(.inline-code) {
  background: rgba(0, 128, 180, 0.1);
  color: #0969da;
}

[data-theme="light"] .markdown-renderer :deep(.code-header) {
  background: rgba(0, 0, 0, 0.05);
}

[data-theme="light"] .markdown-renderer :deep(.diagram-wrapper) {
  background: #f8f9fa;
}

[data-theme="light"] .markdown-renderer :deep(.diagram-header) {
  background: rgba(0, 0, 0, 0.05);
}

[data-theme="light"] .markdown-renderer :deep(.mermaid-wrapper) {
  /* Inherits from .diagram-wrapper light theme */
}

[data-theme="light"] .markdown-renderer :deep(.plantuml-wrapper) {
  /* Inherits from .diagram-wrapper light theme */
}

/* Force white background for diagram content in light mode for better visibility */
[data-theme="light"] .markdown-renderer :deep(.diagram-content) {
  background: #ffffff;
}

/* Ensure Mermaid SVGs have proper styling in light mode */
[data-theme="light"] .markdown-renderer :deep(.mermaid-diagram svg) {
  background: #ffffff;
}

/* Ensure PlantUML SVGs have proper styling in light mode */
[data-theme="light"] .markdown-renderer :deep(.plantuml-diagram svg) {
  background: #ffffff;
}

[data-theme="light"] .markdown-renderer :deep(.gfm-alert) {
  background: rgba(0, 0, 0, 0.03);
}

[data-theme="light"] .markdown-renderer :deep(th) {
  background: rgba(0, 0, 0, 0.05);
}

[data-theme="light"] .markdown-renderer :deep(tr:nth-child(even)) {
  background: rgba(0, 0, 0, 0.02);
}

/* Streaming cursor removed - TextBlock.vue handles the cursor */
</style>
