# PaperAgent 客户端优化计划
## 对标 Cherry-Studio 功能实现 (详细版)

> **更新日期**: 2026-01-30
> **基于**: Cherry-Studio 源码深度分析

---

## 一、现状对比分析

### PaperAgent 当前状态
| 功能 | 状态 | 现有实现 | Cherry-Studio 对应 |
|------|------|----------|-------------------|
| Provider 管理 | ✅ 基础 | 12 个提供商，Pinia store | 60+ 提供商，双端点支持 |
| 请求处理 | ✅ 基础 | SSE 流式，useSSEChat | 中间件管道，插件系统 |
| 响应渲染 | 🟡 部分 | marked + highlight.js | react-markdown + 平滑流式 |
| MCP 管理 | 🟡 基础 | MCPService 类 | 客户端池化 + 缓存 + OAuth |
| Tool 调用 | 🟡 存储 | stores/tools.ts | 执行引擎 + XML 解析 + 审批 |
| Skill 管理 | 🟡 基础 | stores/skills.ts | 三层插件系统 |
| 联网搜索 | 🟡 基础 | websearch.ts (4 提供商) | 9 提供商 + 意图分析 + RAG |
| 知识库 | 🟡 存储 | stores/knowledge.ts | LibSQL + 15+ 文档类型 + 重排序 |

### Cherry-Studio 核心架构特点
- **状态管理**: Redux + Entity Adapter + IndexedDB 持久化
- **消息系统**: Block-based architecture (8+ 块类型)
- **流式渲染**: requestAnimationFrame + Intl.Segmenter (每帧 1/5 队列)
- **MCP**: 4 种传输 + 客户端池化 + 5-60 分钟 TTL 缓存
- **Tool**: 原生 + Prompt 双模式 + TagExtractor + 递归调用
- **Provider**: 60+ 提供商 + 双端点 + OAuth + 中间件
- **知识库**: LibSQL + VoyageAI/Ollama 嵌入 + 4 种重排序
- **Skill**: agent/command/skill 三层 + 文件系统存储

---

## 二、依赖关系与优先级

```
[P0] 提供商管理增强 ────┬──→ [P0] 请求发送与处理 ──→ [P0] 响应渲染重构
                        │
                        └──→ [P1] 工具调用系统 ──→ [P1] MCP 管理完善
                                     │
                                     └──→ [P1] 联网搜索

[P2] Skill 管理 (独立)
[P2] 知识库管理 (独立)
```

---

## 三、功能模块详细计划

---

### 模块 1: 提供商管理增强 [P0]

**目标**: 从 12 个提供商扩展到 30+，支持双端点、高级 API 选项

#### 1.1 Cherry-Studio 关键特性 (源码参考)

| 特性 | Cherry-Studio 实现 | 对应文件 |
|------|-------------------|---------|
| 60+ 提供商 | `SYSTEM_PROVIDERS_CONFIG` (1,463 行) | `src/renderer/src/config/providers.ts` |
| 双端点 | `apiHost` + `anthropicApiHost` | `src/renderer/src/types/index.ts` |
| OAuth | `McpOAuthClientProvider` | `src/main/services/MCPService.ts` |
| API 选项 | `ProviderApiOptions` | `src/renderer/src/types/provider.ts` |
| Logo 图标 | `PROVIDER_LOGO_MAP` | `src/renderer/src/assets/images/providers/` |
| 提供商特定设置 | `AnthropicSettings`, `VertexAISettings` 等 | `src/renderer/src/pages/settings/ProviderSettings/` |
| Anthropic 兼容 | 16 个提供商支持 Anthropic 端点 | `src/renderer/src/utils/provider.ts` |

#### 1.2 类型系统增强

现有 `frontend/src/types/provider.ts` 需要扩展:

```typescript
// 新增字段到 Provider interface
interface Provider {
  // 现有字段...
  anthropicApiHost?: string          // 双端点: Anthropic 兼容
  apiVersion?: string                // Azure OpenAI
  serviceTier?: 'auto' | 'default' | 'flex' | 'priority'
  authType?: 'apiKey' | 'oauth'
  extra_headers?: Record<string, string>  // 自定义 HTTP 头
  apiOptions?: ProviderApiOptions
  rateLimit?: number
  notes?: string
}

// 新增 API 选项
interface ProviderApiOptions {
  isNotSupportArrayContent?: boolean
  isNotSupportStreamOptions?: boolean
  isSupportDeveloperRole?: boolean
  isSupportServiceTier?: boolean
  isNotSupportEnableThinking?: boolean
}
```

#### 1.3 新增提供商

在 `frontend/src/config/providers.ts` 添加:

**国际 (新增)**:
- OpenRouter (`https://openrouter.ai/api/v1`)
- Together AI (`https://api.together.xyz/v1`)
- Fireworks (`https://api.fireworks.ai/inference/v1`)
- Perplexity (`https://api.perplexity.ai`)
- Cohere (`https://api.cohere.ai/v1`)
- xAI (`https://api.x.ai/v1`)

**国内 (新增)**:
- 百川 (`https://api.baichuan-ai.com/v1`)
- 通义千问 (`https://dashscope.aliyuncs.com/compatible-mode/v1`)
- 火山引擎 (`https://open.volcengineapi.com/api/v3`)
- MiniMax (`https://api.minimax.chat/v1`)
- 阶跃星辰 (`https://api.stepfun.com/v1`)

