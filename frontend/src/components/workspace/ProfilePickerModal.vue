<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { getAgentProfiles, type AgentProfile } from '@/api/agentProfiles'

const emit = defineEmits<{
  select: [profile: AgentProfile]
  close: []
}>()

const profiles = ref<AgentProfile[]>([])
const loading = ref(true)

const complexityColors: Record<string, string> = {
  quick: '#00F2FF',
  standard: '#00FF9D',
  deep: '#FFA500',
  research: '#FF6B6B',
}

const complexityLabels: Record<string, string> = {
  quick: '快速',
  standard: '标准',
  deep: '深度',
  research: '科研',
}

onMounted(async () => {
  try {
    profiles.value = await getAgentProfiles()
  } catch (e) {
    console.error('Failed to load profiles', e)
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <Teleport to="body">
    <div class="modal-overlay" @click.self="emit('close')">
      <div class="modal-content">
        <div class="modal-header">
          <h3>选择分析配置</h3>
          <button class="btn-icon" @click="emit('close')">
            <span class="material-symbols-outlined">close</span>
          </button>
        </div>

        <div v-if="loading" class="loading-hint">加载中...</div>

        <div v-else class="profile-grid">
          <div
            v-for="p in profiles"
            :key="p.id"
            class="profile-card"
            @click="emit('select', p)"
          >
            <div class="profile-icon">
              <span class="material-symbols-outlined">{{ p.icon }}</span>
            </div>
            <div class="profile-info">
              <div class="profile-name">{{ p.name }}</div>
              <span
                class="complexity-badge"
                :style="{ borderColor: complexityColors[p.complexity_level], color: complexityColors[p.complexity_level] }"
              >
                {{ complexityLabels[p.complexity_level] || p.complexity_level }}
              </span>
            </div>
            <p class="profile-desc">{{ p.description }}</p>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0,0,0,0.6);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
  backdrop-filter: blur(4px);
}

.modal-content {
  background: #1a1a2e;
  border: 1px solid rgba(0,242,255,0.15);
  border-radius: 12px;
  padding: 24px;
  width: 560px;
  max-width: 90vw;
  max-height: 80vh;
  overflow-y: auto;
}

.modal-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 20px;
}

.modal-header h3 {
  margin: 0;
  font-size: 18px;
  color: #fff;
}

.btn-icon {
  background: transparent;
  border: none;
  color: rgba(255,255,255,0.5);
  cursor: pointer;
  padding: 4px;
  border-radius: 4px;
}
.btn-icon:hover { color: #fff; background: rgba(255,255,255,0.1); }

.loading-hint {
  text-align: center;
  color: rgba(255,255,255,0.4);
  padding: 40px 0;
}

.profile-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.profile-card {
  background: rgba(255,255,255,0.03);
  border: 1px solid rgba(255,255,255,0.08);
  border-radius: 10px;
  padding: 16px;
  cursor: pointer;
  transition: all 0.2s;
}

.profile-card:hover {
  border-color: rgba(0,242,255,0.3);
  background: rgba(0,242,255,0.05);
}

.profile-icon {
  margin-bottom: 8px;
}

.profile-icon .material-symbols-outlined {
  font-size: 28px;
  color: #00F2FF;
}

.profile-info {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}

.profile-name {
  font-weight: 600;
  color: #fff;
  font-size: 15px;
}

.complexity-badge {
  font-size: 11px;
  padding: 1px 8px;
  border: 1px solid;
  border-radius: 10px;
}

.profile-desc {
  font-size: 12px;
  color: rgba(255,255,255,0.45);
  margin: 0;
  line-height: 1.4;
}
</style>
