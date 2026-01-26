<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Icon } from '@iconify/vue'
import {
  NButton,
  NTag,
  NCollapse,
  NCollapseItem,
  NInput,
  NSpin,
  NEmpty,
  NScrollbar,
  NTabs,
  NTabPane,
} from 'naive-ui'
import { useLecturesStore } from '@/stores/lectures'
import MathDisplay from '@/components/lecture/MathDisplay.vue'
import AppSkeleton from '@/components/common/AppSkeleton.vue'

const route = useRoute()
const router = useRouter()
const lecturesStore = useLecturesStore()

// 当前活跃的章节
const activeSection = ref<string>('')

// 右侧面板当前标签
const rightPanelTab = ref<string>('qa')

// 问答相关
const qaQuestion = ref('')
const qaContainerRef = ref<HTMLDivElement>()

// 计算属性
const lecture = computed(() => lecturesStore.currentLecture)
const isLoading = computed(() => lecturesStore.loading)
const qaMessages = computed(() => lecturesStore.qaMessages)
const qaLoading = computed(() => lecturesStore.qaLoading)

// 难度徽章
const difficultyInfo: Record<string, { color: string; text: string; icon: string }> = {
  beginner: { color: 'text-green-600', text: '入门级', icon: 'lucide:zap' },
  intermediate: { color: 'text-amber-600', text: '进阶级', icon: 'lucide:flame' },
  advanced: { color: 'text-red-600', text: '高级', icon: 'lucide:rocket' },
}

// 精读模式
const modeInfo: Record<string, { color: string; text: string; icon: string }> = {
  quick: { color: 'text-blue-600', text: '速读模式', icon: 'lucide:zap' },
  deep: { color: 'text-purple-600', text: '深度模式', icon: 'lucide:brain' },
}

onMounted(async () => {
  const lectureId = route.params.id as string
  if (lectureId) {
    await lecturesStore.fetchLecture(lectureId)

    // 默认选中第一个章节
    if (lecture.value?.sections.length) {
      activeSection.value = lecture.value.sections[0].id
    }
  }
})

onUnmounted(() => {
  lecturesStore.reset()
})

