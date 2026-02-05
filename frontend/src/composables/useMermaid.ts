/**
 * Mermaid Diagram Rendering Composable
 * Features:
 * - Debounced rendering to prevent excessive re-renders during streaming
 * - Retry mechanism for failed renders
 * - Theme synchronization
 * - Error handling with user-friendly messages
 *
 * 对标 Cherry-Studio 图表防抖与重试机制
 */
import { ref, watch, onUnmounted, type Ref } from 'vue'

export interface MermaidRenderOptions {
  /** Debounce delay in ms (default: 300) */
  debounceMs?: number
  /** Max retry attempts (default: 3) */
  maxRetries?: number
  /** Retry delay in ms (default: 500) */
  retryDelayMs?: number
  /** Theme: 'dark' | 'default' | 'auto' */
  theme?: 'dark' | 'default' | 'auto'
}

export interface MermaidRenderResult {
  success: boolean
  svg?: string
  error?: string
  retryCount: number
}

const DEFAULT_OPTIONS: Required<MermaidRenderOptions> = {
  debounceMs: 300,
  maxRetries: 3,
  retryDelayMs: 500,
  theme: 'auto',
}

// Mermaid instance cache
let mermaidInstance: typeof import('mermaid').default | null = null

/**
 * Get current theme based on document attribute
 */
function getCurrentTheme(): 'dark' | 'default' {
  return document.documentElement.getAttribute('data-theme') === 'light' ? 'default' : 'dark'
}

/**
 * Initialize Mermaid with theme
 */
async function initMermaid(theme: 'dark' | 'default' | 'auto'): Promise<typeof import('mermaid').default> {
  if (!mermaidInstance) {
    const mermaid = await import('mermaid')
    mermaidInstance = mermaid.default
  }

  const effectiveTheme = theme === 'auto' ? getCurrentTheme() : theme

  mermaidInstance.initialize({
    startOnLoad: false,
    theme: effectiveTheme,
    securityLevel: 'loose',
    fontFamily: 'inherit',
    flowchart: {
      useMaxWidth: true,
      htmlLabels: true,
    },
    sequence: {
      useMaxWidth: true,
    },
    gantt: {
      useMaxWidth: true,
    },
  })

  return mermaidInstance
}

/**
 * Render a single Mermaid diagram with retry
 */
async function renderWithRetry(
  code: string,
  id: string,
  options: Required<MermaidRenderOptions>
): Promise<MermaidRenderResult> {
  let lastError: string = ''
  let retryCount = 0

  for (let attempt = 0; attempt <= options.maxRetries; attempt++) {
    try {
      const mermaid = await initMermaid(options.theme)
      const { svg } = await mermaid.render(`${id}-svg`, code)
      return {
        success: true,
        svg,
        retryCount: attempt,
      }
    } catch (e) {
      lastError = e instanceof Error ? e.message : String(e)
      retryCount = attempt

      // Don't retry on syntax errors
      if (lastError.includes('Syntax error') || lastError.includes('Parse error')) {
        break
      }

      // Wait before retry
      if (attempt < options.maxRetries) {
        await new Promise(resolve => setTimeout(resolve, options.retryDelayMs))
      }
    }
  }

  return {
    success: false,
    error: lastError,
    retryCount,
  }
}

/**
 * Composable for rendering Mermaid diagrams in a container
 */
