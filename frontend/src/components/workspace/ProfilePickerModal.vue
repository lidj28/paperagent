<script setup lang="ts">
/**
 * 在深读启动前读取已有方案。
 *
 * 卡上的 chip 全部来自后端 `/{id}/analysis-defaults`（resolve_analysis_defaults 那一份），
 * 不在前端重算一遍档位→轮次的映射：描述是人手写的、会过期，chip 是真会生效的值。
 */
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { getAgentProfiles, getProfileAnalysisDefaults, type AgentProfile } from '@/api/agentProfiles'

const emit = defineEmits<{
  select: [profile: AgentProfile]
  close: []
}>()

const profiles = ref<AgentProfile[]>([])
const loading = ref(true)
const loadError = ref('')

/** profile id → chip 列表；null = 该卡的配置详情没读到 */
const chips = ref<Record<string, { text: string; tone?: 'key' | 'warn' }[] | null>>({})

const complexityMeta: Record<string, { label: string; color: string }> = {
  quick: { label: '快速', color: '#00F2FF' },
  standard: { label: '标准', color: '#00FF9D' },
  deep: { label: '深度', color: '#FFA500' },
  research: { label: '科研', color: '#FF6B6B' },
}

/** 启动时会启用的工具和分析选项。 */
const capabilityLabels: [string, string][] = [
  ['self_refute', '自我反驳'],
  ['web_search', '联网核对'],
  ['skills', '技能包'],
  ['history_search', '检索历史分析'],
  ['code_exec', '代码执行'],
]

const effortLabels: Record<string, string> = {
  low: '浮想', medium: '斟酌', high: '沉思', very_high: '穷究', xhigh: '穷究',
}

function buildChips(d: Record<string, any>): { text: string; tone?: 'key' | 'warn' }[] {
  const out: { text: string; tone?: 'key' | 'warn' }[] = []
  if (d.budget != null) out.push({ text: `${d.budget} 轮`, tone: 'key' })
  for (const [key, label] of capabilityLabels) {
    if (d[key]) out.push({ text: label })
  }
  if (d.history_search && d.history_top_k != null) out.push({ text: `历史召回 ${d.history_top_k} 篇` })
  if (d.reasoning_effort) {
    out.push({ text: `思考 ${effortLabels[String(d.reasoning_effort)] || d.reasoning_effort}` })
  }
  if (d.model_id) out.push({ text: String(d.model_id) })
  if (d.mcp_mode === 'auto') out.push({ text: 'MCP 全部已启用' })
  else if (d.mcp_mode === 'manual') out.push({ text: `MCP ${(d.mcp_servers || []).length} 个` })
  if (d.knowledge_base_ids?.length) out.push({ text: `知识库 ${d.knowledge_base_ids.length} 个` })
  if (d.code_exec) out.push({ text: '执行前需批准', tone: 'warn' })
  return out
}

onMounted(async () => {
  window.addEventListener('keydown', onKeydown)
  try {
    profiles.value = await getAgentProfiles()
  } catch (e: any) {
    loadError.value = e?.response?.data?.detail || e?.message || '配置列表加载失败'
    return
  } finally {
    loading.value = false
  }
  // 每张卡的实际生效值单独取，一张失败不影响别的卡
  await Promise.all(
    profiles.value.map(async p => {
      try {
        chips.value[p.id] = buildChips(await getProfileAnalysisDefaults(p.id))
      } catch {
        chips.value[p.id] = null
      }
    })
  )
})

onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') emit('close')
}
</script>