#### 1.4 Store 增强 (`frontend/src/stores/providers.ts`)

- [ ] 支持 Anthropic 双端点切换
- [ ] 添加 provider Logo 显示
- [ ] 添加 provider 分组视图 (拖拽排序)
- [ ] 添加高级 API 选项编辑
- [ ] 添加自定义 Headers 编辑
- [ ] 健康检查增强 (延迟显示)

#### 1.5 UI 组件

| 组件 | 功能 | 参考 Cherry-Studio |
|------|------|-------------------|
| `ProviderList.vue` | 分组列表 + 搜索 + 拖拽 | `ProviderList.tsx` |
| `ProviderEditModal.vue` | 增强编辑弹窗 | `ProviderSetting.tsx` |
| `ApiOptionsPanel.vue` | API 选项配置 | `ApiOptionsSettings.tsx` |
| `CustomHeaderPopup.vue` | Headers 编辑 | `CustomHeaderPopup.tsx` |
| `ManageModelsList.vue` | 模型管理列表 | `ManageModelsList.tsx` |

---

### 模块 2: 请求发送与处理 [P0]

**目标**: 实现中间件管道、插件系统、多适配器

#### 2.1 Cherry-Studio 关键特性

| 特性 | 实现方式 | 对应文件 |
|------|---------|---------|
| 中间件管道 | Request → Transform → Error → Stream → Response | `src/renderer/src/aiCore/legacy/middleware/` |
| 插件系统 | First/Sequential/Parallel hooks | `packages/aiCore/src/core/plugins/` |
| 适配器 | OpenAI/Anthropic/Gemini/Bedrock | `packages/aiCore/src/core/providers/` |
| 流转换 | AsyncIterator ↔ ReadableStream | `src/renderer/src/utils/stream.ts` |
| 用量统计 | prompt/completion/reasoning tokens | `StreamEventManager.ts` |
| SSE 格式 | `text/event-stream` + `[DONE]` | `src/main/apiServer/routes/chat.ts` |

#### 2.2 适配器重构

现有 `frontend/src/services/ai/adapters/` 需要:

```typescript
// frontend/src/services/ai/adapters/base.ts
export interface RequestAdapter {
  /** 构建 HTTP 请求 */
  buildRequest(params: ChatParams): Promise<{ url: string; init: RequestInit }>
  /** 解析 SSE 流为统一 Chunk */
  parseStream(response: Response): AsyncIterable<ChatChunk>
  /** 映射错误 */
  mapError(error: Error, status?: number): ChatError
  /** 将 MCP/内置工具转为 provider 格式 */
  formatTools(tools: Tool[]): any[]
  /** 将工具调用结果格式化 */
  formatToolResult(result: ToolResult): any
}

// Chunk 统一类型
interface ChatChunk {
  type: 'text' | 'tool_call' | 'tool_call_delta' | 'thinking' | 'usage' | 'done' | 'error'
  content?: string
  toolCall?: { id: string; name: string; arguments: string }
  usage?: TokenUsage
  error?: string
}
```

适配器实现列表:
- `openai.ts` - OpenAI Chat Completions API
- `anthropic.ts` - Anthropic Messages API
- `gemini.ts` - Google Generative AI (新增)
- `ollama.ts` - Ollama API (新增, 本地特殊处理)

#### 2.3 中间件系统

```typescript
// frontend/src/services/ai/middleware/index.ts
export interface Middleware {
  name: string
  priority?: number  // pre=0, normal=50, post=100

  // 请求拦截
  transformRequest?(params: ChatParams, ctx: RequestContext): Promise<ChatParams>
  // 响应拦截
  transformResponse?(stream: AsyncIterable<ChatChunk>, ctx: RequestContext): AsyncIterable<ChatChunk>
  // 错误处理
  handleError?(error: Error, ctx: RequestContext): Promise<Error | null>
  // 生命周期
  onStart?(ctx: RequestContext): Promise<void>
  onEnd?(ctx: RequestContext): Promise<void>
}

// 内置中间件:
// 1. LoggingMiddleware - 请求/响应日志
// 2. ToolInjectionMiddleware - 注入 tool_choice
// 3. WebSearchMiddleware - 搜索结果注入
// 4. KnowledgeMiddleware - RAG 上下文
// 5. ErrorHandlerMiddleware - 错误映射
```

#### 2.4 执行器重构

```typescript
// frontend/src/services/ai/executor.ts
export class AiExecutor {
  private middlewares: Middleware[] = []
  private adapters: Map<string, RequestAdapter> = new Map()

  use(middleware: Middleware): this
  registerAdapter(type: string, adapter: RequestAdapter): this

  async execute(params: ChatParams): Promise<{
    stream: AsyncIterable<ChatChunk>
    abort: () => void
    usage: Promise<TokenUsage>
  }>

  // 递归工具调用支持
  private async handleToolCalls(
    toolCalls: ToolCall[],
    params: ChatParams,
    ctx: RequestContext,
    depth: number
  ): Promise<AsyncIterable<ChatChunk>>
}
```

#### 2.5 流处理增强 (useSSEChat → useAiChat)

```typescript
// frontend/src/composables/useAiChat.ts
export function useAiChat(options: AiChatOptions) {
  const executor = inject<AiExecutor>('aiExecutor')

  async function sendMessage(content: string, attachments?: Attachment[]) {
    // 1. 构建消息
    // 2. 获取 skill 的 system prompt
    // 3. 注入知识库/搜索/工具
    // 4. 通过 executor 执行
    // 5. 处理 chunk 流 → 更新 blocks
    // 6. 处理工具调用 → 递归
    // 7. 统计 usage
  }
}
```

