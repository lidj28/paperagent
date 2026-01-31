<script setup lang="ts">
/**
 * Message Block Renderer
 * Dispatches to specific block components based on type
 */
import { computed } from 'vue'
import type { MessageBlock } from '@/types/message'
import { MessageBlockType } from '@/types/message'
import TextBlockVue from './TextBlock.vue'
import CodeBlockVue from './CodeBlock.vue'
import ThinkingBlockVue from './ThinkingBlock.vue'
import ToolCallBlockVue from './ToolCallBlock.vue'
import ToolResultBlockVue from './ToolResultBlock.vue'
import ErrorBlockVue from './ErrorBlock.vue'
import CitationBlockVue from './CitationBlock.vue'
import WebSearchBlockVue from './WebSearchBlock.vue'
import ImageBlockVue from './ImageBlock.vue'

const props = defineProps<{
  block: MessageBlock
  isStreaming?: boolean
}>()

const blockComponent = computed(() => {
  switch (props.block.type) {
    case MessageBlockType.TEXT:
      return TextBlockVue
    case MessageBlockType.CODE:
      return CodeBlockVue
    case MessageBlockType.THINKING:
      return ThinkingBlockVue
    case MessageBlockType.TOOL_CALL:
      return ToolCallBlockVue
    case MessageBlockType.TOOL_RESULT:
      return ToolResultBlockVue
    case MessageBlockType.ERROR:
      return ErrorBlockVue
    case MessageBlockType.CITATION:
      return CitationBlockVue
    case MessageBlockType.WEB_SEARCH:
      return WebSearchBlockVue
    case MessageBlockType.IMAGE:
      return ImageBlockVue
    case MessageBlockType.FILE:
      // FileBlock falls back to TextBlock for now
      return TextBlockVue
    default:
      return TextBlockVue
  }
})
</script>

<template>
  <component
    :is="blockComponent"
    :block="(block as any)"
    :is-streaming="isStreaming"
  />
</template>
