<script setup lang="ts">
/**
 * SkillCommandPalette — 输入栏 `/技能名` 命令的补全面板（助手聊天用）
 *
 * 视觉与 PDF 聊天里的「快捷命令」面板保持一致（同样的 header / list /
 * item 结构与配色），两个聊天界面的命令体验统一。
 * 逻辑全在 useSkillCommand 里，这里只负责渲染与点选。
 */
import type { RegistrySkill } from '@/api/skills'

defineProps<{
  matches: RegistrySkill[]
  activeIndex: number
}>()

const emit = defineEmits<{
  pick: [name: string]
  hover: [index: number]
}>()

function shortDesc(text: string, fallback: string): string {
  const t = (text || '').replace(/\s+/g, ' ').trim() || fallback
  return t.length > 48 ? `${t.slice(0, 48)}…` : t
}
</script>

<template>
  <div class="command-panel">
    <div class="command-header">
      <span class="material-symbols-outlined">terminal</span>
      <span>技能包</span>
      <span class="command-hint">↑↓ 选择 · Enter 确认 · Esc 取消</span>
    </div>
    <div class="command-list">
      <button
        v-for="(s, i) in matches"
        :key="s.name"
        class="command-item"
        :class="{ active: i === activeIndex }"
        @mouseenter="emit('hover', i)"
        @mousedown.prevent="emit('pick', s.name)"
      >
        <span class="material-symbols-outlined">auto_awesome</span>
        <span class="command-label">{{ shortDesc(s.description, s.name) }}</span>
        <span class="command-name">/{{ s.name }}</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.command-panel {
  margin: 0 12px 8px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  overflow: hidden;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.3);
}

.command-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--c-border);
  font-size: 0.8rem;
  font-weight: 500;
  color: var(--c-text-muted);
}

.command-header .material-symbols-outlined {
  font-size: 16px;
}

.command-hint {
  margin-left: auto;
  font-size: 0.7rem;
  font-weight: 400;
}

.command-list {
  max-height: 200px;
  overflow-y: auto;
}

.command-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 10px 12px;
  background: transparent;
  border: none;
  color: var(--c-text-main);
  font-size: 0.85rem;
  cursor: pointer;
  text-align: left;
  transition: background 0.15s ease;
}

.command-item:hover,
.command-item.active {
  background: var(--c-primary-dim);
}

.command-item .material-symbols-outlined {
  font-size: 18px;
  color: var(--c-primary);
}

.command-label {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.command-name {
  flex-shrink: 0;
  font-size: 0.75rem;
  color: var(--c-text-muted);
  font-family: 'Fira Code', monospace;
}
</style>