#### 2.6 错误映射

```typescript
// Cherry-Studio 的错误映射:
// 401/403 → 认证错误 (API Key 无效)
// 429 → 限流/余额不足
// 500-504 → 服务端错误
// Timeout → 连接超时
// 智谱特殊: 1304 → 配额用完, 1113+429 → 余额不足
```

---

### 模块 3: 响应渲染重构 [P0]

**目标**: Block-based 消息系统 + 平滑流式 + 丰富渲染

#### 3.1 Cherry-Studio 关键特性

| 特性 | 实现 | 对应文件 |
|------|------|---------|
| 8+ Block 类型 | MainText, Thinking, Tool, Citation, Image, Video, Error, Compact | `Blocks/index.tsx` |
| 平滑流式 | RAF + Intl.Segmenter + 1/5 队列 | `hooks/useSmoothStream.ts` |
| Markdown | react-markdown + remark-gfm + rehype | `Markdown/Markdown.tsx` |
| 数学 | KaTeX + MathJax 双引擎 | rehype-katex/rehype-mathjax |
| 代码 | Shiki 高亮 + CodeMirror 编辑 | `components/CodeBlockView/` |
| Mermaid | 图表渲染 | `CodeBlockView/view.tsx` |
| SVG | 自适应缩放 + viewBox | `plugins/rehypeScalableSvg.ts` |
| 引用 | 工具提示 + favicon | `CitationTooltip.tsx` |
| 思考块 | 折叠 + 计时器 + 动画 | `ThinkingBlock.tsx` |
| 工具块 | 分组 + 审批 + 进度 | `ToolBlockGroup.tsx` |

#### 3.2 平滑流式实现

```typescript
// frontend/src/composables/useSmoothStream.ts
export function useSmoothStream(options: { minDelay?: number } = {}) {
  const displayText = ref('')
  const queue: string[] = []
  const minDelay = options.minDelay ?? 10
  let lastRenderTime = 0
  let rafId: number | null = null

  // 使用 Intl.Segmenter 进行字符感知分割 (支持中日韩文)
  const segmenter = typeof Intl !== 'undefined' && Intl.Segmenter
    ? new Intl.Segmenter('zh-Hans', { granularity: 'grapheme' })
    : null

  function addChunk(text: string) {
    if (segmenter) {
      for (const seg of segmenter.segment(text)) {
        queue.push(seg.segment)
      }
    } else {
      queue.push(text)
    }
    if (!rafId) rafId = requestAnimationFrame(renderLoop)
  }

  function renderLoop(timestamp: number) {
    if (queue.length === 0) {
      rafId = null
      return
    }
    if (timestamp - lastRenderTime >= minDelay) {
      const count = Math.max(1, Math.ceil(queue.length / 5))
      displayText.value += queue.splice(0, count).join('')
      lastRenderTime = timestamp
    }
    rafId = requestAnimationFrame(renderLoop)
  }

  function flush() {
    displayText.value += queue.splice(0).join('')
    if (rafId) { cancelAnimationFrame(rafId); rafId = null }
  }

  function reset(initialText = '') {
    queue.length = 0
    displayText.value = initialText
    if (rafId) { cancelAnimationFrame(rafId); rafId = null }
  }

  return { displayText, addChunk, flush, reset }
}
```

#### 3.3 Block 类型系统

已有 `frontend/src/types/message.ts`, 需确保对齐:

```typescript
export enum MessageBlockType {
  TEXT = 'text',
  THINKING = 'thinking',
  TOOL_CALL = 'tool_call',
  TOOL_RESULT = 'tool_result',
  CITATION = 'citation',
  IMAGE = 'image',
  ERROR = 'error',
  CODE = 'code',         // 独立代码块 (非 markdown 内嵌)
}

export interface MessageBlock {
  id: string
  type: MessageBlockType
  content: string
  status: 'streaming' | 'complete' | 'error'
  metadata?: {
    // Thinking
    duration?: number          // 思考耗时 (秒)
    // Tool
    toolName?: string
    toolArgs?: Record<string, unknown>
    toolResult?: unknown
    // Citation
    references?: CitationReference[]
    // Image
    imageUrl?: string
    // Error
    errorCode?: number
    errorType?: string
  }
}
```

#### 3.4 Markdown 渲染增强

现有 `MarkdownRenderer.vue` 需要:

- [ ] LaTeX `\[\]` → `$$` 和 `\(\)` → `$` 自动转换
- [ ] Mermaid 图表渲染 (`mermaid` 库)
- [ ] GFM Alert 支持 (`> [!NOTE]`, `> [!WARNING]`)
- [ ] 引用 tooltip (favicon + 标题 + 摘要)
- [ ] 代码块内编辑支持 (CodeMirror)
- [ ] HTML Artifact 预览 (iframe sandbox)
- [ ] 表格复制支持

#### 3.5 Block 渲染组件

已有 `frontend/src/components/chat/blocks/`, 需增强:

| 组件 | 增强内容 |
|------|---------|
| `TextBlock.vue` | 集成 useSmoothStream + markdown |
| `ThinkingBlock.vue` | 折叠动画 + 计时器 + 自动折叠 |
| `ToolCallBlock.vue` | 分组显示 + 审批按钮 + 进度条 |
| `ToolResultBlock.vue` | 可展开/折叠 + 语法高亮 |
| `CitationBlock.vue` | favicon + 引用列表 + 搜索状态 |
| `ErrorBlock.vue` | 错误码映射 + 详情弹窗 |
| `CodeBlock.vue` | Mermaid 渲染 + HTML 预览 |

