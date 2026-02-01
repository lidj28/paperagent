<script setup lang="ts">
/**
 * JSON Tree Viewer Component
 * Collapsible tree visualization for JSON data
 */
import { computed, defineComponent, h, ref, type PropType, type VNode } from 'vue'

const props = defineProps<{
  data: unknown
  /** Initial expand depth (default: 2) */
  expandDepth?: number
  /** Root label */
  label?: string
}>()

const MAX_DEPTH = props.expandDepth ?? 2

type JsonNodeType = 'object' | 'array' | 'string' | 'number' | 'boolean' | 'null'

interface JsonNode {
  key: string
  value: unknown
  type: JsonNodeType
  children?: JsonNode[]
  size?: number // array length or object key count
}

function getType(val: unknown): JsonNodeType {
  if (val === null || val === undefined) return 'null'
  if (Array.isArray(val)) return 'array'
  return typeof val as JsonNodeType
}

function buildTree(key: string, val: unknown): JsonNode {
  const type = getType(val)
  const node: JsonNode = { key, value: val, type }

  if (type === 'object' && val !== null) {
    const entries = Object.entries(val as Record<string, unknown>)
    node.children = entries.map(([k, v]) => buildTree(k, v))
    node.size = entries.length
  } else if (type === 'array') {
    const arr = val as unknown[]
    node.children = arr.map((v, i) => buildTree(String(i), v))
    node.size = arr.length
  }

  return node
}

const tree = computed(() => buildTree(props.label || 'root', props.data))

// Recursive tree node as a render-function component
const JsonTreeNode = defineComponent({
  name: 'JsonTreeNode',
  props: {
    node: { type: Object as PropType<JsonNode>, required: true },
    depth: { type: Number, default: 0 },
    maxDepth: { type: Number, default: 2 },
    isRoot: { type: Boolean, default: false },
  },
  setup(nodeProps) {
    const expanded = ref(nodeProps.depth < nodeProps.maxDepth)

    function toggle() {
      expanded.value = !expanded.value
    }

    function renderValue(node: JsonNode): VNode | null {
      switch (node.type) {
        case 'string':
          return h('span', { class: 'jt-string' }, `"${String(node.value)}"`)
        case 'number':
          return h('span', { class: 'jt-number' }, String(node.value))
        case 'boolean':
          return h('span', { class: 'jt-boolean' }, String(node.value))
        case 'null':
          return h('span', { class: 'jt-null' }, 'null')
        default:
          return null
      }
    }

    return (): VNode => {
      const node = nodeProps.node
      const hasChildren = node.children && node.children.length > 0
      const isLeaf = !hasChildren

      // Key display
      const keyEl = !nodeProps.isRoot
        ? h('span', { class: 'jt-key' }, node.key + ': ')
        : null

      if (isLeaf) {
        return h('div', { class: 'jt-row', style: { paddingLeft: `${nodeProps.depth * 16}px` } }, [
          keyEl,
          renderValue(node),
        ])
      }

      // Collapsible node
      const bracket = node.type === 'array' ? ['[', ']'] : ['{', '}']
      const sizeLabel = node.size !== undefined ? `${node.size} ${node.type === 'array' ? 'items' : 'keys'}` : ''

      const toggleIcon = h('span', {
        class: ['jt-toggle', expanded.value ? 'expanded' : 'collapsed'],
        onClick: toggle,
      }, expanded.value ? '▼' : '▶')

      const header = h('div', {
        class: 'jt-row jt-collapsible',
        style: { paddingLeft: `${nodeProps.depth * 16}px` },
        onClick: toggle,
      }, [
        toggleIcon,
        keyEl,
        h('span', { class: 'jt-bracket' }, bracket[0]),
        !expanded.value ? h('span', { class: 'jt-preview' }, ` ${sizeLabel} `) : null,
        !expanded.value ? h('span', { class: 'jt-bracket' }, bracket[1]) : null,
      ])

      if (!expanded.value) {
        return header
      }

      const children: VNode[] = node.children!.map((child: JsonNode) =>
        h(JsonTreeNode, {
          node: child,
          depth: nodeProps.depth + 1,
          maxDepth: nodeProps.maxDepth,
          isRoot: false,
        })
      )

      const closeBracket = h('div', {
        class: 'jt-row',
        style: { paddingLeft: `${nodeProps.depth * 16}px` },
      }, h('span', { class: 'jt-bracket' }, bracket[1]))

      return h('div', { class: 'jt-node' }, [header, ...children, closeBracket])
    }
  },
})
</script>

<template>
  <div class="json-tree">
    <JsonTreeNode :node="tree" :depth="0" :max-depth="MAX_DEPTH" :is-root="true" />
  </div>
</template>

<style scoped>
.json-tree {
  font-family: 'Fira Code', 'JetBrains Mono', Consolas, monospace;
  font-size: 0.8rem;
  line-height: 1.6;
  overflow-x: auto;
}

.json-tree :deep(.jt-row) {
  white-space: nowrap;
  min-height: 1.6em;
}

.json-tree :deep(.jt-collapsible) {
  cursor: pointer;
}

.json-tree :deep(.jt-collapsible:hover) {
  background: var(--c-primary-dim);
  border-radius: 3px;
}

.json-tree :deep(.jt-toggle) {
  display: inline-block;
  width: 16px;
  font-size: 0.6rem;
  color: var(--c-text-muted);
  user-select: none;
}

.json-tree :deep(.jt-key) {
  color: var(--c-primary);
}

.json-tree :deep(.jt-string) {
  color: #98c379;
}

.json-tree :deep(.jt-number) {
  color: #d19a66;
}

.json-tree :deep(.jt-boolean) {
  color: #56b6c2;
}

.json-tree :deep(.jt-null) {
  color: var(--c-text-muted);
  font-style: italic;
}

.json-tree :deep(.jt-bracket) {
  color: var(--c-text-muted);
  font-weight: 600;
}

.json-tree :deep(.jt-preview) {
  color: var(--c-text-muted);
  font-style: italic;
  font-size: 0.75rem;
}

/* Light theme adjustments */
[data-theme="light"] .json-tree :deep(.jt-string) {
  color: #50a14f;
}

[data-theme="light"] .json-tree :deep(.jt-number) {
  color: #986801;
}

[data-theme="light"] .json-tree :deep(.jt-boolean) {
  color: #0184bc;
}
</style>
