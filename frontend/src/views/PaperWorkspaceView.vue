<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import PapersPanel from '@/components/workspace/PapersPanel.vue'
import AgentProfilesPanel from '@/components/workspace/AgentProfilesPanel.vue'
import SchedulerPanel from '@/components/workspace/SchedulerPanel.vue'

const route = useRoute()
const router = useRouter()

const tabs = [
  { key: 'papers', label: '论文', icon: 'library_books' },
  { key: 'profiles', label: '分析Agent', icon: 'tune' },
  { key: 'scheduler', label: '定时任务', icon: 'schedule' },
]

const activeTab = ref((route.query.tab as string) || 'papers')

watch(activeTab, (val) => {
  router.replace({ query: { ...route.query, tab: val } })
})

watch(() => route.query.tab, (val) => {
  if (val && typeof val === 'string' && tabs.some(t => t.key === val)) {
    activeTab.value = val
  }
})
</script>

<template>
  <div class="paper-workspace">
    <div class="workspace-tabs">
      <button
        v-for="tab in tabs"
        :key="tab.key"
        :class="['tab-btn', { active: activeTab === tab.key }]"
        @click="activeTab = tab.key"
      >
        <span class="material-symbols-outlined">{{ tab.icon }}</span>
        {{ tab.label }}
      </button>
    </div>

    <div class="workspace-content">
      <KeepAlive>
        <PapersPanel v-if="activeTab === 'papers'" />
        <AgentProfilesPanel v-else-if="activeTab === 'profiles'" />
        <SchedulerPanel v-else-if="activeTab === 'scheduler'" />
      </KeepAlive>
    </div>
  </div>
</template>

<style scoped>
.paper-workspace {
  height: 100%;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.workspace-tabs {
  display: flex;
  gap: 4px;
  padding: 12px 24px 0;
  border-bottom: 1px solid var(--border-base);
  flex-shrink: 0;
}

.tab-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 10px 20px;
  background: transparent;
  color: var(--c-text-muted);
  border: 1px solid transparent;
  border-bottom: 2px solid transparent;
  border-radius: 6px 6px 0 0;
  cursor: pointer;
  font-size: 14px;
  font-family: inherit;
  transition: all 0.2s;
  white-space: nowrap;
}

.tab-btn .material-symbols-outlined {
  font-size: 18px;
}

.tab-btn:hover {
  color: var(--c-text-main);
  background: var(--c-primary-dim);
}

.tab-btn.active {
  color: var(--c-primary);
  border-color: var(--border-base);
  border-bottom-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.workspace-content {
  flex: 1;
  overflow: auto;
  padding: 20px 24px;
}
</style>
