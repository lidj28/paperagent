/**
 * Smooth Stream Composable
 *
 * Provides smooth character-by-character rendering for streaming text.
 * Based on Cherry-Studio's useSmoothStream hook, adapted for Vue 3.
 *
 * Uses Intl.Segmenter for proper Unicode character segmentation
 * and requestAnimationFrame for smooth rendering.
 */

import { ref, onUnmounted } from 'vue'

// ==================== Types ====================

export interface SmoothStreamOptions {
  /** Minimum delay between updates in ms */
  minDelay?: number
  /** Initial text content */
  initialText?: string
  /** Callback when text is updated */
  onUpdate?: (text: string) => void
}

export interface SmoothStreamReturn {
  /** Current displayed text */
  displayedText: ReturnType<typeof ref<string>>
  /** Add a chunk of text to the queue */
  addChunk: (chunk: string) => void
  /** Reset the stream */
  reset: (newText?: string) => void
  /** Mark stream as done (flush remaining content) */
  finish: () => void
  /** Whether stream is currently active */
  isStreaming: ReturnType<typeof ref<boolean>>
}

// ==================== Segmenter Setup ====================

// Languages supported for proper character segmentation
const SUPPORTED_LANGUAGES = [
  'en-US', 'de-DE', 'es-ES', 'fr-FR', 'pt-PT', 'ro-RO',
  'zh-CN', 'zh-TW', 'ja-JP', 'ko-KR', 'ru-RU', 'el-GR',
  'ar-SA', 'he-IL', 'th-TH', 'vi-VN'
]

// Create segmenter for proper Unicode character splitting
let segmenter: any = null
try {
  // @ts-expect-error Intl.Segmenter may not be available in all environments
  segmenter = new Intl.Segmenter(SUPPORTED_LANGUAGES)
} catch {
  // Fallback for browsers without Intl.Segmenter support
  console.warn('Intl.Segmenter not supported, falling back to simple split')
}

/**
 * Split text into grapheme clusters (proper Unicode characters)
 */
function splitIntoChars(text: string): string[] {
  if (segmenter) {
    return Array.from(segmenter.segment(text)).map((s: any) => s.segment)
  }
  // Fallback: use spread operator (handles most cases but not all)
  return [...text]
}

// ==================== Composable ====================

/**
 * Smooth stream composable for Vue 3
 *
 * @example
 * ```vue
 * <script setup>
 * const { displayedText, addChunk, finish } = useSmoothStream({
 *   minDelay: 10,
 *   onUpdate: (text) => console.log('Updated:', text)
 * })
 *
 * // In your stream handler:
 * onChunk((chunk) => {
 *   if (chunk.type === 'text') {
 *     addChunk(chunk.content)
 *   }
 * })
 *
 * // When stream ends:
 * finish()
 * </script>
 *
 * <template>
 *   <div>{{ displayedText }}</div>
 * </template>
 * ```
 */
export function useSmoothStream(options: SmoothStreamOptions = {}): SmoothStreamReturn {
  const { minDelay = 10, initialText = '', onUpdate } = options

  // State
  const displayedText = ref(initialText)
  const isStreaming = ref(false)

  // Internal refs
  const chunkQueue: string[] = []
  let animationFrameId: number | null = null
  let lastUpdateTime = 0
  let streamDone = false

  /**
   * Add a chunk of text to the rendering queue
   */
  function addChunk(chunk: string): void {
    if (!chunk) return

    // Split into individual characters for smooth rendering
    const chars = splitIntoChars(chunk)
    chunkQueue.push(...chars)

    // Start rendering if not already running
    if (!isStreaming.value) {
      isStreaming.value = true
      startRenderLoop()
    }
  }

  /**
   * Reset the stream state
   */
  function reset(newText = ''): void {
    // Cancel any pending animation frame
    if (animationFrameId !== null) {
      cancelAnimationFrame(animationFrameId)
      animationFrameId = null
    }

    // Clear queue and reset state
    chunkQueue.length = 0
    displayedText.value = newText
    isStreaming.value = false
    streamDone = false
    lastUpdateTime = 0

    onUpdate?.(newText)
  }

  /**
   * Mark stream as done and flush remaining content
   */
  function finish(): void {
    streamDone = true
  }

  /**
   * Main render loop using requestAnimationFrame
   */
  function renderLoop(currentTime: number): void {
    // If queue is empty
    if (chunkQueue.length === 0) {
      if (streamDone) {
        // Stream ended, stop the loop
        isStreaming.value = false
        animationFrameId = null
        return
      }
      // Wait for more content
      animationFrameId = requestAnimationFrame(renderLoop)
      return
    }

    // Enforce minimum delay between updates
    if (currentTime - lastUpdateTime < minDelay) {
      animationFrameId = requestAnimationFrame(renderLoop)
      return
    }
    lastUpdateTime = currentTime

    // Calculate how many characters to render this frame
    // Render more characters when queue is large to catch up
    let charsToRender = Math.max(1, Math.floor(chunkQueue.length / 5))

    // If stream is done, render all remaining characters
    if (streamDone) {
      charsToRender = chunkQueue.length
    }

    // Extract characters to render
    const chars = chunkQueue.splice(0, charsToRender)
    displayedText.value += chars.join('')

    // Notify callback
    onUpdate?.(displayedText.value)

    // Continue loop if there's more content or stream is still active
    if (chunkQueue.length > 0 || !streamDone) {
      animationFrameId = requestAnimationFrame(renderLoop)
    } else {
      isStreaming.value = false
      animationFrameId = null
    }
  }

  /**
   * Start the render loop
   */
  function startRenderLoop(): void {
    if (animationFrameId === null) {
      animationFrameId = requestAnimationFrame(renderLoop)
    }
  }

  // Cleanup on unmount
  onUnmounted(() => {
    if (animationFrameId !== null) {
      cancelAnimationFrame(animationFrameId)
    }
  })

  return {
    displayedText,
    addChunk,
    reset,
    finish,
    isStreaming,
  }
}

// ==================== Utility Functions ====================

/**
 * Create a simple text buffer for non-smooth streaming
 * Useful when smooth streaming is disabled
 */
export function createTextBuffer() {
  let buffer = ''

  return {
    append(text: string): string {
      buffer += text
      return buffer
    },
    get(): string {
      return buffer
    },
    reset(newText = ''): void {
      buffer = newText
    },
  }
}

/**
 * Estimate reading time for text
 * @param text - Text to estimate
 * @param wpm - Words per minute (default: 200)
 * @returns Estimated reading time in seconds
 */
export function estimateReadingTime(text: string, wpm = 200): number {
  // Count words (rough estimate)
  const words = text.trim().split(/\s+/).length
  return Math.ceil((words / wpm) * 60)
}
