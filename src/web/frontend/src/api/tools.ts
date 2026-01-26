import { get, post } from './index'

export interface ToolParameter {
  name: string
  type: string
  description: string
  required: boolean
}

export interface Tool {
  name: string
  description: string
  category: string
  security_level: string
  parameters: ToolParameter[]
  stats: {
    name: string
    call_count: number
    total_time: number
    avg_time: number
  }
}

export interface RolePermissions {
  categories: string[]
  security_levels: string[]
}

export interface AuditRecord {
  call_id: string
  tool_name: string
  agent_role: string
  input_summary: string
  output_summary: string | null
  success: boolean
  error: string | null
  execution_time: number
  is_network_call: boolean
  accessed_domains: string[]
  timestamp: string
}

export interface GovernanceConfig {
  max_tool_rounds: number
  max_total_tool_time: number
  duplicate_threshold: number
  duplicate_window: number
  web_tools_enabled: boolean
  audit_enabled: boolean
  audit_retention_days: number
  code_timeout: number
  code_output_limit: number
}

export const toolsApi = {
  // List all tools
  async listTools(): Promise<{ success: boolean; tools: Tool[]; error?: string }> {
    return get('/tools/list')
  },

  // Get role permissions
  async getPermissions(): Promise<{ success: boolean; permissions: Record<string, RolePermissions>; error?: string }> {
    return get('/tools/permissions')
  },

  // Get tool stats
  async getStats(): Promise<{
    success: boolean
    tool_stats: Record<string, { name: string; call_count: number; total_time: number; avg_time: number }>
    audit_stats: {
      total_calls: number
      by_tool: Record<string, number>
      by_role: Record<string, number>
      network_calls: number
      failures: number
      total_execution_time: number
      avg_execution_time: number
    }
    session_stats: {
      tool_rounds: number
      total_time: number
      max_tool_rounds: number
      max_total_tool_time: number
      current_role: string
    }
    error?: string
  }> {
    return get('/tools/stats')
  },

  // Get audit logs
  async getAuditLogs(params?: {
    tool_name?: string
    agent_role?: string
    hours?: number
    limit?: number
  }): Promise<{ success: boolean; records: AuditRecord[]; total: number; error?: string }> {
    const query = new URLSearchParams()
    if (params?.tool_name) query.set('tool_name', params.tool_name)
    if (params?.agent_role) query.set('agent_role', params.agent_role)
    if (params?.hours) query.set('hours', params.hours.toString())
    if (params?.limit) query.set('limit', params.limit.toString())

    const queryStr = query.toString()
    return get(`/tools/audit${queryStr ? `?${queryStr}` : ''}`)
  },

  // Get governance config
  async getGovernance(): Promise<{
    success: boolean
    config: GovernanceConfig
    domain_whitelist: string[]
    error?: string
  }> {
    return get('/tools/governance')
  },

  // Toggle web tools
  async toggleWebTools(enabled: boolean): Promise<{ success: boolean; web_tools_enabled: boolean; error?: string }> {
    return post(`/tools/governance/web-tools?enabled=${enabled}`)
  },
}

export default toolsApi
