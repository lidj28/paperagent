/**
 * Enhanced Tools Store
 * Tool management, permission state, execution engine, and XML tag parsing
 * Aligned with Cherry-Studio's tool architecture
 */
import { defineStore } from 'pinia'
import { ref, computed, shallowRef } from 'vue'
import type {
  Tool,
  ToolCall,
  ToolPermissionEntry,
  ToolPermissionStatus,
  MCPServer,
  MCPTool,
  ToolExecutor,
  ToolExecutionResult,
  BuiltinToolHandler,
  ExtractedTag,
  ParsedFunctionCall,
  TagExtractionOptions,
  ToolApprovalRequest,
} from '@/types/tool'
import { BUILTIN_TOOLS } from '@/types/tool'

const STORAGE_KEY = 'paperagent_tools'
const PERMISSIONS_KEY = 'paperagent_tool_permissions'
const MCP_SERVERS_KEY = 'paperagent_mcp_servers'

// ==================== XML Tag Extraction ====================

/**
 * Extract XML-style tags from text
 */
export function extractTags(
  text: string,
  options: TagExtractionOptions = {}
): ExtractedTag[] {
  const {
    tagNames = ['function_call', 'tool_use', 'tool_call', 'invoke'],
    allowSelfClosing = false,
    maxDepth = 1,
  } = options

  const results: ExtractedTag[] = []
  const tagPattern = tagNames.join('|')

  // Match opening tags with optional attributes
  const openTagRegex = new RegExp(
    `<(${tagPattern})([^>]*)>([\\s\\S]*?)<\\/\\1>`,
    'gi'
  )

  // Also match self-closing if allowed
  const selfClosingRegex = allowSelfClosing
    ? new RegExp(`<(${tagPattern})([^/>]*)/?>`, 'gi')
    : null

  let match: RegExpExecArray | null

  // Extract full tags with content
  while ((match = openTagRegex.exec(text)) !== null) {
    const [fullMatch, tagName, attrString, content] = match
    const attributes = parseTagAttributes(attrString)

    results.push({
      name: tagName.toLowerCase(),
      attributes,
      content: content.trim(),
      startIndex: match.index,
      endIndex: match.index + fullMatch.length,
    })

    // Limit depth
    if (results.length >= maxDepth * 10) break
  }

  // Extract self-closing tags if allowed
  if (selfClosingRegex) {
    while ((match = selfClosingRegex.exec(text)) !== null) {
      // Skip if already matched as full tag
      const overlaps = results.some(
        (r) => match!.index >= r.startIndex && match!.index < r.endIndex
      )
      if (overlaps) continue

      const [fullMatch, tagName, attrString] = match
      const attributes = parseTagAttributes(attrString)

      results.push({
        name: tagName.toLowerCase(),
        attributes,
        content: '',
        startIndex: match.index,
        endIndex: match.index + fullMatch.length,
      })
    }
  }

  // Sort by position
  results.sort((a, b) => a.startIndex - b.startIndex)

  return results
}

/**
 * Parse tag attributes string
 */
function parseTagAttributes(attrString: string): Record<string, string> {
  const attrs: Record<string, string> = {}
  const attrRegex = /(\w+)=["']([^"']*)["']/g
  let match: RegExpExecArray | null

  while ((match = attrRegex.exec(attrString)) !== null) {
    attrs[match[1]] = match[2]
  }

  return attrs
}

/**
 * Parse extracted tag as function call
 */
export function parseAsFunctionCall(tag: ExtractedTag): ParsedFunctionCall {
  // Try to get name from attributes or tag name
  let name = tag.attributes.name || tag.attributes.tool || ''

  // Try to parse content as JSON
  let args: Record<string, unknown> = {}
  let valid = true
  let error: string | undefined

  if (tag.content) {
    try {
      // Try parsing as JSON first
      const parsed = JSON.parse(tag.content)

      // If content is an object with 'name' and 'arguments', extract them
      if (typeof parsed === 'object' && parsed !== null) {
        if (parsed.name && !name) {
          name = parsed.name
        }
        if (parsed.arguments && typeof parsed.arguments === 'object') {
          args = parsed.arguments
        } else if (!parsed.name) {
          // Entire content is arguments
          args = parsed
        }
      }
    } catch {
      // Try parsing as key-value pairs
      try {
        args = parseKeyValueContent(tag.content)
      } catch (e) {
        valid = false
        error = `Failed to parse content: ${e}`
      }
    }
  }

  // If still no name, use tag name
  if (!name) {
    name = tag.name
  }

  return {
    name,
    arguments: args,
    rawContent: tag.content,
    valid: valid && !!name,
    error: !name ? 'No function name specified' : error,
  }
}

