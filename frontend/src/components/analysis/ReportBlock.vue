<script setup lang="ts">
const props = withDefaults(defineProps<{
  title: string
  icon?: string
  defaultOpen?: boolean
  count?: number | null
  badge?: string | null
}>(), {
  icon: 'article',
  defaultOpen: false,
  count: null,
  badge: null,
})

const open = defineModel<boolean>('open', { default: undefined })

// Use prop default if v-model not bound
if (open.value === undefined) open.value = props.defaultOpen
</script>

<template>
  <details class="report-block" :open="open" @toggle="(e: Event) => open = (e.target as HTMLDetailsElement).open">
    <summary class="rb-header">
      <span class="material-symbols-outlined rb-icon">{{ icon }}</span>
      <span class="rb-title">{{ title }}</span>
      <span v-if="badge" class="rb-badge">{{ badge }}</span>
      <span v-if="count != null" class="rb-count">{{ count }}</span>
      <span class="rb-chevron material-symbols-outlined">expand_more</span>
    </summary>
    <div class="rb-body">
      <slot />
    </div>
  </details>
</template>

<style scoped>
.report-block {
  border: 1px solid var(--c-border, rgba(0, 242, 255, 0.08));
  border-radius: 8px;
  overflow: hidden;
  transition: border-color 0.2s;
}
.report-block[open] {
  border-color: rgba(0, 242, 255, 0.15);
}
.rb-header {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 18px;
  cursor: pointer;
  user-select: none;
  list-style: none;
  transition: background 0.15s;
}
.rb-header::-webkit-details-marker { display: none; }
.rb-header:hover { background: rgba(0, 242, 255, 0.03); }
.rb-icon { font-size: 20px; color: var(--c-primary, #00F2FF); }
.rb-title {
  font-family: var(--font-head, 'Share Tech Mono', monospace);
  font-weight: 600;
  font-size: 0.88rem;
  color: var(--c-text-main, #fff);
}
.rb-badge {
  font-size: 0.68rem;
  padding: 2px 8px;
  border-radius: 3px;
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.1));
  color: var(--c-primary, #00F2FF);
  font-weight: 600;
  text-transform: uppercase;
}
.rb-count {
  font-size: 0.72rem;
  padding: 1px 7px;
  border-radius: 10px;
  background: rgba(148, 163, 184, 0.12);
  color: var(--c-text-muted, #94A3B8);
}
.rb-chevron {
  margin-left: auto;
  font-size: 20px;
  color: var(--c-text-muted, #94A3B8);
  transition: transform 0.2s;
}
.report-block[open] .rb-chevron { transform: rotate(180deg); }
.rb-body {
  padding: 4px 18px 18px;
}
</style>
