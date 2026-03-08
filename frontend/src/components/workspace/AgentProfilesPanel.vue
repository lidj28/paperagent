<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import {
  getAgentProfiles, createAgentProfile, updateAgentProfile,
  deleteAgentProfile, duplicateAgentProfile, type AgentProfile,
} from '@/api/agentProfiles'
import { getProviders } from '@/api/llmProviders'
import { getSkills } from '@/api/skills'
import { listServers } from '@/api/mcp'
import { listBases } from '@/api/knowledgeBase'

// =========================================================================
// Data
// =========================================================================
const profiles = ref<AgentProfile[]>([])
const selectedId = ref<string | null>(null)
const loading = ref(true)
const saving = ref(false)
const saveMsg = ref('')
const form = ref<Partial<AgentProfile>>({})
const selected = ref<AgentProfile | null>(null)

// Lookups
const providers = ref<any[]>([])
const allModels = ref<Record<string, any[]>>({})
const skills = ref<any[]>([])
const mcpServers = ref<any[]>([])
const knowledgeBases = ref<any[]>([])

// UI state
const expandedStage = ref<string | null>(null)
const resourceTab = ref<'skills' | 'mcp' | 'kb'>('skills')

// =========================================================================
// Constants
// =========================================================================
const complexityOptions = [
  { value: 'quick', label: '快速', icon: 'bolt', color: '#00F2FF', desc: 'Triage → Read → Score' },
  { value: 'standard', label: '标准', icon: 'tune', color: '#00FF9D', desc: 'Full pipeline' },
  { value: 'deep', label: '深度', icon: 'biotech', color: '#FFA500', desc: '+ Reflexion + Critic' },
  { value: 'research', label: '科研', icon: 'science', color: '#FF6B6B', desc: '+ Tools + AgentJudge' },
]

const pipelineStages = [
  { key: 'triage', label: 'Triage', icon: 'filter_alt', toggleKey: 'enable_triage', defaultOn: true,
    tools: [], desc: '快速筛选，过滤低相关论文' },
  { key: 'read', label: 'Read', icon: 'menu_book', toggleKey: null, defaultOn: true,
    tools: ['search_papers_s2'], desc: '信息提取：论文类型、贡献、方法论' },
  { key: 'analyze', label: 'Analyze', icon: 'analytics', toggleKey: null, defaultOn: true,
    tools: ['search_papers_s2', 'verify_citation', 'assess_novelty', 'get_benchmarks'], desc: '技术分析 + 五维评分' },
  { key: 'critique', label: 'Critique', icon: 'rate_review', toggleKey: 'enable_critic', defaultOn: true,
    tools: ['get_citations_s2', 'get_impact_metrics', 'get_fwci_score'], desc: '质量门控：问题检测 + 评分修正' },
  { key: 'evaluate', label: 'Evaluate', icon: 'assessment', toggleKey: null, defaultOn: true,
    tools: [], desc: '分数聚合：Analyst + Critic 加权' },
  { key: 'recommend', label: 'Recommend', icon: 'recommend', toggleKey: 'enable_recommendation', defaultOn: true,
    tools: ['query_knowledge', 'get_recommendations_s2'], desc: '个性化推荐 + 研究方向建议' },
]

const scoringDimensions = [
  { key: 'innovation', label: '创新性', icon: 'lightbulb', color: '#00F2FF' },
  { key: 'rigor', label: '严谨性', icon: 'science', color: '#00FF9D' },
  { key: 'clarity', label: '清晰度', icon: 'visibility', color: '#FFA500' },
  { key: 'impact', label: '影响力', icon: 'trending_up', color: '#FF6B6B' },
  { key: 'practicality', label: '实用性', icon: 'build', color: '#A78BFA' },
]

// =========================================================================
// Computed
// =========================================================================
const enabledStageCount = computed(() => {
  let count = 0
  for (const stage of pipelineStages) {
    if (!stage.toggleKey) { count++; continue }
    const val = form.value.pipeline_params?.[stage.toggleKey]
    if (val === undefined ? stage.defaultOn : val) count++
  }
  return count
})

// =========================================================================
// Profile CRUD
// =========================================================================
function selectProfile(p: AgentProfile) {
  selected.value = p
  selectedId.value = p.id
  form.value = {
    name: p.name,
    description: p.description,
    icon: p.icon,
    complexity_level: p.complexity_level,
    model_config: { ...p.model_config },
    skill_ids: [...p.skill_ids],
    mcp_server_ids: [...p.mcp_server_ids],
    knowledge_base_ids: [...p.knowledge_base_ids],
    pipeline_params: { ...p.pipeline_params },
  }
  expandedStage.value = null
}

async function loadProfiles() {
  loading.value = true
  try {
    profiles.value = await getAgentProfiles()
    if (!selectedId.value && profiles.value.length) {
      selectProfile(profiles.value[0])
    } else if (selectedId.value) {
      const found = profiles.value.find(p => p.id === selectedId.value)
      if (found) selectProfile(found)
    }
  } catch (e) { console.error('Failed to load profiles', e) }
  finally { loading.value = false }
}

async function loadLookups() {
  try {
    const [provRes, skillRes, mcpRes, kbRes] = await Promise.all([
      getProviders().catch(() => ({ providers: [] })),
      getSkills().catch(() => ({ skills: [] })),
      listServers().catch(() => ({ servers: [] })),
      listBases().catch(() => ({ bases: [] })),
    ])
    providers.value = provRes.providers || provRes || []
    for (const prov of providers.value) {
      if (prov.models?.length) allModels.value[prov.id] = prov.models
    }
    skills.value = skillRes.skills || skillRes || []
    mcpServers.value = mcpRes.servers || mcpRes || []
    knowledgeBases.value = kbRes.bases || kbRes || []
  } catch (e) { console.error('Failed to load lookups', e) }
}

async function handleSave() {
  if (!selectedId.value || !form.value) return
  saving.value = true; saveMsg.value = ''
  try {
    await updateAgentProfile(selectedId.value, form.value)
    saveMsg.value = '已保存'
    await loadProfiles()
    setTimeout(() => { saveMsg.value = '' }, 2000)
  } catch (e) { saveMsg.value = '保存失败'; console.error(e) }
  finally { saving.value = false }
}

async function handleCreate() {
  try {
    const created = await createAgentProfile({
      name: '新配置', description: '', icon: 'science',
      complexity_level: 'standard', model_config: {},
      skill_ids: [], mcp_server_ids: [], knowledge_base_ids: [],
      pipeline_params: {},
    })
    await loadProfiles()
    selectProfile(created)
  } catch (e) { console.error('Create failed', e) }
}

