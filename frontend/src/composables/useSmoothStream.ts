/**
 * Smooth Streaming Composable
 * Character/word-level animation for streaming text display
 * Aligned with Cherry-Studio's useSmoothStream using RAF and Intl.Segmenter
 */
import { ref, computed, onUnmounted } from 'vue'

// ==================== Types ====================

export type SegmentGranularity = 'grapheme' | 'word' | 'sentence'

export interface UseSmoothStreamOptions {
  /** Callback when content updates */
  onUpdate?: (content: string) => void
  /** Callback when streaming completes */
  onComplete?: () => void
  /** Initial text content */
  initialText?: string
  /** Segments per animation frame (characters, words, or sentences) */
  segmentsPerFrame?: number
  /** Minimum delay between frames (ms) - 16ms = ~60fps */
  frameDelay?: number
  /** Segmentation granularity */
  granularity?: SegmentGranularity
  /** Post-process function for content */
  postProcess?: (content: string) => string
  /** Locale for Intl.Segmenter */
  locale?: string
  /** Enable/disable streaming animation */
  enabled?: boolean
}

// ==================== Segmenter Factory ====================

/**
 * Create a text segmenter based on granularity
 */
function createSegmenter(
  granularity: SegmentGranularity,
  locale: string
): (text: string) => string[] {
  // Use Intl.Segmenter if available
  if (typeof Intl !== 'undefined' && 'Segmenter' in Intl) {
    try {
      // @ts-expect-error - Intl.Segmenter may not be in TypeScript's lib
      const segmenter = new Intl.Segmenter(locale, { granularity })
      return (text: string) => {
        const segments = segmenter.segment(text)
        return Array.from(segments, (s: { segment: string }) => s.segment)
      }
    } catch {
      // Fallback if locale is not supported
    }
  }

  // Fallback segmenters
  switch (granularity) {
    case 'word':
      // Split on word boundaries, keeping whitespace
      return (text: string) => text.match(/\S+\s*/g) || [text]
    case 'sentence':
      // Split on sentence boundaries
      return (text: string) => text.match(/[^.!?]+[.!?]+\s*/g) || [text]
    case 'grapheme':
    default:
      // Split by character (may break emojis in old browsers)
      return (text: string) => Array.from(text)
  }
}

// ==================== Composable ====================