---

### 模块 4: 工具调用系统 [P1]

**目标**: 完整工具执行链路 + 双模式 + 审批

#### 4.1 Cherry-Studio 关键特性

| 特性 | 实现 | 对应文件 |
|------|------|---------|
| 原生 Function Calling | 支持 gpt-4/claude/gemini 等 | `config/models/tooluse.ts` |
| Prompt-based | XML `<tool_use>` 标签 | `promptToolUsePlugin.ts` |
| TagExtractor | 从流中提取 XML 标签 | `TagExtractor.ts` |
| ToolExecutor | 执行 + 递归 | `ToolExecutor.ts` |
| StreamEventManager | tool-call/result/error 事件 | `StreamEventManager.ts` |
| 审批系统 | pending → invoking → done | `store/toolPermissions.ts` |
| 自动审批 | `disabledAutoApproveTools` | MCP server 配置 |
| 工具格式转换 | OpenAI/Anthropic/Gemini/Bedrock | `utils/mcp-tools.ts` |

#### 4.2 工具执行引擎

```typescript
// frontend/src/services/ai/tools/executor.ts
export class ToolExecutor {
  private mcpService: MCPService
  private webSearchService: WebSearchService
  private permissionStore: ReturnType<typeof useToolsStore>

  /** 执行工具调用列表 */
  async executeTools(
    toolCalls: ToolCall[],
    callbacks: ToolCallbacks
  ): Promise<ToolResult[]> {
    const results: ToolResult[] = []

    for (const call of toolCalls) {
      callbacks.onToolStart?.(call)

      // 检查权限
      if (await this.requiresApproval(call)) {
        const approved = await callbacks.onApprovalRequest?.(call)
        if (!approved) {
          results.push({ id: call.id, status: 'rejected', content: 'User rejected' })
          continue
        }
      }

      try {
        const result = await this.executeSingle(call)
        callbacks.onToolComplete?.(call, result)
        results.push(result)
      } catch (error) {
        callbacks.onToolError?.(call, error)
        results.push({ id: call.id, status: 'error', error: String(error) })
      }
    }

    return results
  }

  private async executeSingle(call: ToolCall): Promise<ToolResult> {
    // 路由: builtin → 内部处理, mcp → MCPService, search → WebSearchService
    if (call.toolName.startsWith('mcp__')) {
      return this.executeMCPTool(call)
    }
    if (call.toolName === 'builtin_web_search') {
      return this.executeWebSearch(call)
    }
    // ... 其他工具
  }
}
```

#### 4.3 XML 工具调用解析 (Prompt-based)

```typescript
// frontend/src/services/ai/tools/parser.ts
export class ToolCallParser {
  /** 从 LLM 响应中提取 XML 格式的工具调用 */
  extractFromXML(text: string): ToolUse[] {
    const regex = /<tool_use>\s*<name>(.*?)<\/name>\s*<arguments>([\s\S]*?)<\/arguments>\s*<\/tool_use>/g
    const results: ToolUse[] = []
    let match
    while ((match = regex.exec(text)) !== null) {
      results.push({
        name: match[1].trim(),
        arguments: JSON.parse(match[2].trim())
      })
    }
    return results
  }

  /** 格式化工具结果为 XML */
  formatResult(name: string, result: unknown): string {
    return `<tool_use_result>\n<name>${name}</name>\n<result>${JSON.stringify(result)}</result>\n</tool_use_result>`
  }

  /** 构建工具系统提示词 */
  buildToolPrompt(tools: Tool[]): string {
    // 参考 Cherry-Studio 的 XML 工具定义格式
  }
}
```

#### 4.4 审批系统

```typescript
// frontend/src/stores/toolPermissions.ts (增强 tools.ts)
interface ToolApprovalRequest {
  requestId: string
  callId: string
  toolName: string
  toolId: string
  input: Record<string, unknown>
  inputPreview: string          // JSON 格式化预览
  requiresPermission: boolean
  autoApprove: boolean
  createdAt: number
  expiresAt: number             // 超时自动拒绝
}

function isToolAutoApproved(tool: Tool, server?: MCPServer): boolean {
  if (tool.type === 'builtin') return true
  if (!server) return false
  if (server.isTrusted) return true
  return !server.disabledAutoApproveTools?.includes(tool.name)
}
```

#### 4.5 UI 组件

| 组件 | 功能 | 参考 |
|------|------|------|
| `ToolBlockGroup.vue` | 工具分组折叠 + 计数 | `ToolBlockGroup.tsx` |
| `ToolHeader.vue` | 图标 + 名称 + 状态 | `ToolHeader.tsx` |
| `ToolApprovalActions.vue` | 允许/拒绝按钮 | `ToolApprovalActions/` |
| `MCPToolResult.vue` | 可展开参数和结果 | `MessageMcpTool.tsx` |

---

### 模块 5: MCP 管理完善 [P1]

**目标**: 客户端池化 + 缓存 + 中止 + 日志

#### 5.1 Cherry-Studio 关键特性