async function handleDuplicate() {
  if (!selectedId.value || !selected.value) return
  try {
    const dup = await duplicateAgentProfile(selectedId.value, `${selected.value.name} (副本)`)
    await loadProfiles()
    selectProfile(dup)
  } catch (e) { console.error('Duplicate failed', e) }
}

async function handleDelete() {
  if (!selectedId.value || !selected.value) return
  if (selected.value.is_system) return
  if (!confirm(`确定删除「${selected.value.name}」？`)) return
  try {
    await deleteAgentProfile(selectedId.value)
    selectedId.value = null; selected.value = null
    await loadProfiles()
  } catch (e) { console.error('Delete failed', e) }
}

// =========================================================================
// Stage helpers
// =========================================================================
function isStageEnabled(stage: typeof pipelineStages[0]): boolean {
  if (!stage.toggleKey) return true
  const val = form.value.pipeline_params?.[stage.toggleKey]
  return val === undefined ? stage.defaultOn : !!val
}

function toggleStage(stage: typeof pipelineStages[0]) {
  if (!stage.toggleKey) return
  if (!form.value.pipeline_params) form.value.pipeline_params = {}
  const current = isStageEnabled(stage)
  form.value.pipeline_params[stage.toggleKey] = !current
}

function toggleExpandStage(key: string) {
  expandedStage.value = expandedStage.value === key ? null : key
}

// Model config helpers
function getStageProvider(stageKey: string): string {
  return form.value.model_config?.[stageKey]?.provider_id || ''
}
function getStageModel(stageKey: string): string {
  return form.value.model_config?.[stageKey]?.model_id || ''
}
function setStageProvider(stageKey: string, providerId: string) {
  if (!form.value.model_config) form.value.model_config = {}
  if (!form.value.model_config[stageKey]) form.value.model_config[stageKey] = {}
  form.value.model_config[stageKey].provider_id = providerId
  form.value.model_config[stageKey].model_id = ''
}
function setStageModel(stageKey: string, modelId: string) {
  if (!form.value.model_config) form.value.model_config = {}
  if (!form.value.model_config[stageKey]) form.value.model_config[stageKey] = {}
  form.value.model_config[stageKey].model_id = modelId
}

// =========================================================================
// Scoring weights
// =========================================================================
function getWeight(key: string): number {
  return form.value.pipeline_params?.scoring_weights?.[key] ?? 1.0
}
function setWeight(key: string, val: number) {
  if (!form.value.pipeline_params) form.value.pipeline_params = {}
  if (!form.value.pipeline_params.scoring_weights) form.value.pipeline_params.scoring_weights = {}
  form.value.pipeline_params.scoring_weights[key] = val
}

// SVG radar chart points
const radarSize = 150
const radarCenter = radarSize / 2
const radarRadius = 54

const radarPoints = computed(() => {
  const n = scoringDimensions.length
  return scoringDimensions.map((d, i) => {
    const angle = (Math.PI * 2 * i) / n - Math.PI / 2
    const w = getWeight(d.key) / 2.0 // normalize 0-2 to 0-1
    const r = radarRadius * w
    return {
      x: radarCenter + r * Math.cos(angle),
      y: radarCenter + r * Math.sin(angle),
      lx: radarCenter + (radarRadius + 16) * Math.cos(angle),
      ly: radarCenter + (radarRadius + 16) * Math.sin(angle),
      label: d.label,
      color: d.color,
    }
  })
})

const radarPolygon = computed(() => radarPoints.value.map(p => `${p.x},${p.y}`).join(' '))

const radarGridLines = computed(() => {
  const n = scoringDimensions.length
  return scoringDimensions.map((_, i) => {
    const angle = (Math.PI * 2 * i) / n - Math.PI / 2
    return {
      x2: radarCenter + radarRadius * Math.cos(angle),
      y2: radarCenter + radarRadius * Math.sin(angle),
    }
  })
})

// =========================================================================
// Pipeline params
// =========================================================================
function getPipelineParam(key: string, fallback: any = false) {
  return form.value.pipeline_params?.[key] ?? fallback
}
function setPipelineParam(key: string, val: any) {
  if (!form.value.pipeline_params) form.value.pipeline_params = {}
  form.value.pipeline_params[key] = val
}

// Slider fill style helper
function sliderFillStyle(value: number, min: number, max: number, color = 'var(--c-primary)') {
  const pct = ((value - min) / (max - min)) * 100
  return {
    background: `linear-gradient(to right, ${color} 0%, ${color} ${pct}%, rgba(148,163,184,0.18) ${pct}%, rgba(148,163,184,0.18) 100%)`,
    border: 'none',
  }
}

// Checkbox helpers
function toggleArrayItem(arr: string[] | undefined, item: string): string[] {
  const a = arr || []
  return a.includes(item) ? a.filter(x => x !== item) : [...a, item]
}

// =========================================================================
// Lifecycle
// =========================================================================
onMounted(async () => {
  await Promise.all([loadProfiles(), loadLookups()])
})
</script>

