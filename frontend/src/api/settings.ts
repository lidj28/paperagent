import api from './client'

export interface Settings {
  sources: Record<string, boolean>
  scheduler: {
    crawl_time: string
    report_time: string
    enabled: boolean
  }
  notifications: {
    email: boolean
    desktop: boolean
    webhook: string
  }
  api_key?: string
  auto_analyze?: boolean
  analysis_depth?: 'quick' | 'standard' | 'deep'
}

// 获取设置
export async function getSettings(): Promise<Settings> {
  const response = await api.get('/settings')
  return response.data
}

// 保存设置
export async function saveSettings(settings: Partial<Settings>): Promise<{ success: boolean; message: string }> {
  const response = await api.post('/settings', settings)
  return response.data
}
