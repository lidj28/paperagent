<script setup lang="ts">
/**
 * 渲染功能测试页面
 * 访问 /test-rendering 查看
 */
import TerminalBlock from '@/components/chat/blocks/TerminalBlock.vue'
import JsonTreeViewer from '@/components/chat/blocks/JsonTreeViewer.vue'
import MarkdownRenderer from '@/components/chat/MarkdownRenderer.vue'

// ANSI 终端测试内容
const ansiContent = `\x1b[32m✓ All tests passed\x1b[0m
\x1b[31m✗ 2 tests failed\x1b[0m
\x1b[33m⚠ Warning: deprecated API\x1b[0m
\x1b[1m\x1b[34mBold blue text\x1b[0m
\x1b[90mGray muted text\x1b[0m
\x1b[41m\x1b[37m ERROR \x1b[0m Something went wrong`

// JSON 树测试数据
const jsonData = {
  name: "PaperAgent",
  version: "1.0.0",
  features: ["PDF Chat", "Knowledge Base", "MCP Tools"],
  config: {
    theme: "dark",
    language: "zh-CN",
    enabled: true,
    maxTokens: 4096
  },
  stats: {
    papers: 128,
    chats: 45,
    nullValue: null
  }
}

// JSON 代码块测试 (新功能)
const jsonCodeBlockMarkdown = `## JSON 代码块自动树视图

\`\`\`json
{
  "name": "PaperAgent",
  "version": "1.0.0",
  "features": ["PDF Chat", "Knowledge Base", "MCP Tools"],
  "config": {
    "theme": "dark",
    "language": "zh-CN",
    "enabled": true
  }
}
\`\`\`
`

// Terminal 代码块测试 (新功能)
const terminalCodeBlockMarkdown = `## Terminal 代码块 ANSI 颜色

\`\`\`terminal
\x1b[32m✓ npm install completed\x1b[0m
\x1b[34mℹ Building project...\x1b[0m
\x1b[33m⚠ Warning: deprecated dependency\x1b[0m
\x1b[31m✗ Build failed: 2 errors\x1b[0m
\x1b[90m  at src/index.ts:42:15\x1b[0m
\x1b[41m\x1b[37m ERROR \x1b[0m Module not found
\`\`\`
`

// PlantUML 测试
const plantUmlMarkdown = `## PlantUML 时序图测试

\`\`\`plantuml
@startuml
participant User
participant Frontend
participant Backend
participant LLM

User -> Frontend: 发送消息
Frontend -> Backend: POST /api/chat
Backend -> LLM: 调用 API
LLM --> Backend: 流式响应
Backend --> Frontend: SSE 事件
Frontend --> User: 渲染消息
@enduml
\`\`\`

## PlantUML 类图测试

\`\`\`plantuml
@startuml
class Message {
  +id: string
  +content: string
  +role: string
  +blocks: MessageBlock[]
}

class MessageBlock {
  +id: string
  +type: BlockType
  +status: string
}

Message "1" *-- "many" MessageBlock
@enduml
\`\`\`
`

// Mermaid 测试
const mermaidMarkdown = `## Mermaid 流程图测试

\`\`\`mermaid
flowchart LR
    A[用户输入] --> B{是否有效}
    B -->|是| C[发送请求]
    B -->|否| D[显示错误]
    C --> E[渲染响应]
\`\`\`
`

// 数学公式测试
const mathMarkdown = `## 数学公式测试

行内公式: $E = mc^2$ 和 $\\alpha + \\beta = \\gamma$

块级公式:

$$
\\int_{-\\infty}^{\\infty} e^{-x^2} dx = \\sqrt{\\pi}
$$

$$
\\sum_{n=1}^{\\infty} \\frac{1}{n^2} = \\frac{\\pi^2}{6}
$$
`
</script>

<template>
  <div class="test-page">
    <h1>渲染功能测试</h1>

    <section>
      <h2>1. 终端 ANSI 颜色</h2>
      <TerminalBlock :content="ansiContent" title="Build Output" />
    </section>

    <section>
      <h2>2. JSON 树视图 (组件)</h2>
      <div class="json-container">
        <JsonTreeViewer :data="jsonData" :expand-depth="2" />
      </div>
    </section>

    <section>
      <h2>3. JSON 代码块 (MarkdownRenderer)</h2>
      <MarkdownRenderer :content="jsonCodeBlockMarkdown" />
    </section>

    <section>
      <h2>4. Terminal 代码块 (MarkdownRenderer)</h2>
      <MarkdownRenderer :content="terminalCodeBlockMarkdown" />
    </section>

    <section>
      <h2>5. PlantUML 图表</h2>
      <MarkdownRenderer :content="plantUmlMarkdown" />
    </section>

    <section>
      <h2>6. Mermaid 图表</h2>
      <MarkdownRenderer :content="mermaidMarkdown" />
    </section>

    <section>
      <h2>7. 数学公式 (KaTeX)</h2>
      <MarkdownRenderer :content="mathMarkdown" />
    </section>
  </div>
</template>

<style scoped>
.test-page {
  max-width: 900px;
  margin: 0 auto;
  padding: 24px;
}

h1 {
  color: var(--c-primary);
  margin-bottom: 24px;
}

section {
  margin-bottom: 32px;
  padding: 20px;
  background: var(--bg-card);
  border: 1px solid var(--c-border);
  border-radius: 12px;
}

h2 {
  font-size: 1.1rem;
  margin-bottom: 16px;
  color: var(--c-text-main);
}

.json-container {
  background: var(--bg-main);
  padding: 16px;
  border-radius: 8px;
  border: 1px solid var(--c-border);
}
</style>