<template>
  <div class="profiles-panel">
    <!-- ==================== Left: Profile List ==================== -->
    <div class="profile-list">
      <button class="btn-cyber btn-sm btn-full" @click="handleCreate">
        <span class="material-symbols-outlined">add</span> 新建配置
      </button>

      <div v-if="loading" class="loading-hint">加载中...</div>

      <div
        v-for="p in profiles" :key="p.id"
        class="profile-card" :class="{ active: selectedId === p.id }"
        @click="selectProfile(p)"
      >
        <div class="profile-card-top">
          <span class="material-symbols-outlined profile-icon">{{ p.icon }}</span>
          <div class="profile-card-info">
            <span class="profile-card-name">{{ p.name }}</span>
            <span class="profile-card-desc">{{ p.description || '无描述' }}</span>
          </div>
          <span v-if="p.is_system" class="system-badge">系统</span>
        </div>
        <div class="profile-card-bottom">
          <span
            class="complexity-pill"
            :style="{ color: complexityOptions.find(c => c.value === p.complexity_level)?.color,
                       borderColor: complexityOptions.find(c => c.value === p.complexity_level)?.color }"
          >
            <span class="material-symbols-outlined" style="font-size: 12px;">
              {{ complexityOptions.find(c => c.value === p.complexity_level)?.icon }}
            </span>
            {{ complexityOptions.find(c => c.value === p.complexity_level)?.label || p.complexity_level }}
          </span>
          <span v-if="p.is_default" class="default-badge">默认</span>
        </div>
      </div>
    </div>

    <!-- ==================== Right: Editor ==================== -->
    <div v-if="selected && form" class="profile-editor">

      <!-- Action Bar -->
      <div class="editor-actions">
        <button class="btn-cyber btn-sm" :disabled="saving" @click="handleSave">
          <span v-if="saving" class="material-symbols-outlined spinning">sync</span>
          <span v-else class="material-symbols-outlined">save</span>
          保存
        </button>
        <button class="btn-ghost btn-sm" @click="handleDuplicate">
          <span class="material-symbols-outlined">content_copy</span> 复制
        </button>
        <button v-if="!selected.is_system" class="btn-ghost btn-sm btn-danger" @click="handleDelete">
          <span class="material-symbols-outlined">delete</span> 删除
        </button>
        <span v-if="saveMsg" class="save-msg" :class="{ error: saveMsg.includes('失败') }">{{ saveMsg }}</span>
      </div>

      <!-- Section 1: Basic Info -->
      <div class="editor-section rounded-card">
        <h3><span class="material-symbols-outlined sec-icon">badge</span> 基本信息</h3>
        <div class="form-row-grid">
          <div class="form-group flex-1">
            <label>名称</label>
            <input v-model="form.name" class="form-input" placeholder="配置名称" />
          </div>
          <div class="form-group flex-1">
            <label>描述</label>
            <input v-model="form.description" class="form-input" placeholder="配置描述" />
          </div>
        </div>
        <div class="form-group" style="margin-top: 14px;">
          <label>分析深度</label>
          <div class="complexity-selector">
            <label
              v-for="c in complexityOptions" :key="c.value"
              class="complexity-option"
              :class="{ active: form.complexity_level === c.value }"
              :style="{ '--accent': c.color }"
            >
              <input type="radio" :value="c.value" v-model="form.complexity_level" />
              <span class="material-symbols-outlined co-icon">{{ c.icon }}</span>
              <div class="co-text">
                <span class="co-label">{{ c.label }}</span>
                <span class="co-desc">{{ c.desc }}</span>
              </div>
            </label>
          </div>
        </div>
      </div>

      <!-- Section 2: Pipeline Flow -->
      <div class="editor-section rounded-card">
        <h3>
          <span class="material-symbols-outlined sec-icon">account_tree</span>
          分析流水线
          <span class="stage-count">{{ enabledStageCount }}/{{ pipelineStages.length }} 阶段启用</span>
        </h3>

        <!-- Flow visualization -->
        <div class="pipeline-flow">
          <template v-for="(stage, idx) in pipelineStages" :key="stage.key">
            <div
              class="pipeline-node"
              :class="{
                enabled: isStageEnabled(stage),
                disabled: !isStageEnabled(stage),
                expanded: expandedStage === stage.key,
                'no-toggle': !stage.toggleKey,
              }"
              @click="toggleExpandStage(stage.key)"
            >
              <div class="node-header">
                <button
                  v-if="stage.toggleKey"
                  class="node-toggle"
                  :class="{ on: isStageEnabled(stage) }"
                  @click.stop="toggleStage(stage)"
                >
                  <span class="toggle-track"><span class="toggle-thumb"></span></span>
                </button>
                <span class="material-symbols-outlined node-icon">{{ stage.icon }}</span>
                <span class="node-label">{{ stage.label }}</span>
                <span v-if="getStageModel(stage.key)" class="node-model-tag">
                  {{ getStageModel(stage.key).split('/').pop()?.slice(0, 12) }}
                </span>
                <span class="material-symbols-outlined node-expand-icon">
                  {{ expandedStage === stage.key ? 'expand_less' : 'expand_more' }}
                </span>
              </div>
              <div class="node-desc">{{ stage.desc }}</div>
            </div>
            <div v-if="idx < pipelineStages.length - 1" class="pipeline-connector">
              <span class="material-symbols-outlined">arrow_forward</span>
            </div>
          </template>
        </div>

        <!-- Expanded stage config -->
        <div v-if="expandedStage" class="stage-detail">
          <div class="stage-detail-header">
            <span class="material-symbols-outlined" style="color: var(--c-primary);">
              {{ pipelineStages.find(s => s.key === expandedStage)?.icon }}
            </span>
            <span>{{ pipelineStages.find(s => s.key === expandedStage)?.label }} 阶段配置</span>
          </div>

          <div class="stage-detail-grid">
            <div class="form-group">
              <label>Provider</label>
              <select
                class="form-select"
                :value="getStageProvider(expandedStage)"
                @change="setStageProvider(expandedStage!, ($event.target as HTMLSelectElement).value)"
              >
                <option value="">使用默认</option>
                <option v-for="prov in providers" :key="prov.id" :value="prov.id">{{ prov.name || prov.id }}</option>
              </select>
            </div>
            <div class="form-group">
              <label>Model</label>
              <select
                class="form-select"
                :value="getStageModel(expandedStage)"
                @change="setStageModel(expandedStage!, ($event.target as HTMLSelectElement).value)"
              >
                <option value="">使用默认</option>
                <template v-if="getStageProvider(expandedStage!) && allModels[getStageProvider(expandedStage!)]">
                  <option v-for="m in allModels[getStageProvider(expandedStage!)]" :key="m.id" :value="m.id">{{ m.name || m.id }}</option>
                </template>
              </select>
            </div>
          </div>

          <!-- Tools for this stage -->
          <div v-if="pipelineStages.find(s => s.key === expandedStage)?.tools?.length" class="stage-tools">
            <label>可用工具</label>
            <div class="tool-chips">
              <span
                v-for="tool in pipelineStages.find(s => s.key === expandedStage)?.tools"
                :key="tool"
                class="tool-chip"
              >
                <span class="material-symbols-outlined" style="font-size: 13px;">build</span>
                {{ tool }}
              </span>
            </div>
          </div>
          <div v-else class="stage-tools">
            <label>可用工具</label>
            <span class="no-tools-hint">此阶段无外部工具调用</span>
          </div>
        </div>
      </div>

      <!-- Section 3: Scoring Weights -->
      <div class="editor-section rounded-card">
        <h3><span class="material-symbols-outlined sec-icon">equalizer</span> 评分权重</h3>
        <p class="section-hint">调整五个评分维度的权重（0.0 ~ 2.0，默认 1.0）</p>

        <div class="scoring-layout">
          <!-- Sliders -->
          <div class="scoring-sliders">
            <div v-for="dim in scoringDimensions" :key="dim.key" class="scoring-row">
              <div class="scoring-label">
                <span class="material-symbols-outlined" :style="{ color: dim.color, fontSize: '16px' }">{{ dim.icon }}</span>
                <span>{{ dim.label }}</span>
              </div>
              <input
                type="range" min="0" max="2" step="0.1"
                :value="getWeight(dim.key)"
                :style="sliderFillStyle(getWeight(dim.key), 0, 2, dim.color)"
                @input="setWeight(dim.key, parseFloat(($event.target as HTMLInputElement).value))"
              />
              <span class="scoring-val" :style="{ color: dim.color }">{{ getWeight(dim.key).toFixed(1) }}</span>
            </div>
          </div>

          <!-- Radar chart -->
          <div class="radar-wrap">
            <svg :width="radarSize" :height="radarSize" class="radar-svg">
              <!-- Grid circles -->
              <circle v-for="r in [0.25, 0.5, 0.75, 1.0]" :key="r"
                :cx="radarCenter" :cy="radarCenter" :r="radarRadius * r"
                fill="none" stroke="var(--c-border)" stroke-width="0.5" />
              <!-- Grid lines -->
              <line v-for="(gl, i) in radarGridLines" :key="i"
                :x1="radarCenter" :y1="radarCenter" :x2="gl.x2" :y2="gl.y2"
                stroke="var(--c-border)" stroke-width="0.5" />
              <!-- Data polygon -->
              <polygon
                :points="radarPolygon"
                fill="rgba(0, 242, 255, 0.15)"
                stroke="var(--c-primary)" stroke-width="1.5"
              />
              <!-- Data points -->
              <circle v-for="(pt, i) in radarPoints" :key="'pt'+i"
                :cx="pt.x" :cy="pt.y" r="3"
                :fill="pt.color" />
              <!-- Labels -->
              <text v-for="(pt, i) in radarPoints" :key="'lb'+i"
                :x="pt.lx" :y="pt.ly"
                text-anchor="middle" dominant-baseline="central"
                fill="var(--c-text-muted)" font-size="10" font-family="var(--font-body)" font-weight="500"
              >{{ pt.label }}</text>
            </svg>
          </div>
        </div>
      </div>

      <!-- Section 4: Resources -->
      <div class="editor-section rounded-card">
        <h3><span class="material-symbols-outlined sec-icon">extension</span> 资源绑定</h3>
        <div class="resource-tabs">
          <button
            v-for="rt in [
              { key: 'skills', label: 'Skills', icon: 'auto_awesome', count: form.skill_ids?.length || 0 },
              { key: 'mcp', label: 'MCP 服务', icon: 'hub', count: form.mcp_server_ids?.length || 0 },
              { key: 'kb', label: '知识库', icon: 'library_books', count: form.knowledge_base_ids?.length || 0 },
            ]" :key="rt.key"
            class="resource-tab-btn"
            :class="{ active: resourceTab === rt.key }"
            @click="resourceTab = rt.key as any"
          >
            <span class="material-symbols-outlined" style="font-size: 16px;">{{ rt.icon }}</span>
            {{ rt.label }}
            <span v-if="rt.count" class="res-count">{{ rt.count }}</span>
          </button>
        </div>

        <!-- Skills -->
        <div v-if="resourceTab === 'skills'" class="resource-content">
          <div v-if="skills.length === 0" class="empty-hint-sm">暂无可用 Skill</div>
          <div class="resource-card-grid">
            <div
              v-for="sk in skills" :key="sk.id"
              class="resource-card" :class="{ selected: form.skill_ids?.includes(sk.id) }"
              @click="form.skill_ids = toggleArrayItem(form.skill_ids, sk.id)"
            >
              <span class="rc-check">
                <span class="material-symbols-outlined">{{ form.skill_ids?.includes(sk.id) ? 'check_circle' : 'radio_button_unchecked' }}</span>
              </span>
              <span class="rc-name">{{ sk.emoji || '⚡' }} {{ sk.name }}</span>
            </div>
          </div>
        </div>

        <!-- MCP Servers -->
        <div v-if="resourceTab === 'mcp'" class="resource-content">
          <div v-if="mcpServers.length === 0" class="empty-hint-sm">暂无 MCP 服务</div>
          <div class="resource-card-grid">
            <div
              v-for="srv in mcpServers" :key="srv.name || srv.id"
              class="resource-card" :class="{ selected: form.mcp_server_ids?.includes(srv.name || srv.id) }"
              @click="form.mcp_server_ids = toggleArrayItem(form.mcp_server_ids, srv.name || srv.id)"
            >
              <span class="rc-check">
                <span class="material-symbols-outlined">{{ form.mcp_server_ids?.includes(srv.name || srv.id) ? 'check_circle' : 'radio_button_unchecked' }}</span>
              </span>
              <span class="rc-name">{{ srv.name || srv.id }}</span>
              <span class="rc-meta" v-if="srv.tools?.length">{{ srv.tools.length }} tools</span>
            </div>
          </div>
        </div>

        <!-- Knowledge Bases -->
        <div v-if="resourceTab === 'kb'" class="resource-content">
          <div v-if="knowledgeBases.length === 0" class="empty-hint-sm">暂无知识库</div>
          <div class="resource-card-grid">
            <div
              v-for="kb in knowledgeBases" :key="kb.id"
              class="resource-card" :class="{ selected: form.knowledge_base_ids?.includes(kb.id) }"
              @click="form.knowledge_base_ids = toggleArrayItem(form.knowledge_base_ids, kb.id)"
            >
              <span class="rc-check">
                <span class="material-symbols-outlined">{{ form.knowledge_base_ids?.includes(kb.id) ? 'check_circle' : 'radio_button_unchecked' }}</span>
              </span>
              <span class="rc-name">{{ kb.name }}</span>
              <span class="rc-meta" v-if="kb.item_count">{{ kb.item_count }} docs</span>
            </div>
          </div>
        </div>
      </div>

      <!-- Section 5: Advanced -->
      <div class="editor-section rounded-card">
        <h3><span class="material-symbols-outlined sec-icon">settings</span> 高级参数</h3>

        <div class="adv-group">
          <span class="adv-group-label">质量控制</span>
          <div class="toggle-row" @click="setPipelineParam('enable_quality_gates', !getPipelineParam('enable_quality_gates', true))">
            <button class="custom-toggle" :class="{ on: getPipelineParam('enable_quality_gates', true) }">
              <span class="toggle-track"><span class="toggle-thumb"></span></span>
            </button>
            <span class="toggle-label">启用质量门控</span>
          </div>
          <div class="toggle-row" @click="setPipelineParam('enable_reflexion', !getPipelineParam('enable_reflexion', false))">
            <button class="custom-toggle" :class="{ on: getPipelineParam('enable_reflexion', false) }">
              <span class="toggle-track"><span class="toggle-thumb"></span></span>
            </button>
            <span class="toggle-label">启用 Reflexion 自我反思</span>
          </div>
          <div v-if="getPipelineParam('enable_reflexion', false)" class="slider-row">
            <label>反思轮数</label>
            <input type="range" min="1" max="5" :value="getPipelineParam('reflexion_max_rounds', 2)"
              :style="sliderFillStyle(getPipelineParam('reflexion_max_rounds', 2), 1, 5)"
              @input="setPipelineParam('reflexion_max_rounds', parseInt(($event.target as HTMLInputElement).value))" />
            <span class="slider-val">{{ getPipelineParam('reflexion_max_rounds', 2) }}</span>
          </div>
        </div>

        <div class="adv-group">
          <span class="adv-group-label">多 Agent 协作</span>
          <div class="toggle-row" @click="setPipelineParam('enable_collaboration', !getPipelineParam('enable_collaboration', true))">
            <button class="custom-toggle" :class="{ on: getPipelineParam('enable_collaboration', true) }">
              <span class="toggle-track"><span class="toggle-thumb"></span></span>
            </button>
            <span class="toggle-label">启用多 Agent 协作讨论（高分论文）</span>
          </div>
          <div v-if="getPipelineParam('enable_collaboration', true)" class="slider-row">
            <label>触发分数</label>
            <input type="range" min="5" max="10" step="0.5" :value="getPipelineParam('collaboration_score_threshold', 8)"
              :style="sliderFillStyle(getPipelineParam('collaboration_score_threshold', 8), 5, 10)"
              @input="setPipelineParam('collaboration_score_threshold', parseFloat(($event.target as HTMLInputElement).value))" />
            <span class="slider-val">≥ {{ getPipelineParam('collaboration_score_threshold', 8).toFixed(1) }}</span>
          </div>
        </div>

        <div class="adv-group">
          <span class="adv-group-label">阈值设置</span>
          <div class="slider-row">
            <label>Triage 阈值</label>
            <input type="range" min="0" max="1" step="0.05" :value="getPipelineParam('triage_threshold', 0.4)"
              :style="sliderFillStyle(getPipelineParam('triage_threshold', 0.4), 0, 1)"
              @input="setPipelineParam('triage_threshold', parseFloat(($event.target as HTMLInputElement).value))" />
            <span class="slider-val">{{ getPipelineParam('triage_threshold', 0.4).toFixed(2) }}</span>
          </div>
          <div class="slider-row">
            <label>SPECTER 权重</label>
            <input type="range" min="0" max="1" step="0.05" :value="getPipelineParam('specter_similarity_weight', 0.4)"
              :style="sliderFillStyle(getPipelineParam('specter_similarity_weight', 0.4), 0, 1)"
              @input="setPipelineParam('specter_similarity_weight', parseFloat(($event.target as HTMLInputElement).value))" />
            <span class="slider-val">{{ getPipelineParam('specter_similarity_weight', 0.4).toFixed(2) }}</span>
          </div>
          <div class="slider-row">
            <label>Critic 触发阈值</label>
            <input type="range" min="0" max="1" step="0.05" :value="getPipelineParam('critic_threshold', 0.7)"
              :style="sliderFillStyle(getPipelineParam('critic_threshold', 0.7), 0, 1)"
              @input="setPipelineParam('critic_threshold', parseFloat(($event.target as HTMLInputElement).value))" />
            <span class="slider-val">{{ getPipelineParam('critic_threshold', 0.7).toFixed(2) }}</span>
          </div>
        </div>
      </div>

    </div>

    <!-- No selection -->
    <div v-else class="profile-editor empty-editor">
      <span class="material-symbols-outlined" style="font-size: 48px; color: var(--c-text-muted);">tune</span>
      <p style="color: var(--c-text-muted);">选择一个配置进行编辑</p>
    </div>
  </div>
