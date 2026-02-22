<script setup lang="ts">
/**
 * Knowledge Graph Visualization Component
 * Uses vis-network for interactive graph rendering
 */
import { ref, onMounted, onUnmounted, watch } from 'vue'
import * as kbApi from '@/api/knowledgeBase'
import type { GraphNode, GraphEdge } from '@/api/knowledgeBase'

const props = defineProps<{
  baseId: string
}>()

const containerRef = ref<HTMLDivElement | null>(null)
const isLoading = ref(false)
const error = ref('')
const nodes = ref<GraphNode[]>([])
const edges = ref<GraphEdge[]>([])
const selectedEntity = ref<GraphNode | null>(null)
const entityChunks = ref<any[]>([])
const loadingChunks = ref(false)

let network: any = null

// Entity type → color mapping
const TYPE_COLORS: Record<string, string> = {
  Person: '#ef4444',
  Organization: '#3b82f6',
  Technology: '#10b981',
  Concept: '#8b5cf6',
  Method: '#f59e0b',
  Dataset: '#06b6d4',
  Metric: '#ec4899',
  Tool: '#14b8a6',
  Location: '#f97316',
  Event: '#6366f1',
  Paper: '#84cc16',
}

function getColor(type: string): string {
  return TYPE_COLORS[type] || '#6b7280'
}

async function loadGraph() {
  isLoading.value = true
  error.value = ''
  try {
    const res = await kbApi.getGraph(props.baseId)
    nodes.value = res.nodes || []
    edges.value = res.edges || []
    renderGraph()
  } catch (e: any) {
    error.value = e?.message || '加载知识图谱失败'
  } finally {
    isLoading.value = false
  }
}

function renderGraph() {
  if (!containerRef.value || nodes.value.length === 0) return

  // Dynamically import vis-network
  import('vis-network/standalone/umd/vis-network.min.js').then((vis) => {
    const visNodes = new vis.DataSet(
      nodes.value.map(n => ({
        id: n.id,
        label: n.name,
        title: `${n.name}\n类型: ${n.type}\n关联 chunks: ${n.chunkCount}`,
        color: {
          background: getColor(n.type),
          border: getColor(n.type),
          highlight: { background: getColor(n.type), border: '#fff' },
        },
        font: { color: '#e5e7eb', size: 12 },
        size: Math.min(10 + n.chunkCount * 3, 40),
        shape: 'dot',
      }))
    )

    const visEdges = new vis.DataSet(
      edges.value.map(e => ({
        id: e.id,
        from: e.source,
        to: e.target,
        label: e.relation,
        font: { color: '#9ca3af', size: 9, strokeWidth: 0 },
        color: { color: '#4b5563', highlight: '#60a5fa' },
        arrows: 'to',
        smooth: { enabled: true, type: 'continuous', roundness: 0.5 },
      }))
    )

    const options = {
      physics: {
        enabled: true,
        solver: 'forceAtlas2Based',
        forceAtlas2Based: { gravitationalConstant: -80, springLength: 120 },
        stabilization: { iterations: 100 },
      },
      interaction: {
        hover: true,
        zoomView: true,
        dragView: true,
        tooltipDelay: 200,
      },
      layout: { improvedLayout: true },
    }

    if (network) network.destroy()
    network = new vis.Network(containerRef.value!, { nodes: visNodes, edges: visEdges }, options)

    network.on('click', (params: any) => {
      if (params.nodes.length > 0) {
        const nodeId = params.nodes[0]
        const node = nodes.value.find(n => n.id === nodeId)
        if (node) {
          selectedEntity.value = node
          loadEntityChunks(node.id)
        }
      } else {
        selectedEntity.value = null
        entityChunks.value = []
      }
    })
  }).catch(() => {
    error.value = 'vis-network 库加载失败，请确保已安装: npm i vis-network'
  })
}

async function loadEntityChunks(entityId: string) {
  loadingChunks.value = true
  try {
    const res = await kbApi.getEntityChunks(props.baseId, entityId)
    entityChunks.value = res.chunks || []
  } catch {
    entityChunks.value = []
  } finally {
    loadingChunks.value = false
  }
}

watch(() => props.baseId, () => {
  selectedEntity.value = null
  entityChunks.value = []
  loadGraph()
})

onMounted(() => {
  loadGraph()
})

onUnmounted(() => {
  if (network) {
    network.destroy()
    network = null
  }
})

// Collect unique types for legend
function getUniqueTypes(): string[] {
  const types = new Set(nodes.value.map(n => n.type))
  return Array.from(types).sort()
}
</script>

