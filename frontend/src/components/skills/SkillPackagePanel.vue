<script setup lang="ts">
/**
 * Skill Package Panel — .claude/skills/ 只读浏览
 *
 * 左侧技能列表，右侧 SKILL.md 正文 + 可读资源清单。
 * 展示的正文与模型 `load_skill(name)` 拿到的**完全一致**，
 * 点击资源文件走的也是 `read_skill_file` 的同一套后端防护，
 * 用户可以据此核对"模型到底看到了什么"。
 */
import { ref, computed, onMounted } from 'vue'
import MarkdownRenderer from '@/components/chat/MarkdownRenderer.vue'
import {
  listRegistrySkills,
  getRegistrySkill,
  readRegistrySkillFile,
  reloadRegistry,
  type RegistrySkill,
  type RegistrySkillDetail,
} from '@/api/skills'

const emit = defineEmits<{ loaded: [count: number] }>()

const skills = ref<RegistrySkill[]>([])
const detail = ref<RegistrySkillDetail | null>(null)
const selectedName = ref<string | null>(null)

const listLoading = ref(false)
const detailLoading = ref(false)
const reloading = ref(false)
const errorMsg = ref('')

/** 打开的包内文件：null = 显示 SKILL.md 正文 */
const openFile = ref<{ path: string; content: string; truncated: boolean } | null>(null)
const fileLoading = ref(false)

const totalResources = computed(() => detail.value?.resources.length ?? 0)

/** 代码类文件用围栏包一层，让 MarkdownRenderer 走高亮 */
const fileMarkdown = computed(() => {
  const f = openFile.value
  if (!f) return ''
  const ext = f.path.split('.').pop()?.toLowerCase() || ''
  const body = f.truncated ? `${f.content}\n\n… 内容过长，此处已截断` : f.content
  if (ext === 'md' || ext === 'txt') return body
  const lang = { py: 'python', sh: 'bash', tex: 'latex', sty: 'latex', yml: 'yaml' }[ext] || ext
  return `\`\`\`${lang}\n${body}\n\`\`\``
})

function groupOf(path: string): string {
  return path.split('/')[0] || 'other'
}

const groupedResources = computed(() => {
  const groups: Record<string, string[]> = {}
  for (const p of detail.value?.resources ?? []) {
    ;(groups[groupOf(p)] ||= []).push(p)
  }
  return Object.entries(groups)
})

const groupIcons: Record<string, string> = {
  references: 'menu_book',
  scripts: 'code',
  assets: 'draft',
}

async function loadList() {
  listLoading.value = true
  errorMsg.value = ''
  try {
    const res = await listRegistrySkills()
    skills.value = res.skills || []
    emit('loaded', skills.value.length)
    if (skills.value.length && !selectedName.value) {
      await selectSkill(skills.value[0].name)
    }
  } catch (e) {
    errorMsg.value = `加载技能包列表失败：${(e as Error).message}`
  } finally {
    listLoading.value = false
  }
}

async function selectSkill(name: string) {
  selectedName.value = name
  openFile.value = null
  detailLoading.value = true
  errorMsg.value = ''
  try {
    const res = await getRegistrySkill(name)
    detail.value = res.skill
  } catch (e) {
    detail.value = null
    errorMsg.value = `加载 ${name} 失败：${(e as Error).message}`
  } finally {
    detailLoading.value = false
  }
}

async function openResource(path: string) {
  if (!selectedName.value) return
  fileLoading.value = true
  errorMsg.value = ''
  try {
    const res = await readRegistrySkillFile(selectedName.value, path)
    openFile.value = { path, content: res.content, truncated: res.truncated }
  } catch (e) {
    errorMsg.value = `读取 ${path} 失败：${(e as Error).message}`
  } finally {
    fileLoading.value = false
  }
}

async function handleReload() {
  reloading.value = true
  try {
    await reloadRegistry()
    skills.value = []
    detail.value = null
    const keep = selectedName.value
    selectedName.value = null
    await loadList()
    if (keep && skills.value.some(s => s.name === keep)) await selectSkill(keep)
  } catch (e) {
    errorMsg.value = `重新加载失败：${(e as Error).message}`
  } finally {
    reloading.value = false
  }
}