</template>

<style scoped>
/* ==================== Layout ==================== */
.profiles-panel {
  display: grid;
  grid-template-columns: 280px 1fr;
  gap: 24px;
  min-height: 500px;
}

/* ==================== Profile List ==================== */
.profile-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  padding: 16px;
  align-self: start;
  max-height: calc(100vh - 180px);
  overflow-y: auto;
}
.btn-full { width: 100%; margin-bottom: 10px; }
.loading-hint { text-align: center; color: var(--c-text-muted); padding: 20px 0; font-size: 13px; }

.profile-card {
  padding: 14px 16px;
  border-radius: 10px;
  cursor: pointer;
  border: 1px solid transparent;
  border-left: 3px solid transparent;
  transition: all 0.2s ease;
  background: transparent;
  position: relative;
}
.profile-card:hover {
  background: var(--c-primary-dim);
  border-left-color: rgba(0, 242, 255, 0.3);
}
.profile-card.active {
  background: linear-gradient(135deg, var(--c-primary-dim), transparent);
  border-left-color: var(--c-primary);
  border-color: rgba(0, 242, 255, 0.2);
  box-shadow: inset 0 0 20px rgba(0, 242, 255, 0.03);
}

.profile-card-top { display: flex; align-items: center; gap: 12px; }
.profile-icon {
  font-size: 24px;
  color: var(--c-primary);
  flex-shrink: 0;
  width: 40px;
  height: 40px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--c-primary-dim);
  border-radius: 10px;
  border: 1px solid rgba(0, 242, 255, 0.12);
}
.profile-card-info { flex: 1; display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.profile-card-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--c-text-main);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.profile-card-desc {
  font-size: 11px;
  color: var(--c-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  line-height: 1.4;
}
.system-badge {
  font-size: 9px;
  color: var(--c-text-muted);
  border: 1px solid var(--c-border);
  border-radius: 4px;
  padding: 2px 7px;
  flex-shrink: 0;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.profile-card-bottom {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
  padding-left: 52px;
}
.complexity-pill {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  font-weight: 600;
  padding: 3px 10px;
  border: 1px solid;
  border-radius: 12px;
  letter-spacing: 0.02em;
}
.default-badge {
  font-size: 9px;
  color: var(--c-secondary);
  border: 1px solid rgba(0, 255, 157, 0.3);
  border-radius: 4px;
  padding: 2px 7px;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  background: rgba(0, 255, 157, 0.06);
}

/* ==================== Editor ==================== */
.profile-editor {
  overflow-y: auto;
  max-height: calc(100vh - 160px);
  display: flex;
  flex-direction: column;
  gap: 20px;
  padding-right: 4px;
}
.profile-editor::-webkit-scrollbar { width: 4px; }
.profile-editor::-webkit-scrollbar-thumb { background: var(--c-border); border-radius: 2px; }
.profile-editor::-webkit-scrollbar-track { background: transparent; }

.empty-editor {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 12px;
  padding: 80px 60px;
  gap: 12px;
}

.editor-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 20px;
  position: sticky;
  top: 0;
  z-index: 10;
  background: var(--bg-panel);
  backdrop-filter: blur(12px);
  border: 1px solid var(--c-border);
  border-radius: 10px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
}
.save-msg { font-size: 12px; color: var(--c-secondary); margin-left: auto; font-weight: 500; }
.save-msg.error { color: var(--c-alert); }

.editor-section h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--c-primary);
  margin: 0 0 16px;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  font-weight: 700;
  font-family: var(--font-head);
}
.sec-icon { font-size: 18px; }
.section-hint {
  font-size: 12px;
  color: var(--c-text-muted);
  margin: -10px 0 16px;
  padding-left: 26px;
}
.stage-count {
  font-size: 11px;
  color: var(--c-text-muted);
  margin-left: auto;
  font-weight: 400;
  text-transform: none;
  letter-spacing: 0;
  background: var(--c-primary-dim);
  padding: 2px 10px;
  border-radius: 10px;
}

