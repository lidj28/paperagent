<script setup lang="ts">
import { ref } from 'vue'
import type { PdfOutlineItem } from '@/composables/usePdfRenderer'

defineOptions({ name: 'OutlineNode' })

const props = defineProps<{
  item: PdfOutlineItem
  depth: number
}>()

const emit = defineEmits<{
  navigate: [item: PdfOutlineItem]
}>()

const expanded = ref(props.depth < 2) // auto-expand first 2 levels

function toggle() {
  if (props.item.children.length) {
    expanded.value = !expanded.value
  }
}
</script>

<template>
  <div class="outline-node">
    <div
      class="outline-entry"
      :style="{ paddingLeft: `${depth * 14 + 8}px` }"
      @click="emit('navigate', item)"
    >
      <button
        v-if="item.children.length"
        class="expand-btn"
        @click.stop="toggle"
      >
        <span class="material-symbols-outlined">
          {{ expanded ? 'expand_more' : 'chevron_right' }}
        </span>
      </button>
      <span v-else class="expand-spacer" />
      <span class="outline-title">{{ item.title }}</span>
      <span v-if="item.pageNum" class="outline-page">{{ item.pageNum }}</span>
    </div>
    <div v-if="expanded && item.children.length" class="outline-children">
      <OutlineNode
        v-for="(child, idx) in item.children"
        :key="idx"
        :item="child"
        :depth="depth + 1"
        @navigate="emit('navigate', $event)"
      />
    </div>
  </div>
</template>

<style scoped>
.outline-entry {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  cursor: pointer;
  border-radius: 4px;
  font-size: 0.78rem;
  color: var(--c-text-main);
  transition: background 0.12s ease;
  min-height: 28px;
}

.outline-entry:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
}

.expand-btn {
  width: 18px;
  height: 18px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 3px;
  flex-shrink: 0;
  padding: 0;
}

.expand-btn:hover {
  background: var(--bg-hover, rgba(255, 255, 255, 0.05));
}

.expand-btn .material-symbols-outlined {
  font-size: 16px;
}

.expand-spacer {
  width: 18px;
  flex-shrink: 0;
}

.outline-title {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
}

.outline-page {
  font-size: 0.7rem;
  color: var(--c-text-muted);
  flex-shrink: 0;
  opacity: 0.7;
}
</style>
