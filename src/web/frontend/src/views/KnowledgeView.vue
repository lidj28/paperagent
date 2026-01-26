<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { Icon } from '@iconify/vue'
import {
  NTabs,
  NTabPane,
  NTag,
  NButton,
  NProgress,
  NEmpty,
  NCollapse,
  NCollapseItem,
  useMessage,
} from 'naive-ui'
import { knowledgeApi } from '@/api/knowledge'
import type {
  PaperKnowledge,
  ResearchTopic,
  Recommendation,
  UserPreferences,
  KnowledgeStats,
} from '@/api/knowledge'
import AppCard from '@/components/common/AppCard.vue'

const message = useMessage()

// State
const stats = ref<KnowledgeStats | null>(null)
const papers = ref<PaperKnowledge[]>([])
const topics = ref<ResearchTopic[]>([])
const recommendations = ref<Recommendation[]>([])
const preferences = ref<UserPreferences | null>(null)

const loading = ref(false)
const activeTab = ref('overview')

// Recommendation labels
const recommendationLabels: Record<string, { text: string; type: 'success' | 'info' | 'warning' | 'default' }> = {
  must_read: { text: '必读', type: 'success' },
  recommended: { text: '推荐', type: 'info' },
  optional: { text: '可选', type: 'warning' },
  skip: { text: '跳过', type: 'default' },
}

// Trend labels
const trendLabels: Record<string, { text: string; icon: string; color: string }> = {
  rising: { text: '上升', icon: 'lucide:trending-up', color: 'text-green-600' },
  stable: { text: '稳定', icon: 'lucide:minus', color: 'text-slate-500' },
  declining: { text: '下降', icon: 'lucide:trending-down', color: 'text-red-500' },
}

async function loadData() {
  loading.value = true
  try {
    const [statsRes, papersRes, topicsRes, recsRes, prefsRes] = await Promise.all([
      knowledgeApi.getStats(),
      knowledgeApi.listPapers({ limit: 20 }),
      knowledgeApi.listTopics(20),
      knowledgeApi.getRecommendations(10),
      knowledgeApi.getPreferences(),
    ])

    if (statsRes.success) stats.value = statsRes.stats
    if (papersRes.success) papers.value = papersRes.papers
    if (topicsRes.success) topics.value = topicsRes.topics
    if (recsRes.success) recommendations.value = recsRes.recommendations
    if (prefsRes.success) preferences.value = prefsRes.preferences
  } catch (e) {
    console.error('Failed to load knowledge base:', e)
  } finally {
    loading.value = false
  }
}

async function handleFeedback(paperId: string, action: 'like' | 'dislike') {
  try {
    const res = await knowledgeApi.recordFeedback(paperId, action)
    if (res.success) {
      message.success(action === 'like' ? '已标记为喜欢' : '已标记为不喜欢')
      // Refresh preferences
      const prefsRes = await knowledgeApi.getPreferences()
      if (prefsRes.success) preferences.value = prefsRes.preferences
    }
  } catch (e) {
    message.error('操作失败')
  }
}

function formatScore(score: number): string {
  return (score * 100).toFixed(0) + '%'
}

onMounted(() => {
  loadData()
})
</script>

