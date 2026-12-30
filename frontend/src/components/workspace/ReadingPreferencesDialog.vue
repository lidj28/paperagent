<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  getOnboardingQuestions,
  submitOnboarding,
  getPreferences,
  type OnboardingQuestion,
} from '@/api/paperFeed'
import { failureReason } from './discoveryState'
import WorkspaceDialog from './WorkspaceDialog.vue'

const emit = defineEmits<{ close: []; saved: [] }>()
const busy = ref(false)
const papers = ref<OnboardingQuestion[]>([])
const choices = ref<Record<string, boolean>>({})
const topics = ref<string[]>([])
const error = ref('')
onMounted(async () => {
  busy.value = true
  try {
    const [result, data] = await Promise.all([getOnboardingQuestions(5), getPreferences()])
    papers.value = result.questions || []
    topics.value = Object.keys(data.profile?.topic_weights || {})
      .filter((t) => data.profile.topic_weights[t] > 0)
      .slice(0, 8)
  } catch (e) {
    error.value = failureReason(e)
  } finally {
    busy.value = false
  }
})
async function save() {
  busy.value = true
  try {
    await submitOnboarding(
      Object.entries(choices.value).map(([paper_id, interested]) => ({ paper_id, interested })),
    )
    emit('saved')
  } catch (e) {
    error.value = failureReason(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <WorkspaceDialog title="阅读偏好" icon="interests" @close="emit('close')">
    <div class="pw-note">
      <strong v-if="topics.length">关注主题 · {{ topics.join('、') }}</strong>
      收藏、阅读和反馈会影响排序。推荐包含快筛建议深读的论文，以及至少 6
      分且没有标为跳过或依据不足的分析结果。已读、在读、收藏或已移除的论文会隐藏。
    </div>
    <p v-if="error" class="pw-error">{{ error }}</p>
    <p v-if="busy" class="pw-hint">正在更新偏好…</p>
    <section v-for="p in papers" :key="p.id">
      <p>{{ p.title }}</p>
      <div class="pw-inline">
        <button
          v-for="choice in [true, false]"
          :key="String(choice)"
          class="pw-btn"
          :class="{ primary: choices[p.id] === choice }"
          @click="choices[p.id] = choice"
        >
          {{ choice ? '感兴趣' : '不感兴趣' }}
        </button>
      </div>
    </section>
    <template #footer>
      <button class="pw-btn" @click="emit('close')">关闭</button>
      <button
        v-if="papers.length"
        class="pw-btn primary"
        :disabled="busy || !Object.keys(choices).length"
        @click="save"
      >
        保存偏好
      </button>
    </template>
  </WorkspaceDialog>
</template>
<style scoped>
section {
  padding: 14px 0;
  border-bottom: 1px solid var(--line);
}
p {
  font-size: 14px;
  line-height: 1.5;
  margin: 0 0 8px;
}
</style>
