<script setup lang="ts">
import { ref, onMounted } from 'vue'
import HudCard from '@/components/common/HudCard.vue'
import { getAgents, restartAgent, type Agent } from '@/api/agents'

const loading = ref(true)
const error = ref<string | null>(null)
const agents = ref<Agent[]>([])

async function loadAgents() {
  try {
    loading.value = true
    error.value = null
    const data = await getAgents()
    agents.value = data.agents
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'Failed to load agents'
    console.error('Agents load error:', err)
  } finally {
    loading.value = false
  }
}

async function handleRestart(agentId: string) {
  try {
    await restartAgent(agentId)
    await loadAgents() // 重新加载状态
  } catch (err) {
    console.error('Restart agent error:', err)
  }
}

onMounted(loadAgents)

function getStatusColor(status: string): string {
  switch (status) {
    case 'running': return 'var(--c-secondary)'
    case 'error': return 'var(--c-alert)'
    default: return 'var(--c-text-muted)'
  }
}

function formatLastActive(timestamp?: string): string {
  if (!timestamp) return 'Never'
  const date = new Date(timestamp)
  const now = new Date()
  const diff = now.getTime() - date.getTime()

  if (diff < 60000) return 'Just now'
  if (diff < 3600000) return `${Math.floor(diff / 60000)} min ago`
  if (diff < 86400000) return `${Math.floor(diff / 3600000)} hours ago`
  return date.toLocaleDateString()
}
</script>

<template>
  <div>
    <!-- Page Header -->
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 30px;">
      <div>
        <h1 style="font-size: 2rem; margin-bottom: 8px;">AGENTS</h1>
        <p class="text-muted">Monitor and manage analysis agents</p>
      </div>
      <button class="btn-cyber" @click="loadAgents">
        <span class="material-symbols-outlined">refresh</span>
        REFRESH
      </button>
    </div>

    <!-- Loading State -->
    <div v-if="loading" style="text-align: center; padding: 40px;">
      <span class="material-symbols-outlined text-cyan" style="font-size: 48px; animation: spin 1s linear infinite;">sync</span>
      <p class="text-muted" style="margin-top: 16px;">Loading agents...</p>
    </div>

    <!-- Error State -->
    <HudCard v-else-if="error" style="text-align: center; padding: 40px;">
      <span class="material-symbols-outlined text-red" style="font-size: 48px;">error</span>
      <p style="margin-top: 16px;">{{ error }}</p>
      <button class="btn-cyber" style="margin-top: 16px;" @click="loadAgents">Retry</button>
    </HudCard>

    <!-- Agent Cards -->
    <div v-else style="display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 20px;">
      <HudCard v-for="agent in agents" :key="agent.id">
        <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 16px;">
          <div>
            <h3 style="font-size: 1.1rem; margin-bottom: 4px;">{{ agent.name }}</h3>
            <div class="text-muted" style="font-size: 0.85rem;">{{ agent.role }}</div>
          </div>
          <div
            style="width: 10px; height: 10px; border-radius: 50%;"
            :style="{ background: getStatusColor(agent.status) }"
          ></div>
        </div>

        <div v-if="agent.current_task" class="text-muted" style="font-size: 0.8rem; margin-bottom: 12px;">
          <span class="material-symbols-outlined" style="font-size: 14px; vertical-align: middle;">task</span>
          {{ agent.current_task }}
        </div>

        <div style="display: flex; justify-content: space-between; align-items: center;">
          <div class="text-muted" style="font-size: 0.8rem;">
            <span class="material-symbols-outlined" style="font-size: 14px; vertical-align: middle;">schedule</span>
            {{ formatLastActive(agent.last_active) }}
          </div>
          <div style="display: flex; align-items: center; gap: 12px;">
            <span
              :style="{
                fontSize: '0.75rem',
                textTransform: 'uppercase',
                color: getStatusColor(agent.status),
              }"
            >
              {{ agent.status }}
            </span>
            <button
              v-if="agent.status === 'error'"
              class="btn-cyber btn-sm"
              @click="handleRestart(agent.id)"
            >
              RESTART
            </button>
          </div>
        </div>

        <div style="margin-top: 12px; padding-top: 12px; border-top: var(--border-base);">
          <div class="text-muted" style="font-size: 0.75rem;">
            Tasks completed: {{ agent.tasks_completed }}
          </div>
        </div>
      </HudCard>
    </div>
  </div>
</template>

<style scoped>
@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