/* ==================== Form ==================== */
.form-row-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.form-input, .form-select {
  width: 100%;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  color: var(--c-text-main);
  padding: 10px 14px;
  border-radius: 8px;
  font-size: 0.85rem;
  outline: none;
  transition: border-color 0.2s, box-shadow 0.2s;
  font-family: var(--font-body);
}
.form-input:focus, .form-select:focus {
  border-color: var(--c-primary);
  box-shadow: 0 0 0 3px var(--c-primary-dim);
}

/* ==================== Complexity Selector ==================== */
.complexity-selector { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; }
.complexity-option {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  border: 1px solid var(--c-border);
  border-radius: 10px;
  cursor: pointer;
  transition: all 0.25s ease;
  color: var(--c-text-muted);
  position: relative;
  overflow: hidden;
}
.complexity-option::before {
  content: '';
  position: absolute;
  inset: 0;
  background: linear-gradient(135deg, color-mix(in srgb, var(--accent) 6%, transparent), transparent);
  opacity: 0;
  transition: opacity 0.25s;
}
.complexity-option input { display: none; }
.complexity-option.active {
  border-color: var(--accent);
  color: var(--accent);
  box-shadow: 0 0 16px color-mix(in srgb, var(--accent) 12%, transparent);
}
.complexity-option.active::before { opacity: 1; }
.complexity-option:hover { border-color: color-mix(in srgb, var(--accent) 40%, var(--c-border)); }
.co-icon { font-size: 22px; flex-shrink: 0; position: relative; z-index: 1; }
.co-text { display: flex; flex-direction: column; gap: 2px; min-width: 0; position: relative; z-index: 1; }
.co-label { font-size: 12px; font-weight: 700; letter-spacing: 0.02em; }
.co-desc { font-size: 10px; opacity: 0.65; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

/* ==================== Pipeline Flow ==================== */
.pipeline-flow {
  display: flex;
  align-items: stretch;
  gap: 0;
  overflow-x: auto;
  padding: 12px 4px 16px;
  scrollbar-width: thin;
}
.pipeline-flow::-webkit-scrollbar { height: 3px; }
.pipeline-flow::-webkit-scrollbar-thumb { background: var(--c-border); border-radius: 2px; }

.pipeline-node {
  flex: 1;
  min-width: 120px;
  max-width: 165px;
  padding: 12px 14px;
  border-radius: 10px;
  cursor: pointer;
  border: 1px solid var(--c-border);
  transition: all 0.25s ease;
  background: var(--bg-main);
  position: relative;
}
.pipeline-node::after {
  content: '';
  position: absolute;
  bottom: 0;
  left: 50%;
  transform: translateX(-50%);
  width: 0;
  height: 2px;
  background: var(--c-primary);
  border-radius: 1px;
  transition: width 0.3s ease;
}
.pipeline-node.enabled {
  border-color: rgba(0, 242, 255, 0.2);
}
.pipeline-node.enabled:hover {
  border-color: rgba(0, 242, 255, 0.4);
  background: var(--c-primary-dim);
  transform: translateY(-2px);
  box-shadow: 0 6px 16px rgba(0, 242, 255, 0.06);
}
.pipeline-node.expanded {
  border-color: var(--c-primary);
  background: var(--c-primary-dim);
  box-shadow: 0 0 20px rgba(0, 242, 255, 0.08);
}
.pipeline-node.expanded::after { width: 60%; }
.pipeline-node.disabled {
  opacity: 0.35;
  filter: grayscale(0.5);
}

.node-header { display: flex; align-items: center; gap: 6px; }
.node-icon {
  font-size: 20px;
  color: var(--c-primary);
  filter: drop-shadow(0 0 4px rgba(0, 242, 255, 0.2));
}
.node-label {
  font-size: 12px;
  font-weight: 700;
  color: var(--c-text-main);
  letter-spacing: 0.02em;
}
.node-model-tag {
  font-size: 9px;
  padding: 2px 6px;
  border-radius: 4px;
  background: rgba(0, 242, 255, 0.1);
  color: var(--c-primary);
  max-width: 70px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 500;
}
.node-expand-icon {
  font-size: 16px;
  color: var(--c-text-muted);
  margin-left: auto;
  transition: transform 0.2s;
}
.pipeline-node.expanded .node-expand-icon { transform: rotate(180deg); color: var(--c-primary); }
.node-desc {
  font-size: 10px;
  color: var(--c-text-muted);
  margin-top: 6px;
  line-height: 1.4;
}

/* Toggle switch */
.node-toggle {
  background: none;
  border: none;
  padding: 0;
  cursor: pointer;
  flex-shrink: 0;
}
.toggle-track {
  display: block;
  width: 28px;
  height: 15px;
  border-radius: 8px;
  background: rgba(148, 163, 184, 0.3);
  position: relative;
  transition: background 0.25s;
}
.node-toggle.on .toggle-track {
  background: var(--c-primary);
  box-shadow: 0 0 8px rgba(0, 242, 255, 0.3);
}
.toggle-thumb {
  display: block;
  width: 11px;
  height: 11px;
  border-radius: 50%;
  background: #fff;
  position: absolute;
  top: 2px;
  left: 2px;
  transition: left 0.25s cubic-bezier(0.4, 0, 0.2, 1);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.2);
}
.node-toggle.on .toggle-thumb { left: 15px; }

