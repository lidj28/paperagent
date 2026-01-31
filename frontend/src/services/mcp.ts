/**
 * Enhanced MCP Service
 * MCP server lifecycle management with client pooling, caching, and abortion
 * Aligned with Cherry-Studio's MCP architecture
 */

import type { MCPServer, MCPTool, MCPResource, MCPPrompt } from '@/types/tool'

// ==================== MCP Types ====================

interface MCPCapabilities {
  tools?: boolean
  resources?: boolean
  prompts?: boolean
  logging?: boolean
}

interface MCPServerInfo {
  name: string
  version: string
  capabilities: MCPCapabilities
}

interface MCPToolResult {
  content: Array<{
    type: 'text' | 'image' | 'resource'
    text?: string
    data?: string
    mimeType?: string
  }>
  isError?: boolean
}

interface CacheEntry<T> {
  data: T
  timestamp: number
  ttl: number
}

interface ServerLog {
  timestamp: number
  level: 'info' | 'warning' | 'error'
  message: string
}

// ==================== Cache Manager ====================

class CacheManager {
  private cache = new Map<string, CacheEntry<unknown>>()

  set<T>(key: string, data: T, ttlMs: number): void {
    this.cache.set(key, {
      data,
      timestamp: Date.now(),
      ttl: ttlMs,
    })
  }

  get<T>(key: string): T | null {
    const entry = this.cache.get(key)
    if (!entry) return null

    if (Date.now() - entry.timestamp > entry.ttl) {
      this.cache.delete(key)
      return null
    }

    return entry.data as T
  }

  invalidate(pattern?: string): void {
    if (!pattern) {
      this.cache.clear()
      return
    }

    for (const key of this.cache.keys()) {
      if (key.includes(pattern)) {
        this.cache.delete(key)
      }
    }
  }

  has(key: string): boolean {
    return this.get(key) !== null
  }
}

// ==================== MCP Service Options ====================

export interface MCPServiceOptions {
  /** Default cache TTL in ms (default: 5 minutes) */
  defaultCacheTTL?: number
  /** Tools cache TTL in ms (default: 60 minutes) */
  toolsCacheTTL?: number
  /** Enable auto-reconnect on disconnect */
  autoReconnect?: boolean
  /** Reconnect interval in ms (default: 5000) */
  reconnectInterval?: number
  /** Max reconnect attempts (default: 3) */
  maxReconnectAttempts?: number
  /** Enable debug logging */
  debug?: boolean
}

// ==================== Enhanced MCP Service ====================

export class MCPService {
  private servers: Map<string, MCPServerConnection> = new Map()
  private cache = new CacheManager()
  private serverLogs: Map<string, ServerLog[]> = new Map()
  private options: Required<MCPServiceOptions>
  private eventListeners: Map<string, Set<(event: any) => void>> = new Map()

  constructor(options: MCPServiceOptions = {}) {
    this.options = {
      defaultCacheTTL: options.defaultCacheTTL ?? 5 * 60 * 1000, // 5 minutes
      toolsCacheTTL: options.toolsCacheTTL ?? 60 * 60 * 1000, // 60 minutes
      autoReconnect: options.autoReconnect ?? true,
      reconnectInterval: options.reconnectInterval ?? 5000,
      maxReconnectAttempts: options.maxReconnectAttempts ?? 3,
      debug: options.debug ?? false,
    }
  }

  // ==================== Server Lifecycle ====================

  /**
   * Start an MCP server (with connection pooling)
   */
  async startServer(server: MCPServer): Promise<MCPServerInfo> {
    // Check if already connected
    const existing = this.servers.get(server.id)
    if (existing?.isConnected()) {
      this.log(server.id, 'info', 'Reusing existing connection')
      return existing.getServerInfo()
    }

    // Create new connection
    const connection = new MCPServerConnection(server, {
      onLog: (level, message) => this.log(server.id, level, message),
      onDisconnect: () => this.handleDisconnect(server),
      debug: this.options.debug,
    })

    await connection.connect()
    this.servers.set(server.id, connection)
    this.emit('server:started', { serverId: server.id })

    return connection.getServerInfo()
  }

  /**
   * Stop an MCP server
   */
  async stopServer(serverId: string): Promise<void> {
    const connection = this.servers.get(serverId)
    if (connection) {
      await connection.disconnect()
      this.servers.delete(serverId)
      this.cache.invalidate(serverId)
      this.emit('server:stopped', { serverId })
    }
  }

  /**
   * Check if a server is running
   */
  isServerRunning(serverId: string): boolean {
    return this.servers.get(serverId)?.isConnected() ?? false
  }

  /**
   * Get server connection
   */
  getConnection(serverId: string): MCPServerConnection | undefined {
    return this.servers.get(serverId)
  }