<template>
  <Teleport to="body">
    <div class="modal-overlay" @click.self="emit('close')">
      <div class="modal-content">
        <header class="modal-header">
          <div>
            <h3>选择已有方案</h3>
            <p class="modal-sub">选中后会填入方案默认值，启动前仍可调整。</p>
          </div>
          <button class="close-btn" title="关闭（Esc）" @click="emit('close')">
            <span class="material-symbols-outlined">close</span>
          </button>
        </header>

        <p v-if="loading" class="hint-line">加载中…</p>
        <p v-else-if="loadError" class="hint-line err">{{ loadError }}</p>
        <p v-else-if="!profiles.length" class="hint-line">
          暂无可用方案，请返回启动页手动选择分析选项。
        </p>

        <div v-else class="profile-grid">
          <button
            v-for="p in profiles"
            :key="p.id"
            class="profile-card"
            @click="emit('select', p)"
          >
            <div class="card-head">
              <span class="material-symbols-outlined card-icon">{{ p.icon }}</span>
              <span class="card-name">{{ p.name }}</span>
              <span
                class="level-badge"
                :style="{
                  color: complexityMeta[p.complexity_level]?.color,
                  borderColor: complexityMeta[p.complexity_level]?.color,
                }"
              >
                {{ complexityMeta[p.complexity_level]?.label || p.complexity_level }}
              </span>
            </div>

            <p v-if="p.description" class="card-desc">{{ p.description }}</p>

            <div v-if="chips[p.id]" class="chip-row">
              <span
                v-for="c in chips[p.id]"
                :key="c.text"
                class="chip"
                :class="{ 'chip-key': c.tone === 'key', 'chip-warn': c.tone === 'warn' }"
              >{{ c.text }}</span>
            </div>
            <p v-else-if="chips[p.id] === null" class="chip-fallback err">配置详情读取失败</p>
            <p v-else class="chip-fallback">读取配置…</p>
          </button>
        </div>

        <p v-if="profiles.length" class="foot-note">
          chip 是这份配置真会生效的值；没列出来的能力就是关着的。
        </p>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.6);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
  backdrop-filter: blur(4px);
}

.modal-content {
  background: var(--bg-card);
  border: var(--border-base);
  border-radius: var(--radius-cut);
  padding: 1.2rem 1.3rem;
  width: min(44rem, 92vw);
  max-height: 82vh;
  overflow-y: auto;
}

.modal-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 0.8rem;
  margin-bottom: 0.9rem;
}

.modal-header h3 {
  margin: 0;
  font-family: var(--font-head);
  font-size: 1.05rem;
  letter-spacing: 0.03em;
  color: var(--c-text-main);
}

.modal-sub {
  margin: 0.2rem 0 0;
  font-size: 0.74rem;
  color: var(--c-text-muted);
}

.close-btn {
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  padding: 0.15rem;
  border-radius: 5px;
  display: flex;
  flex-shrink: 0;
}

.close-btn:hover { color: var(--c-primary); }
.close-btn .material-symbols-outlined { font-size: 1.15rem; }

.hint-line {
  margin: 0;
  padding: 2rem 0;
  text-align: center;
  font-size: 0.8rem;
  color: var(--c-text-muted);
}

.hint-line.err { color: var(--c-alert); }

.profile-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(17rem, 1fr));
  gap: 0.7rem;
}

.profile-card {
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
  text-align: left;
  background: var(--bg-panel);
  border: var(--border-base);
  border-radius: 10px;
  padding: 0.75rem 0.85rem;
  cursor: pointer;
  font-family: var(--font-body);
  transition: border-color 0.15s, background 0.15s;
}

.profile-card:hover {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
}

.card-head {
  display: flex;
  align-items: center;
  gap: 0.4rem;
}

.card-icon {
  font-size: 1.15rem;
  color: var(--c-primary);
  flex-shrink: 0;
}

.card-name {
  font-family: var(--font-head);
  font-size: 0.95rem;
  font-weight: 600;
  color: var(--c-text-main);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.level-badge {
  margin-left: auto;
  flex-shrink: 0;
  font-size: 0.66rem;
  padding: 0.05rem 0.45rem;
  border: 1px solid;
  border-radius: 9px;
}

.card-desc {
  margin: 0;
  font-size: 0.75rem;
  line-height: 1.5;
  color: var(--c-text-muted);
}

.chip-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.28rem;
  margin-top: auto;
  padding-top: 0.15rem;
}

.chip {
  font-size: 0.66rem;
  padding: 0.06rem 0.4rem;
  border-radius: 8px;
  background: rgba(148, 163, 184, 0.12);
  border: 1px solid var(--c-border);
  color: var(--c-text-muted);
}

.chip-key {
  background: var(--c-primary-dim);
  border-color: var(--c-primary);
  color: var(--c-primary);
}

.chip-warn {
  background: rgba(255, 165, 0, 0.12);
  border-color: rgba(255, 165, 0, 0.35);
  color: #FFA500;
}

.chip-fallback {
  margin: auto 0 0;
  padding-top: 0.15rem;
  font-size: 0.68rem;
  color: var(--c-text-muted);
}

.chip-fallback.err { color: var(--c-alert); }

.foot-note {
  margin: 0.8rem 0 0;
  font-size: 0.7rem;
  color: var(--c-text-muted);
}
</style>
