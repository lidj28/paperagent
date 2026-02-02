/**
 * Virtual Scroll Composable
 * Provides efficient rendering for large lists by only rendering visible items
 * Uses a simple windowed approach with overscan for smooth scrolling
 */
import { ref, computed, watch, onMounted, onBeforeUnmount, type Ref } from 'vue'

export interface VirtualScrollOptions {
  /** Estimated item height in px (used for initial calculation) */
  itemHeight: number
  /** Number of items to render beyond the visible area */
  overscan?: number
  /** Enable dynamic height measurement */
  dynamicHeight?: boolean
}

export interface VirtualScrollReturn {
  /** Ref to attach to the scroll container element */
  containerRef: Ref<HTMLElement | null>
  /** Visible items to render */
  visibleItems: Ref<Array<{ index: number; item: unknown; offsetTop: number }>>
  /** Total scroll height for the spacer */
  totalHeight: Ref<number>
  /** Offset of the visible window from top */
  offsetTop: Ref<number>
  /** Scroll to a specific index */
  scrollToIndex: (index: number, behavior?: ScrollBehavior) => void
  /** Scroll to bottom */
  scrollToBottom: (behavior?: ScrollBehavior) => void
  /** Report measured height for a specific index (for dynamic heights) */
  reportHeight: (index: number, height: number) => void
  /** Whether user is scrolled to bottom (for auto-scroll on new items) */
  isAtBottom: Ref<boolean>
}

export function useVirtualScroll(
  items: Ref<unknown[]>,
  options: VirtualScrollOptions
): VirtualScrollReturn {
  const { itemHeight, overscan = 5, dynamicHeight = false } = options

  const containerRef = ref<HTMLElement | null>(null)
  const scrollTop = ref(0)
  const containerHeight = ref(0)
  const isAtBottom = ref(true)

  // Store measured heights per index (for dynamic height mode)
  const measuredHeights = ref<Map<number, number>>(new Map())

  // Get height for item at index
  function getItemHeight(index: number): number {
    if (dynamicHeight && measuredHeights.value.has(index)) {
      return measuredHeights.value.get(index)!
    }
    return itemHeight
  }

  // Get cumulative offset for item at index
  function getItemOffset(index: number): number {
    let offset = 0
    for (let i = 0; i < index; i++) {
      offset += getItemHeight(i)
    }
    return offset
  }

  // Total height of all items
  const totalHeight = computed(() => {
    let total = 0
    for (let i = 0; i < items.value.length; i++) {
      total += getItemHeight(i)
    }
    return total
  })

  // Calculate visible range
  const visibleRange = computed(() => {
    const total = items.value.length
    if (total === 0) return { start: 0, end: 0 }

    const top = scrollTop.value
    const bottom = top + containerHeight.value

    // Binary search for start index
    let start = 0
    let offset = 0
    for (let i = 0; i < total; i++) {
      const h = getItemHeight(i)
      if (offset + h > top) {
        start = i
        break
      }
      offset += h
      if (i === total - 1) start = total
    }

    // Linear scan for end index
    let end = start
    let runningOffset = offset
    for (let i = start; i < total; i++) {
      if (runningOffset >= bottom) break
      runningOffset += getItemHeight(i)
      end = i + 1
    }

    // Apply overscan
    start = Math.max(0, start - overscan)
    end = Math.min(total, end + overscan)

    return { start, end }
  })

  // Visible items with position data
  const visibleItems = computed(() => {
    const { start, end } = visibleRange.value
    const result: Array<{ index: number; item: unknown; offsetTop: number }> = []
    for (let i = start; i < end; i++) {
      result.push({
        index: i,
        item: items.value[i],
        offsetTop: getItemOffset(i),
      })
    }
    return result
  })

  // Offset of the first visible item
  const offsetTop = computed(() => {
    const { start } = visibleRange.value
    return getItemOffset(start)
  })

  // Handle scroll events
  function onScroll() {
    if (!containerRef.value) return
    scrollTop.value = containerRef.value.scrollTop
    containerHeight.value = containerRef.value.clientHeight

    // Check if at bottom (within 50px threshold)
    const threshold = 50
    isAtBottom.value =
      containerRef.value.scrollHeight - containerRef.value.scrollTop - containerRef.value.clientHeight < threshold
  }

  // Scroll to specific index
  function scrollToIndex(index: number, behavior: ScrollBehavior = 'auto') {
    if (!containerRef.value) return
    const offset = getItemOffset(index)
    containerRef.value.scrollTo({ top: offset, behavior })
  }

  // Scroll to bottom
  function scrollToBottom(behavior: ScrollBehavior = 'auto') {
    if (!containerRef.value) return
    containerRef.value.scrollTo({ top: containerRef.value.scrollHeight, behavior })
  }

  // Report measured height for dynamic mode
  function reportHeight(index: number, height: number) {
    if (height > 0 && height !== measuredHeights.value.get(index)) {
      measuredHeights.value.set(index, height)
    }
  }

  // Auto-scroll to bottom when new items are added (if user was at bottom)
  watch(
    () => items.value.length,
    () => {
      if (isAtBottom.value) {
        requestAnimationFrame(() => scrollToBottom())
      }
    }
  )

  // ResizeObserver to track container size changes
  let resizeObserver: ResizeObserver | null = null

  onMounted(() => {
    if (containerRef.value) {
      containerHeight.value = containerRef.value.clientHeight
      containerRef.value.addEventListener('scroll', onScroll, { passive: true })

      resizeObserver = new ResizeObserver(() => {
        if (containerRef.value) {
          containerHeight.value = containerRef.value.clientHeight
        }
      })
      resizeObserver.observe(containerRef.value)
    }
  })

  onBeforeUnmount(() => {
    if (containerRef.value) {
      containerRef.value.removeEventListener('scroll', onScroll)
    }
    resizeObserver?.disconnect()
  })

  return {
    containerRef,
    visibleItems,
    totalHeight,
    offsetTop,
    scrollToIndex,
    scrollToBottom,
    reportHeight,
    isAtBottom,
  }
}
