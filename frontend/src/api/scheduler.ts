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
  profile_id?: string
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
  taskId: string
  taskName: string
  startedAt: string
  finishedAt?: string
  status: 'running' | 'success' | 'failed'
  durationMs?: number
  message?: string
  error?: string
  result?: Record<string, unknown>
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

// 创建任务
export async function createTask(data: {
  name: string
  description?: string
  taskType?: string
  cron?: string
  intervalHours?: number
  enabled?: boolean
  params?: Record<string, unknown>
  subscriptionId?: string
  profileId?: string
}): Promise<{ task: SchedulerTask }> {
  const response = await api.post('/scheduler/tasks', data)
  return response.data
}

// 更新任务
export async function updateTask(taskId: string, data: {
  name?: string
  description?: string
  taskType?: string
  cron?: string
  intervalHours?: number
  enabled?: boolean
  params?: Record<string, unknown>
  subscriptionId?: string
  profileId?: string
}): Promise<{ task: SchedulerTask }> {
  const response = await api.put(`/scheduler/tasks/${taskId}`, data)
  return response.data
}

// 删除任务
export async function deleteTask(taskId: string): Promise<{ success: boolean }> {
  const response = await api.delete(`/scheduler/tasks/${taskId}`)
  return response.data
}