/**
 * Parse key-value content (fallback parser)
 */
function parseKeyValueContent(content: string): Record<string, unknown> {
  const result: Record<string, unknown> = {}
  const lines = content.split('\n').filter((l) => l.trim())

  for (const line of lines) {
    const colonIndex = line.indexOf(':')
    if (colonIndex > 0) {
      const key = line.slice(0, colonIndex).trim()
      const value = line.slice(colonIndex + 1).trim()

      // Try to parse value as JSON
      try {
        result[key] = JSON.parse(value)
      } catch {
        result[key] = value
      }
    }
  }

  return result
}

/**
 * Extract tool calls from LLM response text
 */
export function extractToolCalls(text: string): ToolCall[] {
  const tags = extractTags(text)
  const calls: ToolCall[] = []

  for (const tag of tags) {
    const parsed = parseAsFunctionCall(tag)
    if (parsed.valid) {
      calls.push({
        id: `call_${Date.now()}_${calls.length}`,
        name: parsed.name,
        type: 'builtin',
        arguments: parsed.arguments,
        status: 'pending',
        createdAt: Date.now(),
      })
    }
  }

  return calls
}

// ==================== Tool Execution Engine ====================

class ToolExecutionEngine implements ToolExecutor {
  private handlers = new Map<string, BuiltinToolHandler>()
  private runningCalls = new Map<string, AbortController>()
  private mcpExecutor: ((serverId: string, toolName: string, args: Record<string, unknown>) => Promise<unknown>) | null = null

  /**
   * Register a built-in tool handler
   */
  registerHandler(toolName: string, handler: BuiltinToolHandler): void {
    this.handlers.set(toolName, handler)
  }

  /**
   * Set MCP tool executor function
   */
  setMCPExecutor(
    executor: (serverId: string, toolName: string, args: Record<string, unknown>) => Promise<unknown>
  ): void {
    this.mcpExecutor = executor
  }

  /**
   * Check if a tool can be executed
   */
  canExecute(toolId: string): boolean {
    if (toolId.startsWith('builtin:')) {
      const name = toolId.replace('builtin:', '')
      return this.handlers.has(name)
    }
    // MCP tools use mcp__{server}__{tool} format
    if (toolId.startsWith('mcp__')) {
      return this.mcpExecutor !== null
    }
    return false
  }

  /**
   * Execute a tool call
   */
  async execute(call: ToolCall): Promise<ToolExecutionResult> {
    const startTime = Date.now()
    const abortController = new AbortController()
    this.runningCalls.set(call.id, abortController)

    try {
      let result: unknown

      if (call.type === 'builtin') {
        const handler = this.handlers.get(call.name)
        if (!handler) {
          throw new Error(`No handler for tool: ${call.name}`)
        }
        result = await handler(call.arguments, abortController.signal)
      } else if (call.type === 'mcp') {
        if (!this.mcpExecutor) {
          throw new Error('MCP executor not configured')
        }
        // Tool name is in mcp__{server}__{tool} format
        // Parse to extract serverId: mcp__{serverCamel}__{toolCamel}
        const toolName = call.name
        let serverId = ''
        if (toolName.startsWith('mcp__')) {
          const rest = toolName.substring(5) // Remove "mcp__"
          const delimIndex = rest.indexOf('__')
          if (delimIndex > 0) {
            serverId = rest.substring(0, delimIndex)
          }
        }
        result = await this.mcpExecutor(serverId, call.name, call.arguments)
      } else {
        throw new Error(`Unsupported tool type: ${call.type}`)
      }

      return {
        success: true,
        data: result,
        duration: Date.now() - startTime,
      }
    } catch (error) {
      return {
        success: false,
        error: error instanceof Error ? error.message : 'Execution failed',
        duration: Date.now() - startTime,
      }
    } finally {
      this.runningCalls.delete(call.id)
    }
  }

  /**
   * Abort a running tool call
   */
  abort(callId: string): void {
    const controller = this.runningCalls.get(callId)
    if (controller) {
      controller.abort()
      this.runningCalls.delete(callId)
    }
  }