// 滚动到章节
function scrollToSection(sectionId: string) {
  activeSection.value = sectionId
  const element = document.getElementById(`section-${sectionId}`)
  if (element) {
    element.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
}

// 发送问题
async function sendQuestion() {
  if (!qaQuestion.value.trim()) return

  const question = qaQuestion.value.trim()
  qaQuestion.value = ''

  await lecturesStore.askQuestion(question)

  // 滚动到底部
  await nextTick()
  if (qaContainerRef.value) {
    qaContainerRef.value.scrollTop = qaContainerRef.value.scrollHeight
  }
}

// 清空问答
function clearQA() {
  lecturesStore.clearQASession()
}

// 返回列表
function goBack() {
  router.push('/lectures')
}
</script>

<template>
  <div class="h-[calc(100vh-4rem)] flex">
    <!-- 左侧：章节导航 -->
    <aside class="w-64 border-r border-slate-200 bg-slate-50 flex flex-col">
      <!-- 返回按钮 -->
      <div class="p-4 border-b border-slate-200">
        <NButton text @click="goBack" class="text-slate-600 hover:text-primary-600">
          <Icon icon="lucide:arrow-left" class="mr-1" />
          返回列表
        </NButton>
      </div>

      <!-- 论文标题 -->
      <div class="p-4 border-b border-slate-200">
        <h2 class="font-medium text-slate-800 line-clamp-2">
          {{ lecture?.paper_title || '加载中...' }}
        </h2>
        <div v-if="lecture" class="mt-2 flex flex-wrap gap-2">
          <!-- 精读模式 -->
          <span
            v-if="lecture.mode"
            :class="['flex items-center gap-1 text-xs', modeInfo[lecture.mode]?.color || 'text-slate-500']"
          >
            <Icon :icon="modeInfo[lecture.mode]?.icon || 'lucide:book'" class="w-3 h-3" />
            {{ modeInfo[lecture.mode]?.text || lecture.mode }}
          </span>
          <!-- 难度 -->
          <span
            v-if="lecture.difficulty_level"
            :class="['flex items-center gap-1 text-xs', difficultyInfo[lecture.difficulty_level]?.color]"
          >
            <Icon :icon="difficultyInfo[lecture.difficulty_level]?.icon || 'lucide:info'" class="w-3 h-3" />
            {{ difficultyInfo[lecture.difficulty_level]?.text }}
          </span>
          <span class="flex items-center gap-1 text-xs text-slate-500">
            <Icon icon="lucide:clock" class="w-3 h-3" />
            {{ lecture.estimated_reading_time }} 分钟
          </span>
        </div>
        <!-- 一句话总结 -->
        <p v-if="lecture?.overview?.one_sentence" class="mt-2 text-xs text-slate-600 italic">
          "{{ lecture.overview.one_sentence }}"
        </p>
      </div>

      <!-- 章节列表 -->
      <NScrollbar class="flex-1">
        <nav class="p-2">
          <div
            v-for="section in lecture?.sections || []"
            :key="section.id"
            :class="[
              'px-3 py-2 rounded-lg cursor-pointer text-sm transition-colors',
              activeSection === section.id
                ? 'bg-primary-100 text-primary-700 font-medium'
                : 'text-slate-600 hover:bg-slate-100'
            ]"
            @click="scrollToSection(section.id)"
          >
            <div class="flex items-center gap-2">
              <span class="w-5 h-5 rounded-full bg-slate-200 text-xs flex items-center justify-center">
                {{ section.order + 1 }}
              </span>
              {{ section.title }}
            </div>
            <div v-if="section.math_concepts.length > 0" class="mt-1 ml-7 text-xs text-slate-400">
              {{ section.math_concepts.length }} 个数学概念
            </div>
          </div>
        </nav>
      </NScrollbar>

      <!-- 前置知识 -->
      <div v-if="lecture?.prerequisites.length" class="p-4 border-t border-slate-200">
        <h4 class="text-xs font-medium text-slate-500 mb-2">前置知识</h4>
        <div class="flex flex-wrap gap-1">
          <NTag v-for="prereq in lecture.prerequisites" :key="prereq" size="tiny" round>
            {{ prereq }}
          </NTag>
        </div>
      </div>
    </aside>

    <!-- 中间：内容区域 -->
    <main class="flex-1 overflow-y-auto">
      <!-- 加载中 -->
      <div v-if="isLoading" class="p-8">
        <AppSkeleton :rows="10" />
      </div>

      <!-- 空状态 -->
      <NEmpty v-else-if="!lecture" description="精讲不存在" class="py-20">
        <template #extra>
          <NButton @click="goBack">返回列表</NButton>
        </template>
      </NEmpty>

      <!-- 内容 -->
      <div v-else class="max-w-4xl mx-auto p-8">
        <!-- 概览信息 -->
        <div v-if="lecture.overview" class="mb-8 p-6 bg-gradient-to-r from-primary-50 to-blue-50 rounded-xl">
          <!-- 适合阅读人群 -->
          <div v-if="lecture.overview.who_should_read?.length" class="mb-4">
            <h4 class="font-medium text-slate-700 mb-2 flex items-center gap-2">
              <Icon icon="lucide:users" class="text-primary-600" />
              适合阅读人群
            </h4>
            <div class="flex flex-wrap gap-2">
              <NTag v-for="who in lecture.overview.who_should_read" :key="who" type="info" round>
                {{ who }}
              </NTag>
            </div>
          </div>
          <!-- 风险/局限性 -->
          <div v-if="lecture.overview.risks?.length">
            <h4 class="font-medium text-slate-700 mb-2 flex items-center gap-2">
              <Icon icon="lucide:alert-triangle" class="text-amber-600" />
              注意事项
            </h4>
            <ul class="space-y-1">
              <li
                v-for="(risk, idx) in lecture.overview.risks"
                :key="idx"
                class="flex items-start gap-2 text-sm text-slate-600"
              >
                <Icon icon="lucide:info" class="w-4 h-4 mt-0.5 flex-shrink-0 text-amber-500" />
                {{ risk }}
              </li>
            </ul>
          </div>
        </div>

        <!-- 章节内容 -->
        <div
          v-for="section in lecture.sections"
          :key="section.id"
          :id="`section-${section.id}`"
          class="mb-12"
        >
          <!-- 章节标题 -->
          <h2 class="text-2xl font-bold text-slate-800 mb-4 flex items-center gap-2">
            <span class="w-8 h-8 rounded-full bg-primary-100 text-primary-700 text-sm flex items-center justify-center">
              {{ section.order + 1 }}
            </span>
            {{ section.title }}
          </h2>

          <!-- 章节内容（支持LaTeX） -->
          <div class="prose prose-slate max-w-none">
            <MathDisplay :content="section.content" />
          </div>

          <!-- 数学概念展开 -->
          <div v-if="section.math_concepts.length > 0" class="mt-6">
            <h3 class="text-lg font-semibold text-slate-700 mb-3 flex items-center gap-2">
              <Icon icon="lucide:function-square" class="text-primary-600" />
              数学概念详解
            </h3>
            <NCollapse>
              <NCollapseItem
                v-for="concept in section.math_concepts"
                :key="concept.name"
                :title="concept.name"
                :name="concept.name"
              >
                <div class="space-y-4 text-sm">
                  <!-- 定义 -->
                  <div v-if="concept.definition">
                    <span class="font-medium text-slate-700">定义：</span>
                    <span class="text-slate-600">{{ concept.definition }}</span>
                  </div>

                  <!-- 公式 -->
                  <div v-if="concept.formula">
                    <span class="font-medium text-slate-700">公式：</span>
                    <div class="mt-1 p-3 bg-slate-50 rounded-lg">
                      <MathDisplay :content="concept.formula" />
                    </div>
                  </div>

                  <!-- 推导 -->
                  <div v-if="concept.derivation">
                    <span class="font-medium text-slate-700">推导过程：</span>
                    <div class="mt-1 p-3 bg-slate-50 rounded-lg">
                      <MathDisplay :content="concept.derivation" />
                    </div>
                  </div>

                  <!-- 直觉 -->
                  <div v-if="concept.intuition">
                    <span class="font-medium text-slate-700">直觉理解：</span>
                    <p class="text-slate-600 mt-1">{{ concept.intuition }}</p>
                  </div>

                  <!-- 应用 -->
                  <div v-if="concept.applications.length > 0">
                    <span class="font-medium text-slate-700">应用场景：</span>
                    <ul class="list-disc list-inside text-slate-600 mt-1">
                      <li v-for="app in concept.applications" :key="app">{{ app }}</li>
                    </ul>
                  </div>
                </div>
              </NCollapseItem>
            </NCollapse>
          </div>

          <!-- 关键要点 -->
          <div v-if="section.key_points.length > 0" class="mt-6 p-4 bg-primary-50 rounded-lg">
            <h4 class="font-medium text-primary-800 mb-2 flex items-center gap-2">
              <Icon icon="lucide:key" />
              关键要点
            </h4>
            <ul class="space-y-1">
              <li
                v-for="(point, index) in section.key_points"
                :key="index"
                class="flex items-start gap-2 text-sm text-primary-700"
              >
                <Icon icon="lucide:check" class="w-4 h-4 mt-0.5 flex-shrink-0" />
                {{ point }}
              </li>
            </ul>
          </div>
        </div>

        <!-- 总结 -->
        <div v-if="lecture.summary" class="mt-8 p-6 bg-slate-100 rounded-lg">
          <h3 class="text-lg font-semibold text-slate-800 mb-3">总结</h3>
          <p class="text-slate-600">{{ lecture.summary }}</p>
        </div>

        <!-- 可复现清单 -->
        <div v-if="lecture.repro_checklist?.length" class="mt-8 p-6 bg-emerald-50 rounded-lg">
          <h3 class="text-lg font-semibold text-emerald-800 mb-3 flex items-center gap-2">
            <Icon icon="lucide:clipboard-check" />
            可复现清单
          </h3>
          <p class="text-sm text-emerald-600 mb-3">复现此论文所需的关键步骤和资源</p>
          <ul class="space-y-2">
            <li
              v-for="(item, idx) in lecture.repro_checklist"
              :key="idx"
              class="flex items-start gap-3 text-sm text-emerald-700"
            >
              <input type="checkbox" class="mt-1 accent-emerald-600" />
              <span>{{ item }}</span>
            </li>
          </ul>
        </div>

        <!-- 关键图表 -->
        <div v-if="lecture.key_figures?.length || lecture.key_tables?.length" class="mt-8 p-6 bg-violet-50 rounded-lg">
          <h3 class="text-lg font-semibold text-violet-800 mb-3 flex items-center gap-2">
            <Icon icon="lucide:image" />
            关键图表
          </h3>
          <div class="flex flex-wrap gap-2">
            <NTag v-for="fig in lecture.key_figures" :key="fig" type="info">
              <Icon icon="lucide:image" class="w-3 h-3 mr-1" />
              {{ fig }}
            </NTag>
            <NTag v-for="tbl in lecture.key_tables" :key="tbl" type="warning">
              <Icon icon="lucide:table" class="w-3 h-3 mr-1" />
              {{ tbl }}
            </NTag>
          </div>
        </div>
      </div>
    </main>

    <!-- 右侧：问答和术语表面板 -->
    <aside class="w-80 border-l border-slate-200 flex flex-col bg-white">
      <!-- 标签页 -->
      <NTabs v-model:value="rightPanelTab" type="line" size="small" class="px-2 pt-2">
        <NTabPane name="qa" tab="问答">
          <template #tab>
            <div class="flex items-center gap-1">
              <Icon icon="lucide:message-circle" class="w-4 h-4" />
              问答
            </div>
          </template>
        </NTabPane>
        <NTabPane name="glossary" tab="术语表">
          <template #tab>
            <div class="flex items-center gap-1">
              <Icon icon="lucide:book-open" class="w-4 h-4" />
              术语表
              <span v-if="lecture?.glossary?.length" class="ml-1 px-1.5 py-0.5 text-xs bg-slate-200 rounded-full">
                {{ lecture.glossary.length }}
              </span>
            </div>
          </template>
        </NTabPane>
      </NTabs>

      <!-- 问答内容 -->
      <template v-if="rightPanelTab === 'qa'">
        <!-- 清空按钮 -->
        <div v-if="qaMessages.length > 0" class="px-4 py-2 border-b border-slate-100 flex justify-end">
          <NButton text size="small" @click="clearQA">
            <Icon icon="lucide:trash-2" class="w-4 h-4 mr-1" />
            清空
          </NButton>
        </div>

        <!-- 消息列表 -->
        <div ref="qaContainerRef" class="flex-1 overflow-y-auto p-4 space-y-4">
          <!-- 空状态 -->
          <div v-if="qaMessages.length === 0" class="text-center text-slate-400 py-8">
            <Icon icon="lucide:message-square" class="w-12 h-12 mx-auto mb-2 opacity-50" />
            <p class="text-sm">询问关于论文的任何问题</p>
          </div>

          <!-- 消息 -->
          <div
            v-for="(msg, index) in qaMessages"
            :key="index"
            :class="[
              'p-3 rounded-lg text-sm',
              msg.role === 'user'
                ? 'bg-primary-100 text-primary-800 ml-8'
                : 'bg-slate-100 text-slate-700 mr-8'
            ]"
          >
            <MathDisplay :content="msg.content" />
          </div>

          <!-- 加载中 -->
          <div v-if="qaLoading" class="flex justify-center py-4">
            <NSpin size="small" />
          </div>
        </div>

        <!-- 输入框 -->
        <div class="p-4 border-t border-slate-200">
          <div class="flex gap-2">
            <NInput
              v-model:value="qaQuestion"
              placeholder="输入问题..."
              :disabled="qaLoading || !lecture"
              @keyup.enter="sendQuestion"
            />
            <NButton
              type="primary"
              :disabled="!qaQuestion.trim() || qaLoading || !lecture"
              @click="sendQuestion"
            >
              <Icon icon="lucide:send" />
            </NButton>
          </div>
          <p class="mt-2 text-xs text-slate-400">
            基于论文内容回答，支持数学公式
          </p>
        </div>
      </template>

      <!-- 术语表内容 -->
      <template v-else-if="rightPanelTab === 'glossary'">
        <div class="flex-1 overflow-y-auto p-4">
          <!-- 空状态 -->
          <div v-if="!lecture?.glossary?.length" class="text-center text-slate-400 py-8">
            <Icon icon="lucide:book-open" class="w-12 h-12 mx-auto mb-2 opacity-50" />
            <p class="text-sm">暂无术语表</p>
          </div>

          <!-- 术语列表 -->
          <div v-else class="space-y-3">
            <div
              v-for="term in lecture.glossary"
              :key="term.term"
              class="p-3 bg-slate-50 rounded-lg hover:bg-slate-100 transition-colors"
            >
              <h4 class="font-medium text-slate-800 flex items-center gap-2">
                <Icon icon="lucide:bookmark" class="w-4 h-4 text-primary-600" />
                {{ term.term }}
              </h4>
              <p class="mt-1 text-sm text-slate-600">{{ term.definition }}</p>
              <!-- 相关元素 -->
              <div v-if="term.related_elements?.length" class="mt-2 flex flex-wrap gap-1">
                <NTag
                  v-for="el in term.related_elements"
                  :key="el"
                  size="tiny"
                  type="info"
                >
                  {{ el }}
                </NTag>
              </div>
            </div>
          </div>
        </div>
      </template>
    </aside>
  </div>
</template>

<style scoped>
.line-clamp-2 {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
</style>