.pipeline-connector {
  display: flex;
  align-items: center;
  padding: 0 4px;
  flex-shrink: 0;
}
.pipeline-connector .material-symbols-outlined {
  font-size: 18px;
  color: rgba(0, 242, 255, 0.25);
}

/* Stage detail panel */
.stage-detail {
  margin-top: 16px;
  padding: 20px;
  border-radius: 10px;
  border: 1px solid rgba(0, 242, 255, 0.15);
  background: linear-gradient(135deg, rgba(0, 242, 255, 0.03), transparent);
  backdrop-filter: blur(4px);
  animation: slideDown 0.2s ease;
}
@keyframes slideDown {
  from { opacity: 0; transform: translateY(-8px); }
  to { opacity: 1; transform: translateY(0); }
}
.stage-detail-header {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 13px;
  font-weight: 700;
  color: var(--c-text-main);
  margin-bottom: 16px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--c-border);
  font-family: var(--font-head);
  letter-spacing: 0.03em;
}
.stage-detail-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.stage-tools { margin-top: 14px; }
.stage-tools label {
  font-size: 10px;
  color: var(--c-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.08em;
  display: block;
  margin-bottom: 8px;
  font-weight: 600;
}
.tool-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.tool-chip {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  padding: 4px 10px;
  border-radius: 6px;
  background: rgba(0, 242, 255, 0.06);
  color: var(--c-primary);
  border: 1px solid rgba(0, 242, 255, 0.12);
  font-family: 'SF Mono', 'Fira Code', monospace;
  font-weight: 500;
}
.no-tools-hint { font-size: 11px; color: var(--c-text-muted); font-style: italic; }

/* ==================== Scoring Weights ==================== */
.scoring-layout {
  display: flex;
  gap: 32px;
  align-items: center;
}
.scoring-sliders {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.scoring-row {
  display: flex;
  align-items: center;
  gap: 12px;
}
.scoring-label {
  display: flex;
  align-items: center;
  gap: 7px;
  width: 85px;
  font-size: 12px;
  color: var(--c-text-muted);
  font-weight: 600;
}
.scoring-row input[type="range"] {
  flex: 1;
  -webkit-appearance: none;
  appearance: none;
  height: 6px;
  border-radius: 3px;
  outline: none;
  border: none;
  cursor: pointer;
  transition: filter 0.2s;
  box-shadow: inset 0 1px 2px rgba(0, 0, 0, 0.2);
}
.scoring-row input[type="range"]:hover {
  filter: brightness(1.15);
}
.scoring-row input[type="range"]::-webkit-slider-thumb {
  -webkit-appearance: none;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  background: var(--c-primary);
  cursor: pointer;
  box-shadow: 0 0 0 3px rgba(0, 242, 255, 0.15), 0 0 8px rgba(0, 242, 255, 0.3);
  border: 2px solid #fff;
  transition: all 0.15s ease;
}
.scoring-row input[type="range"]::-webkit-slider-thumb:hover {
  box-shadow: 0 0 0 5px rgba(0, 242, 255, 0.12), 0 0 12px rgba(0, 242, 255, 0.4);
}
.scoring-row input[type="range"]:active::-webkit-slider-thumb {
  width: 16px;
  height: 16px;
  box-shadow: 0 0 0 6px rgba(0, 242, 255, 0.1), 0 0 16px rgba(0, 242, 255, 0.5);
}
.scoring-row input[type="range"]::-moz-range-thumb {
  width: 14px;
  height: 14px;
  border-radius: 50%;
  background: var(--c-primary);
  cursor: pointer;
  box-shadow: 0 0 0 3px rgba(0, 242, 255, 0.15), 0 0 8px rgba(0, 242, 255, 0.3);
  border: 2px solid #fff;
}
.scoring-row input[type="range"]::-moz-range-track {
  height: 6px;
  border-radius: 3px;
  border: none;
  background: transparent;
}
.scoring-val {
  min-width: 36px;
  text-align: right;
  font-weight: 700;
  font-size: 14px;
  font-family: var(--font-head);
  text-shadow: 0 0 8px rgba(0, 242, 255, 0.2);
}

.radar-wrap {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 160px;
  height: 160px;
  background: radial-gradient(circle, rgba(0, 242, 255, 0.03) 0%, transparent 70%);
  border-radius: 50%;
  border: 1px solid rgba(0, 242, 255, 0.06);
}
.radar-svg { overflow: visible; }

/* ==================== Resources ==================== */
.resource-tabs {
  display: flex;
  gap: 6px;
  margin-bottom: 16px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--c-border);
}
.resource-tab-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  border-radius: 8px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--c-text-muted);
  font-size: 12px;
  cursor: pointer;
  transition: all 0.2s;
  font-family: var(--font-body);
  font-weight: 500;
}
.resource-tab-btn:hover {
  background: var(--c-primary-dim);
  color: var(--c-text-main);
}
.resource-tab-btn.active {
  border-color: var(--c-primary);
  color: var(--c-primary);
  background: var(--c-primary-dim);
  box-shadow: 0 0 10px rgba(0, 242, 255, 0.06);
}
.res-count {
  font-size: 10px;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 8px;
  background: var(--c-primary);
  color: var(--bg-main);
  min-width: 18px;
  text-align: center;
}
.resource-content { min-height: 60px; }