  // ==================== Tool Operations ====================

  /**
   * List tools from a server (cached)
   */
  async listTools(serverId: string, forceRefresh = false): Promise<MCPTool[]> {
    const cacheKey = `tools:${serverId}`

    if (!forceRefresh) {
      const cached = this.cache.get<MCPTool[]>(cacheKey)
      if (cached) return cached
    }

    const connection = this.servers.get(serverId)
    if (!connection) {
      throw new Error(`Server ${serverId} is not running`)
    }

    const tools = await connection.listTools()
    this.cache.set(cacheKey, tools, this.options.toolsCacheTTL)
    return tools
  }

  /**
   * Call a tool on a server (with abortion support)
   */
  async callTool(
    serverId: string,
    toolName: string,
    args: Record<string, unknown>,
    signal?: AbortSignal
  ): Promise<MCPToolResult> {
    const connection = this.servers.get(serverId)
    if (!connection) {
      throw new Error(`Server ${serverId} is not running`)
    }

    // Check if already aborted
    if (signal?.aborted) {
      throw new Error('Tool call aborted')
    }

    // Register abort handler
    let abortHandler: (() => void) | null = null
    if (signal) {
      abortHandler = () => {
        connection.abortCurrentRequest()
      }
      signal.addEventListener('abort', abortHandler)
    }

    try {
      this.emit('tool:call:start', { serverId, toolName, args })
      const startTime = Date.now()

      const result = await connection.callTool(toolName, args)

      this.emit('tool:call:complete', {
        serverId,
        toolName,
        duration: Date.now() - startTime,
        isError: result.isError,
      })

      return result
    } finally {
      if (signal && abortHandler) {
        signal.removeEventListener('abort', abortHandler)
      }
    }
  }

  // ==================== Resource Operations ====================

  /**
   * List resources from a server (cached)
   */
  async listResources(serverId: string, forceRefresh = false): Promise<MCPResource[]> {
    const cacheKey = `resources:${serverId}`

    if (!forceRefresh) {
      const cached = this.cache.get<MCPResource[]>(cacheKey)
      if (cached) return cached
    }

    const connection = this.servers.get(serverId)
    if (!connection) {
      throw new Error(`Server ${serverId} is not running`)
    }

    const resources = await connection.listResources()
    this.cache.set(cacheKey, resources, this.options.defaultCacheTTL)
    return resources
  }

  /**
   * Read a resource from a server (cached)
   */
  async readResource(serverId: string, uri: string, forceRefresh = false): Promise<string> {
    const cacheKey = `resource:${serverId}:${uri}`

    if (!forceRefresh) {
      const cached = this.cache.get<string>(cacheKey)
      if (cached !== null) return cached
    }

    const connection = this.servers.get(serverId)
    if (!connection) {
      throw new Error(`Server ${serverId} is not running`)
    }

    const content = await connection.readResource(uri)
    this.cache.set(cacheKey, content, this.options.defaultCacheTTL)
    return content
  }

  // ==================== Prompt Operations ====================

  /**
   * List prompts from a server (cached)
   */
  async listPrompts(serverId: string, forceRefresh = false): Promise<MCPPrompt[]> {
    const cacheKey = `prompts:${serverId}`

    if (!forceRefresh) {
      const cached = this.cache.get<MCPPrompt[]>(cacheKey)
      if (cached) return cached
    }

    const connection = this.servers.get(serverId)
    if (!connection) {
      throw new Error(`Server ${serverId} is not running`)
    }

    const prompts = await connection.listPrompts()
    this.cache.set(cacheKey, prompts, this.options.toolsCacheTTL)
    return prompts
  }

  // ==================== Logging ====================

  /**
   * Get logs for a server
   */
  getLogs(serverId: string, limit = 100): ServerLog[] {
    const logs = this.serverLogs.get(serverId) || []
    return logs.slice(-limit)
  }

  /**
   * Clear logs for a server
   */
  clearLogs(serverId?: string): void {
    if (serverId) {
      this.serverLogs.delete(serverId)
    } else {
      this.serverLogs.clear()
    }
  }

  private log(serverId: string, level: ServerLog['level'], message: string): void {
    if (!this.serverLogs.has(serverId)) {
      this.serverLogs.set(serverId, [])
    }

    const logs = this.serverLogs.get(serverId)!
    logs.push({
      timestamp: Date.now(),
      level,
      message,
    })

    // Keep only last 1000 logs per server
    if (logs.length > 1000) {
      logs.shift()
    }

    if (this.options.debug) {
      console.log(`[MCP:${serverId}] ${level}: ${message}`)
    }
  }

  // ==================== Event System ====================

