import api from './client'

export interface Agent {
  id: string
  name: string
  role: string
  status: 'idle' | 'running' | 'error'
  tasks_completed: number
  current_task?: string
  last_active?: string
}

export interface AgentsResponse {
  agents: Agent[]
}

// 获取所有 Agent 状态
export async function getAgents(): Promise<AgentsResponse> {
  const response = await api.get('/agents')
  return response.data
}

// 获取单个 Agent 详情
export async function getAgent(agentId: string): Promise<{ success: boolean; agent: Agent }> {
  const response = await api.get(`/agent/${agentId}`)
  return response.data
}

// 重启 Agent
export async function restartAgent(agentId: string): Promise<{ success: boolean; message: string }> {
  const response = await api.post(`/agent/${agentId}/restart`)
  return response.data
}