/* Resource card grid */
.resource-card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 8px;
}
.resource-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  border-radius: 10px;
  border: 1px solid var(--c-border);
  cursor: pointer;
  transition: all 0.2s ease;
  background: transparent;
  position: relative;
  overflow: hidden;
}
.resource-card::before {
  content: '';
  position: absolute;
  inset: 0;
  background: linear-gradient(135deg, rgba(0, 242, 255, 0.06), transparent);
  opacity: 0;
  transition: opacity 0.2s;
}
.resource-card:hover {
  border-color: rgba(0, 242, 255, 0.3);
  background: rgba(0, 242, 255, 0.02);
}
.resource-card.selected {
  border-color: var(--c-primary);
  background: rgba(0, 242, 255, 0.04);
  box-shadow: 0 0 12px rgba(0, 242, 255, 0.06), inset 0 0 20px rgba(0, 242, 255, 0.02);
}
.resource-card.selected::before { opacity: 1; }
.rc-check {
  flex-shrink: 0;
  position: relative;
  z-index: 1;
}
.rc-check .material-symbols-outlined {
  font-size: 20px;
  color: var(--c-text-muted);
  transition: all 0.2s;
}
.resource-card.selected .rc-check .material-symbols-outlined {
  color: var(--c-primary);
  filter: drop-shadow(0 0 4px rgba(0, 242, 255, 0.3));
}
.rc-name {
  font-size: 13px;
  color: var(--c-text-main);
  font-weight: 500;
  position: relative;
  z-index: 1;
  flex: 1;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.rc-meta {
  font-size: 10px;
  color: var(--c-text-muted);
  padding: 2px 8px;
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.06);
  flex-shrink: 0;
  position: relative;
  z-index: 1;
}
.empty-hint-sm { font-size: 12px; color: var(--c-text-muted); padding: 12px 0; text-align: center; }

