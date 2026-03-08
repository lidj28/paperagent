import api from './client'

export interface AgentProfile {
  id: string
  name: string
  description: string
  icon: string
  complexity_level: 'quick' | 'standard' | 'deep' | 'research'
  is_default: boolean
  is_system: boolean
  model_config: Record<string, { provider_id?: string; model_id?: string }>
  skill_ids: string[]
  mcp_server_ids: string[]
  knowledge_base_ids: string[]
  pipeline_params: Record<string, any>
  created_at: string
  updated_at?: string
}

export async function getAgentProfiles(): Promise<AgentProfile[]> {
  const res = await api.get('/agent-profiles')
  return res.data.profiles
}

export async function getAgentProfile(id: string): Promise<AgentProfile> {
  const res = await api.get(`/agent-profiles/${id}`)
  return res.data.profile
}

export async function createAgentProfile(data: Partial<AgentProfile>): Promise<AgentProfile> {
  const res = await api.post('/agent-profiles', data)
  return res.data.profile
}

export async function updateAgentProfile(id: string, data: Partial<AgentProfile>): Promise<AgentProfile> {
  const res = await api.put(`/agent-profiles/${id}`, data)
  return res.data.profile
}

export async function deleteAgentProfile(id: string): Promise<boolean> {
  const res = await api.delete(`/agent-profiles/${id}`)
  return res.data.success
}

export async function duplicateAgentProfile(id: string, name: string): Promise<AgentProfile> {
  const res = await api.post(`/agent-profiles/${id}/duplicate`, { name })
  return res.data.profile
}