onMounted(loadList)
</script>

<template>
  <div class="skill-package-panel">
    <!-- 左侧：技能列表 -->
    <aside class="pkg-sidebar">
      <div class="sidebar-header">
        <span class="sidebar-title">.claude/skills/</span>
        <button class="reload-btn" :disabled="reloading" title="重新扫描技能包目录" @click="handleReload">
          <span class="material-symbols-outlined" :class="{ spinning: reloading }">refresh</span>
        </button>
      </div>

      <div v-if="listLoading" class="sidebar-empty">
        <span class="material-symbols-outlined spinning">progress_activity</span>
        <span>加载中…</span>
      </div>

      <div v-else-if="skills.length === 0" class="sidebar-empty">
        <span class="material-symbols-outlined">folder_off</span>
        <span>暂无技能包</span>
      </div>

      <ul v-else class="pkg-list">
        <li
          v-for="s in skills"
          :key="s.name"
          class="pkg-item"
          :class="{ active: selectedName === s.name }"
          @click="selectSkill(s.name)"
        >
          <span class="material-symbols-outlined pkg-icon">folder_special</span>
          <div class="pkg-meta">
            <span class="pkg-name">{{ s.name }}</span>
            <span class="pkg-sub">
              {{ (s.references?.length || 0) + (s.scripts?.length || 0) + (s.assets?.length || 0) }} 个文件
            </span>
          </div>
        </li>
      </ul>
    </aside>

    <!-- 右侧：正文 / 文件预览 -->
    <section class="pkg-content">
      <div v-if="errorMsg" class="error-banner">
        <span class="material-symbols-outlined">error</span>
        {{ errorMsg }}
      </div>

      <div v-if="detailLoading" class="content-empty">
        <span class="material-symbols-outlined spinning">progress_activity</span>
        <p>加载技能包…</p>
      </div>

      <div v-else-if="!detail" class="content-empty">
        <span class="material-symbols-outlined">description</span>
        <p>选择左侧的技能包查看内容</p>
      </div>

      <template v-else>
        <header class="content-header">
          <div class="content-title">
            <h2>{{ detail.name }}</h2>
            <code class="pkg-path">{{ detail.path }}</code>
          </div>
          <p class="content-desc">{{ detail.description }}</p>
          <div class="content-badges">
            <span class="badge">{{ detail.body.length }} 字符</span>
            <span class="badge">{{ totalResources }} 个可读文件</span>
            <span v-if="detail.version" class="badge">v{{ detail.version }}</span>
          </div>
        </header>

        <!-- 资源清单 -->
        <div v-if="totalResources > 0" class="resource-bar">
          <button
            class="res-chip"
            :class="{ active: !openFile }"
            @click="openFile = null"
          >
            <span class="material-symbols-outlined">article</span>
            SKILL.md
          </button>
          <template v-for="[group, paths] in groupedResources" :key="group">
            <button
              v-for="p in paths"
              :key="p"
              class="res-chip"
              :class="{ active: openFile?.path === p }"
              :title="p"
              @click="openResource(p)"
            >
              <span class="material-symbols-outlined">{{ groupIcons[group] || 'description' }}</span>
              {{ p.split('/').slice(1).join('/') }}
            </button>
          </template>
        </div>

        <!-- 正文 / 文件内容 -->
        <div class="content-body">
          <div class="body-inner">
            <div v-if="fileLoading" class="content-empty">
              <span class="material-symbols-outlined spinning">progress_activity</span>
              <p>读取文件…</p>
            </div>
            <MarkdownRenderer v-else-if="openFile" :content="fileMarkdown" />
            <MarkdownRenderer v-else :content="detail.body || '_SKILL.md 没有正文_'" />
          </div>
        </div>
      </template>
    </section>
  </div>
</template>

