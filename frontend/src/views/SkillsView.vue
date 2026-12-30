<script setup lang="ts">
/**
 * Skills View — .claude/skills/ 技能包
 *
 * 技能只有一种：磁盘上的技能包。这里展示的正文与资源，
 * 就是模型 load_skill / read_skill_file 拿到的同一份内容。
 *
 * 原先的「技能」（数据库预设）与「Agent 映射」两个 tab 已移除：
 * 前者本质是助手预设，已并入「助手」；后者是写死的静态映射表，
 * 与"让 agent 有需要时自行调用技能"的设计相悖。
 */
import { ref } from 'vue'
import SkillPackagePanel from '@/components/skills/SkillPackagePanel.vue'

const skillCount = ref(0)
</script>

<template>
  <div class="skills-view">
    <!-- Header -->
    <header class="view-header">
      <div class="header-left">
        <div class="header-title">
          <h1>
            <span class="material-symbols-outlined title-icon">folder_special</span>
            技能包
          </h1>
          <div class="header-badges">
            <span class="badge">
              <span class="material-symbols-outlined">folder</span>
              {{ skillCount }} 个技能包
            </span>
          </div>
        </div>
      </div>
    </header>

    <!-- Main Content -->
    <div class="view-content">
      <SkillPackagePanel @loaded="skillCount = $event" />
    </div>
  </div>
</template>

<style scoped>
.skills-view {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: var(--bg-main);
}

/* Header */
.view-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0 20px;
  height: 52px;
  min-height: 52px;
  border-bottom: 1px solid var(--c-border);
  background: var(--bg-panel);
  gap: 16px;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.header-title {
  display: flex;
  align-items: center;
  gap: 16px;
  min-width: 0;
}

.header-title h1 {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 1.05rem;
  font-weight: 600;
  margin: 0;
  color: var(--c-text-main);
  white-space: nowrap;
}

.title-icon {
  font-size: 22px;
  color: var(--c-primary);
}

.header-badges {
  display: flex;
  gap: 8px;
}

.badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 10px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  font-size: 0.8rem;
  color: var(--c-text-muted);
  font-variant-numeric: tabular-nums;
}

.badge .material-symbols-outlined {
  font-size: 15px;
}

/* Content */
.view-content {
  flex: 1;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

@media (max-width: 768px) {
  .header-badges {
    display: none;
  }
}
</style>
