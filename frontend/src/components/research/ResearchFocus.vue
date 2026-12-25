<script setup lang="ts">
import { onActivated, onMounted, ref } from 'vue'
import { focusProject, listProjects, type Project } from '@/api/research'
import { failureReason } from '../workspace/discoveryState'
import { useToast } from '@/composables/useToast'

const props = defineProps<{ only: boolean }>()
const emit = defineEmits<{ changed: [only: boolean] }>()
const toast = useToast()
const items = ref<Project[]>([])
const active = ref('')
const automatic = ref(false)
const ready = ref(false)
const saving = ref(false)
let first = true
let version = 0
async function load() {
  const id = ++version
  try {
    const data = await listProjects()
    if (id !== version) return
    items.value = data.projects
    active.value = data.active_project_id || (data.automatic ? 'automatic' : '')
    automatic.value = data.automatic_enabled
    ready.value = true
    if (!active.value && props.only) emit('changed', false)
  } catch (e) {
    toast.error(failureReason(e))
  }
}
onMounted(load)
defineExpose({ reload: load })
onActivated(() => {
  if (!first) void load()
  first = false
})
async function choose(event: Event) {
  const input = event.target as HTMLSelectElement
  const id = input.value
  saving.value = true
  ++version
  try {
    await focusProject(id === 'automatic' ? null : id || null, id === 'automatic')
    active.value = id
    emit('changed', !!id && props.only)
  } catch (e) {
    input.value = active.value
    toast.error(failureReason(e))
    await load()
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div v-if="ready" class="focus-row">
    <label
      >推荐依据
      <select aria-label="推荐课题" :value="active" :disabled="saving" @change="choose">
        <option v-if="automatic" value="automatic">自动研究方向</option>
        <option value="">常规推荐</option>
        <option v-for="p in items" :key="p.id" :value="p.id">{{ p.name }}</option>
      </select>
    </label>
    <label v-if="active" class="pw-check">
      <input
        type="checkbox"
        :aria-label="active === 'automatic' ? '仅看方向匹配' : '仅看课题匹配'"
        :checked="only"
        :disabled="saving"
        @change="emit('changed', !only)"
      />{{ active === 'automatic' ? '仅看方向匹配' : '仅看课题匹配' }}
    </label>
    <router-link
      class="pw-link"
      :to="{
        name: 'papers',
        query:
          active && active !== 'automatic'
            ? { tab: 'research', project: active }
            : { tab: 'research', view: 'automatic' },
      }"
      >{{ active && active !== 'automatic' ? '管理课题' : '管理方向' }}</router-link
    >
  </div>
</template>
<style scoped>
.focus-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 0 18px 12px;
  flex-wrap: wrap;
}
.focus-row label {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--muted);
  font-size: 13px;
  white-space: nowrap;
  max-width: 100%;
  min-width: 0;
}
.focus-row select {
  flex: 1;
  min-width: 0;
  max-width: 230px;
  text-overflow: ellipsis;
}
</style>
