import api from './client'

// 调度任务状态
export type TaskStatus = 'idle' | 'running' | 'success' | 'failed' | 'disabled'

// 调度任务
export interface SchedulerTask {
  id: string
  name: string
  description: string
  schedule: string          // cron 表达式或时间描述
  status: TaskStatus
  enabled: boolean
  last_run?: string         // ISO datetime
  next_run?: string         // ISO datetime
  last_duration_ms?: number
  run_count: number
  error_count: number
  last_error?: string
}

// 调度器整体状态
export interface SchedulerStatus {
  running: boolean
  uptime_seconds: number
  tasks_total: number
  tasks_running: number
  tasks_enabled: number
  last_check?: string
}

// 执行日志条目
export interface SchedulerLog {
  id: string
  task_id: string
  task_name: string
  started_at: string
  finished_at?: string
  status: 'running' | 'success' | 'failed'
  duration_ms?: number
  message?: string
  error?: string
}

// API 响应类型
export interface SchedulerStatusResponse {
  status: SchedulerStatus
  tasks: SchedulerTask[]
}

export interface SchedulerLogsResponse {
  logs: SchedulerLog[]
  total: number
  page: number
  page_size: number
}

// 获取调度器状态
export async function getSchedulerStatus(): Promise<SchedulerStatusResponse> {
  const response = await api.get('/scheduler/status')
  return response.data
}

// 获取任务列表
export async function getSchedulerTasks(): Promise<{ tasks: SchedulerTask[] }> {
  const response = await api.get('/scheduler/tasks')
  return response.data
}

// 获取执行日志
export async function getSchedulerLogs(params?: {
  task_id?: string
  status?: string
  page?: number
  page_size?: number
}): Promise<SchedulerLogsResponse> {
  const response = await api.get('/scheduler/logs', { params })
  return response.data
}

// 启用任务
export async function enableTask(taskId: string): Promise<{ success: boolean; message: string }> {
  const response = await api.post(`/scheduler/tasks/${taskId}/enable`)
  return response.data
}

// 禁用任务
export async function disableTask(taskId: string): Promise<{ success: boolean; message: string }> {
  const response = await api.post(`/scheduler/tasks/${taskId}/disable`)
  return response.data
}

// 手动运行任务
export async function runTask(taskId: string): Promise<{ success: boolean; message: string; run_id?: string }> {
  const response = await api.post(`/scheduler/tasks/${taskId}/run`)
  return response.data
}

// 启动调度器
export async function startScheduler(): Promise<{ success: boolean; message: string }> {
  const response = await api.post('/scheduler/start')
  return response.data
}

// 停止调度器
export async function stopScheduler(): Promise<{ success: boolean; message: string }> {
  const response = await api.post('/scheduler/stop')
  return response.data
}