<template>
  <div class="space-y-6">
    <!-- Stats Cards -->
    <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
      <AppCard>
        <div class="flex items-center gap-4">
          <div class="w-12 h-12 rounded-xl bg-blue-50 flex items-center justify-center">
            <Icon icon="lucide:book-open" class="w-6 h-6 text-blue-500" />
          </div>
          <div>
            <div class="text-2xl font-bold text-slate-800">
              {{ stats?.total_papers || 0 }}
            </div>
            <div class="text-sm text-slate-500">已分析论文</div>
          </div>
        </div>
      </AppCard>

      <AppCard>
        <div class="flex items-center gap-4">
          <div class="w-12 h-12 rounded-xl bg-purple-50 flex items-center justify-center">
            <Icon icon="lucide:tag" class="w-6 h-6 text-purple-500" />
          </div>
          <div>
            <div class="text-2xl font-bold text-slate-800">
              {{ stats?.total_topics || 0 }}
            </div>
            <div class="text-sm text-slate-500">研究主题</div>
          </div>
        </div>
      </AppCard>

      <AppCard>
        <div class="flex items-center gap-4">
          <div class="w-12 h-12 rounded-xl bg-green-50 flex items-center justify-center">
            <Icon icon="lucide:heart" class="w-6 h-6 text-green-500" />
          </div>
          <div>
            <div class="text-2xl font-bold text-slate-800">
              {{ stats?.papers_liked || 0 }}
            </div>
            <div class="text-sm text-slate-500">喜欢的论文</div>
          </div>
        </div>
      </AppCard>

      <AppCard>
        <div class="flex items-center gap-4">
          <div class="w-12 h-12 rounded-xl bg-amber-50 flex items-center justify-center">
            <Icon icon="lucide:message-square" class="w-6 h-6 text-amber-500" />
          </div>
          <div>
            <div class="text-2xl font-bold text-slate-800">
              {{ stats?.user_feedback_count || 0 }}
            </div>
            <div class="text-sm text-slate-500">反馈次数</div>
          </div>
        </div>
      </AppCard>
    </div>

    <!-- Main Content Tabs -->
    <NTabs v-model:value="activeTab" type="line" animated>
      <!-- Overview -->
      <NTabPane name="overview" tab="概览">
        <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <!-- Recommendations -->
          <AppCard title="个性化推荐" icon="lucide:sparkles">
            <template #header-extra>
              <NButton size="small" text @click="loadData">
                <template #icon>
                  <Icon icon="lucide:refresh-cw" />
                </template>
              </NButton>
            </template>

            <div v-if="recommendations.length === 0" class="py-8 text-center text-slate-400">
              <Icon icon="lucide:inbox" class="w-12 h-12 mx-auto mb-2 opacity-50" />
              <p>暂无推荐，多分析一些论文后会出现个性化推荐</p>
            </div>

            <div v-else class="space-y-3">
              <div
                v-for="rec in recommendations"
                :key="rec.paper_id"
                class="p-3 bg-slate-50 rounded-xl hover:bg-slate-100 transition-colors"
              >
                <div class="flex items-start justify-between gap-2">
                  <div class="flex-1 min-w-0">
                    <h4 class="font-medium text-slate-800 line-clamp-2">{{ rec.title }}</h4>
                    <div class="mt-1 flex items-center gap-2 text-xs text-slate-500">
                      <span v-if="rec.research_area">{{ rec.research_area }}</span>
                      <NTag
                        v-if="rec.recommendation"
                        :type="recommendationLabels[rec.recommendation]?.type || 'default'"
                        size="tiny"
                      >
                        {{ recommendationLabels[rec.recommendation]?.text || rec.recommendation }}
                      </NTag>
                    </div>
                  </div>
                  <div class="flex items-center gap-1">
                    <NButton
                      size="tiny"
                      quaternary
                      circle
                      @click="handleFeedback(rec.paper_id, 'like')"
                    >
                      <Icon icon="lucide:heart" class="w-4 h-4 text-slate-400 hover:text-red-500" />
                    </NButton>
                    <div class="text-xs font-medium text-primary-600">
                      {{ formatScore(rec.personalized_score) }}
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </AppCard>

          <!-- User Preferences -->
          <AppCard title="学习偏好" icon="lucide:brain">
            <div v-if="!preferences" class="py-8 text-center text-slate-400">
              加载中...
            </div>

            <div v-else class="space-y-4">
              <!-- Top Topics -->
              <div v-if="preferences.top_topics.length > 0">
                <h4 class="text-sm font-medium text-slate-700 mb-2">感兴趣的领域</h4>
                <div class="space-y-2">
                  <div
                    v-for="topic in preferences.top_topics.slice(0, 5)"
                    :key="topic.name"
                    class="flex items-center gap-2"
                  >
                    <span class="text-sm text-slate-600 w-32 truncate">{{ topic.name }}</span>
                    <NProgress
                      type="line"
                      :percentage="topic.weight * 100"
                      :show-indicator="false"
                      :height="6"
                      class="flex-1"
                    />
                    <span class="text-xs text-slate-500 w-10 text-right">
                      {{ formatScore(topic.weight) }}
                    </span>
                  </div>
                </div>
              </div>

              <!-- Top Methods -->
              <div v-if="preferences.top_methods.length > 0">
                <h4 class="text-sm font-medium text-slate-700 mb-2">感兴趣的方法</h4>
                <div class="flex flex-wrap gap-2">
                  <NTag
                    v-for="method in preferences.top_methods.slice(0, 8)"
                    :key="method.name"
                    size="small"
                  >
                    {{ method.name }}
                  </NTag>
                </div>
              </div>

              <!-- Stats -->
              <div class="pt-2 border-t border-slate-200">
                <div class="grid grid-cols-3 gap-4 text-center">
                  <div>
                    <div class="text-lg font-bold text-slate-800">{{ preferences.papers_read }}</div>
                    <div class="text-xs text-slate-500">已读</div>
                  </div>
                  <div>
                    <div class="text-lg font-bold text-green-600">{{ preferences.papers_liked }}</div>
                    <div class="text-xs text-slate-500">喜欢</div>
                  </div>
                  <div>
                    <div class="text-lg font-bold text-red-500">{{ preferences.papers_disliked }}</div>
                    <div class="text-xs text-slate-500">不喜欢</div>
                  </div>
                </div>
              </div>
            </div>
          </AppCard>
        </div>
      </NTabPane>

      <!-- Topics -->
      <NTabPane name="topics" tab="研究主题">
        <AppCard>
          <div v-if="topics.length === 0" class="py-8 text-center text-slate-400">
            <NEmpty description="暂无研究主题数据" />
          </div>

          <div v-else class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            <div
              v-for="topic in topics"
              :key="topic.name"
              class="p-4 bg-slate-50 rounded-xl hover:shadow-md transition-shadow"
            >
              <div class="flex items-start justify-between mb-2">
                <h4 class="font-medium text-slate-800">{{ topic.name }}</h4>
                <div
                  v-if="topic.trend"
                  :class="['flex items-center gap-1 text-xs', trendLabels[topic.trend]?.color]"
                >
                  <Icon :icon="trendLabels[topic.trend]?.icon || 'lucide:minus'" class="w-3 h-3" />
                  {{ trendLabels[topic.trend]?.text }}
                </div>
              </div>

              <p v-if="topic.description" class="text-sm text-slate-600 mb-2 line-clamp-2">
                {{ topic.description }}
              </p>

              <div class="flex items-center justify-between text-xs text-slate-500">
                <span>{{ topic.paper_count }} 篇论文</span>
              </div>

              <div v-if="topic.related_methods.length > 0" class="mt-2 flex flex-wrap gap-1">
                <NTag
                  v-for="method in topic.related_methods.slice(0, 3)"
                  :key="method"
                  size="tiny"
                  round
                >
                  {{ method }}
                </NTag>
              </div>
            </div>
          </div>
        </AppCard>
      </NTabPane>

      <!-- Papers -->
      <NTabPane name="papers" tab="论文知识库">
        <AppCard>
          <div v-if="papers.length === 0" class="py-8 text-center text-slate-400">
            <NEmpty description="知识库为空，开始分析论文后会显示在这里" />
          </div>

          <NCollapse v-else>
            <NCollapseItem
              v-for="paper in papers"
              :key="paper.paper_id"
              :name="paper.paper_id"
            >
              <template #header>
                <div class="flex items-center gap-2">
                  <span class="font-medium text-slate-800">{{ paper.title }}</span>
                  <NTag
                    v-if="paper.recommendation"
                    :type="recommendationLabels[paper.recommendation]?.type || 'default'"
                    size="tiny"
                  >
                    {{ recommendationLabels[paper.recommendation]?.text || paper.recommendation }}
                  </NTag>
                </div>
              </template>
              <template #header-extra>
                <div class="flex items-center gap-2">
                  <NButton
                    size="tiny"
                    quaternary
                    circle
                    @click.stop="handleFeedback(paper.paper_id, 'like')"
                  >
                    <Icon icon="lucide:heart" class="w-4 h-4" />
                  </NButton>
                  <span class="text-xs text-slate-500">
                    {{ new Date(paper.analyzed_at).toLocaleDateString('zh-CN') }}
                  </span>
                </div>
              </template>

              <div class="space-y-3 text-sm">
                <div v-if="paper.authors.length > 0">
                  <span class="font-medium text-slate-700">作者：</span>
                  <span class="text-slate-600">{{ paper.authors.join(', ') }}</span>
                </div>

                <div v-if="paper.research_area">
                  <span class="font-medium text-slate-700">领域：</span>
                  <NTag size="small">{{ paper.research_area }}</NTag>
                </div>

                <div v-if="paper.methods.length > 0">
                  <span class="font-medium text-slate-700">方法：</span>
                  <div class="mt-1 flex flex-wrap gap-1">
                    <NTag v-for="m in paper.methods" :key="m" size="tiny" type="info">
                      {{ m }}
                    </NTag>
                  </div>
                </div>

                <div v-if="paper.key_contributions.length > 0">
                  <span class="font-medium text-slate-700">主要贡献：</span>
                  <ul class="mt-1 list-disc list-inside text-slate-600">
                    <li v-for="(c, i) in paper.key_contributions" :key="i">{{ c }}</li>
                  </ul>
                </div>

                <div class="flex items-center gap-4 text-xs text-slate-500">
                  <span>质量分：{{ (paper.quality_score * 100).toFixed(0) }}%</span>
                  <span v-if="paper.user_rating !== null">
                    用户评分：{{ paper.user_rating.toFixed(1) }}
                  </span>
                </div>
              </div>
            </NCollapseItem>
          </NCollapse>
        </AppCard>
      </NTabPane>
    </NTabs>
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
