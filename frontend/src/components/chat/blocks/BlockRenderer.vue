<script setup lang="ts">
/**
 * Message Block Renderer
 * Dispatches to specific block components based on type
 * Wrapped with ErrorBoundary for resilience
 */
import { computed } from 'vue'
import type { MessageBlock } from '@/types/message'
import { MessageBlockType } from '@/types/message'
import ErrorBoundary from '@/components/common/ErrorBoundary.vue'
import TextBlockVue from './TextBlock.vue'
import CodeBlockVue from './CodeBlock.vue'
import ThinkingBlockVue from './ThinkingBlock.vue'
import ToolCallBlockVue from './ToolCallBlock.vue'
import ToolResultBlockVue from './ToolResultBlock.vue'
import ErrorBlockVue from './ErrorBlock.vue'
import CitationBlockVue from './CitationBlock.vue'
import WebSearchBlockVue from './WebSearchBlock.vue'
import ImageBlockVue from './ImageBlock.vue'
import FileBlockVue from './FileBlock.vue'
import ArtifactBlockVue from './ArtifactBlock.vue'
import FileDownloadBlockVue from './FileDownloadBlock.vue'
import CodeOutputBlockVue from './CodeOutputBlock.vue'

const props = defineProps<{
  block: MessageBlock
  isStreaming?: boolean
}>()

function handleBlockError(error: Error, info: string) {
  console.error(`[BlockRenderer] Error in ${props.block.type} block:`, error, info)
}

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
      return FileBlockVue
    case MessageBlockType.ARTIFACT:
      return ArtifactBlockVue
    case MessageBlockType.FILE_DOWNLOAD:
      return FileDownloadBlockVue
    case MessageBlockType.CODE_OUTPUT:
      return CodeOutputBlockVue
    default:
      return TextBlockVue
  }
})
</script>

<template>
  <ErrorBoundary
    :fallback-message="`${block.type} 块渲染失败`"
    @error="handleBlockError"
  >
    <component
      :is="blockComponent"
      :block="(block as any)"
      :is-streaming="isStreaming"
    />
  </ErrorBoundary>
</template>