export function useSmoothStream(options: UseSmoothStreamOptions = {}) {
  const {
    onUpdate,
    onComplete,
    initialText = '',
    segmentsPerFrame = 3,
    frameDelay = 16,
    granularity = 'grapheme',
    postProcess,
    locale = 'en',
    enabled = true,
  } = options

  // State
  const displayedContent = ref(initialText)
  const rawContent = ref(initialText)
  const isStreaming = ref(false)
  const isPaused = ref(false)
  const speed = ref(1.0) // Multiplier for segmentsPerFrame

  // Internal state
  let segmentQueue: string[] = []
  let animationFrameId: number | null = null
  let lastFrameTime = 0

  // Create segmenter
  const segmenter = createSegmenter(granularity, locale)

  // Computed
  const pendingSegments = computed(() => segmentQueue.length)
  const progress = computed(() => {
    if (rawContent.value.length === 0) return 1
    return displayedContent.value.length / rawContent.value.length
  })

  /**
   * Add a chunk to the queue
   */
  function addChunk(chunk: string): void {
    if (!chunk) return

    rawContent.value += chunk

    if (!enabled) {
      // Directly update if streaming animation is disabled
      displayedContent.value += chunk
      const finalContent = postProcess
        ? postProcess(displayedContent.value)
        : displayedContent.value
      onUpdate?.(finalContent)
      return
    }

    // Segment the chunk and add to queue
    const segments = segmenter(chunk)
    segmentQueue.push(...segments)

    if (!isStreaming.value && !isPaused.value) {
      isStreaming.value = true
      scheduleRender()
    }
  }

  /**
   * Schedule the next render frame
   */
  function scheduleRender(): void {
    if (animationFrameId !== null) return
    if (isPaused.value) return

    animationFrameId = requestAnimationFrame(renderFrame)
  }

  /**
   * Render a frame of animation
   */
  function renderFrame(timestamp: number): void {
    animationFrameId = null

    // Check if paused
    if (isPaused.value) return

    // Throttle to frameDelay
    if (timestamp - lastFrameTime < frameDelay) {
      scheduleRender()
      return
    }
    lastFrameTime = timestamp

    // Process segments from queue
    if (segmentQueue.length === 0) {
      isStreaming.value = false
      onComplete?.()
      return
    }

    // Calculate segments to display this frame (with speed multiplier)
    const segmentsThisFrame = Math.max(1, Math.round(segmentsPerFrame * speed.value))
    let contentToAdd = ''

    for (let i = 0; i < segmentsThisFrame && segmentQueue.length > 0; i++) {
      contentToAdd += segmentQueue.shift() || ''
    }

    // Update displayed content
    displayedContent.value += contentToAdd

    // Apply post-processing and notify
    const finalContent = postProcess
      ? postProcess(displayedContent.value)
      : displayedContent.value
    onUpdate?.(finalContent)

    // Continue if more segments
    if (segmentQueue.length > 0) {
      scheduleRender()
    } else {
      isStreaming.value = false
      onComplete?.()
    }
  }

  /**
   * Pause the streaming animation
   */
  function pause(): void {
    isPaused.value = true
    if (animationFrameId !== null) {
      cancelAnimationFrame(animationFrameId)
      animationFrameId = null
    }
  }

  /**
   * Resume the streaming animation
   */
  function resume(): void {
    isPaused.value = false
    if (segmentQueue.length > 0 && !isStreaming.value) {
      isStreaming.value = true
    }
    if (isStreaming.value) {
      scheduleRender()
    }
  }

  /**
   * Set the streaming speed (1.0 = normal)
   */
  function setSpeed(newSpeed: number): void {
    speed.value = Math.max(0.1, Math.min(10, newSpeed))
  }

  /**
   * Reset the stream state
   */
  function reset(): void {
    if (animationFrameId !== null) {
      cancelAnimationFrame(animationFrameId)
      animationFrameId = null
    }
    segmentQueue = []
    displayedContent.value = ''
    rawContent.value = ''
    isStreaming.value = false
    isPaused.value = false
    lastFrameTime = 0
  }

  /**
   * Flush all remaining content immediately
   */
  function flush(): void {
    if (animationFrameId !== null) {
      cancelAnimationFrame(animationFrameId)
      animationFrameId = null
    }

    // Add all remaining segments
    displayedContent.value += segmentQueue.join('')
    segmentQueue = []
    isStreaming.value = false

    // Apply post-processing and notify
    const finalContent = postProcess
      ? postProcess(displayedContent.value)
      : displayedContent.value
    onUpdate?.(finalContent)
    onComplete?.()
  }

  /**
   * Set content directly (for non-streaming updates)
   */
  function setContent(content: string): void {
    reset()
    displayedContent.value = content
    rawContent.value = content

    const finalContent = postProcess ? postProcess(content) : content
    onUpdate?.(finalContent)
  }

  // Cleanup on unmount
  onUnmounted(() => {
    if (animationFrameId !== null) {
      cancelAnimationFrame(animationFrameId)
    }
  })

  return {
    // State
    /** Currently displayed content */
    displayedContent,
    /** Raw content (all received) */
    rawContent,
    /** Whether currently streaming */
    isStreaming,
    /** Whether streaming is paused */
    isPaused,
    /** Current speed multiplier */
    speed,

    // Computed
    /** Number of pending segments in queue */
    pendingSegments,
    /** Progress (0-1) of displayed vs raw content */
    progress,

    // Actions
    /** Add a chunk to the stream */
    addChunk,
    /** Pause streaming */
    pause,
    /** Resume streaming */
    resume,
    /** Set streaming speed */
    setSpeed,
    /** Reset the stream */
    reset,
    /** Flush all remaining content */
    flush,
    /** Set content directly */
    setContent,
  }
}

// ==================== Export Type ====================

export type UseSmoothStreamReturn = ReturnType<typeof useSmoothStream>

// ==================== Utility: Segment Counter ====================

/**
 * Count segments in text using Intl.Segmenter
 */
export function countSegments(
  text: string,
  granularity: SegmentGranularity = 'grapheme',
  locale = 'en'
): number {
  const segmenter = createSegmenter(granularity, locale)
  return segmenter(text).length
}
