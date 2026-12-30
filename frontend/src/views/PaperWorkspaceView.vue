<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import PapersPanel from '@/components/workspace/PapersPanel.vue'
import SchedulerPanel from '@/components/workspace/SchedulerPanel.vue'
import ResearchPanel from '@/components/research/ResearchPanel.vue'

const route = useRoute()
const router = useRouter()
const tabs = [
  { key: 'papers', label: '论文库', icon: 'library_books' },
  { key: 'recommended', label: '为我推荐', icon: 'auto_awesome' },
  { key: 'research', label: '我的研究', icon: 'bookmarks' },
  { key: 'scheduler', label: '订阅与定时', icon: 'event_repeat' },
]
const active = computed(() => tabs.find((t) => t.key === route.query.tab)?.key || 'papers')
const browsing = computed(() => ['papers', 'recommended'].includes(active.value))
const panel = ref<InstanceType<typeof PapersPanel>>()
const running = ref(false)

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
async function viewSubscription(id: string, name: string) {
  await navigate('papers')
  await nextTick()
  panel.value?.subscription(id, name)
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
      <div v-if="browsing" class="pw-inline">
        <button
          class="pw-btn"
          aria-label="任务记录"
          :class="{ marked: running }"
          @click="panel?.history()"
        >
          <span class="material-symbols-outlined" aria-hidden="true">{{
            running ? 'pending' : 'history'
          }}</span>
          {{ running ? '任务进行中' : '任务记录' }}
        </button>
        <button
          class="pw-btn primary"
          aria-label="采集论文"
          :disabled="running"
          @click="panel?.collect()"
        >
          <span class="material-symbols-outlined" aria-hidden="true">add</span>采集论文
        </button>
      </div>
    </header>
    <div class="pw-content" :class="{ settings: !browsing && active !== 'research' }">
      <KeepAlive>
        <PapersPanel
          v-if="browsing"
          ref="panel"
          :recommended="active === 'recommended'"
          @running="running = $event"
          @library="navigate('papers')"
        />
        <ResearchPanel v-else-if="active === 'research'" />
        <SchedulerPanel v-else @view-subscription="viewSubscription" />
      </KeepAlive>
    </div>
  </div>
</template>