export function useMermaidRenderer(
  containerRef: Ref<HTMLElement | null>,
  options: MermaidRenderOptions = {}
) {
  const mergedOptions = { ...DEFAULT_OPTIONS, ...options }
  const isRendering = ref(false)
  const renderErrors = ref<Map<string, string>>(new Map())
  const renderStats = ref({
    total: 0,
    success: 0,
    failed: 0,
    retried: 0,
  })

  let debounceTimer: ReturnType<typeof setTimeout> | null = null
  let abortController: AbortController | null = null

  /**
   * Render all unrendered Mermaid diagrams in container
   */
  async function renderDiagrams() {
    if (!containerRef.value) return

    const elements = containerRef.value.querySelectorAll('.mermaid-diagram:not(.rendered)')
    if (elements.length === 0) return

    isRendering.value = true
    renderErrors.value.clear()
    renderStats.value = { total: elements.length, success: 0, failed: 0, retried: 0 }

    abortController = new AbortController()

    for (const el of elements) {
      // Check if aborted
      if (abortController.signal.aborted) break

      const code = el.getAttribute('data-mermaid')
      if (!code) continue

      const id = el.id || `mermaid-${Math.random().toString(36).slice(2)}`
      el.id = id

      const result = await renderWithRetry(code, id, mergedOptions)

      if (result.success && result.svg) {
        el.innerHTML = result.svg
        el.classList.add('rendered')
        renderStats.value.success++
        if (result.retryCount > 0) {
          renderStats.value.retried++
        }
      } else {
        const errorHtml = createErrorElement(result.error || 'Unknown error', code, id)
        el.innerHTML = errorHtml
        el.classList.add('rendered', 'render-error')
        renderErrors.value.set(id, result.error || 'Unknown error')
        renderStats.value.failed++
      }
    }

    isRendering.value = false
    abortController = null
  }

  /**
   * Create error element with retry button
   */
  function createErrorElement(error: string, code: string, id: string): string {
    const escapedError = escapeHtml(error)
    const escapedCode = escapeAttr(code)
    return `
      <div class="mermaid-error">
        <div class="error-icon">
          <span class="material-symbols-outlined">error</span>
        </div>
        <div class="error-content">
          <span class="error-title">图表渲染失败</span>
          <span class="error-message">${escapedError}</span>
        </div>
        <button class="retry-btn" data-mermaid-retry="${id}" data-mermaid-code="${escapedCode}">
          <span class="material-symbols-outlined">refresh</span>
          重试
        </button>
      </div>
    `
  }

  /**
   * Debounced render trigger
   */
  function triggerRender() {
    if (debounceTimer) {
      clearTimeout(debounceTimer)
    }
    debounceTimer = setTimeout(() => {
      renderDiagrams()
    }, mergedOptions.debounceMs)
  }

  /**
   * Retry a specific diagram
   */
  async function retryDiagram(id: string, code: string) {
    const el = containerRef.value?.querySelector(`#${id}`)
    if (!el) return

    el.classList.remove('rendered', 'render-error')
    el.innerHTML = '<div class="mermaid-loading">渲染中...</div>'

    const result = await renderWithRetry(code, id, mergedOptions)

    if (result.success && result.svg) {
      el.innerHTML = result.svg
      el.classList.add('rendered')
      renderErrors.value.delete(id)
    } else {
      const errorHtml = createErrorElement(result.error || 'Unknown error', code, id)
      el.innerHTML = errorHtml
      el.classList.add('rendered', 'render-error')
      renderErrors.value.set(id, result.error || 'Unknown error')
    }
  }

  /**
   * Re-render all diagrams (e.g., on theme change)
   */
  async function reRenderAll() {
    if (!containerRef.value) return

    // Reset all rendered diagrams
    const elements = containerRef.value.querySelectorAll('.mermaid-diagram.rendered')
    elements.forEach(el => {
      el.classList.remove('rendered', 'render-error')
      const code = el.getAttribute('data-mermaid')
      if (code) {
        el.textContent = code
      }
    })

    // Re-initialize Mermaid with new theme
    mermaidInstance = null

    // Trigger render
    await renderDiagrams()
  }

  /**
   * Cancel ongoing render
   */
  function cancelRender() {
    if (debounceTimer) {
      clearTimeout(debounceTimer)
      debounceTimer = null
    }
    if (abortController) {
      abortController.abort()
      abortController = null
    }
    isRendering.value = false
  }

  /**
   * Handle retry button clicks
   */
  function handleRetryClick(event: Event) {
    const target = event.target as HTMLElement
    const retryBtn = target.closest('[data-mermaid-retry]') as HTMLElement
    if (!retryBtn) return

    const id = retryBtn.getAttribute('data-mermaid-retry')
    const code = retryBtn.getAttribute('data-mermaid-code')
    if (id && code) {
      retryDiagram(id, code)
    }
  }

  // Setup click listener for retry buttons
  watch(containerRef, (container, oldContainer) => {
    if (oldContainer) {
      oldContainer.removeEventListener('click', handleRetryClick)
    }
    if (container) {
      container.addEventListener('click', handleRetryClick)
    }
  }, { immediate: true })

  // Cleanup
  onUnmounted(() => {
    cancelRender()
    if (containerRef.value) {
      containerRef.value.removeEventListener('click', handleRetryClick)
    }
  })

  return {
    isRendering,
    renderErrors,
    renderStats,
    triggerRender,
    renderDiagrams,
    retryDiagram,
    reRenderAll,
    cancelRender,
  }
}

/**
 * Escape HTML for safe display
 */
function escapeHtml(text: string): string {
  const div = document.createElement('div')
  div.textContent = text
  return div.innerHTML
}

/**
 * Escape for HTML attribute
 */
function escapeAttr(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
}

/**
 * Reset Mermaid instance (for theme changes)
 */
export function resetMermaidInstance() {
  mermaidInstance = null
}