| 特性 | 实现 | 对应文件 |
|------|------|---------|
| 客户端池化 | `Map<string, Client>` | `MCPService.ts` |
| 防重复初始化 | `pendingClients` Map | `MCPService.ts` |
| 工具缓存 | 5 分钟 TTL | `MCPService.ts` |
| 提示词缓存 | 60 分钟 TTL | `MCPService.ts` |
| 资源缓存 | 60 分钟 TTL | `MCPService.ts` |
| 工具中止 | `AbortController` per call | `MCPService.ts` |
| 变更通知 | `ToolListChangedNotification` | `MCPService.ts` |
| 服务器日志 | `ServerLogBuffer(200)` | `MCPService.ts` |
| 内置服务器 | hub, memory, fetch 等 | `store/mcp.ts` |

#### 5.2 服务增强

```typescript
// frontend/src/services/mcp.ts 增强
export class MCPService {
  private clients: Map<string, MCPClient> = new Map()
  private pendingClients: Map<string, Promise<MCPClient>> = new Map()
  private activeToolCalls: Map<string, AbortController> = new Map()

  // 缓存
  private toolCache: Map<string, { data: MCPTool[]; expiresAt: number }> = new Map()
  private promptCache: Map<string, { data: MCPPrompt[]; expiresAt: number }> = new Map()
  private resourceCache: Map<string, { data: MCPResource[]; expiresAt: number }> = new Map()

  private static TOOL_CACHE_TTL = 5 * 60 * 1000
  private static PROMPT_CACHE_TTL = 60 * 60 * 1000
  private static RESOURCE_CACHE_TTL = 60 * 60 * 1000

  /** 获取或创建客户端 (防重复) */
  async getClient(server: MCPServer): Promise<MCPClient> {
    const key = this.serverKey(server)
    if (this.clients.has(key)) return this.clients.get(key)!
    if (this.pendingClients.has(key)) return this.pendingClients.get(key)!

    const promise = this.initClient(server)
    this.pendingClients.set(key, promise)
    try {
      const client = await promise
      this.clients.set(key, client)
      return client
    } finally {
      this.pendingClients.delete(key)
    }
  }

  /** 带缓存的工具列表 */
  async listTools(server: MCPServer): Promise<MCPTool[]> {
    const key = `tools:${this.serverKey(server)}`
    const cached = this.toolCache.get(key)
    if (cached && cached.expiresAt > Date.now()) return cached.data

    const tools = await this.fetchTools(server)
    this.toolCache.set(key, {
      data: tools,
      expiresAt: Date.now() + MCPService.TOOL_CACHE_TTL
    })
    return tools
  }

  /** 中止工具调用 */
  async abortTool(callId: string): Promise<boolean> {
    const controller = this.activeToolCalls.get(callId)
    if (controller) {
      controller.abort()
      this.activeToolCalls.delete(callId)
      return true
    }
    return false
  }

  /** 重启服务器 (清除缓存) */
  async restartServer(server: MCPServer): Promise<void> {
    await this.stopServer(server.id)
    this.clearServerCache(server)
    await this.getClient(server)
  }
}
```

#### 5.3 后端 API (Python)

```python
# src/web/routes/mcp.py
@router.post("/api/mcp/servers")
async def register_server(config: MCPServerConfig):
    """注册 MCP 服务器"""

@router.post("/api/mcp/servers/{server_id}/start")
async def start_server(server_id: str):
    """启动 MCP 服务器 (stdio 类型)"""

@router.post("/api/mcp/servers/{server_id}/tools/{tool_name}/call")
async def call_tool(server_id: str, tool_name: str, args: dict):
    """调用 MCP 工具"""

@router.get("/api/mcp/servers/{server_id}/logs")
async def get_server_logs(server_id: str):
    """获取服务器日志"""
```

#### 5.4 UI 增强

- [ ] `ServerCard.vue`: 状态指示灯 (stopped/starting/running/error)
- [ ] `ServerLogs.vue`: 日志面板 (最近 200 条)
- [ ] `McpToolSelector.vue`: 聊天输入框工具选择器
- [ ] 模式选择: disabled / auto / manual

---

### 模块 6: 联网搜索 [P1]

**目标**: 意图分析 + 多提供商 + RAG 压缩 + 引用

#### 6.1 Cherry-Studio 关键特性

| 特性 | 实现 | 对应文件 |
|------|------|---------|
| 9 种搜索提供商 | API + MCP + 本地 | `config/webSearchProviders.ts` |
| 意图识别 | LLM 分析是否需要搜索 | `searchOrchestrationPlugin.ts` |
| 关键词提取 | LLM 提取搜索词 | `searchOrchestrationPlugin.ts` |
| 并行搜索 | 多个问题同时搜索 | `WebSearchService.ts` |
| RAG 压缩 | 嵌入 → 检索 → 重排序 | `store/websearch.ts` |
| Cutoff 压缩 | 字符/Token 截断 | `utils/websearch.ts` |
| 引用格式 | JSON `[1]`, `[2]` | `WebSearchTool.ts` |
| API Key 轮换 | 逗号分隔 Round-Robin | `BaseWebSearchProvider.ts` |
| 时间注入 | `today is YYYY-MM-DD` | `WebSearchService.ts` |
| 域名排除 | 支持正则 | Settings |

#### 6.2 搜索提供商扩展

现有 `frontend/src/services/websearch.ts` 需要添加:

```typescript
// 新增提供商
- Zhipu (智谱搜索 API: https://open.bigmodel.cn/api/paas/v4/web_search)
- Exa (https://api.exa.ai)
- Bocha (https://api.bochaai.com)
- Local Google (浏览器解析)
- Local Bing (浏览器解析)
- Local Baidu (浏览器解析)
```