  on(event: string, handler: (data: any) => void): () => void {
    if (!this.eventListeners.has(event)) {
      this.eventListeners.set(event, new Set())
    }
    this.eventListeners.get(event)!.add(handler)

    return () => {
      this.eventListeners.get(event)?.delete(handler)
    }
  }

  private emit(event: string, data: any): void {
    this.eventListeners.get(event)?.forEach(handler => handler(data))
  }

  // ==================== Reconnection ====================

  private async handleDisconnect(server: MCPServer): Promise<void> {
    this.log(server.id, 'warning', 'Server disconnected')
    this.emit('server:disconnected', { serverId: server.id })

    if (!this.options.autoReconnect) return

    let attempts = 0
    while (attempts < this.options.maxReconnectAttempts) {
      attempts++
      this.log(server.id, 'info', `Reconnecting (attempt ${attempts}/${this.options.maxReconnectAttempts})...`)

      try {
        await new Promise(r => setTimeout(r, this.options.reconnectInterval))
        await this.startServer(server)
        this.log(server.id, 'info', 'Reconnected successfully')
        return
      } catch (e) {
        this.log(server.id, 'error', `Reconnection failed: ${e}`)
      }
    }

    this.log(server.id, 'error', 'Max reconnection attempts reached')
  }

  // ==================== Cleanup ====================

  /**
   * Stop all servers
   */
  async stopAll(): Promise<void> {
    const promises = Array.from(this.servers.keys()).map(id => this.stopServer(id))
    await Promise.all(promises)
  }

  /**
   * Invalidate all caches
   */
  invalidateCache(): void {
    this.cache.invalidate()
  }
}

// ==================== MCP Server Connection ====================

interface ConnectionOptions {
  onLog: (level: ServerLog['level'], message: string) => void
  onDisconnect: () => void
  debug?: boolean
}

class MCPServerConnection {
  private server: MCPServer
  private options: ConnectionOptions
  private serverInfo: MCPServerInfo | null = null
  private connected = false
  private messageId = 0
  private pendingRequests = new Map<number, {
    resolve: (value: unknown) => void
    reject: (error: Error) => void
  }>()
  private currentAbortController: AbortController | null = null

  // Transport-specific
  private eventSource: EventSource | null = null

  constructor(server: MCPServer, options: ConnectionOptions) {
    this.server = server
    this.options = options
  }

  isConnected(): boolean {
    return this.connected
  }

  async connect(): Promise<void> {
    switch (this.server.transport) {
      case 'stdio':
        await this.connectStdio()
        break
      case 'sse':
        await this.connectSSE()
        break
      case 'streamable-http':
        await this.connectHTTP()
        break
      default:
        throw new Error(`Unsupported transport: ${this.server.transport}`)
    }

    await this.initialize()
    this.connected = true
  }

  async disconnect(): Promise<void> {
    this.connected = false

    // Abort all pending requests
    for (const [, pending] of this.pendingRequests) {
      pending.reject(new Error('Connection closed'))
    }
    this.pendingRequests.clear()

    if (this.eventSource) {
      this.eventSource.close()
      this.eventSource = null
    }
  }

  getServerInfo(): MCPServerInfo {
    if (!this.serverInfo) {
      throw new Error('Server not initialized')
    }
    return this.serverInfo
  }

  abortCurrentRequest(): void {
    this.currentAbortController?.abort()
  }

  async listTools(): Promise<MCPTool[]> {
    if (!this.serverInfo?.capabilities.tools) return []

    const response = await this.sendRequest('tools/list', {})
    return ((response as any).tools || []).map((t: any) => ({
      id: `${this.server.id}:${t.name}`,
      name: t.name,
      description: t.description,
      type: 'mcp' as const,
      inputSchema: t.inputSchema || { type: 'object', properties: {} },
      enabled: true,
      permission: 'ask_every_time' as const,
      mcpServerId: this.server.id,
    }))
  }

  async listResources(): Promise<MCPResource[]> {
    if (!this.serverInfo?.capabilities.resources) return []

    const response = await this.sendRequest('resources/list', {})
    return ((response as any).resources || []).map((r: any) => ({
      uri: r.uri,
      name: r.name,
      description: r.description,
      mimeType: r.mimeType,
      serverId: this.server.id,
    }))
  }

  async listPrompts(): Promise<MCPPrompt[]> {
    if (!this.serverInfo?.capabilities.prompts) return []

    const response = await this.sendRequest('prompts/list', {})
    return ((response as any).prompts || []).map((p: any) => ({
      name: p.name,
      description: p.description,
      arguments: p.arguments,
      serverId: this.server.id,
    }))
  }

  async callTool(name: string, args: Record<string, unknown>): Promise<MCPToolResult> {
    const response = await this.sendRequest('tools/call', {
      name,
      arguments: args,
    })
    return response as MCPToolResult
  }

