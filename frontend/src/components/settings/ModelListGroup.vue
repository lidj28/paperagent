<script setup lang="ts">
/**
 * 模型分组展示 — 可折叠分组 + 模型行（能力 badge / 默认星标 / 编辑 / 删除）
 * 纯展示组件，操作通过事件抛给父级。
 */
import { ref, computed } from 'vue'
import type { LLMModel, ActiveModel } from '@/types/llm'

const props = defineProps<{
  group: string
  models: LLMModel[]
  providerId: string
  activeModel?: ActiveModel | null
}>()

const emit = defineEmits<{
  edit: [model: LLMModel]
  remove: [model: LLMModel]
  setDefault: [model: LLMModel]
}>()

const collapsed = ref(false)

const CAPABILITY_BADGES = [
  { key: 'functionCall', label: '工具', icon: 'build', title: '支持工具调用' },
  { key: 'vision', label: '视觉', icon: 'visibility', title: '支持图像输入' },
  { key: 'reasoning', label: '推理', icon: 'psychology', title: '推理模型' },
  { key: 'embedding', label: '嵌入', icon: 'grid_on', title: '嵌入模型' },
] as const

function isDefault(model: LLMModel): boolean {
  // 用所属 provider 的 id 判断（历史数据的 model.providerId 可能缺失）
  return (
    !!props.activeModel &&
    props.activeModel.providerId === props.providerId &&
    props.activeModel.modelId === model.id
  )
}

const hasDefaultInGroup = computed(() => props.models.some((m) => isDefault(m)))

function formatContext(len?: number): string {
  if (!len) return ''
  if (len >= 1000000) return `${(len / 1000000).toFixed(len % 1000000 === 0 ? 0 : 1)}M`
  if (len >= 1000) return `${Math.round(len / 1000)}K`
  return String(len)
}
</script>

<template>
  <div class="model-group">
    <button class="group-header" @click="collapsed = !collapsed">
      <span class="material-symbols-outlined expand-icon" :class="{ collapsed }">expand_more</span>
      <span class="group-name">{{ group }}</span>
      <span v-if="hasDefaultInGroup" class="material-symbols-outlined group-star">star</span>
      <span class="group-count">{{ models.length }}</span>
    </button>

    <div v-show="!collapsed" class="group-body">
      <div
        v-for="model in models"
        :key="model.id"
        class="model-row"
        :class="{ 'is-default': isDefault(model) }"
      >
        <button
          class="star-btn"
          :class="{ active: isDefault(model) }"
          :title="isDefault(model) ? '当前默认模型' : '设为默认模型'"
          @click="emit('setDefault', model)"
        >
          <span class="material-symbols-outlined">{{ isDefault(model) ? 'star' : 'star_outline' }}</span>
        </button>

        <div class="model-info">
          <div class="model-name-line">
            <span class="model-name">{{ model.name }}</span>
            <span v-if="model.isCustom" class="badge custom">自定义</span>
          </div>
          <span v-if="model.id !== model.name" class="model-id">{{ model.id }}</span>
        </div>

        <div class="model-badges">
          <span v-if="model.contextLength" class="badge context" title="上下文长度">
            {{ formatContext(model.contextLength) }}
          </span>
          <span
            v-for="cap in CAPABILITY_BADGES"
            v-show="model.capabilities?.[cap.key]"
            :key="cap.key"
            class="badge capability"
            :title="cap.title"
          >
            <span class="material-symbols-outlined">{{ cap.icon }}</span>
            {{ cap.label }}
          </span>
        </div>

        <div class="model-actions">
          <button class="icon-btn" title="编辑模型" @click="emit('edit', model)">
            <span class="material-symbols-outlined">edit</span>
          </button>
          <button class="icon-btn danger" title="移除模型" @click="emit('remove', model)">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.model-group {
  margin-bottom: 8px;
}

.group-header {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  padding: 8px 10px;
  background: var(--bg-main);
  border: var(--border-base);
  color: var(--c-text-main);
  font-size: 0.82rem;
  font-weight: 600;
  cursor: pointer;
  text-align: left;
  transition: all 0.2s ease;
}

.group-header:hover {
  border-color: var(--c-primary);
}

.expand-icon {
  font-size: 18px;
  color: var(--c-text-muted);
  transition: transform 0.2s ease;
}

.expand-icon.collapsed {
  transform: rotate(-90deg);
}

.group-name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.group-star {
  font-size: 14px;
  color: var(--c-primary);
}

.group-count {
  font-size: 0.7rem;
  color: var(--c-text-muted);
  background: var(--c-primary-dim);
  padding: 1px 8px;
  border-radius: 8px;
}

.group-body {
  border: var(--border-base);
  border-top: none;
}

.model-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border-bottom: 1px solid rgba(128, 128, 128, 0.1);
  transition: background 0.15s ease;
}

.model-row:last-child {
  border-bottom: none;
}

.model-row:hover {
  background: var(--c-primary-dim);
}

.model-row.is-default {
  background: var(--c-primary-dim);
}

.star-btn {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  padding: 2px;
  display: flex;
}

.star-btn .material-symbols-outlined {
  font-size: 18px;
}

.star-btn:hover,
.star-btn.active {
  color: var(--c-primary);
}

.model-info {
  flex: 1;
  min-width: 0;
}

.model-name-line {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.model-name {
  font-size: 0.85rem;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.model-id {
  display: block;
  font-size: 0.7rem;
  color: var(--c-text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.model-badges {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.badge {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 6px;
  font-size: 0.65rem;
  background: var(--c-primary-dim);
  color: var(--c-primary);
  white-space: nowrap;
}

.badge .material-symbols-outlined {
  font-size: 12px;
}

.badge.custom {
  background: rgba(255, 200, 100, 0.18);
  color: #d9a441;
}

.badge.context {
  background: rgba(128, 128, 128, 0.12);
  color: var(--c-text-muted);
}

.model-actions {
  display: flex;
  gap: 2px;
  flex-shrink: 0;
  opacity: 0;
  transition: opacity 0.15s ease;
}

.model-row:hover .model-actions,
.model-row:focus-within .model-actions {
  opacity: 1;
}

.icon-btn {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  padding: 4px;
  display: flex;
}

.icon-btn .material-symbols-outlined {
  font-size: 16px;
}

.icon-btn:hover {
  color: var(--c-primary);
}

.icon-btn.danger:hover {
  color: var(--c-alert);
}
</style>
