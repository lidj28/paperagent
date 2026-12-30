<script setup lang="ts">
import { computed, ref } from 'vue'
import HudCard from '@/components/common/HudCard.vue'
import ProviderList from '@/components/settings/ProviderList.vue'
import ProviderDetailPanel from '@/components/settings/ProviderDetailPanel.vue'
import WebSearchSettings from '@/components/settings/WebSearchSettings.vue'
import PromptLibraryPanel from '@/components/prompts/PromptLibraryPanel.vue'
import ApplyPromptDialog from '@/components/prompts/ApplyPromptDialog.vue'
import MemoryPanel from '@/components/memory/MemoryPanel.vue'
import { useProvidersStore } from '@/stores/providers'

const providersStore = useProvidersStore()
const pendingPrompt = ref('')
const activeTab = ref<'providers' | 'websearch' | 'prompts' | 'memory'>('providers')
const selectedProviderId = ref<string | null>(null)
const selectedProvider = computed(
  () => providersStore.providers.find((p) => p.id === selectedProviderId.value) ?? null
)
</script>

<template>
  <div class="settings-view">
    <header class="view-header">
      <h1>SETTINGS</h1>
      <p class="text-muted">模型、联网搜索与助手偏好</p>
    </header>

    <div class="settings-tabs">
      <button
        class="tab-btn"
        :class="{ active: activeTab === 'providers' }"
        @click="activeTab = 'providers'"
      >
        <span class="material-symbols-outlined">smart_toy</span>
        模型提供商
      </button>
      <button
        class="tab-btn"
        :class="{ active: activeTab === 'websearch' }"
        @click="activeTab = 'websearch'"
      >
        <span class="material-symbols-outlined">travel_explore</span>
        联网搜索
      </button>
      <button
        class="tab-btn"
        :class="{ active: activeTab === 'prompts' }"
        @click="activeTab = 'prompts'"
      >
        <span class="material-symbols-outlined">library_books</span>
        提示词库
      </button>
      <button
        class="tab-btn"
        :class="{ active: activeTab === 'memory' }"
        @click="activeTab = 'memory'"
      >
        <span class="material-symbols-outlined">psychology_alt</span>
        全局记忆
      </button>
    </div>

    <!-- Tab Content: Providers -->
    <div v-if="activeTab === 'providers'" class="tab-content">
      <HudCard class="full-width">
        <h3 class="section-title">
          <span class="material-symbols-outlined text-cyan">smart_toy</span>
          LLM 提供商配置
        </h3>
        <p class="section-desc">左侧选择提供商，右侧配置 API 与模型列表；支持在线获取模型、编辑模型能力</p>
        <p v-if="providersStore.error" role="alert" class="text-red">
          {{ providersStore.error }}
          <button class="btn-ghost" :disabled="providersStore.isLoading" @click="providersStore.initialize()">重新加载</button>
        </p>
        <p v-else-if="providersStore.saving" role="status">保存模型配置中…</p>
        <div class="provider-layout" :inert="providersStore.isLoading || !providersStore.isSynced">
          <div class="provider-layout-left">
            <ProviderList :selected-id="selectedProviderId" @select="selectedProviderId = $event" />
          </div>
          <div class="provider-layout-right">
            <ProviderDetailPanel
              v-if="selectedProvider"
              :provider="selectedProvider"
              @deleted="selectedProviderId = null"
            />
            <div v-else class="provider-empty">
              <span class="material-symbols-outlined">smart_toy</span>
              <p>选择或添加一个提供商开始配置</p>
            </div>
          </div>
        </div>
      </HudCard>
    </div>

    <!-- Tab Content: Web Search -->
    <div v-else-if="activeTab === 'websearch'" class="tab-content">
      <HudCard class="full-width">
        <h3 class="section-title">
          <span class="material-symbols-outlined text-cyan">travel_explore</span>
          联网搜索配置
        </h3>
        <p class="section-desc">配置搜索提供商与网页抓取；聊天的联网开关、Skill 联网、分析 Agent 均使用此配置</p>
        <WebSearchSettings />
      </HudCard>
    </div>

    <!-- Tab Content: Prompt Library -->
    <div v-else-if="activeTab === 'prompts'" class="tab-content">
      <HudCard class="full-width">
        <h3 class="section-title">
          <span class="material-symbols-outlined text-cyan">library_books</span>
          提示词库
        </h3>
        <p class="section-desc">管理可复用的提示词模板，可在聊天与助手配置中引用</p>
        <PromptLibraryPanel @apply-as-system="pendingPrompt = $event" />
        <ApplyPromptDialog v-if="pendingPrompt" :content="pendingPrompt" @close="pendingPrompt = ''" />
      </HudCard>
    </div>

    <!-- Tab Content: Global Memory -->
    <div v-else-if="activeTab === 'memory'" class="tab-content">
      <HudCard class="full-width">
        <h3 class="section-title">
          <span class="material-symbols-outlined text-cyan">psychology_alt</span>
          全局记忆
        </h3>
        <p class="section-desc">跨助手共享的全局记忆事实；助手专属记忆在对应助手的编辑弹窗中管理</p>
        <MemoryPanel />
      </HudCard>
    </div>
  </div>
