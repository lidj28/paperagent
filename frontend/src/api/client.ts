import axios from 'axios'
import type { AxiosInstance, AxiosError, InternalAxiosRequestConfig } from 'axios'

// API 基础配置
const api: AxiosInstance = axios.create({
  baseURL: '/api',  // Vite proxy 会转发到后端（端口见 vite.config.ts）
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
})

// 请求拦截器
api.interceptors.request.use(
  (config) => {
    // FormData 时删除默认 Content-Type，让浏览器/Axios 自动设置 multipart boundary
    if (config.data instanceof FormData) {
      delete config.headers['Content-Type']
    }
    return config
  },
  (error) => Promise.reject(error)
)

// ============ Retry + Toast 拦截器 ============

const MAX_RETRIES = 2
const RETRY_DELAY_BASE = 800 // ms

function isRetryable(error: AxiosError): boolean {
  // Retry on network errors and 5xx
  if (!error.response) return true
  return error.response.status >= 500
}

function sleep(ms: number) {
  return new Promise(resolve => setTimeout(resolve, ms))
}

api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const config = error.config as InternalAxiosRequestConfig & { _retryCount?: number; _noRetry?: boolean }
    if (!config) return Promise.reject(error)

    config._retryCount = config._retryCount || 0

    // Only retry reads. An earlier save or paid task may already have been
    // applied, and replaying stale settings can undo a more recent edit.
    const readOnly = ['get', 'head', 'options'].includes(config.method?.toLowerCase() || 'get')
    if (readOnly && !config._noRetry && isRetryable(error) && config._retryCount < MAX_RETRIES) {
      config._retryCount++
      const delay = RETRY_DELAY_BASE * Math.pow(2, config._retryCount - 1)
      console.warn(`[API] Retry ${config._retryCount}/${MAX_RETRIES} after ${delay}ms: ${config.url}`)
      await sleep(delay)
      return api(config)
    }

    // 显示 toast 通知
    const message = (error.response?.data as any)?.detail
      || (error.response?.data as any)?.message
      || error.message
      || 'Network error'
    showErrorToast(message)

    return Promise.reject(error)
  }
)

// ============ 简易 Toast ============

let toastContainer: HTMLElement | null = null

function getToastContainer(): HTMLElement {
  if (toastContainer && document.body.contains(toastContainer)) return toastContainer
  toastContainer = document.createElement('div')
  toastContainer.id = 'api-toast-container'
  Object.assign(toastContainer.style, {
    position: 'fixed',
    top: '16px',
    right: '16px',
    zIndex: '9999',
    display: 'flex',
    flexDirection: 'column',
    gap: '8px',
    pointerEvents: 'none',
    maxWidth: '380px',
  })
  document.body.appendChild(toastContainer)
  return toastContainer
}

function showErrorToast(message: string) {
  const container = getToastContainer()
  const toast = document.createElement('div')
  Object.assign(toast.style, {
    background: 'rgba(20, 26, 35, 0.95)',
    border: '1px solid rgba(255, 60, 60, 0.4)',
    color: '#FF6B6B',
    padding: '10px 16px',
    borderRadius: '4px',
    fontSize: '0.82rem',
    fontFamily: 'inherit',
    pointerEvents: 'auto',
    cursor: 'pointer',
    opacity: '0',
    transform: 'translateX(20px)',
    transition: 'opacity 0.25s, transform 0.25s',
    maxWidth: '100%',
    wordBreak: 'break-word',
  })
  toast.textContent = `⚠ ${message}`
  toast.onclick = () => dismissToast(toast)
  container.appendChild(toast)

  // Animate in
  requestAnimationFrame(() => {
    toast.style.opacity = '1'
    toast.style.transform = 'translateX(0)'
  })

  // Auto-dismiss after 5s
  setTimeout(() => dismissToast(toast), 5000)
}

function dismissToast(el: HTMLElement) {
  el.style.opacity = '0'
  el.style.transform = 'translateX(20px)'
  setTimeout(() => el.remove(), 300)
}

export default api