#### 6.3 意图分析

```typescript
// frontend/src/services/searchOrchestration.ts
export async function analyzeSearchIntent(
  message: string,
  adapter: RequestAdapter,
  provider: Provider
): Promise<SearchIntentResult> {
  const systemPrompt = `You are a search intent analyzer.
Given the user's message, determine if web search is needed.
If yes, extract 1-3 search questions.
Return JSON: { "needsSearch": boolean, "questions": string[], "links": string[] }
If no search needed, return: { "needsSearch": false, "questions": ["not_needed"] }`

  // 调用 LLM 分析
  const result = await quickLLMCall(systemPrompt, message, adapter, provider)
  return JSON.parse(result)
}
```

#### 6.4 RAG 压缩

```typescript
// frontend/src/services/searchCompression.ts
export async function compressWithRAG(
  results: SearchResult[],
  questions: string[],
  config: { embeddingModel: Model; documentCount?: number; rerankModel?: Model }
): Promise<CompressedSearchResult[]> {
  // 1. 将搜索结果文本转为嵌入
  const embeddings = await embedTexts(
    results.map(r => r.snippet),
    config.embeddingModel
  )

  // 2. 将问题转为嵌入
  const questionEmbeddings = await embedTexts(questions, config.embeddingModel)

  // 3. 相似度检索
  const relevant = cosineSimilaritySearch(questionEmbeddings, embeddings, config.documentCount || 3)

  // 4. 可选重排序
  if (config.rerankModel) {
    return rerank(relevant, questions, config.rerankModel)
  }

  return relevant
}
```

#### 6.5 引用格式

```typescript
// 搜索结果注入格式 (参考 Cherry-Studio WebSearchTool.ts)
const referencePrompt = `
## Reference Information
Below are search results. Cite sources using [1], [2], etc.

${results.map((r, i) => `[${i + 1}] ${r.title}\nURL: ${r.url}\n${r.snippet}`).join('\n\n')}

IMPORTANT: Cite sources in your response using [1], [2], etc.
`
```

---

### 模块 7: Skill 管理 [P2]

**目标**: 三层插件系统 + 分类浏览 + 安装管理

#### 7.1 Cherry-Studio 关键特性

| 特性 | 实现 | 对应文件 |
|------|------|---------|
| 3 种类型 | agent, command, skill | `types/plugin.ts` |
| YAML frontmatter | 元数据解析 | `utils/markdownParser.ts` |
| SHA256 哈希 | 变更检测 | `PluginService.ts` |
| 文件系统存储 | `.claude/` 目录 | `PluginInstaller.ts` |
| 缓存文件 | `plugins.json` | `PluginCacheStore.ts` |
| 安装/卸载 | 事务操作 + 回滚 | `PluginInstaller.ts` |
| UI | 分类浏览 + 搜索 + 详情 | `PluginSettings.tsx` |

#### 7.2 类型增强

现有 `frontend/src/types/skill.ts` 需扩展:

```typescript
export type PluginType = 'agent' | 'command' | 'skill'

export interface Skill {
  // 现有字段...
  pluginType?: PluginType          // 插件类型
  tools?: string[]                 // 关联工具 ID
  allowedTools?: string[]          // 允许的工具
  mcpServers?: string[]            // 关联 MCP 服务器
  knowledgeBases?: string[]        // 关联知识库
  webSearchProviderId?: string     // 默认搜索提供商
  mcpMode?: 'disabled' | 'auto' | 'manual'
  model?: { providerId: string; modelId: string }  // 默认模型
  avatar?: string                  // 头像
}
```

#### 7.3 UI 增强

| 组件 | 功能 |
|------|------|
| `SkillBrowser.vue` | 分类过滤 + 搜索 + 无限滚动 |
| `SkillCard.vue` | 类型徽章 + 描述 + 安装按钮 |
| `SkillDetailModal.vue` | 查看/编辑内容 + 关联配置 |
| `SkillEditor.vue` | 系统提示词编辑 + 工具/知识库关联 |
| `SkillSelector.vue` | 聊天中快速切换 Skill |

---

### 模块 8: 知识库管理 [P2]

**目标**: RAG 完整链路 + 多文档 + 嵌入/重排序

#### 8.1 Cherry-Studio 关键特性

| 特性 | 实现 | 对应文件 |
|------|------|---------|
| 15+ 文档类型 | PDF/Word/Excel/EPUB/HTML... | `embedjs/loader/` |
| LibSQL 向量存储 | SQLite 兼容 | `KnowledgeService.ts` |
| 多嵌入模型 | OpenAI/VoyageAI/Ollama | `EmbeddingsFactory.ts` |
| 4 种重排序 | VoyageAI/Jina/Bailian/TEI | `GeneralReranker.ts` |
| 预处理 | Doc2x/Mistral/Mineru/PaddleOCR | `PreprocessProvider.ts` |
| 工作负载管理 | 80MB + 30 项上限 | `KnowledgeService.ts` |
| 进度追踪 | 实时进度 + 状态 | IPC events |

#### 8.2 后端服务 (Python)

