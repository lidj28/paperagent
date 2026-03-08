<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Evidence } from '@/types/analysis'
import { evidenceToString, parsePageRef, pageImageUrl } from '@/types/analysis'

const props = defineProps<{
  evidence: Evidence | string
  paperId: string
}>()

const emit = defineEmits<{
  (e: 'navigate-page', page: number): void
}>()

const text = computed(() => evidenceToString(props.evidence))

const pageNum = computed(() => {
  // Try structured location first
  if (typeof props.evidence !== 'string' && props.evidence.location?.page_index != null) {
    return props.evidence.location.page_index + 1 // 0-based → 1-based
  }
  // Parse from text
  return parsePageRef(text.value)
})

const showPreview = ref(false)
let hoverTimer: ReturnType<typeof setTimeout> | null = null

function onMouseEnter() {
  if (!pageNum.value) return
  hoverTimer = setTimeout(() => { showPreview.value = true }, 400)
}
function onMouseLeave() {
  if (hoverTimer) clearTimeout(hoverTimer)
  showPreview.value = false
}

function handleClick() {
  if (pageNum.value) emit('navigate-page', pageNum.value)
}
</script>

<template>
  <span
    class="evidence-chip"
    :class="{ 'has-page': !!pageNum }"
    @mouseenter="onMouseEnter"
    @mouseleave="onMouseLeave"
  >
    <span class="ev-text">{{ text }}</span>
    <button
      v-if="pageNum"
      class="page-btn"
      :title="`Jump to page ${pageNum}`"
      @click.stop="handleClick"
    >
      <span class="material-symbols-outlined">description</span>
      p.{{ pageNum }}
    </button>

    <!-- Page preview popup -->
    <Teleport to="body">
      <div v-if="showPreview && pageNum" class="page-preview-popup" @mouseleave="showPreview = false">
        <div class="preview-header">
          <span>Page {{ pageNum }}</span>
          <button class="preview-open" @click="handleClick">
            <span class="material-symbols-outlined">open_in_new</span>
          </button>
        </div>
        <img
          :src="pageImageUrl(paperId, pageNum, 120)"
          :alt="`Page ${pageNum}`"
          class="preview-img"
          loading="lazy"
        />
      </div>
    </Teleport>
  </span>
</template>

<style scoped>
.evidence-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.82rem;
  line-height: 1.5;
  position: relative;
}

.ev-text {
  color: var(--c-text-main, #fff);
}

.page-btn {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 1px 6px;
  border: 1px solid var(--c-primary, #00F2FF);
  border-radius: 3px;
  background: rgba(0, 242, 255, 0.06);
  color: var(--c-primary, #00F2FF);
  font-size: 0.7rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.15s;
  font-family: var(--font-mono, monospace);
  white-space: nowrap;
}
.page-btn .material-symbols-outlined {
  font-size: 12px;
}
.page-btn:hover {
  background: rgba(0, 242, 255, 0.15);
  box-shadow: 0 0 6px rgba(0, 242, 255, 0.15);
}

.page-preview-popup {
  position: fixed;
  z-index: 9999;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  background: var(--bg-panel, #1a1a2e);
  border: 1px solid var(--c-border, rgba(0, 242, 255, 0.1));
  border-radius: 8px;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.5);
  overflow: hidden;
  max-width: 500px;
  max-height: 80vh;
}

.preview-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 6px 10px;
  font-size: 0.75rem;
  font-weight: 600;
  color: var(--c-text-muted, #94A3B8);
  border-bottom: 1px solid var(--c-border);
}

.preview-open {
  background: none;
  border: none;
  color: var(--c-primary);
  cursor: pointer;
  padding: 2px;
}
.preview-open .material-symbols-outlined { font-size: 16px; }

.preview-img {
  display: block;
  width: 100%;
  max-height: calc(80vh - 32px);
  object-fit: contain;
}
</style>