<style scoped>
.skill-package-panel {
  display: flex;
  flex: 1;
  height: 100%;
  min-height: 0;
  gap: 0;
}

/* ---------- 左侧列表 ---------- */
.pkg-sidebar {
  width: 240px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  border-right: 1px solid var(--c-border);
  background: var(--bg-panel);
}

.sidebar-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--c-border);
}

.sidebar-title {
  font-size: 0.8rem;
  font-family: var(--font-mono, monospace);
  color: var(--c-text-muted);
}

.reload-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--c-text-secondary);
  cursor: pointer;
  transition: all 0.2s ease;
}

.reload-btn:hover:not(:disabled) {
  background: var(--bg-hover);
  color: var(--c-text);
}

.reload-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.reload-btn .material-symbols-outlined {
  font-size: 18px;
}

.pkg-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  list-style: none;
  margin: 0;
  padding: 6px;
}

.pkg-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 10px;
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.15s ease;
}

.pkg-item:hover {
  background: var(--bg-panel-hover);
}

.pkg-item.active {
  background: var(--c-primary-soft, var(--c-primary-dim));
}

.pkg-icon {
  font-size: 19px;
  color: var(--c-text-muted);
}

.pkg-item.active .pkg-icon {
  color: var(--c-primary);
}

.pkg-meta {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.pkg-name {
  font-size: 0.875rem;
  font-weight: 500;
  color: var(--c-text-main, #fff);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.pkg-sub {
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.sidebar-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 30px 16px;
  color: var(--c-text-muted);
  font-size: 0.8rem;
  text-align: center;
}

.sidebar-empty .material-symbols-outlined {
  font-size: 28px;
  opacity: 0.5;
}

/* ---------- 右侧内容 ---------- */
.pkg-content {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.error-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 10px 16px 0;
  padding: 8px 12px;
  border-radius: 6px;
  background: var(--c-danger-soft, rgba(239, 68, 68, 0.12));
  color: var(--c-danger, #ef4444);
  font-size: 0.8rem;
}

.error-banner .material-symbols-outlined {
  font-size: 17px;
}

.content-header {
  padding: 16px 20px 12px;
  border-bottom: 1px solid var(--c-border);
}

.content-title {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
}

.content-title h2 {
  margin: 0;
  font-size: 1.05rem;
  font-weight: 600;
  color: var(--c-text-main, #fff);
}

.pkg-path {
  font-size: 0.75rem;
  font-family: var(--font-mono, monospace);
  color: var(--c-text-muted);
}

.content-desc {
  margin: 8px 0 0;
  max-width: 900px;
  font-size: 0.875rem;
  line-height: 1.6;
  color: var(--c-text-secondary);
}

.content-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 10px;
}

.content-badges .badge {
  padding: 3px 9px;
  border-radius: 10px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  font-size: 0.75rem;
  color: var(--c-text-muted);
}

.resource-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 10px 20px;
  border-bottom: 1px solid var(--c-border);
  background: var(--bg-panel);
}

.res-chip {
  display: flex;
  align-items: center;
  gap: 5px;
  max-width: 240px;
  padding: 4px 10px;
  border: 1px solid var(--c-border);
  border-radius: 14px;
  background: transparent;
  color: var(--c-text-secondary);
  font-size: 0.8rem;
  cursor: pointer;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  transition: all 0.15s ease;
}

.res-chip:hover {
  background: var(--bg-hover);
  color: var(--c-text);
}

.res-chip.active {
  border-color: var(--c-primary);
  background: var(--c-primary-soft);
  color: var(--c-primary);
}

.res-chip .material-symbols-outlined {
  font-size: 15px;
}

.content-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 20px 24px 40px;
}

/* 技能正文是长文档，限宽提升可读性（约 80 字符行长） */
.body-inner {
  max-width: 900px;
}

.content-empty {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 60px 20px;
  color: var(--c-text-muted);
  font-size: 0.875rem;
}

.content-empty .material-symbols-outlined {
  font-size: 40px;
  opacity: 0.4;
}

.spinning {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