```python
# src/services/knowledge.py
class KnowledgeService:
    def __init__(self):
        self.vector_db = ChromaDB()  # or SQLite with vector extension

    async def create_base(self, config: KnowledgeBaseConfig) -> KnowledgeBase:
        """创建知识库"""

    async def add_document(self, base_id: str, file: UploadFile) -> KnowledgeItem:
        """添加文档 (解析 → 分块 → 嵌入 → 存储)"""

    async def search(self, base_id: str, query: str, top_k: int = 10) -> List[SearchResult]:
        """向量检索"""

    async def rerank(self, results: List[SearchResult], query: str, model: str) -> List[SearchResult]:
        """重排序"""

# src/services/embeddings.py
class EmbeddingService:
    async def embed(self, texts: List[str], provider: str, model: str) -> List[List[float]]:
        """调用嵌入模型"""

# src/services/document_loader.py
class DocumentLoader:
    SUPPORTED = {'.pdf', '.docx', '.xlsx', '.pptx', '.md', '.html', '.txt', '.epub', '.csv'}

    async def load(self, file_path: str) -> List[DocumentChunk]:
        """解析文档为文本块"""
```

#### 8.3 前端增强

现有 `frontend/src/stores/knowledge.ts` 需要:

- [ ] 嵌入模型选择 (从 providers store 获取 embedding 模型)
- [ ] 重排序模型选择
- [ ] 后端 API 集成 (替代纯 localStorage)
- [ ] 实时进度显示

#### 8.4 UI 组件

| 组件 | 功能 |
|------|------|
| `KnowledgePage.vue` | 知识库列表 + 搜索 |
| `KnowledgeContent.vue` | Tab 分类: 文件/笔记/URL/目录 |
| `KnowledgeSettings.vue` | 分块/嵌入/重排序配置 |
| `KnowledgeSearch.vue` | 搜索测试弹窗 |
| `KnowledgeSelector.vue` | 聊天中选择知识库 |

---

## 四、实施路线图

### Phase 1: 核心基础 [P0] (优先)

**顺序**: 提供商 → 请求处理 → 响应渲染

| 步骤 | 内容 | 涉及文件 |
|------|------|---------|
| 1.1 | Provider 类型扩展 + 新提供商 | `types/provider.ts`, `config/providers.ts` |
| 1.2 | 适配器重构 (OpenAI/Anthropic/Gemini) | `services/ai/adapters/` |
| 1.3 | 中间件系统 | `services/ai/middleware/` |
| 1.4 | 执行器 + useAiChat | `services/ai/executor.ts` |
| 1.5 | 平滑流式 useSmoothStream | `composables/useSmoothStream.ts` |
| 1.6 | Block 渲染增强 | `components/chat/blocks/` |
| 1.7 | Markdown 增强 (LaTeX/Mermaid) | `components/chat/MarkdownRenderer.vue` |

### Phase 2: 工具与集成 [P1]

| 步骤 | 内容 | 涉及文件 |
|------|------|---------|
| 2.1 | 工具执行引擎 | `services/ai/tools/executor.ts` |
| 2.2 | XML 工具解析 | `services/ai/tools/parser.ts` |
| 2.3 | 审批系统增强 | `stores/tools.ts` |
| 2.4 | MCP 缓存 + 中止 | `services/mcp.ts` |
| 2.5 | 联网搜索意图分析 | `services/searchOrchestration.ts` |
| 2.6 | 搜索提供商扩展 | `services/websearch.ts` |
| 2.7 | 引用渲染 | `components/chat/blocks/CitationBlock.vue` |

### Phase 3: 扩展功能 [P2]

| 步骤 | 内容 | 涉及文件 |
|------|------|---------|
| 3.1 | Skill 类型扩展 | `types/skill.ts`, `stores/skills.ts` |
| 3.2 | Skill UI 增强 | `components/skills/` |
| 3.3 | 知识库后端 | `src/services/knowledge.py` |
| 3.4 | 嵌入服务 | `src/services/embeddings.py` |
| 3.5 | 知识库前端 | `stores/knowledge.ts`, UI 组件 |

---

## 五、技术决策

| 决策点 | 选择 | 理由 |
|--------|------|------|
| 状态管理 | Pinia | 已有基础，Vue 生态标准 |
| 持久化 | localStorage → IndexedDB (Dexie) | 大数据量时升级 |
| 向量数据库 | ChromaDB | Python 生态，易集成后端 |
| Markdown | marked + 插件 | 已有基础，扩展性好 |
| 数学公式 | KaTeX | 已集成，性能好 |
| 代码高亮 | highlight.js → Shiki (渐进) | 先保持，后升级 |
| 图表 | mermaid | 标准选择 |
| MCP SDK | @modelcontextprotocol/sdk | 官方 SDK |

---

## 六、文件结构规划

