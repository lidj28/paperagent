import axios from 'axios'
import type { AxiosInstance, AxiosError } from 'axios'

// API 基础配置
const api: AxiosInstance = axios.create({
  baseURL: '/api',  // Vite proxy 会转发到 localhost:8100
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
})

// 请求拦截器
api.interceptors.request.use(
  (config) => {
    // 可在此添加 token 等认证信息
    return config
  },
  (error) => Promise.reject(error)
)

// 响应拦截器
api.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    console.error('API Error:', error.response?.data || error.message)
    return Promise.reject(error)
  }
)

export default api