  async readResource(uri: string): Promise<string> {
    const response = await this.sendRequest('resources/read', { uri })
    const contents = (response as any).contents || []
    return contents.map((c: any) => c.text || '').join('\n')
  }

  // ==================== Private Methods ====================

  private async connectStdio(): Promise<void> {
    // In browser, stdio requires Tauri backend
    this.options.onLog('info', 'Stdio transport requires Tauri backend')
    // Would call: window.__TAURI__.invoke('mcp_connect_stdio', { server: this.server })
  }

  private async connectSSE(): Promise<void> {
    if (!this.server.url) {
      throw new Error('SSE transport requires URL')
    }

    return new Promise((resolve, reject) => {
      this.eventSource = new EventSource(this.server.url!)

      const timeout = setTimeout(() => {
        reject(new Error('SSE connection timeout'))
      }, 10000)

      this.eventSource.onopen = () => {
        clearTimeout(timeout)
        this.options.onLog('info', 'SSE connected')
        resolve()
      }

      this.eventSource.onerror = () => {
        clearTimeout(timeout)
        if (!this.connected) {
          reject(new Error('SSE connection failed'))
        } else {
          this.options.onDisconnect()
        }
      }

      this.eventSource.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data)
          this.handleMessage(data)
        } catch (e) {
          this.options.onLog('error', `Failed to parse SSE message: ${e}`)
        }
      }
    })
  }

  private async connectHTTP(): Promise<void> {
    if (!this.server.url) {
      throw new Error('HTTP transport requires URL')
    }
    // HTTP transport uses regular fetch - no persistent connection needed
    this.options.onLog('info', 'HTTP transport ready')
  }

  private async initialize(): Promise<void> {
    const response = await this.sendRequest('initialize', {
      protocolVersion: '2024-11-05',
      capabilities: {
        roots: { listChanged: true },
      },
      clientInfo: {
        name: 'PaperAgent',
        version: '1.0.0',
      },
    })

    this.serverInfo = {
      name: (response as any).serverInfo?.name || 'Unknown',
      version: (response as any).serverInfo?.version || '0.0.0',
      capabilities: (response as any).capabilities || {},
    }

    await this.sendNotification('notifications/initialized', {})
    this.options.onLog('info', `Initialized: ${this.serverInfo.name} v${this.serverInfo.version}`)
  }

  private async sendRequest(
    method: string,
    params: Record<string, unknown>
  ): Promise<unknown> {
    const id = ++this.messageId
    this.currentAbortController = new AbortController()

    if (this.server.transport === 'streamable-http' || this.server.transport === 'sse') {
      try {
        const response = await fetch(this.server.url!, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            ...((this.server as MCPServer & { headers?: Record<string, string> }).headers || {}),
          },
          body: JSON.stringify({
            jsonrpc: '2.0',
            id,
            method,
            params,
          }),
          signal: this.currentAbortController.signal,
        })

        if (!response.ok) {
          throw new Error(`HTTP error: ${response.status}`)
        }

        const data = await response.json()
        if (data.error) {
          throw new Error(data.error.message || 'RPC error')
        }
        return data.result
      } finally {
        this.currentAbortController = null
      }
    }

    throw new Error('Request not implemented for this transport')
  }

  private async sendNotification(
    method: string,
    params: Record<string, unknown>
  ): Promise<void> {
    if (this.server.transport === 'streamable-http' || this.server.transport === 'sse') {
      await fetch(this.server.url!, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...((this.server as MCPServer & { headers?: Record<string, string> }).headers || {}),
        },
        body: JSON.stringify({
          jsonrpc: '2.0',
          method,
          params,
        }),
      })
    }
  }

  private handleMessage(data: any): void {
    // Handle responses to pending requests
    if (data.id && this.pendingRequests.has(data.id)) {
      const pending = this.pendingRequests.get(data.id)!
      this.pendingRequests.delete(data.id)

      if (data.error) {
        pending.reject(new Error(data.error.message || 'RPC error'))
      } else {
        pending.resolve(data.result)
      }
      return
    }

    // Handle notifications
    if (data.method) {
      this.options.onLog('info', `Notification: ${data.method}`)
    }
  }
}

// ==================== Singleton Instance ====================

let mcpServiceInstance: MCPService | null = null

export function getMCPService(options?: MCPServiceOptions): MCPService {
  if (!mcpServiceInstance) {
    mcpServiceInstance = new MCPService(options)
  }
  return mcpServiceInstance
}

export function resetMCPService(): void {
  if (mcpServiceInstance) {
    mcpServiceInstance.stopAll()
  }
  mcpServiceInstance = null
}