  /**
   * Abort all running calls
   */
  abortAll(): void {
    for (const [id, controller] of this.runningCalls) {
      controller.abort()
      this.runningCalls.delete(id)
    }
  }
}

// ==================== Store Definition ====================

export const useToolsStore = defineStore('tools', () => {
  // ==================== State ====================
  const tools = ref<Map<string, Tool>>(new Map())
  const permissions = ref<Map<string, ToolPermissionEntry>>(new Map())
  const mcpServers = ref<Map<string, MCPServer>>(new Map())
  const pendingCalls = ref<Map<string, ToolCall>>(new Map())
  const approvalQueue = ref<Map<string, ToolApprovalRequest>>(new Map())

  // Execution engine (shallow ref to avoid reactivity overhead)
  const executor = shallowRef(new ToolExecutionEngine())

  // Event listeners
  const eventListeners = new Map<string, Set<(data: any) => void>>()

  // ==================== Getters ====================

  const allTools = computed(() => Array.from(tools.value.values()))

  const enabledTools = computed(() => allTools.value.filter((t) => t.enabled))

  const builtinTools = computed(() => allTools.value.filter((t) => t.type === 'builtin'))

  const mcpTools = computed(() => allTools.value.filter((t) => t.type === 'mcp'))

  const allMcpServers = computed(() => Array.from(mcpServers.value.values()))

  const runningServers = computed(() =>
    allMcpServers.value.filter((s) => s.status === 'running')
  )

  const pendingApprovals = computed(() =>
    Array.from(pendingCalls.value.values()).filter((c) => c.status === 'approval')
  )

  const approvalRequests = computed(() =>
    Array.from(approvalQueue.value.values())
  )

  // ==================== Tool Operations ====================

  function getTool(toolId: string): Tool | undefined {
    return tools.value.get(toolId)
  }

  function getToolByName(name: string): Tool | undefined {
    return allTools.value.find((t) => t.name === name)
  }

  function registerTool(tool: Tool): void {
    tools.value.set(tool.id, tool)
    persist()
  }

  function unregisterTool(toolId: string): void {
    tools.value.delete(toolId)
    persist()
  }

  function setToolEnabled(toolId: string, enabled: boolean): void {
    const tool = tools.value.get(toolId)
    if (tool) {
      tool.enabled = enabled
      persist()
    }
  }

  function setToolPermission(toolId: string, permission: ToolPermissionStatus): void {
    const tool = tools.value.get(toolId)
    if (tool) {
      tool.permission = permission
      persist()
    }
  }

  // ==================== Tool Execution ====================

  /**
   * Register a built-in tool handler
   */
  function registerToolHandler(toolName: string, handler: BuiltinToolHandler): void {
    executor.value.registerHandler(toolName, handler)
  }

  /**
   * Set MCP executor for MCP tools
   */
  function setMCPExecutor(
    mcpExec: (serverId: string, toolName: string, args: Record<string, unknown>) => Promise<unknown>
  ): void {
    executor.value.setMCPExecutor(mcpExec)
  }

  /**
   * Execute a tool call with permission handling
   */
  async function executeToolCall(call: ToolCall): Promise<ToolExecutionResult> {
    const tool = getToolByName(call.name)
    if (!tool) {
      return {
        success: false,
        error: `Tool not found: ${call.name}`,
        duration: 0,
      }
    }

    if (!tool.enabled) {
      return {
        success: false,
        error: `Tool is disabled: ${call.name}`,
        duration: 0,
      }
    }

    // Check permission
    if (tool.permission === 'disabled') {
      return {
        success: false,
        error: `Tool execution is disabled: ${call.name}`,
        duration: 0,
      }
    }

    // Request approval if needed
    if (tool.permission === 'ask_every_time') {
      const approved = await requestApproval(call, tool)
      if (!approved) {
        return {
          success: false,
          error: 'Tool execution rejected by user',
          duration: 0,
        }
      }
    }

    // Update status to running
    call.status = 'running'
    pendingCalls.value.set(call.id, call)
    emit('tool:executing', call)

    // Execute
    const result = await executor.value.execute(call)

    // Update status
    call.status = result.success ? 'success' : 'error'
    call.result = result.data
    call.error = result.error
    call.duration = result.duration

    // Record usage
    recordToolUse(tool.id)

    emit('tool:executed', { call, result })

    return result
  }

  /**
   * Request user approval for a tool call
   */
  function requestApproval(call: ToolCall, tool: Tool): Promise<boolean> {
    return new Promise((resolve) => {
      call.status = 'approval'
      pendingCalls.value.set(call.id, call)

      const request: ToolApprovalRequest = {
        call,
        tool,
        requestedAt: Date.now(),
        timeout: 0, // No timeout by default
        resolve,
      }

      approvalQueue.value.set(call.id, request)
      emit('tool:approval:requested', request)
    })
  }

  /**
   * Approve a pending tool call
   */
  function approveToolCall(callId: string): void {
    const request = approvalQueue.value.get(callId)
    if (request) {
      request.resolve(true)
      approvalQueue.value.delete(callId)
      updateCallStatus(callId, 'approved')
      emit('tool:approval:approved', callId)
    }
  }

  /**
   * Reject a pending tool call
   */
  function rejectToolCall(callId: string): void {
    const request = approvalQueue.value.get(callId)
    if (request) {
      request.resolve(false)
      approvalQueue.value.delete(callId)
      updateCallStatus(callId, 'rejected')
      emit('tool:approval:rejected', callId)
    }
  }

  /**
   * Abort a running tool call
   */
  function abortToolCall(callId: string): void {
    executor.value.abort(callId)
    updateCallStatus(callId, 'error', undefined, 'Aborted by user')
    emit('tool:aborted', callId)
  }

  // ==================== Permission Operations ====================

  function getPermission(toolId: string): ToolPermissionEntry | undefined {
    return permissions.value.get(toolId)
  }

  function updatePermission(
    toolId: string,
    updates: Partial<ToolPermissionEntry>
  ): void {
    const existing = permissions.value.get(toolId)
    if (existing) {
      Object.assign(existing, updates)
    } else {
      const tool = tools.value.get(toolId)
      if (tool) {
        permissions.value.set(toolId, {
          toolId,
          toolName: tool.name,
          permission: tool.permission,
          useCount: 0,
          ...updates,
        })
      }
    }
    persistPermissions()
  }

  function recordToolUse(toolId: string): void {
    const entry = permissions.value.get(toolId)
    if (entry) {
      entry.useCount++
      entry.lastUsed = Date.now()
    } else {
      const tool = tools.value.get(toolId)
      if (tool) {
        permissions.value.set(toolId, {
          toolId,
          toolName: tool.name,
          permission: tool.permission,
          useCount: 1,
          lastUsed: Date.now(),
        })
      }
    }
    persistPermissions()
  }

  // ==================== Tool Call Operations ====================

  function addPendingCall(call: ToolCall): void {
    pendingCalls.value.set(call.id, call)
  }

  function updateCallStatus(
    callId: string,
    status: ToolCall['status'],
    result?: unknown,
    error?: string
  ): void {
    const call = pendingCalls.value.get(callId)
    if (call) {
      call.status = status
      if (result !== undefined) call.result = result
      if (error !== undefined) call.error = error
    }
  }

  function removePendingCall(callId: string): void {
    pendingCalls.value.delete(callId)
  }

  function approveCall(callId: string): void {
    approveToolCall(callId)
  }

  function rejectCall(callId: string): void {
    rejectToolCall(callId)
  }

  // ==================== MCP Server Operations ====================

  function getMcpServer(serverId: string): MCPServer | undefined {
    return mcpServers.value.get(serverId)
  }

  function addMcpServer(server: MCPServer): void {
    mcpServers.value.set(server.id, server)
    persistMcpServers()
  }

  function updateMcpServer(serverId: string, updates: Partial<MCPServer>): void {
    const server = mcpServers.value.get(serverId)
    if (server) {
      Object.assign(server, updates)
      persistMcpServers()
    }
  }

  function removeMcpServer(serverId: string): void {
    // Remove associated tools
    const server = mcpServers.value.get(serverId)
    if (server) {
      for (const tool of server.tools) {
        // Use tool.name directly as ID (mcp__{server}__{tool} format from backend)
        tools.value.delete(tool.name)
      }
    }
    mcpServers.value.delete(serverId)
    persistMcpServers()
    persist()
  }

  function setMcpServerStatus(serverId: string, status: MCPServer['status']): void {
    const server = mcpServers.value.get(serverId)
    if (server) {
      server.status = status
    }
  }

  function registerMcpTools(serverId: string, mcpToolList: MCPTool[]): void {
    const server = mcpServers.value.get(serverId)
    if (!server) return

    server.tools = mcpToolList

    // Register each tool
    // Tool names from backend are already in mcp__{server}__{tool} format
    for (const mcpTool of mcpToolList) {
      const tool: Tool = {
        id: mcpTool.name,  // Use backend's mcp__{server}__{tool} format directly
        name: mcpTool.name,
        description: mcpTool.description || '',
        type: 'mcp',
        inputSchema: mcpTool.inputSchema,
        enabled: true,
        permission: 'ask_every_time',
        mcpServerId: serverId,
        group: server.name,
      }
      tools.value.set(tool.id, tool)
    }

    persist()
    persistMcpServers()
  }

  // ==================== Event System ====================

  function on(event: string, handler: (data: any) => void): () => void {
    if (!eventListeners.has(event)) {
      eventListeners.set(event, new Set())
    }
    eventListeners.get(event)!.add(handler)

    return () => {
      eventListeners.get(event)?.delete(handler)
    }
  }

  function emit(event: string, data: any): void {
    eventListeners.get(event)?.forEach((handler) => handler(data))
  }

  // ==================== Initialization ====================

  function initialize(): void {
    // Load persisted data
    load()

    // Register built-in tools
    for (const toolDef of BUILTIN_TOOLS) {
      const tool: Tool = {
        id: `builtin:${toolDef.name}`,
        ...toolDef,
      }
      if (!tools.value.has(tool.id)) {
        tools.value.set(tool.id, tool)
      }
    }

    persist()
  }

  // ==================== Persistence ====================

  function persist(): void {
    try {
      const data = Array.from(tools.value.values())
      localStorage.setItem(STORAGE_KEY, JSON.stringify(data))
    } catch (e) {
      console.error('Failed to persist tools:', e)
    }
  }

  function persistPermissions(): void {
    try {
      const data = Array.from(permissions.value.values())
      localStorage.setItem(PERMISSIONS_KEY, JSON.stringify(data))
    } catch (e) {
      console.error('Failed to persist permissions:', e)
    }
  }

  function persistMcpServers(): void {
    try {
      const data = Array.from(mcpServers.value.values())
      localStorage.setItem(MCP_SERVERS_KEY, JSON.stringify(data))
    } catch (e) {
      console.error('Failed to persist MCP servers:', e)
    }
  }

  function load(): void {
    try {
      const toolsData = localStorage.getItem(STORAGE_KEY)
      if (toolsData) {
        const parsed: Tool[] = JSON.parse(toolsData)
        tools.value = new Map(parsed.map((t) => [t.id, t]))
      }

      const permData = localStorage.getItem(PERMISSIONS_KEY)
      if (permData) {
        const parsed: ToolPermissionEntry[] = JSON.parse(permData)
        permissions.value = new Map(parsed.map((p) => [p.toolId, p]))
      }

      const mcpData = localStorage.getItem(MCP_SERVERS_KEY)
      if (mcpData) {
        const parsed: MCPServer[] = JSON.parse(mcpData)
        mcpServers.value = new Map(parsed.map((s) => [s.id, s]))
      }
    } catch (e) {
      console.error('Failed to load tools:', e)
    }
  }

  // Initialize on store creation
  initialize()

  return {
    // State
    tools,
    permissions,
    mcpServers,
    pendingCalls,
    approvalQueue,
    executor,

    // Getters
    allTools,
    enabledTools,
    builtinTools,
    mcpTools,
    allMcpServers,
    runningServers,
    pendingApprovals,
    approvalRequests,

    // Tool operations
    getTool,
    getToolByName,
    registerTool,
    unregisterTool,
    setToolEnabled,
    setToolPermission,

    // Tool execution
    registerToolHandler,
    setMCPExecutor,
    executeToolCall,
    approveToolCall,
    rejectToolCall,
    abortToolCall,

    // Permission operations
    getPermission,
    updatePermission,
    recordToolUse,

    // Tool call operations
    addPendingCall,
    updateCallStatus,
    removePendingCall,
    approveCall,
    rejectCall,

    // MCP server operations
    getMcpServer,
    addMcpServer,
    updateMcpServer,
    removeMcpServer,
    setMcpServerStatus,
    registerMcpTools,

    // Event system
    on,

    // Lifecycle
    initialize,
    persist,
    load,
  }
})
