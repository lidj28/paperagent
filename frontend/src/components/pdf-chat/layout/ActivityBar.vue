<script setup lang="ts">
import { computed } from 'vue'

export interface ActivityItem {
  id: string
  icon: string
  label: string
  badge?: number | string
  disabled?: boolean
  separator?: boolean  // 在此项后显示分隔线
}

const props = defineProps<{
  items: ActivityItem[]
  activeId?: string | null
  position?: 'left' | 'right'
}>()

const emit = defineEmits<{
  (e: 'select', id: string): void
}>()

function handleClick(item: ActivityItem) {
  if (item.disabled) return
  emit('select', item.id)
}

const posClass = computed(() => props.position || 'left')
</script>

<template>
  <div class="activity-bar" :class="posClass">
    <template v-for="item in items" :key="item.id">
      <button
        class="activity-btn"
        :class="{
          active: activeId === item.id,
          disabled: item.disabled
        }"
        :title="item.label"
        :disabled="item.disabled"
        @click="handleClick(item)"
      >
        <span class="material-symbols-outlined">{{ item.icon }}</span>
        <span v-if="item.badge" class="badge">
          {{ typeof item.badge === 'number' && item.badge > 99 ? '99+' : item.badge }}
        </span>
      </button>
      <div v-if="item.separator" class="separator"></div>
    </template>
  </div>
</template>

<style scoped>
.activity-bar {
  display: flex;
  flex-direction: column;
  align-items: center;
  background: var(--bg-panel, #111822);
  padding: 6px 0;
  gap: 2px;
  width: 44px;
  flex-shrink: 0;
  user-select: none;
}

.activity-bar.left {
  border-right: 1px solid var(--border-color, rgba(255, 255, 255, 0.08));
}

.activity-bar.right {
  border-left: 1px solid var(--border-color, rgba(255, 255, 255, 0.08));
}

.activity-btn {
  position: relative;
  width: 36px;
  height: 36px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: none;
  color: var(--c-text-muted, #6b7280);
  cursor: pointer;
  border-radius: 6px;
  transition: all 0.15s ease;
}

.activity-btn:hover:not(.disabled) {
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.1));
  color: var(--c-text-main, #e6e6e6);
}

.activity-btn.active {
  color: var(--c-primary, #00f2ff);
  background: var(--c-primary-dim, rgba(0, 242, 255, 0.1));
}

/* 左侧活动条 indicator */
.left .activity-btn.active::before {
  content: '';
  position: absolute;
  left: -6px;
  top: 6px;
  bottom: 6px;
  width: 2px;
  background: var(--c-primary, #00f2ff);
  border-radius: 0 2px 2px 0;
}

.activity-btn.disabled {
  opacity: 0.3;
  cursor: not-allowed;
}

.activity-btn .material-symbols-outlined {
  font-size: 22px;
}

.badge {
  position: absolute;
  top: 2px;
  right: 2px;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  background: var(--c-alert, #ff3e3e);
  color: #fff;
  font-size: 10px;
  font-weight: 600;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  line-height: 1;
}

.separator {
  width: 24px;
  height: 1px;
  background: var(--border-color, rgba(255, 255, 255, 0.08));
  margin: 4px 0;
}
</style>
