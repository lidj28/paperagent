<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { getAssistants } from '@/api/assistants'
import { useAssistantsStore } from '@/stores/assistants'
import { useToast } from '@/composables/useToast'
import type { Assistant } from '@/types/assistant'
import WorkspaceDialog from '@/components/workspace/WorkspaceDialog.vue'
import { failureReason } from '@/components/workspace/discoveryState'
import '@/components/workspace/discovery.css'

const props = defineProps<{ content: string }>()
const emit = defineEmits<{ close: [] }>()
const assistants = useAssistantsStore()
const toast = useToast()
const items = ref<Assistant[]>([])
const selectedId = ref('')
const append = ref(false)
const selected = computed(() => items.value.find(a => a.id === selectedId.value))
const loading = ref(true)
const saving = ref(false)
const error = ref('')
const preview = computed(() => append.value && selected.value?.systemPrompt
  ? selected.value.systemPrompt + '\n\n' + props.content
  : props.content)

async function load() {
  loading.value = true
  error.value = ''
  try {
    items.value = (await getAssistants()).assistants
  } catch (e) {
    error.value = failureReason(e)
  } finally {
    loading.value = false
  }
}

async function apply() {
  const assistant = selected.value
  if (!assistant || saving.value) return
  saving.value = true
  error.value = ''
  try {
    const systemPrompt = preview.value
    const updated = await assistants.updateAssistant(assistant.id, { systemPrompt })
    if (!updated || updated.systemPrompt !== systemPrompt) {
      error.value = '助手提示词保存失败，请重试'
      return
    }
    toast.success('已更新「' + updated.name + '」的系统提示词')
    emit('close')
  } finally {
    saving.value = false
  }
}
onMounted(load)
</script>

<template>
  <WorkspaceDialog title="应用系统提示词" icon="psychology" @close="!saving && emit('close')">
    <div class="pw-form">
      <p v-if="loading">正在读取助手…</p>
      <p v-else-if="!items.length && !error">请先在助手页创建助手。</p>
      <label v-else>目标助手
        <select v-model="selectedId" :disabled="saving" @change="append = false">
          <option value="" disabled>请选择助手</option>
          <option v-for="item in items" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
      </label>
      <template v-if="selected?.systemPrompt">
        <details><summary>查看原系统提示词</summary><p class="preview">{{ selected.systemPrompt }}</p></details>
        <label><input v-model="append" type="checkbox" :disabled="saving" /> 保留原提示词，将模板追加到末尾</label>
        <small v-if="!append" class="pw-hint">应用后将替换此助手原有的系统提示词。</small>
      </template>
      <div class="preview">{{ preview }}</div>
      <small class="pw-hint">下次发送消息时生效。设置了独立提示词的话题仍优先使用话题设置。</small>
      <p v-if="error" role="alert" class="pw-error">{{ error }}
        <button v-if="!items.length" class="pw-link" @click="load">重试</button>
      </p>
    </div>
    <template #footer>
      <button class="pw-btn" :disabled="saving" @click="emit('close')">取消</button>
      <button class="pw-btn primary" :disabled="!selected || saving" @click="apply">应用到助手</button>
    </template>
  </WorkspaceDialog>
</template>

<style scoped>
.preview {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  max-height: 32vh;
  overflow: auto;
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  line-height: 1.65;
  user-select: text;
}
</style>