<template>
  <div class="knowledge-graph">
    <!-- Loading -->
    <div v-if="isLoading" class="graph-loading">
      <span class="material-symbols-outlined spinning">progress_activity</span>
      <span>正在加载知识图谱...</span>
    </div>

    <!-- Error -->
    <div v-else-if="error" class="graph-error">
      <span class="material-symbols-outlined">error</span>
      <p>{{ error }}</p>
    </div>

    <!-- Empty -->
    <div v-else-if="nodes.length === 0 && !isLoading" class="graph-empty">
      <span class="material-symbols-outlined">hub</span>
      <p class="empty-title">暂无图谱数据</p>
      <p class="empty-hint">启用 Graph RAG 并处理文档后，将自动构建知识图谱</p>
    </div>

    <!-- Graph -->
    <template v-else>
      <!-- Stats bar -->
      <div class="graph-stats">
        <span class="stat-item">
          <span class="material-symbols-outlined">circle</span>
          {{ nodes.length }} 个实体
        </span>
        <span class="stat-item">
          <span class="material-symbols-outlined">arrow_forward</span>
          {{ edges.length }} 条关系
        </span>
        <button class="icon-btn sm" @click="loadGraph" title="刷新">
          <span class="material-symbols-outlined">refresh</span>
        </button>
      </div>

      <!-- Legend -->
      <div class="graph-legend">
        <span
          v-for="t in getUniqueTypes()"
          :key="t"
          class="legend-item"
        >
          <span class="legend-dot" :style="{ background: getColor(t) }"></span>
          {{ t }}
        </span>
      </div>

      <!-- Network container -->
      <div ref="containerRef" class="graph-container"></div>

      <!-- Entity detail panel -->
      <Transition name="slide-right">
        <div v-if="selectedEntity" class="entity-panel">
          <div class="entity-header">
            <div class="entity-type-badge" :style="{ background: getColor(selectedEntity.type) }">
              {{ selectedEntity.type }}
            </div>
            <h4>{{ selectedEntity.name }}</h4>
            <button class="icon-btn sm" @click="selectedEntity = null; entityChunks = []">
              <span class="material-symbols-outlined">close</span>
            </button>
          </div>
          <div class="entity-info">
            <span>关联 chunks: {{ selectedEntity.chunkCount }}</span>
          </div>

          <div class="entity-chunks">
            <div v-if="loadingChunks" class="chunks-loading">
              <span class="material-symbols-outlined spinning">progress_activity</span>
            </div>
            <div v-else-if="entityChunks.length === 0" class="chunks-empty">
              暂无关联内容
            </div>
            <div v-else>
              <div v-for="(chunk, idx) in entityChunks" :key="idx" class="chunk-card">
                <div class="chunk-meta">
                  <span v-if="chunk.page" class="meta-tag">第 {{ chunk.page }} 页</span>
                </div>
                <div class="chunk-content">{{ chunk.content }}</div>
              </div>
            </div>
          </div>
        </div>
      </Transition>
    </template>
  </div>
</template>

<style scoped>
.knowledge-graph {
  position: relative;
  min-height: 400px;
}

.graph-loading,
.graph-error,
.graph-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 60px 24px;
  text-align: center;
  color: var(--c-text-muted);
}

.graph-loading .material-symbols-outlined,
.graph-error .material-symbols-outlined,
.graph-empty .material-symbols-outlined {
  font-size: 48px;
  opacity: 0.3;
  margin-bottom: 12px;
}

.empty-title { font-size: 0.95rem; color: var(--c-text-main); margin: 0; }
.empty-hint { font-size: 0.82rem; margin-top: 6px; }

.graph-stats {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 8px 12px;
  font-size: 0.82rem;
  color: var(--c-text-muted);
}

.stat-item {
  display: flex;
  align-items: center;
  gap: 4px;
}

.stat-item .material-symbols-outlined {
  font-size: 14px;
}

.graph-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  padding: 4px 12px 8px;
}

.legend-item {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 0.72rem;
  color: var(--c-text-muted);
}

.legend-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}

.graph-container {
  width: 100%;
  height: 500px;
  border: 1px solid var(--c-border);
  border-radius: 10px;
  background: var(--bg-panel);
}

/* Entity detail panel */
.entity-panel {
  position: absolute;
  top: 0;
  right: 0;
  width: 320px;
  max-height: 100%;
  background: var(--bg-panel);
  border: 1px solid var(--c-border);
  border-radius: 10px;
  padding: 16px;
  overflow-y: auto;
  box-shadow: -4px 0 12px rgba(0,0,0,0.15);
  z-index: 10;
}

.entity-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}

.entity-header h4 {
  flex: 1;
  margin: 0;
  font-size: 0.95rem;
  color: var(--c-text-main);
}

.entity-type-badge {
  padding: 2px 8px;
  border-radius: 4px;
  font-size: 0.7rem;
  color: #fff;
  font-weight: 500;
}

.entity-info {
  font-size: 0.8rem;
  color: var(--c-text-muted);
  margin-bottom: 12px;
}

.entity-chunks {
  border-top: 1px solid var(--c-border);
  padding-top: 12px;
}

.chunk-card {
  padding: 10px;
  background: var(--bg-main);
  border: 1px solid var(--c-border);
  border-radius: 8px;
  margin-bottom: 8px;
}

.chunk-meta {
  margin-bottom: 6px;
}

.meta-tag {
  font-size: 0.7rem;
  padding: 1px 6px;
  border-radius: 4px;
  background: rgba(59, 130, 246, 0.1);
  color: #3b82f6;
}

.chunk-content {
  font-size: 0.82rem;
  color: var(--c-text-main);
  line-height: 1.5;
  max-height: 100px;
  overflow: hidden;
  white-space: pre-wrap;
}

.chunks-loading {
  text-align: center;
  padding: 20px;
  color: var(--c-text-muted);
}

.chunks-empty {
  text-align: center;
  padding: 20px;
  font-size: 0.82rem;
  color: var(--c-text-muted);
}

.icon-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  background: transparent;
  border: none;
  color: var(--c-text-muted);
  cursor: pointer;
  border-radius: 6px;
  transition: all 0.15s;
  flex-shrink: 0;
}
.icon-btn:hover { background: var(--bg-main); color: var(--c-primary); }
.icon-btn.sm { width: 28px; height: 28px; }
.icon-btn.sm .material-symbols-outlined { font-size: 17px; }

/* Transitions */
.slide-right-enter-active,
.slide-right-leave-active {
  transition: all 0.2s ease;
}
.slide-right-enter-from,
.slide-right-leave-to {
  opacity: 0;
  transform: translateX(20px);
}

@keyframes spin {
  to { transform: rotate(360deg); }
}
.spinning {
  animation: spin 1s linear infinite;
}
</style>
