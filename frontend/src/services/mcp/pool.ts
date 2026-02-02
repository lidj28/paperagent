/**
 * MCP Client Pool Manager
 *
 * Manages MCP server connections with pooling and caching.
 * Based on Cherry-Studio's MCPService pattern.
 */

// ==================== Types ====================

export interface MCPServerConfig {
  id: string
  name: string
  command: string
  args?: string[]
  env?: Record<string, string>
  enabled: boolean
  autoConnect?: boolean
}

export interface MCPClient {
  serverId: string
  status: 'connecting' | 'connected' | 'disconnected' | 'error'
  tools: MCPTool[]
  resources: MCPResource[]
  prompts: MCPPrompt[]
  lastConnected?: number
  error?: string
}

export interface MCPTool {
  name: string
  description: string
  inputSchema: Record<string, unknown>
}

export interface MCPResource {
  uri: string
  name: string
  description?: string
  mimeType?: string
}

export interface MCPPrompt {
  name: string
  description?: string
  arguments?: Array<{
    name: string
    description?: string
    required?: boolean
  }>
}

export interface MCPToolCallRequest {
  serverId: string
  toolName: string
  arguments: Record<string, unknown>
  signal?: AbortSignal
}

export interface MCPToolCallResult {
  content: Array<{
    type: 'text' | 'image' | 'resource'
    text?: string
    data?: string
    mimeType?: string
  }>
  isError?: boolean
}

// ==================== Cache Configuration ====================

const CACHE_TTL = 5 * 60 * 1000 // 5 minutes
const MAX_POOL_SIZE = 10

// ==================== MCP Client Pool ====================

class MCPClientPool {
  private clients: Map<string, MCPClient> = new Map()
  private pendingConnections: Map<string, Promise<MCPClient>> = new Map()
  private toolCache: Map<string, { tools: MCPTool[]; timestamp: number }> = new Map()
  private resourceCache: Map<string, { resources: MCPResource[]; timestamp: number }> = new Map()

  /**
   * Get or create a client for a server
   */
  async getClient(config: MCPServerConfig): Promise<MCPClient> {
    // Check existing client
    const existing = this.clients.get(config.id)
    if (existing && existing.status === 'connected') {
      return existing
    }

    // Check pending connection
    const pending = this.pendingConnections.get(config.id)
    if (pending) {
      return pending
    }

    // Create new connection
    const connectionPromise = this.connect(config)
    this.pendingConnections.set(config.id, connectionPromise)

    try {
      const client = await connectionPromise
      this.clients.set(config.id, client)
      return client
    } finally {
      this.pendingConnections.delete(config.id)
    }
  }

  /**
   * Connect to an MCP server
   */
  private async connect(config: MCPServerConfig): Promise<MCPClient> {
    const client: MCPClient = {
      serverId: config.id,
      status: 'connecting',
      tools: [],
      resources: [],
      prompts: [],
    }

    try {
      // In a real implementation, this would spawn the MCP server process
      // and establish communication via stdio or HTTP
      // For now, we emit an event for external handling

      const result = await new Promise<{ tools: MCPTool[]; resources: MCPResource[]; prompts: MCPPrompt[] }>((resolve, reject) => {
        const timeout = setTimeout(() => {
          reject(new Error('Connection timeout'))
        }, 30000)

        const handler = (event: CustomEvent) => {
          clearTimeout(timeout)
          window.removeEventListener('mcp-connected', handler as EventListener)
          if (event.detail.error) {
            reject(new Error(event.detail.error))
          } else {
            resolve(event.detail)
          }
        }

        window.addEventListener('mcp-connected', handler as EventListener)
        window.dispatchEvent(new CustomEvent('mcp-connect', { detail: config }))
      })

      client.status = 'connected'
      client.tools = result.tools
      client.resources = result.resources
      client.prompts = result.prompts
      client.lastConnected = Date.now()

      // Cache tools and resources
      this.toolCache.set(config.id, { tools: result.tools, timestamp: Date.now() })
      this.resourceCache.set(config.id, { resources: result.resources, timestamp: Date.now() })

      return client
    } catch (error: any) {
      client.status = 'error'
      client.error = error.message
      throw error
    }
  }

  /**
   * Disconnect a client
   */
  async disconnect(serverId: string): Promise<void> {
    const client = this.clients.get(serverId)
    if (client) {
      client.status = 'disconnected'
      this.clients.delete(serverId)
      window.dispatchEvent(new CustomEvent('mcp-disconnect', { detail: { serverId } }))
    }
  }

  /**
   * Get cached tools for a server
   */
  getCachedTools(serverId: string): MCPTool[] | null {
    const cached = this.toolCache.get(serverId)
    if (cached && Date.now() - cached.timestamp < CACHE_TTL) {
      return cached.tools
    }
    return null
  }

  /**
   * Get cached resources for a server
   */
  getCachedResources(serverId: string): MCPResource[] | null {
    const cached = this.resourceCache.get(serverId)
    if (cached && Date.now() - cached.timestamp < CACHE_TTL) {
      return cached.resources
    }
    return null
  }

  /**
   * Call a tool on an MCP server
   */
  async callTool(request: MCPToolCallRequest): Promise<MCPToolCallResult> {
    const client = this.clients.get(request.serverId)
    if (!client || client.status !== 'connected') {
      throw new Error(`MCP server ${request.serverId} is not connected`)
    }

    return new Promise((resolve, reject) => {
      const callId = `${request.serverId}-${request.toolName}-${Date.now()}`

      const timeout = setTimeout(() => {
        reject(new Error('Tool call timeout'))
      }, 60000)

      // Handle abort
      if (request.signal) {
        request.signal.addEventListener('abort', () => {
          clearTimeout(timeout)
          reject(new Error('Tool call aborted'))
        })
      }

      const handler = (event: CustomEvent) => {
        if (event.detail.callId !== callId) return
        clearTimeout(timeout)
        window.removeEventListener('mcp-tool-result', handler as EventListener)
        if (event.detail.error) {
          reject(new Error(event.detail.error))
        } else {
          resolve(event.detail.result)
        }
      }

      window.addEventListener('mcp-tool-result', handler as EventListener)
      window.dispatchEvent(new CustomEvent('mcp-tool-call', {
        detail: { callId, ...request }
      }))
    })
  }

  /**
   * Get all connected clients
   */
  getConnectedClients(): MCPClient[] {
    return Array.from(this.clients.values()).filter(c => c.status === 'connected')
  }

  /**
   * Get all available tools from connected servers
   */
  getAllTools(): MCPTool[] {
    const tools: MCPTool[] = []
    for (const client of this.getConnectedClients()) {
      tools.push(...client.tools)
    }
    return tools
  }

  /**
   * Clear all caches
   */
  clearCache(): void {
    this.toolCache.clear()
    this.resourceCache.clear()
  }

  /**
   * Disconnect all clients
   */
  async disconnectAll(): Promise<void> {
    const disconnects = Array.from(this.clients.keys()).map(id => this.disconnect(id))
    await Promise.all(disconnects)
  }
}

// ==================== Singleton Export ====================

export const mcpClientPool = new MCPClientPool()
