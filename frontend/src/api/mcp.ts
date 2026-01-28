import api from './client'

// ==================== Types ====================

export interface MCPServer {
  name: string
  command: string
  args: string[]
  description: string
  env: Record<string, string>
  transport: string
  enabled: boolean
  timeout: number
  auto_start: boolean
  running?: boolean
  error?: string
  tools?: MCPTool[]
}

export interface MCPTool {
  name: string
  description: string
  server?: string
  inputSchema?: {
    type: string
    properties?: Record<string, {
      type: string
      description?: string
      enum?: string[]
      default?: unknown
    }>
    required?: string[]
  }
}

export interface AddServerRequest {
  name: string
  command: string
  args?: string[]
  description?: string
  env?: Record<string, string>
  transport?: string
  enabled?: boolean
  timeout?: number
  auto_start?: boolean
}

export interface UpdateServerRequest {
  description?: string
  command?: string
  args?: string[]
  env?: Record<string, string>
  enabled?: boolean
  timeout?: number
  auto_start?: boolean
}

// ==================== Server Management ====================

/**
 * List all MCP servers
 */
export async function listServers(): Promise<{
  servers: MCPServer[]
  initialized: boolean
}> {
  const response = await api.get('/mcp/servers')
  return response.data
}

/**
 * Get a specific server's status
 */
export async function getServer(name: string): Promise<MCPServer> {
  const response = await api.get(`/mcp/servers/${name}`)
  return response.data
}

/**
 * Add a new MCP server
 */
export async function addServer(config: AddServerRequest): Promise<{
  status: string
  name: string
}> {
  const response = await api.post('/mcp/servers', config)
  return response.data
}

/**
 * Update an existing server
 */
export async function updateServer(name: string, config: UpdateServerRequest): Promise<{
  status: string
  name: string
}> {
  const response = await api.put(`/mcp/servers/${name}`, config)
  return response.data
}

/**
 * Delete a server
 */
export async function deleteServer(name: string): Promise<{
  status: string
  name: string
}> {
  const response = await api.delete(`/mcp/servers/${name}`)
  return response.data
}

// ==================== Server Lifecycle ====================

/**
 * Start a server
 */
export async function startServer(name: string): Promise<{
  status: string
  name: string
}> {
  const response = await api.post(`/mcp/servers/${name}/start`)
  return response.data
}

/**
 * Stop a server
 */
export async function stopServer(name: string): Promise<{
  status: string
  name: string
}> {
  const response = await api.post(`/mcp/servers/${name}/stop`)
  return response.data
}

/**
 * Restart a server
 */
export async function restartServer(name: string): Promise<{
  status: string
  name: string
}> {
  const response = await api.post(`/mcp/servers/${name}/restart`)
  return response.data
}

// ==================== Tools Management ====================

/**
 * List all MCP tools across all servers
 */
export async function listTools(): Promise<{
  tools: MCPTool[]
}> {
  const response = await api.get('/mcp/tools')
  return response.data
}

/**
 * Get tools schema in Claude API format
 */
export async function getToolsSchema(): Promise<{
  tools: unknown[]
}> {
  const response = await api.get('/mcp/tools/schema')
  return response.data
}

/**
 * List tools for a specific server
 */
export async function listServerTools(serverName: string): Promise<{
  tools: MCPTool[]
}> {
  const response = await api.get(`/mcp/servers/${serverName}/tools`)
  return response.data
}

/**
 * Call an MCP tool
 */
export async function callTool(toolName: string, args: Record<string, unknown> = {}): Promise<unknown> {
  const response = await api.post(`/mcp/tools/${toolName}/call`, {
    arguments: args,
  })
  return response.data
}

// ==================== Configuration ====================

/**
 * Save MCP configuration to file
 */
export async function saveConfig(): Promise<{
  status: string
}> {
  const response = await api.post('/mcp/config/save')
  return response.data
}

/**
 * Reload MCP configuration
 */
export async function reloadConfig(): Promise<{
  status: string
  servers: MCPServer[]
}> {
  const response = await api.post('/mcp/config/reload')
  return response.data
}
