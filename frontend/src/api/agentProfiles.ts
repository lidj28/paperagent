import api from './client'

export interface AgentProfile {
  id: string
  name: string
  description: string
  icon: string
  complexity_level: 'quick' | 'standard' | 'deep' | 'research'
}

export async function getAgentProfiles(): Promise<AgentProfile[]> {
  const res = await api.get('/agent-profiles')
  return res.data.profiles
}

/**
 * 这个 profile 会给深度分析带来的默认值（已按后端 resolve_analysis_defaults 换算）。
 * 键名与 StartRunOptions 一致；没设置过的键不会出现。
 */
export async function getProfileAnalysisDefaults(id: string): Promise<Record<string, any>> {
  const res = await api.get(`/agent-profiles/${id}/analysis-defaults`)
  return res.data.defaults || {}
}
