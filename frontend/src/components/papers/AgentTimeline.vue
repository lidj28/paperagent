<script setup lang="ts">
import type { StageTrace } from '@/api/paperFeed'

defineProps<{
  traces: StageTrace[]
  currentStage?: string
}>()

const stageIcons: Record<string, string> = {
  triage: 'filter_alt',
  read: 'auto_stories',
  analyze: 'biotech',
  critique: 'rate_review',
  evaluate: 'analytics',
  recommend: 'thumb_up',
  report: 'description',
  publish: 'publish',
}

function statusClass(status: string) {
  switch (status) {
    case 'completed': return 'st-completed'
    case 'running': return 'st-running'
    case 'failed': return 'st-failed'
    case 'skipped': return 'st-skipped'
    default: return 'st-pending'
  }
}

function formatDuration(ms: number) {
  if (ms < 1000) return `${ms}ms`
  return `${(ms / 1000).toFixed(1)}s`
}

function parseToolCalls(json?: string): Array<{ name: string; result_summary?: string }> {
  if (!json) return []
  try {
    return JSON.parse(json)
  } catch {
    return []
  }
}
</script>

<template>
  <div class="agent-timeline">
    <!-- Horizontal step indicator -->
    <div class="timeline-steps">
      <template v-for="(trace, idx) in traces" :key="trace.id">
        <div
          class="step-node"
          :class="[statusClass(trace.status), { current: currentStage === trace.stage_key }]"
          :title="trace.stage_name"
        >
          <span class="material-symbols-outlined">{{ stageIcons[trace.stage_key] || 'circle' }}</span>
        </div>
        <div v-if="idx < traces.length - 1" class="step-line" :class="statusClass(trace.status)"></div>
      </template>
    </div>

    <!-- Detail list -->
    <div class="timeline-details">
      <details v-for="trace in traces" :key="trace.id" class="trace-detail" :class="statusClass(trace.status)">
        <summary class="trace-summary">
          <span class="material-symbols-outlined stage-icon">{{ stageIcons[trace.stage_key] || 'circle' }}</span>
          <span class="stage-name">{{ trace.stage_name }}</span>
          <span v-if="trace.agent_role" class="agent-role text-muted">({{ trace.agent_role }})</span>
          <span class="trace-meta">
            <span v-if="trace.model_id" class="meta-chip">{{ trace.model_id }}</span>
            <span class="meta-chip">{{ formatDuration(trace.duration_ms) }}</span>
            <span v-if="trace.tokens_used" class="meta-chip">{{ trace.tokens_used }} tok</span>
            <span v-if="trace.confidence != null" class="meta-chip" :class="trace.confidence >= 0.7 ? 'text-green' : 'text-muted'">
              conf: {{ (trace.confidence * 100).toFixed(0) }}%
            </span>
          </span>
          <span class="status-dot" :class="statusClass(trace.status)"></span>
        </summary>

        <div class="trace-body">
          <!-- Input summary -->
          <div v-if="trace.input_summary" class="trace-section">
            <h5>Input</h5>
            <p>{{ trace.input_summary }}</p>
          </div>

          <!-- Output summary -->
          <div v-if="trace.output_summary" class="trace-section">
            <h5>Output</h5>
            <p>{{ trace.output_summary }}</p>
          </div>

          <!-- Tool calls -->
          <div v-if="parseToolCalls(trace.tool_calls_json).length" class="trace-section">
            <h5>
              <span class="material-symbols-outlined" style="font-size: 16px;">build</span>
              Tool Calls ({{ parseToolCalls(trace.tool_calls_json).length }})
            </h5>
            <div
              v-for="(tc, i) in parseToolCalls(trace.tool_calls_json)"
              :key="i"
              class="tool-call-item"
              :class="{ 'tool-academic': tc.name.includes('_s2') || tc.name.includes('verify_') || tc.name.includes('assess_') || tc.name.includes('fwci') || tc.name.includes('benchmark') }"
            >
              <span class="tool-name">{{ tc.name }}</span>
              <span v-if="tc.result_summary" class="tool-result text-muted">{{ tc.result_summary }}</span>
            </div>
          </div>

          <!-- Error -->
          <div v-if="trace.error" class="trace-section trace-error">
            <h5 class="text-red">Error</h5>
            <p class="text-red">{{ trace.error }}</p>
          </div>
        </div>
      </details>
    </div>
  </div>
