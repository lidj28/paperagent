<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import PapersPanel from '@/components/workspace/PapersPanel.vue'
import AgentProfilesPanel from '@/components/workspace/AgentProfilesPanel.vue'
import SchedulerPanel from '@/components/workspace/SchedulerPanel.vue'
import ResearchPanel from '@/components/research/ResearchPanel.vue'
import RecommendationPanel from '@/components/workspace/RecommendationPanel.vue'
import '@/components/workspace/discovery.css'

const route = useRoute()
const router = useRouter()
const tabs = [
  { key: 'papers', label: '论文库', icon: 'library_books' },
  { key: 'recommended', label: '为我推荐', icon: 'auto_awesome' },
  { key: 'research', label: '我的研究', icon: 'bookmarks' },
  { key: 'profiles', label: '分析配置', icon: 'tune' },
  { key: 'scheduler', label: '定时任务', icon: 'event_repeat' },
]
const active = computed(() => tabs.find((t) => t.key === route.query.tab)?.key || 'papers')
function navigate(tab: string) {
  return router.replace({
    name: 'papers',
    query: {
      ...route.query,
      project: undefined,
      memory: undefined,
      interest: undefined,
      matched: undefined,
      direction: undefined,
      view: undefined,
      tab: tab === 'papers' ? undefined : tab,
    },
  })
}
</script>

<template>
  <div class="paper-workspace">
    <header class="pw-header pw-between">
      <nav aria-label="论文工作台">
        <button
          v-for="tab in tabs"
          :key="tab.key"
          :class="{ chosen: active === tab.key }"
          :aria-current="active === tab.key ? 'page' : undefined"
          :aria-label="tab.label"
          @click="navigate(tab.key)"
        >
          <span class="material-symbols-outlined" aria-hidden="true">{{ tab.icon }}</span
          >{{ tab.label }}
        </button>
      </nav>
    </header>
    <div class="pw-content" :class="{ settings: active !== 'recommended' && active !== 'research' }">
      <KeepAlive>
        <PapersPanel v-if="active === 'papers'" />
        <RecommendationPanel v-else-if="active === 'recommended'" />
        <ResearchPanel v-else-if="active === 'research'" />
        <AgentProfilesPanel v-else-if="active === 'profiles'" />
        <SchedulerPanel v-else />
      </KeepAlive>
    </div>
  </div>
</template>
