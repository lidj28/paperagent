import api from './client'

// ==================== Types ====================

export interface MCPServer {
  name: string
  command: string
  args: string[]
  description: string
  env: Record<string, string>
  transport: 'stdio' | 'sse' | 'streamable-http'
  url?: string  // Required for SSE/Streamable HTTP
  headers?: Record<string, string>  // Optional HTTP headers
  enabled: boolean
  timeout: number
  auto_start: boolean
  running?: boolean
  error?: string
  tools?: MCPTool[]
  tools_count?: number  // Backend returns this for server list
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
  transport?: 'stdio' | 'sse' | 'streamable-http'
  // For stdio transport
  command?: string
  args?: string[]
  // For SSE/Streamable HTTP transport
  url?: string
  headers?: Record<string, string>
  // Common options
  description?: string
  env?: Record<string, string>
  enabled?: boolean
  timeout?: number
  auto_start?: boolean
}

export interface UpdateServerRequest {
  transport?: 'stdio' | 'sse' | 'streamable-http'
  // For stdio transport
  command?: string
  args?: string[]
  // For SSE/Streamable HTTP transport
  url?: string
  headers?: Record<string, string>
  // Common options
  description?: string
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

// ==================== Logs ====================

export interface MCPLogEntry {
  timestamp: string
  level: 'info' | 'warn' | 'error' | 'debug'
  message: string
  source: string
}

/**
 * Get server logs
 */
export async function getServerLogs(
  serverName: string,
  options: {
    level?: string
    limit?: number
    since?: string
  } = {}
): Promise<{
  logs: MCPLogEntry[]
  count: number
}> {
  const params = new URLSearchParams()
  if (options.level) params.set('level', options.level)
  if (options.limit) params.set('limit', options.limit.toString())
  if (options.since) params.set('since', options.since)

  const response = await api.get(`/mcp/servers/${serverName}/logs?${params.toString()}`)
  return response.data
}

/**
 * Clear server logs
 */
export async function clearServerLogs(serverName: string): Promise<{
  status: string
  name: string
}> {
  const response = await api.delete(`/mcp/servers/${serverName}/logs`)
  return response.data
}

// ==================== Resources ====================

export interface MCPResource {
  uri: string
  name: string
  description: string
  mime_type: string
}

/**
 * List server resources
 */
export async function listServerResources(serverName: string): Promise<{
  resources: MCPResource[]
  count: number
}> {
  const response = await api.get(`/mcp/servers/${serverName}/resources`)
  return response.data
}

/**
 * Read a server resource
 */
export async function readServerResource(serverName: string, uri: string): Promise<{
  content: unknown
}> {
  const response = await api.post(`/mcp/servers/${serverName}/resources/read`, { uri })
  return response.data
}

// ==================== Health ====================

export interface MCPHealthStatus {
  status: 'running' | 'stopped' | 'disconnected' | 'timeout' | 'error'
  healthy: boolean
  error?: string
}

/**
 * Check server health
 */
export async function checkServerHealth(serverName: string): Promise<MCPHealthStatus> {
  const response = await api.get(`/mcp/servers/${serverName}/health`)
  return response.data
}

// ==================== Tool Disabling ====================

/**
 * Get disabled tools for a server
 */
export async function getDisabledTools(serverName: string): Promise<{
  server: string
  disabled_tools: string[]
}> {
  const response = await api.get(`/mcp/servers/${serverName}/disabled-tools`)
  return response.data
}

/**
 * Disable a tool
 */
export async function disableTool(serverName: string, toolName: string): Promise<{
  success: boolean
  server: string
  tool: string
  status: string
}> {
  const response = await api.post(`/mcp/servers/${serverName}/tools/${toolName}/disable`)
  return response.data
}

/**
 * Enable a tool
 */
export async function enableTool(serverName: string, toolName: string): Promise<{
  success: boolean
  server: string
  tool: string
  status: string
}> {
  const response = await api.post(`/mcp/servers/${serverName}/tools/${toolName}/enable`)
  return response.data
}

// ==================== Registry ====================

export interface RegistryEntry {
  id: string
  name: string
  description: string
  command: string
  args: string[]
  env: Record<string, string>
  category: string
  verified: boolean
  homepage?: string
  repository?: string
  requires_config: boolean
  config_hints: Record<string, string>
  tags: string[]
  icon?: string
}

export interface RegistryCategory {
  id: string
  name: string
  count: number
}

/**
 * List registry entries
 */
export async function listRegistryEntries(options: {
  category?: string
  verified?: boolean
  search?: string
} = {}): Promise<{
  entries: RegistryEntry[]
  count: number
}> {
  const params = new URLSearchParams()
  if (options.category) params.set('category', options.category)
  if (options.verified !== undefined) params.set('verified', String(options.verified))
  if (options.search) params.set('search', options.search)

  const response = await api.get(`/mcp/registry?${params.toString()}`)
  return response.data
}

/**
 * List registry categories
 */
export async function listRegistryCategories(): Promise<{
  categories: RegistryCategory[]
  count: number
}> {
  const response = await api.get('/mcp/registry/categories')
  return response.data
}

/**
 * Get a registry entry
 */
export async function getRegistryEntry(entryId: string): Promise<RegistryEntry> {
  const response = await api.get(`/mcp/registry/${entryId}`)
  return response.data
}

/**
 * Install from registry
 */
export async function installFromRegistry(
  entryId: string,
  options: {
    env?: Record<string, string>
    auto_start?: boolean
    custom_name?: string
  } = {}
): Promise<{
  success: boolean
  name: string
  from_registry: string
  status: string
  requires_start: boolean
}> {
  const response = await api.post(`/mcp/registry/${entryId}/install`, {
    entry_id: entryId,
    env: options.env || {},
    auto_start: options.auto_start || false,
    custom_name: options.custom_name,
  })
  return response.data
}

// ==================== Telemetry ====================

export interface TelemetryStats {
  period: {
    start: number
    end: number
    start_iso: string
    end_iso: string
  }
  summary: {
    total_calls: number
    total_success: number
    total_errors: number
    total_cancelled: number
    total_timeout: number
    success_rate: number
    unique_tools: number
    unique_servers: number
  }
  by_tool: Record<string, ToolStats>
  by_server: Record<string, number>
  hourly_distribution: Record<number, number>
}

export interface ToolStats {
  tool_name: string
  server_name: string
  total_calls: number
  success_count: number
  error_count: number
  cancelled_count: number
  timeout_count: number
  success_rate: number
  error_rate: number
  avg_duration_ms: number | null
  min_duration_ms: number | null
  max_duration_ms: number | null
  last_called: number | null
  last_error: string | null
}

export interface TelemetrySpan {
  id: string
  trace_id: string
  tool_name: string
  server_name: string
  status: 'running' | 'success' | 'error' | 'cancelled' | 'timeout'
  start_time: number
  end_time: number | null
  duration_ms: number | null
  input_size: number
  output_size: number
  result_summary: string | null
  error_message: string | null
  metadata: Record<string, unknown>
}

/**
 * Get telemetry stats
 */
export async function getTelemetryStats(options: {
  since?: number
  until?: number
} = {}): Promise<TelemetryStats> {
  const params = new URLSearchParams()
  if (options.since) params.set('since', options.since.toString())
  if (options.until) params.set('until', options.until.toString())

  const response = await api.get(`/mcp/telemetry/stats?${params.toString()}`)
  return response.data
}

/**
 * Get top tools
 */
export async function getTopTools(options: {
  limit?: number
  sort_by?: 'calls' | 'errors' | 'duration'
  since?: number
} = {}): Promise<{
  tools: ToolStats[]
  count: number
}> {
  const params = new URLSearchParams()
  if (options.limit) params.set('limit', options.limit.toString())
  if (options.sort_by) params.set('sort_by', options.sort_by)
  if (options.since) params.set('since', options.since.toString())

  const response = await api.get(`/mcp/telemetry/top-tools?${params.toString()}`)
  return response.data
}

/**
 * Get error tools
 */
export async function getErrorTools(options: {
  threshold?: number
  since?: number
  min_calls?: number
} = {}): Promise<{
  tools: ToolStats[]
  count: number
}> {
  const params = new URLSearchParams()
  if (options.threshold) params.set('threshold', options.threshold.toString())
  if (options.since) params.set('since', options.since.toString())
  if (options.min_calls) params.set('min_calls', options.min_calls.toString())

  const response = await api.get(`/mcp/telemetry/error-tools?${params.toString()}`)
  return response.data
}

/**
 * List telemetry spans
 */
export async function listTelemetrySpans(options: {
  server?: string
  tool?: string
  status?: string
  since?: number
  limit?: number
} = {}): Promise<{
  spans: TelemetrySpan[]
  count: number
}> {
  const params = new URLSearchParams()
  if (options.server) params.set('server', options.server)
  if (options.tool) params.set('tool', options.tool)
  if (options.status) params.set('status', options.status)
  if (options.since) params.set('since', options.since.toString())
  if (options.limit) params.set('limit', options.limit.toString())

  const response = await api.get(`/mcp/telemetry/spans?${params.toString()}`)
  return response.data
}

/**
 * Get tool telemetry
 */
export async function getToolTelemetry(
  serverName: string,
  toolName: string,
  since?: number
): Promise<ToolStats> {
  const params = new URLSearchParams()
  if (since) params.set('since', since.toString())

  const response = await api.get(`/mcp/telemetry/tool/${serverName}/${toolName}?${params.toString()}`)
  return response.data
}

/**
 * Clear telemetry data
 */
export async function clearTelemetry(): Promise<{
  success: boolean
  status: string
}> {
  const response = await api.delete('/mcp/telemetry')
  return response.data
}

// ==================== Permissions ====================

export type ToolPermission = 'auto' | 'ask' | 'deny'

export interface PermissionsConfig {
  server_permissions: Record<string, Record<string, ToolPermission>>
  default_permission: ToolPermission
}

/**
 * Get all permissions config
 */
export async function getPermissionsConfig(): Promise<PermissionsConfig> {
  const response = await api.get('/mcp/permissions')
  return response.data
}

/**
 * Get tool permission
 */
export async function getToolPermission(serverName: string, toolName: string): Promise<{
  server: string
  tool: string
  permission: ToolPermission
}> {
  const response = await api.get(`/mcp/permissions/${serverName}/${toolName}`)
  return response.data
}

/**
 * Set tool permission
 */
export async function setToolPermission(
  serverName: string,
  toolName: string,
  permission: string
): Promise<{
  success: boolean
  server: string
  tool: string
  permission: ToolPermission
}> {
  const response = await api.put(`/mcp/permissions/${serverName}/${toolName}`, { permission })
  return response.data
}

/**
 * Remove tool permission (reset to default)
 */
export async function removeToolPermission(serverName: string, toolName: string): Promise<{
  success: boolean
  server: string
  tool: string
  status: string
}> {
  const response = await api.delete(`/mcp/permissions/${serverName}/${toolName}`)
  return response.data
}

// ==================== Approvals ====================

export interface ApprovalRequest {
  id: string
  server_name: string
  tool_name: string
  arguments: Record<string, unknown>
  status: 'pending' | 'approved' | 'rejected' | 'expired'
  created_at: number
  resolved_at: number | null
  resolved_by: string | null
  reject_reason: string | null
  wait_time_ms?: number | null
}

/**
 * List approval requests
 */
export async function listApprovalRequests(options: {
  status?: string
  server?: string
  limit?: number
} = {}): Promise<{
  requests: ApprovalRequest[]
  count: number
}> {
  const params = new URLSearchParams()
  if (options.status) params.set('status', options.status)
  if (options.server) params.set('server', options.server)
  if (options.limit) params.set('limit', options.limit.toString())

  const response = await api.get(`/mcp/approvals?${params.toString()}`)
  return response.data
}

/**
 * List pending approvals
 */
export async function listPendingApprovals(): Promise<{
  requests: ApprovalRequest[]
  count: number
}> {
  const response = await api.get('/mcp/approvals/pending')
  return response.data
}

/**
 * Approve a request
 */
export async function approveRequest(requestId: string): Promise<{
  success: boolean
  request_id: string
  status: string
}> {
  const response = await api.post(`/mcp/approvals/${requestId}/approve`)
  return response.data
}

/**
 * Reject a request
 */
export async function rejectRequest(requestId: string, reason?: string): Promise<{
  success: boolean
  request_id: string
  status: string
  reason?: string
}> {
  const response = await api.post(`/mcp/approvals/${requestId}/reject`, { reason })
  return response.data
}

// ==================== Tasks ====================

export interface MCPTask {
  id: string
  tool_name: string
  server_name: string
  arguments: Record<string, unknown>
  status: 'pending' | 'running' | 'completed' | 'failed' | 'cancelled'
  created_at: number
  started_at: number | null
  finished_at: number | null
  error: string | null
  cancel_reason: string | null
}

/**
 * List tasks
 */
export async function listTasks(options: {
  status?: string
  server?: string
  limit?: number
} = {}): Promise<{
  tasks: MCPTask[]
  count: number
}> {
  const params = new URLSearchParams()
  if (options.status) params.set('status', options.status)
  if (options.server) params.set('server', options.server)
  if (options.limit) params.set('limit', options.limit.toString())

  const response = await api.get(`/mcp/tasks?${params.toString()}`)
  return response.data
}

/**
 * List active tasks
 */
export async function listActiveTasks(): Promise<{
  tasks: MCPTask[]
  count: number
}> {
  const response = await api.get('/mcp/tasks/active')
  return response.data
}

/**
 * Cancel a task
 */
export async function cancelTask(taskId: string, reason?: string): Promise<{
  success: boolean
  task_id: string
  status: string
  reason?: string
}> {
  const response = await api.post(`/mcp/tasks/${taskId}/cancel`, { reason })
  return response.data
}

/**
 * Cancel all tasks
 */
export async function cancelAllTasks(reason?: string): Promise<{
  success: boolean
  cancelled_count: number
  reason?: string
}> {
  const response = await api.post('/mcp/tasks/cancel-all', { reason })
  return response.data
}

// ==================== Settings ====================

export interface MCPSettings {
  // Connection settings
  defaultTimeout: number
  maxRetries: number
  retryDelay: number

  // Trust settings
  trustMode: 'always' | 'prompt' | 'never'
  trustedServers: string[]

  // Logging settings
  logLevel: 'debug' | 'info' | 'warn' | 'error'
  maxLogEntries: number
  persistLogs: boolean

  // Performance settings
  maxConcurrentCalls: number
  cacheToolResults: boolean
  cacheTTL: number

  // Auto-start settings
  autoStartEnabled: boolean
  autoStartServers: string[]
}

export type MCPSettingsUpdate = Partial<MCPSettings>

/**
 * Get MCP settings
 */
export async function getSettings(): Promise<MCPSettings> {
  const response = await api.get('/mcp/settings')
  return response.data
}

/**
 * Update MCP settings
 */
export async function updateSettings(settings: MCPSettingsUpdate): Promise<{
  success: boolean
  settings: MCPSettings
}> {
  const response = await api.post('/mcp/settings', settings)
  return response.data
}

/**
 * Reset MCP settings to defaults
 */
export async function resetSettings(): Promise<{
  success: boolean
  settings: MCPSettings
}> {
  const response = await api.post('/mcp/settings/reset')
  return response.data
}
