/**
 * Tool System Type Definitions
 * Aligned with Cherry-Studio architecture
 */

// ==================== Tool Types ====================

export type ToolType = 'builtin' | 'mcp' | 'skill'

export type ToolPermissionStatus = 'auto_approve' | 'ask_every_time' | 'disabled'

/**
 * JSON Schema for tool parameters
 */
export interface JSONSchema {
  type: string
  properties?: Record<string, JSONSchema & { description?: string }>
  required?: string[]
  description?: string
  enum?: string[]
  items?: JSONSchema
  default?: unknown
}

// ==================== Tool Definition ====================

/**
 * A tool that can be invoked by an LLM
 */
export interface Tool {
  /** Unique tool ID */
  id: string
  /** Tool name (used in API calls) */
  name: string
  /** Human-readable description */
  description: string
  /** Tool type */
  type: ToolType
  /** Input parameter schema */
  inputSchema: JSONSchema
  /** Is tool currently enabled */
  enabled: boolean
  /** Permission policy */
  permission: ToolPermissionStatus
  /** MCP server ID (for MCP tools) */
  mcpServerId?: string
  /** Tool icon */
  icon?: string
  /** Tool group/category */
  group?: string
}

// ==================== Tool Execution ====================

export type ToolCallStatus =
  | 'pending'     // Parsed from LLM response
  | 'approval'    // Waiting for user approval
  | 'approved'    // User approved
  | 'rejected'    // User rejected
  | 'running'     // Currently executing
  | 'success'     // Completed successfully
  | 'error'       // Failed

/**
 * A specific tool call from an LLM response
 */
export interface ToolCall {
  /** Tool call ID (from LLM response) */
  id: string
  /** Tool name */
  name: string
  /** Tool type */
  type: ToolType
  /** Call arguments */
  arguments: Record<string, unknown>
  /** Execution status */
  status: ToolCallStatus
  /** Result data */
  result?: unknown
  /** Error message */
  error?: string
  /** Execution duration in ms */
  duration?: number
  /** Timestamp */
  createdAt: number
}

// ==================== Built-in Tools ====================

/**
 * Built-in tool definitions
 */
export const BUILTIN_TOOLS: Omit<Tool, 'id'>[] = [
  {
    name: 'web_search',
    description: '搜索互联网获取最新信息',
    type: 'builtin',
    inputSchema: {
      type: 'object',
      properties: {
        query: { type: 'string', description: '搜索关键词' },
      },
      required: ['query'],
    },
    enabled: false,
    permission: 'auto_approve',
    icon: 'search',
    group: 'search',
  },
  {
    name: 'url_fetch',
    description: '获取指定URL的网页内容',
    type: 'builtin',
    inputSchema: {
      type: 'object',
      properties: {
        url: { type: 'string', description: 'URL to fetch' },
      },
      required: ['url'],
    },
    enabled: false,
    permission: 'ask_every_time',
    icon: 'link',
    group: 'web',
  },
  {
    name: 'code_interpreter',
    description: '执行 Python 代码并返回结果',
    type: 'builtin',
    inputSchema: {
      type: 'object',
      properties: {
        code: { type: 'string', description: 'Python code to execute' },
      },
      required: ['code'],
    },
    enabled: false,
    permission: 'ask_every_time',
    icon: 'code',
    group: 'code',
  },
]

// ==================== MCP Types ====================

export type MCPTransportType = 'stdio' | 'sse' | 'streamable-http'

export type MCPServerStatus = 'stopped' | 'starting' | 'running' | 'error'

/**
 * MCP Server configuration
 */
export interface MCPServer {
  id: string
  name: string
  description?: string
  transport: MCPTransportType
  /** For stdio transport */
  command?: string
  args?: string[]
  env?: Record<string, string>
  /** For SSE/HTTP transport */
  url?: string
  /** Is server enabled */
  enabled: boolean
  /** Current runtime status */
  status: MCPServerStatus
  /** Tools provided by this server */
  tools: MCPTool[]
  /** Resources provided by this server */
  resources: MCPResource[]
  /** Last error message */
  lastError?: string
  /** Auto-start on app launch */
  autoStart?: boolean
  /** Created timestamp */
  createdAt: string
  /** Updated timestamp */
  updatedAt: string
}

/**
 * A tool provided by an MCP server
 */
export interface MCPTool {
  name: string
  description?: string
  inputSchema: JSONSchema
  serverId: string
}

/**
 * A resource provided by an MCP server
 */
export interface MCPResource {
  uri: string
  name: string
  description?: string
  mimeType?: string
  serverId: string
}

/**
 * MCP Prompt template
 */
export interface MCPPrompt {
  name: string
  description?: string
  arguments?: Array<{
    name: string
    description?: string
    required?: boolean
  }>
  serverId: string
}

// ==================== Tool Permission Store Types ====================

export interface ToolPermissionEntry {
  toolId: string
  toolName: string
  permission: ToolPermissionStatus
  lastUsed?: number
  useCount: number
}

// ==================== Tool Execution Engine Types ====================

/**
 * Tool executor interface
 */
export interface ToolExecutor {
  /** Execute a tool call */
  execute(call: ToolCall): Promise<ToolExecutionResult>
  /** Check if a tool can be executed */
  canExecute(toolId: string): boolean
  /** Abort a running tool call */
  abort(callId: string): void
}

/**
 * Result from tool execution
 */
export interface ToolExecutionResult {
  success: boolean
  data?: unknown
  error?: string
  duration: number
  /** Whether the tool produced additional tool calls (recursive) */
  nestedCalls?: ToolCall[]
}

/**
 * Built-in tool executor function
 */
export type BuiltinToolHandler = (
  args: Record<string, unknown>,
  signal?: AbortSignal
) => Promise<unknown>

// ==================== XML Tag Extraction Types ====================

/**
 * Extracted XML/function call tag
 */
export interface ExtractedTag {
  /** Tag name (e.g., 'function_call', 'tool_use') */
  name: string
  /** Tag attributes */
  attributes: Record<string, string>
  /** Tag content (may be empty) */
  content: string
  /** Start position in original text */
  startIndex: number
  /** End position in original text */
  endIndex: number
}

/**
 * Parsed function call from XML tags
 */
export interface ParsedFunctionCall {
  /** Function/tool name */
  name: string
  /** Function arguments */
  arguments: Record<string, unknown>
  /** Raw content for reference */
  rawContent: string
  /** Whether parsing was successful */
  valid: boolean
  /** Parse error if any */
  error?: string
}

/**
 * Options for tag extraction
 */
export interface TagExtractionOptions {
  /** Tag names to extract (default: ['function_call', 'tool_use', 'tool_call']) */
  tagNames?: string[]
  /** Whether to parse content as JSON (default: true) */
  parseJson?: boolean
  /** Whether to allow self-closing tags (default: false) */
  allowSelfClosing?: boolean
  /** Max extraction depth for nested tags (default: 1) */
  maxDepth?: number
}

// ==================== Tool Approval Types ====================

/**
 * Tool approval request
 */
export interface ToolApprovalRequest {
  /** Tool call to approve */
  call: ToolCall
  /** Tool definition */
  tool: Tool
  /** Request timestamp */
  requestedAt: number
  /** Approval timeout in ms (0 = no timeout) */
  timeout: number
  /** Promise resolvers for async approval */
  resolve: (approved: boolean) => void
}