</template>

<style scoped>
.agent-timeline {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

/* Horizontal steps */
.timeline-steps {
  display: flex;
  align-items: center;
  gap: 0;
  padding: 8px 4px;
  overflow-x: auto;
}
.step-node {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  border: 2px solid;
  flex-shrink: 0;
  transition: all 0.2s;
}
.step-node .material-symbols-outlined { font-size: 18px; }
.step-line {
  height: 2px;
  flex: 1;
  min-width: 20px;
}

/* Status colors */
.st-completed { border-color: var(--c-secondary, #00FF9D); color: var(--c-secondary, #00FF9D); background: rgba(0, 255, 157, 0.08); }
.step-line.st-completed { background: var(--c-secondary, #00FF9D); }
.st-running { border-color: var(--c-primary, #00F2FF); color: var(--c-primary, #00F2FF); background: rgba(0, 242, 255, 0.08); animation: pulse 1.5s infinite; }
.step-line.st-running { background: var(--c-primary, #00F2FF); }
.st-failed { border-color: var(--c-alert, #FF3E3E); color: var(--c-alert, #FF3E3E); background: rgba(255, 62, 62, 0.08); }
.step-line.st-failed { background: var(--c-alert, #FF3E3E); }
.st-skipped { border-color: rgba(148, 163, 184, 0.3); color: var(--c-text-muted, #94A3B8); background: transparent; }
.step-line.st-skipped { background: rgba(148, 163, 184, 0.2); }
.st-pending { border-color: rgba(148, 163, 184, 0.2); color: rgba(148, 163, 184, 0.4); background: transparent; }
.step-line.st-pending { background: rgba(148, 163, 184, 0.1); }
.step-node.current { box-shadow: 0 0 12px rgba(0, 242, 255, 0.3); }

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.6; }
}

/* Detail list */
.timeline-details {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.trace-detail {
  border: 1px solid rgba(0, 242, 255, 0.06);
  border-radius: 4px;
  overflow: hidden;
  transition: border-color 0.2s;
}
.trace-detail[open] { border-color: rgba(0, 242, 255, 0.15); }
.trace-detail.st-failed { border-color: rgba(255, 62, 62, 0.2); }

.trace-summary {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  cursor: pointer;
  font-size: 0.84rem;
  user-select: none;
}
.trace-summary:hover { background: rgba(0, 242, 255, 0.03); }
.stage-icon { font-size: 18px; }
.stage-name { font-weight: 600; }
.agent-role { font-size: 0.75rem; }
.trace-meta {
  display: flex;
  gap: 6px;
  margin-left: auto;
  align-items: center;
}
.meta-chip {
  font-size: 0.68rem;
  padding: 1px 6px;
  border-radius: 2px;
  background: rgba(0, 242, 255, 0.06);
  color: var(--c-text-muted, #94A3B8);
}
.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}
.status-dot.st-completed { background: var(--c-secondary, #00FF9D); }
.status-dot.st-running { background: var(--c-primary, #00F2FF); }
.status-dot.st-failed { background: var(--c-alert, #FF3E3E); }
.status-dot.st-skipped { background: var(--c-text-muted, #94A3B8); }
.status-dot.st-pending { background: rgba(148, 163, 184, 0.3); }

/* Body */
.trace-body {
  padding: 0 14px 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.trace-section h5 {
  font-size: 0.75rem;
  text-transform: uppercase;
  color: var(--c-text-muted, #94A3B8);
  margin: 0 0 4px;
  display: flex;
  align-items: center;
  gap: 4px;
}
.trace-section p {
  font-size: 0.82rem;
  margin: 0;
  line-height: 1.5;
  color: var(--c-text-main, #fff);
}
.trace-error { background: rgba(255, 62, 62, 0.04); padding: 8px; border-radius: 4px; }

/* Tool calls */
.tool-call-item {
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 4px 8px;
  border-left: 2px solid rgba(0, 242, 255, 0.15);
  font-size: 0.78rem;
}
.tool-call-item.tool-academic { border-left-color: var(--c-secondary, #00FF9D); }
.tool-name { font-weight: 600; color: var(--c-primary, #00F2FF); white-space: nowrap; }
.tool-academic .tool-name { color: var(--c-secondary, #00FF9D); }
.tool-result { font-size: 0.74rem; }
</style>