</template>

<style scoped>
.settings-view {
  max-width: 1200px;
}

.view-header {
  margin-bottom: 20px;
}

.view-header h1 {
  font-size: 1.8rem;
  margin-bottom: 4px;
}

.settings-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-bottom: 24px;
  border-bottom: var(--border-base);
  padding-bottom: 0;
}

.tab-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 20px;
  background: transparent;
  border: none;
  border-bottom: 2px solid transparent;
  color: var(--c-text-muted);
  font-size: 0.9rem;
  cursor: pointer;
  transition: all 0.2s ease;
  margin-bottom: -1px;
}

.tab-btn:hover {
  color: var(--c-text-main);
}

.tab-btn.active {
  color: var(--c-primary);
  border-bottom-color: var(--c-primary);
}

.tab-btn .material-symbols-outlined {
  font-size: 20px;
}

.tab-content {
  animation: fadeIn 0.2s ease;
}

@keyframes fadeIn {
  from { opacity: 0; transform: translateY(4px); }
  to { opacity: 1; transform: translateY(0); }
}

.full-width {
  width: 100%;
}

/* Provider two-column layout */
.provider-layout {
  display: grid;
  grid-template-columns: 240px 1fr;
  gap: 20px;
  /* 约束高度让左右两栏各自内部滚动（48px 顶栏 + 页头/tab/卡片标题约 352px） */
  height: calc(100vh - 400px);
  min-height: 420px;
}

.provider-layout-left {
  border-right: var(--border-base);
  padding-right: 20px;
  min-width: 0;
  min-height: 0;
}

.provider-layout-right {
  min-width: 0;
  min-height: 0;
  overflow-y: auto;
}

.provider-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  height: 100%;
  min-height: 300px;
  color: var(--c-text-muted);
}

.provider-empty .material-symbols-outlined {
  font-size: 44px;
  opacity: 0.6;
}

.provider-empty p {
  margin: 0;
  font-size: 0.85rem;
}

.section-desc {
  font-size: 0.85rem;
  color: var(--c-text-muted);
  margin-bottom: 20px;
}

.section-title {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 0.95rem;
  margin-bottom: 20px;
  padding-bottom: 12px;
  border-bottom: var(--border-base);
}

.section-title .material-symbols-outlined {
  font-size: 20px;
}

.btn-ghost {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 12px;
  background: transparent;
  border: var(--border-base);
  color: var(--c-text-muted);
  font-size: 0.75rem;
  cursor: pointer;
}

.btn-ghost:hover {
  background: var(--c-primary-dim);
  color: var(--c-primary);
  border-color: var(--c-primary);
}
</style>
