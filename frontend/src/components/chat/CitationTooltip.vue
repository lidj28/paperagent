<script setup lang="ts">
/**
 * Citation Tooltip Component
 *
 * Displays citation information in a tooltip with favicon, title, and content.
 * Based on Cherry-Studio's CitationTooltip.
 */
import { computed, ref } from 'vue'

const props = defineProps<{
  /** Citation URL */
  url: string
  /** Citation title */
  title?: string
  /** Citation content/snippet */
  content?: string
  /** Citation index number */
  index?: number
}>()

const showTooltip = ref(false)
const tooltipRef = ref<HTMLElement | null>(null)

// Extract hostname from URL
const hostname = computed(() => {
  try {
    return new URL(props.url).hostname
  } catch {
    return props.url
  }
})

// Display title (fallback to hostname)
const displayTitle = computed(() => {
  return props.title?.trim() || hostname.value
})

// Favicon URL using Google's favicon service
const faviconUrl = computed(() => {
  return `https://www.google.com/s2/favicons?domain=${hostname.value}&sz=32`
})

// Open citation URL in new tab
function openUrl() {
  window.open(props.url, '_blank', 'noopener,noreferrer')
}

// Position tooltip
function updateTooltipPosition(event: MouseEvent) {
  if (!tooltipRef.value) return

  const rect = (event.target as HTMLElement).getBoundingClientRect()
  const tooltip = tooltipRef.value

  // Position above the element
  tooltip.style.left = `${rect.left + rect.width / 2}px`
  tooltip.style.top = `${rect.top - 8}px`
}
</script>

<template>
  <span
    class="citation-trigger"
    @mouseenter="showTooltip = true; updateTooltipPosition($event)"
    @mouseleave="showTooltip = false"
    @click="openUrl"
  >
    <slot>
      <span class="citation-badge">[{{ index }}]</span>
    </slot>

    <Teleport to="body">
      <Transition name="tooltip-fade">
        <div
          v-if="showTooltip"
          ref="tooltipRef"
          class="citation-tooltip"
          @mouseenter="showTooltip = true"
          @mouseleave="showTooltip = false"
        >
          <div class="tooltip-arrow"></div>

          <div class="tooltip-header" @click="openUrl">
            <img
              :src="faviconUrl"
              :alt="displayTitle"
              class="tooltip-favicon"
              @error="($event.target as HTMLImageElement).style.display = 'none'"
            />
            <span class="tooltip-title" :title="displayTitle">
              {{ displayTitle }}
            </span>
          </div>

          <div v-if="content?.trim()" class="tooltip-body">
            {{ content }}
          </div>

          <div class="tooltip-footer" @click="openUrl">
            {{ hostname }}
          </div>
        </div>
      </Transition>
    </Teleport>
  </span>
</template>

<style scoped>
.citation-trigger {
  cursor: pointer;
  display: inline;
}

.citation-badge {
  color: var(--c-primary);
  font-size: 0.85em;
  font-weight: 500;
  vertical-align: super;
  cursor: pointer;
  transition: color 0.2s ease;
}

.citation-badge:hover {
  color: var(--c-primary-hover);
  text-decoration: underline;
}

.citation-tooltip {
  position: fixed;
  z-index: 10000;
  transform: translate(-50%, -100%);
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  padding: 12px;
  min-width: 200px;
  max-width: 320px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
  user-select: text;
}

.tooltip-arrow {
  position: absolute;
  bottom: -6px;
  left: 50%;
  transform: translateX(-50%) rotate(45deg);
  width: 12px;
  height: 12px;
  background: var(--bg-card);
  border-right: 1px solid var(--c-border);
  border-bottom: 1px solid var(--c-border);
}

.tooltip-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  cursor: pointer;
}

.tooltip-header:hover {
  opacity: 0.8;
}

.tooltip-favicon {
  width: 16px;
  height: 16px;
  border-radius: 2px;
  flex-shrink: 0;
}

.tooltip-title {
  color: var(--c-text-main);
  font-size: 14px;
  font-weight: 500;
  line-height: 1.4;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tooltip-body {
  font-size: 13px;
  line-height: 1.5;
  margin-bottom: 8px;
  color: var(--c-text-muted);
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
}

.tooltip-footer {
  font-size: 12px;
  color: var(--c-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: pointer;
}

.tooltip-footer:hover {
  text-decoration: underline;
}

/* Transition */
.tooltip-fade-enter-active,
.tooltip-fade-leave-active {
  transition: opacity 0.15s ease, transform 0.15s ease;
}

.tooltip-fade-enter-from,
.tooltip-fade-leave-to {
  opacity: 0;
  transform: translate(-50%, -100%) translateY(4px);
}
</style>