/* ==================== Advanced ==================== */
.adv-group {
  margin-bottom: 20px;
  padding-bottom: 16px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.04);
}
.adv-group:last-child { margin-bottom: 0; border-bottom: none; padding-bottom: 0; }
.adv-group-label {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 10px;
  color: var(--c-primary);
  text-transform: uppercase;
  letter-spacing: 0.1em;
  font-weight: 700;
  margin-bottom: 12px;
  font-family: var(--font-head);
}
.adv-group-label::after {
  content: '';
  flex: 1;
  height: 1px;
  background: linear-gradient(to right, var(--c-border), transparent);
}

/* Custom toggle switch (reusable) */
.custom-toggle {
  background: none;
  border: none;
  padding: 0;
  cursor: pointer;
  flex-shrink: 0;
}
.custom-toggle .toggle-track {
  display: block;
  width: 36px;
  height: 20px;
  border-radius: 10px;
  background: rgba(148, 163, 184, 0.25);
  border: 1px solid rgba(148, 163, 184, 0.15);
  position: relative;
  transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
}
.custom-toggle.on .toggle-track {
  background: linear-gradient(135deg, var(--c-primary), rgba(0, 242, 255, 0.7));
  border-color: rgba(0, 242, 255, 0.3);
  box-shadow: 0 0 12px rgba(0, 242, 255, 0.25), inset 0 0 6px rgba(255, 255, 255, 0.1);
}
.custom-toggle .toggle-thumb {
  display: block;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: #fff;
  position: absolute;
  top: 2px;
  left: 2px;
  transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.2);
}
.custom-toggle.on .toggle-thumb {
  left: 18px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.2), 0 0 6px rgba(0, 242, 255, 0.3);
}

.toggle-row {
  display: flex;
  align-items: center;
  gap: 12px;
  cursor: pointer;
  margin-bottom: 8px;
  padding: 8px 12px;
  border-radius: 8px;
  transition: background 0.15s;
}
.toggle-row:hover { background: var(--c-primary-dim); }
.toggle-label {
  font-size: 13px;
  color: var(--c-text-main);
  font-weight: 500;
}

/* Custom range slider */
.slider-row {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 12px;
  color: var(--c-text-muted);
  padding: 6px 12px;
  margin-bottom: 8px;
}
.slider-row label {
  min-width: 110px;
  font-weight: 500;
}
.slider-row input[type="range"] {
  flex: 1;
  -webkit-appearance: none;
  appearance: none;
  height: 6px;
  border-radius: 3px;
  outline: none;
  border: none;
  cursor: pointer;
  transition: filter 0.2s;
  box-shadow: inset 0 1px 2px rgba(0, 0, 0, 0.2);
}
.slider-row input[type="range"]:hover {
  filter: brightness(1.15);
}
.slider-row input[type="range"]::-webkit-slider-thumb {
  -webkit-appearance: none;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  background: var(--c-primary);
  cursor: pointer;
  box-shadow: 0 0 0 3px rgba(0, 242, 255, 0.15), 0 0 8px rgba(0, 242, 255, 0.3);
  border: 2px solid #fff;
  transition: all 0.15s ease;
}
.slider-row input[type="range"]::-webkit-slider-thumb:hover {
  box-shadow: 0 0 0 5px rgba(0, 242, 255, 0.12), 0 0 12px rgba(0, 242, 255, 0.4);
}
.slider-row input[type="range"]:active::-webkit-slider-thumb {
  width: 16px;
  height: 16px;
  box-shadow: 0 0 0 6px rgba(0, 242, 255, 0.1), 0 0 16px rgba(0, 242, 255, 0.5);
}
.slider-row input[type="range"]::-moz-range-thumb {
  width: 14px;
  height: 14px;
  border-radius: 50%;
  background: var(--c-primary);
  cursor: pointer;
  box-shadow: 0 0 0 3px rgba(0, 242, 255, 0.15), 0 0 8px rgba(0, 242, 255, 0.3);
  border: 2px solid #fff;
}
.slider-row input[type="range"]::-moz-range-track {
  height: 6px;
  border-radius: 3px;
  border: none;
  background: transparent;
}
.slider-val {
  min-width: 40px;
  text-align: right;
  color: var(--c-primary);
  font-weight: 700;
  font-family: var(--font-head);
  font-size: 14px;
  text-shadow: 0 0 8px rgba(0, 242, 255, 0.2);
}

/* ==================== Responsive ==================== */
@media (max-width: 900px) {
  .profiles-panel { grid-template-columns: 1fr; }
  .profile-list {
    flex-direction: row;
    flex-wrap: wrap;
    overflow-x: auto;
    max-height: none;
  }
  .profile-card { flex: 0 0 auto; min-width: 220px; }
  .form-row-grid { grid-template-columns: 1fr; }
  .complexity-selector { grid-template-columns: repeat(2, 1fr); }
  .scoring-layout { flex-direction: column; }
  .radar-wrap { width: 100%; }
  .stage-detail-grid { grid-template-columns: 1fr; }
  .checkbox-grid, .resource-card-grid { grid-template-columns: 1fr; }
}
</style>