```
frontend/src/
├── types/
│   ├── provider.ts       # ✅ 已有，需扩展
│   ├── message.ts        # ✅ 已有
│   ├── tool.ts           # ✅ 已有，需扩展
│   ├── skill.ts          # ✅ 已有，需扩展
│   ├── websearch.ts      # ✅ 已有，需扩展
│   └── knowledge.ts      # ✅ 已有，需扩展
├── services/
│   ├── ai/
│   │   ├── executor.ts           # ✅ 已有，需重构
│   │   ├── middleware/            # 🆕 新建
│   │   │   ├── index.ts
│   │   │   ├── logging.ts
│   │   │   ├── toolInjection.ts
│   │   │   └── errorHandler.ts
│   │   ├── adapters/              # ✅ 已有，需增强
│   │   │   ├── base.ts
│   │   │   ├── openai.ts
│   │   │   ├── anthropic.ts
│   │   │   └── gemini.ts         # 🆕 新建
│   │   └── tools/                 # 🆕 新建
│   │       ├── executor.ts
│   │       └── parser.ts
│   ├── mcp.ts                     # ✅ 已有，需增强
│   ├── websearch.ts               # ✅ 已有，需增强
│   └── searchOrchestration.ts     # 🆕 新建
├── stores/
│   ├── providers.ts      # ✅ 已有
│   ├── messages.ts       # ✅ 已有
│   ├── tools.ts          # ✅ 已有
│   ├── skills.ts         # ✅ 已有
│   └── knowledge.ts      # ✅ 已有
├── composables/
│   ├── useSSEChat.ts     # ✅ 已有 → 重构为 useAiChat
│   └── useSmoothStream.ts # ✅ 已有，需完善
├── components/
│   ├── chat/
│   │   ├── blocks/       # ✅ 已有，需增强
│   │   │   ├── BlockRenderer.vue
│   │   │   ├── TextBlock.vue
│   │   │   ├── ThinkingBlock.vue
│   │   │   ├── ToolCallBlock.vue
│   │   │   ├── ToolResultBlock.vue
│   │   │   ├── CitationBlock.vue
│   │   │   ├── CodeBlock.vue
│   │   │   └── ErrorBlock.vue
│   │   ├── MarkdownRenderer.vue  # ✅ 已有，需增强
│   │   └── tools/                # 🆕 新建
│   │       ├── ToolBlockGroup.vue
│   │       ├── ToolHeader.vue
│   │       └── ToolApproval.vue
│   ├── mcp/              # ✅ 已有
│   ├── skills/           # ✅ 已有，需增强
│   ├── settings/         # ✅ 已有
│   └── knowledge/        # 🆕 新建
└── config/
    └── providers.ts      # ✅ 已有，需扩展
```

---

## 七、验收标准

每个模块完成后需满足：
1. 功能完整可用 (不是架空代码)
2. UI 风格与现有保持一致
3. TypeScript 类型安全
4. 错误处理完善
5. 关键路径有日志
6. 不引入安全漏洞 (XSS, 注入等)
7. 不使用端口 8000, 5173

---

## 八、参考资源

### Cherry-Studio 关键文件索引

| 功能 | 文件路径 |
|------|---------|
| **Provider** | |
| 提供商配置 | `src/renderer/src/config/providers.ts` (1,463 行) |
| 类型定义 | `src/renderer/src/types/provider.ts` |
| AI Core 工厂 | `packages/aiCore/src/core/providers/factory.ts` |
| 提供商适配 | `src/renderer/src/aiCore/provider/providerConfig.ts` |
| **请求处理** | |
| 执行器 | `packages/aiCore/src/core/runtime/executor.ts` |
| 插件系统 | `packages/aiCore/src/core/plugins/` |
| 中间件 | `src/renderer/src/aiCore/legacy/middleware/` |
| 流工具 | `src/renderer/src/utils/stream.ts` |
| **响应渲染** | |
| Markdown | `src/renderer/src/pages/home/Markdown/Markdown.tsx` |
| 平滑流式 | `src/renderer/src/hooks/useSmoothStream.ts` |
| Block 组件 | `src/renderer/src/pages/home/Messages/Blocks/` |
| CodeBlock | `src/renderer/src/components/CodeBlockView/` |
| SVG 插件 | `src/renderer/src/pages/home/Markdown/plugins/rehypeScalableSvg.ts` |
| **MCP** | |
| 核心服务 | `src/main/services/MCPService.ts` |
| Redux Store | `src/renderer/src/store/mcp.ts` |
| 内置服务器 | `src/main/mcpServers/` |
| UI 按钮 | `src/renderer/src/pages/home/Inputbar/tools/components/MCPToolsButton.tsx` |
| **工具调用** | |
| Tool Use 插件 | `packages/aiCore/src/core/plugins/built-in/toolUsePlugin/` |
| 执行器 | `ToolExecutor.ts` |
| 流事件 | `StreamEventManager.ts` |
| 审批 Store | `src/renderer/src/store/toolPermissions.ts` |
| 格式转换 | `src/renderer/src/utils/mcp-tools.ts` |
| **联网搜索** | |
| 编排插件 | `src/renderer/src/aiCore/plugins/searchOrchestrationPlugin.ts` |
| 搜索服务 | `src/renderer/src/services/WebSearchService.ts` |
| 搜索工具 | `src/renderer/src/aiCore/tools/WebSearchTool.ts` |
| 提供商配置 | `src/renderer/src/config/webSearchProviders.ts` |
| **Skill** | |
| 插件服务 | `src/main/services/agents/plugins/PluginService.ts` |
| 安装器 | `src/main/services/agents/plugins/PluginInstaller.ts` |
| Hooks | `src/renderer/src/hooks/usePlugins.ts` |
| UI | `src/renderer/src/pages/settings/AgentSettings/PluginSettings.tsx` |
| **知识库** | |
| 核心服务 | `src/main/services/KnowledgeService.ts` |
| 嵌入工厂 | `src/main/knowledge/embedjs/embeddings/EmbeddingsFactory.ts` |
| 重排序器 | `src/main/knowledge/reranker/GeneralReranker.ts` |
| 前端服务 | `src/renderer/src/services/KnowledgeService.ts` |
| Redux Store | `src/renderer/src/store/knowledge.ts` |
